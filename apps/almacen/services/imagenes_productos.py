from collections import defaultdict
from dataclasses import dataclass

from apps.ventas.models import ProductoCotizable


@dataclass(frozen=True)
class ReferenciaVisualMaterial:
    """Referencias visuales de una partida, sin copiar archivos multimedia."""

    imagen_principal_url: str = ""
    imagen_principal_fuente: str = ""
    imagen_cotizacion_url: str = ""
    imagen_producto_almacen_url: str = ""
    imagen_alternativa_url: str = ""

    @property
    def tiene_imagen(self):
        return bool(self.imagen_principal_url)


def _detalle_requisicion(objeto):
    """Obtiene el detalle original únicamente mediante relaciones explícitas."""
    if hasattr(objeto, "cotizacion_detalle"):
        return objeto
    validacion = getattr(objeto, "validacion_origen", None)
    if validacion is not None:
        return getattr(validacion, "detalle_requisicion", None)
    return getattr(objeto, "detalle_requisicion", None)


def _url_cotizacion(detalle):
    cotizacion_detalle = getattr(detalle, "cotizacion_detalle", None)
    return (
        cotizacion_detalle.imagen_cotizacion_url_protegida
        if cotizacion_detalle is not None
        else ""
    )


def resolver_referencia_visual_material(objeto):
    """Resuelve la imagen de una validación, partida de Compras o requisición.

    La identidad nunca se infiere por nombre: se sigue la partida exacta de la
    requisición y su detalle de cotización. Una alternativa se conserva como
    referencia separada y jamás reemplaza silenciosamente lo solicitado.
    """
    validacion = (
        objeto
        if hasattr(objeto, "producto_exacto")
        else getattr(objeto, "validacion_origen", None)
    )
    detalle = _detalle_requisicion(objeto)
    imagen_cotizacion = _url_cotizacion(detalle)

    producto = getattr(objeto, "producto", None)
    if validacion is not None:
        producto = getattr(validacion, "producto_exacto", None) or producto
    imagen_producto = (
        producto.imagen_url_protegida
        if producto is not None and getattr(producto, "imagen", None)
        else ""
    )

    alternativa = getattr(validacion, "producto_alternativo", None)
    imagen_alternativa = (
        alternativa.imagen_url_protegida
        if alternativa is not None and getattr(alternativa, "imagen", None)
        else ""
    )

    principal = imagen_producto or imagen_cotizacion
    fuente = "Producto de Almacén" if imagen_producto else (
        "Partida de cotización" if imagen_cotizacion else ""
    )
    return ReferenciaVisualMaterial(
        imagen_principal_url=principal,
        imagen_principal_fuente=fuente,
        imagen_cotizacion_url=imagen_cotizacion,
        imagen_producto_almacen_url=imagen_producto,
        imagen_alternativa_url=imagen_alternativa,
    )


def asignar_referencias_visuales(objetos):
    """Adjunta la referencia ya resuelta; no realiza consultas ni escrituras."""
    for objeto in objetos:
        objeto.referencia_visual = resolver_referencia_visual_material(objeto)
    return objetos


def asignar_imagenes_referencia_ventas(productos):
    """Adjunta una referencia visual inequívoca sin copiar archivos.

    Si varias fichas comerciales relacionadas contienen imágenes diferentes,
    no se elige una de forma arbitraria y el respaldo queda vacío.
    """
    productos = list(productos)
    productos_por_id = {producto.pk: producto for producto in productos if producto.pk}
    referencias = defaultdict(dict)

    if productos_por_id:
        vinculados = ProductoCotizable.objects.filter(
            activo=True,
            producto_almacen_relacionado_id__in=productos_por_id,
        ).exclude(imagen="").only("producto_almacen_relacionado_id", "imagen")

        for vinculado in vinculados:
            if vinculado.imagen and vinculado.imagen.name:
                referencias[vinculado.producto_almacen_relacionado_id][
                    vinculado.imagen.name
                ] = vinculado.imagen

    for producto in productos:
        imagenes_distintas = referencias.get(producto.pk, {})
        producto.imagen_referencia_ventas = (
            next(iter(imagenes_distintas.values()))
            if len(imagenes_distintas) == 1
            else None
        )

    return productos
