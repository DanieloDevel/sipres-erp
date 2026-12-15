from collections import defaultdict
from decimal import Decimal
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.almacen.models import ProductoAlmacen, UnidadMedidaAlmacen
from apps.compras.models import Proveedor
from .models import ExpedienteLicitacion as Expediente, VersionDocumentoLicitacion
from .models.mercado import PartidaLicitacion as Partida, CotizacionMercadoLicitacion as Cotizacion, OfertaPartidaLicitacion as Oferta
from .services.permisos import exigir_permiso
from .services.transferencia_economica import contexto, invalidar_si_cambio
from .models import RequisitoDocumentalLicitacion
from .views_documentos import validar_documento, guardar_version

EDITABLES = {'EN_PREPARACION'}


def estilo(form):
    for campo in form.fields.values():
        campo.widget.attrs['class'] = 'form-select' if isinstance(campo.widget, forms.Select) else 'form-control'


def siguiente_numero_partida(expediente):
    # El POST llama a esta función con el expediente bloqueado mediante select_for_update.
    numeros = expediente.partidas_mercado.values_list('numero', flat=True)
    ultimo = max((int(n) for n in numeros if n.isascii() and n.isdecimal()), default=0)
    return str(ultimo + 1)


class PartidaForm(forms.ModelForm):
    descripcion = forms.CharField(strip=True, widget=forms.Textarea(attrs={'rows':4}), label='Descripción solicitada en las bases')
    unidad = forms.ChoiceField(label='Unidad de medida')

    class Meta:
        model=Partida
        fields=('descripcion','unidad','cantidad')
        labels={'cantidad':'Cantidad solicitada'}

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        unidades = list(UnidadMedidaAlmacen.objects.filter(activo=True).order_by('nombre','clave'))
        self.fields['unidad'].choices = [('', 'Selecciona una unidad')] + [(u.clave, f'{u.nombre} ({u.clave})') for u in unidades]
        # Los registros anteriores pueden guardar el nombre en lugar de la clave.
        self.unidad_historica = ''
        if self.instance.pk:
            anterior = (self.instance.unidad or '').strip()
            coincidencias = [u.clave for u in unidades if anterior.casefold() in (u.clave.casefold(),u.nombre.casefold())]
            if len(coincidencias)==1:
                self.initial['unidad'] = coincidencias[0]
            else:
                self.initial['unidad'] = ''
                self.unidad_historica = anterior
        estilo(self)
        self.fields['cantidad'].widget.attrs.update({'min':'0.001','step':'0.001'})


class CotizacionForm(forms.ModelForm):
    nombre_proveedor=forms.CharField(max_length=180,required=False,label='Nombre del proveedor externo')
    archivo_cotizacion=forms.FileField(required=False,label='Cargar cotización',validators=[validar_documento],widget=forms.FileInput(attrs={'accept':'.pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.webp','data-lic-documento-grande':'1'}))
    class Meta:
        model=Cotizacion
        fields=('proveedor','nombre_proveedor','referencia','fecha','vigencia_hasta','moneda','envio','otros_costos','entrega','condiciones','enlace','evidencia')
        labels={'proveedor':'Proveedor registrado','referencia':'Referencia externa del proveedor (opcional)','fecha':'Fecha de cotización','vigencia_hasta':'Vigencia hasta','envio':'Envío total sin IVA','otros_costos':'Otros costos totales sin IVA','entrega':'Plazo y condiciones de entrega','evidencia':'Reutilizar documento del expediente (opcional)'}
        widgets={'fecha':forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}),'vigencia_hasta':forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}),'condiciones':forms.Textarea(attrs={'rows':2})}
    def __init__(self,*args,expediente,**kwargs):
        super().__init__(*args,**kwargs)
        from django.db.models import Q
        self.fields['proveedor'].queryset=Proveedor.objects.filter(Q(activo=True)|Q(pk=self.instance.proveedor_id)).order_by('nombre')
        self.fields['evidencia'].queryset=VersionDocumentoLicitacion.objects.filter(requisito__expediente=expediente).select_related('requisito').order_by('requisito__nombre','-version')
        self.fields['evidencia'].label_from_instance=lambda v:f'{v.requisito.nombre} · v{v.version} · {v.nombre_original}'
        self.fields['proveedor'].empty_label='Proveedor externo / no registrado'
        self.fields['evidencia'].empty_label='No reutilizar documento'
        estilo(self)
    def clean(self):
        d=super().clean()
        if d.get('proveedor'):
            if not self.instance.pk or self.instance.proveedor_id!=d['proveedor'].pk:
                d['nombre_proveedor']=d['proveedor'].nombre
            else: d['nombre_proveedor']=self.instance.nombre_proveedor
        if not d.get('nombre_proveedor'): self.add_error('nombre_proveedor','Selecciona un proveedor o escribe su nombre.')
        if d.get('archivo_cotizacion') and d.get('evidencia'):
            self.add_error('archivo_cotizacion','Selecciona un archivo nuevo o reutiliza uno existente, no ambos.')
        if self.instance.pk and self.instance.ofertas.exists():
            if d.get('moneda') != self.instance.moneda: self.add_error('moneda','No cambies la moneda de precios ya registrados; archiva esta cotización y registra otra.')
            p=d.get('proveedor')
            if (p.pk if p else None)!=self.instance.proveedor_id or d.get('nombre_proveedor')!=self.instance.nombre_proveedor:
                self.add_error('nombre_proveedor','No cambies el proveedor de precios ya registrados; registra otra cotización.')
        return d


