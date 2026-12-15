"""Bandeja ejecutiva de participación en licitaciones."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_http_methods, require_safe

from apps.licitaciones.models import AutorizacionParticipacionLicitacion as Autorizacion
from apps.licitaciones.models import ExpedienteLicitacion
from apps.licitaciones.services.autorizaciones import resolver_participacion
from apps.licitaciones.services.permisos import exigir_permiso, exigir_direccion


def consulta():
    return Autorizacion.objects.select_related(
        'expediente', 'expediente__empresa', 'expediente__dependencia',
        'solicitado_por', 'resuelto_por',
    ).order_by('-solicitado_en', '-pk')


def puede_decidir(usuario, solicitud):
    try:
        actor = exigir_direccion(usuario)
    except PermissionDenied:
        return False
    return (solicitud.estado == Autorizacion.Estado.PENDIENTE
            and solicitud.expediente.estado == ExpedienteLicitacion.Estado.PENDIENTE_AUTORIZACION
            and solicitud.solicitado_por_id != actor.pk)


@login_required
@require_safe
def bandeja(request):
    exigir_permiso(request.user, 'autorizar', 'DIRECCION')
    registros = list(consulta())
    return render(request, 'direccion/autorizaciones/licitaciones/index.html', {
        'solicitudes': registros,
        'pendientes': sum(s.estado == Autorizacion.Estado.PENDIENTE for s in registros),
        'autorizadas': sum(s.estado == Autorizacion.Estado.AUTORIZADA for s in registros),
        'rechazadas': sum(s.estado == Autorizacion.Estado.RECHAZADA for s in registros),
    })


class DecisionParticipacionForm(forms.Form):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    decision = forms.ChoiceField(label='Decisión', choices=[('','Seleccione una decisión'),
        ('autorizar','Autorizar participación'), ('rechazar','Rechazar participación')],
        widget=forms.Select(attrs={'class':'form-select'}))
    motivo = forms.CharField(label='Motivo de la decisión', strip=True, max_length=5000,
        widget=forms.Textarea(attrs={'class':'form-control','rows':4,
                                    'placeholder':'Indique el fundamento de la decisión.'}))


def fechas_snapshot(snapshot):
    fecha = limite = None
    try:
        fecha = parse_date(snapshot.get('fecha_publicacion') or '')
    except (TypeError, ValueError):
        pass
    try:
        limite = parse_datetime(snapshot.get('fecha_limite') or '')
        if limite and timezone.is_aware(limite):
            limite = timezone.localtime(limite)
    except (TypeError, ValueError):
        pass
    return fecha, limite


@login_required
@require_http_methods(['GET','POST'])
def detalle(request, pk):
    actor = exigir_permiso(request.user, 'autorizar', 'DIRECCION')
    solicitud = get_object_or_404(consulta(), pk=pk)
    form = DecisionParticipacionForm(initial={'version': solicitud.expediente.version})
    if request.method == 'POST':
        exigir_direccion(actor)
        if solicitud.solicitado_por_id == actor.pk:
            raise PermissionDenied('No puede resolver su propia solicitud.')
        form = DecisionParticipacionForm(request.POST)
        if form.is_valid():
            datos = form.cleaned_data
            try:
                resolver_participacion(usuario=actor, expediente_id=solicitud.expediente_id,
                    solicitud_id=solicitud.pk, version_esperada=datos['version'],
                    autorizada=datos['decision']=='autorizar', motivo=datos['motivo'])
            except ValidationError as exc:
                form.add_error(None, ValidationError(exc.messages))
                solicitud = get_object_or_404(consulta(), pk=pk)
            else:
                messages.success(request, 'La decisión de participación quedó registrada correctamente.')
                return redirect('direccion:autorizacion_licitacion_detalle', pk=pk)
    snapshot = solicitud.snapshot if isinstance(solicitud.snapshot, dict) else {}
    fecha, limite = fechas_snapshot(snapshot)
    origen = {'CONVOCATORIA_PUBLICA':'Convocatoria pública','INVITACION_DIRECTA':'Invitación directa'}.get(snapshot.get('origen'), snapshot.get('origen'))
    return render(request, 'direccion/autorizaciones/licitaciones/detail.html', {
        's': solicitud, 'e': solicitud.expediente, 'datos': snapshot,
        'fecha_publicacion': fecha, 'fecha_limite': limite, 'origen': origen,
        'form': form, 'puede_decidir': puede_decidir(actor, solicitud),
        'propia': solicitud.solicitado_por_id == actor.pk,
        'error_decision': request.method == 'POST' and bool(form.errors),
    })
