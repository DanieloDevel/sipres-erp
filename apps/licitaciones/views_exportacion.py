"""LIC-UX-LIC-28: exportaciones comerciales sin costos ni márgenes internos."""
from decimal import Decimal, InvalidOperation
from io import BytesIO
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_safe
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from .models import ExpedienteLicitacion, PresentacionLicitacion
from .services.permisos import exigir_permiso
from .services.transferencia_economica import estado_economico


# Nunca exportar directamente el JSON: contiene costos, proveedores y utilidades.
def version_exportable(e, transferencia=None):
    if e.estado == 'EN_PREPARACION':
        x = transferencia if transferencia is not None else estado_economico(e)
        if x['liberada']:
            return x['s'].liberada, 'Liberada por Dirección; pendiente de autorización final'
        return None, ''
    # La presentación congela la versión exacta; un vencimiento posterior de las
    # cotizaciones no cambia los importes efectivamente presentados.
    p = PresentacionLicitacion.objects.filter(expediente=e).select_related('revision__economia').first()
    if p and p.revision.expediente_id == e.pk and p.revision.estado == 'AUTORIZADA':
        return p.revision.economia, 'Versión presentada oficialmente (histórica)'
    if e.estado in ('EN_REVISION', 'LISTA_PARA_PRESENTAR'):
        r = e.revisiones_finales.select_related('economia').first()
        if r and r.estado == 'AUTORIZADA' and e.estado == 'LISTA_PARA_PRESENTAR':
            return r.economia, 'Autorizada para presentar'
        if r and r.estado == 'PENDIENTE' and e.estado == 'EN_REVISION':
            # Una revisión pendiente debe corresponder a una liberación real.
            if e.solicitudes_economicas.filter(liberada=r.economia, invalidada_en__isnull=True).exists():
                return r.economia, 'Liberada por Dirección; en revisión final'
    return None, ''


def contexto_exportacion(e, transferencia=None):
    v, estado = version_exportable(e, transferencia)
    return {'version': v, 'estado': estado} if v else None


def numero(v):
    try:
        n = Decimal(str(v))
        if not n.is_finite() or n < 0:
            raise ValueError
        # Excel conserva como máximo 15 cifras significativas en celdas numéricas.
        if len(n.normalize().as_tuple().digits) > 15 or n.adjusted() > 100 or (n and n.adjusted() < -100):
            raise ValueError
        return n
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('Hay un importe o cantidad fuera de la precisión numérica admitida por Excel. No se generó un archivo con cifras alteradas.')


def texto(cell, value):
    value = '' if value is None else str(value)
    if len(value) > 32767 or ILLEGAL_CHARACTERS_RE.search(value):
        raise ValidationError('Un texto supera los límites de Excel o contiene caracteres no admitidos.')
    cell.value = value
    # Evita fórmulas inyectadas por textos que empiezan con =, +, - o @.
    cell.data_type = 's'


def fila(ws, n, values, formats=None):
    formats = formats or {}
    for i, value in enumerate(values, 1):
        cell = ws.cell(n, i)
        if i in formats:
            cell.value = numero(value)
            cell.number_format = formats[i]
        else:
            texto(cell, value)
        cell.alignment = Alignment(vertical='top', wrap_text=i not in formats)
        if n > 1 and n % 2 == 0:
            cell.fill = PatternFill('solid', fgColor='F2F4F8')


def cabecera(ws, labels, widths):
    fila(ws, 1, labels)
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='001D6C')
        cell.font = Font(bold=True, color='FFFFFF')
        cell.alignment = Alignment(vertical='center', wrap_text=True)
    ws.row_dimensions[1].height = 32
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = 'C2' if len(labels) > 4 else 'A2'
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = '1:1'


def metadata(wb, e, tipo, extras=()):
    ws = wb.create_sheet('Datos del expediente')
    cabecera(ws, ['Dato', 'Valor'], [29, 90])
    datos = [('Folio interno', e.folio), ('Procedimiento', e.numero_procedimiento),
             ('Empresa participante', str(e.empresa)), ('Dependencia', str(e.dependencia)),
             ('Objeto', e.objeto), ('Contenido', tipo), *extras]
    for n, pair in enumerate(datos, 2):
        fila(ws, n, pair)
    ws.auto_filter.ref = f'A1:B{ws.max_row}'


