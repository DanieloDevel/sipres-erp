"""Servicios transaccionales del catálogo de emisores fiscales."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.sistema.services.permisos_service import (
    roles_efectivos_perfil, usuario_tiene_permiso,
)

from ..models import (
    ConfiguracionFiscalEmisor, EmisorFiscal, HistorialConfiguracionFiscalEmisor,
)
from ..permissions import (
    ACCION_ADMINISTRAR_CONFIGURACION_FISCAL, ACCION_ADMINISTRAR_EMISORES,
    ACCION_VER, MODULO_FINANZAS, ROL_REPRESENTANTE_LEGAL,
)
from . import auditoria  # noqa: F401: registra políticas al importar el servicio


def _perfil_activo(user):
    perfil = getattr(user, "perfil_sistema", None)
    return perfil if user and user.is_authenticated and user.is_active and perfil and perfil.activo else None


def es_representante_legal(user):
    perfil = _perfil_activo(user)
    return bool(perfil and any(rol.clave == ROL_REPRESENTANTE_LEGAL for rol in roles_efectivos_perfil(perfil)))


def _superusuario_tecnico_activo(user):
    """Acceso administrativo de un superusuario real, sin suplantar roles."""
    return bool(
        user and user.is_authenticated and user.is_active and user.is_superuser
    )


def puede_administrar_emisores(user):
    return _superusuario_tecnico_activo(user) or (
        es_representante_legal(user) and usuario_tiene_permiso(
            user, MODULO_FINANZAS, ACCION_ADMINISTRAR_EMISORES,
        )
    )


def puede_administrar_configuracion(user):
    return _superusuario_tecnico_activo(user) or (
        es_representante_legal(user) and usuario_tiene_permiso(
            user, MODULO_FINANZAS, ACCION_ADMINISTRAR_CONFIGURACION_FISCAL,
        )
    )


def emisores_activos_para_seleccion(user):
    """Catálogo común: sin asignaciones por usuario o restricciones por RFC."""
    if not usuario_tiene_permiso(user, MODULO_FINANZAS, ACCION_VER):
        raise PermissionDenied("No cuentas con acceso de consulta a Finanzas.")
    return EmisorFiscal.objects.filter(
        activo=True,
        configuraciones__estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
    ).select_related("empresa").prefetch_related("configuraciones").distinct()


def _exigir(condicion):
    if not condicion:
        raise PermissionDenied("No cuentas con la facultad institucional requerida.")


def _snapshot_emisor(emisor):
    return {"rfc": emisor.rfc, "alias": emisor.alias, "tipo_persona": emisor.tipo_persona,
            "activo": emisor.activo, "empresa_id": emisor.empresa_id, "orden": emisor.orden}


def _snapshot_config(config):
    return {"estado": config.estado, "razon_social": config.razon_social,
            "regimen_fiscal": config.regimen_fiscal,
            "codigo_postal_expedicion": config.codigo_postal_expedicion}


def _evento(accion, actor, emisor, *, config=None, antes=None, despues=None):
    referencias = {"emisor_id": emisor.pk}
    if config:
        referencias.update({"configuracion_id": config.pk, "version": config.version})
    registrar_evento_operativo(
        modulo="FINANZAS", accion=accion, resultado="EXITOSO",
        descripcion=accion.replace("_", " ").title(), actor=actor,
        entidad_tipo="EmisorFiscal" if config is None else "ConfiguracionFiscalEmisor",
        entidad_id=str(config.pk if config else emisor.pk), entidad_etiqueta=emisor.alias,
        antes={"estado": antes} if antes else {}, despues={"estado": despues} if despues else {},
        referencias=referencias,
    )


@transaction.atomic
def guardar_emisor(*, actor, instancia=None, datos):
    _exigir(puede_administrar_emisores(actor))
    emisor = EmisorFiscal.objects.select_for_update().get(pk=instancia.pk) if instancia else EmisorFiscal()
    antes = _snapshot_emisor(emisor) if emisor.pk else None
    for campo, valor in datos.items():
        setattr(emisor, campo, valor)
    if emisor.pk:
        emisor.actualizado_por = actor
    else:
        emisor.creado_por = emisor.actualizado_por = actor
    emisor.save()
    _evento("EMISOR_FISCAL_EDITADO" if antes else "EMISOR_FISCAL_CREADO", actor, emisor,
            antes=antes, despues=_snapshot_emisor(emisor))
    return emisor


@transaction.atomic
def desactivar_emisor(*, actor, emisor_id):
    _exigir(puede_administrar_emisores(actor))
    emisor = EmisorFiscal.objects.select_for_update().get(pk=emisor_id)
    antes = _snapshot_emisor(emisor)
    if emisor.activo:
        emisor.activo = False
        emisor.actualizado_por = actor
        emisor.save(update_fields=("activo", "actualizado_por", "actualizado_en"))
        _evento("EMISOR_FISCAL_DESACTIVADO", actor, emisor, antes=antes, despues=_snapshot_emisor(emisor))
    return emisor


def _historial(config, accion, actor, anterior=""):
    HistorialConfiguracionFiscalEmisor.objects.create(
        configuracion=config, accion=accion, estado_anterior=anterior,
        estado_nuevo=config.estado, snapshot=_snapshot_config(config), actor=actor,
    )


@transaction.atomic
def crear_configuracion(*, actor, emisor_id, datos):
    _exigir(puede_administrar_configuracion(actor))
    emisor = EmisorFiscal.objects.select_for_update().get(pk=emisor_id)
    version = (emisor.configuraciones.aggregate(maximo=Max("version"))["maximo"] or 0) + 1
    config = ConfiguracionFiscalEmisor(emisor=emisor, version=version, creada_por=actor,
                                       actualizada_por=actor, **datos)
    config.save()
    _historial(config, HistorialConfiguracionFiscalEmisor.Accion.CREADA, actor)
    _evento("CONFIGURACION_FISCAL_CREADA", actor, emisor, config=config,
            despues=_snapshot_config(config))
    return config


@transaction.atomic
def editar_configuracion(*, actor, configuracion_id, datos):
    _exigir(puede_administrar_configuracion(actor))
    config = ConfiguracionFiscalEmisor.objects.select_for_update().select_related("emisor").get(pk=configuracion_id)
    if config.estado != config.Estado.BORRADOR:
        raise ValidationError("Solo las configuraciones en borrador pueden editarse.")
    antes = _snapshot_config(config)
    for campo, valor in datos.items():
        setattr(config, campo, valor)
    config.actualizada_por = actor
    config.save()
    _historial(config, HistorialConfiguracionFiscalEmisor.Accion.EDITADA, actor, config.Estado.BORRADOR)
    _evento("CONFIGURACION_FISCAL_EDITADA", actor, config.emisor, config=config,
            antes=antes, despues=_snapshot_config(config))
    return config


@transaction.atomic
def activar_configuracion(*, actor, configuracion_id):
    _exigir(puede_administrar_configuracion(actor))
    objetivo = ConfiguracionFiscalEmisor.objects.select_related("emisor").get(pk=configuracion_id)
    EmisorFiscal.objects.select_for_update().get(pk=objetivo.emisor_id)
    configs = list(ConfiguracionFiscalEmisor.objects.select_for_update().filter(emisor_id=objetivo.emisor_id))
    objetivo = next(item for item in configs if item.pk == objetivo.pk)
    if objetivo.estado == objetivo.Estado.VIGENTE:
        return objetivo
    if objetivo.estado != objetivo.Estado.BORRADOR:
        raise ValidationError("Solo un borrador puede activarse.")
    ahora = timezone.now()
    for vigente in (item for item in configs if item.estado == item.Estado.VIGENTE):
        anterior = _snapshot_config(vigente)
        vigente.estado = vigente.Estado.RETIRADA
        vigente.vigente_hasta = ahora
        vigente.actualizada_por = actor
        vigente._permitir_retiro_controlado = True
        vigente.save()
        _historial(vigente, HistorialConfiguracionFiscalEmisor.Accion.RETIRADA, actor, vigente.Estado.VIGENTE)
        _evento("CONFIGURACION_FISCAL_RETIRADA", actor, vigente.emisor, config=vigente,
                antes=anterior, despues=_snapshot_config(vigente))
    anterior = _snapshot_config(objetivo)
    objetivo.estado = objetivo.Estado.VIGENTE
    objetivo.vigente_desde = objetivo.activada_en = ahora
    objetivo.activada_por = objetivo.actualizada_por = actor
    objetivo._permitir_activacion_controlada = True
    try:
        objetivo.save()
    except IntegrityError as exc:
        raise ValidationError("Ya existe una configuración vigente para este emisor.") from exc
    _historial(objetivo, HistorialConfiguracionFiscalEmisor.Accion.ACTIVADA, actor, objetivo.Estado.BORRADOR)
    _evento("CONFIGURACION_FISCAL_ACTIVADA", actor, objetivo.emisor, config=objetivo,
            antes=anterior, despues=_snapshot_config(objetivo))
    return objetivo
