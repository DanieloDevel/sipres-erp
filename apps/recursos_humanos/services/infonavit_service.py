import calendar
from datetime import date, timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh

from ..models import (
    AvisoInfonavit,
    CreditoInfonavit,
    DescuentoProgramadoInfonavit,
    Trabajador,
)

ESTADOS_CREDITO_ABIERTO = (
    CreditoInfonavit.Estado.DECLARADO,
    CreditoInfonavit.Estado.VERIFICADO,
    CreditoInfonavit.Estado.ACTIVO,
)
DIAS_ALERTA_INFONAVIT = 3

REFERENCIA_NOTIFICACION_INFONAVIT = (
    "DescuentoProgramadoInfonavit"
)


def desactivar_notificaciones_descuentos(descuentos_ids):
    ids = list(descuentos_ids)
    if not ids:
        return 0
    return NotificacionSistema.objects.filter(
        modulo_destino=NotificacionSistema.ModuloDestino.RRHH,
        referencia_modelo=REFERENCIA_NOTIFICACION_INFONAVIT,
        referencia_id__in=ids,
        activo=True,
    ).update(activo=False)


def ultimo_dia_mes(anio, mes):
    return calendar.monthrange(anio, mes)[1]


def primera_fecha_quincenal(fecha_inicio):
    """
    La nómina se maneja los días 15 y el último día natural del mes.

    01-15 -> día 15 del mismo mes.
    16-fin -> último día del mismo mes.
    """

    if not fecha_inicio:
        raise ValidationError(
            "Se requiere una fecha de inicio de aplicación."
        )

    if fecha_inicio.day <= 15:
        return date(
            fecha_inicio.year,
            fecha_inicio.month,
            15,
        )

    return date(
        fecha_inicio.year,
        fecha_inicio.month,
        ultimo_dia_mes(
            fecha_inicio.year,
            fecha_inicio.month,
        ),
    )


def siguiente_fecha_quincenal(fecha_actual):
    """
    Desde el día 15 pasa al cierre de mes.
    Desde cierre de mes pasa al día 15 del mes siguiente.
    """

    if fecha_actual.day == 15:
        return date(
            fecha_actual.year,
            fecha_actual.month,
            ultimo_dia_mes(
                fecha_actual.year,
                fecha_actual.month,
            ),
        )

    if fecha_actual.month == 12:
        return date(
            fecha_actual.year + 1,
            1,
            15,
        )

    return date(
        fecha_actual.year,
        fecha_actual.month + 1,
        15,
    )


def generar_fechas_quincenales(
    fecha_inicio,
    numero_descuentos,
):
    if not numero_descuentos or numero_descuentos <= 0:
        raise ValidationError(
            "El número de descuentos debe ser mayor que cero."
        )

    fechas = []
    fecha = primera_fecha_quincenal(fecha_inicio)

    for _ in range(numero_descuentos):
        fechas.append(fecha)
        fecha = siguiente_fecha_quincenal(fecha)

    return fechas


@transaction.atomic
def generar_calendario_descuentos(aviso):
    """
    Genera exactamente numero_descuentos parcialidades.

    La generación es idempotente:
    si el aviso ya tiene un calendario idéntico, lo reutiliza.
    """

    aviso = (
        AvisoInfonavit.objects
        .select_for_update()
        .get(pk=aviso.pk)
    )

    if aviso.tipo == AvisoInfonavit.Tipo.SUSPENSION:
        raise ValidationError(
            "Un aviso de suspensión no genera descuentos futuros."
        )

    if not aviso.numero_descuentos:
        raise ValidationError(
            "El aviso debe indicar el número de descuentos."
        )

    if (
        aviso.descuento_quincenal is None
        or aviso.descuento_quincenal <= 0
    ):
        raise ValidationError(
            "El aviso debe tener un descuento quincenal mayor que cero."
        )

    fechas = generar_fechas_quincenales(
        aviso.fecha_inicio_aplicacion,
        aviso.numero_descuentos,
    )

    existentes = list(
        aviso.descuentos_programados
        .order_by("numero_parcialidad")
    )

    if existentes:
        if len(existentes) != len(fechas):
            raise ValidationError(
                "El aviso ya tiene un calendario diferente. "
                "No se puede regenerar automáticamente."
            )

        for numero, (descuento, fecha) in enumerate(
            zip(existentes, fechas),
            start=1,
        ):
            if (
                descuento.numero_parcialidad != numero
                or descuento.fecha_programada != fecha
                or descuento.importe != aviso.descuento_quincenal
            ):
                raise ValidationError(
                    "El aviso ya tiene un calendario diferente. "
                    "No se puede sobrescribir."
                )

        return existentes

    descuentos = []

    for numero, fecha in enumerate(
        fechas,
        start=1,
    ):
        descuentos.append(
            DescuentoProgramadoInfonavit(
                aviso=aviso,
                numero_parcialidad=numero,
                fecha_programada=fecha,
                importe=aviso.descuento_quincenal,
                estado=(
                    DescuentoProgramadoInfonavit
                    .Estado
                    .PENDIENTE
                ),
            )
        )

    DescuentoProgramadoInfonavit.objects.bulk_create(
        descuentos
    )

    return list(
        aviso.descuentos_programados
        .order_by("numero_parcialidad")
    )


