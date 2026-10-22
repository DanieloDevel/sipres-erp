from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from docx.text.paragraph import Paragraph

from apps.recursos_humanos.models import Memorandum, PlantillaDocumento, Trabajador
from .plantillas_service import obtener_plantilla_para_empresa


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


def obtener_plantilla_memorandum(memorandum):
    return obtener_plantilla_para_empresa(
        tipo_documento=PlantillaDocumento.TipoDocumento.MEMORANDUM,
        empresa=memorandum.empresa,
        plantilla=memorandum.plantilla if memorandum.plantilla_id else None,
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


def construir_contenido_documento(memorandum):
    """Compone el dato variable sin obligar a RH a repetir el periodo."""
    contenido = (memorandum.contenido or '').strip()
    periodo = construir_periodo_memorandum(memorandum)
    if not periodo:
        return contenido
    if not memorandum.fecha_fin_periodo or memorandum.fecha_relacionada == memorandum.fecha_fin_periodo:
        return f'el {periodo}, {contenido}'
    return f'{periodo}, {contenido}'

def construir_variables_memorandum(memorandum):
    empresa_footer = memorandum.empresa_nombre or ''
    lugar_firma = (memorandum.lugar_firma or 'Xalapa, Ver.').rstrip(' ,.;')

    return {
        '{{lugar_fecha}}': f'{lugar_firma}; a {fecha_larga(memorandum.fecha_emision)}',
        '{{referencia}}': memorandum.folio or referencia_memorandum(memorandum),
        '{{empresa_nombre}}': memorandum.empresa_nombre or '',
        '{{dirigido_a}}': memorandum.destinatario_texto,
        '{{asunto}}': memorandum.asunto or '',
        '{{contenido}}': construir_contenido_documento(memorandum),
        '__contenido_variable__': (memorandum.contenido or '').strip(),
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

    texto_nuevo = texto_original.replace(
        'le informa a {{dirigido_a}} que labora en esta Empresa que',
        'le informa que',
    )

    # Algunas plantillas ya colocan el periodo antes de {{contenido}} y otras
    # delegan la frase completa al marcador. En el primer caso se usa sólo lo
    # capturado por RH para que la fecha no aparezca dos veces.
    variables_parrafo = variables
    if '{{periodo_memorandum}}' in texto_original:
        variables_parrafo = {
            **variables,
            '{{contenido}}': variables.get('__contenido_variable__', ''),
        }
        periodo = str(variables.get('{{periodo_memorandum}}', ''))
        if periodo and not periodo.startswith('del '):
            texto_nuevo = texto_nuevo.replace(
                'durante el periodo {{periodo_memorandum}}',
                'el {{periodo_memorandum}}',
            )

    for variable, valor in variables_parrafo.items():
        if not variable.startswith('{{'):
            continue
        texto_nuevo = texto_nuevo.replace(variable, str(valor))

    texto_nuevo = texto_nuevo.replace('C.V..', 'C.V.')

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


def plantilla_incluye_asunto(documento):
    return any('{{asunto}}' in parrafo.text for parrafo in documento.paragraphs)


def insertar_asunto_documento(documento, asunto):
    """Inserta el asunto después de PRESENTE cuando la plantilla no lo declara."""
    asunto = (asunto or '').strip().upper()
    if not asunto:
        return None

    for parrafo in documento.paragraphs:
        if parrafo.text.strip().upper() != 'PRESENTE':
            continue
        nuevo_elemento = OxmlElement('w:p')
        parrafo._p.addnext(nuevo_elemento)
        nuevo_parrafo = Paragraph(nuevo_elemento, parrafo._parent)
        nuevo_parrafo.paragraph_format.space_before = Pt(6)
        nuevo_parrafo.paragraph_format.space_after = Pt(12)
        run = nuevo_parrafo.add_run(f'ASUNTO: {asunto}')
        run.bold = True
        run.font.size = Pt(11)
        return nuevo_parrafo
    return None


def obtener_destinatarios_memorandum(memorandum):
    """Obtiene una fotografía ordenada de los trabajadores que deben firmar."""
    trabajadores = Trabajador.objects.filter(activo=True).exclude(
        estado_laboral__in=[
            Trabajador.EstadoLaboral.BAJA,
            Trabajador.EstadoLaboral.FINIQUITADO,
        ]
    )
    if memorandum.tipo_destinatario in {
        Memorandum.DestinatarioTipo.TODO_PERSONAL,
        Memorandum.DestinatarioTipo.EMPRESA,
    }:
        trabajadores = trabajadores.filter(empresa=memorandum.empresa)
    elif memorandum.tipo_destinatario == Memorandum.DestinatarioTipo.AREA:
        trabajadores = trabajadores.filter(
            empresa=memorandum.empresa,
            area=memorandum.area,
        )
    elif memorandum.tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADOR:
        trabajadores = trabajadores.filter(pk=memorandum.trabajador_id)
    elif memorandum.tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADORES:
        return memorandum.destinatarios.select_related('area').order_by(
            'area__nombre', 'apellido_paterno', 'apellido_materno', 'nombre'
        )
    return trabajadores.select_related('area').order_by(
        'area__nombre', 'apellido_paterno', 'apellido_materno', 'nombre'
    )


def referencia_memorandum(memorandum):
    if getattr(memorandum, 'folio', None):
        return memorandum.folio
    anio = memorandum.fecha_emision.year if memorandum.fecha_emision else timezone.localdate().year
    return f'MEM-{anio}-{memorandum.pk:04d}'


def _repetir_fila_tabla(fila):
    propiedades = fila._tr.get_or_add_trPr()
    encabezado = OxmlElement('w:tblHeader')
    encabezado.set(qn('w:val'), 'true')
    propiedades.append(encabezado)


def _margenes_celda(celda, superior=100, izquierdo=100, inferior=100, derecho=100):
    propiedades = celda._tc.get_or_add_tcPr()
    margenes = propiedades.first_child_found_in('w:tcMar')
    if margenes is None:
        margenes = OxmlElement('w:tcMar')
        propiedades.append(margenes)
    for lado, valor in {
        'top': superior, 'start': izquierdo, 'bottom': inferior, 'end': derecho
    }.items():
        nodo = OxmlElement(f'w:{lado}')
        nodo.set(qn('w:w'), str(valor))
        nodo.set(qn('w:type'), 'dxa')
        margenes.append(nodo)


def agregar_hojas_firmas(documento, memorandum):
    destinatarios = list(obtener_destinatarios_memorandum(memorandum))
    if not destinatarios:
        raise ValidationError(
            'No hay trabajadores activos en el alcance seleccionado para generar firmas.'
        )

    encabezados = ['No.', 'Nombre del trabajador', 'Área', 'Firma']
    anchos = [Inches(0.55), Inches(3.15), Inches(1.65), Inches(2.05)]

    # Se pagina explícitamente para que las formas flotantes del membrete no
    # sean cubiertas por una continuación automática de tabla.
    por_pagina = 15
    for inicio in range(0, len(destinatarios), por_pagina):
        documento.add_page_break()
        # El membrete usa imágenes flotantes en el encabezado. Este espacio
        # evita que la tabla invada visualmente la franja de los logotipos.
        espaciador = documento.add_paragraph()
        espaciador.paragraph_format.space_after = Pt(24)
        tabla = documento.add_table(rows=2, cols=4)
        tabla.style = 'Table Grid'
        tabla.autofit = False

        titulo = tabla.rows[0].cells[0].merge(tabla.rows[0].cells[3])
        titulo.text = ''
        parrafo = titulo.paragraphs[0]
        parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = parrafo.add_run(
            f'CONSTANCIA DE NOTIFICACIÓN\n'
            f'{referencia_memorandum(memorandum)} · {memorandum.asunto.upper()} · '
            f'{memorandum.fecha_emision.strftime("%d/%m/%Y")}'
        )
        run.bold = True
        run.font.size = Pt(10)
        _repetir_fila_tabla(tabla.rows[0])

        for indice, (celda, texto_encabezado) in enumerate(
            zip(tabla.rows[1].cells, encabezados)
        ):
            celda.width = anchos[indice]
            celda.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            celda.text = texto_encabezado
            celda.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            celda.paragraphs[0].runs[0].bold = True
            celda.paragraphs[0].runs[0].font.size = Pt(9)
            _margenes_celda(celda)
        _repetir_fila_tabla(tabla.rows[1])

        for numero, trabajador in enumerate(
            destinatarios[inicio:inicio + por_pagina], inicio + 1
        ):
            celdas = tabla.add_row().cells
            valores = [
                str(numero),
                trabajador.nombre_completo.upper(),
                trabajador.area.nombre.upper() if trabajador.area_id else 'SIN ÁREA',
                '',
            ]
            for indice, (celda, valor) in enumerate(zip(celdas, valores)):
                celda.width = anchos[indice]
                celda.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                celda.text = valor
                celda.paragraphs[0].alignment = (
                    WD_ALIGN_PARAGRAPH.LEFT
                    if indice == 1 else WD_ALIGN_PARAGRAPH.CENTER
                )
                for run in celda.paragraphs[0].runs:
                    run.font.size = Pt(9)
                _margenes_celda(celda, superior=130, inferior=130)

    return destinatarios


def generar_memorandum_docx(memorandum):
    if not memorandum.pk:
        raise ValidationError(
            'Primero debes guardar el memorándum antes de generar el documento.'
        )

    plantilla = obtener_plantilla_memorandum(memorandum)

    if not plantilla.archivo:
        raise ValidationError(
            'La plantilla de memorándum no tiene archivo Word asociado.'
        )

    variables = construir_variables_memorandum(memorandum)

    documento = Document(plantilla.archivo.path)
    asunto_en_plantilla = plantilla_incluye_asunto(documento)
    reemplazar_variables_documento(documento, variables)
    if not asunto_en_plantilla:
        insertar_asunto_documento(documento, memorandum.asunto)
    agregar_hojas_firmas(documento, memorandum)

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
