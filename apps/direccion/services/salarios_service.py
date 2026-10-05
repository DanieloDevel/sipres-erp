from django.core.exceptions import ValidationError
from django.db.models import Q

from ..models import ConfiguracionSalarioContractual, SalarioMinimoGeneral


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
    """Asignación legacy; conserva el comportamiento de contratos históricos."""
    if not contrato.fecha_inicio:
        raise ValidationError('El contrato debe tener fecha de inicio antes de asignar salario.')
    configuracion = obtener_configuracion_salarial_vigente(contrato.fecha_inicio)
    contrato.configuracion_salarial = configuracion
    contrato.salario_contractual_diario = configuracion.monto_diario
    return contrato


def obtener_salario_minimo_general_vigente(fecha):
    salario_minimo = SalarioMinimoGeneral.objects.filter(
        activo=True,
        vigencia_inicio__lte=fecha,
        vigencia_fin__gte=fecha,
    ).order_by('-vigencia_inicio', '-id').first()
    if not salario_minimo:
        raise ValidationError(
            f'No existe un salario mínimo general vigente para {fecha:%d/%m/%Y}.'
        )
    return salario_minimo


def asignar_salario_contractual_nuevo(contrato):
    if not contrato.fecha_inicio:
        raise ValidationError(
            'El contrato debe tener fecha de inicio antes de validar el salario.'
        )
    if not contrato.trabajador_id:
        raise ValidationError('El contrato debe tener un trabajador asociado.')

    salario_trabajador = contrato.trabajador.salario_real_diario
    if salario_trabajador is None or salario_trabajador <= 0:
        raise ValidationError(
            'El trabajador no tiene un salario diario válido registrado.'
        )

    salario_minimo = obtener_salario_minimo_general_vigente(contrato.fecha_inicio)
    if salario_trabajador < salario_minimo.monto_diario:
        raise ValidationError(
            'El salario diario del trabajador es inferior al salario mínimo '
            'general vigente.'
        )

    contrato.configuracion_salarial = None
    contrato.salario_minimo_referencia = salario_minimo
    contrato.salario_contractual_diario = salario_trabajador
    return contrato
