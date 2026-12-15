"""Selección empresarial. La configuración administrativa se incorpora después."""
from django.core.exceptions import ValidationError
from apps.direccion.models import Empresa
from ..models import ConfiguracionEmpresaLicitacion
from .permisos import exigir_permiso


def empresas_disponibles(*, usuario):
    exigir_permiso(usuario, "ver")
    return Empresa.objects.filter(activa=True, configuracion_licitaciones__habilitada=True).order_by(
        "-configuracion_licitaciones__predeterminada", "nombre_comercial", "pk")


def empresa_predeterminada(*, usuario):
    consulta = empresas_disponibles(usuario=usuario).filter(configuracion_licitaciones__predeterminada=True)
    # No elegir arbitrariamente si la configuración es incoherente.
    try:
        return consulta.get()
    except Empresa.DoesNotExist:
        return None
    except Empresa.MultipleObjectsReturned as exc:
        raise ValidationError("Hay más de una empresa predeterminada. Revise la configuración.") from exc


def empresa_habilitada_bloqueada(empresa_id):
    """Solo dentro de una transacción; bloqueo del registro de empresa y configuración."""
    empresa = Empresa.objects.select_for_update().filter(pk=empresa_id, activa=True).first()
    if empresa is None or not ConfiguracionEmpresaLicitacion.objects.select_for_update().filter(
        empresa_id=empresa_id, habilitada=True
    ).first():
        raise ValidationError({"empresa": "Seleccione una empresa activa y habilitada."})
    return empresa
