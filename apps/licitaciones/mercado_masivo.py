"""Importación y comparación masivas: sólo preparación, confirmación explícita y escritura atómica."""
import csv
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from decimal import Decimal, InvalidOperation
from itertools import combinations
from django import forms
from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from apps.almacen.models import UnidadMedidaAlmacen
from .models import ExpedienteLicitacion
from .models.mercado import PartidaLicitacion as Partida, CotizacionMercadoLicitacion as Cotizacion, OfertaPartidaLicitacion as Oferta, dinero
from .services.permisos import exigir_permiso
from .services.transferencia_economica import invalidar_si_cambio

TIPOS={'masivo_partidas','masivo_precios','matriz','sugerir'}
MAX=500
SALT='licitaciones.masivo.24.25.v1'

def norm(v):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',str(v or '')) if not unicodedata.combining(c)).casefold().split())

def txt(v):
    return '' if v is None else str(v).strip()

def num(v, sep, field):
    s=txt(v)
    if not s or isinstance(v,bool): raise ValidationError(f'{field}: introduce un número.')
    if isinstance(v,(int,float,Decimal)): s=str(v)
    elif sep==',':
        if not re.fullmatch(r'\d+(,\d+)?',s): raise ValidationError(f'{field}: usa coma decimal, sin separador de miles.')
        s=s.replace(',','.')
    elif not re.fullmatch(r'\d+(\.\d+)?',s): raise ValidationError(f'{field}: usa punto decimal, sin separador de miles.')
    try: n=Decimal(s)
    except InvalidOperation: raise ValidationError(f'{field}: número inválido.')
    if not n.is_finite() or n<0: raise ValidationError(f'{field}: número no válido.')
    return n

class ImportForm(forms.Form):
    archivo=forms.FileField(required=False,label='Archivo Excel (.xlsx)')
    tabla=forms.CharField(required=False,max_length=600000,widget=forms.Textarea(attrs={'rows':6,'placeholder':'Pega aquí las celdas copiadas desde Excel'}),label='O pegar tabla de Excel')
    hoja=forms.CharField(required=False,max_length=31,label='Nombre de hoja (opcional)')
    cabecera=forms.IntegerField(min_value=1,max_value=100,initial=1,label='Fila de encabezados')
    columnas=forms.CharField(required=False,max_length=80,label='Columnas manuales (opcional)')
    decimal=forms.ChoiceField(choices=[('.', 'Punto: 1500.25'),(',', 'Coma: 1500,25')],label='Separador decimal',initial='.')
    actualizar=forms.BooleanField(required=False,label='Permitir actualizar precios existentes')
    def __init__(self,*a,tipo,**kw):
        super().__init__(*a,**kw)
        if tipo=='masivo_partidas': self.fields.pop('actualizar')
        for f in self.fields.values():
            if not isinstance(f.widget,forms.CheckboxInput): f.widget.attrs['class']='form-select' if isinstance(f.widget,forms.Select) else 'form-control'
    def clean(self):
        d=super().clean()
        if bool(d.get('archivo'))==bool(d.get('tabla')): raise ValidationError('Selecciona un Excel o pega una tabla, no ambos.')
        return d

from apps.core.validadores_archivos import validar_paquete_ooxml


