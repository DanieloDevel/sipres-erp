import uuid
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from django.contrib import messages
from django.db import IntegrityError
from apps.sistema.decorators import permiso_modulo_required
from .models import ProductoAlmacen
from .forms_longitudinal import CabeceraMedicionForm, MedicionFormSet
from .services.captura_longitudinal import guardar_medicion
from .services.entradas_inventario import usuario_puede_registrar_entrada_manual


@login_required
@permiso_modulo_required("ALMACEN", "ver")
@require_http_methods(["GET", "POST"])
def medicion_longitudinal(request, pk):
    if not usuario_puede_registrar_entrada_manual(request.user):
        raise PermissionDenied
    producto = get_object_or_404(ProductoAlmacen.objects.select_related("unidad"), pk=pk, activo=True, control_longitudinal=False, modalidad_inventario="LONGITUDINAL")
    datos = request.POST if request.method == "POST" else None
    cabecera = CabeceraMedicionForm(datos, initial={"clave": uuid.uuid4()})
    filas = MedicionFormSet(datos, prefix="medicion")
    if request.method == "POST" and cabecera.is_valid() and filas.is_valid():
        items = [dict(estado=f.cleaned_data["estado"], metraje=f.cleaned_data["metraje"], ubicacion_id=f.cleaned_data["ubicacion"].pk, observaciones=f.cleaned_data["observaciones"])
                 for f in filas if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        try:
            registro, nuevo = guardar_medicion(producto_id=producto.pk, filas=items, usuario=request.user, **cabecera.cleaned_data)
        except ValidationError as exc:
            cabecera.add_error(None, exc)
        except IntegrityError:
            cabecera.add_error(None, "Conflicto de captura. Revisa los datos y vuelve a intentar.")
        else:
            messages.success(request, f"Medición preparatoria {'registrada' if nuevo else 'ya registrada'} (#{registro.pk}). No se modificó el inventario.")
            return redirect(reverse("almacen:medicion_longitudinal", args=[producto.pk])+"?embed=1")
    # Mismo catálogo permitido por el campo Django; no se amplían permisos.
    ubicaciones_mapa = [
        {"id": u.pk, "almacen_id": u.almacen_id, "almacen": str(u.almacen),
         "nombre": u.nombre, "codigo": u.codigo or "", "etiqueta": u.etiqueta_completa,
         "mapa": u.clave_mapa_almacen, "zona": u.clave_zona_mapa,
         "rack": u.rack or "", "cara": u.cara or "", "cara_etiqueta": u.get_cara_display() if u.cara else "",
         "espacio": u.espacio, "nivel": u.nivel}
        for u in filas.empty_form.fields["ubicacion"].queryset
    ]
    return render(request, "almacen/productos/medicion_longitudinal.html", {"producto":producto, "cabecera":cabecera, "filas":filas, "ubicaciones_mapa":ubicaciones_mapa,
        "mediciones":producto.regularizaciones_longitudinales.filter(clave_captura__isnull=False).order_by("-pk")[:20]})


from django.core.paginator import Paginator
from django.views.decorators.http import require_safe
from .models import UnidadLongitudinalAlmacen, PlanInventarioLongitudinal
from django.db.models import Q, Sum, Count
from .forms_longitudinal import (
    ActivarInventarioLongitudinalForm,
    PrepararInventarioForm,
    OperacionLongitudinalForm,
)
from .services.inventario_longitudinal_preparatorio import preparar_captura, registrar_unidad, modificar_unidad
from .services.longitudinal_operativo import activar_control_longitudinal, ErrorOperacionLongitudinal


def catalogo_mapa_operacion(form):
    ubicaciones_mapa = []
    if 'ubicacion' in form.fields:
        ubicaciones_mapa = [{'id': u.pk, 'almacen_id': u.almacen_id, 'almacen': str(u.almacen), 'nombre': u.nombre,
            'codigo': u.codigo or '', 'etiqueta': u.etiqueta_completa, 'mapa': u.clave_mapa_almacen, 'zona': u.clave_zona_mapa,
            'rack': u.rack or '', 'cara': u.cara or '', 'cara_etiqueta': u.get_cara_display() if u.cara else '', 'espacio': u.espacio, 'nivel': u.nivel}
            for u in form.fields['ubicacion'].queryset]
    return ubicaciones_mapa


def contexto_modal_alta(producto, form=None):
    if form is None:
        form = OperacionLongitudinalForm(prefix='operacion', tipo='ENTRADA', initial={'clave': uuid.uuid4(), 'ubicacion': producto.ubicacion_predeterminada_id})
    return {'form_alta_longitudinal': form, 'ubicaciones_alta_mapa': catalogo_mapa_operacion(form), 'abrir_modal_alta': form.is_bound}


def contexto_modales_operacion(producto):
    form_traslado = OperacionLongitudinalForm(
        prefix='operacion', tipo='TRASLADO', initial={'clave': uuid.uuid4()}
    )
    return {
        'ubicaciones_operacion_mapa': catalogo_mapa_operacion(form_traslado),
    }


@login_required
@permiso_modulo_required("ALMACEN", "ver")
@require_safe
def unidades_longitudinales(request, pk):
    producto = get_object_or_404(ProductoAlmacen.objects.select_related("unidad"), pk=pk, modalidad_inventario="LONGITUDINAL")
    unidades = UnidadLongitudinalAlmacen.objects.filter(Q(existencia__producto=producto) | Q(plan_preparatorio__producto=producto)).select_related("existencia__ubicacion__almacen", "ubicacion_preparatoria__almacen", "plan_preparatorio__producto").order_by("identificador")
    pagina = Paginator(unidades, 50).get_page(request.GET.get("page"))
    plan = PlanInventarioLongitudinal.objects.filter(producto=producto).select_related('captura').first()
    puede = producto.activo and usuario_puede_registrar_entrada_manual(request.user)
    return render(request, "almacen/productos/unidades_longitudinales.html", {"producto": producto, "pagina": pagina, "plan": plan,
        "resumen_longitudinal": resumen_unidades(unidades),
        "puede_preparar": puede and not producto.control_longitudinal,
        "puede_operar_longitudinal": puede,
        "puede_activar_longitudinal": bool(request.user.is_superuser and plan and not producto.control_longitudinal),
        **(contexto_modal_alta(producto) if puede else {}),
        **(contexto_modales_operacion(producto) if puede else {}),
    })


@login_required
@permiso_modulo_required("ALMACEN", "ver")
@require_safe
def unidad_longitudinal_detalle(request, pk, codigo):
    get_object_or_404(ProductoAlmacen, pk=pk, modalidad_inventario="LONGITUDINAL")
    unidad = get_object_or_404(UnidadLongitudinalAlmacen.objects.select_related("existencia__producto", "existencia__ubicacion__almacen", "plan_preparatorio__producto", "ubicacion_preparatoria__almacen", "unidad_origen", "creado_por"), Q(existencia__producto_id=pk) | Q(plan_preparatorio__producto_id=pk), codigo=codigo)
    movimientos = unidad.movimientos.select_related("registrado_por").order_by("-creado_en", "-pk")
    pagina = Paginator(movimientos, 50).get_page(request.GET.get("page"))
    puede = unidad.producto.activo and usuario_puede_registrar_entrada_manual(request.user)
    return render(request, "almacen/productos/unidad_longitudinal_detalle.html", {
        "producto": unidad.producto,
        "unidad": unidad,
        "pagina": pagina,
        "puede_preparar": puede and not unidad.producto.control_longitudinal and bool(unidad.plan_preparatorio_id),
        "puede_operar_longitudinal": puede,
    })


def _producto_operable(request, pk, *, requiere_preparatorio=False):
    if not usuario_puede_registrar_entrada_manual(request.user):
        raise PermissionDenied
    filtros = {
        'pk': pk,
        'activo': True,
        'modalidad_inventario': 'LONGITUDINAL',
    }
    if requiere_preparatorio:
        filtros['control_longitudinal'] = False
    return get_object_or_404(ProductoAlmacen, **filtros)


@login_required
@permiso_modulo_required('ALMACEN', 'ver')
@require_http_methods(['GET', 'POST'])
def preparar_inventario(request, pk):
    producto = _producto_operable(request, pk, requiere_preparatorio=True)
    if PlanInventarioLongitudinal.objects.filter(producto=producto).exists():
        return redirect(reverse('almacen:unidades_longitudinales', args=[pk])+'?embed=1')
    form = PrepararInventarioForm(request.POST if request.method == 'POST' else None, producto=producto)
    if request.method == 'POST' and form.is_valid():
        try:
            plan, nuevo = preparar_captura(producto_id=pk, captura_id=form.cleaned_data['captura'].pk, usuario=request.user, motivo=form.cleaned_data['motivo'])
        except ValidationError as exc:
            form.add_error(None, ValidationError(exc.messages))
        except IntegrityError:
            form.add_error(None, 'Conflicto de registro. No se aplicaron cambios.')
        else:
            messages.success(request, 'Unidades preparadas. No se modificaron los saldos convencionales.')
            return redirect(reverse('almacen:unidades_longitudinales', args=[pk])+'?embed=1')
    return render(request, 'almacen/productos/operacion_longitudinal_preparatoria.html', {'producto': producto, 'form': form, 'titulo': 'Preparar inventario longitudinal'})


@login_required
@permiso_modulo_required('ALMACEN', 'ver')
@require_http_methods(['GET', 'POST'])
def operacion_longitudinal(request, pk, tipo, codigo=None):
    producto = _producto_operable(request, pk)
    plan = PlanInventarioLongitudinal.objects.filter(producto=producto).first()
    unidad = None
    if codigo:
        consulta = UnidadLongitudinalAlmacen.objects.filter(codigo=codigo)
        consulta = (
            consulta.filter(existencia__producto=producto)
            if producto.control_longitudinal
            else consulta.filter(plan_preparatorio__producto=producto)
        )
        unidad = get_object_or_404(consulta)
    inicial = {'clave': uuid.uuid4(), 'ubicacion': producto.ubicacion_predeterminada_id}
    if unidad:
        inicial.update(metraje=str(unidad.metraje_actual), ubicacion=unidad.ubicacion_preparatoria_id, version=unidad.movimientos.order_by("-pk").values_list("pk", flat=True).first() or 0)
    form = OperacionLongitudinalForm(request.POST if request.method == 'POST' else None, prefix='operacion', tipo=tipo, initial=inicial)
    if request.method == 'POST' and form.is_valid():
        datos = form.cleaned_data.copy()
        if 'ubicacion' in datos:
            datos['ubicacion_id'] = datos.pop('ubicacion').pk
        try:
            if tipo == 'ENTRADA':
                resultado, _ = registrar_unidad(producto_id=pk, usuario=request.user, **datos)
            else:
                resultado, _ = modificar_unidad(producto_id=pk, codigo=codigo, usuario=request.user, tipo=tipo, **datos)
        except ValidationError as exc:
            form.add_error(None, ValidationError(exc.messages))
        except IntegrityError:
            form.add_error(None, 'Conflicto de registro. No se aplicaron cambios.')
        else:
            messages.success(
                request,
                'Unidad física guardada y saldo longitudinal conciliado.'
                if resultado.existencia_id
                else 'Unidad física guardada. Saldo convencional sin cambios.',
            )
            return redirect(reverse('almacen:producto_detail', args=[pk])+'?embed=1#unidadesLongTitulo')
    if tipo == 'ENTRADA' and request.method == 'POST' and request.POST.get('desde_modal') == '1':
        from .views import producto_detail
        return producto_detail(request, pk, formulario_alta=form)
    ubicaciones_mapa = catalogo_mapa_operacion(form)
    titulos = {'ENTRADA': 'Agregar unidad física', 'AJUSTE': 'Editar metraje', 'TRASLADO': 'Cambiar ubicación'}
    return render(request, 'almacen/productos/operacion_longitudinal_preparatoria.html', {'producto': producto, 'unidad': unidad, 'form': form, 'titulo': titulos[tipo], 'ubicaciones_mapa': ubicaciones_mapa, 'usa_mapa': 'ubicacion' in form.fields})


@login_required
@permiso_modulo_required('ALMACEN', 'ver')
@require_http_methods(['POST'])
def activar_inventario(request, pk):
    if not request.user.is_superuser:
        raise PermissionDenied
    producto = get_object_or_404(
        ProductoAlmacen,
        pk=pk,
        activo=True,
        modalidad_inventario='LONGITUDINAL',
    )
    form = ActivarInventarioLongitudinalForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Confirma expresamente la activación longitudinal.')
        return redirect(reverse('almacen:producto_detail', args=[pk]) + '?embed=1#unidadesLongTitulo')
    try:
        _, nueva = activar_control_longitudinal(producto.pk, request.user)
    except (ErrorOperacionLongitudinal, ValidationError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            'Control longitudinal activado y saldos conciliados.'
            if nueva
            else 'El control longitudinal ya estaba activado; no se duplicaron movimientos.',
        )
    return redirect(reverse('almacen:producto_detail', args=[pk]) + '?embed=1#unidadesLongTitulo')


def resumen_unidades(unidades):
    vigentes = unidades.filter(metraje_actual__gt=0, estado_operativo__in=['DISPONIBLE', 'RESERVADO', 'CUARENTENA'])
    return vigentes.aggregate(
        nuevas=Count('pk', filter=Q(estado_uso='NUEVO')),
        parciales=Count('pk', filter=Q(estado_uso='USADO')),
        pedaceria=Count('pk', filter=Q(estado_uso='PEDACERIA')),
        metros=Sum('metraje_actual'),
    )
