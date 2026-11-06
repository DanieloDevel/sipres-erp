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
    if (
        not serie.activa
        or not serie.conciliada
        or not serie.confirmacion_administrativa
        or serie.ultimo_consecutivo_protegido is None
    ):
        raise ConfiguracionFolioCotizacionInvalida(
            "La serie de folios no esta activa, conciliada y confirmada."
        )
    if serie.siguiente_consecutivo <= serie.ultimo_consecutivo_protegido:
        raise ConfiguracionFolioCotizacionInvalida(
            "El siguiente consecutivo invade el rango historico protegido."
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
    from django.db.models import Max, Q
    from apps.ventas.models import Cotizacion, RegistroFolioCotizacion

    maximo_cotizacion = (
        Cotizacion.objects.filter(version=1).aggregate(valor=Max("consecutivo"))["valor"]
        or 0
    )
    consecutivo = max(
        serie.siguiente_consecutivo,
        (serie.ultimo_consecutivo_protegido or 0) + 1,
        maximo_cotizacion + 1,
    )
    while (
        RegistroFolioCotizacion.objects.filter(
            serie=serie.serie,
            sucursal=serie.sucursal,
            consecutivo=consecutivo,
        ).exists()
        or Cotizacion.objects.filter(
            Q(consecutivo=consecutivo) | Q(folio=serie.formar_folio(consecutivo))
        ).exists()
    ):
        consecutivo += 1
    serie.siguiente_consecutivo = consecutivo + 1
    serie.save(update_fields=["siguiente_consecutivo", "actualizado_en"])
    return consecutivo


def diagnosticar_conciliacion_serie(serie, ultimo_consecutivo_protegido=None):
    """Analiza el corte propuesto sin escribir ni inferir folios históricos."""
    from django.db.models import Max
    from apps.ventas.models import Cotizacion, RegistroFolioCotizacion

    corte = (
        ultimo_consecutivo_protegido
        if ultimo_consecutivo_protegido is not None
        else serie.ultimo_consecutivo_protegido
    )
    conflictos = []
    try:
        corte = int(corte)
    except (TypeError, ValueError):
        corte = 0
    if corte <= 0:
        conflictos.append({
            "codigo": "CORTE_INVALIDO",
            "detalle": "El último consecutivo protegido debe ser mayor que cero.",
        })

    anterior = serie.ultimo_consecutivo_protegido or 0
    if anterior and corte < anterior:
        conflictos.append({
            "codigo": "CORTE_NO_REDUCIBLE",
            "detalle": f"El corte vigente {anterior} no puede reducirse a {corte}.",
        })

    registros = (
        RegistroFolioCotizacion.objects.filter(serie_folio=serie)
        if serie.pk else RegistroFolioCotizacion.objects.none()
    )
    inconsistentes = [
        item.pk for item in registros.only(
            "pk", "serie", "sucursal", "consecutivo", "folio", "serie_folio"
        )
        if (
            item.serie != serie.serie
            or item.sucursal != serie.sucursal
            or item.folio != serie.formar_folio(item.consecutivo)
        )
    ]
    if inconsistentes:
        conflictos.append({
            "codigo": "REGISTROS_INCONSISTENTES",
            "detalle": "Existen registros cuya identidad no corresponde a la serie.",
            "ids": inconsistentes,
        })

    if corte > 0:
        asignaciones_en_corte = list(
            registros.filter(
                consecutivo__lte=corte,
                es_historico=False,
            ).values_list("pk", "folio")
        )
        if asignaciones_en_corte:
            conflictos.append({
                "codigo": "ASIGNACIONES_EN_RANGO_PROTEGIDO",
                "detalle": "Hay reservas o asignaciones operativas dentro del corte propuesto.",
                "registros": asignaciones_en_corte,
            })

        if anterior and corte > anterior:
            nuevas_asignaciones = list(
                registros.filter(
                    consecutivo__gt=anterior,
                    consecutivo__lte=corte,
                    es_historico=False,
                ).values_list("pk", "folio")
            )
            cotizaciones_nuevas = list(
                Cotizacion.objects.filter(
                    version=1,
                    consecutivo__gt=anterior,
                    consecutivo__lte=corte,
                ).values_list("pk", "folio")
            )
            if nuevas_asignaciones or cotizaciones_nuevas:
                conflictos.append({
                    "codigo": "AMPLIACION_OCUPADA",
                    "detalle": "La ampliación cubriría folios asignados después del corte vigente.",
                    "registros": nuevas_asignaciones,
                    "cotizaciones": cotizaciones_nuevas,
                })

    max_registro = registros.aggregate(valor=Max("consecutivo"))["valor"] or 0
    max_cotizacion = (
        Cotizacion.objects.filter(version=1).aggregate(valor=Max("consecutivo"))["valor"]
        or 0
    )
    siguiente = max(serie.siguiente_consecutivo, corte + 1, max_registro + 1, max_cotizacion + 1)
    return {
        "serie_id": serie.pk,
        "serie": serie.clave,
        "corte_actual": serie.ultimo_consecutivo_protegido,
        "corte_propuesto": corte or None,
        "siguiente_propuesto": siguiente,
        "siguiente_folio_propuesto": serie.formar_folio(siguiente),
        "historicos_conocidos": registros.filter(
            es_historico=True,
            consecutivo__lte=corte,
        ).count() if corte > 0 else 0,
        "cotizaciones_conocidas_en_rango": Cotizacion.objects.filter(
            version=1,
            consecutivo__lte=corte,
        ).count() if corte > 0 else 0,
        "conflictos": conflictos,
        "bloquea_confirmacion": bool(conflictos),
    }


@transaction.atomic
def confirmar_conciliacion_serie(
    *, usuario, ultimo_consecutivo_protegido, observaciones, confirmacion,
    serie_id=None, clave="", serie_codigo="", sucursal="", prefijo="",
    ancho_numerico=5,
):
    """Crea o confirma una serie sin fabricar registros para el rango protegido."""
    from django.db.models import Q
    from apps.ventas.models import SerieFolioCotizacion

    _exigir_permiso(usuario, "administrar_folios")
    if confirmacion is not True:
        raise ValidationError("Confirma expresamente la conciliación administrativa.")
    observaciones = (observaciones or "").strip()
    if not observaciones:
        raise ValidationError("Documenta la fuente y alcance de la conciliación.")
    try:
        corte = int(ultimo_consecutivo_protegido)
        ancho = int(ancho_numerico)
    except (TypeError, ValueError) as error:
        raise ValidationError("El corte y el ancho numérico deben ser válidos.") from error
    if corte <= 0 or ancho <= 0:
        raise ValidationError("El corte y el ancho numérico deben ser mayores que cero.")

    if serie_id:
        serie = SerieFolioCotizacion.objects.select_for_update().get(pk=serie_id)
        identidad = (
            (clave or serie.clave).strip().upper(),
            (serie_codigo or serie.serie).strip().upper(),
            (sucursal or serie.sucursal).strip().upper(),
            (prefijo or serie.prefijo).strip(),
            ancho,
        )
        vigente = (serie.clave, serie.serie, serie.sucursal, serie.prefijo, serie.ancho_numerico)
        if identidad != vigente:
            raise ValidationError("La identidad de una serie existente no puede modificarse.")
    else:
        clave = (clave or "").strip().upper()
        serie_codigo = (serie_codigo or "").strip().upper()
        sucursal = (sucursal or "").strip().upper()
        prefijo = (prefijo or "").strip()
        if not all((clave, serie_codigo, sucursal, prefijo)):
            raise ValidationError("Completa la identidad de la nueva serie.")
        if SerieFolioCotizacion.objects.filter(
            Q(clave=clave) | Q(serie=serie_codigo, sucursal=sucursal)
        ).exists():
            raise ValidationError("La clave o la combinación serie/sucursal ya existe.")
        serie = SerieFolioCotizacion.objects.create(
            clave=clave,
            serie=serie_codigo,
            sucursal=sucursal,
            prefijo=prefijo,
            ancho_numerico=ancho,
            siguiente_consecutivo=corte + 1,
            activa=False,
            conciliada=False,
            confirmacion_administrativa=False,
        )

    diagnostico = diagnosticar_conciliacion_serie(serie, corte)
    if diagnostico["bloquea_confirmacion"]:
        detalles = "; ".join(item["detalle"] for item in diagnostico["conflictos"])
        raise ValidationError(f"La conciliación no puede confirmarse: {detalles}")

    antes = {
        "ultimo_consecutivo_protegido": serie.ultimo_consecutivo_protegido,
        "siguiente_consecutivo": serie.siguiente_consecutivo,
        "conciliada": serie.conciliada,
        "confirmacion_administrativa": serie.confirmacion_administrativa,
    }
    serie.ultimo_consecutivo_protegido = corte
    serie.siguiente_consecutivo = diagnostico["siguiente_propuesto"]
    serie.conciliada = True
    serie.confirmacion_administrativa = True
    serie.conciliada_en = timezone.now()
    serie.conciliada_por = usuario
    serie.observaciones_conciliacion = observaciones
    serie.activa = True
    serie.save(update_fields=[
        "ultimo_consecutivo_protegido", "siguiente_consecutivo", "conciliada",
        "confirmacion_administrativa", "conciliada_en", "conciliada_por",
        "observaciones_conciliacion", "activa", "actualizado_en",
    ])
    despues = {
        "ultimo_consecutivo_protegido": serie.ultimo_consecutivo_protegido,
        "siguiente_consecutivo": serie.siguiente_consecutivo,
        "conciliada": serie.conciliada,
        "confirmacion_administrativa": serie.confirmacion_administrativa,
    }
    registrar_evento_ventas(
        accion="FOLIO_SERIE_CONCILIADA",
        descripcion=f"Se confirmó la conciliación de la serie {serie.clave}.",
        actor=usuario,
        entidad_tipo="ventas.SerieFolioCotizacion",
        entidad_id=serie.pk,
        entidad_etiqueta=serie.clave,
        antes=antes,
        despues=despues,
        referencias={"serie_folio_id": serie.pk},
        metadatos={"observaciones": observaciones},
        clave_deduplicacion=(
            f"ventas:folio-serie-conciliada:{serie.pk}:{corte}:"
            f"{int(serie.conciliada_en.timestamp())}"
        ),
    )
    return serie, diagnostico


@transaction.atomic
def corregir_ancho_numerico_serie(
    *, usuario, serie_clave, ancho_actual, ancho_nuevo, motivo, confirmacion,
):
    """Corrige, de forma excepcional y auditada, el formato de una serie vacía.

    La operación solo se admite antes de habilitar el registro conciliado y
    cuando todavía no existe ningún folio central asociado a la serie. Los
    folios históricos de ``Cotizacion`` no se reescriben.
    """
    from django.db.models import Max, Q
    from apps.ventas.models import (
        Cotizacion, RegistroFolioCotizacion, SerieFolioCotizacion,
    )

    _exigir_permiso(usuario, "administrar_folios")
    modo, _ = _configuracion()
    if modo != MODO_DESHABILITADO:
        raise ValidationError(
            "Deshabilita el registro conciliado antes de corregir el formato de la serie."
        )

    clave = (serie_clave or "").strip().upper()
    motivo = (motivo or "").strip()
    try:
        esperado = int(ancho_actual)
        nuevo = int(ancho_nuevo)
    except (TypeError, ValueError) as error:
        raise ValidationError("Los anchos numéricos deben ser enteros válidos.") from error
    if esperado <= 0 or nuevo <= 0 or nuevo > 12:
        raise ValidationError("El ancho numérico debe estar entre 1 y 12.")
    confirmacion_esperada = f"{clave}:{esperado}->{nuevo}"
    if confirmacion != confirmacion_esperada:
        raise ValidationError(
            f"La confirmación literal requerida es {confirmacion_esperada}."
        )
    if not motivo:
        raise ValidationError("Documenta el motivo de la corrección de formato.")

    serie = SerieFolioCotizacion.objects.select_for_update().get(clave=clave)
    if not (
        serie.activa
        and serie.conciliada
        and serie.confirmacion_administrativa
        and serie.ultimo_consecutivo_protegido is not None
    ):
        raise ValidationError("La serie no está conciliada y confirmada correctamente.")
    if serie.ancho_numerico == nuevo:
        return serie, False
    if serie.ancho_numerico != esperado:
        raise ValidationError(
            f"El ancho vigente es {serie.ancho_numerico}, no {esperado}; no se modificó."
        )
    if RegistroFolioCotizacion.objects.filter(serie_folio=serie).exists():
        raise ValidationError(
            "La serie ya tiene folios centrales; su formato no puede modificarse."
        )

    antes = {
        "ancho_numerico": serie.ancho_numerico,
        "siguiente_consecutivo": serie.siguiente_consecutivo,
        "siguiente_folio": serie.formar_folio(serie.siguiente_consecutivo),
    }
    siguiente_folio = f"{serie.prefijo}{serie.siguiente_consecutivo:0{nuevo}d}"
    maximo_cotizacion = (
        Cotizacion.objects.filter(version=1).aggregate(valor=Max("consecutivo"))["valor"]
        or 0
    )
    if maximo_cotizacion >= serie.siguiente_consecutivo:
        raise ValidationError(
            "Existen cotizaciones posteriores al siguiente consecutivo configurado; "
            "reconcilia nuevamente antes de corregir el formato."
        )
    if Cotizacion.objects.filter(
        Q(consecutivo=serie.siguiente_consecutivo) | Q(folio=siguiente_folio)
    ).exists():
        raise ValidationError(
            "El siguiente consecutivo o su representación ya existe en cotizaciones; "
            "reconcilia nuevamente antes de corregir el formato."
        )

    # ``SerieFolioCotizacion.save()`` protege la identidad ya conciliada. Esta
    # excepción queda encerrada en este servicio, bajo bloqueo y sin registros
    # dependientes, y su auditoría participa en la misma transacción.
    SerieFolioCotizacion.objects.filter(
        pk=serie.pk,
        ancho_numerico=esperado,
    ).update(ancho_numerico=nuevo, actualizado_en=timezone.now())
    serie.refresh_from_db()
    despues = {
        "ancho_numerico": serie.ancho_numerico,
        "siguiente_consecutivo": serie.siguiente_consecutivo,
        "siguiente_folio": siguiente_folio,
    }
    registrar_evento_ventas(
        accion="FOLIO_SERIE_FORMATO_CORREGIDO",
        descripcion=f"Se corrigió el formato numérico de la serie {serie.clave}.",
        actor=usuario,
        entidad_tipo="ventas.SerieFolioCotizacion",
        entidad_id=serie.pk,
        entidad_etiqueta=serie.clave,
        antes=antes,
        despues=despues,
        referencias={"serie_folio_id": serie.pk},
        metadatos={"motivo": motivo},
        clave_deduplicacion=(
            f"ventas:folio-serie-formato:{serie.pk}:{esperado}:{nuevo}"
        ),
    )
    return serie, True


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
    if (
        serie.confirmacion_administrativa
        and serie.ultimo_consecutivo_protegido is not None
        and int(consecutivo) > serie.ultimo_consecutivo_protegido
    ):
        raise ValidationError(
            "Un folio histórico posterior al corte requiere ampliar y volver a "
            "confirmar la conciliación antes de registrarse."
        )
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
    if (
        not serie
        or not serie.activa
        or not serie.conciliada
        or not serie.confirmacion_administrativa
        or serie.ultimo_consecutivo_protegido is None
    ):
        return {"disponible": False, "modo": modo, "motivo": "Serie no habilitada."}
    return {
        "disponible": True,
        "modo": modo,
        "serie": serie.clave,
        "ultimo_consecutivo_protegido": serie.ultimo_consecutivo_protegido,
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
