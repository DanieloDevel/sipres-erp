"""Consulta explicable de cotizaciones candidatas a prefacturación vinculada."""
from dataclasses import dataclass

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Exists, OuterRef, Prefetch, Subquery

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
)
from apps.sistema.models import RolSistema
from apps.sistema.services.permisos_service import roles_efectivos_perfil
from apps.ventas.models import Cotizacion, RevisionCotizacion, RegistroFolioCotizacion
from apps.proyectos.models import AutorizacionFacturacionPostoperativa
from apps.proyectos.services.evaluacion_facturacion import (
    evaluar_preparacion_autorizacion, evaluar_preparacion_autorizacion_selector,
)

from .permisos_prefacturas import puede_crear_prefactura
from .clasificacion_fiscal import obtener_clasificacion_aprobada, asignaciones_vigentes_para_selector
from ..models import ExpedienteFacturacion
from .receptores import obtener_version_vigente, version_vigente_coincide_con_maestro


class EstadoEvaluacionCotizacion:
    NO_FACTURABLE = "NO_FACTURABLE"
    PENDIENTE_COMERCIAL = "PENDIENTE_COMERCIAL"
    PENDIENTE_OPERACION = "PENDIENTE_OPERACION"
    PENDIENTE_AUTORIZACION_FINAL = "PENDIENTE_AUTORIZACION_FINAL"
    PENDIENTE_DATOS_FISCALES = "PENDIENTE_DATOS_FISCALES"
    PENDIENTE_RECEPTOR_FISCAL = "PENDIENTE_RECEPTOR_FISCAL"
    AUTORIZADA = "AUTORIZADA"
    YA_VINCULADA = "YA_VINCULADA"


@dataclass(frozen=True)
class EvaluacionCotizacionFacturable:
    cotizacion: Cotizacion
    estado: str
    etiqueta_estado: str
    motivo: str
    puede_iniciar_vinculacion: bool = False

    @property
    def puede_seleccionarse(self):
        # Preparar no equivale a crear la prefactura fiscalmente validada.
        # El servidor seguirá exigiendo cierre de Dirección y cadena aceptada.
        return self.estado in {
            EstadoEvaluacionCotizacion.AUTORIZADA,
            EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
            EstadoEvaluacionCotizacion.PENDIENTE_RECEPTOR_FISCAL,
        }

    @property
    def requiere_clasificacion_fiscal(self):
        return self.estado == EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES

    @property
    def requiere_receptor_fiscal(self):
        return self.estado == EstadoEvaluacionCotizacion.PENDIENTE_RECEPTOR_FISCAL

    @property
    def clave_busqueda(self):
        return " ".join(
            filter(
                None,
                (
                    self.cotizacion.folio_presentacion,
                    self.cotizacion.folio,
                    self.cotizacion.cliente.nombre_comercial,
                    self.cotizacion.asunto,
                    self.cotizacion.get_estado_display(),
                    self.etiqueta_estado,
                    self.motivo,
                ),
            )
        )


def _ultima_version_por_cadena(usuario):
    """Devuelve solo la versión más reciente de cada cadena del responsable.

    La subconsulta no descarta versiones inactivas o rechazadas antes de elegir
    la última: una versión anterior aceptada nunca debe reaparecer como candidata.
    """
    ultima_pk = (
        Cotizacion.objects.filter(consecutivo=OuterRef("consecutivo"))
        .order_by("-version", "-pk")
        .values("pk")[:1]
    )
    participaciones = ParticipacionServicioAlmacen.objects.only(
        "pk", "preparacion_id", "estado", "fecha_liberacion"
    )
    vales = ValeSalidaAlmacen.objects.select_related("conclusion_visita")
    preparaciones = (
        PreparacionServicioAlmacen.objects.order_by("numero_visita", "pk")
        .prefetch_related(
            Prefetch("participaciones_personal", queryset=participaciones),
            Prefetch("vales_salida", queryset=vales),
        )
    )
    return (
        Cotizacion.objects.exclude(consecutivo__isnull=True)
        .filter(expediente__cotizador_responsable=usuario)
        .filter(pk=Subquery(ultima_pk))
        .select_related(
            "cliente", "expediente", "autorizacion_facturacion_postoperativa",
            "registro_folio__serie_folio"
        )
        .annotate(_selector_ya_vinculada=Exists(ExpedienteFacturacion.objects.filter(
            cotizacion_consecutivo=OuterRef("consecutivo"),
        )))
        .prefetch_related(
            "revisiones_autorizacion",
            Prefetch(
                "requisicion_material__preparaciones_almacen",
                queryset=preparaciones,
            )
        )
        .order_by("-actualizado_en", "-pk")
    )


