from django.core.exceptions import ValidationError

from ..models import PlantillaDocumento


def empresa_del_trabajador(trabajador):
    if not trabajador or not trabajador.empresa_id:
        raise ValidationError(
            'El trabajador debe tener una empresa asignada antes de generar documentos.'
        )
    return trabajador.empresa


def obtener_plantilla_para_empresa(*, tipo_documento, empresa, plantilla=None):
    if not empresa:
        raise ValidationError('No se pudo determinar la empresa del documento.')

    if plantilla:
        if plantilla.empresa_id != empresa.pk:
            raise ValidationError(
                'La plantilla seleccionada no pertenece a la empresa del documento.'
            )
        if plantilla.tipo_documento != tipo_documento:
            raise ValidationError('La plantilla no corresponde al tipo de documento.')
        if not plantilla.activa:
            raise ValidationError('La plantilla seleccionada está inactiva.')
        return plantilla

    candidatas = PlantillaDocumento.objects.filter(
        empresa=empresa,
        tipo_documento=tipo_documento,
        activa=True,
    )
    predeterminada = candidatas.filter(es_predeterminada=True).order_by('id').first()
    plantilla = predeterminada or candidatas.order_by('nombre', 'id').first()
    if not plantilla:
        raise ValidationError(
            f'No existe una plantilla activa para {empresa.nombre_comercial} y este tipo de documento.'
        )
    return plantilla
