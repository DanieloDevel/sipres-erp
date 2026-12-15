"""LIC-UX-LIC-27: operaciones documentales agrupadas, sin modificar evidencias previas."""
import csv
import io
import re
import shutil
import tempfile
import unicodedata
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, IntegrityError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe
from openpyxl import load_workbook, Workbook
from .models import (ExpedienteLicitacion, RequisitoDocumentalLicitacion as Req,
                     VersionDocumentoLicitacion as Version, PresentacionLicitacion,
                     FalloLicitacion, ContratoLicitacion)
from .services.permisos import exigir_permiso
from .views_documentos import EDITABLES, validar_documento, guardar_version

MAX_LOTE = 95 * 1024**2
MAX_ZIP = 1024**3


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(s or '').strip().casefold()) if not unicodedata.combining(c))


def categoria(v):
    for k, label in Req.Categoria.choices:
        if norm(v) in (norm(k), norm(label)):
            return k
    raise ValidationError('Categoría desconocida: '+str(v)[:100])


def booleano(v):
    if norm(v) in ('si','s','1','true','obligatorio'): return True
    if norm(v) in ('no','n','0','false','opcional',''): return False
    raise ValidationError('Obligatorio debe indicar Sí o No.')


def req_rows(archivo, texto, cat):
    if bool(archivo) == bool(texto.strip()):
        raise ValidationError('Selecciona un Excel o pega la tabla, no ambos.')
    if archivo:
        if Path(archivo.name).suffix.lower() != '.xlsx' or archivo.size > 5*1024**2:
            raise ValidationError('Utiliza un XLSX de hasta 5 MB.')
        try:
            with ZipFile(archivo) as z:
                if len(z.infolist())>1000 or sum(i.file_size for i in z.infolist())>40*1024**2 or any('vbaproject' in i.filename.lower() for i in z.infolist()):
                    raise ValidationError('El Excel excede los límites permitidos o contiene macros.')
            archivo.seek(0)
            wb=load_workbook(archivo,read_only=True,data_only=True,keep_links=False)
            try:
                ws=wb.active
                if ws.max_row and ws.max_row>501: raise ValidationError('Usa una hoja de hasta 500 filas de requisitos más encabezados.')
                if ws.max_column and ws.max_column>30: raise ValidationError('Usa una hoja de hasta 30 columnas.')
                rows=list(ws.iter_rows(max_row=502,max_col=min(ws.max_column or 30,30),values_only=True))
            finally: wb.close()
        except ValidationError: raise
        except Exception as exc: raise ValidationError('No se pudo leer el Excel.') from exc
    else:
        if len(texto)>500000: raise ValidationError('La tabla pegada excede el límite.')
        rows=list(csv.reader(io.StringIO(texto),delimiter='\t'))
    if not rows: raise ValidationError('La tabla está vacía.')
    header=[norm(v) for v in rows[0]]
    aliases={'nombre':('nombre','requisito','nombre del requisito','documento'), 'categoria':('categoria',), 'obligatorio':('obligatorio','requerido'), 'observaciones':('observaciones','notas')}
    cols={}
    for key,names in aliases.items():
        matches=[i for i,h in enumerate(header) if h in names]
        if len(matches)>1: raise ValidationError('Encabezado repetido: '+key)
        if matches: cols[key]=matches[0]
    if 'nombre' not in cols: raise ValidationError('La primera fila debe incluir el encabezado Nombre o Requisito.')
    datos=[]; seen=set(); errores=[]
    for n,row in enumerate(rows[1:],2):
        if not any(v is not None and str(v).strip() for v in row): continue
        if len(datos)>=500 or n>501: raise ValidationError('Máximo 500 filas por importación.')
        def val(k):
            i=cols.get(k); return str(row[i]).strip() if i is not None and i<len(row) and row[i] is not None else ''
        try:
            nombre=val('nombre'); obs=val('observaciones'); c=categoria(val('categoria') or cat)
            if not nombre or len(nombre)>220 or len(obs)>4000: raise ValidationError('Nombre obligatorio (máximo 220 caracteres); observaciones máximo 4000.')
            obligatorio=booleano(val('obligatorio'))
            key=(c,norm(nombre))
            if key in seen: raise ValidationError('Requisito duplicado en el lote.')
            seen.add(key); datos.append((c,nombre,obligatorio,obs))
        except ValidationError as exc: errores.append(f'Fila {n}: {exc.messages[0]}')
    if errores: raise ValidationError(errores[:30])
    if not datos: raise ValidationError('No hay requisitos para importar.')
    return datos


