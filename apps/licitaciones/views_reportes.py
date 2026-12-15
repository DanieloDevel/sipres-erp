from collections import Counter, defaultdict
from decimal import Decimal as D
from io import BytesIO
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.urls import reverse
from .services.facturacion import acceso_finanzas_licitacion
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import ExpedienteLicitacion, DependenciaLicitacion
from .services.cierre import ADJUDICADAS, TERMINALES, cerrar, evaluar
from .services.facturacion import resumen
from .services.permisos import exigir_permiso
from .views_cumplimiento import partidas
from apps.direccion.models import Empresa


class Filtros(forms.Form):
    q = forms.CharField(required=False, max_length=180, label='Buscar expediente')
    empresa = forms.ModelChoiceField(queryset=Empresa.objects.all().order_by('pk'), required=False, label='Empresa')
    dependencia = forms.ModelChoiceField(queryset=DependenciaLicitacion.objects.all(), required=False, label='Dependencia')
    estado = forms.ChoiceField(choices=[('', 'Todos')]+list(ExpedienteLicitacion.Estado.choices), required=False, label='Estado')
    desde = forms.DateField(required=False, label='Registrado desde', widget=forms.DateInput(attrs={'type':'date'}))
    hasta = forms.DateField(required=False, label='Registrado hasta', widget=forms.DateInput(attrs={'type':'date'}))
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in self.fields.values():
            f.widget.attrs['class'] = 'form-select' if isinstance(f.widget, forms.Select) else 'form-control'
    def clean(self):
        d=super().clean()
        if d.get('desde') and d.get('hasta') and d['desde'] > d['hasta']:
            raise ValidationError('La fecha inicial no puede superar la fecha final.')
        return d


class CierreForm(forms.Form):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    observaciones = forms.CharField(max_length=4000, label='Observaciones finales', widget=forms.Textarea(attrs={'class':'form-control','rows':4}))
    confirma = forms.BooleanField(label='Confirmo que se revisó el contrato completo, incluidas sus obligaciones y evidencias, y que no quedan compromisos de cierre pendientes; las garantías vigentes continuarán bajo seguimiento.')


def consulta():
    return ExpedienteLicitacion.objects.select_related('empresa','dependencia','responsable','presentacion_oficial','fallo_oficial','contrato_licitacion','solicitud_facturacion__prefactura','solicitud_facturacion__factura','cierre_contractual')


