from decimal import Decimal
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import ExpedienteLicitacion, VersionEconomicaLicitacion
from .services.permisos import exigir_direccion, exigir_permiso
from .services.economia import mercado, calcular, serial
from .services.transferencia_economica import contexto, liberar
from .views_exportacion import contexto_exportacion  # LIC-UX-LIC-28


class EconomiaForm(forms.Form):
    moneda=forms.ChoiceField(label='Moneda de propuesta', choices=[('MXN','MXN'),('USD','USD'),('EUR','EUR')])
    metodo=forms.ChoiceField(label='Método de utilidad',choices=[('','Seleccione método'),('RECARGO','Incremento sobre costo'),('MARGEN','Margen sobre precio de venta')])
    utilidad=forms.DecimalField(label='Utilidad general (%)',min_value=0,max_value=10000,max_digits=8,decimal_places=4)
    iva=forms.DecimalField(label='IVA general (%)',min_value=0,max_value=100,max_digits=7,decimal_places=4)
    usd=forms.DecimalField(label='MXN por 1 USD',min_value=Decimal('0.000001'),max_digits=15,decimal_places=6,required=False)
    eur=forms.DecimalField(label='MXN por 1 EUR',min_value=Decimal('0.000001'),max_digits=15,decimal_places=6,required=False)
    huella=forms.CharField(widget=forms.HiddenInput,max_length=64)
    version=forms.IntegerField(widget=forms.HiddenInput,min_value=0)
    def __init__(self,*args,filas,**kwargs):
        super().__init__(*args,**kwargs)
        for r in filas:
            self.fields[f'u_{r["id"]}']=forms.DecimalField(required=False,min_value=0,max_value=10000,max_digits=8,decimal_places=4,label='Utilidad particular (%)')
            self.fields[f'i_{r["id"]}']=forms.DecimalField(required=False,min_value=0,max_value=100,max_digits=7,decimal_places=4,label='IVA particular (%)')
        for f in self.fields.values():
            if not f.widget.is_hidden: f.widget.attrs['class']='form-select' if isinstance(f.widget,forms.Select) else 'form-control'
        for nombre in ('usd','eur'):
            self.fields[nombre].widget.attrs['placeholder']='Solo si se utiliza esta moneda'
    def parametros(self,filas):
        d=self.cleaned_data; p={k:d[k] for k in ('moneda','metodo','utilidad','iva','usd','eur')}
        p['usd']=p['usd'] if p['usd'] is not None else ''
        p['eur']=p['eur'] if p['eur'] is not None else ''
        p['excepciones']={}
        for r in filas:
            e={}
            for pref,key in [('u','utilidad'),('i','iva')]:
                v=d[f'{pref}_{r["id"]}']
                if v is not None: e[key]=v
            if e: p['excepciones'][str(r['id'])]=e
        return serial(p)


@login_required
@require_http_methods(['GET','POST'])
def economia(request,uuid,en_direccion=False):
    if en_direccion:
        actor=exigir_direccion(request.user); direccion=True
    else:
        try:
            actor=exigir_permiso(request.user,'ver'); direccion=False
        except PermissionDenied:
            exigir_direccion(request.user)
            if request.method=='POST': raise
            return redirect('direccion:propuesta_economica_licitacion',uuid=uuid)
    with transaction.atomic():
        qs=ExpedienteLicitacion.objects
        if request.method=='POST': qs=qs.select_for_update()
        e=get_object_or_404(qs,uuid=uuid)
        filas,errores,huella=mercado(e)
        transferencia=contexto(e,actor,(filas,errores,huella))
        s=transferencia['s']
        editable=direccion and e.estado=='EN_PREPARACION' and transferencia['vigente'] and not s.liberada_id
        if request.method=='POST':
            if not direccion: raise PermissionDenied('La elaboración y liberación corresponden a Dirección.')
            if request.POST.get('accion')=='liberar':
                try:
                    cambio=liberar(e,actor,request.POST.get('solicitud',''),request.POST.get('version_id',''),request.POST.get('huella',''))
                except ValidationError as exc:
                    messages.error(request,'; '.join(exc.messages))
                else:
                    messages.success(request,'Propuesta económica liberada a Licitaciones.' if cambio else 'La propuesta ya estaba liberada.')
                return redirect('direccion:propuesta_economica_licitacion',uuid=e.uuid)
            if not editable: raise PermissionDenied('No existe una solicitud económica pendiente y vigente.')
        versiones=e.versiones_economicas.select_related('creado_por').all()
        ultima=versiones.first(); actual=ultima.version if ultima else 0
        elegida=ultima
        if request.method=='GET' and request.GET.get('v'):
            elegida=get_object_or_404(versiones,version=request.GET['v']) if request.GET['v'].isdecimal() else ultima
        inicial={'moneda':'MXN','huella':huella,'version':actual}
        if ultima:
            inicial.update({k:v for k,v in ultima.parametros.items() if k!='excepciones'})
            for pk,ex in ultima.parametros.get('excepciones',{}).items():
                for pref,key in [('u','utilidad'),('i','iva')]:
                    if key in ex: inicial[f'{pref}_{pk}']=ex[key]
        form=EconomiaForm(request.POST if request.method=='POST' else None,filas=filas,initial=inicial)
        resultado=None
        if request.method=='POST' and form.is_valid():
            if request.POST.get('solicitud')!=str(s.pk) or form.cleaned_data['huella']!=huella or form.cleaned_data['version']!=actual:
                form.add_error(None,'El estudio o la versión cambió. Recarga la página antes de continuar.')
            elif errores:
                form.add_error(None,'Resuelve las partidas pendientes o vencidas antes de calcular.')
            else:
                try:
                    parametros=form.parametros(filas); resultado=calcular(filas,parametros)
                except ValidationError as exc: form.add_error(None,exc)
                else:
                    accion=request.POST.get('accion')
                    if accion=='guardar':
                        nueva=VersionEconomicaLicitacion.objects.create(expediente=e,version=actual+1,parametros=parametros,snapshot=resultado,huella_mercado=huella,creado_por=actor)
                        s.borrador=nueva; s.save(update_fields=['borrador'])
                        messages.success(request,'Borrador guardado. Revisa los importes y libera la propuesta a Licitaciones.')
                        return redirect('direccion:propuesta_economica_licitacion',uuid=e.uuid)
                    if accion!='previsualizar': raise PermissionDenied
        if request.method=='GET' and elegida: resultado=elegida.snapshot
        for r in filas:
            r['campo_u']=form[f'u_{r["id"]}']; r['campo_i']=form[f'i_{r["id"]}']
        # La relación inversa se evita en la navegación: consultar por el modelo existente.
        from .models import AutorizacionParticipacionLicitacion
        solicitud=AutorizacionParticipacionLicitacion.objects.filter(expediente=e,estado='AUTORIZADA').order_by('-version').first()
        return render(request,'direccion/autorizaciones/licitaciones/economia_detail.html' if direccion else 'licitaciones/economia.html',dict(exportacion_economica=contexto_exportacion(e,transferencia) if not direccion else None,transferencia=transferencia,e=e,filas=filas,errores=errores,form=form,editable=editable,
            ultima=ultima,elegida=elegida,versiones=list(versiones),resultado=resultado,desactualizada=bool(elegida and (elegida.huella_mercado!=huella or errores)),
            puede_licitaciones=usuario_tiene_permiso(actor,'LICITACIONES','ver'),direccion=direccion,solicitud=solicitud,preview=request.method=='POST'))
