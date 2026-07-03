from apps.sistema.models import NotificacionSistema


def crear_notificacion_sistema(
    titulo,
    mensaje,
    modulo_origen='GENERAL',
    modulo_destino=NotificacionSistema.ModuloDestino.GENERAL,
    tipo=NotificacionSistema.TipoNotificacion.INFO,
    usuario_destino=None,
    url_destino=None,
    tab_id=None,
    tab_title=None,
    tab_icon=None,
    referencia_modelo=None,
    referencia_id=None,
):
    notificacion = NotificacionSistema.objects.create(
        titulo=titulo,
        mensaje=mensaje,
        tipo=tipo,
        modulo_origen=modulo_origen,
        modulo_destino=modulo_destino,
        usuario_destino=usuario_destino,
        url_destino=url_destino,
        tab_id=tab_id,
        tab_title=tab_title,
        tab_icon=tab_icon,
        referencia_modelo=referencia_modelo,
        referencia_id=referencia_id,
    )

    return notificacion