def libro_partidas(e, partidas):
    wb = Workbook(); ws = wb.active; ws.title = 'Partidas'
    cabecera(ws, ['Partida', 'Descripción', 'Unidad', 'Cantidad'], [17, 76, 17, 18])
    for i, p in enumerate(partidas, 2):
        fila(ws, i, [p.numero, p.descripcion, p.unidad, p.cantidad], {4:'#,##0.###'})
    ws.auto_filter.ref = f'A1:D{ws.max_row}'
    metadata(wb, e, 'Listado de partidas de investigación; sin precios ni adjudicación')
    return wb


def libro_propuesta(e, v, estado):
    s = v.snapshot
    try:
        moneda = s['moneda']; registros = s['filas']; totales = s['totales']
        if moneda not in ('MXN','USD','EUR') or not registros or v.expediente_id != e.pk:
            raise ValueError
        wb = Workbook(); ws = wb.active; ws.title = 'Propuesta económica'
        cabecera(ws, ['Partida','Descripción','Unidad','Cantidad','Precio unitario sin IVA','Subtotal','IVA (%)','Importe IVA','Total','Moneda'], [16,65,15,16,24,20,14,20,20,12])
        formats = {4:'#,##0.###',5:'#,##0.0000',6:'#,##0.00',7:'0.####',8:'#,##0.00',9:'#,##0.00'}
        acumulados = {k:Decimal(0) for k in ('subtotal','impuesto','total')}
        for i, r in enumerate(registros, 2):
            fila(ws,i,[r['numero'],r['descripcion'],r['unidad'],r['cantidad'],r['precio_venta'],r['subtotal'],r['iva_pct'],r['impuesto'],r['total'],moneda],formats)
            for k in acumulados: acumulados[k] += numero(r[k])
            if numero(r['subtotal']) + numero(r['impuesto']) != numero(r['total']): raise ValueError
        if any(acumulados[k] != numero(totales[k]) for k in acumulados): raise ValueError
        ws.auto_filter.ref = f'A1:J{ws.max_row}'
        resumen = wb.create_sheet('Totales')
        cabecera(resumen,['Concepto','Importe','Moneda'],[30,24,14])
        for i,(label,key) in enumerate([('Subtotal','subtotal'),('IVA','impuesto'),('Total de venta','total')],2):
            fila(resumen,i,[label,totales[key],moneda],{2:'#,##0.00'})
        for cell in resumen[4]: cell.font = Font(bold=True,color='001D6C')
        metadata(wb,e,'Propuesta económica de venta; formato auxiliar para integrar las bases', [('Versión económica',f'V{v.version}'),('Estado de la versión',estado),('Moneda',moneda),('Nota','Importes de la versión guardada. Verificar el formato exigido por la dependencia. No sustituye el documento oficial ni el fallo.')])
        return wb
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValidationError('La versión económica no tiene una estructura exportable o sus importes no concilian.') from exc


def descargar(wb, name):
    b = BytesIO()
    try: wb.save(b)
    finally: wb.close()
    b.seek(0)
    response = FileResponse(b, as_attachment=True, filename=re.sub(r'[^A-Za-z0-9_.-]','-',name),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_safe
def exportar_partidas(request, uuid):
    exigir_permiso(request.user, 'ver')
    e = get_object_or_404(ExpedienteLicitacion, uuid=uuid)
    try:
        partidas = list(e.partidas_mercado.order_by('pk'))
        if not partidas: raise ValidationError('Todavía no hay partidas registradas para exportar.')
        return descargar(libro_partidas(e, partidas), f'{e.folio}-partidas.xlsx')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
        return redirect('licitaciones:expediente_mercado', uuid=e.uuid)


@login_required
@require_safe
def exportar_propuesta(request, uuid, version):
    exigir_permiso(request.user, 'ver')
    e = get_object_or_404(ExpedienteLicitacion, uuid=uuid)
    try:
        v, estado = version_exportable(e)
        if not v or v.pk != version:
            raise ValidationError('La versión ya no está disponible para exportación. Consulta la propuesta vigente o presentada.')
        return descargar(libro_propuesta(e,v,estado), f'{e.folio}-propuesta-V{v.version}.xlsx')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
        return redirect('licitaciones:expediente_economia', uuid=e.uuid)
