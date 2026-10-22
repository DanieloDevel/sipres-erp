from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)
from apps.ventas.models import (
    ControlAnticipoCotizacion,
    Cotizacion,
    PagoCotizacion,
    SolicitudInicioOperacion,
)
from apps.sistema.services.auditoria_ventas import (
    decimal_seguro,
    estado_expediente,
    registrar_evento_ventas,
)


def total_pagos_confirmados(cotizacion):
    """Suma los pagos persistidos; el modelo actual solo guarda pagos confirmados.

    El máximo con ``monto_recibido`` conserva anticipos históricos anteriores a
    PagoCotizacion. No existen hoy estados de reverso o borrador en PagoCotizacion.
    """
    pagos = cotizacion.pagos.aggregate(total=Sum("monto"))["total"] or Decimal("0.00")
    try:
        historico = cotizacion.control_anticipo.monto_recibido or Decimal("0.00")
    except ControlAnticipoCotizacion.DoesNotExist:
        historico = Decimal("0.00")
    return max(pagos, historico)


def operacion_habilitada(cotizacion):
    """Autoridad única para abrir requisiciones y preparación operativa."""
    if cotizacion.tipo_cotizacion == Cotizacion.TipoCotizacion.ADICIONAL:
        return False
    if not cotizacion.fecha_envio_proyectos:
        return False
    try:
        control = cotizacion.control_anticipo
        solicitud = cotizacion.solicitud_inicio_operacion
    except ControlAnticipoCotizacion.DoesNotExist:
        return False
    except SolicitudInicioOperacion.DoesNotExist:
        solicitud = None
    return (
        control.estado
        in {
            ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
            ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        }
        or (solicitud and solicitud.estado == SolicitudInicioOperacion.Estado.AUTORIZADA)
    )


def _notificar_activacion(cotizacion):
    notificar_evento_flujo(
        evento="SERVICIO_ACTIVADO_POR_PAGO",
        referencia_id=cotizacion.pk,
        titulo="Servicio habilitado para operación",
        mensaje=f"{cotizacion.folio} ya puede iniciar su flujo operativo.",
        modulo_origen="VENTAS",
        modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
        url_destino="/proyectos/cotizaciones-aprobadas/?embed=1",
        tab_id="proyectos-cotizaciones-aprobadas",
        tab_title="Proyectos - Servicios habilitados",
        tab_icon="bi-diagram-3",
    )
    notificar_evento_flujo(
        evento="SERVICIO_PENDIENTE_PROGRAMACION_DIRECCION",
        referencia_id=cotizacion.pk,
        titulo="Servicio pendiente de programación",
        mensaje=f"{cotizacion.folio} fue habilitada; Dirección podrá programarla al existir su visita operativa.",
        modulo_origen="VENTAS",
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino="/direccion/servicios/programacion/?embed=1",
        tab_id="direccion-programacion-servicios",
        tab_title="Dirección - Programación de servicios",
        tab_icon="bi-calendar-check",
    )


