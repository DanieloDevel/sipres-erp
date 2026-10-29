"""Asignacion controlada de folios de cotizacion.

En el piloto unico se utiliza un advisory lock de MariaDB. En modo conciliado
las reservas se serializan por la fila de la serie dentro de transaction.atomic.
"""

from contextlib import contextmanager
from functools import wraps
import threading

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.shortcuts import redirect
from django.utils import timezone

from apps.sistema.services.auditoria_ventas import registrar_evento_ventas
from apps.sistema.services.permisos_service import usuario_tiene_permiso


MODO_DESHABILITADO = "DESHABILITADO"
MODO_PILOTO_UNICO = "PILOTO_UNICO"
MODO_PRUEBAS_AUTOMATICO = "PRUEBAS_AUTOMATICO"
MODO_REGISTRO_CONCILIADO = "REGISTRO_CONCILIADO"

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

    if modo == MODO_REGISTRO_CONCILIADO:
        clave_serie = str(
            getattr(settings, "COTIZACION_FOLIO_SERIE_CLAVE", "")
        ).strip().upper()
        if not clave_serie:
            raise ConfiguracionFolioCotizacionInvalida(
                "La serie conciliada de folios no esta configurada."
            )
        return modo, clave_serie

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

    if modo == MODO_REGISTRO_CONCILIADO:
        raise ConfiguracionFolioCotizacionInvalida(
            "Las cotizaciones nuevas deben obtener su folio mediante el registro central."
        )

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
    if modo == MODO_REGISTRO_CONCILIADO:
        if version > 1:
            from apps.ventas.models import RegistroFolioCotizacion

            if not RegistroFolioCotizacion.objects.filter(
                consecutivo=instancia.consecutivo,
                estado=RegistroFolioCotizacion.Estado.UTILIZADO,
                cotizacion__version=1,
            ).exists():
                raise ConfiguracionFolioCotizacionInvalida(
                    "No existe un folio base utilizado para crear esta version."
                )
            return
        if not getattr(instancia, "_folio_asignado_por_servicio", False):
            raise ConfiguracionFolioCotizacionInvalida(
                "La cotizacion base debe crearse mediante el servicio central de folios."
            )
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


def _exigir_permiso(usuario, accion):
    if not usuario_tiene_permiso(usuario, "VENTAS", accion):
        raise PermissionDenied(
            "No cuentas con autorización para administrar esta operación de folios."
        )


def _serie_bloqueada(clave=None):
    from apps.ventas.models import SerieFolioCotizacion

    clave = clave or _configuracion()[1]
    try:
        serie = SerieFolioCotizacion.objects.select_for_update().get(clave=clave)
    except SerieFolioCotizacion.DoesNotExist as error:
        raise ConfiguracionFolioCotizacionInvalida(
            "La serie de folios configurada no existe."
        ) from error
    if not serie.activa or not serie.conciliada:
        raise ConfiguracionFolioCotizacionInvalida(
            "La serie de folios no esta activa y conciliada."
        )
    if serie.siguiente_consecutivo <= 0:
        raise ConfiguracionFolioCotizacionInvalida(
            "El siguiente consecutivo de la serie no es valido."
        )
    return serie


def _snapshot(registro):
    return {
        "folio": registro.folio,
        "estado": registro.estado,
        "origen": registro.origen,
        "descripcion": registro.descripcion,
        "cotizador_id": registro.cotizador_id,
        "expediente_id": registro.expediente_id,
        "cotizacion_id": registro.cotizacion_id,
        "es_historico": registro.es_historico,
    }


def _registrar_historial(registro, accion, actor, *, antes=None, observaciones=""):
    from apps.ventas.models import HistorialFolioCotizacion

    antes = antes or {}
    despues = _snapshot(registro)
    historial = HistorialFolioCotizacion.objects.create(
        registro=registro,
        accion=accion,
        actor=actor,
        estado_anterior=antes.get("estado", ""),
        estado_nuevo=registro.estado,
        antes=antes,
        despues=despues,
        observaciones=observaciones,
    )
    registrar_evento_ventas(
        accion=accion,
        descripcion=f"{accion.replace('_', ' ').title()}: {registro.folio}.",
        actor=actor,
        entidad_tipo="ventas.RegistroFolioCotizacion",
        entidad_id=registro.pk,
        entidad_etiqueta=registro.folio,
        expediente=registro.expediente,
        documento_referencia=registro.folio,
        antes=antes,
        despues=despues,
        referencias={
            "registro_folio_id": registro.pk,
            "cotizacion_id": registro.cotizacion_id,
        },
        clave_deduplicacion=f"ventas:folio:{registro.pk}:{historial.pk}:{accion}",
    )
    return historial


