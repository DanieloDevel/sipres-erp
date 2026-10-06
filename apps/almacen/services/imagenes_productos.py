from collections import defaultdict

from apps.ventas.models import ProductoCotizable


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
