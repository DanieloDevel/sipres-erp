from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone

from docx import Document

from apps.recursos_humanos.models import Memorandum, PlantillaDocumento


MESES = {
    1: 'enero',
    2: 'febrero',
    3: 'marzo',
    4: 'abril',
    5: 'mayo',
    6: 'junio',
    7: 'julio',
    8: 'agosto',
    9: 'septiembre',
    10: 'octubre',
    11: 'noviembre',
    12: 'diciembre',
}


def fecha_larga(fecha):
    if not fecha:
        return ''

    return f'{fecha.day:02d} de {MESES[fecha.month]} del {fecha.year}'


def limpiar_nombre_archivo(texto):
    texto = str(texto or '').upper().strip()
    resultado = []

    for caracter in texto:
        if caracter.isalnum():
            resultado.append(caracter)
        elif caracter in [' ', '-', '_']:
            resultado.append('_')

    return ''.join(resultado).replace('__', '_').strip('_') or 'MEMORANDUM'


def obtener_plantilla_memorandum():
    plantilla = PlantillaDocumento.objects.filter(
        activa=True,
        es_predeterminada=True,
        tipo_documento=PlantillaDocumento.TipoDocumento.MEMORANDUM
    ).first()

    if plantilla:
        return plantilla

    plantilla = PlantillaDocumento.objects.filter(
        activa=True,
        tipo_documento=PlantillaDocumento.TipoDocumento.MEMORANDUM
    ).order_by('nombre').first()

    if plantilla:
        return plantilla

    raise ValidationError(
        'No existe una plantilla activa de tipo Memorándum.'
    )

def construir_periodo_memorandum(memorandum):
    inicio = memorandum.fecha_relacionada
    fin = memorandum.fecha_fin_periodo

    if inicio and fin:
        if inicio == fin:
            return fecha_larga(inicio)

        return f'del {fecha_larga(inicio)} al {fecha_larga(fin)}'

    if inicio:
        return fecha_larga(inicio)

    return ''

def construir_variables_memorandum(memorandum):
    empresa_footer = memorandum.empresa_nombre or ''

    return {
        '{{lugar_fecha}}': f'{memorandum.lugar_firma or "Xalapa, Ver."}; a {fecha_larga(memorandum.fecha_emision)}',
        '{{empresa_nombre}}': memorandum.empresa_nombre or '',
        '{{dirigido_a}}': memorandum.destinatario_texto,
        '{{asunto}}': memorandum.asunto or '',
        '{{contenido}}': memorandum.contenido or '',
        '{{fecha_relacionada_larga}}': fecha_larga(memorandum.fecha_relacionada),
        '{{fecha_inicio_periodo_larga}}': fecha_larga(memorandum.fecha_relacionada),
        '{{fecha_fin_periodo_larga}}': fecha_larga(memorandum.fecha_fin_periodo),
        '{{periodo_memorandum}}': construir_periodo_memorandum(memorandum),
        '{{fecha_reincorporacion_larga}}': fecha_larga(memorandum.fecha_reincorporacion),
        '{{representante_nombre}}': memorandum.representante_nombre or '',
        '{{representante_cargo}}': memorandum.representante_cargo or '',
        '{{empresa_footer}}': empresa_footer,
        '{{empresa_correo}}': memorandum.empresa_correo or '',
        '{{empresa_telefono}}': memorandum.empresa_telefono or '',
        '{{empresa_domicilio}}': memorandum.empresa_domicilio or '',
        '{{empresa_web}}': memorandum.empresa_web or '',
    }


def reemplazar_texto_parrafo(parrafo, variables):
    texto_original = parrafo.text

    if not texto_original:
        return

    texto_nuevo = texto_original

    for variable, valor in variables.items():
        texto_nuevo = texto_nuevo.replace(variable, str(valor))

    if texto_nuevo == texto_original:
        return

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


def generar_memorandum_docx(memorandum):
    if not memorandum.pk:
        raise ValidationError(
            'Primero debes guardar el memorándum antes de generar el documento.'
        )

    plantilla = obtener_plantilla_memorandum()

    if not plantilla.archivo:
        raise ValidationError(
            'La plantilla de memorándum no tiene archivo Word asociado.'
        )

    variables = construir_variables_memorandum(memorandum)

    documento = Document(plantilla.archivo.path)
    reemplazar_variables_documento(documento, variables)

    salida = BytesIO()
    documento.save(salida)
    salida.seek(0)

    fecha = memorandum.fecha_emision.strftime('%Y%m%d') if memorandum.fecha_emision else timezone.localdate().strftime('%Y%m%d')
    asunto = limpiar_nombre_archivo(memorandum.asunto)

    nombre_archivo = f'memorandum_{fecha}_{asunto}.docx'

    memorandum.documento_generado.save(
        nombre_archivo,
        ContentFile(salida.read()),
        save=False
    )

    memorandum.plantilla = plantilla
    memorandum.estado = Memorandum.EstadoMemorandum.GENERADO
    memorandum.save(update_fields=[
        'plantilla',
        'documento_generado',
        'estado',
        'actualizado_en',
    ])

    return memorandum