def leer(d):
    f=d.get('archivo'); start=d['cabecera']-1
    if f:
        if not f.name.lower().endswith('.xlsx') or f.size>5*1024*1024: raise ValidationError('Usa un archivo XLSX de hasta 5 MB.')
        try:
            raw=f.read()
            validar_paquete_ooxml(io.BytesIO(raw), 'xl/workbook.xml', max_entradas=2000,
                                 max_descomprimido=40*1024**2)
            w=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
            try:
                if d['hoja'] and d['hoja'] not in w.sheetnames: raise ValidationError('No existe la hoja indicada.')
                s=w[d['hoja']] if d['hoja'] else w.worksheets[0]
                if (s.max_column or 0)>100 or (s.max_row or 0)>MAX+start+1: raise ValidationError('Máximo 500 filas de datos y 100 columnas por importación. Divide el archivo.')
                rows=[]
                for i,row in enumerate(s.iter_rows(max_col=s.max_column or 100)):
                    if i>MAX+start: raise ValidationError('Máximo 500 filas por importación.')
                    rows.append([c.value for c in row])
            finally: w.close()
        except ValidationError: raise
        except Exception: raise ValidationError('No se pudo leer el Excel. Verifica que sea XLSX válido y no esté protegido.')
    else:
        try: rows=list(csv.reader(io.StringIO(d['tabla']),delimiter='\t',strict=True))
        except csv.Error: raise ValidationError('No se pudo interpretar la tabla pegada.')
    if len(rows)<=start or len(rows)>MAX+start+1 or any(len(r)>100 for r in rows): raise ValidationError('Verifica la fila de encabezados y el límite de 500 filas y 100 columnas.')
    return rows[start],[(i+start+2,r) for i,r in enumerate(rows[start+1:]) if any(txt(v) for v in r)]

ALIASES={'numero':('partida','numero','no','no.','número de partida','numero de partida','id partida','nro','no. partida'), 'descripcion':('descripcion','concepto','producto','articulo','descripcion solicitada','bien o servicio'), 'unidad':('unidad','unidad de medida','um','u.m.'), 'cantidad':('cantidad','cant','cant.','cantidad solicitada'), 'precio':('precio','precio unitario','precio unitario sin iva','precio sin iva','costo unitario','p.u.','pu'), 'obs':('observaciones','marca modelo','marca, modelo o condiciones particulares','notas')}

def mapping(headers,d,tipo):
    keys=['numero','descripcion','unidad','cantidad'] if tipo=='masivo_partidas' else ['numero','precio','obs']
    required={'descripcion','unidad','cantidad'} if tipo=='masivo_partidas' else {'numero','precio'}
    out={}
    if d['columnas']:
        vals=d['columnas'].split(',')
        if len(vals)!=len(keys): raise ValidationError('Indica las columnas en el orden explicado; usa 0 para las opcionales ausentes.')
        try: out={k:int(v)-1 for k,v in zip(keys,vals) if int(v)!=0}
        except ValueError: raise ValidationError('Las columnas manuales deben ser números separados por comas.')
    else:
        for k in keys:
            found=[i for i,h in enumerate(headers) if norm(h) in {norm(x) for x in ALIASES[k]}]
            if len(found)>1: raise ValidationError(f'Hay varias columnas para {k}. Indica su posición manualmente.')
            if found: out[k]=found[0]
    if not required.issubset(out) or any(i<0 or i>=len(headers) for i in out.values()) or len(set(out.values()))!=len(out): raise ValidationError('No se reconocieron las columnas requeridas o la asignación no es válida.')
    return out

def unidades():
    out={}
    for u in UnidadMedidaAlmacen.objects.filter(activo=True):
        for v in (u.clave,u.nombre): out.setdefault(norm(v),set()).add(u.clave)
    for alias,targets in {'pza':('pieza','pza','h87'),'pzas':('pieza','pza','h87'),'piezas':('pieza','pza','h87'),'m':('metro','m','mtr'),'metros':('metro','m','mtr'),'servicio':('servicio','serv','e48')}.items():
        if alias not in out:
            matches=set().union(*(out.get(norm(t),set()) for t in targets));
            if matches: out[alias]=matches
    return out

def snapshot(e):
    rows=[list(e.partidas_mercado.order_by('pk').values_list('pk','numero','descripcion','unidad','cantidad','actualizado_en')),list(e.cotizaciones_mercado.order_by('pk').values_list('pk','activa','moneda','envio','otros_costos','vigencia_hasta','actualizado_en')),list(Oferta.objects.filter(partida__expediente=e,cotizacion__expediente=e).order_by('pk').values_list('pk','partida_id','cotizacion_id','precio_unitario','observaciones','seleccionada','actualizado_en'))]
    return hashlib.sha256(json.dumps(rows,default=str,ensure_ascii=False).encode()).hexdigest()

