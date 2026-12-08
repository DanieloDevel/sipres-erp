"""Reglas de recepción física de paquetería, independientes de Compras."""

from django.conf import settings

from apps.almacen.models import AlmacenFisico


# Identidad natural única en AlmacenFisico (empresa, nombre). Evitar IDs
# numéricos: varían entre sandbox, bases institucionales y despliegues.
def obtener_almacen_receptor_paqueteria():
    empresa = getattr(settings, "PAQUETERIA_RECEPCION_EMPRESA", "GDS")
    nombre = getattr(settings, "PAQUETERIA_RECEPCION_ALMACEN", "Almacén Principal")
    return AlmacenFisico.objects.filter(
        empresa=empresa, nombre=nombre, activo=True,
    ).first()


def _destinos_informativos(partida):
    """El snapshot autorizado prevalece. Solo si falta, recuperar el origen real.

    No crea ni altera destinos de Compras: la conciliación mantiene sus propias
    validaciones del snapshot histórico y las cantidades autorizadas.
    """
    if partida.destino_snapshot:
        return partida.destino_snapshot
    solicitud = partida.partida_solicitud.solicitud
    if solicitud.origen == 'REABASTECIMIENTO' and solicitud.almacen_solicitante_id:
        return [{'tipo': 'STOCK', 'almacen_id': solicitud.almacen_solicitante_id,
                 'cantidad': partida.cantidad}]
    if solicitud.origen == 'SERVICIO' and solicitud.requisicion_origen_id:
        validacion = partida.partida_solicitud.validacion_origen
        return [{'tipo': 'SERVICIO', 'detalle_requisicion_id': getattr(validacion, 'detalle_requisicion_id', None),
                 'cantidad': partida.cantidad}]
    return [{}]


def clasificacion_pedido_esperado(orden):
    """Finalidad comercial de un pedido; NO indica el lugar físico de recepción.

    Compatibilidad: los snapshots históricos pueden usar ALMACEN en vez de
    STOCK. Cuando el destino es ilegible, no presumimos que sea inventario.
    """
    tipos = set()
    for partida in orden.partidas.all():
        for destino in _destinos_informativos(partida):
            if not isinstance(destino, dict):
                continue
            tipo = destino.get("tipo")
            if tipo == "SERVICIO" or (not tipo and destino.get("detalle_requisicion_id")):
                tipos.add("SERVICIO")
            elif tipo in {"STOCK", "ALMACEN"} or (not tipo and destino.get("almacen_id")):
                tipos.add("STOCK")
    if tipos == {"SERVICIO"}:
        return "SERVICIO"
    if tipos == {"STOCK"}:
        return "REABASTECIMIENTO"
    if tipos == {"SERVICIO", "STOCK"}:
        return "MIXTO"
    return "POR_IDENTIFICAR"


def ubicacion_habitual_stock(producto, almacen_id):
    """Ubicación operativa sugerida para reabastecimiento.

    Prioridad:
    1) La ubicación predeterminada del producto, si pertenece al mismo almacén.
    2) Una única ubicación activa encontrada en existencias vigentes.

    Nunca elegir una ubicación arbitraria cuando existan varias opciones activas.
    """
    if not producto or not producto.activo or not almacen_id:
        return None
    predeterminada = producto.ubicacion_predeterminada
    if (
        predeterminada
        and predeterminada.activo
        and predeterminada.es_operativa
        and predeterminada.almacen_id == almacen_id
        and getattr(predeterminada.almacen, 'activo', True)
        and not producto.existencias.filter(ubicacion=predeterminada, activo=False).exists()
    ):
        return predeterminada
    ubicaciones = []
    vistos = set()
    for existencia in producto.existencias.filter(
        activo=True,
        ubicacion__activo=True,
        ubicacion__almacen_id=almacen_id,
        ubicacion__almacen__activo=True,
    ).select_related('ubicacion__almacen').order_by('pk'):
        ubicacion = existencia.ubicacion
        if not ubicacion.es_operativa or ubicacion.pk in vistos:
            continue
        vistos.add(ubicacion.pk)
        ubicaciones.append(ubicacion)
        if len(ubicaciones) > 1:
            break
    if len(ubicaciones) == 1:
        return ubicaciones[0]
    return None


def contexto_pedido_esperado(orden):
    """Destinos por partida de la orden autorizada; jamás del formulario."""
    from apps.almacen.models import AlmacenFisico
    from apps.recursos_humanos.models import Trabajador
    from apps.ventas.models import RequisicionMaterialVentaDetalle

    filas = []
    usuarios = set()
    servicio_sin_usuario = False
    for partida in orden.partidas.select_related(
        'producto__ubicacion_predeterminada__almacen', 'partida_solicitud__producto',
        'partida_solicitud__solicitud__requisicion_origen__cotizacion',
    ):
        producto = partida.producto or partida.partida_solicitud.producto
        solicitud = partida.partida_solicitud.solicitud
        for destino in _destinos_informativos(partida):
            if not isinstance(destino, dict):
                destino = {}
            tipo = destino.get('tipo')
            fila = {'partida': partida, 'cantidad': destino.get('cantidad', partida.cantidad),
                    'motivo': 'Por identificar', 'ubicacion': None, 'almacen': None,
                    'destinatario': None, 'servicio': False, 'stock': False}
            if tipo in {'STOCK', 'ALMACEN'} or (not tipo and destino.get('almacen_id')):
                fila.update(motivo='Reabastecimiento', stock=True)
                almacen_id = destino.get('almacen_id')
                fila['almacen'] = AlmacenFisico.objects.filter(pk=almacen_id).first() if almacen_id else None
                fila['ubicacion'] = ubicacion_habitual_stock(producto, almacen_id)
            elif tipo == 'SERVICIO' or (not tipo and destino.get('detalle_requisicion_id')):
                fila.update(motivo='Material para servicio', servicio=True)
                # Usar la requisición real del destino; no tomar el solicitante de Compras.
                detalle = RequisicionMaterialVentaDetalle.objects.filter(
                    pk=destino.get('detalle_requisicion_id'),
                    requisicion_id=solicitud.requisicion_origen_id,
                ).select_related('requisicion__cotizacion__creada_por',
                                 'requisicion__expediente__cotizador_responsable',
                                 'requisicion__cotizacion__expediente__cotizador_responsable').first()
                if detalle:
                    req = detalle.requisicion
                    expediente = req.expediente or req.cotizacion.expediente
                    usuario = (expediente.cotizador_responsable if expediente else None) or req.cotizacion.creada_por
                    fila['requisicion'] = req.folio
                else:
                    usuario = None
                if usuario:
                    usuarios.add(usuario.pk)
                    trabajador = Trabajador.objects.filter(usuario_id=usuario.pk, activo=True).first()
                    fila['destinatario'] = trabajador.nombre_completo if trabajador else (usuario.get_full_name() or usuario.username)
                else:
                    servicio_sin_usuario = True
            filas.append(fila)
    destinatario = None
    if len(usuarios) == 1 and not servicio_sin_usuario and clasificacion_pedido_esperado(orden) == 'SERVICIO':
        destinatario = Trabajador.objects.filter(usuario_id=next(iter(usuarios)), activo=True).first()
    return {'filas': filas, 'destinatario': destinatario}