def _evaluar_operacion(cotizacion, *, receptores=None, precargada=False):
    try:
        requisicion = cotizacion.requisicion_material
    except ObjectDoesNotExist:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_OPERACION,
            "Servicio sin iniciar",
            "La cotización todavía no tiene una requisición operativa asociada.",
        )

    preparaciones = list(requisicion.preparaciones_almacen.all())
    if not preparaciones:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_OPERACION,
            "Ejecución pendiente",
            "El servicio todavía no tiene visitas preparadas por Almacén.",
        )

    for preparacion in preparaciones:
        vales = list(preparacion.vales_salida.all())
        conclusiones = [
            vale.conclusion_visita
            for vale in vales
            if hasattr(vale, "conclusion_visita")
        ]
        if not conclusiones:
            return EvaluacionCotizacionFacturable(
                cotizacion,
                EstadoEvaluacionCotizacion.PENDIENTE_OPERACION,
                "Visita pendiente",
                f"La visita {preparacion.numero_visita} no tiene una conclusión registrada.",
            )

    ultima_preparacion = preparaciones[-1]
    conclusiones_ultima = [
        vale.conclusion_visita
        for vale in ultima_preparacion.vales_salida.all()
        if hasattr(vale, "conclusion_visita")
    ]
    ultima_conclusion = max(
        conclusiones_ultima,
        key=lambda item: (item.fecha_conclusion, item.pk),
    )
    if ultima_conclusion.resultado != ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_OPERACION,
            "Trabajo pendiente",
            "Proyectos registró que el servicio requiere otra visita o actividades adicionales.",
        )

    participaciones = [
        participacion
        for preparacion in preparaciones
        for participacion in preparacion.participaciones_personal.all()
    ]
    expediente_cerrado = (
        cotizacion.expediente.estado
        == cotizacion.expediente.EstadoExpediente.CERRADO
    )
    if not participaciones and not expediente_cerrado:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_OPERACION,
            "Liberación por comprobar",
            "La conclusión está registrada, pero no existe trazabilidad suficiente "
            "para confirmar la liberación de instaladores por Almacén.",
        )
    personal_pendiente = any(
        participacion.estado == ParticipacionServicioAlmacen.Estado.ASIGNADA
        for participacion in participaciones
    )
    if personal_pendiente:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_OPERACION,
            "Personal por liberar",
            "Almacén todavía conserva instaladores asignados sin liberación registrada.",
        )

    autorizacion = getattr(
        cotizacion, "autorizacion_facturacion_postoperativa", None
    )
    if autorizacion and autorizacion.autorizada_para_prefactura:
        evaluacion_postoperativa = (evaluar_preparacion_autorizacion_selector(cotizacion)
                                   if precargada else evaluar_preparacion_autorizacion(cotizacion.pk))
        if not evaluacion_postoperativa.preparada_para_revision:
            return EvaluacionCotizacionFacturable(
                cotizacion,
                EstadoEvaluacionCotizacion.PENDIENTE_OPERACION,
                "Cierre operativo cambió",
                evaluacion_postoperativa.bloqueos[0],
            )
        detalles = list(cotizacion.detalles.filter(activo=True).order_by("partida", "pk"))
        clasificacion = obtener_clasificacion_aprobada(cotizacion)
        asignaciones = {
            item.detalle_id: item
            for item in (clasificacion.asignaciones.all() if clasificacion else ())
        }
        vigentes = asignaciones_vigentes_para_selector(asignaciones.values())
        for detalle in detalles:
            asignacion = asignaciones.get(detalle.pk)
            if not asignacion:
                return EvaluacionCotizacionFacturable(
                    cotizacion,
                    EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
                    "Clasificación fiscal pendiente",
                    f"La partida {detalle.partida} requiere revisar clave y unidad SAT en el editor fiscal.",
                )
            if not asignacion.clave_sat.activo:
                return EvaluacionCotizacionFacturable(
                    cotizacion,
                    EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
                    "Clave SAT inactiva",
                    f"La clave SAT aprobada de la partida {detalle.partida} dejó de estar activa.",
                )
            if not asignacion.unidad_sat.activo:
                return EvaluacionCotizacionFacturable(
                    cotizacion,
                    EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
                    "Unidad SAT inactiva",
                    f"La unidad SAT aprobada de la partida {detalle.partida} dejó de estar activa.",
                )
            if asignacion.pk not in vigentes:
                return EvaluacionCotizacionFacturable(
                    cotizacion,
                    EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
                    "Vigencia SAT por actualizar",
                    f"La partida {detalle.partida} requiere una clasificación respaldada "
                    "por claves y unidades de catálogos oficiales vigentes.",
                )
        cliente_id = cotizacion.cliente_id
        if receptores is None:
            tiene_version = bool(obtener_version_vigente(cliente_id))
            coincide = tiene_version and version_vigente_coincide_con_maestro(cliente_id)
        else:
            if cliente_id not in receptores:
                tiene_version = bool(obtener_version_vigente(cliente_id))
                receptores[cliente_id] = (
                    tiene_version,
                    tiene_version and version_vigente_coincide_con_maestro(cliente_id),
                )
            tiene_version, coincide = receptores[cliente_id]
        if not tiene_version:
            return EvaluacionCotizacionFacturable(
                cotizacion,
                EstadoEvaluacionCotizacion.PENDIENTE_RECEPTOR_FISCAL,
                "Receptor fiscal pendiente",
                "El cliente no tiene una versión fiscal vigente; debe capturarse y versionarse antes de prefacturar.",
            )
        if not coincide:
            return EvaluacionCotizacionFacturable(
                cotizacion,
                EstadoEvaluacionCotizacion.PENDIENTE_RECEPTOR_FISCAL,
                "Receptor fiscal desactualizado",
                "Los datos actuales del receptor difieren de la última versión auditada.",
            )
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.AUTORIZADA,
            "Lista para prefactura",
            "Dirección confirmó el cierre técnico y autorizó facturar.",
            puede_iniciar_vinculacion=True,
        )
    if autorizacion and autorizacion.estado_cierre_tecnico == autorizacion.Estado.RECHAZADA:
        detalle_cierre = "Dirección no confirmó el cierre técnico; requiere revisión administrativa."
    elif not autorizacion or autorizacion.estado_cierre_tecnico != autorizacion.Estado.APROBADA:
        detalle_cierre = "La operación está lista; Dirección debe confirmar el cierre técnico final."
    elif autorizacion.estado_direccion == autorizacion.Estado.RECHAZADA:
        detalle_cierre = "Dirección rechazó la autorización para facturar."
    else:
        detalle_cierre = "Cierre técnico confirmado; falta que Dirección autorice la facturación."
    return EvaluacionCotizacionFacturable(
        cotizacion,
        EstadoEvaluacionCotizacion.PENDIENTE_AUTORIZACION_FINAL,
        "Autorización final pendiente",
        detalle_cierre,
    )


