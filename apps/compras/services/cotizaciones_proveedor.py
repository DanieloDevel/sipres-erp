from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.sistema.models import EventoOperativo
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo, registrar_politica_evento

from ..models import (
    ComparativoCompra, CotizacionProveedor, DocumentoCotizacionProveedor,
    HistorialCotizacionProveedor, HistorialSeleccionCompra,
    PartidaCotizacionProveedor, PartidaSolicitudCompra,
    SeleccionPropuestaCompra, SolicitudCompra,
)


registrar_politica_evento("COTIZACION_PROVEEDOR_CAPTURADA", referencias=("solicitud_id", "cotizacion_id", "proveedor_id"), metadatos=("partidas",))
registrar_politica_evento("PROPUESTA_COMPRA_SELECCIONADA", referencias=("solicitud_id", "partida_id", "oferta_id"), metadatos=("cantidad", "cambio"))
registrar_politica_evento("ALTERNATIVA_COMPRA_VALIDADA", referencias=("solicitud_id", "oferta_id"), metadatos=("decision",))
registrar_politica_evento("COMPARATIVO_COMPRA_PREPARADO", referencias=("solicitud_id", "comparativo_id"), metadatos=("selecciones",))
registrar_politica_evento("COTIZACION_PROVEEDOR_ACTUALIZADA", referencias=("solicitud_id", "cotizacion_id", "proveedor_id"), metadatos=("version_anterior", "version_nueva"))


CAMPOS_PARTIDA_EDITABLES = (
    "cantidad_ofertada", "precio_unitario", "descripcion_ofertada",
    "disponible", "tiempo_entrega", "observaciones", "es_alternativa",
)


def _serializar(valor):
    if hasattr(valor, "isoformat"):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return str(valor)
    return valor


def _snapshot_cotizacion(cotizacion):
    campos = (
        "proveedor_id", "referencia", "fecha_cotizacion", "vigencia_hasta",
        "modalidad", "moneda", "tratamiento_iva", "tasa_iva", "descuento",
        "costo_envio", "tratamiento_iva_envio", "otros_costos",
        "tratamiento_iva_otros", "costos_adicionales_confirmados",
        "tiempo_entrega", "modalidad_entrega", "lugar_entrega",
        "observaciones", "condiciones_comerciales", "version_edicion",
    )
    return {
        "datos": {campo: _serializar(getattr(cotizacion, campo)) for campo in campos},
        "partidas": {
            str(item.partida_solicitud_id): {
                campo: _serializar(getattr(item, campo)) for campo in CAMPOS_PARTIDA_EDITABLES
            }
            for item in cotizacion.partidas.all()
        },
    }


def presentar_ofertas_comparables(partidas):
    """Anota ofertas para la UI sin persistir ni inferir compatibilidad técnica."""
    partidas = list(partidas)
    ofertas_por_partida = {
        partida.pk: list(partida.ofertas_proveedor.all()) for partida in partidas
    }
    ofertas_todas = [
        oferta for ofertas in ofertas_por_partida.values() for oferta in ofertas
    ]
    cotizaciones_ids = {oferta.cotizacion_id for oferta in ofertas_todas}
    cantidades_por_cotizacion = {
        fila["cotizacion_id"]: fila["total"]
        for fila in PartidaCotizacionProveedor.objects.filter(
            cotizacion_id__in=cotizaciones_ids
        ).values("cotizacion_id").annotate(total=Count("pk"))
    }
    for oferta in ofertas_todas:
        oferta.cotizacion._numero_partidas_comparativo = (
            cantidades_por_cotizacion.get(oferta.cotizacion_id, 0)
        )
    for partida in partidas:
        ofertas = ofertas_por_partida[partida.pk]
        partida.ofertas_presentadas = ofertas
        comparables = []
        for oferta in ofertas:
            costo, motivo = oferta.costo_final_comparable()
            oferta.costo_final_linea = costo
            oferta.motivo_comparacion = motivo
            oferta.indicador_precio = ""
            if costo is not None:
                comparables.append(oferta)

        partida.comparacion_incompleta = len(comparables) != len(ofertas)
        if partida.comparacion_incompleta:
            continue

        monedas = {oferta.cotizacion.moneda for oferta in comparables}
        if len(monedas) > 1:
            partida.comparacion_incompleta = True
            for oferta in comparables:
                oferta.costo_final_linea = None
                oferta.motivo_comparacion = "Las propuestas comparables utilizan monedas diferentes."
            continue
        if len(comparables) < 2:
            continue
        minimo = min(oferta.costo_final_linea for oferta in comparables)
        ganadoras = [oferta for oferta in comparables if oferta.costo_final_linea == minimo]
        indicador = "EMPATE" if len(ganadoras) > 1 else "MAS_BAJO"
        for oferta in ganadoras:
            oferta.indicador_precio = indicador
    return partidas


