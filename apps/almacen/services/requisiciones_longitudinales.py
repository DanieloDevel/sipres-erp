"""Entrada contextual y recomendación de unidades físicas sin reservar material."""
from decimal import Decimal
from uuid import UUID, uuid5
import hashlib
import json

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from ..models import AlmacenFisico, ProductoAlmacen, UnidadLongitudinalAlmacen
from .entradas_inventario import usuario_puede_registrar_entrada_manual
from .inventario_longitudinal_preparatorio import registrar_unidad
from .longitudinal_operativo import activar_catalogo_longitudinal_vacio
from .precision_cantidades import metraje_decimal
from .captura_longitudinal import ESTADOS


def unidades_disponibles_producto(producto):
    if not producto.activo or not producto.control_longitudinal:
        return UnidadLongitudinalAlmacen.objects.none()
    return UnidadLongitudinalAlmacen.objects.select_related(
        'existencia__ubicacion__almacen'
    ).filter(existencia__producto=producto, existencia__activo=True,
             existencia__ubicacion__activo=True,
             existencia__ubicacion__almacen__activo=True,
             existencia__ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
             estado_operativo='DISPONIBLE', metraje_actual__gt=0)


def recomendar_presentaciones(unidades, requerido):
    """Solo recibe unidades elegibles; no escribe ni suma tramos como uno continuo."""
    requerido = Decimal(requerido or 0)
    prioridad = {'PEDACERIA': 0, 'USADO': 1, 'NUEVO': 2}
    unidades = sorted(unidades, key=lambda u: (
        u.metraje_actual < requerido,
        u.metraje_actual if u.metraje_actual >= requerido else -u.metraje_actual,
        prioridad.get(u.estado_uso, 3), u.identificador))
    ideal = next((u for u in unidades if requerido > 0 and u.metraje_actual >= requerido), None)
    superior = next((u for u in unidades if requerido > 0 and u.metraje_actual > requerido), None)
    exacta = bool(ideal and ideal.metraje_actual == requerido)
    filas = []
    for unidad in unidades:
        diferencia = unidad.metraje_actual - requerido
        etiqueta = ('Sin requerimiento' if requerido <= 0 else
                    'Ideal' if unidad == ideal else
                    'Recomendada' if exacta and unidad == superior else
                    'Compatible' if diferencia >= 0 else 'Insuficiente')
        filas.append({'unidad': unidad, 'diferencia': diferencia,
                      'evaluacion': etiqueta, 'faltante': max(-diferencia, Decimal('0'))})
    return {'filas': filas, 'requerido': requerido, 'ideal': ideal,
            'exacta': exacta, 'superior': superior,
            'total': sum((u.metraje_actual for u in unidades), Decimal('0')),
            'cantidad': len(unidades), 'sin_tramo': requerido > 0 and ideal is None}


@transaction.atomic
def registrar_presentaciones_contextuales(*, producto_id, ubicacion_id, usuario,
                                          motivo, clave, filas, origen):
    if not usuario_puede_registrar_entrada_manual(usuario):
        raise PermissionDenied
    producto = ProductoAlmacen.objects.select_for_update().get(pk=producto_id)
    if not producto.activo or not producto.es_longitudinal:
        raise ValidationError('El producto no está configurado como longitudinal.')
    if producto.ubicacion_predeterminada_id != ubicacion_id:
        raise ValidationError('La ubicación predeterminada cambió. Abre nuevamente el formulario.')
    motivo = (motivo or '').strip()
    if not motivo or len(motivo) > 500:
        raise ValidationError('Indica un motivo de hasta 500 caracteres.')
    if not filas or len(filas) > 100:
        raise ValidationError('Registra entre 1 y 100 filas.')
    normalizadas = []
    for fila in filas:
        estado, cantidad = fila['estado'], fila['cantidad']
        if estado not in dict(ESTADOS) or type(cantidad) is not int or not 1 <= cantidad <= 100:
            raise ValidationError('Presentación o cantidad inválida.')
        normalizadas.append((estado, str(metraje_decimal(fila['metraje'])), cantidad))
    if sum(f[2] for f in normalizadas) > 100:
        raise ValidationError('Máximo 100 presentaciones por entrada.')
    if not producto.control_longitudinal:
        if not activar_catalogo_longitudinal_vacio(producto, usuario):
            raise ValidationError('El producto conserva antecedentes o un saldo histórico. Regulariza su inventario desde la ficha antes de ingresar nuevas presentaciones.')
    clave = UUID(str(clave))
    contexto = {'origen': origen, 'lote': str(clave), 'firma': hashlib.sha256(json.dumps(
        [producto_id, ubicacion_id, motivo, origen, normalizadas], ensure_ascii=False,
        sort_keys=True).encode()).hexdigest()}
    nuevas = 0
    indice = 0
    for estado, metros, cantidad in normalizadas:
        for _ in range(cantidad):
            _, nueva = registrar_unidad(producto_id=producto.pk, usuario=usuario,
                estado=estado, metraje=metros, ubicacion_id=ubicacion_id,
                motivo=motivo, clave=uuid5(clave, f'entrada-contextual:{indice}'), contexto=contexto)
            nuevas += int(nueva)
            indice += 1
    if nuevas:
        producto.fecha_ultimo_movimiento = timezone.now()
        producto.save(update_fields=['fecha_ultimo_movimiento', 'actualizado_en'])
    return nuevas
