import calendar
from datetime import date, datetime, timedelta, time
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import ExpedienteLicitacion as Expediente, EventoLicitacion as Evento, GarantiaLicitacion
from .services.permisos import exigir_permiso

EDITABLES = {'BORRADOR','EN_PREPARACION','EN_REVISION','LISTA_PARA_PRESENTAR','EN_ESPERA_FALLO','EN_CUMPLIMIENTO'}
MESES = ('enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre')


class EventoForm(forms.ModelForm):
    fecha = forms.DateTimeField(label='Fecha y hora', input_formats=['%Y-%m-%dT%H:%M'], widget=forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type':'datetime-local','class':'form-control'}))
    class Meta:
        model = Evento
        fields = ('tipo','titulo','fecha','lugar','enlace','notas','estado')
        labels = {'titulo':'Nombre o detalle (opcional)', 'lugar':'Lugar o modalidad', 'enlace':'Enlace de reunión o referencia', 'notas':'Observaciones', 'estado':'Estado del evento'}
        widgets = {'tipo':forms.Select(attrs={'class':'form-select'}), 'titulo':forms.TextInput(attrs={'class':'form-control','placeholder':'Solo si necesitas precisar el evento'}), 'lugar':forms.TextInput(attrs={'class':'form-control'}), 'enlace':forms.URLInput(attrs={'class':'form-control'}), 'notas':forms.Textarea(attrs={'class':'form-control','rows':2}), 'estado':forms.Select(attrs={'class':'form-select'})}
    def clean(self):
        d = super().clean()
        if d.get('tipo') == Evento.Tipo.OTRO and not d.get('titulo'):
            self.add_error('titulo','Especifica el nombre del evento.')
        return d


def local(fecha):
    return timezone.localtime(fecha) if timezone.is_aware(fecha) else fecha


# LIC-UX-LIC-33: fechas reales sin crear ni modificar eventos manuales.
def actos_oficiales(e):
    for tipo,rel,attr,titulo in (
        ('PRESENTACION','presentacion_oficial','fecha','Presentación oficial'),
        ('FALLO','fallo_oficial','fecha','Fallo oficial'),
        ('FIRMA','contrato_licitacion','firma','Firma de contrato')):
        registro=getattr(e,rel,None)
        if registro:
            fecha=getattr(registro,attr)
            if isinstance(fecha,datetime):
                fecha=local(fecha); dia=fecha.date(); hora=fecha.time()
            else:
                dia=fecha; hora=None
            yield tipo,dia,hora,titulo


def filas_garantias(qs):
    hoy=timezone.localdate()
    for g in qs.select_related('contrato__expediente__empresa','contrato__expediente__dependencia'):
        estado='Vencida' if g.fin<hoy else 'No iniciada' if g.inicio and g.inicio>hoy else 'Por vencer' if g.fin<=hoy+timedelta(days=30) else 'Vigente'
        if not g.inicio: estado='Sin vigencia confirmada'
        yield dict(e=g.expediente,dia=g.fin,hora=None,titulo='Vencimiento de garantía · '+g.nombre,
            tipo='Garantía',estado=estado,auto=True,cerrado=False,garantia=True)


def fechas_base(e):
    filas = []
    cerrado = e.estado in {'CERRADA','NO_PARTICIPA','CANCELADA'}
    if e.fecha_publicacion:
        filas.append(dict(e=e, dia=e.fecha_publicacion, hora=None, titulo='Publicación de convocatoria', tipo='Fecha del expediente', estado='Registrada', auto=True, cerrado=cerrado))
    if e.fecha_limite:
        f = local(e.fecha_limite)
        filas.append(dict(e=e, dia=f.date(), hora=f.time(), titulo='Fecha límite del expediente', tipo='Fecha del expediente', estado='Fecha límite', auto=True, cerrado=cerrado))
    contrato = getattr(e,'contrato_licitacion',None)
    if contrato:
        completo = False
        from .views_cumplimiento import partidas
        fallo = getattr(e,'fallo_oficial',None)
        datos = partidas(fallo,contrato)
        completo = bool(datos and all(r['pendiente']==0 for r in datos))
        filas.append(dict(e=e,dia=contrato.fecha_limite,hora=None,titulo='Entrega contractual',tipo='Contrato',estado='Realizado' if completo else 'Fecha límite',auto=True,cerrado=cerrado))
        for o in contrato.obligaciones.all():
            filas.append(dict(e=e,dia=o.fecha_limite,hora=None,titulo=o.nombre,tipo='Obligación contractual',estado='Realizado' if o.cumplida_en else 'Fecha límite',auto=True,cerrado=cerrado))
    solicitud = getattr(e,'solicitud_facturacion',None)
    if solicitud:
        from .services.facturacion import resumen
        liquidada = resumen(solicitud)['estado']=='Liquidada'
        filas.append(dict(e=e,dia=solicitud.fecha_limite,hora=None,titulo='Vencimiento de cobro',tipo='Facturación',estado='Realizado' if liquidada else 'Fecha límite',auto=True,cerrado=cerrado))
    for tipo,dia,hora,titulo in actos_oficiales(e):
        # Si ya existe un evento programado inequívoco para ese día, se muestra
        # como realizado desde el registro oficial, sin duplicar la fila.
        coincidencias=[ev for ev in e.eventos.all() if ev.tipo==tipo and ev.estado!='CANCELADO' and local(ev.fecha).date()==dia]
        if len(coincidencias)!=1:
            filas.append(dict(e=e,dia=dia,hora=hora,titulo=titulo,tipo='Acto oficial',estado='Realizado',auto=True,cerrado=cerrado))
    return filas


def fila_evento(ev):
    f = local(ev.fecha)
    coincidencia=next(((dia,hora) for tipo,dia,hora,_ in actos_oficiales(ev.expediente) if tipo==ev.tipo and dia==f.date()),None)
    realizado=bool(coincidencia and ev.estado!='CANCELADO' and sum(x.tipo==ev.tipo and x.estado!='CANCELADO' and local(x.fecha).date()==f.date() for x in ev.expediente.eventos.all())==1)
    return dict(e=ev.expediente, dia=f.date(), hora=coincidencia[1] if realizado else f.time(), titulo=str(ev), tipo=ev.get_tipo_display(), estado='Realizado' if realizado else ev.get_estado_display(), evento=ev, auto=realizado, cerrado=ev.expediente.estado in {'CERRADA','NO_PARTICIPA','CANCELADA'})


def ordenar(filas):
    return sorted(filas, key=lambda x: (x['dia'], x['hora'] or time.min, x['e'].pk, x['titulo']))


def marcar(filas):
    ahora = local(timezone.now())
    hoy = ahora.date()
    for f in filas:
        pendiente = bool(not f['cerrado'] and (f['estado'] in ('Programado','Fecha límite') or (f.get('garantia', False) and f['estado'] in ('Vigente','Por vencer','Vencida','No iniciada'))))
        f['pasado'] = pendiente and (f['dia'], f['hora'] or time.max) < (hoy, ahora.time())
        f['proximo'] = pendiente and not f['pasado'] and hoy <= f['dia'] <= hoy + timedelta(days=7)
    return filas


@login_required
@require_safe
def calendario(request):
    exigir_permiso(request.user,'ver')
    hoy = timezone.localdate()
    try:
        mes = date.fromisoformat(request.GET.get('mes','')+'-01')
        if not 1901 <= mes.year <= 9998:
            raise ValueError
    except ValueError:
        mes = hoy.replace(day=1)
    anterior = (mes-timedelta(days=1)).replace(day=1)
    siguiente = (mes.replace(day=28)+timedelta(days=4)).replace(day=1)
    exps = Expediente.objects.select_related('empresa','dependencia','responsable')
    filas = []
    from django.db.models import Q
    for e in exps.filter(Q(fecha_publicacion__gte=mes,fecha_publicacion__lt=siguiente)|Q(fecha_limite__date__gte=mes,fecha_limite__date__lt=siguiente)|Q(contrato_licitacion__fecha_limite__gte=mes,contrato_licitacion__fecha_limite__lt=siguiente)|Q(contrato_licitacion__obligaciones__fecha_limite__gte=mes,contrato_licitacion__obligaciones__fecha_limite__lt=siguiente)|Q(solicitud_facturacion__fecha_limite__gte=mes,solicitud_facturacion__fecha_limite__lt=siguiente)|Q(presentacion_oficial__fecha__date__gte=mes,presentacion_oficial__fecha__date__lt=siguiente)|Q(fallo_oficial__fecha__date__gte=mes,fallo_oficial__fecha__date__lt=siguiente)|Q(contrato_licitacion__firma__gte=mes,contrato_licitacion__firma__lt=siguiente)).distinct():
        filas.extend(f for f in fechas_base(e) if mes <= f['dia'] < siguiente)
    eventos = Evento.objects.select_related('expediente__empresa','expediente__dependencia','expediente__responsable').filter(fecha__date__gte=mes, fecha__date__lt=siguiente)
    filas.extend(fila_evento(ev) for ev in eventos)
    filas.extend(filas_garantias(GarantiaLicitacion.objects.filter(sustituida_por__isnull=True,fin__gte=mes,fin__lt=siguiente)))
    filas = marcar(ordenar(filas))
    por_dia = {}
    for f in filas: por_dia.setdefault(f['dia'],[]).append(f)
    semanas = [[dict(dia=d, actual=d.month==mes.month, hoy=d==hoy, eventos=por_dia.get(d,[])) for d in s] for s in calendar.Calendar(0).monthdatescalendar(mes.year,mes.month)]
    return render(request,'licitaciones/calendario.html',dict(filas=filas,semanas=semanas,mes_nombre=f'{MESES[mes.month-1].capitalize()} {mes.year}',anterior=anterior.strftime('%Y-%m'),siguiente=siguiente.strftime('%Y-%m'),hoy=hoy,proximos=sum(1 for f in filas if f.get('proximo')),pasados=sum(1 for f in filas if f.get('pasado'))))


@login_required
@require_http_methods(['GET','POST'])
def agenda(request, uuid):
    actor = exigir_permiso(request.user,'ver')
    e = get_object_or_404(Expediente.objects.select_related('empresa','dependencia','responsable'),uuid=uuid)
    editable = e.estado in EDITABLES and usuario_tiene_permiso(actor,'LICITACIONES','editar')
    form = EventoForm(initial={'estado':Evento.Estado.PROGRAMADO})
    seleccionado = None
    abrir = False
    if request.method == 'POST':
        actor = exigir_permiso(actor,'editar')
        with transaction.atomic():
            e = get_object_or_404(Expediente.objects.select_for_update(),pk=e.pk)
            if e.estado not in EDITABLES: raise PermissionDenied('La agenda no permite cambios en este estado.')
            pk = request.POST.get('evento','')
            if pk:
                if not pk.isdecimal(): raise PermissionDenied
                seleccionado = get_object_or_404(Evento.objects.select_for_update(),pk=pk,expediente=e)
            form = EventoForm(request.POST,instance=seleccionado)
            if form.is_valid():
                ev = form.save(commit=False)
                ev.expediente = e
                if not ev.pk: ev.creado_por = actor
                ev.actualizado_por = actor
                ev.save()
                messages.success(request,'Evento guardado en la agenda.')
                return redirect('licitaciones:expediente_agenda',uuid=e.uuid)
            abrir = True
    elif editable and request.GET.get('editar','').isdecimal():
        seleccionado = get_object_or_404(Evento,pk=request.GET['editar'],expediente=e)
        form = EventoForm(instance=seleccionado)
        abrir = True
    filas = marcar(ordenar(fechas_base(e)+[fila_evento(ev) for ev in e.eventos.all()]+list(filas_garantias(GarantiaLicitacion.objects.filter(contrato__expediente=e,sustituida_por__isnull=True,fin__isnull=False)))))
    return render(request,'licitaciones/agenda.html',dict(e=e,filas=filas,editable=editable,form=form,seleccionado=seleccionado,abrir=abrir,proximos=sum(1 for f in filas if f.get('proximo')),pasados=sum(1 for f in filas if f.get('pasado'))))