@transaction.atomic
def crear_cotizacion_proveedor(*, solicitud, usuario, datos, partidas, clave_idempotencia, documento=None):
    from .alcances import cantidades_autorizadas

    solicitud = SolicitudCompra.objects.select_for_update().get(pk=solicitud.pk, activo=True)
    existente = CotizacionProveedor.objects.filter(clave_idempotencia=clave_idempotencia).first()
    if existente:
        if existente.solicitud_id != solicitud.pk or existente.capturada_por_id != usuario.pk:
            raise ValidationError("La referencia de envío ya fue utilizada por otra operación.")
        return existente
    if not partidas:
        raise ValidationError("La propuesta requiere al menos una partida.")
    limites = cantidades_autorizadas(solicitud)
    if limites is not None:
        for item in partidas:
            limite = limites.get(item["partida"].pk)
            if limite is None or limite <= 0:
                raise ValidationError("La propuesta contiene una partida no autorizada para cotizar.")
            if item["cantidad"] > limite:
                raise ValidationError("La propuesta excede la cantidad autorizada por Dirección.")
    cotizacion = CotizacionProveedor.objects.create(
        solicitud=solicitud, capturada_por=usuario,
        clave_idempotencia=clave_idempotencia, **datos,
    )
    for item in partidas:
        PartidaCotizacionProveedor.objects.create(
            cotizacion=cotizacion, partida_solicitud=item["partida"],
            cantidad_ofertada=item["cantidad"], precio_unitario=item["precio_unitario"],
            descripcion_ofertada=item["descripcion"], disponible=item["disponible"],
            tiempo_entrega=item["tiempo_entrega"], observaciones=item["observaciones"],
            es_alternativa=item["es_alternativa"],
        )
    if cotizacion.descuento > cotizacion.subtotal:
        raise ValidationError("El descuento global no puede exceder el subtotal de la propuesta.")
    if documento:
        DocumentoCotizacionProveedor.objects.create(
            cotizacion=cotizacion, archivo=documento, nombre=documento.name, cargado_por=usuario,
        )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="COTIZACION_PROVEEDOR_CAPTURADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Se capturó una cotización recibida de proveedor.",
        entidad_tipo="compras.CotizacionProveedor", entidad_id=cotizacion.pk,
        entidad_etiqueta=cotizacion.referencia or str(cotizacion.uuid), actor=usuario,
        referencias={"solicitud_id": solicitud.pk, "cotizacion_id": cotizacion.pk, "proveedor_id": cotizacion.proveedor_id},
        metadatos={"partidas": len(partidas)}, origen=EventoOperativo.Origen.WEB,
    )
    return cotizacion