def hash_archivo(f):
    h=sha256()
    for b in f.chunks(): h.update(b)
    f.seek(0)
    return h.hexdigest()


@login_required
@require_http_methods(['GET','POST'])
def lote(request,uuid):
    actor=exigir_permiso(request.user,'editar')
    e=get_object_or_404(ExpedienteLicitacion,uuid=uuid)
    if e.estado not in EDITABLES: raise PermissionDenied('La documentación ya no admite cambios.')
    errores=[]; accion=request.POST.get('accion',''); texto=request.POST.get('texto',''); cat=request.POST.get('categoria','OTROS'); obligatorio=request.POST.get('obligatorio')=='1'
    if request.method=='POST':
        guardados=[]
        try:
            if accion not in ('archivos','requisitos'): raise Http404
            cat=categoria(cat)
            if request.POST.get('confirmar')!='1': raise ValidationError('Confirma la incorporación del lote.')
            archivos=request.FILES.getlist('archivos') if accion=='archivos' else []
            preparados=[]
            if accion=='archivos':
                if not archivos or len(archivos)>50 or sum(f.size for f in archivos)>MAX_LOTE:
                    raise ValidationError('Selecciona de 1 a 50 archivos; máximo 95 MB en conjunto. Para un documento mayor usa la carga individual.')
                seen=set(); errores_arch=[]
                for f in archivos:
                    nombre=Path(f.name).stem.strip()
                    try:
                        if not nombre or len(nombre)>220: raise ValidationError('Nombre de requisito inválido (máximo 220 caracteres).')
                        if norm(nombre) in seen: raise ValidationError('Nombre repetido en el lote.')
                        seen.add(norm(nombre)); validar_documento(f); preparados.append((nombre,f,hash_archivo(f)))
                    except ValidationError as exc: errores_arch.append(f'{f.name}: {exc.messages[0]}')
                if errores_arch: raise ValidationError(errores_arch)
            else: datos=req_rows(request.FILES.get('excel'),texto,cat)
            nuevos=0; omitidos=0
            with transaction.atomic():
                e=ExpedienteLicitacion.objects.select_for_update().get(pk=e.pk)
                if e.estado not in EDITABLES: raise PermissionDenied('El expediente cambió de estado.')
                existentes={(r.categoria,norm(r.nombre)):r for r in e.requisitos_documentales.all()}
                if accion=='archivos':
                    for nombre,f,digest in preparados:
                        r=existentes.get((cat,norm(nombre)))
                        if r:
                            actual=r.versiones.first()
                            if actual:
                                if actual.sha256==digest: omitidos+=1; continue
                                raise ValidationError(f'{nombre}: ya existe una versión diferente. Usa Nueva versión para reemplazarla expresamente.')
                        else:
                            r=Req.objects.create(expediente=e,categoria=cat,nombre=nombre,obligatorio=obligatorio,creado_por=actor)
                        v=guardar_version(r,f,actor,nota='Carga documental por lote.')
                        guardados.append((v.archivo.storage,v.archivo.name)); nuevos+=1
                else:
                    for c,nombre,ob,obs in datos:
                        if (c,norm(nombre)) in existentes: omitidos+=1; continue
                        Req.objects.create(expediente=e,categoria=c,nombre=nombre,obligatorio=ob,observaciones=obs,creado_por=actor); nuevos+=1
            guardados.clear()
            messages.success(request,f'Lote guardado: {nuevos} incorporados, {omitidos} existentes sin cambios.')
            return redirect('licitaciones:expediente_documentos',uuid=e.uuid)
        except (ValidationError,IntegrityError,OSError) as exc:
            for storage,name in guardados:
                try: storage.delete(name)
                except OSError: pass
            errores=exc.messages if isinstance(exc,ValidationError) else ['No se guardó el lote. Revisa los documentos o vuelve a intentar.']
        except BaseException:
            for storage,name in guardados:
                try: storage.delete(name)
                except OSError: pass
            raise
    return render(request,'licitaciones/documentos_lote.html',dict(e=e,errores=errores,accion=accion,texto=texto,cat=cat,obligatorio=obligatorio,categorias=Req.Categoria.choices))


