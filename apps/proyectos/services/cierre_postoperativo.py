from dataclasses import dataclass

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Subquery
from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.ventas.models import Cotizacion

from ..models import AutorizacionFacturacionPostoperativa
from . import auditoria_postoperativa  # noqa: F401
from .evaluacion_facturacion import evaluar_preparacion_autorizacion


@dataclass(frozen=True)
class CandidatoCierrePostoperativo:
    cotizacion: Cotizacion
    evaluacion: object
    autorizacion: AutorizacionFacturacionPostoperativa | None

    @property
    def estado_proyectos(self):
        if not self.autorizacion:
            return AutorizacionFacturacionPostoperativa.Estado.PENDIENTE
        return self.autorizacion.estado_proyectos

    @property
    def estado_cierre_tecnico(self):
        if not self.autorizacion:
            return AutorizacionFacturacionPostoperativa.Estado.PENDIENTE
        return self.autorizacion.estado_cierre_tecnico

    @property
    def estado_direccion(self):
        if not self.autorizacion:
            return AutorizacionFacturacionPostoperativa.Estado.PENDIENTE
        return self.autorizacion.estado_direccion


def _ultimas_cotizaciones_aceptadas():
    ultima_pk = (
        Cotizacion.objects.filter(consecutivo=OuterRef("consecutivo"))
        .order_by("-version", "-pk")
        .values("pk")[:1]
    )
    return (
        Cotizacion.objects.exclude(consecutivo__isnull=True)
        .filter(pk=Subquery(ultima_pk), activo=True, estado=Cotizacion.EstadoCotizacion.ACEPTADA)
        .select_related("cliente", "expediente", "expediente__cotizador_responsable")
        .order_by("-actualizado_en", "-pk")
    )


def candidatos_revision_proyectos():
    salida = []
    for cotizacion in _ultimas_cotizaciones_aceptadas():
        evaluacion = evaluar_preparacion_autorizacion(cotizacion.pk)
        autorizacion = getattr(cotizacion, "autorizacion_facturacion_postoperativa", None)
        if evaluacion.preparada_para_revision or autorizacion is not None:
            salida.append(CandidatoCierrePostoperativo(cotizacion, evaluacion, autorizacion))
    return salida


def candidatos_autorizacion_direccion():
    """Las visitas listas llegan directamente a Direccion, sin aprobar Proyectos."""
    salida = []
    for cotizacion in _ultimas_cotizaciones_aceptadas():
        evaluacion = evaluar_preparacion_autorizacion(cotizacion.pk)
        autorizacion = getattr(cotizacion, "autorizacion_facturacion_postoperativa", None)
        if evaluacion.preparada_para_revision or autorizacion is not None:
            salida.append(CandidatoCierrePostoperativo(cotizacion, evaluacion, autorizacion))
    return salida


def obtener_candidato(cotizacion_id):
    cotizacion = Cotizacion.objects.select_related("cliente", "expediente").get(pk=cotizacion_id)
    return CandidatoCierrePostoperativo(
        cotizacion,
        evaluar_preparacion_autorizacion(cotizacion.pk),
        getattr(cotizacion, "autorizacion_facturacion_postoperativa", None),
    )


def _cotizacion_ultima_bloqueada(cotizacion_id):
    referencia = Cotizacion.objects.filter(pk=cotizacion_id).values("consecutivo").first()
    if not referencia or not referencia["consecutivo"]:
        raise ValidationError("La cotizacion no pertenece a una cadena comercial estable.")
    cadena = list(
        Cotizacion.objects.select_for_update()
        .filter(consecutivo=referencia["consecutivo"])
        .order_by("-version", "-pk")
    )
    if not cadena or cadena[0].pk != cotizacion_id:
        raise ValidationError("Existe una version comercial posterior; revisa la cadena vigente.")
    cotizacion = cadena[0]
    if not cotizacion.activo or cotizacion.estado != Cotizacion.EstadoCotizacion.ACEPTADA:
        raise ValidationError("La ultima version debe estar activa y aceptada por el cliente.")
    return cotizacion


def _registrar_auditoria(accion, actor, autorizacion, antes, decision):
    registrar_evento_operativo(
        modulo="PROYECTOS" if "PROYECTOS" in accion else "DIRECCION",
        accion=accion,
        resultado="EXITOSO",
        descripcion=(
            "Proyectos registro su decision postoperativa para facturacion."
            if "PROYECTOS" in accion
            else "Direccion registro la autorizacion final postoperativa."
        ),
        actor=actor,
        entidad_tipo="proyectos.AutorizacionFacturacionPostoperativa",
        entidad_id=autorizacion.pk,
        entidad_etiqueta=autorizacion.cotizacion.folio_presentacion,
        expediente_id=autorizacion.cotizacion.expediente_id,
        antes={"estado": antes},
        despues={
            "estado": {
                "proyectos": autorizacion.estado_proyectos,
                "direccion": autorizacion.estado_direccion,
            }
        },
        referencias={
            "autorizacion_id": autorizacion.pk,
            "cotizacion_id": autorizacion.cotizacion_id,
            "consecutivo_cadena": autorizacion.consecutivo_cadena,
            "expediente_id": autorizacion.cotizacion.expediente_id,
        },
        metadatos={"decision": decision},
        clave_deduplicacion=(
            f"postoperativo:{autorizacion.pk}:{accion}:{autorizacion.actualizada_en.isoformat()}"
        ),
    )