def _activar_bloqueada(cotizacion, usuario, solicitud=None):
    from apps.proyectos.services.requisiciones import generar_y_enviar_requisicion_inicial

    if cotizacion.tipo_cotizacion == Cotizacion.TipoCotizacion.ADICIONAL:
        return False
    if cotizacion.fecha_envio_proyectos:
        generar_y_enviar_requisicion_inicial(cotizacion.pk, usuario)
        return False
    estado_expediente_anterior = (
        estado_expediente(cotizacion.expediente) if cotizacion.expediente_id else None
    )
    ahora = timezone.now()
    cotizacion.fecha_envio_proyectos = ahora
    cotizacion.enviada_proyectos_por = usuario
    cotizacion.save(update_fields=["fecha_envio_proyectos", "enviada_proyectos_por", "actualizado_en"])
    if cotizacion.expediente_id:
        cotizacion.expediente.estado = cotizacion.expediente.EstadoExpediente.LISTO_PARA_OPERACION
        cotizacion.expediente.save(update_fields=["estado", "actualizado_en"])
    if solicitud:
        solicitud.activada_en = ahora
        solicitud.save(update_fields=["activada_en", "actualizado_en"])
    resultado_requisicion = generar_y_enviar_requisicion_inicial(cotizacion.pk, usuario)
    requisicion = resultado_requisicion[0]
    _notificar_activacion(cotizacion)
    registrar_evento_ventas(
        accion='OPERACION_SERVICIO_ACTIVADA',
        descripcion=f'Se activó la operación de {cotizacion.folio}.',
        entidad_tipo='ventas.Cotizacion', entidad_id=cotizacion.pk,
        entidad_etiqueta=cotizacion.folio, actor=usuario,
        cotizacion=cotizacion,
        antes={'estado': estado_expediente_anterior or {}},
        despues={'estado': (
            estado_expediente(cotizacion.expediente) if cotizacion.expediente_id else {}
        )},
        referencias={
            'solicitud_id': solicitud.pk if solicitud else None,
            'requisicion_id': getattr(requisicion, 'pk', None),
        },
        metadatos={'causa': 'ANTICIPO_CUBIERTO_O_EXCEPCION_AUTORIZADA'},
        clave_deduplicacion=f'ventas:cotizacion:{cotizacion.pk}:operacion-activada',
    )
    if cotizacion.expediente_id and estado_expediente_anterior != estado_expediente(cotizacion.expediente):
        registrar_evento_ventas(
            accion='EXPEDIENTE_ESTADO_CAMBIADO',
            descripcion='El expediente quedó listo para operación.',
            entidad_tipo='ventas.ExpedienteServicio',
            entidad_id=cotizacion.expediente_id,
            entidad_etiqueta=cotizacion.expediente.folio,
            actor=usuario, expediente=cotizacion.expediente,
            antes={'estado': estado_expediente_anterior},
            despues={'estado': estado_expediente(cotizacion.expediente)},
            referencias={
                'cotizacion_id': cotizacion.pk,
                'solicitud_id': solicitud.pk if solicitud else None,
                'requisicion_id': getattr(requisicion, 'pk', None),
            },
            metadatos={'causa': 'OPERACION_SERVICIO_ACTIVADA'},
            clave_deduplicacion=f'ventas:expediente:{cotizacion.expediente_id}:operacion:{cotizacion.pk}',
        )
    return True


@transaction.atomic
def evaluar_activacion_por_pago(cotizacion_id, usuario):
    cotizacion = (
        Cotizacion.objects.select_for_update()
        .select_related("expediente", "control_anticipo")
        .get(pk=cotizacion_id, activo=True)
    )
    if cotizacion.tipo_cotizacion == Cotizacion.TipoCotizacion.ADICIONAL:
        return False, None
    control = cotizacion.control_anticipo
    pagado = total_pagos_confirmados(cotizacion)
    requerido = control.monto_requerido or Decimal("0.00")
    cumple = (
        control.estado == ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE
        or (requerido > Decimal("0.00") and pagado >= requerido)
    )

    solicitud = SolicitudInicioOperacion.objects.select_for_update().filter(cotizacion=cotizacion).first()
    if cumple:
        if solicitud and solicitud.estado == SolicitudInicioOperacion.Estado.PENDIENTE:
            estado_solicitud_anterior = solicitud.estado
            solicitud.estado = SolicitudInicioOperacion.Estado.SUPERADA
            solicitud.decidida_en = timezone.now()
            solicitud.monto_pagado_decision = pagado
            solicitud.motivo_decision = "El anticipo mínimo fue cubierto posteriormente."
            solicitud.save(update_fields=["estado", "decidida_en", "monto_pagado_decision", "motivo_decision", "actualizado_en"])
            registrar_evento_ventas(
                accion='SOLICITUD_INICIO_OPERACION_DECIDIDA',
                descripcion=f'La solicitud excepcional de {cotizacion.folio} fue superada por pago.',
                entidad_tipo='ventas.SolicitudInicioOperacion', entidad_id=solicitud.pk,
                entidad_etiqueta=cotizacion.folio, actor=usuario, cotizacion=cotizacion,
                antes={'estado': {'codigo': estado_solicitud_anterior}},
                despues={'estado': {'codigo': solicitud.estado}},
                referencias={'solicitud_id': solicitud.pk},
                metadatos={'decision': solicitud.estado, 'importe': decimal_seguro(pagado)},
                clave_deduplicacion=f'ventas:solicitud-inicio:{solicitud.pk}:superada',
            )
            resolver_evento_flujo(evento="ANTICIPO_INSUFICIENTE_DIRECCION", referencia_id=cotizacion.pk, modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION)
        return _activar_bloqueada(cotizacion, usuario, solicitud), solicitud

    if cotizacion.fecha_envio_proyectos:
        return False, solicitud
    solicitud, creada = SolicitudInicioOperacion.objects.get_or_create(
        cotizacion=cotizacion,
        defaults={"monto_requerido": requerido, "monto_pagado_solicitud": pagado},
    )
    if creada:
        registrar_evento_ventas(
            accion='SOLICITUD_INICIO_OPERACION_CREADA',
            descripcion=f'Se solicitó autorización de inicio excepcional para {cotizacion.folio}.',
            entidad_tipo='ventas.SolicitudInicioOperacion', entidad_id=solicitud.pk,
            entidad_etiqueta=cotizacion.folio, actor=usuario, cotizacion=cotizacion,
            despues={'estado': {'codigo': solicitud.estado}},
            referencias={'solicitud_id': solicitud.pk},
            metadatos={
                'importe': decimal_seguro(pagado),
                'porcentaje_requerido': decimal_seguro(control.porcentaje_requerido),
            },
            clave_deduplicacion=f'ventas:solicitud-inicio:{solicitud.pk}:creada',
        )
    if creada or solicitud.estado == SolicitudInicioOperacion.Estado.PENDIENTE:
        notificar_evento_flujo(
            evento="ANTICIPO_INSUFICIENTE_DIRECCION",
            referencia_id=cotizacion.pk,
            titulo="Autorización excepcional de inicio",
            mensaje=f"{cotizacion.folio} tiene ${pagado:.2f} de ${requerido:.2f} requeridos.",
            modulo_origen="VENTAS",
            modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
            url_destino="/direccion/servicios/anticipos/?embed=1",
            tab_id="direccion-anticipos-operacion",
            tab_title="Dirección - Anticipos insuficientes",
            tab_icon="bi-shield-exclamation",
        )
    return False, solicitud


