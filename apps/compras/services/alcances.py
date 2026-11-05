import uuid
from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import EventoOperativo, NotificacionSistema
from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo,
    registrar_politica_evento,
)
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from ..models import (
    DecisionAlcancePartidaCompra,
    HistorialValidacionAlcanceCompra,
    PartidaSolicitudCompra,
    SolicitudCompra,
    ValidacionAlcanceCompra,
)


registrar_politica_evento(
    "VALIDACION_ALCANCE_COMPRA_ENVIADA",
    referencias=("solicitud_id", "validacion_id"),
    metadatos=("version",),
)
registrar_politica_evento(
    "VALIDACION_ALCANCE_COMPRA_DECIDIDA",
    referencias=("solicitud_id", "validacion_id"),
    metadatos=("version", "decision", "partidas"),
)


def _decimal_cantidad(valor, campo):
    try:
        cantidad_original = Decimal(str(valor))
        if not cantidad_original.is_finite() or cantidad_original.as_tuple().exponent < -2:
            raise ValidationError({campo: "Indica una cantidad finita con máximo dos decimales."})
        cantidad = cantidad_original.quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({campo: "Indica una cantidad válida con máximo dos decimales."})
    if cantidad < 0:
        raise ValidationError({campo: "La cantidad debe ser finita y no negativa."})
    if cantidad >= Decimal("10000000000"):
        raise ValidationError({campo: "La cantidad excede el límite permitido."})
    return cantidad


def validacion_alcance_vigente(solicitud):
    if solicitud.flujo_comercial_version != SolicitudCompra.FlujoComercial.ALCANCE_V1:
        return None
    return solicitud.validaciones_alcance.filter(
        estado=ValidacionAlcanceCompra.Estado.AUTORIZADA,
    ).order_by("-version", "-pk").first()


def cantidades_autorizadas(solicitud):
    """Devuelve límites cotizables; None conserva el comportamiento histórico."""
    validacion = validacion_alcance_vigente(solicitud)
    if not validacion:
        return None if not solicitud.flujo_comercial_version else {}
    return dict(validacion.decisiones.values_list("partida_id", "cantidad_autorizada"))


def cantidad_objetivo_partida(partida):
    limites = cantidades_autorizadas(partida.solicitud)
    if limites is None:
        return partida.cantidad_solicitada
    return limites.get(partida.pk, Decimal("0"))


@transaction.atomic
def solicitar_validacion_alcance(*, solicitud_id, usuario, justificacion, clave_idempotencia):
    if not usuario_tiene_permiso(usuario, "COMPRAS", "editar"):
        raise PermissionDenied
    try:
        clave_idempotencia = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError):
        raise ValidationError("La clave de reintento no es válida.")
    justificacion = (justificacion or "").strip()
    if not justificacion:
        raise ValidationError("Indica por qué se solicita la validación del alcance.")

    solicitud = SolicitudCompra.objects.select_for_update().get(pk=solicitud_id, activo=True)
    existente = ValidacionAlcanceCompra.objects.filter(
        clave_idempotencia=clave_idempotencia,
    ).first()
    if existente:
        if (
            existente.solicitud_id != solicitud.pk
            or existente.solicitada_por_id != usuario.pk
            or existente.justificacion_revision != justificacion
        ):
            raise ValidationError("La clave de reintento corresponde a otra operación.")
        return existente, False
    if solicitud.estado not in {SolicitudCompra.Estado.REVISADA, SolicitudCompra.Estado.NO_PROCEDE}:
        raise ValidationError("Compras debe terminar la revisión de todas las partidas antes de enviarlas a Dirección.")
    if solicitud.partidas.filter(estado_revision=PartidaSolicitudCompra.EstadoRevision.PENDIENTE).exists():
        raise ValidationError("Todas las partidas deben tener una revisión de Compras.")
    pendiente = solicitud.validaciones_alcance.filter(
        estado=ValidacionAlcanceCompra.Estado.PENDIENTE,
    ).first()
    if pendiente:
        raise ValidationError("La solicitud ya tiene una validación de alcance pendiente.")

    anterior = solicitud.validaciones_alcance.filter(
        estado=ValidacionAlcanceCompra.Estado.AUTORIZADA,
    ).order_by("-version", "-pk").first()
    version = (solicitud.validaciones_alcance.aggregate(m=Max("version"))["m"] or 0) + 1
    validacion = ValidacionAlcanceCompra.objects.create(
        solicitud=solicitud,
        version=version,
        clave_idempotencia=clave_idempotencia,
        justificacion_revision=justificacion,
        solicitada_por=usuario,
        sustituye_a=anterior,
    )
    if anterior:
        anterior.estado = ValidacionAlcanceCompra.Estado.SUSTITUIDA
        anterior.save(update_fields=["estado", "actualizado_en"])
        HistorialValidacionAlcanceCompra.objects.create(
            validacion=anterior,
            accion=HistorialValidacionAlcanceCompra.Accion.SUSTITUIDA,
            actor=usuario,
            observaciones=f"Se solicitó la versión {version} del alcance.",
            metadatos={"version_sustituta": version},
        )
    HistorialValidacionAlcanceCompra.objects.create(
        validacion=validacion,
        accion=HistorialValidacionAlcanceCompra.Accion.ENVIADA,
        actor=usuario,
        observaciones=justificacion,
        metadatos={"version": version},
    )
    if solicitud.flujo_comercial_version != SolicitudCompra.FlujoComercial.ALCANCE_V1:
        solicitud.flujo_comercial_version = SolicitudCompra.FlujoComercial.ALCANCE_V1
        solicitud.save(update_fields=["flujo_comercial_version", "actualizado_en"])
    registrar_evento_operativo(
        modulo="COMPRAS",
        accion="VALIDACION_ALCANCE_COMPRA_ENVIADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Compras presentó a Dirección el alcance previo a cotizaciones.",
        entidad_tipo="compras.ValidacionAlcanceCompra",
        entidad_id=validacion.pk,
        entidad_etiqueta=validacion.folio,
        actor=usuario,
        referencias={"solicitud_id": solicitud.pk, "validacion_id": validacion.pk},
        metadatos={"version": version},
        clave_deduplicacion=f"compras:alcance:envio:{validacion.pk}",
        origen=EventoOperativo.Origen.WEB,
    )
    notificar_evento_flujo(
        evento="VALIDACION_ALCANCE_COMPRA_SOLICITADA",
        referencia_id=validacion.pk,
        titulo="Alcance de compra pendiente",
        mensaje=f"{solicitud.folio} requiere validar materiales y cantidades antes de cotizar.",
        modulo_origen="COMPRAS",
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino=reverse("direccion:validacion_alcance_compra_detalle", args=[validacion.pk]) + "?embed=1",
        tab_id=f"direccion-alcance-compra-{validacion.pk}",
        tab_title=f"Alcance - {solicitud.folio}",
        tab_icon="bi-clipboard-check",
    )
    return validacion, True