def evaluar_cotizacion_para_prefactura(cotizacion):
    """Evalúa una versión que ya fue resuelta como la última de su cadena."""
    return _evaluar_cotizacion(cotizacion)


def _evaluar_cotizacion(cotizacion, *, ya_vinculada=None, receptores=None, precargada=False):
    if ya_vinculada is None:
        ya_vinculada = bool(cotizacion.consecutivo and ExpedienteFacturacion.objects.filter(
            cotizacion_consecutivo=cotizacion.consecutivo,
        ).exists())
    if ya_vinculada:
        return EvaluacionCotizacionFacturable(
            cotizacion, EstadoEvaluacionCotizacion.YA_VINCULADA,
            "Ya vinculada",
            "Esta cadena ya tiene un expediente de prefacturación; consulta la prefactura existente.",
        )
    if not cotizacion.activo:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.NO_FACTURABLE,
            "Cadena inactiva",
            "La última versión de la cadena está inactiva.",
        )
    if cotizacion.estado in {
        Cotizacion.EstadoCotizacion.RECHAZADA,
        Cotizacion.EstadoCotizacion.CANCELADA,
    }:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.NO_FACTURABLE,
            "No facturable",
            "La última versión fue rechazada o cancelada y no puede sustituirse por una anterior.",
        )
    if cotizacion.estado != Cotizacion.EstadoCotizacion.ACEPTADA:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_COMERCIAL,
            "Aceptación pendiente",
            "La última versión todavía no ha sido aceptada por el cliente.",
        )
    revisiones = list(cotizacion.revisiones_autorizacion.all())
    if not revisiones:
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_COMERCIAL,
            "Autorización comercial sin trazabilidad",
            "La versión aceptada no conserva evidencia suficiente de las aprobaciones "
            "comerciales de Proyectos y Dirección.",
        )
    ciclo = max(item.ciclo for item in revisiones)
    etapas_aprobadas = {
        item.etapa
        for item in revisiones
        if item.ciclo == ciclo
        and item.decision == RevisionCotizacion.Decision.APROBADA
    }
    if not {
        RevisionCotizacion.Etapa.PROYECTOS,
        RevisionCotizacion.Etapa.DIRECCION,
    }.issubset(etapas_aprobadas):
        return EvaluacionCotizacionFacturable(
            cotizacion,
            EstadoEvaluacionCotizacion.PENDIENTE_COMERCIAL,
            "Autorización comercial incompleta",
            "La última versión no tiene aprobaciones vigentes de Proyectos y Dirección.",
        )
    return _evaluar_operacion(cotizacion, receptores=receptores, precargada=precargada)


