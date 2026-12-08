"""RC2-B: recepción de pedidos identificados, sin movimientos de inventario."""
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.compras.models import DestinoSolicitudCompra, EnvioOrdenCompra, RecepcionCompra
from apps.compras.services.conciliaciones import conciliar_contenido_compra
from apps.compras.services.destinos_recepcion import asignar_contenido_a_destino, _destino_snapshot
from apps.compras.services.recepciones import registrar_recepcion_compra, _cantidad
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from ..models import ContenidoReabastecimientoPaquete, PaqueteAlmacen, HistorialPaqueteAlmacen
from .recepcion_fisica import ubicacion_habitual_stock
from .ingresos_compras import ErrorIngresoCompraProtegido, validar_compra_protegida

TERMINALES = {PaqueteAlmacen.Estado.CANCELADO, PaqueteAlmacen.Estado.INGRESADO_INVENTARIO,
              PaqueteAlmacen.Estado.ENTREGADO}


def es_guiada(paquete):
    return bool(paquete.orden_compra_esperada_id and paquete.clasificacion in {
        PaqueteAlmacen.Clasificacion.REABASTECIMIENTO, PaqueteAlmacen.Clasificacion.SERVICIO})


def _validar(paquete, usuario):
    if not usuario_tiene_permiso(usuario, 'ALMACEN', 'preparar_material'):
        raise PermissionDenied
    if not es_guiada(paquete) or paquete.estado in TERMINALES:
        raise ValidationError('Este paquete no admite verificación guiada.')


def _plan_partida(paquete, partida, cantidad):
    producto = partida.producto
    if not producto or not producto.activo:
        raise ValidationError(f'{partida.descripcion}: Compras debe identificar un producto activo del catálogo.')
    if producto.es_longitudinal:
        raise ValidationError(f'{partida.descripcion}: requiere recepción por unidades físicas longitudinales (RC2-C).')
    destinos = list(DestinoSolicitudCompra.objects.filter(partida_id=partida.partida_solicitud_id).order_by('pk'))
    if len(destinos) != 1:
        raise ValidationError(f'{partida.descripcion}: Compras debe resolver el destino autorizado; no es único.')
    destino = destinos[0]
    esperado = 'STOCK' if paquete.clasificacion == 'REABASTECIMIENTO' else 'SERVICIO'
    origen = partida.partida_solicitud.solicitud.origen
    if destino.tipo != esperado or origen != ('REABASTECIMIENTO' if esperado == 'STOCK' else 'SERVICIO'):
        raise ValidationError(f'{partida.descripcion}: el origen y el destino autorizado no coinciden.')
    _destino_snapshot(partida, destino)
    if destino.tipo == 'STOCK' and destino.almacen_destino_id != paquete.almacen_receptor_id:
        raise ValidationError(f'{partida.descripcion}: requiere traslado al almacén de destino (RC2-C).')
    ubicacion = ubicacion_habitual_stock(producto, paquete.almacen_receptor_id)
    if not ubicacion and destino.tipo == 'SERVICIO':
        resguardo = paquete.ubicacion_resguardo
        if (resguardo and resguardo.almacen_id == paquete.almacen_receptor_id and resguardo.es_operativa
                and not producto.existencias.filter(ubicacion=resguardo, activo=False).exists()):
            ubicacion = resguardo
    if not ubicacion:
        raise ValidationError(f'{partida.descripcion}: falta una ubicación operativa inequívoca en el almacén receptor. Configúrala en el catálogo y reintenta.')
    return producto, ubicacion, destino, cantidad