@transaction.atomic
def cancelar_descuentos_pendientes(
    *,
    aviso,
    usuario,
    desde_fecha=None,
    observaciones="",
):
    """
    Cancela únicamente parcialidades PENDIENTES.

    CONFIRMADO y OMITIDO son históricos y nunca se modifican.
    """

    aviso = (
        AvisoInfonavit.objects
        .select_for_update()
        .get(pk=aviso.pk)
    )

    descuentos = (
        DescuentoProgramadoInfonavit.objects
        .select_for_update()
        .filter(
            aviso=aviso,
            estado=(
                DescuentoProgramadoInfonavit
                .Estado
                .PENDIENTE
            ),
        )
    )

    if desde_fecha:
        descuentos = descuentos.filter(
            fecha_programada__gte=desde_fecha
        )

    descuentos_ids = list(descuentos.values_list('id', flat=True))
    actualizados = descuentos.update(
        estado=(
            DescuentoProgramadoInfonavit
            .Estado
            .CANCELADO
        ),
        gestionado_por=usuario,
        gestionado_en=timezone.now(),
        observaciones=observaciones or (
            "Cancelado automáticamente por cambio "
            "en la vigencia Infonavit."
        ),
    )
    desactivar_notificaciones_descuentos(descuentos_ids)
    return actualizados


@transaction.atomic
def confirmar_descuento_programado(
    *,
    descuento,
    usuario,
    observaciones="",
):
    descuento = (
        DescuentoProgramadoInfonavit.objects
        .select_for_update()
        .get(pk=descuento.pk)
    )

    if (
        descuento.estado
        != DescuentoProgramadoInfonavit.Estado.PENDIENTE
    ):
        raise ValidationError(
            "Solo se puede confirmar un descuento pendiente."
        )

    if descuento.fecha_programada > timezone.localdate():
        raise ValidationError(
            "Esta parcialidad todavía no puede confirmarse. "
            f"Está programada para el "
            f"{descuento.fecha_programada:%d/%m/%Y}."
        )

    estado_anterior = descuento.estado
    descuento.estado = (
        DescuentoProgramadoInfonavit.Estado.CONFIRMADO
    )
    descuento.gestionado_por = usuario
    descuento.gestionado_en = timezone.now()
    descuento.observaciones = observaciones or ""

    descuento.save(
        update_fields=[
            "estado",
            "gestionado_por",
            "gestionado_en",
            "observaciones",
            "actualizado_en",
        ]
    )
    desactivar_notificaciones_descuentos([descuento.pk])

    registrar_evento_rrhh(
        accion="DESCUENTO_INFONAVIT_CONFIRMADO",
        descripcion="Se confirmó una parcialidad programada de Infonavit.",
        entidad_tipo="DescuentoProgramadoInfonavit",
        entidad_id=descuento.pk,
        entidad_etiqueta=f"Parcialidad Infonavit {descuento.pk}",
        actor=usuario,
        antes={"estado": {"codigo": estado_anterior}},
        despues={"estado": {"codigo": descuento.estado}},
        referencias={
            "descuento_infonavit_id": descuento.pk,
            "aviso_infonavit_id": descuento.aviso_id,
        },
        clave_deduplicacion=f"rrhh:infonavit:descuento:{descuento.pk}:confirmado",
    )

    return descuento


