import re
import threading
from contextlib import contextmanager

from django.db import DEFAULT_DB_ALIAS, connections, transaction

from apps.almacen.models import ProductoAlmacen


PREFIJO_CODIGO_PRODUCTO = "PRD-"
ANCHO_CODIGO_PRODUCTO = 5
TIEMPO_ESPERA_BLOQUEO_SEGUNDOS = 15
_PATRON_CODIGO = re.compile(
    rf"^{re.escape(PREFIJO_CODIGO_PRODUCTO)}(\d{{{ANCHO_CODIGO_PRODUCTO}}})$"
)
_BLOQUEO_LOCAL = threading.RLock()


class ErrorAsignacionCodigoProducto(Exception):
    pass


def _siguiente_consecutivo(*, using=DEFAULT_DB_ALIAS):
    mayor = 0
    codigos = ProductoAlmacen.objects.using(using).values_list("codigo", flat=True)
    for codigo in codigos.iterator():
        coincidencia = _PATRON_CODIGO.fullmatch(codigo or "")
        if coincidencia:
            mayor = max(mayor, int(coincidencia.group(1)))
    siguiente = mayor + 1
    if siguiente >= 10 ** ANCHO_CODIGO_PRODUCTO:
        raise ErrorAsignacionCodigoProducto(
            "Se agotó el consecutivo institucional de productos."
        )
    return siguiente


def siguiente_codigo_producto(*, using=DEFAULT_DB_ALIAS):
    """Devuelve una estimación; el valor definitivo se obtiene al crear."""
    return f"{PREFIJO_CODIGO_PRODUCTO}{_siguiente_consecutivo(using=using):0{ANCHO_CODIGO_PRODUCTO}d}"


@contextmanager
def crear_producto_con_codigo_automatico(producto, *, using=DEFAULT_DB_ALIAS):
    """Guarda un producto nuevo y mantiene serializada toda la transacción llamadora.

    En MariaDB/MySQL se usa un bloqueo asesor por conexión. El bloqueo se libera
    después del commit/rollback, por lo que otro proceso no puede calcular el mismo
    consecutivo a partir de datos todavía no confirmados. En pruebas con SQLite se
    usa un bloqueo de proceso equivalente.
    """
    if producto.pk:
        raise ErrorAsignacionCodigoProducto(
            "La asignación automática solo aplica a productos nuevos."
        )

    conexion = connections[using]
    nombre_bloqueo = f"sipres:{conexion.settings_dict['NAME']}:producto-codigo"
    bloqueo_mariadb = conexion.vendor == "mysql"
    bloqueo_adquirido = False

    if bloqueo_mariadb:
        with conexion.cursor() as cursor:
            cursor.execute(
                "SELECT GET_LOCK(%s, %s)",
                [nombre_bloqueo, TIEMPO_ESPERA_BLOQUEO_SEGUNDOS],
            )
            bloqueo_adquirido = cursor.fetchone()[0] == 1
        if not bloqueo_adquirido:
            raise ErrorAsignacionCodigoProducto(
                "No fue posible reservar un código interno. Intenta nuevamente."
            )
    else:
        _BLOQUEO_LOCAL.acquire()
        bloqueo_adquirido = True

    try:
        with transaction.atomic(using=using):
            producto.codigo = siguiente_codigo_producto(using=using)
            producto.save(using=using)
            yield producto
    finally:
        if bloqueo_mariadb and bloqueo_adquirido:
            with conexion.cursor() as cursor:
                cursor.execute("SELECT RELEASE_LOCK(%s)", [nombre_bloqueo])
        elif bloqueo_adquirido:
            _BLOQUEO_LOCAL.release()
