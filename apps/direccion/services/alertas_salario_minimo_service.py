from datetime import date

from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)

from ..models import SalarioMinimoGeneral


MES_REVISION_SALARIO_MINIMO = 12
DIA_INICIO_REVISION_SALARIO_MINIMO = 26
DIA_FIN_REVISION_SALARIO_MINIMO = 31
EVENTO_SALARIO_MINIMO_PENDIENTE = "SALARIO_MINIMO_GENERAL_PENDIENTE"


def esta_en_ventana_revision_salario_minimo(fecha):
    return (
        fecha.month == MES_REVISION_SALARIO_MINIMO
        and DIA_INICIO_REVISION_SALARIO_MINIMO
        <= fecha.day
        <= DIA_FIN_REVISION_SALARIO_MINIMO
    )


def existe_salario_minimo_siguiente_anio(fecha):
    siguiente_anio = fecha.year + 1
    primer_dia = date(siguiente_anio, 1, 1)
    return SalarioMinimoGeneral.objects.filter(
        anio=siguiente_anio,
        activo=True,
        vigencia_inicio__lte=primer_dia,
        vigencia_fin__gte=primer_dia,
    ).exists()


def sincronizar_alerta_salario_minimo_siguiente_anio(*, hoy=None):
    """Sincroniza el recordatorio anual sin modificar información salarial."""
    fecha = hoy or timezone.localdate()
    siguiente_anio = fecha.year + 1

    if not esta_en_ventana_revision_salario_minimo(fecha):
        return {
            "revisado": False,
            "anio": siguiente_anio,
            "creada": False,
            "salario_registrado": False,
        }

    if existe_salario_minimo_siguiente_anio(fecha):
        resolver_evento_flujo(
            evento=EVENTO_SALARIO_MINIMO_PENDIENTE,
            referencia_id=siguiente_anio,
            modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        )
        return {
            "revisado": True,
            "anio": siguiente_anio,
            "creada": False,
            "salario_registrado": True,
        }

    _notificacion, creada = notificar_evento_flujo(
        evento=EVENTO_SALARIO_MINIMO_PENDIENTE,
        referencia_id=siguiente_anio,
        titulo="Actualización de salario mínimo",
        mensaje=(
            "Se aproxima el inicio de un nuevo año. Registra el salario "
            "mínimo general correspondiente al próximo ejercicio."
        ),
        modulo_origen="DIRECCION",
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        tipo=NotificacionSistema.TipoNotificacion.ADVERTENCIA,
        url_destino=reverse("direccion:salarios_contractuales"),
        tab_id="direccion-salarios-contractuales",
        tab_title="Dirección - Salario mínimo general",
        tab_icon="bi-cash-coin",
    )
    return {
        "revisado": True,
        "anio": siguiente_anio,
        "creada": creada,
        "salario_registrado": False,
    }