@transaction.atomic
def omitir_descuento_programado(
    *,
    descuento,
    usuario,
    observaciones,
):
    descuento = (
        DescuentoProgramadoInfonavit.objects
        .select_for_update()
        .get(pk=descuento.pk)
    )

    if (
        descuento.estado
        != DescuentoProgramadoInfonavit.Estado.PENDIENTE
    ):
        raise ValidationError(
            "Solo se puede omitir un descuento pendiente."
        )

    if descuento.fecha_programada > timezone.localdate():
        raise ValidationError(
            "Esta parcialidad todavía no puede marcarse como omitida. "
            f"Está programada para el "
            f"{descuento.fecha_programada:%d/%m/%Y}."
        )

    observaciones = (observaciones or "").strip()

    if not observaciones:
        raise ValidationError(
            "Debes indicar por qué se omitió el descuento."
        )

    estado_anterior = descuento.estado
    descuento.estado = (
        DescuentoProgramadoInfonavit.Estado.OMITIDO
    )
    descuento.gestionado_por = usuario
    descuento.gestionado_en = timezone.now()
    descuento.observaciones = observaciones

    descuento.save(
        update_fields=[
            "estado",
            "gestionado_por",
            "gestionado_en",
            "observaciones",
            "actualizado_en",
        ]
    )
    desactivar_notificaciones_descuentos([descuento.pk])

    registrar_evento_rrhh(
        accion="DESCUENTO_INFONAVIT_OMITIDO",
        descripcion="Se omitió una parcialidad programada de Infonavit.",
        entidad_tipo="DescuentoProgramadoInfonavit",
        entidad_id=descuento.pk,
        entidad_etiqueta=f"Parcialidad Infonavit {descuento.pk}",
        actor=usuario,
        antes={"estado": {"codigo": estado_anterior}},
        despues={"estado": {"codigo": descuento.estado}},
        referencias={
            "descuento_infonavit_id": descuento.pk,
            "aviso_infonavit_id": descuento.aviso_id,
        },
        metadatos={"motivo_registrado": True},
        clave_deduplicacion=f"rrhh:infonavit:descuento:{descuento.pk}:omitido",
    )

    return descuento

@transaction.atomic
def sincronizar_declaracion_trabajador(trabajador, *, actor=None):
    """Crea el expediente inicial sin cerrar ni borrar historiales existentes."""
    trabajador = Trabajador.objects.select_for_update().get(pk=trabajador.pk)
    if not trabajador.tiene_credito_infonavit:
        return None, False

    credito = (
        CreditoInfonavit.objects.select_for_update()
        .filter(trabajador=trabajador, estado__in=ESTADOS_CREDITO_ABIERTO)
        .first()
    )
    if credito:
        if not credito.numero_credito and trabajador.numero_credito_infonavit:
            credito.numero_credito = trabajador.numero_credito_infonavit
            credito.save(update_fields=['numero_credito', 'actualizado_en'])
        return credito, False

    credito = CreditoInfonavit.objects.create(
        trabajador=trabajador,
        numero_credito=trabajador.numero_credito_infonavit,
        fecha_declaracion=timezone.localdate(),
    )
    registrar_evento_rrhh(
        accion="CREDITO_INFONAVIT_DECLARADO",
        descripcion="Se abrió un expediente operativo de Infonavit.",
        entidad_tipo="CreditoInfonavit", entidad_id=credito.pk,
        entidad_etiqueta=f"Crédito Infonavit {credito.pk}", actor=actor,
        despues={"estado": {"codigo": credito.estado}},
        referencias={"credito_infonavit_id": credito.pk,
                     "trabajador_id": trabajador.pk},
        clave_deduplicacion=f"rrhh:infonavit:credito:{credito.pk}:declarado",
    )
    return credito, True


