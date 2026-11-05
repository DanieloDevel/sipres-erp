from django.db import transaction

from apps.sistema.models import NotificacionSistema


PREFIJO_EVENTO_FLUJO = "FlujoServicio"


def clave_evento_flujo(evento):
    return f"{PREFIJO_EVENTO_FLUJO}:{evento}"


@transaction.atomic
def notificar_evento_flujo(
    *,
    evento,
    referencia_id,
    titulo,
    mensaje,
    modulo_origen,
    modulo_destino,
    tipo=NotificacionSistema.TipoNotificacion.ALERTA,
    usuario_destino=None,
    url_destino=None,
    tab_id=None,
    tab_title=None,
    tab_icon=None,
    reactivar_si_resuelta=False,
):
    """Crea una notificación de traspaso una sola vez por evento y objeto.

    Repetir una petición HTTP o un callback no reactiva una notificación ya leída.
    Los flujos cíclicos pueden solicitar reactivación cuando la tarea anterior ya
    fue resuelta y el mismo objeto vuelve legítimamente a esa etapa.
    """
    referencia_modelo = clave_evento_flujo(evento)
    notificacion, creada = NotificacionSistema.objects.get_or_create(
        modulo_destino=modulo_destino,
        referencia_modelo=referencia_modelo,
        referencia_id=referencia_id,
        defaults={
            "titulo": titulo,
            "mensaje": mensaje,
            "tipo": tipo,
            "modulo_origen": modulo_origen,
            "usuario_destino": usuario_destino,
            "url_destino": url_destino,
            "tab_id": tab_id,
            "tab_title": tab_title,
            "tab_icon": tab_icon,
        },
    )
    if creada:
        return notificacion, True

    campos = {
        "titulo": titulo,
        "mensaje": mensaje,
        "tipo": tipo,
        "modulo_origen": modulo_origen,
        "usuario_destino": usuario_destino,
        "url_destino": url_destino,
        "tab_id": tab_id,
        "tab_title": tab_title,
        "tab_icon": tab_icon,
    }
    modificados = []
    for campo, valor in campos.items():
        if getattr(notificacion, campo) != valor:
            setattr(notificacion, campo, valor)
            modificados.append(campo)

    reactivada = reactivar_si_resuelta and not notificacion.activo
    if reactivada:
        notificacion.activo = True
        notificacion.leida = False
        notificacion.fecha_leida = None
        notificacion.lecturas.all().delete()
        modificados.extend(["activo", "leida", "fecha_leida"])

    if modificados:
        notificacion.save(update_fields=[*modificados, "actualizado_en"])
    return notificacion, reactivada


def resolver_evento_flujo(*, evento, referencia_id, modulo_destino=None):
    filtros = {
        "referencia_modelo": clave_evento_flujo(evento),
        "referencia_id": referencia_id,
        "activo": True,
    }
    if modulo_destino:
        filtros["modulo_destino"] = modulo_destino
    return NotificacionSistema.objects.filter(**filtros).update(activo=False)
