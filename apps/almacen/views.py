from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.db.models import Q

from apps.sistema.decorators import permiso_modulo_required
from apps.ventas.models import RequisicionMaterialVenta


@login_required
@permiso_modulo_required('ALMACEN', 'ver')
def almacen_index(request):
    total_pendientes = RequisicionMaterialVenta.objects.filter(
        activo=True,
        estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
    ).count()

    context = {
        'total_pendientes': total_pendientes,
    }

    return render(request, 'almacen/index.html', context)


@login_required
@permiso_modulo_required('ALMACEN', 'ver')
def requisiciones_pendientes(request):
    q = request.GET.get('q', '').strip()

    requisiciones = RequisicionMaterialVenta.objects.select_related(
        'cotizacion',
        'cliente',
        'expediente',
        'generada_por',
    ).filter(
        activo=True,
        estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
    ).order_by('-fecha_envio_almacen', '-creado_en')

    if q:
        requisiciones = requisiciones.filter(
            Q(folio__icontains=q)
            | Q(cotizacion__folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(expediente__folio__icontains=q)
            | Q(cotizacion__asunto__icontains=q)
        )

    context = {
        'requisiciones': requisiciones,
        'q': q,
    }

    return render(request, 'almacen/requisiciones_pendientes.html', context)