@transaction.atomic
def verificar_credito_infonavit(*, credito, numero_credito, fecha_verificacion, usuario, observaciones=''):
    credito = CreditoInfonavit.objects.select_for_update().get(pk=credito.pk)
    if credito.estado in [CreditoInfonavit.Estado.SUSPENDIDO, CreditoInfonavit.Estado.FINALIZADO]:
        raise ValidationError('No se puede verificar un expediente suspendido o finalizado.')

    estado_anterior = credito.estado
    credito.numero_credito = numero_credito
    credito.verificado_portal = True
    credito.fecha_verificacion = fecha_verificacion
    credito.verificado_por = usuario
    credito.observaciones = observaciones
    if credito.estado == CreditoInfonavit.Estado.DECLARADO:
        credito.estado = CreditoInfonavit.Estado.VERIFICADO
    credito.save()

    trabajador = Trabajador.objects.select_for_update().get(pk=credito.trabajador_id)
    trabajador.tiene_credito_infonavit = True
    trabajador.numero_credito_infonavit = credito.numero_credito
    trabajador.save(update_fields=[
        'tiene_credito_infonavit', 'numero_credito_infonavit', 'actualizado_en'
    ])
    registrar_evento_rrhh(
        accion="CREDITO_INFONAVIT_VERIFICADO",
        descripcion="Se verificó un expediente de Infonavit en el portal.",
        entidad_tipo="CreditoInfonavit", entidad_id=credito.pk,
        entidad_etiqueta=f"Crédito Infonavit {credito.pk}", actor=usuario,
        antes={"estado": {"codigo": estado_anterior}},
        despues={"estado": {"codigo": credito.estado}},
        referencias={"credito_infonavit_id": credito.pk,
                     "trabajador_id": credito.trabajador_id},
        clave_deduplicacion=f"rrhh:infonavit:credito:{credito.pk}:verificado",
    )
    return credito


@transaction.atomic
def registrar_aviso_infonavit(*, credito, usuario, datos):
    """
    Registra un nuevo aviso Infonavit y actualiza su calendario.

    Reglas:
    - El crédito debe estar verificado.
    - El aviso anterior vigente queda SUSTITUIDO.
    - Los descuentos históricos CONFIRMADOS u OMITIDOS no se modifican.
    - Los PENDIENTES afectados por el nuevo aviso se cancelan.
    - RETENCION y MODIFICACION generan nuevo calendario quincenal.
    - SUSPENSION cancela pendientes y no genera calendario.
    """

    credito = (
        CreditoInfonavit.objects
        .select_for_update()
        .get(pk=credito.pk)
    )

    estado_credito_anterior = credito.estado
    if credito.estado == CreditoInfonavit.Estado.FINALIZADO:
        raise ValidationError(
            "No se pueden registrar avisos en un crédito finalizado."
        )

    if not credito.verificado_portal:
        raise ValidationError(
            "El crédito debe verificarse en el portal "
            "antes de registrar avisos."
        )

    # ============================================================
    # AVISOS VIGENTES ANTERIORES
    # ============================================================

    avisos_anteriores = list(
        AvisoInfonavit.objects
        .select_for_update()
        .filter(
            credito=credito,
            estado=AvisoInfonavit.Estado.VIGENTE,
        )
        .order_by("id")
    )

    # ============================================================
    # CREAR NUEVO AVISO
    # ============================================================

    aviso = AvisoInfonavit(
        credito=credito,
        registrado_por=usuario,
        estado=AvisoInfonavit.Estado.VIGENTE,
        **datos,
    )

    aviso.save()

    # ============================================================
    # CANCELAR CALENDARIOS ANTERIORES QUE YA NO APLICAN
    # ============================================================

    for aviso_anterior in avisos_anteriores:

        cancelar_descuentos_pendientes(
            aviso=aviso_anterior,
            usuario=usuario,
            desde_fecha=aviso.fecha_inicio_aplicacion,
            observaciones=(
                f"Cancelado por nuevo aviso Infonavit "
                f"#{aviso.pk} con aplicación desde "
                f"{aviso.fecha_inicio_aplicacion:%d/%m/%Y}."
            ),
        )

        aviso_anterior.estado = (
            AvisoInfonavit.Estado.SUSTITUIDO
        )

        aviso_anterior.save(
            update_fields=[
                "estado",
                "actualizado_en",
            ]
        )

    # ============================================================
    # ACTUALIZAR CRÉDITO / TRABAJADOR
    # ============================================================

    trabajador = (
        Trabajador.objects
        .select_for_update()
        .get(pk=credito.trabajador_id)
    )

    if aviso.tipo == AvisoInfonavit.Tipo.SUSPENSION:

        credito.estado = (
            CreditoInfonavit.Estado.SUSPENDIDO
        )

        trabajador.descuento_infonavit = None

        trabajador.save(
            update_fields=[
                "descuento_infonavit",
                "actualizado_en",
            ]
        )

        # Una suspensión no genera nuevas parcialidades.

    else:

        credito.estado = (
            CreditoInfonavit.Estado.ACTIVO
        )

        trabajador.descuento_infonavit = (
            aviso.descuento_quincenal
        )

        trabajador.save(
            update_fields=[
                "descuento_infonavit",
                "actualizado_en",
            ]
        )

        # RETENCION y MODIFICACION generan el nuevo calendario.
        generar_calendario_descuentos(aviso)

    credito.save(
        update_fields=[
            "estado",
            "actualizado_en",
        ]
    )

    registrar_evento_rrhh(
        accion="AVISO_INFONAVIT_REGISTRADO",
        descripcion="Se registró y aplicó un aviso operativo de Infonavit.",
        entidad_tipo="AvisoInfonavit", entidad_id=aviso.pk,
        entidad_etiqueta=f"Aviso Infonavit {aviso.pk}", actor=usuario,
        antes={"estado": {"codigo": estado_credito_anterior}},
        despues={"estado": {"codigo": credito.estado}},
        referencias={
            "credito_infonavit_id": credito.pk,
            "aviso_infonavit_id": aviso.pk,
            "trabajador_id": credito.trabajador_id,
            "avisos_sustituidos_ids": [item.pk for item in avisos_anteriores],
        },
        metadatos={
            "tipo_aviso": aviso.tipo,
            "descuentos_cancelados": sum(
                item.descuentos_programados.filter(
                    estado=DescuentoProgramadoInfonavit.Estado.CANCELADO
                ).count() for item in avisos_anteriores
            ),
            "descuentos_generados": aviso.descuentos_programados.count(),
        },
        clave_deduplicacion=f"rrhh:infonavit:aviso:{aviso.pk}:registrado",
    )

    return aviso

