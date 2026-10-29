from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo, resolver_evento_flujo
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario
from apps.core.validadores_archivos import validar_archivo_privado

from ..models import (
    ContenidoReabastecimientoPaquete,
    EntregaPaqueteAlmacen,
    EntradaInventarioPaquete,
    EvidenciaPaqueteAlmacen,
    ExistenciaAlmacen,
    HistorialPaqueteAlmacen,
    PaqueteAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
)


class ErrorPaqueteria(ValueError):
    pass


TAMANO_MAXIMO = 15 * 1024 * 1024


def validar_evidencia_paquete(archivo):
    try:
        validar_archivo_privado(archivo, requerido=True, max_bytes=TAMANO_MAXIMO)
    except ValidationError as error:
        raise ErrorPaqueteria(" ".join(error.messages)) from error


def _historial(paquete, usuario, accion, anterior, detalle=""):
    HistorialPaqueteAlmacen.objects.create(
        paquete=paquete, accion=accion, estado_anterior=anterior or "",
        estado_nuevo=paquete.estado, detalle=detalle, usuario=usuario,
    )


def _notificar_trabajador(paquete):
    trabajador = paquete.trabajador_destinatario
    if not trabajador or not trabajador.usuario_id:
        return
    notificar_evento_flujo(
        evento="PAQUETE_RECIBIDO_TRABAJADOR",
        referencia_id=paquete.pk,
        titulo="Paquete recibido",
        mensaje=f"Tu paquete {paquete.folio} fue recibido por Almacén y está disponible para entrega.",
        modulo_origen="ALMACEN",
        modulo_destino=NotificacionSistema.ModuloDestino.GENERAL,
        usuario_destino=trabajador.usuario,
        url_destino=f"/almacen/paqueteria/{paquete.pk}/?embed=1",
        tab_id=f"almacen-paquete-{paquete.pk}",
        tab_title=f"Paquete {paquete.folio}",
        tab_icon="bi-box-seam",
    )


def estado_operativo_paquete(paquete):
    if paquete.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
        return PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO
    if paquete.ubicacion_resguardo_id:
        return PaqueteAlmacen.Estado.EN_RESGUARDO
    return PaqueteAlmacen.Estado.RECIBIDO


@transaction.atomic
def registrar_paquete(*, form, usuario):
    for nombre in ("evidencia_caja", "evidencia_etiqueta", "evidencia_contenido"):
        validar_evidencia_paquete(form.cleaned_data[nombre])
    paquete = form.save(commit=False)
    paquete.recibido_por = usuario
    paquete.estado = estado_operativo_paquete(paquete)
    paquete.save()
    for tipo, nombre in (
        (EvidenciaPaqueteAlmacen.Tipo.CAJA, "evidencia_caja"),
        (EvidenciaPaqueteAlmacen.Tipo.ETIQUETA, "evidencia_etiqueta"),
        (EvidenciaPaqueteAlmacen.Tipo.CONTENIDO, "evidencia_contenido"),
    ):
        EvidenciaPaqueteAlmacen.objects.create(
            paquete=paquete, tipo=tipo, archivo=form.cleaned_data[nombre], cargada_por=usuario,
        )
    _historial(paquete, usuario, "RECEPCION", "", "Paquete recibido con evidencias iniciales.")
    if paquete.clasificacion == PaqueteAlmacen.Clasificacion.TRABAJADOR:
        _notificar_trabajador(paquete)
    registrar_evento_inventario(
        accion="PAQUETE_RECIBIDO", descripcion="Almacén registró la recepción de un paquete.",
        entidad_tipo="PaqueteAlmacen", entidad_id=paquete.pk,
        entidad_etiqueta=paquete.folio, actor=usuario, documento_referencia=paquete.folio,
        despues={"estado": paquete.estado}, referencias={"paquete_id": paquete.pk},
        metadatos={"tipo": paquete.clasificacion},
        clave_deduplicacion=f"almacen:paquete:recepcion:{paquete.pk}",
    )
    return paquete


