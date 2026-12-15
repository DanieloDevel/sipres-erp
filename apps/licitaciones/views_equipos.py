"""LIC-UX-LIC-30: consulta y exportación de equipos y fotografías."""
from io import BytesIO
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse,Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_safe
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from .models import ExpedienteLicitacion
from .models.logistica import RecepcionLicitacion,FotoRecepcionLicitacion
from .services.permisos import exigir_permiso


def registros(expediente):
    return RecepcionLicitacion.objects.filter(logistica__adquisicion__fallo__expediente=expediente).select_related('logistica__adquisicion').prefetch_related('series_equipos__entrega_contractual','fotos_equipos').order_by('pk')


def relacion_equipos(expediente):
    resultado=[]
    for r in registros(expediente):
        partes={str(p['id']):p for p in r.logistica.adquisicion.partidas}
        items=[dict(s=s,descripcion=partes.get(s.partida,{}).get('descripcion',s.partida),numero=partes.get(s.partida,{}).get('numero',s.partida)) for s in r.series_equipos.all()]
        resultado.append(dict(r=r,items=items,fotos=list(r.fotos_equipos.all())))
    return resultado

@login_required
@require_safe
def foto(request,uuid,pk,area):
    if area not in ('LICITACIONES','ALMACEN','DIRECCION'):raise PermissionDenied
    exigir_permiso(request.user,'ver',area)
    obj=get_object_or_404(FotoRecepcionLicitacion,pk=pk,recepcion__logistica__adquisicion__fallo__expediente__uuid=uuid)
    try:f=obj.archivo.open('rb')
    except (OSError,ValueError):raise Http404('Fotografía no disponible.')
    response=FileResponse(f,as_attachment=True,filename=obj.nombre_original,content_type='application/octet-stream')
    response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff'
    return response


def texto(celda,v):
    # Forzar texto incluso cuando una serie comienza con =, +, - o @.
    celda.value=ILLEGAL_CHARACTERS_RE.sub('',str(v or ''))[:32767];celda.data_type='s'

@login_required
@require_safe
def exportar(request,uuid):
    exigir_permiso(request.user,'ver')
    e=get_object_or_404(ExpedienteLicitacion,uuid=uuid)
    wb=Workbook();ws=wb.active;ws.title='Equipos';fotos=wb.create_sheet('Fotografías');rec=wb.create_sheet('Recepciones')
    ws.append(['Partida','Descripción','Número de serie','Proveedor','Recepción','Estado','Entrega oficial','Referencia'])
    fotos.append(['Recepción','Proveedor','Archivo','SHA-256'])
    rec.append(['Recepción','Proveedor','Partida','Descripción','Cantidad recibida','Series registradas','Liberación'])
    for x in relacion_equipos(e):
        r=x['r'];a=r.logistica.adquisicion;partes={str(p['id']):p for p in a.partidas}
        for item in x['items']:
            s=item['s'];ent=s.entrega_contractual
            values=[item['numero'],item['descripcion'],s.serie,a.proveedor_nombre,r.pk,'Vinculada a entrega oficial' if ent else ('Liberada a Licitaciones' if r.entregado_en else 'Recibida en Almacén'),ent.fecha.isoformat() if ent else '',ent.referencia if ent else '']
            row=ws.max_row+1
            for j,v in enumerate(values,1):texto(ws.cell(row,j),v)
        for f in x['fotos']:
            row=fotos.max_row+1
            for j,v in enumerate([r.pk,a.proveedor_nombre,f.nombre_original,f.sha256],1):texto(fotos.cell(row,j),v)
        for k,v in r.cantidades.items():
            row=rec.max_row+1;p=partes.get(k,{})
            for j,val in enumerate([r.pk,a.proveedor_nombre,p.get('numero',k),p.get('descripcion',''),v,sum(i['s'].partida==k for i in x['items']), 'Liberada' if r.entregado_en else 'En resguardo'],1):texto(rec.cell(row,j),val)
    for sh,widths in [(ws,[14,48,30,25,14,32,19,28]),(fotos,[15,25,50,70]),(rec,[15,25,14,48,20,20,20])]:
        sh.freeze_panes='A2';sh.auto_filter.ref=sh.dimensions
        for c in sh[1]:c.fill=PatternFill('solid',fgColor='001D6C');c.font=Font(color='FFFFFF',bold=True);c.alignment=Alignment(wrap_text=True)
        for i,w in enumerate(widths,1):sh.column_dimensions[sh.cell(1,i).column_letter].width=w
    stream=BytesIO();wb.save(stream);stream.seek(0)
    return FileResponse(stream,as_attachment=True,filename=f'{e.folio}-equipos.xlsx',content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
