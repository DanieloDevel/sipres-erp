"""Traspaso explícito de ajustes solicitados por el cliente al cotizador."""
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.ventas.models import Cotizacion
from apps.ventas.services.bandeja_cotizador import es_jefatura_ventas

EVENTO_AJUSTE_CLIENTE = "COTIZACION_AJUSTE_CLIENTE_COTIZADOR"


def solicitud_ajuste_cliente(cotizacion):
    return NotificacionSistema.objects.filter(
        referencia_modelo=clave_evento_flujo(EVENTO_AJUSTE_CLIENTE),
        referencia_id=cotizacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        activo=True,
    ).select_related("usuario_destino").first()


def acciones_ajuste_cliente(usuario, cotizacion):
    """Solo presenta acciones a quien realmente puede realizarlas en el backend."""
    resultado = {
        "solicitud": None,
        "cotizador": None,
        "puede_avisar": False,
        "puede_crear": False,
    }
    if cotizacion.estado != Cotizacion.EstadoCotizacion.RECHAZADA:
        return resultado
    if cotizacion.consecutivo is not None and Cotizacion.objects.filter(
        consecutivo=cotizacion.consecutivo, activo=True, version__gt=cotizacion.version
    ).exists():
        return resultado
    expediente = cotizacion.expediente
    cotizador = expediente.cotizador_responsable if expediente else None
    aviso = solicitud_ajuste_cliente(cotizacion)
    resultado["solicitud"] = aviso
    resultado["cotizador"] = cotizador
    resultado["puede_avisar"] = bool(
        es_jefatura_ventas(usuario) and usuario_tiene_permiso(usuario, "VENTAS", "enviar")
    )
    resultado["puede_crear"] = bool(
        cotizador and cotizador.is_active and cotizador.pk == usuario.pk
        and not es_jefatura_ventas(usuario)
        and usuario_tiene_permiso(usuario, "VENTAS", "editar")
        and aviso and aviso.usuario_destino_id == usuario.pk
    )
    return resultado