@transaction.atomic
def actualizar_identificacion(*, paquete_id, form, usuario):
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    if paquete.estado in {PaqueteAlmacen.Estado.ENTREGADO, PaqueteAlmacen.Estado.INGRESADO_INVENTARIO, PaqueteAlmacen.Estado.CANCELADO}:
        raise ErrorPaqueteria("El paquete ya no puede modificarse en su estado actual.")
    anterior = paquete.estado
    actualizado = form.save(commit=False)

    if hasattr(paquete, "recepcion_compra"):
        if actualizado.clasificacion != PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
            raise ErrorPaqueteria(
                "No puedes cambiar la clasificación de un paquete vinculado a Compras."
            )
        if actualizado.almacen_receptor_id != paquete.almacen_receptor_id:
            raise ErrorPaqueteria(
                "No puedes cambiar el almacén receptor de un paquete vinculado a Compras."
            )

        from apps.compras.models import ConciliacionContenidoCompra

        tiene_conciliaciones = ConciliacionContenidoCompra.objects.filter(
            contenido__paquete=paquete
        ).exists()

        if tiene_conciliaciones:
            if (
                actualizado.ubicacion_resguardo_id != paquete.ubicacion_resguardo_id
                or actualizado.trabajador_destinatario_id != paquete.trabajador_destinatario_id
            ):
                raise ErrorPaqueteria(
                    "No puedes modificar el resguardo o destinatario "
                    "de un paquete con contenidos conciliados."
                )

    if hasattr(paquete, "recepcion_compra"):
        actualizado.estado = paquete.estado
    else:
        actualizado.estado = estado_operativo_paquete(actualizado)

    actualizado.save()
    _historial(actualizado, usuario, "IDENTIFICACION_Y_RESGUARDO", anterior, "Identificación o resguardo actualizado.")
    if actualizado.clasificacion == PaqueteAlmacen.Clasificacion.TRABAJADOR:
        _notificar_trabajador(actualizado)
    if form.changed_data:
        registrar_evento_inventario(
            accion="PAQUETE_IDENTIFICACION_ACTUALIZADA",
            descripcion="Se actualizó la identificación o resguardo de un paquete.",
            entidad_tipo="PaqueteAlmacen", entidad_id=actualizado.pk,
            entidad_etiqueta=actualizado.folio, actor=usuario,
            documento_referencia=actualizado.folio,
            antes={"estado": anterior}, despues={"estado": actualizado.estado},
            referencias={"paquete_id": actualizado.pk},
            metadatos={"tipo": actualizado.clasificacion,
                       "campos_modificados": list(form.changed_data)},
        )
    return actualizado


@transaction.atomic
def agregar_evidencia(*, paquete_id, tipo, archivo, observaciones, usuario):
    validar_evidencia_paquete(archivo)
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    evidencia = EvidenciaPaqueteAlmacen.objects.create(
        paquete=paquete, tipo=tipo, archivo=archivo,
        observaciones=(observaciones or "").strip(), cargada_por=usuario,
    )
    _historial(paquete, usuario, "EVIDENCIA_AGREGADA", paquete.estado, evidencia.get_tipo_display())
    return evidencia


@transaction.atomic
def agregar_contenido_reabastecimiento(*, paquete_id, form, usuario):
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)

    if paquete.estado in {
        PaqueteAlmacen.Estado.INGRESADO_INVENTARIO,
        PaqueteAlmacen.Estado.ENTREGADO,
        PaqueteAlmacen.Estado.CANCELADO,
    }:
        raise ErrorPaqueteria(
            "No se pueden agregar contenidos a un paquete finalizado."
        )
    if paquete.clasificacion != PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
        raise ErrorPaqueteria("El paquete no está clasificado como reabastecimiento.")
    contenido = form.save(commit=False)
    contenido.paquete = paquete
    if contenido.ubicacion_destino.almacen_id != paquete.almacen_receptor_id:
        raise ErrorPaqueteria("La ubicación destino no pertenece al almacén receptor.")
    contenido.full_clean()
    contenido.save()
    if paquete.estado != PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO:
        anterior = paquete.estado
        paquete.estado = PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO
        paquete.save(update_fields=["estado", "actualizado_en"])
        _historial(paquete, usuario, "CONTENIDO_IDENTIFICADO", anterior, str(contenido.producto))
    return contenido