def _tomar_siguiente_consecutivo(serie):
    """Consume hacia delante; nunca interpreta huecos historicos como libres."""
    from apps.ventas.models import Cotizacion, RegistroFolioCotizacion

    consecutivo = serie.siguiente_consecutivo
    while (
        RegistroFolioCotizacion.objects.filter(
            serie=serie.serie,
            sucursal=serie.sucursal,
            consecutivo=consecutivo,
        ).exists()
        or Cotizacion.objects.filter(consecutivo=consecutivo).exists()
    ):
        consecutivo += 1
    serie.siguiente_consecutivo = consecutivo + 1
    serie.save(update_fields=["siguiente_consecutivo", "actualizado_en"])
    return consecutivo


@transaction.atomic
def reservar_folio_excel(*, descripcion, cotizador, usuario, observaciones=""):
    """Reserva un folio nuevo para una cotizacion elaborada fuera de SiPREs."""
    from apps.ventas.models import RegistroFolioCotizacion

    _exigir_permiso(usuario, "administrar_folios")
    modo, clave = _configuracion()
    if modo != MODO_REGISTRO_CONCILIADO:
        raise ConfiguracionFolioCotizacionInvalida(
            "La reserva central de folios no esta habilitada."
        )
    descripcion = (descripcion or "").strip()
    if not descripcion:
        raise ValidationError("Indica el nombre o descripcion de la cotizacion.")
    serie = _serie_bloqueada(clave)
    consecutivo = _tomar_siguiente_consecutivo(serie)
    try:
        registro = RegistroFolioCotizacion.objects.create(
            serie_folio=serie,
            serie=serie.serie,
            sucursal=serie.sucursal,
            consecutivo=consecutivo,
            folio=serie.formar_folio(consecutivo),
            descripcion=descripcion,
            origen=RegistroFolioCotizacion.Origen.EXCEL_MANUAL,
            estado=RegistroFolioCotizacion.Estado.RESERVADO,
            cotizador=cotizador,
            registrado_por=usuario,
            observaciones=observaciones,
        )
    except IntegrityError as error:
        raise FolioCotizacionNoDisponible(
            "El folio fue ocupado concurrentemente; intenta nuevamente."
        ) from error
    _registrar_historial(registro, "FOLIO_RESERVADO_MANUAL", usuario)
    return registro


@transaction.atomic
def asignar_folio_cotizacion(cotizacion, *, usuario, accion_permiso="crear"):
    """Asigna, crea y marca utilizado un folio base de SiPREs atomicamente."""
    from apps.ventas.models import RegistroFolioCotizacion

    if accion_permiso not in {"crear", "editar"}:
        raise ValueError("La accion de permiso para asignar el folio no es valida.")
    _exigir_permiso(usuario, accion_permiso)
    if cotizacion.pk or (cotizacion.version or 1) != 1:
        raise ValidationError("La asignacion central solo admite cotizaciones base nuevas.")
    modo, clave = _configuracion()
    if modo != MODO_REGISTRO_CONCILIADO:
        cotizacion.save()
        return cotizacion
    serie = _serie_bloqueada(clave)
    consecutivo = _tomar_siguiente_consecutivo(serie)
    registro = RegistroFolioCotizacion.objects.create(
        serie_folio=serie,
        serie=serie.serie,
        sucursal=serie.sucursal,
        consecutivo=consecutivo,
        folio=serie.formar_folio(consecutivo),
        descripcion=(cotizacion.asunto or "").strip() or "Cotizacion SiPREs",
        origen=RegistroFolioCotizacion.Origen.SIPRES,
        estado=RegistroFolioCotizacion.Estado.RESERVADO,
        cotizador=getattr(cotizacion.expediente, "cotizador_responsable", None),
        registrado_por=usuario,
        expediente=cotizacion.expediente,
    )
    cotizacion.consecutivo = consecutivo
    cotizacion._folio_asignado_por_servicio = True
    cotizacion.save()
    registro.cotizacion = cotizacion
    registro.estado = RegistroFolioCotizacion.Estado.UTILIZADO
    registro.utilizado_en = timezone.now()
    registro.save(
        update_fields=["cotizacion", "estado", "utilizado_en", "actualizado_en"]
    )
    _registrar_historial(registro, "FOLIO_ASIGNADO_SIPRES", usuario)
    return cotizacion