@transaction.atomic
def actualizar_cotizacion_proveedor(*, cotizacion_id, usuario, datos, partidas, version_edicion, documento=None):
    cotizacion = CotizacionProveedor.objects.select_for_update().select_related("solicitud").get(pk=cotizacion_id)
    if cotizacion.version_edicion != version_edicion:
        raise ValidationError("La cotización fue modificada por otro usuario. Recarga antes de guardar.")
    anteriores = _snapshot_cotizacion(cotizacion)
    lineas = {
        item.partida_solicitud_id: item
        for item in cotizacion.partidas.select_for_update().all()
    }
    if set(lineas) != {item["partida"].pk for item in partidas}:
        raise ValidationError("Las partidas enviadas no coinciden con la cotización registrada.")

    for campo, valor in datos.items():
        setattr(cotizacion, campo, valor)
    cotizacion.version_edicion += 1
    cotizacion.save()
    for item in partidas:
        linea = lineas[item["partida"].pk]
        valores = {
            "cantidad_ofertada": item["cantidad"],
            "precio_unitario": item["precio_unitario"],
            "descripcion_ofertada": item["descripcion"],
            "disponible": item["disponible"],
            "tiempo_entrega": item["tiempo_entrega"],
            "observaciones": item["observaciones"],
            "es_alternativa": item["es_alternativa"],
        }
        for campo, valor in valores.items():
            setattr(linea, campo, valor)
        linea.save()
    if cotizacion.solicitud.flujo_comercial_version == SolicitudCompra.FlujoComercial.ALCANCE_V1:
        from .candidatos import invalidar_candidatos_por_cotizacion
        invalidar_candidatos_por_cotizacion(
            cotizacion=cotizacion, usuario=usuario,
            motivo="La cotización cambió y debe volver a confirmarse como candidata.",
        )
    if cotizacion.descuento > cotizacion.subtotal:
        raise ValidationError("El descuento global no puede exceder el subtotal de la propuesta.")
    if documento:
        DocumentoCotizacionProveedor.objects.create(
            cotizacion=cotizacion, archivo=documento, nombre=documento.name, cargado_por=usuario,
        )

    comparativo = ComparativoCompra.objects.select_for_update().filter(
        solicitud=cotizacion.solicitud,
        selecciones__oferta__cotizacion=cotizacion,
    ).distinct().first()
    if comparativo:
        from .autorizaciones import invalidar_autorizaciones_pendientes
        invalidar_autorizaciones_pendientes(
            comparativo=comparativo, usuario=usuario,
            motivo="La propuesta seleccionada cambió y debe presentarse una nueva versión económica.",
        )
        comparativo.estado = ComparativoCompra.Estado.EN_PREPARACION
        comparativo.preparado_por = None
        comparativo.preparado_en = None
        comparativo.save(update_fields=["estado", "preparado_por", "preparado_en", "actualizado_en"])

    nuevos = _snapshot_cotizacion(cotizacion)
    HistorialCotizacionProveedor.objects.create(
        cotizacion=cotizacion, valores_anteriores=anteriores,
        valores_nuevos=nuevos, modificado_por=usuario,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="COTIZACION_PROVEEDOR_ACTUALIZADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Se actualizaron datos comerciales de una cotización de proveedor.",
        entidad_tipo="compras.CotizacionProveedor", entidad_id=cotizacion.pk,
        entidad_etiqueta=cotizacion.referencia or str(cotizacion.uuid), actor=usuario,
        referencias={"solicitud_id": cotizacion.solicitud_id, "cotizacion_id": cotizacion.pk, "proveedor_id": cotizacion.proveedor_id},
        metadatos={"version_anterior": version_edicion, "version_nueva": cotizacion.version_edicion},
        origen=EventoOperativo.Origen.WEB,
    )
    return cotizacion


@transaction.atomic
def seleccionar_oferta(*, solicitud_id, partida_id, oferta_id, cantidad, justificacion, usuario):
    from .alcances import cantidad_objetivo_partida

    solicitud = SolicitudCompra.objects.select_for_update().get(pk=solicitud_id, activo=True)
    if solicitud.flujo_comercial_version == SolicitudCompra.FlujoComercial.ALCANCE_V1:
        raise ValidationError(
            "En ALCANCE_V1 Compras preselecciona candidatos; la oferta ganadora corresponde a Dirección."
        )
    partida = PartidaSolicitudCompra.objects.select_for_update().get(
        pk=partida_id, solicitud=solicitud,
        estado_revision=PartidaSolicitudCompra.EstadoRevision.PROCEDE,
    )
    oferta = PartidaCotizacionProveedor.objects.select_related("cotizacion").get(
        pk=oferta_id, partida_solicitud=partida, cotizacion__solicitud=solicitud,
    )
    if cantidad > cantidad_objetivo_partida(partida):
        raise ValidationError("La selección excede la cantidad autorizada por Dirección.")
    comparativo, _ = ComparativoCompra.objects.select_for_update().get_or_create(solicitud=solicitud)
    if comparativo.estado == ComparativoCompra.Estado.PREPARADO:
        raise ValidationError("El comparativo ya está preparado para autorización.")
    seleccion, creada = SeleccionPropuestaCompra.objects.get_or_create(
        partida_solicitud=partida,
        defaults={"comparativo": comparativo, "oferta": oferta, "cantidad": cantidad,
                  "justificacion": justificacion, "seleccionada_por": usuario},
    )
    if not creada:
        seleccion.oferta = oferta
        seleccion.cantidad = cantidad
        seleccion.justificacion = justificacion
        seleccion.seleccionada_por = usuario
        seleccion.save()
    HistorialSeleccionCompra.objects.create(
        seleccion=seleccion, oferta=oferta, cantidad=cantidad,
        justificacion=justificacion, actor=usuario,
    )
    registrar_evento_operativo(
        modulo="COMPRAS", accion="PROPUESTA_COMPRA_SELECCIONADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Se registró una selección del comparativo de compra.",
        entidad_tipo="compras.SeleccionPropuestaCompra", entidad_id=seleccion.pk,
        entidad_etiqueta=solicitud.folio, actor=usuario,
        referencias={"solicitud_id": solicitud.pk, "partida_id": partida.pk, "oferta_id": oferta.pk},
        metadatos={"cantidad": cantidad, "cambio": not creada}, origen=EventoOperativo.Origen.WEB,
    )
    return seleccion


