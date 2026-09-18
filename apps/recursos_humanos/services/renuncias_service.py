from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone

from docx import Document

from apps.recursos_humanos.models import PlantillaDocumento, RenunciaVoluntaria
from .plantillas_service import empresa_del_trabajador, obtener_plantilla_para_empresa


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

    return ''.join(resultado).replace('__', '_').strip('_') or 'RENUNCIA_VOLUNTARIA'


def obtener_plantilla_renuncia(renuncia):
    return obtener_plantilla_para_empresa(
        tipo_documento=PlantillaDocumento.TipoDocumento.RENUNCIA_VOLUNTARIA,
        empresa=empresa_del_trabajador(renuncia.trabajador),
        plantilla=renuncia.plantilla if renuncia.plantilla_id else None,
    )


def construir_variables_renuncia(renuncia):
    return {
        '{{lugar_fecha}}': f'{renuncia.lugar_firma or "XALAPA, VER."}; A {fecha_larga(renuncia.fecha_renuncia)}'.upper(),
        '{{empresa_nombre}}': (renuncia.empresa_nombre or '').upper(),
        '{{empresa_domicilio}}': (renuncia.empresa_domicilio or '').upper(),
        '{{empresa_rfc}}': (renuncia.empresa_rfc or '').upper(),
        '{{representante_nombre}}': (renuncia.representante_nombre or '').upper(),
        '{{representante_cargo}}': (renuncia.representante_cargo or '').upper(),
        '{{trabajador_nombre}}': (renuncia.trabajador_nombre or '').upper(),
        '{{trabajador_curp}}': (renuncia.trabajador_curp or '').upper(),
        '{{trabajador_puesto}}': (renuncia.trabajador_puesto or '').upper(),
        '{{trabajador_area}}': (renuncia.trabajador_area or '').upper(),
        '{{fecha_renuncia_larga}}': fecha_larga(renuncia.fecha_renuncia).upper(),
        '{{fecha_baja_larga}}': fecha_larga(renuncia.fecha_baja).upper(),
        '{{motivo_renuncia}}': (renuncia.motivo or '').upper(),
        '{{testigo_1}}': (renuncia.testigo_1 or '').upper(),
        '{{testigo_2}}': (renuncia.testigo_2 or '').upper(),
    }


def reemplazar_texto_parrafo(parrafo, variables):
    texto_original = parrafo.text

    if not texto_original:
        return

    if not any(variable in texto_original for variable in variables):
        return

    # Conserva el formato del marcador cuando Word lo mantiene en un solo run.
    for run in parrafo.runs:
        for variable, valor in variables.items():
            run.text = run.text.replace(variable, str(valor))

    texto_intermedio = ''.join(run.text for run in parrafo.runs)
    if not any(variable in texto_intermedio for variable in variables):
        return

    # Compatibilidad con plantillas antiguas que tienen marcadores divididos.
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


def generar_renuncia_voluntaria_docx(renuncia):
    if not renuncia.pk:
        raise ValidationError(
            'Primero debes guardar la renuncia antes de generar el documento.'
        )

    plantilla = obtener_plantilla_renuncia(renuncia)

    if not plantilla.archivo:
        raise ValidationError(
            'La plantilla de renuncia voluntaria no tiene archivo Word asociado.'
        )

    variables = construir_variables_renuncia(renuncia)

    documento = Document(plantilla.archivo.path)
    reemplazar_variables_documento(documento, variables)

    salida = BytesIO()
    documento.save(salida)
    salida.seek(0)

    fecha = renuncia.fecha_renuncia.strftime('%Y%m%d') if renuncia.fecha_renuncia else timezone.localdate().strftime('%Y%m%d')
    trabajador = limpiar_nombre_archivo(renuncia.trabajador_nombre)

    nombre_archivo = f'renuncia_voluntaria_{fecha}_{trabajador}.docx'

    renuncia.documento_generado.save(
        nombre_archivo,
        ContentFile(salida.read()),
        save=False
    )

    renuncia.plantilla = plantilla
    renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.GENERADA
    renuncia.save(update_fields=[
        'plantilla',
        'documento_generado',
        'estado',
        'actualizado_en',
    ])

    return renuncia