def part_rows(e, rows, mp, sep):
    existing=list(e.partidas_mercado.all()); used={norm(p.numero) for p in existing}; exact={(norm(p.descripcion),norm(p.unidad),p.cantidad) for p in existing}; um=unidades()
    reserved={norm(r[mp['numero']]) for _,r in rows if 'numero' in mp and mp['numero']<len(r) and txt(r[mp['numero']])}; seq=max((int(p.numero) for p in existing if p.numero.isascii() and p.numero.isdecimal()),default=0)
    result=[]; errors=[]
    for line,r in rows:
        try:
            get=lambda k: r[mp[k]] if k in mp and mp[k]<len(r) else None
            if any(isinstance(get(k),str) and get(k).startswith('=') for k in mp): raise ValidationError('Pega valores, no fórmulas.')
            n=txt(get('numero')); desc=txt(get('descripcion')); unit=um.get(norm(get('unidad')),set()); q=num(get('cantidad'),sep,'Cantidad')
            if not desc or len(desc)>3000: raise ValidationError('Descripción requerida (máximo 3000 caracteres).')
            if len(unit)!=1: raise ValidationError(f'Unidad no reconocida o ambigua: {txt(get("unidad"))}. Usa una clave activa de Almacén.')
            unit=next(iter(unit)); key=(norm(desc),norm(unit),q)
            if not n:
                if key in exact: raise ValidationError('Partida idéntica existente o repetida. Indica número de partida explícito si corresponde a otra partida.')
                seq+=1
                while norm(str(seq)) in used|reserved: seq+=1
                n=str(seq)
            if norm(n) in used: raise ValidationError(f'Partida {n} duplicada. No se reemplazan partidas existentes.')
            obj=Partida(expediente=e,numero=n,descripcion=desc,unidad=unit,cantidad=q)
            obj.clean_fields(exclude=['creado_por','actualizado_por','producto']); used.add(norm(n));exact.add(key)
            result.append(dict(numero=n,descripcion=desc,unidad=unit,cantidad=str(q)))
        except ValidationError as exc: errors.append(f'Fila {line}: '+ '; '.join(exc.messages))
    return result,errors

def price_rows(e, source, sep, update):
    parts={norm(p.numero):p for p in e.partidas_mercado.all()}; cots={str(c.pk):c for c in e.cotizaciones_mercado.filter(activa=True)}
    old={(o.partida_id,o.cotizacion_id):o for o in Oferta.objects.filter(partida__expediente=e,cotizacion__expediente=e)}
    result=[]; errors=[]; seen=set()
    for line,n,cid,price,obs in source:
        try:
            p=parts.get(norm(n)); c=cots.get(str(cid))
            if not p or not c: raise ValidationError('Partida o cotización activa no pertenece al expediente.')
            key=(p.pk,c.pk)
            if key in seen: raise ValidationError('Precio repetido para esta partida y cotización.')
            seen.add(key); val=num(price,sep,'Precio'); prev=old.get(key)
            otext=prev.observaciones if obs is None and prev else txt(obs)
            if len(otext)>250: raise ValidationError('Observaciones: máximo 250 caracteres.')
            if prev and prev.precio_unitario==val and prev.observaciones==otext: continue
            if prev and not update: raise ValidationError('Ya existe un precio. Activa la actualización de precios existentes para reemplazarlo.')
            obj=Oferta(partida=p,cotizacion=c,precio_unitario=val,observaciones=otext)
            obj.clean_fields(exclude=['creado_por','actualizado_por']);
            result.append(dict(partida=p.pk,cotizacion=c.pk,numero=p.numero,descripcion=p.descripcion,proveedor=c.nombre_proveedor,moneda=c.moneda,precio=str(val),anterior=str(prev.precio_unitario) if prev else None,obs=otext,seleccionada=bool(prev and prev.seleccionada)))
        except ValidationError as exc: errors.append(f'Fila {line}: '+ '; '.join(exc.messages))
    return result,errors