@transaction.atomic
def validar_alternativa(*, oferta_id, decision, observaciones, usuario):
    oferta = PartidaCotizacionProveedor.objects.select_for_update().select_related("cotizacion__solicitud").get(pk=oferta_id, es_alternativa=True)
    if oferta.cotizacion.solicitud.origen != SolicitudCompra.Origen.SERVICIO:
        raise ValidationError("Esta alternativa no pertenece a una necesidad técnica de servicio.")
    if decision not in {PartidaCotizacionProveedor.EstadoTecnico.APROBADA, PartidaCotizacionProveedor.EstadoTecnico.RECHAZADA}:
        raise ValidationError("La decisión técnica no es válida.")
    oferta.estado_tecnico = decision
    oferta.validacion_tecnica_observaciones = observaciones
    oferta.validada_tecnicamente_por = usuario
    oferta.validada_tecnicamente_en = timezone.now()
    oferta.save()
    registrar_evento_operativo(
        modulo="COMPRAS", accion="ALTERNATIVA_COMPRA_VALIDADA",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="Proyectos registró la validación de una alternativa de compra.",
        entidad_tipo="compras.PartidaCotizacionProveedor", entidad_id=oferta.pk,
        entidad_etiqueta=oferta.cotizacion.solicitud.folio, actor=usuario,
        referencias={"solicitud_id": oferta.cotizacion.solicitud_id, "oferta_id": oferta.pk},
        metadatos={"decision": decision}, origen=EventoOperativo.Origen.WEB,
    )
    return oferta


@transaction.atomic
def preparar_comparativo(*, solicitud_id, usuario):
    from .alcances import cantidades_autorizadas

    solicitud = SolicitudCompra.objects.select_for_update().get(pk=solicitud_id, activo=True)
    if solicitud.flujo_comercial_version == SolicitudCompra.FlujoComercial.ALCANCE_V1:
        raise ValidationError(
            "En ALCANCE_V1 utiliza la presentación de proveedores candidatos a Dirección."
        )
    comparativo, _ = ComparativoCompra.objects.select_for_update().get_or_create(solicitud=solicitud)
    partidas = list(solicitud.partidas.filter(estado_revision=PartidaSolicitudCompra.EstadoRevision.PROCEDE))
    limites = cantidades_autorizadas(solicitud)
    if limites is not None:
        partidas = [partida for partida in partidas if limites.get(partida.pk, Decimal("0")) > 0]
    selecciones = list(comparativo.selecciones.select_related("oferta__cotizacion", "oferta").all())
    if not partidas or {s.partida_solicitud_id for s in selecciones} != {p.pk for p in partidas}:
        raise ValidationError("Selecciona una propuesta para cada partida que procede.")
    if any(not s.oferta.seleccionable or not s.oferta.cotizacion.comparabilidad_completa for s in selecciones):
        raise ValidationError("Todas las selecciones requieren información fiscal comparable y validaciones técnicas completas.")
    for seleccion in selecciones:
        seleccion.full_clean()
        cantidad_objetivo = (
            limites[seleccion.partida_solicitud_id]
            if limites is not None else seleccion.partida_solicitud.cantidad_solicitada
        )
        if seleccion.cantidad != cantidad_objetivo:
            raise ValidationError("Cada selección debe cubrir el alcance autorizado antes de preparar el comparativo.")
    # Preparación, autorización y órdenes deben aceptar exactamente la misma
    # combinación económica. Esta función agrupa cada propuesta una sola vez y
    # rechaza subconjuntos con ajustes globales no distribuidos.
    from .autorizaciones import construir_snapshot_autorizacion
    construir_snapshot_autorizacion(comparativo)
    comparativo.estado = ComparativoCompra.Estado.PREPARADO
    comparativo.preparado_por = usuario
    comparativo.preparado_en = timezone.now()
    comparativo.save()
    registrar_evento_operativo(
        modulo="COMPRAS", accion="COMPARATIVO_COMPRA_PREPARADO",
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion="El comparativo quedó preparado para una autorización posterior.",
        entidad_tipo="compras.ComparativoCompra", entidad_id=comparativo.pk,
        entidad_etiqueta=solicitud.folio, actor=usuario,
        referencias={"solicitud_id": solicitud.pk, "comparativo_id": comparativo.pk},
        metadatos={"selecciones": len(selecciones)}, origen=EventoOperativo.Origen.WEB,
    )
    return comparativo