@transaction.atomic
def registrar_folio_historico(
    *, serie_clave, consecutivo, descripcion, origen, estado, usuario,
    cotizador=None, expediente=None, cotizacion=None, observaciones="",
):
    """Registra un folio conciliado sin mover automaticamente la secuencia."""
    from apps.ventas.models import RegistroFolioCotizacion, SerieFolioCotizacion

    _exigir_permiso(usuario, "administrar_folios")
    try:
        serie = SerieFolioCotizacion.objects.select_for_update().get(clave=serie_clave)
    except SerieFolioCotizacion.DoesNotExist as error:
        raise ConfiguracionFolioCotizacionInvalida("La serie indicada no existe.") from error
    if int(consecutivo) <= 0:
        raise ValidationError("El consecutivo historico debe ser positivo.")
    registro, creado = RegistroFolioCotizacion.objects.get_or_create(
        serie=serie.serie,
        sucursal=serie.sucursal,
        consecutivo=consecutivo,
        defaults={
            "serie_folio": serie,
            "folio": serie.formar_folio(consecutivo),
            "descripcion": descripcion,
            "origen": origen,
            "estado": estado,
            "es_historico": True,
            "cotizador": cotizador,
            "registrado_por": usuario,
            "expediente": expediente,
            "cotizacion": cotizacion,
            "utilizado_en": timezone.now()
            if estado == RegistroFolioCotizacion.Estado.UTILIZADO else None,
            "cancelado_en": timezone.now()
            if estado == RegistroFolioCotizacion.Estado.CANCELADO else None,
            "observaciones": observaciones,
        },
    )
    esperado = {
        "folio": serie.formar_folio(consecutivo),
        "origen": origen,
        "estado": estado,
        "descripcion": descripcion,
        "cotizador_id": getattr(cotizador, "pk", None),
        "expediente_id": getattr(expediente, "pk", None),
        "cotizacion_id": getattr(cotizacion, "pk", None),
        "es_historico": True,
    }
    if not creado and any(getattr(registro, campo) != valor for campo, valor in esperado.items()):
        raise ValidationError(
            f"El folio historico {registro.folio} ya existe con informacion diferente."
        )
    if creado:
        _registrar_historial(registro, "FOLIO_HISTORICO_REGISTRADO", usuario)
    return registro, creado


@transaction.atomic
def marcar_reserva_utilizada(registro_id, *, usuario, cotizacion=None, expediente=None):
    from apps.ventas.models import RegistroFolioCotizacion

    _exigir_permiso(usuario, "administrar_folios")
    registro = RegistroFolioCotizacion.objects.select_for_update().get(pk=registro_id)
    if registro.estado == RegistroFolioCotizacion.Estado.UTILIZADO:
        return registro
    if registro.estado != RegistroFolioCotizacion.Estado.RESERVADO:
        raise ValidationError("Solo una reserva vigente puede marcarse como utilizada.")
    if cotizacion is not None and (
        (cotizacion.version or 1) != 1
        or cotizacion.consecutivo != registro.consecutivo
        or cotizacion.folio != registro.folio
    ):
        raise ValidationError(
            "La cotizacion no corresponde al folio base reservado."
        )
    antes = _snapshot(registro)
    registro.estado = RegistroFolioCotizacion.Estado.UTILIZADO
    registro.utilizado_en = timezone.now()
    registro.cotizacion = cotizacion or registro.cotizacion
    registro.expediente = expediente or registro.expediente
    registro.save(update_fields=[
        "estado", "utilizado_en", "cotizacion", "expediente", "actualizado_en"
    ])
    _registrar_historial(registro, "FOLIO_MARCADO_UTILIZADO", usuario, antes=antes)
    return registro