class OfertaForm(forms.ModelForm):
    class Meta:
        model=Oferta
        fields=('partida','precio_unitario','observaciones')
        labels={'precio_unitario':'Precio unitario sin IVA','observaciones':'Marca, modelo o condiciones particulares'}
    def __init__(self,*args,expediente,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['partida'].queryset=expediente.partidas_mercado.all()
        if self.instance.pk: self.fields['partida'].disabled=True
        estilo(self)


@login_required
@require_http_methods(['GET','POST'])
def mercado(request, uuid):
    actor=exigir_permiso(request.user,'ver')
    e=get_object_or_404(Expediente.objects.select_related('empresa','dependencia'),uuid=uuid)
    editable=e.estado in EDITABLES and usuario_tiene_permiso(actor,'LICITACIONES','editar')
    tipo=request.GET.get('form','')
    from . import mercado_masivo
    tipo_masivo=(request.POST if request.method=='POST' else request.GET).get('form','')
    if tipo_masivo in mercado_masivo.TIPOS:
        return mercado_masivo.atender(request,e,actor,tipo_masivo)
    objeto=None; cot=None; form=None
    if request.method=='POST' or (editable and tipo):
        if request.method=='POST':
            actor=exigir_permiso(actor,'editar')
        data=request.POST if request.method=='POST' else request.GET
        tipo=data.get('form','')
        with transaction.atomic():
            if request.method=='POST':
                e=get_object_or_404(Expediente.objects.select_for_update(),pk=e.pk)
                if e.estado not in EDITABLES: raise PermissionDenied('Solo se puede modificar la investigación durante la preparación.')
            pk=data.get('id') or None
            if pk and not pk.isdecimal(): raise PermissionDenied
            if tipo=='partida':
                if pk: objeto=get_object_or_404(Partida,pk=pk,expediente=e)
                if objeto and objeto.ofertas.exists():
                    messages.error(request,'La partida ya tiene cotizaciones; se conserva la cantidad y descripción utilizadas.')
                    return redirect('licitaciones:expediente_mercado',uuid=e.uuid)
                form=PartidaForm(request.POST if request.method=='POST' else None,instance=objeto)
            elif tipo=='cotizacion':
                if pk: objeto=get_object_or_404(Cotizacion,pk=pk,expediente=e,activa=True)
                form=CotizacionForm(request.POST if request.method=='POST' else None,request.FILES if request.method=='POST' else None,instance=objeto,expediente=e,initial={'fecha':timezone.localdate(),'envio':0,'otros_costos':0} if not objeto else None)
            elif tipo=='oferta':
                if not data.get('cot','').isdecimal(): raise PermissionDenied
                cot=get_object_or_404(Cotizacion,pk=data['cot'],expediente=e,activa=True)
                if pk: objeto=get_object_or_404(Oferta,pk=pk,cotizacion=cot,partida__expediente=e)
                form=OfertaForm(request.POST if request.method=='POST' else None,instance=objeto,expediente=e)
                if not objeto:
                    form.fields['partida'].queryset=form.fields['partida'].queryset.exclude(ofertas__cotizacion=cot)
            elif request.method=='POST' and tipo in {'seleccionar','quitar','archivar'}:
                if tipo=='archivar':
                    cot=get_object_or_404(Cotizacion,pk=pk,expediente=e,activa=True)
                    cot.ofertas.update(seleccionada=False,actualizado_por=actor,actualizado_en=timezone.now())
                    cot.activa=False; cot.actualizado_por=actor; cot.save(update_fields=['activa','actualizado_por','actualizado_en'])
                else:
                    oferta=get_object_or_404(Oferta.objects.select_related('cotizacion'),pk=pk,partida__expediente=e,cotizacion__expediente=e,cotizacion__activa=True)
                    if tipo=='seleccionar':
                        if oferta.cotizacion.vigencia_hasta and oferta.cotizacion.vigencia_hasta<timezone.localdate():
                            messages.error(request,'La cotización está vencida. Actualiza su vigencia antes de seleccionarla.')
                            return redirect('licitaciones:expediente_mercado',uuid=e.uuid)
                        Oferta.objects.filter(partida=oferta.partida,seleccionada=True).update(seleccionada=False,actualizado_por=actor,actualizado_en=timezone.now())
                    oferta.seleccionada=tipo=='seleccionar'; oferta.actualizado_por=actor; oferta.save(update_fields=['seleccionada','actualizado_por','actualizado_en'])
                if invalidar_si_cambio(e): messages.warning(request,'El estudio cambió. Debes solicitar nuevamente la propuesta económica.')
                messages.success(request,'Investigación actualizada.')
                return redirect('licitaciones:expediente_mercado',uuid=e.uuid)
            elif request.method=='POST': raise PermissionDenied
            if form is not None and request.method=='POST' and form.is_valid():
                version_nueva=None
                try:
                    with transaction.atomic():
                        nuevo=form.save(commit=False)
                        if tipo in {'partida','cotizacion'}: nuevo.expediente=e
                        if tipo=='partida' and not nuevo.pk: nuevo.numero=siguiente_numero_partida(e)
                        if tipo=='oferta': nuevo.cotizacion=cot
                        if not nuevo.pk: nuevo.creado_por=actor
                        nuevo.actualizado_por=actor
                        nuevo.full_clean(); nuevo.save()
                        if tipo=='cotizacion' and form.cleaned_data.get('archivo_cotizacion'):
                            req, _ = RequisitoDocumentalLicitacion.objects.get_or_create(
                                expediente=e,categoria=RequisitoDocumentalLicitacion.Categoria.ECONOMICA,
                                nombre=f'Cotización de proveedor {nuevo.folio_interno}',
                                defaults={'obligatorio':False,'creado_por':actor})
                            version_nueva=guardar_version(req,form.cleaned_data['archivo_cotizacion'],actor)
                            nuevo.evidencia=version_nueva
                            nuevo.save(update_fields=['evidencia'])
                    if invalidar_si_cambio(e): messages.warning(request,'El estudio cambió. Debes solicitar nuevamente la propuesta económica.')
                    messages.success(request,f'Cotización {nuevo.folio_interno} guardada.' if tipo=='cotizacion' else 'Registro guardado.')
                    return redirect('licitaciones:expediente_mercado',uuid=e.uuid)
                except (ValidationError,IntegrityError,OSError) as exc:
                    if version_nueva is not None:
                        version_nueva.archivo.storage.delete(version_nueva.archivo.name)
                    form.add_error(None,'; '.join(exc.messages) if isinstance(exc,ValidationError) else ('No se pudo guardar el archivo. Vuelve a seleccionarlo.' if isinstance(exc,OSError) else 'No se pudo guardar el registro; revisa los datos.'))
    partidas=list(e.partidas_mercado.select_related('producto').prefetch_related('ofertas__cotizacion'))
    cotizaciones=list(e.cotizaciones_mercado.select_related('proveedor','evidencia__requisito').prefetch_related('ofertas__partida'))
    hoy=timezone.localdate(); totales=defaultdict(lambda:Decimal('0')); elegidas=0; vencidas=0
    filas=[]; usados=set()
    for p in partidas:
        todas=list(p.ofertas.all()); ofertas=[o for o in todas if o.cotizacion.activa]
        for o in ofertas: o.vencida=bool(o.cotizacion.vigencia_hasta and o.cotizacion.vigencia_hasta<hoy)
        sel=next((o for o in ofertas if o.seleccionada),None)
        if sel:
            elegidas+=1; vencidas+=int(sel.vencida); totales[sel.cotizacion.moneda]+=sel.importe
            if sel.cotizacion_id not in usados:
                totales[sel.cotizacion.moneda]+=sel.cotizacion.envio+sel.cotizacion.otros_costos; usados.add(sel.cotizacion_id)
        filas.append({'p':p,'ofertas':ofertas,'sel':sel,'tiene_ofertas':bool(todas)})
    for c in cotizaciones:
        c.vencida=bool(c.vigencia_hasta and c.vigencia_hasta<hoy)
        c.total=sum((o.importe for o in c.ofertas.all()),Decimal('0'))+c.envio+c.otros_costos
    productos_almacen=[]
    numero_partida=None
    if tipo=='partida' and form and editable:
        numero_partida=objeto.numero if objeto else siguiente_numero_partida(e)
        # Catálogo compartido: únicamente datos descriptivos. Sin costos, existencias,
        # ubicaciones, reservas ni operaciones de inventario.
        for p in ProductoAlmacen.objects.filter(activo=True).select_related('unidad','categoria').order_by('nombre','codigo'):
            productos_almacen.append(dict(codigo=p.codigo,nombre=p.nombre,descripcion=p.descripcion or '',marca=p.marca or '',modelo=p.modelo or '',sku=p.sku or '',codigo_barras=p.codigo_barras or '',numero_parte=p.numero_parte or '',categoria=p.categoria.nombre,unidad=p.unidad.clave if p.unidad.activo else '',unidad_nombre=p.unidad.nombre))
    return render(request,'licitaciones/mercado.html',dict(e=e,transferencia=contexto(e,actor),editable=editable,filas=filas,cotizaciones=cotizaciones,elegidas=elegidas,vencidas=vencidas,totales=sorted(totales.items()),form=form,tipo=tipo,objeto=objeto,cot=cot,productos_almacen=productos_almacen,numero_partida=numero_partida))
