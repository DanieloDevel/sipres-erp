from decimal import Decimal
from io import BytesIO
from uuid import uuid4
import warnings

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo, resolver_evento_flujo
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario
from apps.compras.models import OrdenCompra
from django.urls import reverse
from apps.core.validadores_archivos import validar_archivo_privado

from .recepcion_fisica import (
    clasificacion_pedido_esperado,
    contexto_pedido_esperado,
    ubicacion_habitual_stock,
    obtener_almacen_receptor_paqueteria,
)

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



def normalizar_evidencia_paquete(archivo):
    """Decodificar por contenido, quitar metadatos y guardar PNG real.

    No cambia el validador compartido con Entregas Internas. Límite de
    entrada/salida y de píxeles para evitar imágenes desproporcionadas.
    """
    if not archivo or not 0 < getattr(archivo, 'size', 0) <= TAMANO_MAXIMO:
        raise ErrorPaqueteria('Selecciona una fotografía válida de hasta 15 MB.')
    formatos = {'JPEG', 'PNG', 'WEBP', 'BMP', 'TIFF', 'GIF', 'AVIF', 'HEIF', 'HEIC', 'JPEG2000', 'MPO'}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            archivo.seek(0)
            with Image.open(archivo) as imagen:
                if imagen.format not in formatos or imagen.width * imagen.height > 40_000_000:
                    raise ErrorPaqueteria('Formato fotográfico no compatible o imagen superior a 40 megapíxeles.')
                imagen.verify()
            archivo.seek(0)
            with Image.open(archivo) as imagen:
                imagen.load()
                orientada = ImageOps.exif_transpose(imagen)
                modo = 'RGBA' if 'A' in orientada.getbands() or 'transparency' in orientada.info else 'RGB'
                convertida = orientada.convert(modo)
                # Copia sin EXIF, GPS, perfiles ni otros metadatos de origen.
                foto = Image.new(modo, convertida.size)
                foto.paste(convertida)
                foto.thumbnail((4096, 4096), Image.Resampling.LANCZOS)
                while True:
                    salida = BytesIO()
                    foto.save(salida, format='PNG')
                    if salida.tell() <= TAMANO_MAXIMO:
                        return SimpleUploadedFile(f'{uuid4().hex}.png', salida.getvalue(), content_type='image/png')
                    if max(foto.size) <= 640:
                        raise ErrorPaqueteria('No se pudo ajustar la fotografía al límite de almacenamiento.')
                    foto.thumbnail(tuple(max(1, int(d * .8)) for d in foto.size), Image.Resampling.LANCZOS)
    except ErrorPaqueteria:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ErrorPaqueteria('No se pudo leer la fotografía. Usa una imagen fotográfica válida compatible con el servidor.') from exc
    finally:
        archivo.seek(0)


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
    evidencias = {
        nombre: normalizar_evidencia_paquete(form.cleaned_data[nombre])
        for nombre in ("evidencia_caja", "evidencia_etiqueta", "evidencia_contenido")
    }
    paquete = form.save(commit=False)
    receptor = obtener_almacen_receptor_paqueteria()
    if receptor is None:
        raise ErrorPaqueteria("No está disponible GDS – Almacén Principal para recibir paquetería.")
    paquete.almacen_receptor = receptor
    if paquete.ubicacion_resguardo_id and paquete.ubicacion_resguardo.almacen_id != receptor.pk:
        raise ErrorPaqueteria("La ubicación de resguardo no pertenece al almacén de recepción.")
    if paquete.orden_compra_esperada_id:
        orden = (OrdenCompra.objects.select_for_update()
                 .select_related("confirmacion_proveedor", "proveedor")
                 .get(pk=paquete.orden_compra_esperada_id))
        if orden.estado == OrdenCompra.Estado.CANCELADA or not getattr(orden, "confirmacion_proveedor", None) or not orden.confirmacion_proveedor.pedido_confirmado:
            raise ErrorPaqueteria("La orden ya no está confirmada y no puede identificarse como entrega esperada.")
        if paquete.clasificacion != clasificacion_pedido_esperado(orden):
            raise ErrorPaqueteria("La clasificación del paquete no coincide con los destinos de la orden de Compras.")
        paquete.trabajador_destinatario = contexto_pedido_esperado(orden)["destinatario"]
        paquete.descripcion_contenido = ", ".join(
            f"{p.cantidad:g} {p.unidad} · {p.descripcion}" for p in orden.partidas.all()
        )
        if paquete.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
            paquete.ubicacion_resguardo = None
    paquete.recibido_por = usuario
    paquete.estado = estado_operativo_paquete(paquete)
    paquete.save()
    for tipo, nombre in (
        (EvidenciaPaqueteAlmacen.Tipo.CAJA, "evidencia_caja"),
        (EvidenciaPaqueteAlmacen.Tipo.ETIQUETA, "evidencia_etiqueta"),
        (EvidenciaPaqueteAlmacen.Tipo.CONTENIDO, "evidencia_contenido"),
    ):
        EvidenciaPaqueteAlmacen.objects.create(
            paquete=paquete, tipo=tipo, archivo=evidencias[nombre], cargada_por=usuario,
        )
    _historial(paquete, usuario, "RECEPCION", "", "Paquete recibido con evidencias iniciales.")
    if paquete.clasificacion == PaqueteAlmacen.Clasificacion.TRABAJADOR:
        _notificar_trabajador(paquete)
    if paquete.orden_compra_esperada_id:
        from apps.compras.services.recepciones import envios_aplicables
        falta_envio = not envios_aplicables(orden.pk).exists()
        notificar_evento_flujo(
            evento="PAQUETE_ESPERADO_RECIBIDO_ALMACEN",
            referencia_id=paquete.pk,
            titulo=f"Paquete recibido en Almacén · {orden.folio}",
            mensaje=(
                f"Almacén registró el paquete {paquete.folio} correspondiente al pedido "
                f"{orden.folio} de {orden.proveedor.nombre}. La llegada física está documentada, "
                "pero falta cuantificar/validar el contenido. No se ha ingresado inventario."
                + (" No hay un envío aplicable con saldo físico: Compras debe revisar el seguimiento antes de vincular la recepción." if falta_envio else "")
            ),
            modulo_origen="ALMACEN",
            modulo_destino=NotificacionSistema.ModuloDestino.COMPRAS,
            url_destino=reverse("compras:orden_detalle", args=[orden.pk]) + "?embed=1",
            tab_id=f"compras-orden-{orden.pk}",
            tab_title=f"Orden {orden.folio}",
            tab_icon="bi-box-seam",
        )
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

    if paquete.orden_compra_esperada_id:
        if actualizado.clasificacion != paquete.clasificacion:
            raise ErrorPaqueteria("No puedes reclasificar una entrega esperada de Compras.")
        if actualizado.almacen_receptor_id != paquete.almacen_receptor_id:
            raise ErrorPaqueteria("No puedes cambiar el almacén de esta entrega esperada.")
        if actualizado.trabajador_destinatario_id != paquete.trabajador_destinatario_id:
            raise ErrorPaqueteria("El destinatario de la orden no se modifica desde Paquetería.")
        if actualizado.descripcion_contenido != paquete.descripcion_contenido:
            raise ErrorPaqueteria("El contenido esperado proviene de la orden de Compras.")
    if hasattr(paquete, "recepcion_compra"):
        if actualizado.clasificacion != paquete.clasificacion:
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
    archivo = normalizar_evidencia_paquete(archivo)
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
    if paquete.clasificacion not in {
        PaqueteAlmacen.Clasificacion.REABASTECIMIENTO,
        PaqueteAlmacen.Clasificacion.SERVICIO,
        PaqueteAlmacen.Clasificacion.MIXTO,
    }:
        raise ErrorPaqueteria("El paquete no tiene material de Compras identificable para conciliación.")
    contenido = form.save(commit=False)
    contenido.paquete = paquete
    if contenido.ubicacion_destino.almacen_id != paquete.almacen_receptor_id:
        raise ErrorPaqueteria("La ubicación destino no pertenece al almacén receptor.")
    contenido.full_clean()
    contenido.save()
    # Identificar contenido para un SERVICIO permite la conciliación con
    # Compras, pero NO implica que quede pendiente de ingreso a existencias.
    if (paquete.clasificacion != PaqueteAlmacen.Clasificacion.SERVICIO
            and paquete.estado != PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO):
        anterior = paquete.estado
        paquete.estado = PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO
        paquete.save(update_fields=["estado", "actualizado_en"])
        _historial(paquete, usuario, "CONTENIDO_IDENTIFICADO", anterior, str(contenido.producto))
    return contenido


@transaction.atomic
def ingresar_reabastecimiento(*, paquete_id, usuario):
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    # Una orden esperada nunca debe usar la ruta libre de entrada. Primero
    # hay que conciliar cantidades y destinos; luego ingreso protegido.
    if paquete.orden_compra_esperada_id and not hasattr(paquete, "recepcion_compra"):
        raise ErrorPaqueteria("Vincula y cuantifica la recepción de Compras antes de ingresar inventario.")
    if hasattr(paquete, "recepcion_compra"):
        from .ingresos_compras import (
            ErrorIngresoCompraProtegido,
            ingresar_compra_protegida,
        )

        try:
            return ingresar_compra_protegida(paquete_id=paquete.pk, usuario=usuario)
        except ErrorIngresoCompraProtegido as exc:
            raise ErrorPaqueteria(str(exc)) from exc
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
        if producto.es_longitudinal:
            raise ErrorPaqueteria(
                "El ingreso convencional no aplica a un producto longitudinal "
                "(regularizado o pendiente); registra cada unidad física."
            )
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