def _normalizar_decisiones(validacion, decisiones, usuario, *, validar_restricciones=True):
    partidas = list(
        validacion.solicitud.partidas.select_for_update().order_by("orden", "pk")
    )
    por_id = {partida.pk: partida for partida in partidas}
    recibidas = {}
    for datos in decisiones or []:
        try:
            partida_id = int(datos.get("partida_id"))
        except (TypeError, ValueError):
            raise ValidationError("Una decisión contiene una partida inválida.")
        if partida_id in recibidas:
            raise ValidationError("Cada partida debe decidirse una sola vez.")
        partida = por_id.get(partida_id)
        if not partida:
            raise ValidationError("Una partida no pertenece a la solicitud presentada.")
        autorizada = _decimal_cantidad(datos.get("cantidad_autorizada"), "cantidad_autorizada")
        if autorizada > partida.cantidad_solicitada:
            raise ValidationError(
                f"La partida {partida.orden} excede la cantidad originalmente solicitada."
            )
        if partida.estado_revision != PartidaSolicitudCompra.EstadoRevision.PROCEDE and autorizada:
            raise ValidationError(
                f"La partida {partida.orden} no procede según Compras y no puede autorizarse para cotizar."
            )
        excluida = partida.cantidad_solicitada - autorizada
        if autorizada == partida.cantidad_solicitada:
            resolucion = DecisionAlcancePartidaCompra.Resolucion.AUTORIZAR_TOTAL
        elif autorizada == 0:
            resolucion = DecisionAlcancePartidaCompra.Resolucion.EXCLUIR
        else:
            resolucion = DecisionAlcancePartidaCompra.Resolucion.AUTORIZAR_PARCIAL
        decision = DecisionAlcancePartidaCompra(
            validacion=validacion,
            partida=partida,
            resolucion=resolucion,
            cantidad_solicitada_snapshot=partida.cantidad_solicitada,
            cantidad_autorizada=autorizada,
            cantidad_excluida=excluida,
            tratamiento_exclusion=(datos.get("tratamiento_exclusion") or "").strip(),
            justificacion=(datos.get("justificacion") or "").strip(),
            decidida_por=usuario,
        )
        # En un reintento idempotente las filas ya existen: se revalidan campos
        # y reglas funcionales, pero no se vuelve a validar la unicidad contra
        # la misma decisión persistida.
        decision.full_clean(validate_constraints=validar_restricciones)
        recibidas[partida_id] = decision
    if set(recibidas) != set(por_id):
        faltantes = [str(p.orden) for p in partidas if p.pk not in recibidas]
        raise ValidationError(
            "Todas las partidas requieren una decisión explícita. Faltan: " + ", ".join(faltantes)
        )
    return list(recibidas.values())


