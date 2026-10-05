from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo, resolver_evento_flujo

from ..models import (
    ContenidoReabastecimientoPaquete,
    EntregaPaqueteAlmacen,
    EntradaInventarioPaquete,
    EvidenciaPaqueteAlmacen,
    ExistenciaAlmacen,
    HistorialPaqueteAlmacen,
    PaqueteAlmacen,
)


class ErrorPaqueteria(ValueError):
    pass


TIPOS_IMAGEN = {"image/jpeg", "image/png", "image/webp"}
TAMANO_MAXIMO = 15 * 1024 * 1024


def validar_evidencia_paquete(archivo):
    if not archivo:
        raise ErrorPaqueteria("Selecciona una imagen.")
    if archivo.size > TAMANO_MAXIMO:
        raise ErrorPaqueteria("La evidencia no puede superar 15 MB.")
    if archivo.content_type not in TIPOS_IMAGEN:
        raise ErrorPaqueteria("La evidencia debe ser una imagen JPG, PNG o WEBP.")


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
    return paquete


@transaction.atomic
def actualizar_identificacion(*, paquete_id, form, usuario):
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    if paquete.estado in {PaqueteAlmacen.Estado.ENTREGADO, PaqueteAlmacen.Estado.INGRESADO_INVENTARIO, PaqueteAlmacen.Estado.CANCELADO}:
        raise ErrorPaqueteria("El paquete ya no puede modificarse en su estado actual.")
    anterior = paquete.estado
    actualizado = form.save(commit=False)
    actualizado.estado = estado_operativo_paquete(actualizado)
    actualizado.save()
    _historial(actualizado, usuario, "IDENTIFICACION_Y_RESGUARDO", anterior, "Identificación o resguardo actualizado.")
    if actualizado.clasificacion == PaqueteAlmacen.Clasificacion.TRABAJADOR:
        _notificar_trabajador(actualizado)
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
        if not item.ubicacion_destino.activo or item.ubicacion_destino.almacen_id != paquete.almacen_receptor_id:
            raise ErrorPaqueteria("Una ubicación destino no es válida para este almacén.")
        existencia, _ = ExistenciaAlmacen.objects.select_for_update().get_or_create(
            producto=item.producto, ubicacion=item.ubicacion_destino,
            defaults={"cantidad_total": Decimal("0"), "cantidad_reservada": Decimal("0")},
        )
        existencia.cantidad_total += item.cantidad
        existencia.save(update_fields=["cantidad_total", "cantidad_disponible", "actualizado_en"])
        EntradaInventarioPaquete.objects.create(
            contenido=item, existencia=existencia, cantidad=item.cantidad, registrada_por=usuario,
        )
        item.ingresado = True
        item.save(update_fields=["ingresado"])
    anterior = paquete.estado
    paquete.estado = PaqueteAlmacen.Estado.INGRESADO_INVENTARIO
    paquete.save(update_fields=["estado", "actualizado_en"])
    _historial(paquete, usuario, "INGRESO_INVENTARIO", anterior, f"{len(contenidos)} partida(s) ingresadas.")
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
    return paquete
