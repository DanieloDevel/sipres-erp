"""Operaciones de preparación. Nunca escriben ExistenciaAlmacen ni ProductoAlmacen."""
from decimal import Decimal
from uuid import UUID, uuid5
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from ..models import (ProductoAlmacen, ExistenciaAlmacen, UbicacionAlmacen,
    RegularizacionLongitudinalAlmacen, PlanInventarioLongitudinal,
    UnidadLongitudinalAlmacen, MovimientoLongitudinalAlmacen)
from .entradas_inventario import usuario_puede_registrar_entrada_manual
from .precision_cantidades import metraje_decimal
from .captura_longitudinal import ESTADOS
from .saldos_longitudinales import sincronizar_existencias_longitudinales


def _producto(pk, usuario):
    if not usuario or not getattr(usuario, "is_active", False) or not usuario_puede_registrar_entrada_manual(usuario):
        raise PermissionDenied
    producto = ProductoAlmacen.objects.select_for_update().select_related('unidad').get(pk=pk)
    if not producto.es_longitudinal or not producto.activo:
        raise ValidationError('Producto no disponible para operación longitudinal.')
    return producto


def _ubicacion(pk):
    u = UbicacionAlmacen.objects.select_related('almacen').filter(pk=pk).first()
    if not u or not u.es_operativa:
        raise ValidationError('Selecciona una ubicación operativa.')
    return u


def _motivo(texto):
    texto = (texto or '').strip()
    if not texto or len(texto) > 500:
        raise ValidationError('Indica un motivo de hasta 500 caracteres.')
    return texto


def _clave(valor):
    try:
        return UUID(str(valor))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError('Clave de operación inválida.') from exc


def _foto(producto):
    posiciones = list(ExistenciaAlmacen.objects.select_for_update().filter(producto=producto).order_by('pk'))
    return {'unidad_id': producto.unidad_id, 'unidad': producto.unidad.nombre,
            'posiciones': [{'id': x.pk, 'ubicacion_id': x.ubicacion_id, 'total': str(x.cantidad_total),
                            'reservado': str(x.cantidad_reservada), 'disponible': str(x.cantidad_disponible),
                            'activo': x.activo} for x in posiciones]}


def _crear(plan, estado, metraje, ubicacion, nota, usuario, clave, detalle):
    if estado not in dict(ESTADOS):
        raise ValidationError('Estado de uso inválido.')
    m = metraje_decimal(metraje)
    u = UnidadLongitudinalAlmacen.objects.create(plan_preparatorio=plan, ubicacion_preparatoria=ubicacion,
        presentacion='TRAMO' if estado == 'PEDACERIA' else 'BOBINA', estado_uso=estado,
        metraje_inicial=m, metraje_actual=m, observaciones=nota, creado_por=usuario)
    MovimientoLongitudinalAlmacen.objects.create(unidad=u, tipo='ENTRADA', metraje_anterior=0,
        metraje_posterior=m, clave_idempotencia=clave, registrado_por=usuario,
        referencia='Registro físico individual (sin efecto en stock convencional)', detalle_preparatorio=detalle)
    return u


def _existencia_operativa(producto, ubicacion):
    existencia = ExistenciaAlmacen.objects.select_for_update().filter(
        producto=producto, ubicacion=ubicacion
    ).first()
    if existencia:
        if not existencia.activo:
            raise ValidationError('La posición de inventario está inactiva.')
        return existencia
    existencia = ExistenciaAlmacen(
        producto=producto,
        ubicacion=ubicacion,
        cantidad_total=0,
        cantidad_reservada=0,
        cantidad_disponible=0,
    )
    existencia._sincronizacion_longitudinal_autorizada = True
    existencia.save()
    return existencia


def _crear_operativa(producto, estado, metraje, ubicacion, nota, usuario, clave, detalle):
    if estado not in dict(ESTADOS):
        raise ValidationError('Estado de uso inválido.')
    m = metraje_decimal(metraje)
    existencia = _existencia_operativa(producto, ubicacion)
    unidad = UnidadLongitudinalAlmacen.objects.create(
        existencia=existencia,
        presentacion='TRAMO' if estado == 'PEDACERIA' else 'BOBINA',
        estado_uso=estado,
        metraje_inicial=m,
        metraje_actual=m,
        observaciones=nota,
        creado_por=usuario,
    )
    MovimientoLongitudinalAlmacen.objects.create(
        unidad=unidad,
        tipo='ENTRADA',
        metraje_anterior=0,
        metraje_posterior=m,
        clave_idempotencia=clave,
        registrado_por=usuario,
        referencia='Alta operativa de unidad física longitudinal',
        detalle_preparatorio=detalle,
    )
    sincronizar_existencias_longitudinales(producto.pk)
    return unidad