def sincronizar_notificaciones_descuentos_infonavit(
    *,
    hoy=None,
    dias_anticipacion=DIAS_ALERTA_INFONAVIT,
):
    """
    Sincroniza alertas del calendario Infonavit.

    - Crea una sola notificación por parcialidad.
    - No duplica al recargar el dashboard.
    - Escala la notificación cuando pasa de PRÓXIMA -> HOY -> VENCIDA.
    - Conserva el estado leída mientras la etapa no cambie.
    - Desactiva la notificación cuando la parcialidad deja de estar PENDIENTE.
    """

    if hoy is None:
        hoy = timezone.localdate()

    limite = hoy + timedelta(
        days=dias_anticipacion
    )

    pendientes = list(
        DescuentoProgramadoInfonavit.objects
        .filter(
            estado=(
                DescuentoProgramadoInfonavit
                .Estado
                .PENDIENTE
            ),
            fecha_programada__lte=limite,
        )
        .select_related(
            "aviso",
            "aviso__credito",
            "aviso__credito__trabajador",
        )
        .order_by(
            "fecha_programada",
            "id",
        )
    )

    ids_pendientes = {
        descuento.pk
        for descuento in pendientes
    }

    # ----------------------------------------------------------
    # DESACTIVAR ALERTAS DE PARCIALIDADES YA RESUELTAS
    # ----------------------------------------------------------

    notificaciones_existentes = (
        NotificacionSistema.objects
        .filter(
            modulo_destino=(
                NotificacionSistema
                .ModuloDestino
                .RRHH
            ),
            referencia_modelo=(
                REFERENCIA_NOTIFICACION_INFONAVIT
            ),
            activo=True,
        )
    )

    for notificacion in notificaciones_existentes:

        if (
            notificacion.referencia_id
            not in ids_pendientes
        ):
            notificacion.activo = False

            notificacion.save(
                update_fields=[
                    "activo",
                    "actualizado_en",
                ]
            )

    creadas = 0
    actualizadas = 0

    # ----------------------------------------------------------
    # CREAR / ACTUALIZAR ALERTAS ACTIVAS
    # ----------------------------------------------------------

    for descuento in pendientes:

        trabajador = (
            descuento
            .aviso
            .credito
            .trabajador
        )

        diferencia = (
            descuento.fecha_programada - hoy
        ).days

        if diferencia < 0:

            dias_vencido = abs(diferencia)

            titulo = (
                "Descuento Infonavit vencido"
            )

            mensaje = (
                f"{trabajador.nombre_completo}: "
                f"la parcialidad "
                f"#{descuento.numero_parcialidad} "
                f"por ${descuento.importe:.2f} "
                f"debió gestionarse el "
                f"{descuento.fecha_programada:%d/%m/%Y} "
                f"y lleva {dias_vencido} día(s) pendiente."
            )

            tipo = (
                NotificacionSistema
                .TipoNotificacion
                .ALERTA
            )

        elif diferencia == 0:

            titulo = (
                "Descuento Infonavit para hoy"
            )

            mensaje = (
                f"{trabajador.nombre_completo}: "
                f"hoy corresponde gestionar la parcialidad "
                f"#{descuento.numero_parcialidad} "
                f"por ${descuento.importe:.2f}."
            )

            tipo = (
                NotificacionSistema
                .TipoNotificacion
                .ALERTA
            )

        else:

            titulo = (
                "Próximo descuento Infonavit"
            )

            mensaje = (
                f"{trabajador.nombre_completo}: "
                f"la parcialidad "
                f"#{descuento.numero_parcialidad} "
                f"por ${descuento.importe:.2f} "
                f"está programada para el "
                f"{descuento.fecha_programada:%d/%m/%Y}. "
                f"Faltan {diferencia} día(s)."
            )

            tipo = (
                NotificacionSistema
                .TipoNotificacion
                .ADVERTENCIA
            )

        url_destino = (
            f"/recursos-humanos/infonavit/"
            f"{descuento.aviso.credito_id}/?embed=1"
        )

        notificacion, creada = NotificacionSistema.objects.get_or_create(
            modulo_destino=NotificacionSistema.ModuloDestino.RRHH,
            referencia_modelo=REFERENCIA_NOTIFICACION_INFONAVIT,
            referencia_id=descuento.pk,
            defaults={
                'titulo': titulo,
                'mensaje': mensaje,
                'tipo': tipo,
                'modulo_origen': 'RRHH',
                'url_destino': url_destino,
                'tab_id': (
                    f"rh-infonavit-"
                    f"{descuento.aviso.credito_id}"
                ),
                'tab_title': (
                    f"Infonavit - "
                    f"{trabajador.nombre_completo}"
                ),
                'tab_icon': 'bi-house-heart',
            },
        )

        if creada:
            creadas += 1
            continue

        etapa_cambio = (
            notificacion.titulo != titulo
        )

        notificacion.titulo = titulo
        notificacion.mensaje = mensaje
        notificacion.tipo = tipo
        notificacion.modulo_origen = "RRHH"
        notificacion.modulo_destino = (
            NotificacionSistema
            .ModuloDestino
            .RRHH
        )
        notificacion.url_destino = url_destino
        notificacion.tab_id = (
            f"rh-infonavit-"
            f"{descuento.aviso.credito_id}"
        )
        notificacion.tab_title = (
            f"Infonavit - "
            f"{trabajador.nombre_completo}"
        )
        notificacion.tab_icon = "bi-house-heart"
        notificacion.activo = True

        # Si pasó, por ejemplo, de "Próximo" a "Hoy",
        # vuelve a aparecer como pendiente de lectura.
        if etapa_cambio:
            notificacion.leida = False
            notificacion.fecha_leida = None

        notificacion.save(
            update_fields=[
                "titulo",
                "mensaje",
                "tipo",
                "modulo_origen",
                "modulo_destino",
                "url_destino",
                "tab_id",
                "tab_title",
                "tab_icon",
                "activo",
                "leida",
                "fecha_leida",
                "actualizado_en",
            ]
        )

        actualizadas += 1

    return {
        "creadas": creadas,
        "actualizadas": actualizadas,
        "activas": len(pendientes),
    }