def datos_reportes(form):
    qs = consulta()
    if not form.is_valid(): qs=qs.none()
    else:
        d=form.cleaned_data
        if d['q']: qs=qs.filter(Q(folio__icontains=d['q'])|Q(objeto__icontains=d['q'])|Q(numero_procedimiento__icontains=d['q'])|Q(dependencia__nombre__icontains=d['q']))
        for campo in ('empresa','dependencia','estado'):
            if d[campo]: qs=qs.filter(**{campo:d[campo]})
        if d['desde']:qs=qs.filter(creado_en__date__gte=d['desde'])
        if d['hasta']:qs=qs.filter(creado_en__date__lte=d['hasta'])
    filas=[]; estados=Counter(); resultados=Counter(); monedas=defaultdict(lambda:dict(adjudicado=D(0),facturado=D(0),cobrado=D(0),saldo=D(0),por_facturar=D(0)))
    hoy=timezone.localdate(); adjudicadas=presentadas=falladas=cerradas=atrasadas=vencidas=listos=obligaciones_vencidas=0
    for e in qs:
        fallo=getattr(e,'fallo_oficial',None); c=getattr(e,'contrato_licitacion',None); s=getattr(e,'solicitud_facturacion',None); cierre=getattr(e,'cierre_contractual',None)
        adjudicada=bool(fallo and fallo.resultado in ADJUDICADAS)
        fiscal=resumen(s); f=fiscal['factura']
        cantidades=partidas(fallo,c) if adjudicada else []
        completas=sum(x['pendiente']==0 and x['entregada']<=x['liberada'] for x in cantidades)
        entrega_vencida=bool(e.estado not in TERMINALES and c and c.fecha_limite<hoy and (not cantidades or completas<len(cantidades)))
        cobro_vencido=bool(f and s.fecha_limite<hoy and fiscal['saldo']>0)
        obligaciones_vencidas+=c.obligaciones.filter(cumplida_en__isnull=True,fecha_limite__lt=hoy).count() if c and e.estado not in TERMINALES else 0
        listo=bool(e.estado=='EN_CUMPLIMIENTO' and adjudicada and evaluar(e)['listo'])
        moneda=fallo.moneda if adjudicada else ''
        adjudicado=fallo.total if adjudicada else D(0)
        por_facturar=adjudicado-fiscal['facturado']
        if adjudicada:
            m=monedas[moneda];m['adjudicado']+=adjudicado;m['facturado']+=fiscal['facturado'];m['cobrado']+=fiscal['cobrado'];m['saldo']+=fiscal['saldo'];m['por_facturar']+=por_facturar
        estados[e.get_estado_display()]+=1
        resultado=fallo.get_resultado_display() if fallo else 'Sin fallo registrado'
        resultados[resultado]+=1
        adjudicadas+=adjudicada; falladas+=bool(fallo);presentadas+=bool(fallo or getattr(e,'presentacion_oficial',None));cerradas+=bool(cierre);atrasadas+=entrega_vencida;vencidas+=cobro_vencido;listos+=listo
        filas.append(dict(e=e,resultado=resultado,moneda=moneda,adjudicado=adjudicado,facturado=fiscal['facturado'],cobrado=fiscal['cobrado'],saldo=fiscal['saldo'],por_facturar=por_facturar,entregas=f'{completas}/{len(cantidades)}' if cantidades else '—',fiscal=fiscal['estado'] if adjudicada else 'No aplica',entrega_vencida=entrega_vencida,cobro_vencido=cobro_vencido,listo=listo,cierre=cierre))
    tasa=round(100*adjudicadas/falladas,1) if falladas else None
    kpis=[('Expedientes',len(filas)),('Presentados',presentadas),('Fallos registrados',falladas),('Adjudicados',adjudicadas),('Tasa de adjudicación',f'{tasa}%' if tasa is not None else '—'),('Cierres contractuales',cerradas),('Listos para cerrar',listos),('Entregas vencidas',atrasadas),('Cobros vencidos',vencidas),('Obligaciones vencidas',obligaciones_vencidas)]
    return dict(filas=filas,estados=sorted(estados.items()),resultados=sorted(resultados.items()),monedas=sorted(monedas.items()),kpis=kpis,hoy=hoy,form=form,filtros_validos=form.is_valid())


def excel(data):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb=Workbook(); ws=wb.active; ws.title='Expedientes'
    ws.append(['Folio','Empresa','Dependencia','Procedimiento','Estado','Resultado','Fecha de registro','Moneda','Adjudicado','Facturado','Cobrado','Saldo CFDI','Por facturar','Partidas completas','Estado de cobranza','Entrega vencida','Cobro vencido','Listo para cierre','Fecha cierre contractual'])
    for r in data['filas']:
        e=r['e']; ws.append([e.folio,str(e.empresa),str(e.dependencia),e.numero_procedimiento,e.get_estado_display(),r['resultado'],timezone.localtime(e.creado_en).date(),r['moneda'],r['adjudicado'] if r['moneda'] else None,r['facturado'] if r['moneda'] else None,r['cobrado'] if r['moneda'] else None,r['saldo'] if r['moneda'] else None,r['por_facturar'] if r['moneda'] else None,r['entregas'],r['fiscal'],'Sí' if r['entrega_vencida'] else 'No','Sí' if r['cobro_vencido'] else 'No','Sí' if r['listo'] else 'No',timezone.localtime(r['cierre'].registrado_en).date() if r['cierre'] else None])
    for row in ws.iter_rows(min_row=2):
        for cell in row[8:13]:cell.number_format='#,##0.00;[Red]-#,##0.00'
    ws.auto_filter.ref=ws.dimensions
    k=wb.create_sheet('Indicadores'); k.append(['Indicador','Valor']);
    for nombre,valor in data['kpis']:k.append([nombre,valor])
    m=wb.create_sheet('Importes por moneda');m.append(['Moneda','Adjudicado','Facturado','Cobrado','Saldo CFDI','Por facturar'])
    for moneda, v in data['monedas']:m.append([moneda,v['adjudicado'],v['facturado'],v['cobrado'],v['saldo'],v['por_facturar']])
    for row in m.iter_rows(min_row=2):
        for cell in row[1:]:cell.number_format='#,##0.00;[Red]-#,##0.00'
    for nombre, registros in [('Estados',data['estados']),('Resultados',data['resultados'])]:
        sh=wb.create_sheet(nombre);sh.append([nombre,'Total'])
        for registro in registros:sh.append(registro)
    for sh in wb:
        sh.freeze_panes='A2'
        for row in sh:
            for cell in row:
                # Exportar texto del usuario como texto literal, nunca como fórmula.
                if isinstance(cell.value,str):cell.data_type='s'
                if cell.row==1:cell.font=Font(color='FFFFFF',bold=True);cell.fill=PatternFill('solid',fgColor='001D6C');cell.alignment=Alignment(wrap_text=True,vertical='center')
        sh.row_dimensions[1].height=32
        for col in sh.columns:
            sh.column_dimensions[get_column_letter(col[0].column)].width=min(48,max(15,max(len(str(c.value or '')) for c in col)+2))
    b=BytesIO();wb.save(b);return b.getvalue()


