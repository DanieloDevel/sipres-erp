"""Preparación fiscal versionada de partidas comerciales inmutables."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.ventas.models import ClaveSAT, Cotizacion, CotizacionDetalle, UnidadSAT

from ..models import (
    AsignacionFiscalPartida,
    ClasificacionFiscalCotizacion,
    LoteCatalogoSAT,
    RegistroCatalogoSATStaging,
)
from . import auditoria  # noqa: F401: registra contratos estrictos
from .permisos_prefacturas import (
    puede_aprobar_clasificacion_fiscal,
    puede_preparar_clasificacion_fiscal,
)


def _cotizacion_ultima_aceptada(cotizacion_id, *, bloquear=False):
    consulta = Cotizacion.objects
    if bloquear:
        consulta = consulta.select_for_update()
    cotizacion = consulta.select_related("cliente", "expediente").get(pk=cotizacion_id)
    ultima = consulta.filter(consecutivo=cotizacion.consecutivo).order_by("-version", "-pk").first()
    if not cotizacion.consecutivo or not ultima or ultima.pk != cotizacion.pk:
        raise ValidationError("Solo puede clasificarse la última versión de la cadena comercial.")
    if not cotizacion.activo or cotizacion.estado != Cotizacion.EstadoCotizacion.ACEPTADA:
        raise ValidationError("La versión debe estar activa y aceptada por el cliente.")
    return cotizacion


def obtener_clasificacion_aprobada(cotizacion):
    return (
        ClasificacionFiscalCotizacion.objects.filter(
            cotizacion=cotizacion,
            cotizacion_consecutivo=cotizacion.consecutivo,
            cotizacion_version=cotizacion.version,
            estado=ClasificacionFiscalCotizacion.Estado.APROBADA,
        )
        .prefetch_related("asignaciones__clave_sat", "asignaciones__unidad_sat")
        .first()
    )


def _validar_lote(lote_id, tipo, clave):
    lote = LoteCatalogoSAT.objects.filter(
        pk=lote_id,
        tipo=tipo,
        estado__in=(LoteCatalogoSAT.Estado.APROBADO, LoteCatalogoSAT.Estado.PROMOVIDO),
    ).first()
    hoy = timezone.localdate()
    registro_vigente = bool(lote and lote.registros.filter(
        clave=clave, valido=True
    ).filter(
        (Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=hoy)),
        (Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=hoy)),
    ).exists())
    if not registro_vigente:
        raise ValidationError(
            f"La clave {clave} no está respaldada por un lote oficial aprobado del catálogo correspondiente."
        )
    return lote


def verificar_vigencia_asignacion(asignacion):
    """Exige respaldo aprobado y vigente hoy para clave y unidad SAT."""
    if not asignacion.clave_sat.activo or not asignacion.unidad_sat.activo:
        raise ValidationError("La clave o unidad SAT ya no está activa.")
    _validar_lote(
        asignacion.lote_clave_id,
        LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV,
        asignacion.clave_sat.clave,
    )
    _validar_lote(
        asignacion.lote_unidad_id,
        LoteCatalogoSAT.Tipo.CLAVE_UNIDAD,
        asignacion.unidad_sat.clave,
    )
    return True


def asignaciones_vigentes_para_selector(asignaciones):
    """Lectura agrupada, con la misma semántica de verificar_vigencia_asignacion.

    No sustituye la revalidación transaccional. Los pares se comprueban
    exactamente (lote, clave), sin compartir resultados entre solicitudes.
    """
    asignaciones = tuple(asignaciones)
    hoy = timezone.localdate()
    resultados = {}
    for tipo, campo_lote, campo_sat in (
        (LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, 'lote_clave_id', 'clave_sat'),
        (LoteCatalogoSAT.Tipo.CLAVE_UNIDAD, 'lote_unidad_id', 'unidad_sat'),
    ):
        pares = sorted({(getattr(a, campo_lote), getattr(a, campo_sat).clave)
                        for a in asignaciones if getattr(a, campo_lote) is not None
                        and getattr(a, campo_sat).activo})
        validos = set()
        # Acotar los parámetros SQL; no cargar el catálogo completo.
        for inicio in range(0, len(pares), 400):
            bloque = pares[inicio:inicio + 400]
            lotes = {lote for lote, _ in bloque}
            claves = {clave for _, clave in bloque}
            filas = RegistroCatalogoSATStaging.objects.filter(
                lote_id__in=lotes, clave__in=claves, valido=True,
                lote__tipo=tipo,
                lote__estado__in=(LoteCatalogoSAT.Estado.APROBADO,
                                  LoteCatalogoSAT.Estado.PROMOVIDO),
            ).filter(
                Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=hoy),
                Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=hoy),
            ).order_by().values_list('lote_id', 'clave')
            validos.update(set(bloque).intersection(filas))
        resultados[tipo] = validos
    return {a.pk for a in asignaciones
            if a.clave_sat.activo and a.unidad_sat.activo
            and (a.lote_clave_id, a.clave_sat.clave) in resultados[LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV]
            and (a.lote_unidad_id, a.unidad_sat.clave) in resultados[LoteCatalogoSAT.Tipo.CLAVE_UNIDAD]}


def _auditar(accion, actor, clasificacion, *, antes=None, despues=None, detalle_id=None):
    registrar_evento_operativo(
        modulo="FINANZAS", accion=accion, resultado="EXITOSO",
        descripcion=accion.replace("_", " ").title(), actor=actor,
        entidad_tipo="finanzas.ClasificacionFiscalCotizacion",
        entidad_id=str(clasificacion.pk),
        entidad_etiqueta=f"{clasificacion.cotizacion.folio_presentacion} · v{clasificacion.cotizacion_version}",
        antes=({"estado": antes} if antes is not None else {}),
        despues=({"estado": despues} if despues is not None else {}),
        referencias={"cotizacion_id": clasificacion.cotizacion_id,
                     "cotizacion_detalle_id": detalle_id,
                     "clasificacion_id": clasificacion.pk},
    )


@transaction.atomic
def guardar_asignaciones(*, actor, cotizacion_id, asignaciones):
    if not puede_preparar_clasificacion_fiscal(actor):
        raise PermissionDenied("No cuentas con permiso para preparar clasificaciones fiscales.")
    cotizacion = _cotizacion_ultima_aceptada(cotizacion_id, bloquear=True)
    clasificacion, _ = ClasificacionFiscalCotizacion.objects.select_for_update().get_or_create(
        cotizacion=cotizacion,
        defaults={
            "cotizacion_consecutivo": cotizacion.consecutivo,
            "cotizacion_version": cotizacion.version,
            "preparada_por": actor,
        },
    )
    if clasificacion.estado == ClasificacionFiscalCotizacion.Estado.APROBADA:
        raise ValidationError("La clasificación aprobada es inmutable.")
    detalles = {
        item.pk: item for item in CotizacionDetalle.objects.select_for_update().filter(
            cotizacion=cotizacion, activo=True
        )
    }
    for detalle_id, datos in dict(asignaciones or {}).items():
        try:
            detalle = detalles[int(detalle_id)]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError("Se recibió una partida ajena a la versión comercial.") from exc
        clave = ClaveSAT.objects.filter(pk=datos.get("clave_sat_id"), activo=True).first()
        unidad = UnidadSAT.objects.filter(pk=datos.get("unidad_sat_id"), activo=True).first()
        if not clave or not unidad:
            raise ValidationError(f"La partida {detalle.partida} requiere clave y unidad SAT activas.")
        lote_clave = _validar_lote(
            datos.get("lote_clave_id"), LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, clave.clave
        )
        lote_unidad = _validar_lote(
            datos.get("lote_unidad_id"), LoteCatalogoSAT.Tipo.CLAVE_UNIDAD, unidad.clave
        )
        anterior = AsignacionFiscalPartida.objects.filter(detalle=detalle).values(
            "clave_snapshot", "unidad_snapshot", "lote_clave_id", "lote_unidad_id"
        ).first()
        asignacion, _ = AsignacionFiscalPartida.objects.update_or_create(
            detalle=detalle,
            defaults={
                "clasificacion": clasificacion,
                "clave_sat": clave,
                "unidad_sat": unidad,
                "lote_clave": lote_clave,
                "lote_unidad": lote_unidad,
                "clave_snapshot": clave.clave,
                "clave_descripcion_snapshot": clave.descripcion,
                "unidad_snapshot": unidad.clave,
                "unidad_descripcion_snapshot": unidad.descripcion,
                "asignada_por": actor,
            },
        )
        _auditar(
            "CLASIFICACION_FISCAL_PARTIDA_GUARDADA", actor, clasificacion,
            antes=anterior, despues={"clave": clave.clave, "unidad": unidad.clave,
                                      "lote_clave_id": lote_clave.pk,
                                      "lote_unidad_id": lote_unidad.pk},
            detalle_id=asignacion.detalle_id,
        )
    return clasificacion


@transaction.atomic
def aprobar_clasificacion(*, actor, cotizacion_id):
    if not puede_aprobar_clasificacion_fiscal(actor):
        raise PermissionDenied("No cuentas con permiso para aprobar clasificaciones fiscales.")
    cotizacion = _cotizacion_ultima_aceptada(cotizacion_id, bloquear=True)
    clasificacion = ClasificacionFiscalCotizacion.objects.select_for_update().filter(
        cotizacion=cotizacion
    ).first()
    if not clasificacion:
        raise ValidationError("Guarda primero la clasificación fiscal de las partidas.")
    if clasificacion.estado == ClasificacionFiscalCotizacion.Estado.APROBADA:
        return clasificacion
    detalles = set(cotizacion.detalles.filter(activo=True).values_list("pk", flat=True))
    asignaciones = list(clasificacion.asignaciones.select_related(
        "clave_sat", "unidad_sat", "lote_clave", "lote_unidad"
    ))
    if {item.detalle_id for item in asignaciones} != detalles:
        raise ValidationError("Todas las partidas activas requieren clasificación fiscal.")
    for item in asignaciones:
        verificar_vigencia_asignacion(item)
    clasificacion.estado = ClasificacionFiscalCotizacion.Estado.APROBADA
    clasificacion.aprobada_por = actor
    clasificacion.aprobada_en = timezone.now()
    clasificacion.save(update_fields=("estado", "aprobada_por", "aprobada_en", "actualizada_en"))
    _auditar("CLASIFICACION_FISCAL_COTIZACION_APROBADA", actor, clasificacion,
             despues={"estado": clasificacion.estado, "partidas": len(asignaciones)})
    return clasificacion
