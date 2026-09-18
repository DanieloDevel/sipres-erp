from django.core.exceptions import ValidationError
from django.db.models import Q

from ..models import ConfiguracionSalarioContractual


def obtener_configuracion_salarial_vigente(fecha):
    configuracion = ConfiguracionSalarioContractual.objects.filter(
        activa=True,
        vigencia_inicio__lte=fecha,
    ).filter(
        Q(vigencia_fin__isnull=True) | Q(vigencia_fin__gte=fecha)
    ).order_by('-vigencia_inicio', '-id').first()
    if not configuracion:
        raise ValidationError(
            f'No existe una configuración salarial contractual vigente para {fecha:%d/%m/%Y}.'
        )
    return configuracion


def asignar_salario_contractual(contrato):
    if not contrato.fecha_inicio:
        raise ValidationError('El contrato debe tener fecha de inicio antes de asignar salario.')
    configuracion = obtener_configuracion_salarial_vigente(contrato.fecha_inicio)
    contrato.configuracion_salarial = configuracion
    contrato.salario_contractual_diario = configuracion.monto_diario
    return contrato