def cotizaciones_para_seleccion_prefactura(usuario):
    """Lista explicable y de solo lectura para el segundo modal de Finanzas."""
    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return []
    perfil = getattr(usuario, "perfil_sistema", None)
    es_facturador_ventas = bool(
        perfil
        and perfil.activo
        and puede_crear_prefactura(usuario)
        and any(
            rol.activo and rol.area == RolSistema.AreaSistema.VENTAS
            for rol in roles_efectivos_perfil(perfil)
        )
    )
    if not es_facturador_ventas:
        return []
    cotizaciones = list(_ultima_version_por_cadena(usuario))
    # El folio de versiones posteriores pertenece a la versión inicial.
    cadenas = {c.consecutivo for c in cotizaciones if (c.version or 1) > 1}
    registros = {}
    if cadenas:
        for registro in RegistroFolioCotizacion.objects.select_related(
            "serie_folio", "cotizacion"
        ).filter(cotizacion__consecutivo__in=cadenas, cotizacion__version=1):
            # Mantener el primer resultado del orden original del modelo.
            registros.setdefault(registro.cotizacion.consecutivo, registro)
    for c in cotizaciones:
        if (c.version or 1) > 1:
            c._registro_folio_base_presentacion = registros.get(c.consecutivo)
            c._folio_base_precargado_selector = True
    receptores = {}
    return [
        _evaluar_cotizacion(c, ya_vinculada=c._selector_ya_vinculada, receptores=receptores, precargada=True)
        for c in cotizaciones
    ]