@transaction.atomic
def ingresar_reabastecimiento(*, paquete_id, usuario):
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    if hasattr(paquete, "recepcion_compra"):
        from django.core.exceptions import PermissionDenied
        from apps.sistema.services.permisos_service import usuario_tiene_permiso
        from apps.compras.models import (
            ConciliacionContenidoCompra,
            DestinoSolicitudCompra,
        )

        if not usuario_tiene_permiso(usuario, "ALMACEN", "ajustar_inventario"):
            raise PermissionDenied(
                "No tienes autorización para ingresar compras al inventario."
            )

        if paquete.estado in {
            PaqueteAlmacen.Estado.CANCELADO,
            PaqueteAlmacen.Estado.ENTREGADO,
        }:
            raise ErrorPaqueteria(
                "El estado del paquete no permite ingresar inventario."
            )

        recepcion = paquete.recepcion_compra
        partidas = list(
            recepcion.partidas.select_related(
                "partida_envio__partida_orden"
            ).all()
        )

        destino_servicio_en_snapshot = any(
            destino.get("tipo") == "SERVICIO"
            for partida in partidas
            for destino in (
                partida.partida_envio.partida_orden.destino_snapshot or []
            )
            if isinstance(destino, dict)
        )
        destino_servicio_registrado = DestinoSolicitudCompra.objects.filter(
            partida_id__in=[
                partida.partida_envio.partida_orden.partida_solicitud_id
                for partida in partidas
            ],
            tipo=DestinoSolicitudCompra.Tipo.SERVICIO,
        ).exists()
        if destino_servicio_en_snapshot or destino_servicio_registrado:
            raise ErrorPaqueteria(
                "El paquete contiene material destinado a servicios. "
                "Su ingreso requiere la reserva protegida del flujo de servicios."
            )

        contenidos_compra = list(
            ContenidoReabastecimientoPaquete.objects.select_for_update()
            .filter(paquete=paquete)
        )

        if not contenidos_compra:
            raise ErrorPaqueteria(
                "El paquete no tiene contenidos identificados."
            )

        conciliaciones = list(
            ConciliacionContenidoCompra.objects.select_related(
                "contenido", "partida_recepcion"
            ).filter(contenido__paquete=paquete)
        )

        if len(conciliaciones) != len(contenidos_compra):
            raise ErrorPaqueteria(
                "Todos los contenidos deben estar conciliados con Compras."
            )

        totales = {partida.pk: Decimal("0") for partida in partidas}

        for conciliacion in conciliaciones:
            contenido = conciliacion.contenido
            partida = conciliacion.partida_recepcion

            if (
                contenido.ubicacion_destino_id
                != conciliacion.ubicacion_destino_conciliada_id
            ):
                raise ErrorPaqueteria(
                    "La ubicación destino cambió después de conciliarse."
                )

            if (
                contenido.ubicacion_destino.almacen_id
                != paquete.almacen_receptor_id
            ):
                raise ErrorPaqueteria(
                    "La ubicación destino no pertenece al almacén receptor."
                )

            if partida.recepcion_id != recepcion.pk:
                raise ErrorPaqueteria(
                    "Existe una conciliación ajena a esta recepción."
                )

            if (
                partida.partida_envio.partida_orden.producto_id
                != contenido.producto_id
                or not partida.partida_envio.partida_orden.producto_id
            ):
                raise ErrorPaqueteria(
                    "Un producto conciliado no corresponde a la compra."
                )

            if conciliacion.cantidad_conciliada != contenido.cantidad:
                raise ErrorPaqueteria(
                    "La cantidad física cambió después de conciliarse."
                )

            totales[partida.pk] += conciliacion.cantidad_conciliada

        for partida in partidas:
            if totales[partida.pk] != partida.cantidad_aceptada:
                raise ErrorPaqueteria(
                    "La cantidad conciliada no coincide con la aceptada."
                )
    if paquete.clasificacion != PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
        raise ErrorPaqueteria("El paquete no es un reabastecimiento.")
    if paquete.estado == PaqueteAlmacen.Estado.INGRESADO_INVENTARIO:
        raise ErrorPaqueteria("El paquete ya fue ingresado al inventario.")
    contenidos = list(
        ContenidoReabastecimientoPaquete.objects.select_for_update()
        .select_related("producto", "ubicacion_destino__almacen")
        .filter(paquete=paquete)
    )
    if not contenidos:
        raise ErrorPaqueteria("Identifica al menos un producto antes de ingresar el paquete.")
    if any(item.ingresado for item in contenidos):
        raise ErrorPaqueteria("El paquete contiene partidas ya ingresadas.")
    for item in contenidos:
        if item.cantidad <= Decimal("0"):
            raise ErrorPaqueteria("Todas las cantidades deben ser mayores que cero.")
        producto = ProductoAlmacen.objects.select_for_update().filter(
            pk=item.producto_id, activo=True
        ).first()
        ubicacion = UbicacionAlmacen.objects.select_for_update().select_related(
            "almacen"
        ).filter(pk=item.ubicacion_destino_id).first()
        if not producto:
            raise ErrorPaqueteria("Uno de los productos ya no está operativo.")
        if (
            not ubicacion
            or not ubicacion.es_operativa
            or not ubicacion.almacen.activo
            or ubicacion.almacen_id != paquete.almacen_receptor_id
        ):
            raise ErrorPaqueteria("Una ubicación destino no es válida para este almacén.")
        existencia = ExistenciaAlmacen.objects.select_for_update().filter(
            producto=producto, ubicacion=ubicacion
        ).first()
        if existencia and not existencia.activo:
            raise ErrorPaqueteria(
                "Una posición producto/ubicación está inactiva; reactívala antes del ingreso."
            )
        if not existencia:
            existencia = ExistenciaAlmacen.objects.create(
                producto=producto, ubicacion=ubicacion,
                cantidad_total=Decimal("0"), cantidad_reservada=Decimal("0"),
            )
        existencia.cantidad_total += item.cantidad
        existencia.oculta_en_listado = False
        existencia.restaurada_en = timezone.now()
        existencia.restaurada_por = usuario
        existencia.save(update_fields=[
            "cantidad_total", "cantidad_disponible", "oculta_en_listado",
            "restaurada_en", "restaurada_por", "actualizado_en",
        ])
        EntradaInventarioPaquete.objects.create(
            contenido=item, existencia=existencia, cantidad=item.cantidad, registrada_por=usuario,
        )
        item.ingresado = True
        item.save(update_fields=["ingresado"])
    anterior = paquete.estado
    paquete.estado = PaqueteAlmacen.Estado.INGRESADO_INVENTARIO
    paquete.save(update_fields=["estado", "actualizado_en"])
    _historial(paquete, usuario, "INGRESO_INVENTARIO", anterior, f"{len(contenidos)} partida(s) ingresadas.")
    registrar_evento_inventario(
        accion="PAQUETE_INGRESADO_INVENTARIO",
        descripcion="Se ingresó al inventario el contenido de un paquete de reabastecimiento.",
        entidad_tipo="PaqueteAlmacen", entidad_id=paquete.pk,
        entidad_etiqueta=paquete.folio, actor=usuario, documento_referencia=paquete.folio,
        antes={"estado": anterior}, despues={"estado": paquete.estado},
        referencias={"paquete_id": paquete.pk,
                     "contenido_ids": [item.pk for item in contenidos]},
        metadatos={"total_partidas": len(contenidos), "origen": "PAQUETERIA"},
        clave_deduplicacion=f"almacen:paquete:ingreso:{paquete.pk}",
    )
    return paquete