@transaction.atomic
def preparar_captura(*, producto_id, captura_id, usuario, motivo):
    producto = _producto(producto_id, usuario)
    if producto.control_longitudinal:
        raise ValidationError('El producto ya tiene control longitudinal operativo.')
    motivo = _motivo(motivo)
    captura = RegularizacionLongitudinalAlmacen.objects.filter(pk=captura_id, producto=producto, clave_captura__isnull=False).first()
    if not captura:
        raise ValidationError('Captura inválida.')
    previo = PlanInventarioLongitudinal.objects.filter(producto=producto).first()
    if previo:
        if previo.captura_id == captura.pk:
            return previo, False
        raise ValidationError('Ya existe un plan para el producto. No se pueden acumular capturas.')
    if RegularizacionLongitudinalAlmacen.objects.filter(producto=producto, clave_captura__isnull=False, pk__gt=captura.pk).exists():
        raise ValidationError('Selecciona la medición más reciente del producto.')
    if UnidadLongitudinalAlmacen.objects.filter(existencia__producto=producto).exists():
        raise ValidationError('El producto ya tiene unidades vinculadas a existencias; requiere revisión.')
    foto = _foto(producto)
    saldo = sum((Decimal(p['total']) for p in foto['posiciones']), Decimal('0'))
    if saldo != captura.cantidad_anterior or producto.unidad.nombre != captura.unidad_anterior:
        raise ValidationError('La unidad o saldo cambió desde la medición. Realiza una nueva medición.')
    filas = captura.detalle_medicion
    if not isinstance(filas, list) or not 1 <= len(filas) <= 100:
        raise ValidationError('Detalle de captura inválido.')
    for f in filas:
        if (not isinstance(f, dict) or f.get('estado') not in dict(ESTADOS)
                or 'metraje' not in f or not isinstance(f.get('ubicacion_id'), int)
                or isinstance(f.get('ubicacion_id'), bool)
                or not isinstance(f.get('observaciones', ''), str)
                or len(f.get('observaciones', '')) > 250):
            raise ValidationError('Una fila de la medición tiene datos inválidos.')
        if f.get('presentacion') != ('TRAMO' if f['estado'] == 'PEDACERIA' else 'BOBINA'):
            raise ValidationError('La presentación de la medición es incompatible.')
    total = sum((metraje_decimal(f['metraje']) for f in filas), Decimal('0'))
    if total != captura.metraje_verificado:
        raise ValidationError('El detalle no coincide con el total de la captura.')
    foto['motivo'] = motivo
    plan = PlanInventarioLongitudinal.objects.create(producto=producto, captura=captura, fotografia=foto, registrado_por=usuario)
    for indice, f in enumerate(filas):
        ubicacion = _ubicacion(f['ubicacion_id'])
        _crear(plan, f['estado'], f['metraje'], ubicacion, f.get('observaciones',''), usuario,
            uuid5(captura.clave_captura, f'preparacion:{indice}'), {'captura_id': captura.pk, 'fila': indice+1, 'ubicacion_id': ubicacion.pk, 'ubicacion': ubicacion.etiqueta_completa, 'motivo': motivo})
    return plan, True


@transaction.atomic
def registrar_unidad(*, producto_id, usuario, estado, metraje, ubicacion_id, motivo, clave, contexto=None):
    producto = _producto(producto_id, usuario)
    motivo, clave = _motivo(motivo or 'Registro físico individual'), _clave(clave)
    plan = PlanInventarioLongitudinal.objects.filter(producto=producto).first()
    if not producto.control_longitudinal and not plan:
        from .longitudinal_operativo import activar_catalogo_longitudinal_vacio
        activar_catalogo_longitudinal_vacio(producto, usuario)
    if not producto.control_longitudinal and not plan:
        if UnidadLongitudinalAlmacen.objects.filter(existencia__producto=producto).exists():
            raise ValidationError('El producto tiene unidades vinculadas a existencias; requiere revisión.')
        foto = _foto(producto)
        foto['motivo'] = 'Inicio de catálogo individual'
        plan = PlanInventarioLongitudinal.objects.create(producto=producto, fotografia=foto, registrado_por=usuario)
    ubicacion = _ubicacion(ubicacion_id)
    detalle = {'operacion': 'alta', 'estado': estado, 'metraje': str(metraje_decimal(metraje)), 'ubicacion_id': ubicacion.pk, 'ubicacion': ubicacion.etiqueta_completa, 'motivo': motivo}
    if contexto is not None:
        detalle['contexto_entrada'] = contexto
    previo = MovimientoLongitudinalAlmacen.objects.filter(clave_idempotencia=clave).select_related('unidad').first()
    if previo:
        pertenece = (
            previo.unidad.existencia_id
            and previo.unidad.existencia.producto_id == producto.pk
            if producto.control_longitudinal
            else plan and previo.unidad.plan_preparatorio_id == plan.pk
        )
        if pertenece and previo.registrado_por_id == usuario.pk and previo.detalle_preparatorio == detalle:
            return previo.unidad, False
        raise ValidationError('Clave de operación ya utilizada.')
    if producto.control_longitudinal:
        return _crear_operativa(
            producto, estado, metraje, ubicacion, motivo, usuario, clave, detalle
        ), True
    return _crear(plan, estado, metraje, ubicacion, motivo, usuario, clave, detalle), True


