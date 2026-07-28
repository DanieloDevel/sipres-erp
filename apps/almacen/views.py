from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.db.models import Q

from apps.sistema.decorators import permiso_modulo_required
from apps.ventas.models import RequisicionMaterialVenta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Q

from .forms import (
    UbicacionAlmacenForm,
    ProductoAlmacenForm,
    ExistenciaAlmacenForm,
)

from .models import (
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
)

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

@login_required
@permiso_modulo_required('ALMACEN', 'ver')
def productos_index(request):
    q = request.GET.get('q', '').strip()

    productos = ProductoAlmacen.objects.select_related(
        'categoria',
        'unidad',
        'ubicacion_predeterminada',
    ).filter(
        activo=True
    ).order_by('nombre')

    if q:
        productos = productos.filter(
            Q(codigo__icontains=q)
            | Q(nombre__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
            | Q(numero_parte__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(categoria__nombre__icontains=q)
        )

    context = {
        'productos': productos,
        'q': q,
    }

    return render(request, 'almacen/productos/index.html', context)


@login_required
@permiso_modulo_required('ALMACEN', 'crear')
def producto_create(request):
    if request.method == 'POST':
        form = ProductoAlmacenForm(request.POST, request.FILES)

        if form.is_valid():
            producto = form.save(commit=False)
            producto.creado_por = request.user
            producto.actualizado_por = request.user
            producto.save()

            messages.success(request, 'Producto de almacén registrado correctamente.')
            return redirect('almacen:productos')
    else:
        form = ProductoAlmacenForm()

    context = {
        'form': form,
        'titulo': 'Nuevo producto de almacén',
        'accion': 'Crear producto',
    }

    return render(request, 'almacen/productos/form.html', context)


@login_required
@permiso_modulo_required('ALMACEN', 'editar')
def producto_update(request, pk):
    producto = get_object_or_404(
        ProductoAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == 'POST':
        form = ProductoAlmacenForm(request.POST, request.FILES, instance=producto)

        if form.is_valid():
            producto = form.save(commit=False)
            producto.actualizado_por = request.user
            producto.save()

            messages.success(request, 'Producto de almacén actualizado correctamente.')
            return redirect('almacen:productos')
    else:
        form = ProductoAlmacenForm(instance=producto)

    context = {
        'form': form,
        'producto': producto,
        'titulo': 'Editar producto de almacén',
        'accion': 'Actualizar producto',
    }

    return render(request, 'almacen/productos/form.html', context)

@login_required
@permiso_modulo_required('ALMACEN', 'ver')
def ubicaciones_index(request):
    q = request.GET.get('q', '').strip()

    ubicaciones = UbicacionAlmacen.objects.filter(
        activo=True
    ).order_by('nombre')

    if q:
        ubicaciones = ubicaciones.filter(
            Q(nombre__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(tipo_ubicacion__icontains=q)
        )

    context = {
        'ubicaciones': ubicaciones,
        'q': q,
    }

    return render(request, 'almacen/ubicaciones/index.html', context)


@login_required
@permiso_modulo_required('ALMACEN', 'crear')
def ubicacion_create(request):
    if request.method == 'POST':
        form = UbicacionAlmacenForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(request, 'Ubicación registrada correctamente.')
            return redirect('almacen:ubicaciones')
    else:
        form = UbicacionAlmacenForm()

    context = {
        'form': form,
        'titulo': 'Nueva ubicación',
        'accion': 'Crear ubicación',
    }

    return render(request, 'almacen/ubicaciones/form.html', context)


@login_required
@permiso_modulo_required('ALMACEN', 'editar')
def ubicacion_update(request, pk):
    ubicacion = get_object_or_404(
        UbicacionAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == 'POST':
        form = UbicacionAlmacenForm(request.POST, instance=ubicacion)

        if form.is_valid():
            form.save()

            messages.success(request, 'Ubicación actualizada correctamente.')
            return redirect('almacen:ubicaciones')
    else:
        form = UbicacionAlmacenForm(instance=ubicacion)

    context = {
        'form': form,
        'ubicacion': ubicacion,
        'titulo': 'Editar ubicación',
        'accion': 'Actualizar ubicación',
    }

    return render(request, 'almacen/ubicaciones/form.html', context)

@login_required
@permiso_modulo_required('ALMACEN', 'ver')
def existencias_index(request):
    q = request.GET.get('q', '').strip()

    existencias = ExistenciaAlmacen.objects.select_related(
        'producto',
        'ubicacion',
    ).filter(
        activo=True
    ).order_by('producto__nombre', 'ubicacion__nombre')

    if q:
        existencias = existencias.filter(
            Q(producto__codigo__icontains=q)
            | Q(producto__nombre__icontains=q)
            | Q(producto__marca__icontains=q)
            | Q(producto__modelo__icontains=q)
            | Q(ubicacion__nombre__icontains=q)
        )

    context = {
        'existencias': existencias,
        'q': q,
    }

    return render(request, 'almacen/existencias/index.html', context)


@login_required
@permiso_modulo_required('ALMACEN', 'crear')
def existencia_create(request):
    if request.method == 'POST':
        form = ExistenciaAlmacenForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(request, 'Existencia registrada correctamente.')
            return redirect('almacen:existencias')
    else:
        form = ExistenciaAlmacenForm()

    context = {
        'form': form,
        'titulo': 'Nueva existencia',
        'accion': 'Crear existencia',
    }

    return render(request, 'almacen/existencias/form.html', context)


@login_required
@permiso_modulo_required('ALMACEN', 'editar')
def existencia_update(request, pk):
    existencia = get_object_or_404(
        ExistenciaAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == 'POST':
        form = ExistenciaAlmacenForm(request.POST, instance=existencia)

        if form.is_valid():
            form.save()

            messages.success(request, 'Existencia actualizada correctamente.')
            return redirect('almacen:existencias')
    else:
        form = ExistenciaAlmacenForm(instance=existencia)

    context = {
        'form': form,
        'existencia': existencia,
        'titulo': 'Editar existencia',
        'accion': 'Actualizar existencia',
    }

    return render(request, 'almacen/existencias/form.html', context)