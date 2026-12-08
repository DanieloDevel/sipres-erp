from decimal import Decimal

from apps.almacen.models import AlmacenFisico, ExistenciaAlmacen


ESTADO_SUFICIENTE = "SUFICIENTE"
ESTADO_PARCIAL = "PARCIAL"
ESTADO_SIN_EXISTENCIA = "SIN_EXISTENCIA"
ESTADO_NO_DISPONIBLE = "NO_DISPONIBLE"


def consultar_disponibilidad_producto(producto, cantidad_requerida):
    """Devuelve una fotografía de existencias sin reservar ni modificar inventario."""
    cantidad_requerida = Decimal(cantidad_requerida or "0.00")

    if not producto.activo or (producto.es_longitudinal and not producto.control_longitudinal):
        return {
            "producto": producto,
            "cantidad_requerida": cantidad_requerida,
            "stock_total": Decimal("0.00"),
            "stock_reservado": Decimal("0.00"),
            "stock_disponible": Decimal("0.00"),
            "estado": ESTADO_NO_DISPONIBLE,
            "estado_etiqueta": "No disponible",
            "mensaje": ("Producto longitudinal pendiente de regularización física." if producto.activo else "El producto de Almacén no está operativo."),
            "existencias": [],
        }

    existencias_qs = (
        ExistenciaAlmacen.objects.select_related("ubicacion__almacen")
        .filter(
            producto=producto,
            activo=True,
            ubicacion__activo=True,
            ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
        )
        .order_by(
            "ubicacion__almacen__empresa",
            "ubicacion__almacen__nombre",
            "ubicacion__rack",
            "ubicacion__espacio",
            "ubicacion__nivel",
            "ubicacion__nombre",
        )
    )

    existencias = []
    for existencia in existencias_qs:
        ubicacion = existencia.ubicacion
        almacen = ubicacion.almacen
        existencias.append(
            {
                "existencia_id": existencia.pk,
                "cantidad_total": existencia.cantidad_total,
                "cantidad_reservada": existencia.cantidad_reservada,
                "cantidad_disponible": existencia.cantidad_disponible,
                "almacen": {
                    "id": almacen.pk,
                    "empresa": almacen.empresa,
                    "nombre": almacen.nombre,
                },
                "ubicacion": {
                    "id": ubicacion.pk,
                    "nombre": ubicacion.nombre,
                    "etiqueta": ubicacion.etiqueta_completa,
                    "rack": ubicacion.rack or "",
                    "espacio": ubicacion.espacio,
                    "nivel": ubicacion.nivel,
                },
            }
        )

    # Se reutilizan los agregados del modelo para mantener las mismas reglas
    # operativas que el resto de Almacén.
    stock_total = producto.stock_total
    stock_reservado = producto.stock_reservado
    stock_disponible = producto.stock_disponible

    if stock_disponible >= cantidad_requerida:
        estado = ESTADO_SUFICIENTE
        estado_etiqueta = "Suficiente"
    elif stock_disponible > Decimal("0.00"):
        estado = ESTADO_PARCIAL
        estado_etiqueta = "Parcial"
    else:
        estado = ESTADO_SIN_EXISTENCIA
        estado_etiqueta = "Sin existencia"

    return {
        "producto": producto,
        "cantidad_requerida": cantidad_requerida,
        "stock_total": stock_total,
        "stock_reservado": stock_reservado,
        "stock_disponible": stock_disponible,
        "estado": estado,
        "estado_etiqueta": estado_etiqueta,
        "mensaje": "",
        "existencias": existencias,
    }