@transaction.atomic
def decidir_validacion_alcance(*, validacion_id, usuario, decision, observaciones,
                               clave_idempotencia, decisiones=None):
    if not usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        raise PermissionDenied
    try:
        clave_idempotencia = uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError):
        raise ValidationError("La clave de reintento no es válida.")
    validacion = ValidacionAlcanceCompra.objects.select_for_update().select_related(
        "solicitud"
    ).get(pk=validacion_id)
    if decision not in {"AUTORIZAR", "DEVOLVER"}:
        raise ValidationError("La decisión de alcance no es válida.")
    if validacion.clave_decision_idempotencia == clave_idempotencia:
        estado_esperado = (
            ValidacionAlcanceCompra.Estado.AUTORIZADA
            if decision == "AUTORIZAR" else ValidacionAlcanceCompra.Estado.DEVUELTA
        )
        if (
            validacion.decidida_por_id != usuario.pk
            or validacion.estado != estado_esperado
            or validacion.decision_observaciones != (observaciones or "").strip()
        ):
            raise ValidationError("La clave de reintento corresponde a una decisión diferente.")
        if decision == "AUTORIZAR":
            normalizadas = _normalizar_decisiones(
                validacion, decisiones, usuario, validar_restricciones=False,
            )
            registradas = {
                item.partida_id: (
                    item.cantidad_autorizada, item.tratamiento_exclusion, item.justificacion,
                )
                for item in validacion.decisiones.all()
            }
            recibidas = {
                item.partida_id: (
                    item.cantidad_autorizada, item.tratamiento_exclusion, item.justificacion,
                )
                for item in normalizadas
            }
            if recibidas != registradas:
                raise ValidationError("La clave de reintento corresponde a cantidades diferentes.")
        return validacion, False
    if ValidacionAlcanceCompra.objects.filter(
        clave_decision_idempotencia=clave_idempotencia,
    ).exclude(pk=validacion.pk).exists():
        raise ValidationError("La clave de reintento corresponde a otra decisión.")
    if validacion.estado != ValidacionAlcanceCompra.Estado.PENDIENTE:
        raise ValidationError("Esta versión de alcance ya no está pendiente.")
    observaciones = (observaciones or "").strip()
    if decision == "DEVOLVER":
        if not observaciones:
            raise ValidationError("Indica qué aclaración requiere Dirección.")
        validacion.estado = ValidacionAlcanceCompra.Estado.DEVUELTA
        accion = HistorialValidacionAlcanceCompra.Accion.DEVUELTA
        descripcion = "Dirección devolvió el alcance para aclaración."
        total_partidas = 0
    elif decision == "AUTORIZAR":
        normalizadas = _normalizar_decisiones(validacion, decisiones, usuario)
        for item in normalizadas:
            item.save()
        validacion.estado = ValidacionAlcanceCompra.Estado.AUTORIZADA
        accion = HistorialValidacionAlcanceCompra.Accion.AUTORIZADA
        descripcion = "Dirección autorizó el alcance que Compras puede cotizar."
        total_partidas = len(normalizadas)
    validacion.decidida_por = usuario
    validacion.decidida_en = timezone.now()
    validacion.decision_observaciones = observaciones
    validacion.clave_decision_idempotencia = clave_idempotencia
    validacion.save(update_fields=[
        "estado", "decidida_por", "decidida_en", "decision_observaciones",
        "clave_decision_idempotencia", "actualizado_en",
    ])
    HistorialValidacionAlcanceCompra.objects.create(
        validacion=validacion,
        accion=accion,
        actor=usuario,
        observaciones=observaciones,
        metadatos={"version": validacion.version, "partidas": total_partidas},
    )
    registrar_evento_operativo(
        modulo="COMPRAS",
        accion="VALIDACION_ALCANCE_COMPRA_DECIDIDA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion=descripcion,
        entidad_tipo="compras.ValidacionAlcanceCompra",
        entidad_id=validacion.pk,
        entidad_etiqueta=validacion.folio,
        actor=usuario,
        referencias={"solicitud_id": validacion.solicitud_id, "validacion_id": validacion.pk},
        metadatos={
            "version": validacion.version,
            "decision": decision,
            "partidas": total_partidas,
        },
        clave_deduplicacion=f"compras:alcance:decision:{validacion.pk}:{clave_idempotencia}",
        origen=EventoOperativo.Origen.WEB,
    )
    resolver_evento_flujo(
        evento="VALIDACION_ALCANCE_COMPRA_SOLICITADA",
        referencia_id=validacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    notificar_evento_flujo(
        evento="VALIDACION_ALCANCE_COMPRA_RESUELTA",
        referencia_id=validacion.pk,
        titulo="Dirección resolvió el alcance de compra",
        mensaje=f"{validacion.solicitud.folio}: {validacion.get_estado_display()}.",
        modulo_origen="DIRECCION",
        modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
        url_destino=reverse("compras:validacion_alcance_detalle", args=[validacion.pk]) + "?embed=1",
        tab_id=f"compras-alcance-{validacion.pk}",
        tab_title=f"Alcance - {validacion.solicitud.folio}",
        tab_icon="bi-clipboard-check",
    )
    return validacion, True