@transaction.atomic
def decidir_inicio_excepcional(solicitud_id, usuario, decision, motivo):
    solicitud = (
        SolicitudInicioOperacion.objects.select_for_update()
        .select_related("cotizacion__expediente", "cotizacion__control_anticipo")
        .get(pk=solicitud_id)
    )
    if solicitud.estado != SolicitudInicioOperacion.Estado.PENDIENTE:
        raise ValidationError("Esta solicitud ya fue resuelta.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("El motivo de la decisión es obligatorio.")
    if decision not in {"AUTORIZAR", "RECHAZAR"}:
        raise ValidationError("La decisión indicada no es válida.")
    pagado = total_pagos_confirmados(solicitud.cotizacion)
    estado_anterior = solicitud.estado
    solicitud.estado = (
        SolicitudInicioOperacion.Estado.AUTORIZADA
        if decision == "AUTORIZAR"
        else SolicitudInicioOperacion.Estado.RECHAZADA
    )
    solicitud.decidida_por = usuario
    solicitud.decidida_en = timezone.now()
    solicitud.motivo_decision = motivo
    solicitud.monto_pagado_decision = pagado
    solicitud.save()
    registrar_evento_ventas(
        accion='SOLICITUD_INICIO_OPERACION_DECIDIDA',
        descripcion=f'Dirección decidió la solicitud excepcional de {solicitud.cotizacion.folio}.',
        entidad_tipo='ventas.SolicitudInicioOperacion', entidad_id=solicitud.pk,
        entidad_etiqueta=solicitud.cotizacion.folio, actor=usuario,
        cotizacion=solicitud.cotizacion,
        antes={'estado': {'codigo': estado_anterior}},
        despues={'estado': {'codigo': solicitud.estado}},
        referencias={'solicitud_id': solicitud.pk},
        metadatos={
            'decision': solicitud.estado,
            'importe': decimal_seguro(pagado),
        },
        clave_deduplicacion=f'ventas:solicitud-inicio:{solicitud.pk}:decision:{solicitud.estado}',
    )
    resolver_evento_flujo(evento="ANTICIPO_INSUFICIENTE_DIRECCION", referencia_id=solicitud.cotizacion_id, modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION)
    notificar_evento_flujo(
        evento=f"DECISION_INICIO_EXCEPCIONAL_{solicitud.estado}",
        referencia_id=solicitud.cotizacion_id,
        titulo="Decisión de inicio excepcional",
        mensaje=f"Dirección {solicitud.get_estado_display().lower()} el inicio de {solicitud.cotizacion.folio}.",
        modulo_origen="DIRECCION",
        modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        url_destino="/ventas/cotizaciones/aceptadas/?embed=1",
        tab_id="ventas-cotizaciones-aceptadas",
        tab_title="Ventas - Cotizaciones aceptadas",
        tab_icon="bi-cash-coin",
    )
    if decision == "AUTORIZAR":
        _activar_bloqueada(solicitud.cotizacion, usuario, solicitud)
    return solicitud