@transaction.atomic
def modificar_unidad(*, producto_id, codigo, usuario, tipo, motivo, clave, version, metraje=None, ubicacion_id=None):
    producto = _producto(producto_id, usuario)
    motivo, clave = _motivo(motivo), _clave(clave)
    unidades = UnidadLongitudinalAlmacen.objects.select_for_update().filter(codigo=codigo)
    if producto.control_longitudinal:
        unidades = unidades.filter(existencia__producto=producto)
    else:
        unidades = unidades.filter(plan_preparatorio__producto=producto)
    u = unidades.select_related('existencia__ubicacion', 'ubicacion_preparatoria').first()
    if not u or u.estado_operativo not in ('DISPONIBLE','AGOTADO'):
        raise ValidationError(
            'La unidad no está disponible para ajuste o traslado. '
            'Las unidades reservadas o entregadas son inmutables.'
        )
    if tipo not in ('AJUSTE','TRASLADO'):
        raise ValidationError('Operación inválida.')
    if tipo == 'TRASLADO' and (not isinstance(ubicacion_id, int) or isinstance(ubicacion_id, bool)):
        raise ValidationError('Selecciona una ubicación válida.')
    solicitud = {'operacion': tipo, 'motivo': motivo, 'version': version, 'metraje': str(metraje_decimal(metraje, permite_cero=True)) if tipo == 'AJUSTE' else None, 'ubicacion_id': int(ubicacion_id) if tipo == 'TRASLADO' else None}
    previo = MovimientoLongitudinalAlmacen.objects.filter(clave_idempotencia=clave).first()
    if previo:
        if previo.unidad_id == u.pk and previo.registrado_por_id == usuario.pk and previo.detalle_preparatorio.get('solicitud') == solicitud:
            return u, False
        raise ValidationError('Clave de operación ya utilizada.')
    ultima = u.movimientos.order_by('-pk').values_list('pk', flat=True).first() or 0
    if version != ultima:
        raise ValidationError('La unidad cambió desde que abriste el formulario. Vuelve a abrirlo y revisa el metraje y ubicación actuales.')
    anterior = u.metraje_actual
    origen = u.ubicacion_fisica
    estado_anterior = u.estado_uso
    if tipo == 'AJUSTE':
        m = metraje_decimal(metraje, permite_cero=True)
        if m > u.metraje_inicial or m == anterior:
            raise ValidationError('El ajuste debe cambiar el saldo sin superar el metraje inicial.')
        u.metraje_actual = m
        if u.estado_uso == 'NUEVO' and m != u.metraje_inicial:
            u.estado_uso = 'USADO'
        u.estado_operativo = 'AGOTADO' if m == 0 else 'DISPONIBLE'
    else:
        destino = _ubicacion(ubicacion_id)
        if destino.pk == origen.pk or anterior == 0:
            raise ValidationError('Elige otra ubicación para una unidad con metraje positivo.')
        if producto.control_longitudinal:
            u.existencia = _existencia_operativa(producto, destino)
        else:
            u.ubicacion_preparatoria = destino
    u.save()
    MovimientoLongitudinalAlmacen.objects.create(unidad=u, tipo=tipo, metraje_anterior=anterior,
        metraje_posterior=u.metraje_actual, clave_idempotencia=clave, registrado_por=usuario,
        referencia=('Actualización operativa de unidad longitudinal' if producto.control_longitudinal else 'Actualización física individual (sin efecto en stock convencional)'), detalle_preparatorio={'solicitud': solicitud,
            'motivo': motivo, 'origen_id': origen.pk, 'origen': origen.etiqueta_completa,
            'destino_id': u.ubicacion_fisica.pk, 'destino': u.ubicacion_fisica.etiqueta_completa,
            'estado_anterior': estado_anterior, 'estado_posterior': u.estado_uso})
    if producto.control_longitudinal:
        sincronizar_existencias_longitudinales(producto.pk)
    return u, True