def propuesta(e):
    parts=list(e.partidas_mercado.all()); hoy=timezone.localdate(); quotes=[c for c in e.cotizaciones_mercado.filter(activa=True) if not c.vigencia_hasta or c.vigencia_hasta>=hoy]
    if not parts: return [],['Registra partidas primero.']
    if len(parts)>MAX: return [],['El cálculo automático admite hasta 500 partidas; usa el comparativo manual.']
    offers=list(Oferta.objects.filter(partida__expediente=e,cotizacion__expediente=e,cotizacion__in=quotes).select_related('partida','cotizacion'))
    plans=[]; warnings=[]
    for cur in sorted({c.moneda for c in quotes}):
        ids=sorted({o.cotizacion_id for o in offers if o.cotizacion.moneda==cur}); group={p.pk:[] for p in parts}
        for o in offers:
            if o.cotizacion.moneda==cur: group[o.partida_id].append(o)
        if any(not g for g in group.values()): warnings.append(f'{cur}: no cubre todas las partidas con cotizaciones vigentes.'); continue
        if len(ids)>10: warnings.append(f'{cur}: más de 10 cotizaciones vigentes. Compara manualmente o archiva las descartadas.'); continue
        # Precalcular importes para enumerar subconjuntos sin consultas adicionales.
        group={k:sorted([(o.importe,o.cotizacion_id,o.pk) for o in v]) for k,v in group.items()}; fees={c.pk:c.envio+c.otros_costos for c in quotes}; best=None
        for size in range(1,len(ids)+1):
            for subset in combinations(ids,size):
                ss=set(subset); chosen=[]; cost=Decimal(0); used=set()
                for opts in group.values():
                    a=next((x for x in opts if x[1] in ss),None)
                    if a is None: break
                    cost+=a[0];used.add(a[1]);chosen.append(a[2])
                else:
                    extras=sum((fees[i] for i in used),Decimal(0)); total=cost+extras; rank=(total,len(used),tuple(chosen))
                    if best is None or rank<best[0]: best=(rank,chosen,cost,extras)
        if best:
            _, chosen,cost,extras=best; byid={o.pk:o for o in offers}; rows=[dict(numero=byid[i].partida.numero,descripcion=byid[i].partida.descripcion,proveedor=byid[i].cotizacion.nombre_proveedor,precio=str(byid[i].precio_unitario),importe=str(byid[i].importe)) for i in chosen]
            plans.append(dict(moneda=cur,total=str(cost+extras),material=str(cost),extras=str(extras),ids=chosen,rows=rows))
    if not plans and not warnings: warnings.append('No hay ofertas vigentes para comparar.')
    return plans,warnings

def token(e,actor,tipo,rows):
    value=signing.dumps(dict(e=str(e.pk),u=str(actor.pk),tipo=tipo,huella=snapshot(e),rows=rows),salt=SALT,compress=True)
    if len(value)>900000: raise ValidationError('La previsualización es demasiado grande; divide la importación.')
    return value

