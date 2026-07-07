from io import BytesIO

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from django.utils import timezone
from django.utils.text import slugify


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:fill'), fill)
    tc_pr.append(shd)


def set_cell_text(cell, text, bold=False, font_size=9):
    cell.text = ''
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT

    run = paragraph.add_run(str(text))
    run.bold = bold
    run.font.size = Pt(font_size)


def set_cell_center(cell, text, bold=False, font_size=9):
    cell.text = ''
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    run = paragraph.add_run(str(text))
    run.bold = bold
    run.font.size = Pt(font_size)


def add_info_row(table, label_1, value_1, label_2='', value_2=''):
    row = table.add_row()
    cells = row.cells

    set_cell_text(cells[0], label_1, bold=True, font_size=8)
    set_cell_text(cells[1], value_1, font_size=8)
    set_cell_text(cells[2], label_2, bold=True, font_size=8)
    set_cell_text(cells[3], value_2, font_size=8)

    set_cell_shading(cells[0], 'D0E1FF')
    set_cell_shading(cells[2], 'D0E1FF')

    for cell in cells:
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def add_signature_line(document, title):
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    run_line = paragraph.add_run('________________________________________')
    run_line.font.size = Pt(10)

    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    run_title = paragraph.add_run(title)
    run_title.bold = True
    run_title.font.size = Pt(9)


def generar_checklist_induccion_docx(checklist):
    """
    Genera el archivo Word del checklist de inducción.
    El documento no guarda firma digital; solo deja línea para firma física.
    Retorna:
        nombre_archivo, contenido_bytes
    """
    document = Document()

    section = document.sections[0]
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(0.65)
    section.right_margin = Inches(0.65)

    styles = document.styles
    styles['Normal'].font.name = 'Arial'
    styles['Normal'].font.size = Pt(9)

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    title_run = title.add_run('CHECKLIST DE INDUCCIÓN GENERAL AL PERSONAL DE NUEVO INGRESO')
    title_run.bold = True
    title_run.font.size = Pt(13)

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER

    subtitle_run = subtitle.add_run('Grupo Desarrollador de Sistemas, Xalapa Ver.')
    subtitle_run.bold = True
    subtitle_run.font.size = Pt(10)

    intro = document.add_paragraph()
    intro.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    intro_run = intro.add_run(
        'El siguiente listado es un apoyo de verificación de los temas que se deberán '
        'exponer al nuevo empleado en su primer día de trabajo.'
    )
    intro_run.font.size = Pt(9)

    info_table = document.add_table(rows=0, cols=4)
    info_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    info_table.style = 'Table Grid'

    add_info_row(
        info_table,
        'Nombre:',
        checklist.nombre_mostrado,
        'Fecha de inducción:',
        checklist.fecha_induccion.strftime('%d/%m/%Y')
    )

    add_info_row(
        info_table,
        'Empresa:',
        checklist.empresa_mostrada,
        'Área:',
        checklist.area_mostrada
    )

    add_info_row(
        info_table,
        'Puesto:',
        checklist.puesto_mostrado,
        'Fecha de generación:',
        timezone.localtime().strftime('%d/%m/%Y %H:%M')
    )

    document.add_paragraph()

    checklist_table = document.add_table(rows=1, cols=3)
    checklist_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    checklist_table.style = 'Table Grid'

    header_cells = checklist_table.rows[0].cells
    set_cell_center(header_cells[0], 'No.', bold=True, font_size=8)
    set_cell_text(header_cells[1], 'Tema de inducción', bold=True, font_size=8)
    set_cell_center(header_cells[2], 'Verificado', bold=True, font_size=8)

    for cell in header_cells:
        set_cell_shading(cell, '001D6C')
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.font.color.rgb = None

    seccion_actual = None

    for detalle in checklist.detalles.all().order_by('orden', 'id'):
        if detalle.seccion != seccion_actual:
            seccion_actual = detalle.seccion

            section_row = checklist_table.add_row()
            section_cells = section_row.cells
            merged_cell = section_cells[0].merge(section_cells[2])

            set_cell_text(merged_cell, seccion_actual, bold=True, font_size=8)
            set_cell_shading(merged_cell, 'D0E1FF')

        row = checklist_table.add_row()
        cells = row.cells

        set_cell_center(cells[0], detalle.orden, font_size=8)
        set_cell_text(cells[1], detalle.descripcion, font_size=8)

        marca = '☑' if detalle.marcado else '☐'
        set_cell_center(cells[2], marca, bold=True, font_size=12)

        for cell in cells:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

    document.add_paragraph()

    nota = document.add_paragraph()
    nota.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    nota_run = nota.add_run(
        'Nota: Este documento debe imprimirse y firmarse físicamente. '
    )
    nota_run.italic = True
    nota_run.font.size = Pt(8)

    document.add_paragraph()

    signature_table = document.add_table(rows=1, cols=2)
    signature_table.alignment = WD_TABLE_ALIGNMENT.CENTER

    left_cell = signature_table.rows[0].cells[0]
    right_cell = signature_table.rows[0].cells[1]

    left_cell.text = ''
    right_cell.text = ''

    paragraph = left_cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run('________________________________________\n')
    run.font.size = Pt(9)
    run = paragraph.add_run(checklist.nombre_mostrado)
    run.bold = True
    run.font.size = Pt(9)
    paragraph.add_run('\nNombre completo de la persona').font.size = Pt(8)

    paragraph = right_cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run('________________________________________\n')
    run.font.size = Pt(9)
    run = paragraph.add_run('Firma de enterado')
    run.bold = True
    run.font.size = Pt(9)
    paragraph.add_run('\nNombre y firma de enterado').font.size = Pt(8)

    nombre_base = slugify(
        f'checklist-induccion-{checklist.nombre_mostrado}-{checklist.id}'
    )

    nombre_archivo = f'{nombre_base or "checklist-induccion"}.docx'

    buffer = BytesIO()
    document.save(buffer)
    buffer.seek(0)

    return nombre_archivo, buffer.read()