@transaction.atomic
def entregar_paquete(*, paquete_id, recibido_por_nombre, observaciones, usuario):
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    if paquete.estado == PaqueteAlmacen.Estado.ENTREGADO or hasattr(paquete, "entrega"):
        raise ErrorPaqueteria("El paquete ya fue entregado.")
    if paquete.clasificacion != PaqueteAlmacen.Clasificacion.TRABAJADOR:
        raise ErrorPaqueteria("Solo los paquetes identificados para trabajador pueden entregarse.")
    if not recibido_por_nombre.strip():
        raise ErrorPaqueteria("Indica quién recibe el paquete.")
    EntregaPaqueteAlmacen.objects.create(
        paquete=paquete, recibido_por_nombre=recibido_por_nombre.strip(),
        observaciones=(observaciones or "").strip(), entregado_por=usuario,
        fecha_entrega=timezone.now(),
    )
    anterior = paquete.estado
    paquete.estado = PaqueteAlmacen.Estado.ENTREGADO
    paquete.save(update_fields=["estado", "actualizado_en"])
    _historial(paquete, usuario, "ENTREGA", anterior, f"Recibió: {recibido_por_nombre.strip()}")
    resolver_evento_flujo(
        evento="PAQUETE_RECIBIDO_TRABAJADOR", referencia_id=paquete.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.GENERAL,
    )
    registrar_evento_inventario(
        accion="PAQUETE_ENTREGADO", descripcion="Se confirmó la entrega de un paquete.",
        entidad_tipo="PaqueteAlmacen", entidad_id=paquete.pk,
        entidad_etiqueta=paquete.folio, actor=usuario, documento_referencia=paquete.folio,
        antes={"estado": anterior}, despues={"estado": paquete.estado},
        referencias={"paquete_id": paquete.pk}, metadatos={"tipo": paquete.clasificacion},
        clave_deduplicacion=f"almacen:paquete:entrega:{paquete.pk}",
    )
    return paquete