@login_required
@require_safe
def plantilla(request,uuid):
    exigir_permiso(request.user,'editar')
    get_object_or_404(ExpedienteLicitacion,uuid=uuid)
    wb=Workbook(); ws=wb.active; ws.title='Requisitos'; ws.append(['Nombre','Categoría','Obligatorio','Observaciones'])
    for c,w in zip('ABCD',(45,25,16,55)): ws.column_dimensions[c].width=w
    ws.freeze_panes='A2'; b=io.BytesIO(); wb.save(b); b.seek(0)
    res=FileResponse(b,as_attachment=True,filename='Plantilla_requisitos.xlsx'); res['Cache-Control']='private, no-store'; return res


def seguro(s):
    return re.sub(r'[^\w. -]','_',str(s),flags=re.UNICODE).strip(' .')[:130] or 'documento'


@login_required
@require_safe
def paquete(request,uuid):
    exigir_permiso(request.user,'ver')
    e=get_object_or_404(ExpedienteLicitacion,uuid=uuid)
    elementos=[]; pendientes=[]
    historial=request.GET.get('historial')=='1'
    for r in e.requisitos_documentales.prefetch_related('versiones'):
        vs=list(r.versiones.all())
        if not vs: pendientes.append(f'{r.get_categoria_display()} / {r.nombre}'); continue
        for v in vs if historial else vs[:1]:
            elementos.append((f'01_Documentacion/{seguro(r.get_categoria_display())}/{r.pk}_{seguro(r.nombre)}/v{v.version}_{seguro(v.nombre_original)}',v.archivo))
    for pref,model in [('02_Presentacion',PresentacionLicitacion),('03_Fallo',FalloLicitacion)]:
        o=model.objects.filter(expediente=e).first()
        if o: elementos.append((f'{pref}/{seguro(o.nombre_original)}',o.archivo))
    contrato=ContratoLicitacion.objects.filter(expediente=e).select_related('documento').first()
    if contrato:
        def incluir(o,dir):
            f=o.documento.archivo if o.documento_id else o.archivo
            if f: elementos.append((f'04_Contrato/{dir}/{o.pk}_{seguro(o.nombre_original)}',f))
        incluir(contrato,'Contrato')
        for o in contrato.entregas.select_related('documento'): incluir(o,'Entregas')
        for o in contrato.obligaciones.select_related('documento'): incluir(o,'Obligaciones')
    if not elementos: messages.warning(request,'Todavía no hay documentos para descargar.'); return redirect('licitaciones:expediente_documentos',uuid=e.uuid)
    spool=tempfile.TemporaryFile(); total=0; faltantes=[]
    try:
        with ZipFile(spool,'w',compression=ZIP_DEFLATED,compresslevel=1,allowZip64=True) as z:
            for nombre,f in elementos:
                try:
                    if not f or not f.storage.exists(f.name): faltantes.append(nombre); continue
                    size=f.size
                    if total+size>MAX_ZIP: raise ValidationError('El paquete supera 1 GB. Descarga los documentos por separado.')
                    with f.open('rb') as src,z.open(nombre,'w',force_zip64=True) as dst:
                        shutil.copyfileobj(src,dst,1024*1024)
                    total+=size
                except (OSError,ValueError): raise ValidationError('No se pudo leer un documento. Descarga individualmente los archivos disponibles.')
            z.writestr('LEEME.txt','Expediente: '+str(e.folio)+'\nVersiones: '+('todas' if historial else 'vigentes')+'\nIncluye checklist, presentación, fallo y evidencias contractuales. No incluye XML fiscales ni comprobantes financieros.\n\nRequisitos sin archivo:\n'+'\n'.join(pendientes)+'\n\nArchivos no disponibles:\n'+'\n'.join(faltantes))
        spool.seek(0)
    except ValidationError as exc:
        spool.close(); messages.error(request,exc.messages[0]); return redirect('licitaciones:expediente_documentos',uuid=e.uuid)
    except BaseException:
        spool.close(); raise
    res=FileResponse(spool,as_attachment=True,filename=f'{seguro(e.folio)}-documentacion.zip',content_type='application/zip')
    res['Cache-Control']='private, no-store'; res['X-Content-Type-Options']='nosniff'; return res
