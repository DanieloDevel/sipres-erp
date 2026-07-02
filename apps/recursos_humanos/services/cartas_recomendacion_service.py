from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone

from docx import Document

from apps.recursos_humanos.models import CartaRecomendacion, PlantillaDocumento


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

    return f'{fecha.day:02d} {MESES[fecha.month]} del {fecha.year}'


def limpiar_nombre_archivo(texto):
    texto = str(texto or '').upper().strip()
    resultado = []

    for caracter in texto:
        if caracter.isalnum():
            resultado.append(caracter)
        elif caracter in [' ', '-', '_']:
            resultado.append('_')

    return ''.join(resultado).replace('__', '_').strip('_') or 'CARTA_RECOMENDACION'


def obtener_plantilla_carta_recomendacion():
    plantilla = PlantillaDocumento.objects.filter(
        activa=True,
        es_predeterminada=True,
        tipo_documento=PlantillaDocumento.TipoDocumento.CARTA_RECOMENDACION
    ).first()

    if plantilla:
        return plantilla

    plantilla = PlantillaDocumento.objects.filter(
        activa=True,
        tipo_documento=PlantillaDocumento.TipoDocumento.CARTA_RECOMENDACION
    ).order_by('nombre').first()

    if plantilla:
        return plantilla

    raise ValidationError(
        'No existe una plantilla activa de tipo Carta de recomendación.'
    )


def construir_variables_carta(carta):
    return {
        '{{lugar_fecha}}': f'{carta.lugar_firma or "Xalapa, Enríquez, Ver."}; a {fecha_larga(carta.fecha_emision)}',
        '{{asunto}}': carta.asunto or 'Carta de recomendación',
        '{{destinatario}}': carta.destinatario or 'A QUIEN CORRESPONDA',
        '{{persona_recomendada}}': carta.persona_recomendada or '',
        '{{anios_conocer}}': str(carta.anios_conocer or ''),
        '{{descripcion_recomendacion}}': carta.descripcion_recomendacion or '',
        '{{representante_nombre}}': carta.representante_nombre or '',
        '{{representante_cargo}}': carta.representante_cargo or '',
        '{{empresa_footer}}': carta.empresa_nombre or '',
        '{{empresa_correo}}': carta.empresa_correo or '',
        '{{empresa_telefono}}': carta.empresa_telefono or '',
        '{{empresa_domicilio}}': carta.empresa_domicilio or '',
        '{{empresa_web}}': carta.empresa_web or '',
        '{{empresa_nombre}}': carta.empresa_nombre or '',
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


def generar_carta_recomendacion_docx(carta):
    if not carta.pk:
        raise ValidationError(
            'Primero debes guardar la carta de recomendación antes de generar el documento.'
        )

    plantilla = obtener_plantilla_carta_recomendacion()

    if not plantilla.archivo:
        raise ValidationError(
            'La plantilla de carta de recomendación no tiene archivo Word asociado.'
        )

    variables = construir_variables_carta(carta)

    documento = Document(plantilla.archivo.path)
    reemplazar_variables_documento(documento, variables)

    salida = BytesIO()
    documento.save(salida)
    salida.seek(0)

    fecha = carta.fecha_emision.strftime('%Y%m%d') if carta.fecha_emision else timezone.localdate().strftime('%Y%m%d')
    persona = limpiar_nombre_archivo(carta.persona_recomendada)

    nombre_archivo = f'carta_recomendacion_{fecha}_{persona}.docx'

    carta.documento_generado.save(
        nombre_archivo,
        ContentFile(salida.read()),
        save=False
    )

    carta.plantilla = plantilla
    carta.estado = CartaRecomendacion.EstadoCarta.GENERADA
    carta.save(update_fields=[
        'plantilla',
        'documento_generado',
        'estado',
        'actualizado_en',
    ])

    return carta