"""Asignacion controlada de folios de cotizacion.

La modalidad de piloto autoriza un unico consecutivo base.  El bloqueo se
mantiene por fuera de ``transaction.atomic`` en las vistas para que MariaDB no
lo libere antes de que la transaccion haya confirmado o revertido.
"""

from contextlib import contextmanager
from functools import wraps
import threading

from django.conf import settings
from django.contrib import messages
from django.db import DatabaseError, connection
from django.shortcuts import redirect


MODO_DESHABILITADO = "DESHABILITADO"
MODO_PILOTO_UNICO = "PILOTO_UNICO"
MODO_PRUEBAS_AUTOMATICO = "PRUEBAS_AUTOMATICO"

NOMBRE_BLOQUEO = "sipres:ventas:folio-cotizacion"
_bloqueo_pruebas = threading.Lock()


class ErrorFolioCotizacion(Exception):
    """Error funcional al asignar un folio comercial."""


class FolioCotizacionNoDisponible(ErrorFolioCotizacion):
    pass


class ConfiguracionFolioCotizacionInvalida(ErrorFolioCotizacion):
    pass


def _configuracion():
    modo = str(
        getattr(settings, "COTIZACION_FOLIO_MODO", MODO_DESHABILITADO)
    ).strip().upper()

    if modo == MODO_PILOTO_UNICO:
        reservado = str(
            getattr(settings, "COTIZACION_FOLIO_PILOTO_RESERVADO", "")
        ).strip()
        if not reservado.isdigit() or int(reservado) <= 0:
            raise ConfiguracionFolioCotizacionInvalida(
                "El folio reservado del piloto no esta configurado correctamente."
            )
        return modo, int(reservado)

    if modo == MODO_PRUEBAS_AUTOMATICO and getattr(
        settings, "COTIZACION_FOLIO_PERMITIR_MODO_PRUEBAS", False
    ):
        return modo, None

    if modo != MODO_DESHABILITADO:
        raise ConfiguracionFolioCotizacionInvalida(
            "La modalidad de folios de cotizacion no es valida."
        )
    return MODO_DESHABILITADO, None


def asignar_consecutivo_nuevo(modelo_cotizacion):
    """Devuelve el unico consecutivo permitido para una cotizacion base."""
    modo, reservado = _configuracion()
    if modo == MODO_DESHABILITADO:
        raise ConfiguracionFolioCotizacionInvalida(
            "La emision de nuevos folios de cotizacion no esta habilitada."
        )
    if modo == MODO_PRUEBAS_AUTOMATICO:
        from django.db.models import Max

        actual = modelo_cotizacion.objects.aggregate(valor=Max("consecutivo"))["valor"]
        return (actual or modelo_cotizacion.CONSECUTIVO_INICIAL) + 1

    if modelo_cotizacion.objects.filter(consecutivo=reservado).exists():
        raise FolioCotizacionNoDisponible(
            "El unico folio autorizado para el piloto ya fue utilizado; "
            "no hay mas folios disponibles."
        )
    return reservado


def validar_cotizacion_nueva(instancia):
    """Impide que una creacion omita la politica central de folios."""
    modo, reservado = _configuracion()
    version = instancia.version or 1

    if modo == MODO_PRUEBAS_AUTOMATICO:
        return
    if modo == MODO_DESHABILITADO:
        raise ConfiguracionFolioCotizacionInvalida(
            "La emision de nuevos folios de cotizacion no esta habilitada."
        )
    if instancia.consecutivo != reservado:
        raise ConfiguracionFolioCotizacionInvalida(
            "El consecutivo solicitado no corresponde al folio reservado del piloto."
        )
    if version > 1 and not instancia.__class__.objects.filter(
        consecutivo=reservado, version=1
    ).exists():
        raise ConfiguracionFolioCotizacionInvalida(
            "No se puede crear una version sin la cotizacion base autorizada."
        )


@contextmanager
def bloqueo_asignacion_folio(timeout=15):
    """Serializa la asignacion entre procesos Gunicorn y conexiones MariaDB."""
    if connection.vendor != "mysql":
        adquirido = _bloqueo_pruebas.acquire(timeout=timeout)
        if not adquirido:
            raise FolioCotizacionNoDisponible(
                "No fue posible reservar el folio; intenta nuevamente."
            )
        try:
            yield
        finally:
            _bloqueo_pruebas.release()
        return

    adquirido = False
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK(%s, %s)", [NOMBRE_BLOQUEO, timeout])
            adquirido = cursor.fetchone()[0] == 1
        if not adquirido:
            raise FolioCotizacionNoDisponible(
                "No fue posible reservar el folio; intenta nuevamente."
            )
        yield
    finally:
        if adquirido:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT RELEASE_LOCK(%s)", [NOMBRE_BLOQUEO])
            except DatabaseError:
                # Cerrar la conexion garantiza que MariaDB libere su advisory
                # lock. No se enmascara una respuesta cuya transaccion ya
                # termino correctamente.
                connection.close()


def proteger_creacion_cotizacion(vista):
    """Mantiene el bloqueo hasta que el ``atomic`` interior haya terminado."""
    @wraps(vista)
    def envuelta(request, *args, **kwargs):
        if request.method != "POST":
            return vista(request, *args, **kwargs)
        try:
            with bloqueo_asignacion_folio():
                return vista(request, *args, **kwargs)
        except ErrorFolioCotizacion as error:
            messages.error(request, str(error))
            return redirect("ventas:cotizaciones")

    return envuelta
