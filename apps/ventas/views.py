from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.sistema.decorators import permiso_modulo_required
from decimal import Decimal, InvalidOperation

from .forms import (
    ClienteForm,
    ContactoClienteForm,
    DireccionClienteForm,
    ClienteFiscalForm,
    ExpedienteServicioForm,
    ProductoCotizableForm,
    PrecioProductoCotizableForm,
    CotizacionForm,
    CotizacionDetalleManualForm,
)

from .models import (
    Cliente,
    ContactoCliente,
    DireccionCliente,
    ClienteFiscal,
    Cotizacion,
    ExpedienteServicio,
    ProductoCotizable,
    PrecioProductoCotizable,
    CotizacionDetalle,
)


@login_required
@permiso_modulo_required('VENTAS', 'ver')
def ventas_index(request):
    total_clientes = Cliente.objects.filter(activo=True).count()
    total_expedientes = ExpedienteServicio.objects.filter(activo=True).count()
    total_cotizaciones = Cotizacion.objects.filter(activo=True).count()

    cotizaciones_pendientes = Cotizacion.objects.filter(
        activo=True,
        estado__in=[
            Cotizacion.EstadoCotizacion.BORRADOR,
            Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
            Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
        ]
    ).count()

    context = {
        'total_clientes': total_clientes,
        'total_expedientes': total_expedientes,
        'total_cotizaciones': total_cotizaciones,
        'cotizaciones_pendientes': cotizaciones_pendientes,
    }

    return render(request, 'ventas/index.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'ver')
def clientes_index(request):
    q = request.GET.get('q', '').strip()
    tipo = request.GET.get('tipo', '').strip()
    estado = request.GET.get('estado', '').strip()

    clientes = Cliente.objects.all().order_by('nombre_comercial')

    if q:
        clientes = clientes.filter(
            Q(nombre_comercial__icontains=q) |
            Q(telefono__icontains=q) |
            Q(correo__icontains=q) |
            Q(datos_fiscales__rfc__icontains=q) |
            Q(datos_fiscales__razon_social__icontains=q)
        )

    if tipo:
        clientes = clientes.filter(tipo_cliente=tipo)

    if estado == 'activos':
        clientes = clientes.filter(activo=True)
    elif estado == 'inactivos':
        clientes = clientes.filter(activo=False)

    context = {
        'clientes': clientes,
        'q': q,
        'tipo': tipo,
        'estado': estado,
        'tipos_cliente': Cliente.TipoCliente.choices,
    }

    return render(request, 'ventas/clientes/index.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'crear')
def cliente_create(request):
    if request.method == 'POST':
        form = ClienteForm(request.POST)

        if form.is_valid():
            cliente = form.save()
            messages.success(request, f'Cliente "{cliente.nombre_comercial}" registrado correctamente.')
            return redirect('ventas:cliente_detail', pk=cliente.pk)
    else:
        form = ClienteForm(initial={
            'activo': True,
        })

    context = {
        'form': form,
        'modo': 'crear',
        'titulo': 'Nuevo cliente',
    }

    return render(request, 'ventas/clientes/form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'ver')
def cliente_detail(request, pk):
    cliente = get_object_or_404(
        Cliente.objects.prefetch_related(
            'contactos',
            'direcciones',
            'expedientes',
            'cotizaciones',
        ),
        pk=pk
    )

    context = {
        'cliente': cliente,
        'contactos': cliente.contactos.all(),
        'direcciones': cliente.direcciones.all(),
        'expedientes': cliente.expedientes.all()[:10],
        'cotizaciones': cliente.cotizaciones.all()[:10],
    }

    return render(request, 'ventas/clientes/detail.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def cliente_update(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)

    if request.method == 'POST':
        form = ClienteForm(request.POST, instance=cliente)

        if form.is_valid():
            cliente = form.save()
            messages.success(request, f'Cliente "{cliente.nombre_comercial}" actualizado correctamente.')
            return redirect('ventas:cliente_detail', pk=cliente.pk)
    else:
        form = ClienteForm(instance=cliente)

    context = {
        'form': form,
        'cliente': cliente,
        'modo': 'editar',
        'titulo': 'Editar cliente',
    }

    return render(request, 'ventas/clientes/form.html', context)

@login_required
@permiso_modulo_required('VENTAS', 'editar')
def cliente_fiscal_update(request, cliente_pk):
    cliente = get_object_or_404(Cliente, pk=cliente_pk)

    try:
        fiscal = cliente.datos_fiscales
    except ClienteFiscal.DoesNotExist:
        fiscal = None

    if request.method == 'POST':
        form = ClienteFiscalForm(
            request.POST,
            request.FILES,
            instance=fiscal
        )

        if form.is_valid():
            datos_fiscales = form.save(commit=False)
            datos_fiscales.cliente = cliente
            datos_fiscales.save()

            messages.success(request, 'Datos fiscales guardados correctamente.')
            return redirect('ventas:cliente_detail', pk=cliente.pk)
    else:
        form = ClienteFiscalForm(instance=fiscal, initial={
            'activo': True,
        })

    context = {
        'form': form,
        'cliente': cliente,
        'titulo': 'Datos fiscales',
    }

    return render(request, 'ventas/clientes/fiscal_form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def contacto_create(request, cliente_pk):
    cliente = get_object_or_404(Cliente, pk=cliente_pk)

    if request.method == 'POST':
        form = ContactoClienteForm(request.POST)

        if form.is_valid():
            contacto = form.save(commit=False)
            contacto.cliente = cliente
            contacto.save()

            messages.success(request, 'Contacto registrado correctamente.')
            return redirect('ventas:cliente_detail', pk=cliente.pk)
    else:
        form = ContactoClienteForm(initial={
            'activo': True,
        })

    context = {
        'form': form,
        'cliente': cliente,
        'titulo': 'Nuevo contacto',
        'modo': 'crear',
    }

    return render(request, 'ventas/clientes/contacto_form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def contacto_update(request, pk):
    contacto = get_object_or_404(ContactoCliente, pk=pk)
    cliente = contacto.cliente

    if request.method == 'POST':
        form = ContactoClienteForm(request.POST, instance=contacto)

        if form.is_valid():
            form.save()
            messages.success(request, 'Contacto actualizado correctamente.')
            return redirect('ventas:cliente_detail', pk=cliente.pk)
    else:
        form = ContactoClienteForm(instance=contacto)

    context = {
        'form': form,
        'cliente': cliente,
        'contacto': contacto,
        'titulo': 'Editar contacto',
        'modo': 'editar',
    }

    return render(request, 'ventas/clientes/contacto_form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def direccion_create(request, cliente_pk):
    cliente = get_object_or_404(Cliente, pk=cliente_pk)

    if request.method == 'POST':
        form = DireccionClienteForm(request.POST)

        if form.is_valid():
            direccion = form.save(commit=False)
            direccion.cliente = cliente
            direccion.save()

            messages.success(request, 'Dirección registrada correctamente.')
            return redirect('ventas:cliente_detail', pk=cliente.pk)
    else:
        form = DireccionClienteForm(initial={
            'activo': True,
        })

    context = {
        'form': form,
        'cliente': cliente,
        'titulo': 'Nueva dirección',
        'modo': 'crear',
    }

    return render(request, 'ventas/clientes/direccion_form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def direccion_update(request, pk):
    direccion = get_object_or_404(DireccionCliente, pk=pk)
    cliente = direccion.cliente

    if request.method == 'POST':
        form = DireccionClienteForm(request.POST, instance=direccion)

        if form.is_valid():
            form.save()
            messages.success(request, 'Dirección actualizada correctamente.')
            return redirect('ventas:cliente_detail', pk=cliente.pk)
    else:
        form = DireccionClienteForm(instance=direccion)

    context = {
        'form': form,
        'cliente': cliente,
        'direccion': direccion,
        'titulo': 'Editar dirección',
        'modo': 'editar',
    }

    return render(request, 'ventas/clientes/direccion_form.html', context)

@login_required
@permiso_modulo_required('VENTAS', 'ver')
def expedientes_index(request):
    q = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '').strip()
    origen = request.GET.get('origen', '').strip()

    expedientes = ExpedienteServicio.objects.select_related(
        'cliente',
        'contacto',
        'direccion_servicio',
        'responsable_ventas',
        'creado_por',
    ).filter(activo=True).order_by('-creado_en', '-id')

    if q:
        expedientes = expedientes.filter(
            Q(folio__icontains=q) |
            Q(cliente__nombre_comercial__icontains=q) |
            Q(contacto__nombre__icontains=q) |
            Q(descripcion_solicitud__icontains=q) |
            Q(site_survey_externo_id__icontains=q)
        )

    if estado:
        expedientes = expedientes.filter(estado=estado)

    if origen:
        expedientes = expedientes.filter(origen_solicitud=origen)

    context = {
        'expedientes': expedientes,
        'q': q,
        'estado': estado,
        'origen': origen,
        'estados_expediente': ExpedienteServicio.EstadoExpediente.choices,
        'origenes_solicitud': ExpedienteServicio.OrigenSolicitud.choices,
    }

    return render(request, 'ventas/expedientes/index.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'crear')
def expediente_create(request):
    if request.method == 'POST':
        form = ExpedienteServicioForm(request.POST, request.FILES)

        if form.is_valid():
            expediente = form.save(commit=False)
            expediente.creado_por = request.user
            expediente.requiere_site_survey = True
            expediente.site_survey_estado = 'VALIDADO'
            
            if not expediente.responsable_ventas:
                expediente.responsable_ventas = request.user
                
            expediente.save()

            messages.success(request, f'Expediente "{expediente.folio}" creado correctamente.')
            return redirect('ventas:expediente_detail', pk=expediente.pk)
    else:
        form = ExpedienteServicioForm(initial={
            'estado': ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            'activo': True,
            'responsable_ventas': request.user,
        })

    context = {
        'form': form,
        'titulo': 'Nuevo expediente de servicio',
        'modo': 'crear',
    }

    return render(request, 'ventas/expedientes/form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'ver')
def expediente_detail(request, pk):
    expediente = get_object_or_404(
        ExpedienteServicio.objects.select_related(
            'cliente',
            'contacto',
            'direccion_servicio',
            'responsable_ventas',
            'creado_por',
        ).prefetch_related('cotizaciones'),
        pk=pk
    )

    context = {
        'expediente': expediente,
        'cotizaciones': expediente.cotizaciones.all().order_by('-creado_en', '-id'),
    }

    return render(request, 'ventas/expedientes/detail.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def expediente_update(request, pk):
    expediente = get_object_or_404(ExpedienteServicio, pk=pk)

    if request.method == 'POST':
        form = ExpedienteServicioForm(request.POST, request.FILES, instance=expediente)

        if form.is_valid():
            expediente = form.save()
            messages.success(request, f'Expediente "{expediente.folio}" actualizado correctamente.')
            return redirect('ventas:expediente_detail', pk=expediente.pk)
    else:
        form = ExpedienteServicioForm(instance=expediente)

    context = {
        'form': form,
        'expediente': expediente,
        'titulo': 'Editar expediente de servicio',
        'modo': 'editar',
    }

    return render(request, 'ventas/expedientes/form.html', context)

@login_required
@permiso_modulo_required('VENTAS', 'ver')
def catalogo_index(request):
    q = request.GET.get('q', '').strip()
    tipo = request.GET.get('tipo', '').strip()
    estado = request.GET.get('estado', '').strip()

    productos = ProductoCotizable.objects.select_related(
        'clave_sat',
        'unidad_sat',
    ).all().order_by('nombre')

    if q:
        productos = productos.filter(
            Q(codigo_interno__icontains=q) |
            Q(nombre__icontains=q) |
            Q(descripcion_cotizacion__icontains=q) |
            Q(marca__icontains=q) |
            Q(modelo__icontains=q) |
            Q(clave_sat__clave__icontains=q) |
            Q(clave_sat__descripcion__icontains=q) |
            Q(unidad_sat__clave__icontains=q) |
            Q(unidad_sat__descripcion__icontains=q)
        )

    if tipo:
        productos = productos.filter(tipo=tipo)

    if estado == 'activos':
        productos = productos.filter(activo=True)
    elif estado == 'inactivos':
        productos = productos.filter(activo=False)
    elif estado == 'precio_pendiente':
        productos = productos.filter(requiere_actualizacion_precio=True)

    context = {
        'productos': productos,
        'q': q,
        'tipo': tipo,
        'estado': estado,
        'tipos_producto': ProductoCotizable.TipoConcepto.choices,
    }

    return render(request, 'ventas/catalogo/index.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'crear')
def producto_create(request):
    if request.method == 'POST':
        form = ProductoCotizableForm(request.POST, request.FILES)

        if form.is_valid():
            producto = form.save()
            messages.success(request, f'Producto/servicio "{producto.nombre}" registrado correctamente.')
            return redirect('ventas:producto_detail', pk=producto.pk)
    else:
        form = ProductoCotizableForm(initial={
            'activo': True,
            'mostrar_imagen_cotizacion': True,
            'margen_predeterminado': 35,
        })

    context = {
        'form': form,
        'titulo': 'Nuevo producto o servicio',
        'modo': 'crear',
    }

    return render(request, 'ventas/catalogo/form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'ver')
def producto_detail(request, pk):
    producto = get_object_or_404(
        ProductoCotizable.objects.select_related(
            'clave_sat',
            'unidad_sat',
        ).prefetch_related('precios'),
        pk=pk
    )

    precios = producto.precios.all().order_by('-fecha_vigencia', '-creado_en')

    context = {
        'producto': producto,
        'precios': precios,
        'precio_vigente': producto.precio_vigente,
    }

    return render(request, 'ventas/catalogo/detail.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def producto_update(request, pk):
    producto = get_object_or_404(ProductoCotizable, pk=pk)

    if request.method == 'POST':
        form = ProductoCotizableForm(request.POST, request.FILES, instance=producto)

        if form.is_valid():
            producto = form.save()
            messages.success(request, f'Producto/servicio "{producto.nombre}" actualizado correctamente.')
            return redirect('ventas:producto_detail', pk=producto.pk)
    else:
        form = ProductoCotizableForm(instance=producto)

    context = {
        'form': form,
        'producto': producto,
        'titulo': 'Editar producto o servicio',
        'modo': 'editar',
    }

    return render(request, 'ventas/catalogo/form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def precio_producto_create(request, producto_pk):
    producto = get_object_or_404(ProductoCotizable, pk=producto_pk)

    if request.method == 'POST':
        form = PrecioProductoCotizableForm(request.POST)

        if form.is_valid():
            precio = form.save(commit=False)
            precio.producto = producto
            precio.actualizado_por = request.user
            precio.save()

            messages.success(request, 'Precio registrado correctamente.')
            return redirect('ventas:producto_detail', pk=producto.pk)
    else:
        form = PrecioProductoCotizableForm(initial={
            'vigente': True,
            'activo': True,
        })

    context = {
        'form': form,
        'producto': producto,
        'titulo': 'Nuevo precio',
        'modo': 'crear',
    }

    return render(request, 'ventas/catalogo/precio_form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def precio_producto_update(request, pk):
    precio = get_object_or_404(
        PrecioProductoCotizable.objects.select_related('producto'),
        pk=pk
    )

    producto = precio.producto

    if request.method == 'POST':
        form = PrecioProductoCotizableForm(request.POST, instance=precio)

        if form.is_valid():
            precio = form.save(commit=False)
            precio.actualizado_por = request.user
            precio.save()

            messages.success(request, 'Precio actualizado correctamente.')
            return redirect('ventas:producto_detail', pk=producto.pk)
    else:
        form = PrecioProductoCotizableForm(instance=precio)

    context = {
        'form': form,
        'producto': producto,
        'precio': precio,
        'titulo': 'Editar precio',
        'modo': 'editar',
    }

    return render(request, 'ventas/catalogo/precio_form.html', context)


def limpiar_decimal_post(valor, default=None):
    if valor is None:
        return default

    valor = str(valor).strip()
    valor = valor.replace('$', '')
    valor = valor.replace(' ', '')

    if not valor:
        return default

    if ',' in valor and '.' in valor:
        valor = valor.replace(',', '')
    elif ',' in valor:
        valor = valor.replace(',', '.')

    try:
        return Decimal(valor)
    except (InvalidOperation, ValueError):
        return default
    
@login_required
@permiso_modulo_required('VENTAS', 'ver')
def cotizaciones_index(request):
    q = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '').strip()
    tipo = request.GET.get('tipo', '').strip()

    cotizaciones = Cotizacion.objects.select_related(
        'cliente',
        'expediente',
        'creada_por',
        'aprobada_por',
    ).filter(activo=True).order_by('-creado_en', '-id')

    if q:
        cotizaciones = cotizaciones.filter(
            Q(folio__icontains=q) |
            Q(cliente__nombre_comercial__icontains=q) |
            Q(expediente__folio__icontains=q) |
            Q(asunto__icontains=q)
        )

    if estado:
        cotizaciones = cotizaciones.filter(estado=estado)

    if tipo:
        cotizaciones = cotizaciones.filter(tipo_formato=tipo)

    context = {
        'cotizaciones': cotizaciones,
        'q': q,
        'estado': estado,
        'tipo': tipo,
        'estados_cotizacion': Cotizacion.EstadoCotizacion.choices,
        'tipos_formato': Cotizacion.TipoFormato.choices,
    }

    return render(request, 'ventas/cotizaciones/index.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'crear')
def cotizacion_create(request, expediente_pk):
    expediente = get_object_or_404(
        ExpedienteServicio.objects.select_related('cliente'),
        pk=expediente_pk
    )

    if request.method == 'POST':
        form = CotizacionForm(request.POST)

        if form.is_valid():
            cotizacion = form.save(commit=False)
            cotizacion.expediente = expediente
            cotizacion.cliente = expediente.cliente
            cotizacion.creada_por = request.user
            cotizacion.estado = Cotizacion.EstadoCotizacion.BORRADOR
            cotizacion.save()

            expediente.estado = ExpedienteServicio.EstadoExpediente.COTIZADO
            expediente.save(update_fields=['estado', 'actualizado_en'])

            messages.success(request, f'Cotización "{cotizacion.folio}" creada correctamente.')
            return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)
    else:
        condicion_pago = Cotizacion.CondicionPago.ANTICIPO_70
        tipo_formato = Cotizacion.TipoFormato.PUBLICO_GENERAL

        if expediente.cliente.es_gobierno:
            condicion_pago = Cotizacion.CondicionPago.CREDITO_30_DIAS
            tipo_formato = Cotizacion.TipoFormato.GOBIERNO
        elif expediente.cliente.es_frecuente:
            condicion_pago = Cotizacion.CondicionPago.CONTADO

        form = CotizacionForm(initial={
            'tipo_formato': tipo_formato,
            'condicion_pago': condicion_pago,
            'fecha': timezone.localdate(),
            'porcentaje_ganancia': Decimal('35.00'),
            'vigencia_dias_habiles': 10,
            'asunto': expediente.descripcion_solicitud[:240],
        })

    context = {
        'form': form,
        'expediente': expediente,
        'titulo': 'Nueva cotización',
    }

    return render(request, 'ventas/cotizaciones/form.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'ver')
def cotizacion_detail(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            'cliente',
            'expediente',
            'creada_por',
            'aprobada_por',
        ),
        pk=pk
    )

    q = request.GET.get('q', '').strip()
    tipo = request.GET.get('tipo', '').strip()

    productos = ProductoCotizable.objects.select_related(
        'clave_sat',
        'unidad_sat',
    ).filter(activo=True).order_by('nombre')

    if q:
        productos = productos.filter(
            Q(codigo_interno__icontains=q) |
            Q(nombre__icontains=q) |
            Q(descripcion_cotizacion__icontains=q) |
            Q(marca__icontains=q) |
            Q(modelo__icontains=q) |
            Q(clave_sat__clave__icontains=q) |
            Q(clave_sat__descripcion__icontains=q)
        )

    if tipo:
        productos = productos.filter(tipo=tipo)

    detalles = cotizacion.detalles.select_related(
        'producto_cotizable'
    ).filter(activo=True).order_by('partida', 'id')

    manual_form = CotizacionDetalleManualForm(initial={
        'cantidad': Decimal('1.00'),
        'unidad': 'PZA',
        'porcentaje_ganancia': cotizacion.porcentaje_ganancia,
        'mostrar_imagen': True,
    })

    context = {
        'cotizacion': cotizacion,
        'detalles': detalles,
        'productos': productos[:80],
        'q': q,
        'tipo': tipo,
        'tipos_producto': ProductoCotizable.TipoConcepto.choices,
        'manual_form': manual_form,
    }

    return render(request, 'ventas/cotizaciones/detail.html', context)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def cotizacion_agregar_producto(request, pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != 'POST':
        return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)

    producto_id = request.POST.get('producto_id')
    cantidad = request.POST.get('cantidad') or '1'

    producto = get_object_or_404(ProductoCotizable, pk=producto_id, activo=True)

    try:
        cantidad_decimal = Decimal(str(cantidad))
    except Exception:
        cantidad_decimal = Decimal('1.00')

    if cantidad_decimal <= Decimal('0.00'):
        cantidad_decimal = Decimal('1.00')

    ultima_partida = cotizacion.detalles.filter(activo=True).order_by('-partida').first()
    partida = 1

    if ultima_partida:
        partida = ultima_partida.partida + 1

    detalle = CotizacionDetalle.objects.create(
        cotizacion=cotizacion,
        producto_cotizable=producto,
        partida=partida,
        tipo=producto.tipo if producto.tipo in dict(CotizacionDetalle.TipoConcepto.choices) else CotizacionDetalle.TipoConcepto.MATERIAL,
        cantidad=cantidad_decimal,
        descripcion=producto.descripcion_cotizacion,
        unidad=producto.unidad_cotizacion,
        clave_sat=producto.clave_sat.clave if producto.clave_sat else '',
        unidad_sat=producto.unidad_sat.clave if producto.unidad_sat else '',
        costo_unitario=producto.costo_vigente,
        precio_unitario=producto.precio_unitario_vigente,
        porcentaje_ganancia=cotizacion.porcentaje_ganancia,
        mostrar_imagen=producto.mostrar_imagen_cotizacion,
    )

    messages.success(request, f'Producto "{producto.nombre}" agregado a la cotización.')
    return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def cotizacion_agregar_manual(request, pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != 'POST':
        return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)

    form = CotizacionDetalleManualForm(request.POST)

    if form.is_valid():
        detalle = form.save(commit=False)
        detalle.cotizacion = cotizacion

        ultima_partida = cotizacion.detalles.filter(activo=True).order_by('-partida').first()
        detalle.partida = 1

        if ultima_partida:
            detalle.partida = ultima_partida.partida + 1

        detalle.save()

        messages.success(request, 'Concepto manual agregado correctamente.')
    else:
        messages.error(request, 'No se pudo agregar el concepto manual. Revisa los datos capturados.')

    return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)


@login_required
@permiso_modulo_required('VENTAS', 'editar')
def cotizacion_detalle_delete(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related('cotizacion'),
        pk=pk
    )

    cotizacion = detalle.cotizacion

    if request.method == 'POST':
        detalle.delete()
        messages.success(request, 'Partida eliminada correctamente.')

    return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)

@login_required
@permiso_modulo_required('VENTAS', 'editar')
def cotizacion_detalle_update(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related('cotizacion'),
        pk=pk
    )

    cotizacion = detalle.cotizacion

    if request.method == 'POST':
        form = CotizacionDetalleManualForm(request.POST, instance=detalle)

        if form.is_valid():
            detalle = form.save()
            messages.success(request, 'Partida actualizada correctamente.')
            return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)
    else:
        form = CotizacionDetalleManualForm(instance=detalle)

    context = {
        'form': form,
        'cotizacion': cotizacion,
        'detalle': detalle,
        'titulo': 'Editar partida de cotización',
    }

    return render(request, 'ventas/cotizaciones/detalle_form.html', context)

@login_required
@permiso_modulo_required('VENTAS', 'editar')
def cotizacion_detalle_inline_update(request, pk):
    detalle = get_object_or_404(
        CotizacionDetalle.objects.select_related('cotizacion'),
        pk=pk
    )

    cotizacion = detalle.cotizacion

    if request.method == 'POST':
        cantidad = limpiar_decimal_post(
            request.POST.get('cantidad'),
            detalle.cantidad
        )

        costo_unitario = limpiar_decimal_post(
            request.POST.get('costo_unitario'),
            detalle.costo_unitario
        )

        porcentaje_ganancia = limpiar_decimal_post(
            request.POST.get('porcentaje_ganancia'),
            detalle.porcentaje_ganancia
        )

        if cantidad is None or cantidad <= Decimal('0.00'):
            messages.error(request, 'La cantidad debe ser mayor a cero.')
            return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)

        if costo_unitario is None or costo_unitario < Decimal('0.00'):
            messages.error(request, 'El costo unitario no puede ser negativo.')
            return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)

        if porcentaje_ganancia is None or porcentaje_ganancia < Decimal('0.00'):
            messages.error(request, 'El porcentaje no puede ser negativo.')
            return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)

        detalle.cantidad = cantidad
        detalle.costo_unitario = costo_unitario
        detalle.porcentaje_ganancia = porcentaje_ganancia
        detalle.clave_sat = request.POST.get('clave_sat', '').strip()

        detalle.precio_unitario = Decimal('0.00')
        detalle.importe = Decimal('0.00')

        detalle.save()

        messages.success(request, 'Partida actualizada correctamente.')

    return redirect('ventas:cotizacion_detail', pk=cotizacion.pk)

@login_required
@permiso_modulo_required('VENTAS', 'ver')
def cotizacion_preview(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            'cliente',
            'expediente',
            'creada_por',
            'aprobada_por',
        ),
        pk=pk
    )

    detalles = cotizacion.detalles.select_related(
        'producto_cotizable'
    ).filter(activo=True).order_by('partida', 'id')

    context = {
        'cotizacion': cotizacion,
        'detalles': detalles,
    }

    return render(request, 'ventas/cotizaciones/preview.html', context)