@transaction.atomic
def corregir_metadatos_folio_excel(
    registro_id, *, usuario, descripcion, cotizador, observaciones=""
):
    """Corrige metadatos sin alterar identidad, origen ni numero de folio."""
    from apps.ventas.models import RegistroFolioCotizacion
    from apps.ventas.services.responsables import obtener_cotizadores_ventas

    _exigir_permiso(usuario, "administrar_folios")
    descripcion = (descripcion or "").strip()
    observaciones = (observaciones or "").strip()
    if not descripcion or len(descripcion) > 250 or len(observaciones) > 1500:
        raise ValidationError("Los datos de la correccion no son validos.")
    if not cotizador or not obtener_cotizadores_ventas().filter(pk=cotizador.pk).exists():
        raise ValidationError("El cotizador seleccionado no esta autorizado o vigente.")

    registro = RegistroFolioCotizacion.objects.select_for_update().get(pk=registro_id)
    if registro.origen != RegistroFolioCotizacion.Origen.EXCEL_MANUAL:
        raise ValidationError("Solo se pueden corregir los datos de folios Excel.")
    if registro.estado == RegistroFolioCotizacion.Estado.CANCELADO:
        raise ValidationError("No se pueden editar folios cancelados.")
    if (
        registro.descripcion == descripcion
        and registro.cotizador_id == cotizador.pk
        and registro.observaciones == observaciones
    ):
        return registro

    antes = _snapshot(registro)
    registro.descripcion = descripcion
    registro.cotizador = cotizador
    registro.observaciones = observaciones
    registro.save(update_fields=[
        "descripcion", "cotizador", "observaciones", "actualizado_en"
    ])
    _registrar_historial(
        registro, "FOLIO_DATOS_CORREGIDOS", usuario, antes=antes,
        observaciones="Correccion administrativa de datos del folio.",
    )
    return registro


@transaction.atomic
def cancelar_folio(registro_id, *, usuario, observaciones):
    from apps.ventas.models import RegistroFolioCotizacion

    _exigir_permiso(usuario, "administrar_folios")
    registro = RegistroFolioCotizacion.objects.select_for_update().get(pk=registro_id)
    if registro.estado == RegistroFolioCotizacion.Estado.CANCELADO:
        return registro
    if registro.origen != RegistroFolioCotizacion.Origen.EXCEL_MANUAL:
        raise ValidationError("Este flujo solo permite cancelar reservas de Excel.")
    if registro.estado != RegistroFolioCotizacion.Estado.RESERVADO:
        raise ValidationError("No se puede cancelar un folio que ya fue utilizado.")
    if not (observaciones or "").strip():
        raise ValidationError("Indica el motivo de cancelacion.")
    antes = _snapshot(registro)
    registro.estado = RegistroFolioCotizacion.Estado.CANCELADO
    registro.cancelado_en = timezone.now()
    registro.observaciones = (observaciones or "").strip()
    registro.save(update_fields=["estado", "cancelado_en", "observaciones", "actualizado_en"])
    _registrar_historial(
        registro, "FOLIO_CANCELADO", usuario, antes=antes,
        observaciones=registro.observaciones,
    )
    return registro


def consultar_disponibilidad():
    """Consulta sin reservar; el valor mostrado nunca sustituye el bloqueo al guardar."""
    from apps.ventas.models import SerieFolioCotizacion

    modo, clave = _configuracion()
    if modo != MODO_REGISTRO_CONCILIADO:
        return {"disponible": False, "modo": modo, "motivo": "Modo no conciliado."}
    serie = SerieFolioCotizacion.objects.filter(clave=clave).first()
    if not serie or not serie.activa or not serie.conciliada:
        return {"disponible": False, "modo": modo, "motivo": "Serie no habilitada."}
    return {
        "disponible": True,
        "modo": modo,
        "serie": serie.clave,
        "siguiente_estimado": serie.formar_folio(serie.siguiente_consecutivo),
    }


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