def descarga(data, tipo, nombre, template=None):
    if tipo=='xlsx':contenido=excel(data);mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    else:
        from weasyprint import HTML
        contenido=HTML(string=render_to_string(template,data)).write_pdf();mime='application/pdf'
    response=HttpResponse(contenido,content_type=mime)
    response['Content-Disposition']=f'attachment; filename="{nombre}.{tipo}"'
    response['Cache-Control']='private, no-store';response['X-Content-Type-Options']='nosniff'
    return response


@login_required
@require_safe
def reportes(request):
    exigir_permiso(request.user,'ver')
    form=Filtros(request.GET);data=datos_reportes(form)
    tipo=request.GET.get('exportar')
    if tipo in ('xlsx','pdf') and data['filtros_validos']:
        return descarga(data,tipo,'SiPREs-Licitaciones-'+data['hoy'].isoformat(),'licitaciones/reportes_pdf.html')
    return render(request,'licitaciones/reportes.html',data)


@login_required
@require_http_methods(['GET','POST'])
def cierre(request,uuid):
    actor=exigir_permiso(request.user,'ver')
    e=get_object_or_404(consulta(),uuid=uuid)
    if request.method=='POST':
        exigir_permiso(actor,'autorizar');form=CierreForm(request.POST)
        if form.is_valid():
            try:cerrar(actor=actor,expediente_id=e.pk,version=form.cleaned_data['version'],observaciones=form.cleaned_data['observaciones'])
            except ValidationError as exc:messages.error(request,' '.join(exc.messages))
            else:messages.success(request,'Cierre contractual registrado. El expediente queda en consulta histórica.')
        else:messages.error(request,'Confirma la revisión contractual y registra las observaciones finales.')
        return redirect('licitaciones:expediente_cierre',uuid=e.uuid)
    registro=getattr(e,'cierre_contractual',None)
    d=evaluar(e)
    rutas={'Fallo adjudicado':'expediente_seguimiento','Contrato firmado':'expediente_cumplimiento','Entregas contractuales':'expediente_cumplimiento','Obligaciones registradas':'expediente_cumplimiento','Pagos a proveedores':'expediente_adquisiciones','Logística y resguardo':'expediente_adquisiciones','Factura registrada':'expediente_facturacion','Cobranza liquidada':'expediente_facturacion','Complementos de pago':'expediente_facturacion'}
    acceso_fiscal=acceso_finanzas_licitacion(actor)
    for c in d['checks']:
        ruta=c.get('ruta') or rutas.get(c['nombre'])
        if ruta and (ruta!='expediente_facturacion' or acceso_fiscal):
            c['url']=reverse('licitaciones:'+ruta,kwargs={'uuid':e.uuid})
    d.update(acceso_fiscal=acceso_fiscal, autorizador=usuario_tiene_permiso(actor,'LICITACIONES','autorizar'), total_checks=len(d['checks']), completos_checks=sum(c['ok'] for c in d['checks']))
    d.update(e=e,registro=registro,form=CierreForm(initial={'version':e.version}),puede_cerrar=bool(d['listo'] and e.estado=='EN_CUMPLIMIENTO' and not registro and usuario_tiene_permiso(actor,'LICITACIONES','autorizar')),hoy=timezone.localdate())
    if request.GET.get('exportar')=='pdf' and registro:
        return descarga(d,'pdf','SiPREs-Cierre-'+str(e.uuid),'licitaciones/cierre_pdf.html')
    return render(request,'licitaciones/cierre.html',d)