@transaction.atomic
def preparar_contenido_guiado(*, paquete_id, usuario):
    """Todo o nada para la conciliación; una recepción ya registrada se conserva."""
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    _validar(paquete, usuario)
    recepcion = RecepcionCompra.objects.filter(paquete=paquete).first()
    if not recepcion:
        raise ValidationError('Primero verifica las cantidades físicas.')
    partidas = list(recepcion.partidas.select_related('partida_envio__partida_orden__producto').order_by('pk'))
    if not partidas or any(p.cantidad_recibida != p.cantidad_aceptada + p.cantidad_rechazada for p in partidas):
        raise ValidationError('Recepción incompleta o histórica sin clasificar; Compras debe revisarla.')
    aceptadas = [p for p in partidas if p.cantidad_aceptada > 0]
    if not aceptadas:
        raise ValidationError('Material rechazado; pendiente de resolución con Compras.')
    if paquete.contenidos_reabastecimiento.exists():
        raise ValidationError('Ya existen contenidos registrados. No se duplicarán; revisa la preparación existente.')
    planes = [(p, _plan_partida(paquete, p.partida_envio.partida_orden, p.cantidad_aceptada)) for p in aceptadas]
    for p, (producto, ubicacion, destino, cantidad) in planes:
        contenido = ContenidoReabastecimientoPaquete(paquete=paquete, producto=producto,
                                                       ubicacion_destino=ubicacion, cantidad=cantidad)
        contenido.full_clean()
        contenido.save()
        conciliacion = conciliar_contenido_compra(partida_recepcion_id=p.pk, contenido_id=contenido.pk, usuario=usuario)
        asignar_contenido_a_destino(conciliacion_id=conciliacion.pk, destino_id=destino.pk,
                                    cantidad=cantidad, usuario=usuario, clave_idempotencia=uuid4())
    # Misma validación de ingreso, sin realizar escrituras de inventario ni exigir
    # permiso de ajuste al usuario que solo prepara la recepción.
    try:
        validar_compra_protegida(paquete_id=paquete.pk)
    except ErrorIngresoCompraProtegido as exc:
        raise ValidationError(str(exc)) from exc
    anterior = paquete.estado
    paquete.estado = PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO
    paquete.save(update_fields=['estado', 'actualizado_en'])
    HistorialPaqueteAlmacen.objects.create(paquete=paquete, accion='VERIFICACION_GUIADA_COMPLETA',
        estado_anterior=anterior, estado_nuevo=paquete.estado,
        detalle=f'{len(planes)} partida(s) conciliada(s) y asignada(s), sin movimientos de inventario.', usuario=usuario)
    return len(planes)


@transaction.atomic
def verificar_recepcion_guiada(*, paquete_id, envio_id, cantidades, usuario, observaciones=''):
    """Guarda hechos físicos y calcula aceptadas en servidor, no en el cliente."""
    # Mismo orden de bloqueos que registrar_recepcion_compra.
    envio = EnvioOrdenCompra.objects.select_for_update().get(pk=envio_id)
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    _validar(paquete, usuario)
    if envio.orden_id != paquete.orden_compra_esperada_id:
        raise ValidationError('El envío no corresponde al pedido esperado.')
    if paquete.contenidos_reabastecimiento.exists():
        raise ValidationError('El paquete tiene contenido manual previo; revisa ese registro antes de verificar.')
    partidas = {}
    for pk, (recibida, rechazada) in cantidades.items():
        recibida, rechazada = _cantidad(recibida), _cantidad(rechazada)
        if rechazada > recibida:
            raise ValidationError('Las rechazadas no pueden superar las recibidas.')
        if rechazada and not observaciones.strip():
            raise ValidationError('Describe el motivo del rechazo en observaciones.')
        if recibida:
            partidas[pk] = (recibida, recibida - rechazada, rechazada)
    recepcion = registrar_recepcion_compra(envio_id=envio.pk, paquete_id=paquete.pk,
                    partidas=partidas, usuario=usuario, observaciones=observaciones)
    # Savepoint: preservar la recepción física aunque un destino o catálogo
    # impida preparar su ingreso. Nunca dejar conciliaciones parciales.
    try:
        preparar_contenido_guiado(paquete_id=paquete.pk, usuario=usuario)
    except ValidationError as exc:
        return recepcion, ' '.join(exc.messages)
    return recepcion, ''


def pendientes_preparacion_guiada(paquete, recepcion):
    """Diagnóstico de solo lectura, no crea destinos ni cambia cantidades."""
    if not recepcion or paquete.contenidos_reabastecimiento.exists():
        return []
    pendientes = []
    for p in recepcion.partidas.all():
        if p.cantidad_aceptada > 0:
            try:
                _plan_partida(paquete, p.partida_envio.partida_orden, p.cantidad_aceptada)
            except ValidationError as exc:
                pendientes.extend(exc.messages)
    return pendientes