def _exigir_cadena_no_vinculada(consecutivo):
    # Importacion diferida para evitar dependencias circulares Proyectos/Finanzas.
    from django.apps import apps
    expediente = apps.get_model("finanzas", "ExpedienteFacturacion")
    if expediente.objects.filter(cotizacion_consecutivo=consecutivo).exists():
        raise ValidationError("La cadena ya tiene una prefactura vinculada; no puede modificarse el cierre postoperativo.")


def decidir_revision_proyectos(*, actor, cotizacion_id, decision, observaciones=""):
    """API historica cerrada: Proyectos no emite decisiones fiscales finales."""
    raise PermissionDenied(
        "La revision postoperativa final corresponde exclusivamente a Direccion. "
        "Proyectos mantiene el seguimiento operativo y sus registros historicos."
    )


@transaction.atomic
def decidir_cierre_tecnico_direccion(*, actor, cotizacion_id, decision, observaciones=""):
    """Primer acto ejecutivo: confirma cierre tecnico, sin aprobar factura."""
    if not usuario_tiene_permiso(actor, "DIRECCION", "autorizar"):
        raise PermissionDenied("Se requiere facultad de autorizacion de Direccion.")
    decision = str(decision or "").strip().upper()
    if decision not in {"APROBAR", "RECHAZAR"}:
        raise ValidationError("Selecciona una decision valida para el cierre tecnico.")
    observaciones = str(observaciones or "").strip()
    if decision == "RECHAZAR" and not observaciones:
        raise ValidationError("Explica por que no se confirma el cierre tecnico.")

    cotizacion = _cotizacion_ultima_bloqueada(cotizacion_id)
    _exigir_cadena_no_vinculada(cotizacion.consecutivo)
    evaluacion = evaluar_preparacion_autorizacion(cotizacion.pk)
    if decision == "APROBAR" and not evaluacion.preparada_para_revision:
        raise ValidationError(list(evaluacion.bloqueos))
    autorizacion = (
        AutorizacionFacturacionPostoperativa.objects.select_for_update()
        .filter(consecutivo_cadena=cotizacion.consecutivo)
        .first()
    )
    if autorizacion and autorizacion.cotizacion_id != cotizacion.pk:
        raise ValidationError("La cadena conserva autorizacion de otra version comercial.")
    if not autorizacion:
        autorizacion = AutorizacionFacturacionPostoperativa(
            cotizacion=cotizacion, consecutivo_cadena=cotizacion.consecutivo
        )
    if autorizacion.estado_cierre_tecnico != autorizacion.Estado.PENDIENTE:
        raise ValidationError("El cierre tecnico ya fue decidido; no es posible sobrescribirlo.")
    if autorizacion.estado_direccion != autorizacion.Estado.PENDIENTE:
        raise ValidationError(
            "La cadena conserva una decision fiscal historica de Direccion. "
            "Requiere revision administrativa antes de otro cierre."
        )
    anterior = autorizacion.estado_cierre_tecnico
    autorizacion.estado_cierre_tecnico = (
        autorizacion.Estado.APROBADA if decision == "APROBAR" else autorizacion.Estado.RECHAZADA
    )
    autorizacion.confirmado_por_direccion = actor
    autorizacion.confirmado_en_direccion = timezone.now()
    autorizacion.observaciones_cierre_tecnico = observaciones
    autorizacion.evidencia_cierre_tecnico = evaluacion.evidencias
    try:
        autorizacion.save()
    except IntegrityError as exc:
        raise ValidationError("Otro usuario registro el cierre; actualiza la pantalla.") from exc

    registrar_evento_operativo(
        modulo="DIRECCION",
        accion="CIERRE_TECNICO_DIRECCION_DECIDIDO",
        resultado="EXITOSO",
        descripcion="Direccion registro su decision de cierre tecnico final.",
        actor=actor,
        entidad_tipo="proyectos.AutorizacionFacturacionPostoperativa",
        entidad_id=autorizacion.pk,
        entidad_etiqueta=cotizacion.folio_presentacion,
        expediente_id=cotizacion.expediente_id,
        antes={"estado": {"cierre_tecnico": anterior}},
        despues={"estado": {"cierre_tecnico": autorizacion.estado_cierre_tecnico}},
        referencias={
            "autorizacion_id": autorizacion.pk,
            "cotizacion_id": cotizacion.pk,
            "consecutivo_cadena": cotizacion.consecutivo,
            "expediente_id": cotizacion.expediente_id,
        },
        metadatos={"decision": decision},
        clave_deduplicacion=(
            f"postoperativo:cierre-tecnico:{autorizacion.pk}:"
            f"{autorizacion.actualizada_en.isoformat()}"
        ),
    )
    resolver_evento_flujo(
        evento="CIERRE_TECNICO_DIRECCION",
        referencia_id=cotizacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    return autorizacion


@transaction.atomic
def decidir_autorizacion_direccion(*, actor, cotizacion_id, decision, observaciones=""):
    """Segundo acto ejecutivo: habilita la fase fiscal, nunca el cobro o CFDI."""
    if not usuario_tiene_permiso(actor, "DIRECCION", "autorizar"):
        raise PermissionDenied("Se requiere facultad de autorizacion de Direccion.")
    decision = str(decision or "").strip().upper()
    if decision not in {"APROBAR", "RECHAZAR"}:
        raise ValidationError("Selecciona una decision valida para facturacion.")
    observaciones = str(observaciones or "").strip()
    if decision == "RECHAZAR" and not observaciones:
        raise ValidationError("El rechazo de la autorizacion requiere una justificacion.")

    cotizacion = _cotizacion_ultima_bloqueada(cotizacion_id)
    _exigir_cadena_no_vinculada(cotizacion.consecutivo)
    autorizacion = (
        AutorizacionFacturacionPostoperativa.objects.select_for_update()
        .filter(cotizacion=cotizacion).first()
    )
    if not autorizacion or autorizacion.estado_cierre_tecnico != autorizacion.Estado.APROBADA:
        raise ValidationError("Direccion debe confirmar primero el cierre tecnico final.")
    if autorizacion.estado_direccion != autorizacion.Estado.PENDIENTE:
        raise ValidationError("La autorizacion para facturar ya fue decidida; no se puede sobrescribir.")
    evaluacion = evaluar_preparacion_autorizacion(cotizacion.pk)
    if decision == "APROBAR" and not evaluacion.preparada_para_revision:
        raise ValidationError(list(evaluacion.bloqueos))
    antes = {
        "proyectos": autorizacion.estado_proyectos,
        "direccion": autorizacion.estado_direccion,
    }
    autorizacion.estado_direccion = (
        autorizacion.Estado.APROBADA if decision == "APROBAR" else autorizacion.Estado.RECHAZADA
    )
    autorizacion.autorizada_por_direccion = actor
    autorizacion.autorizada_en_direccion = timezone.now()
    autorizacion.observaciones_direccion = observaciones
    autorizacion.save()
    _registrar_auditoria(
        "CIERRE_POSTOPERATIVO_DIRECCION_DECIDIDO", actor, autorizacion, antes, decision
    )
    resolver_evento_flujo(
        evento="CIERRE_POSTOPERATIVO_DIRECCION",
        referencia_id=cotizacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    if decision == "APROBAR":
        notificar_evento_flujo(
            evento="COTIZACION_LISTA_PREFACTURA",
            referencia_id=cotizacion.pk,
            titulo="Direccion autorizo la preparacion fiscal",
            mensaje=(
                f"{cotizacion.folio_presentacion} tiene cierre tecnico confirmado y "
                "autorizacion para facturar. Validar datos fiscales antes de prefacturar."
            ),
            modulo_origen="DIRECCION",
            modulo_destino=NotificacionSistema.ModuloDestino.FINANZAS,
            url_destino=f"{reverse('finanzas:index')}?embed=1",
            tab_id="finanzas-dashboard",
            tab_title="Finanzas",
            tab_icon="bi-receipt",
            reactivar_si_resuelta=True,
        )
    return autorizacion


@transaction.atomic
def reabrir_decision_direccion(*, actor, cotizacion_id, etapa, motivo):
    """Reabre solo una decision rechazada, conservando su historial en auditoria."""
    if not usuario_tiene_permiso(actor, "DIRECCION", "autorizar"):
        raise PermissionDenied("Se requiere autorizacion de Direccion.")
    etapa = str(etapa or "").strip().upper()
    motivo = str(motivo or "").strip()
    if etapa not in {"CIERRE_TECNICO", "FACTURACION"}:
        raise ValidationError("Etapa de reapertura no valida.")
    if not motivo:
        raise ValidationError("Explica por que se requiere una nueva revision.")
    cotizacion = _cotizacion_ultima_bloqueada(cotizacion_id)
    _exigir_cadena_no_vinculada(cotizacion.consecutivo)
    autorizacion = (
        AutorizacionFacturacionPostoperativa.objects.select_for_update()
        .filter(cotizacion=cotizacion).first()
    )
    if not autorizacion:
        raise ValidationError("No hay una decision previa que se pueda reabrir.")
    if etapa == "CIERRE_TECNICO":
        if autorizacion.estado_cierre_tecnico != autorizacion.Estado.RECHAZADA:
            raise ValidationError("Solo puede reabrirse un cierre tecnico rechazado.")
        if autorizacion.estado_direccion != autorizacion.Estado.PENDIENTE:
            raise ValidationError("Existe una decision fiscal que impide reabrir el cierre.")
        estado_anterior = autorizacion.estado_cierre_tecnico
        observacion_anterior = autorizacion.observaciones_cierre_tecnico
        responsable_anterior = autorizacion.confirmado_por_direccion_id
        fecha_anterior = autorizacion.confirmado_en_direccion
        autorizacion.estado_cierre_tecnico = autorizacion.Estado.PENDIENTE
        autorizacion.confirmado_por_direccion = None
        autorizacion.confirmado_en_direccion = None
        autorizacion.observaciones_cierre_tecnico = ""
        autorizacion.evidencia_cierre_tecnico = {}
    else:
        if (autorizacion.estado_cierre_tecnico != autorizacion.Estado.APROBADA
                or autorizacion.estado_direccion != autorizacion.Estado.RECHAZADA):
            raise ValidationError("Solo puede reabrirse una facturacion rechazada con cierre confirmado.")
        estado_anterior = autorizacion.estado_direccion
        observacion_anterior = autorizacion.observaciones_direccion
        responsable_anterior = autorizacion.autorizada_por_direccion_id
        fecha_anterior = autorizacion.autorizada_en_direccion
        autorizacion.estado_direccion = autorizacion.Estado.PENDIENTE
        autorizacion.autorizada_por_direccion = None
        autorizacion.autorizada_en_direccion = None
        autorizacion.observaciones_direccion = ""

    autorizacion.save()
    registrar_evento_operativo(
        modulo="DIRECCION",
        accion="CIERRE_DIRECCION_REABIERTO",
        resultado="EXITOSO",
        descripcion="Direccion reabrio formalmente una decision rechazada.",
        actor=actor,
        entidad_tipo="proyectos.AutorizacionFacturacionPostoperativa",
        entidad_id=autorizacion.pk,
        entidad_etiqueta=cotizacion.folio_presentacion,
        expediente_id=cotizacion.expediente_id,
        antes={"estado": {"etapa": etapa, "codigo": estado_anterior}},
        despues={"estado": {"etapa": etapa, "codigo": "PENDIENTE"}},
        referencias={
            "autorizacion_id": autorizacion.pk,
            "cotizacion_id": cotizacion.pk,
            "consecutivo_cadena": cotizacion.consecutivo,
            "expediente_id": cotizacion.expediente_id,
        },
        metadatos={
            "motivo": motivo,
            "observacion_previa": observacion_anterior,
            "responsable_anterior": responsable_anterior,
            "fecha_anterior": str(fecha_anterior) if fecha_anterior else "",
        },
        clave_deduplicacion=(
            f"postoperativo:reapertura:{autorizacion.pk}:"
            f"{autorizacion.actualizada_en.isoformat()}"
        ),
    )
    return autorizacion


from apps.sistema.services.auditoria_operativa import registrar_politica_evento

for accion in (
    "CIERRE_POSTOPERATIVO_PROYECTOS_DECIDIDO",
    "CIERRE_POSTOPERATIVO_DIRECCION_DECIDIDO",
):
    registrar_politica_evento(
        accion,
        antes=("estado",), despues=("estado",),
        referencias=("autorizacion_id", "cotizacion_id", "consecutivo_cadena", "expediente_id"),
        metadatos=("decision",),
        anidados={
            "antes": {"estado": ("proyectos", "direccion")},
            "despues": {"estado": ("proyectos", "direccion")},
        },
    )

registrar_politica_evento(
    "CIERRE_TECNICO_DIRECCION_DECIDIDO",
    antes=("estado",), despues=("estado",),
    referencias=("autorizacion_id", "cotizacion_id", "consecutivo_cadena", "expediente_id"),
    metadatos=("decision",),
    anidados={
        "antes": {"estado": ("cierre_tecnico",)},
        "despues": {"estado": ("cierre_tecnico",)},
    },
)

registrar_politica_evento(
    "CIERRE_DIRECCION_REABIERTO",
    antes=("estado",), despues=("estado",),
    referencias=("autorizacion_id", "cotizacion_id", "consecutivo_cadena", "expediente_id"),
    metadatos=("motivo", "observacion_previa", "responsable_anterior", "fecha_anterior"),
    anidados={
        "antes": {"estado": ("etapa", "codigo")},
        "despues": {"estado": ("etapa", "codigo")},
    },
)
