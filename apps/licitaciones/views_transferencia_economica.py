from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe
from .models import ExpedienteLicitacion, SolicitudEconomicaLicitacion
from .services.permisos import exigir_direccion, exigir_permiso
from .services.transferencia_economica import estado_economico, solicitar


@login_required
@require_POST
def solicitar_economia(request, uuid):
    actor=exigir_permiso(request.user,'enviar')
    with transaction.atomic():
        e=get_object_or_404(ExpedienteLicitacion.objects.select_for_update(),uuid=uuid)
        try:
            s,creada=solicitar(e,actor,request.POST.get('huella',''),request.POST.get('recalcular_id',''))
        except ValidationError as exc:
            messages.error(request,'; '.join(exc.messages))
        else:
            messages.success(request,'Solicitud enviada a Dirección.' if creada else 'Ya existe una solicitud vigente; no se duplicó.')
    return redirect('licitaciones:expediente_mercado',uuid=e.uuid)


@login_required
@require_safe
def bandeja_economia(request):
    exigir_direccion(request.user)
    # Una fila por expediente con solicitud; se conservan los registros anteriores.
    registros=[]
    expedientes=ExpedienteLicitacion.objects.filter(solicitudes_economicas__isnull=False).select_related('empresa','dependencia').distinct()
    for e in expedientes:
        x=estado_economico(e)
        if e.estado!='EN_PREPARACION' and x['estado']!='LIBERADA':
            x['estado']='HISTORICA'
        registros.append(dict(e=e,**x))
    return render(request,'direccion/autorizaciones/licitaciones/economia_index.html',dict(registros=registros,
        pendientes=sum(r['estado']=='PENDIENTE' for r in registros), elaboracion=sum(r['estado']=='EN_ELABORACION' for r in registros),
        liberadas=sum(r['estado']=='LIBERADA' for r in registros)))
