from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone

from docx import Document

from apps.recursos_humanos.models import ActaAdministrativa, PlantillaDocumento
from .plantillas_service import empresa_del_trabajador, obtener_plantilla_para_empresa


MESES = {
    1: 'ENERO',
    2: 'FEBRERO',
    3: 'MARZO',
    4: 'ABRIL',
    5: 'MAYO',
    6: 'JUNIO',
    7: 'JULIO',
    8: 'AGOSTO',
    9: 'SEPTIEMBRE',
    10: 'OCTUBRE',
    11: 'NOVIEMBRE',
    12: 'DICIEMBRE',
}


def fecha_larga(fecha):
    if not fecha:
        return ''

    return f'{fecha.day} DE {MESES[fecha.month]} DEL {fecha.year}'


def hora_formato_acta(hora):
    if not hora:
        return ''

    return hora.strftime('%I:%M %p').replace('AM', 'AM').replace('PM', 'PM')


def limpiar_nombre_archivo(texto):
    texto = texto.upper().strip()
    permitidos = []

    for caracter in texto:
        if caracter.isalnum():
            permitidos.append(caracter)
        elif caracter in [' ', '-', '_']:
            permitidos.append('_')

    return ''.join(permitidos).replace('__', '_')


def obtener_plantilla_acta(acta):
    return obtener_plantilla_para_empresa(
        tipo_documento=PlantillaDocumento.TipoDocumento.ACTA_ADMINISTRATIVA,
        empresa=empresa_del_trabajador(acta.trabajador),
        plantilla=acta.plantilla if acta.plantilla_id else None,
    )


def construir_variables_acta(acta):
    trabajador = acta.trabajador

    return {
        '{{hora_acta}}': hora_formato_acta(acta.hora_acta),
        '{{fecha_acta_larga}}': fecha_larga(acta.fecha_acta),
        '{{empresa_nombre}}': (acta.empresa_nombre or '').upper(),
        '{{empresa_domicilio}}': (acta.empresa_domicilio or '').upper(),
        '{{representante_nombre}}': (acta.representante_nombre or '').upper(),
        '{{representante_cargo}}': (acta.representante_cargo or '').upper(),
        '{{trabajador_nombre}}': trabajador.nombre_completo.upper(),
        '{{trabajador_puesto}}': trabajador.puesto.nombre.upper() if trabajador.puesto else '',
        '{{fecha_hechos_larga}}': fecha_larga(acta.fecha_hechos),
        '{{descripcion_hechos}}': acta.descripcion_hechos.upper(),
        '{{testigo_1}}': (acta.testigo_1 or '').upper(),
        '{{testigo_2}}': (acta.testigo_2 or '').upper(),
        '{{lugar_cierre}}': (acta.lugar_cierre or 'XALAPA, VER.').upper(),
        '{{fecha_cierre_larga}}': fecha_larga(acta.fecha_acta),
        '{{tipo_acta}}': acta.get_tipo_acta_display().upper(),
    }


def reemplazar_texto_parrafo(parrafo, variables):
    texto_original = parrafo.text

    if not texto_original:
        return

    if not any(variable in texto_original for variable in variables):
        return

    for run in parrafo.runs:
        for variable, valor in variables.items():
            run.text = run.text.replace(variable, str(valor))

    texto_intermedio = ''.join(run.text for run in parrafo.runs)
    if not any(variable in texto_intermedio for variable in variables):
        return

    texto_nuevo = texto_intermedio
    for variable, valor in variables.items():
        texto_nuevo = texto_nuevo.replace(variable, str(valor))

    for run in parrafo.runs:
        run.text = ''

    if parrafo.runs:
        parrafo.runs[0].text = texto_nuevo
    else:
        parrafo.add_run(texto_nuevo)


def reemplazar_variables_documento(documento, variables):
    for parrafo in documento.paragraphs:
        reemplazar_texto_parrafo(parrafo, variables)

    for tabla in documento.tables:
        for fila in tabla.rows:
            for celda in fila.cells:
                for parrafo in celda.paragraphs:
                    reemplazar_texto_parrafo(parrafo, variables)


def generar_acta_administrativa_docx(acta):
    if not acta.pk:
        raise ValidationError(
            'Primero debes guardar el acta antes de generar el documento.'
        )

    plantilla = obtener_plantilla_acta(acta)

    if not plantilla.archivo:
        raise ValidationError(
            'La plantilla seleccionada no tiene archivo Word asociado.'
        )

    variables = construir_variables_acta(acta)

    documento = Document(plantilla.archivo.path)
    reemplazar_variables_documento(documento, variables)

    salida = BytesIO()
    documento.save(salida)
    salida.seek(0)

    trabajador_nombre = limpiar_nombre_archivo(acta.trabajador.nombre_completo)
    fecha = acta.fecha_acta.strftime('%Y%m%d') if acta.fecha_acta else timezone.localdate().strftime('%Y%m%d')

    nombre_archivo = f'acta_administrativa_{trabajador_nombre}_{fecha}.docx'

    acta.documento_generado.save(
        nombre_archivo,
        ContentFile(salida.read()),
        save=False
    )

    acta.plantilla = plantilla
    acta.estado = ActaAdministrativa.EstadoActa.GENERADA
    acta.save(update_fields=[
        'plantilla',
        'documento_generado',
        'estado',
        'actualizado_en',
    ])

    return acta
