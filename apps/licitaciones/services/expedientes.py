"""Creación y edición de borradores; la participación se resuelve en autorizaciones."""
from django.core.exceptions import ValidationError
from django.db import transaction
from ..models import DependenciaLicitacion, ExpedienteLicitacion
from .empresas import empresa_habilitada_bloqueada
from .folios import siguiente_folio_bloqueado
from .permisos import exigir_permiso, validar_responsable

ORIGENES = ("CONVOCATORIA_PUBLICA", "INVITACION_DIRECTA")
CAMPOS_EDITABLES = frozenset({
    "numero_procedimiento", "objeto", "origen", "tipo_procedimiento",
    "url_convocatoria", "fecha_publicacion", "fecha_limite", "observaciones",
})


def validar_datos(datos):
    if set(datos) - CAMPOS_EDITABLES:
        raise ValidationError("Se intentó modificar un campo protegido.")
    resultado = dict(datos)
    for campo in CAMPOS_EDITABLES - {"fecha_publicacion", "fecha_limite"}:
        if campo in resultado and isinstance(resultado[campo], str):
            resultado[campo] = resultado[campo].strip()
    if "origen" in resultado and resultado["origen"] not in ORIGENES:
        raise ValidationError({"origen": "Seleccione convocatoria pública o invitación directa."})
    return resultado


def dependencia_bloqueada(dependencia_id):
    dependencia = DependenciaLicitacion.objects.select_for_update().filter(pk=dependencia_id, activa=True).first()
    if dependencia is None:
        raise ValidationError({"dependencia": "Seleccione una dependencia activa."})
    return dependencia


def expediente_bloqueado(expediente_id, version_esperada):
    expediente = ExpedienteLicitacion.objects.select_for_update().filter(pk=expediente_id).first()
    if expediente is None:
        raise ValidationError("El expediente no existe.")
    if expediente.version != version_esperada:
        raise ValidationError("El expediente cambió. Actualice la información antes de continuar.")
    return expediente


@transaction.atomic
def crear_expediente(*, usuario, empresa_id, dependencia_id, datos, responsable_id=None):
    actor = exigir_permiso(usuario, "crear")
    datos = validar_datos(datos)
    if datos.get("origen") not in ORIGENES:
        raise ValidationError({"origen": "El origen del expediente es obligatorio."})
    # Orden de bloqueo: módulo/serie -> empresa/configuración -> dependencia.
    folio = siguiente_folio_bloqueado()
    empresa = empresa_habilitada_bloqueada(empresa_id)
    dependencia = dependencia_bloqueada(dependencia_id)
    responsable = validar_responsable(responsable_id)
    expediente = ExpedienteLicitacion(folio=folio, empresa=empresa, dependencia=dependencia,
        responsable=responsable, creado_por=actor, actualizado_por=actor, **datos)
    expediente.full_clean()
    expediente.save()
    return expediente


@transaction.atomic
def editar_expediente(*, usuario, expediente_id, version_esperada, datos,
                      dependencia_id=None, responsable_id=...):
    actor = exigir_permiso(usuario, "editar")
    datos = validar_datos(datos)
    expediente = expediente_bloqueado(expediente_id, version_esperada)
    if expediente.estado != expediente.Estado.BORRADOR:
        raise ValidationError("Solo se pueden editar expedientes en borrador.")
    # El folio y la identidad empresarial no se reasignan desde una edición.
    empresa_habilitada_bloqueada(expediente.empresa_id)
    if dependencia_id is not None:
        expediente.dependencia = dependencia_bloqueada(dependencia_id)
    else:
        dependencia_bloqueada(expediente.dependencia_id)
    if responsable_id is not ...:
        expediente.responsable = validar_responsable(responsable_id)
    for campo, valor in datos.items():
        setattr(expediente, campo, valor)
    if expediente.origen not in ORIGENES:
        raise ValidationError({"origen": "Seleccione un origen válido."})
    expediente.version += 1
    expediente.actualizado_por = actor
    expediente.full_clean()
    expediente.save()
    return expediente