def plantilla(e,tipo,cot):
    w=Workbook(); s=w.active;s.title='Partidas' if tipo=='masivo_partidas' else 'Precios'
    if tipo=='masivo_partidas':
        s.append(['Partida','Descripción','Unidad','Cantidad']); u=w.create_sheet('Unidades activas');u.append(['Clave','Nombre'])
        for obj in UnidadMedidaAlmacen.objects.filter(activo=True).order_by('clave'): u.append([obj.clave,obj.nombre])
    else:
        s.append(['Partida','Precio unitario sin IVA','Observaciones','Descripción (consulta)','Cantidad (consulta)']); by={o.partida_id:o for o in cot.ofertas.all()}
        for p in e.partidas_mercado.all():
            o=by.get(p.pk);s.append([p.numero,float(o.precio_unitario) if o else None,o.observaciones if o else '',p.descripcion,float(p.cantidad)])
    for ws in w.worksheets:
        ws.freeze_panes='A2'
        for cell in ws[1]:
            from openpyxl.styles import Font, PatternFill
            cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='001D6C')
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width=45 if col[0].column==2 else 25
        # No permitir fórmulas provenientes de descripciones / identificadores guardados.
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type=='f': cell.data_type='s'
    b=io.BytesIO();w.save(b);r=HttpResponse(b.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');r['Content-Disposition']=f'attachment; filename="plantilla-{tipo}.xlsx"';return r

@transaction.atomic
def atender(request,e,actor,tipo):
    actor=exigir_permiso(actor,'editar')
    e=get_object_or_404(ExpedienteLicitacion.objects.select_for_update(),pk=e.pk)
    if e.estado!='EN_PREPARACION': raise PermissionDenied('La investigación sólo se modifica durante la preparación.')
    data=request.POST if request.method=='POST' else request.GET; cot=None; cid=data.get('cot','')
    if tipo=='masivo_precios' or (tipo=='matriz' and cid):
        if not cid.isdecimal(): raise PermissionDenied
        cot=get_object_or_404(Cotizacion,pk=cid,expediente=e,activa=True)
    if request.method=='GET' and data.get('plantilla')=='1' and tipo in {'masivo_partidas','masivo_precios'}: return plantilla(e,tipo,cot)
    ctx=dict(e=e,tipo=tipo,cot=cot,errors=[],preview=[],plans=[])
    if tipo in {'masivo_partidas','masivo_precios'}: ctx['form']=ImportForm(request.POST if request.method=='POST' and data.get('accion')!='confirmar' else None,request.FILES if request.method=='POST' else None,tipo=tipo)
    try:
        if request.method=='POST' and data.get('accion')=='confirmar':
            try: p=signing.loads(data.get('token',''),salt=SALT,max_age=1800)
            except signing.BadSignature: raise ValidationError('La previsualización caducó o no es válida. Vuelve a prepararla.')
            if (p['e'],p['u'],p['tipo'],p['huella'])!=(str(e.pk),str(actor.pk),tipo,snapshot(e)): raise ValidationError('La investigación cambió. Vuelve a previsualizar para evitar duplicados o sobrescrituras.')
            rows=p['rows']
            if tipo=='sugerir' and data.get('confirmar_condiciones')!='1': raise ValidationError('Confirma las condiciones de compra antes de aplicar la selección.')
            if cot and tipo in {'masivo_precios','matriz'} and any(r['cotizacion']!=cot.pk for r in rows): raise PermissionDenied
            with transaction.atomic():
                if tipo=='masivo_partidas':
                    for r in rows:
                        if not UnidadMedidaAlmacen.objects.filter(activo=True,clave=r['unidad']).exists(): raise ValidationError('Una unidad dejó de estar activa.')
                        o=Partida(expediente=e,numero=r['numero'],descripcion=r['descripcion'],unidad=r['unidad'],cantidad=Decimal(r['cantidad']),creado_por=actor,actualizado_por=actor);o.full_clean();o.save()
                elif tipo in {'masivo_precios','matriz'}:
                    for r in rows:
                        part=get_object_or_404(Partida,pk=r['partida'],expediente=e); c=get_object_or_404(Cotizacion,pk=r['cotizacion'],expediente=e,activa=True)
                        o=Oferta.objects.filter(partida=part,cotizacion=c).first() or Oferta(partida=part,cotizacion=c,creado_por=actor)
                        o.precio_unitario=Decimal(r['precio']);o.observaciones=r['obs'];o.actualizado_por=actor;o.full_clean();o.save()
                else:
                    ids=rows; selected=list(Oferta.objects.filter(pk__in=ids,partida__expediente=e,cotizacion__expediente=e,cotizacion__activa=True).select_related('cotizacion'))
                    if len(selected)!=len(ids) or len({o.partida_id for o in selected})!=e.partidas_mercado.count() or len(selected)!=e.partidas_mercado.count() or len({o.cotizacion.moneda for o in selected})!=1 or any(o.cotizacion.vigencia_hasta and o.cotizacion.vigencia_hasta<timezone.localdate() for o in selected): raise ValidationError('La combinación ya no está vigente.')
                    now=timezone.now(); Oferta.objects.filter(partida__expediente=e,cotizacion__expediente=e,seleccionada=True).exclude(pk__in=ids).update(seleccionada=False,actualizado_por=actor,actualizado_en=now); Oferta.objects.filter(pk__in=ids,seleccionada=False).update(seleccionada=True,actualizado_por=actor,actualizado_en=now)
                changed=invalidar_si_cambio(e)
            if changed: messages.warning(request,'El estudio cambió. Debes solicitar nuevamente la propuesta económica.')
            messages.success(request,f'{len(rows)} registros procesados correctamente.')
            return redirect('licitaciones:expediente_mercado',uuid=e.uuid)
        if request.method=='POST' and tipo in {'masivo_partidas','masivo_precios'} and ctx['form'].is_valid():
            d=ctx['form'].cleaned_data; h,rows=leer(d); mp=mapping(h,d,tipo)
            if tipo=='masivo_partidas': preview,errors=part_rows(e,rows,mp,d['decimal'])
            else:
                source=[]
                for line,r in rows:
                    g=lambda k:r[mp[k]] if k in mp and mp[k]<len(r) else None
                    if not txt(g('precio')): continue
                    source.append((line,g('numero'),cot.pk,g('precio'),g('obs')))
                preview,errors=price_rows(e,source,d['decimal'],d['actualizar'])
            ctx.update(preview=preview,errors=errors)
            if preview and not errors: ctx['token']=token(e,actor,tipo,preview)
            elif not preview and not errors: ctx['errors']=['No hay registros nuevos o modificados.']
        if request.method=='POST' and tipo=='matriz':
            try: rows=json.loads(data.get('cambios','[]'))
            except (ValueError,TypeError): raise ValidationError('Cambios de matriz inválidos.')
            if not isinstance(rows,list) or len(rows)>1000 or any(not isinstance(r,list) or len(r)!=3 or any(not isinstance(x,str) for x in r) for r in rows): raise ValidationError('Matriz inválida o demasiado grande.')
            if cot and any(r[1]!=str(cot.pk) for r in rows): raise PermissionDenied
            if data.get('huella')!=snapshot(e): raise ValidationError('La matriz cambió. Recarga antes de editar.')
            preview,errors=price_rows(e,[(i,*r,None) for i,r in enumerate(rows,1)],'.',True);ctx.update(preview=preview,errors=errors)
            if errors: ctx['matrix_retain']={(r[0],r[1]):r[2] for r in rows}
            if preview and not errors: ctx['token']=token(e,actor,tipo,preview)
            elif not errors: ctx['errors']=['No hay cambios de precios.']
        if tipo=='sugerir':
            plans,warnings=propuesta(e)
            for p in plans:p['token']=token(e,actor,tipo,p['ids'])
            ctx.update(plans=plans,warnings=warnings)
    except (ValidationError,IntegrityError) as exc:
        ctx['errors']=exc.messages if isinstance(exc,ValidationError) else ['No se pudo guardar; no se aplicó ningún cambio.']
    if tipo=='matriz':
        qs=list(e.cotizaciones_mercado.filter(activa=True)); ps=list(e.partidas_mercado.all()); ctx['cots']=qs; selected=[cot] if cot else qs
        ctx['cols']=selected;ctx['huella']=snapshot(e)
        if len(ps)*len(selected)>1000: ctx['limit']=True
        else:
            offers={(o.partida_id,o.cotizacion_id):o for o in Oferta.objects.filter(partida__expediente=e,cotizacion__expediente=e)}
            ctx['matrix']=[]
            for part in ps:
                cells=[]
                for c in selected:
                    original=format(offers[part.pk,c.pk].precio_unitario,'f') if (part.pk,c.pk) in offers else ''
                    cells.append(dict(c=c,precio=original,capturado=ctx.get('matrix_retain',{}).get((part.numero,str(c.pk)),original)))
                ctx['matrix'].append(dict(p=part,cells=cells))
    return render(request,'licitaciones/mercado_masivo.html',ctx)
