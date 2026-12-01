"""Editor de preparación vinculada: captura parcial sin alterar Ventas.

La aprobación técnica es exclusiva de Dirección. El guardado parcial NO crea
prefactura, CFDI ni expediente fiscal; la finalización usa el servicio
transaccional existente y verifica SAT y receptor antes de crear documento.
"""
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from apps.sistema.services.auditoria_operativa import (
    registrar_evento_operativo, registrar_politica_evento,
)
from apps.ventas.models import CatalogoClaveSAT, Cotizacion
from .unidades_prefactura import unidades_para_prefactura

from ..models import ExpedienteFacturacion, PreparacionPrefacturaVinculada
from .cotizaciones_facturables import (
    EstadoEvaluacionCotizacion, evaluar_cotizacion_para_prefactura,
)
from .permisos_prefacturas import puede_crear_prefactura
from .prefacturas import _validar_configuracion, crear_prefactura_vinculada
from .condiciones_pago import normalizar_condiciones
from .receptores import obtener_version_vigente


registrar_politica_evento(
    "PREPARACION_PREFACTURA_VINCULADA_GUARDADA",
    despues=("version_control", "partidas_capturadas", "metodo_pago", "forma_pago", "uso_cfdi"),
    referencias=("cotizacion_id", "preparacion_id"),
)

_ESTADOS_PREPARABLES = {
    EstadoEvaluacionCotizacion.AUTORIZADA,
    EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
    EstadoEvaluacionCotizacion.PENDIENTE_RECEPTOR_FISCAL,
}


def preparaciones_con_estado(queryset):
    """Estado derivado de la cadena actual; no modifica el avance histórico."""
    posteriores = Cotizacion.objects.filter(consecutivo=OuterRef("cotizacion__consecutivo")).filter(
        Q(version__gt=OuterRef("cotizacion__version")) |
        Q(version=OuterRef("cotizacion__version"), pk__gt=OuterRef("cotizacion_id"))
    )
    vinculadas = ExpedienteFacturacion.objects.filter(
        cotizacion_consecutivo=OuterRef("cotizacion__consecutivo")
    )
    return queryset.annotate(sustituida=Exists(posteriores), cadena_vinculada=Exists(vinculadas))


def motivo_preparacion_obsoleta(preparacion):
    if preparacion.sustituida:
        return "Cotización sustituida por otra versión."
    if preparacion.cadena_vinculada:
        return "La cadena ya tiene una prefactura vinculada."
    if not preparacion.cotizacion.activo or preparacion.cotizacion.estado != Cotizacion.EstadoCotizacion.ACEPTADA:
        return "La cotización ya no está activa y aceptada."
    return ""


def validar_acceso_editor(*, actor, cotizacion_id, configuracion_id, bloquear=False):
    if not puede_crear_prefactura(actor):
        raise PermissionDenied("No tienes permiso para preparar prefacturas.")
    consulta = Cotizacion.objects.select_related("cliente", "expediente")
    if bloquear:
        consulta = consulta.select_for_update()
    cotizacion = consulta.filter(pk=cotizacion_id).first()
    if not cotizacion or not cotizacion.consecutivo:
        raise ValidationError("Cotización no disponible.")
    ultima = Cotizacion.objects.filter(consecutivo=cotizacion.consecutivo).order_by(
        "-version", "-pk"
    ).first()
    if not ultima or ultima.pk != cotizacion.pk:
        raise ValidationError("La cotización fue sustituida; solo la última versión puede prepararse.")
    if not actor.is_superuser and cotizacion.expediente.cotizador_responsable_id != actor.pk:
        raise PermissionDenied("Solo el responsable comercial puede preparar esta cadena.")
    if ExpedienteFacturacion.objects.filter(cotizacion_consecutivo=cotizacion.consecutivo).exists():
        raise ValidationError("Esta cadena ya tiene prefactura vinculada. Consulta el documento existente.")
    evaluacion = evaluar_cotizacion_para_prefactura(cotizacion)
    if evaluacion.estado not in _ESTADOS_PREPARABLES:
        raise ValidationError(evaluacion.motivo)
    config = _validar_configuracion(configuracion_id, bloquear=bloquear)
    return cotizacion, config, evaluacion


def leer_preparacion(*, actor, cotizacion):
    preparacion = preparaciones_con_estado(PreparacionPrefacturaVinculada.objects.filter(
        cotizacion=cotizacion
    )).select_related("cotizacion").first()
    if preparacion and preparacion.responsable_id != actor.pk and not actor.is_superuser:
        raise PermissionDenied("Este borrador de preparación pertenece a otro responsable.")
    if preparacion and not preparacion.prefactura_final_id:
        motivo = motivo_preparacion_obsoleta(preparacion)
        if motivo:
            raise ValidationError(motivo)
    return preparacion


def normalizar_captura(detalles, datos):
    """Acepta un valor por partida inmutable; no inventa equivalencias."""
    if len(detalles) > 500:
        raise ValidationError("El editor admite un máximo de 500 partidas.")
    salida = {}
    unidades_solicitadas = set()
    claves_solicitadas = set()
    for detalle in detalles:
        clave = str(datos.get(f"clave_{detalle.pk}", "")).strip()
        unidad = str(datos.get(f"unidad_{detalle.pk}", "")).strip().upper()
        if clave and not re.fullmatch(r"[0-9]{8}", clave):
            raise ValidationError(
                f"Partida {detalle.partida}: la clave de producto SAT debe tener ocho dígitos."
            )
        if unidad and not re.fullmatch(r"[A-Z0-9]{1,20}", unidad):
            raise ValidationError(f"Partida {detalle.partida}: unidad SAT no válida.")
        if unidad:
            unidades_solicitadas.add(unidad)
        if clave:
            claves_solicitadas.add(clave)
        salida[str(detalle.pk)] = {"clave_sat": clave, "unidad_sat": unidad}

    # Los campos vacíos siguen permitidos; una unidad capturada debe ser elegible.
    unidades_en_catalogo = set(unidades_para_prefactura().filter(
        clave__in=unidades_solicitadas
    ).values_list("clave", flat=True))
    from .clave_sat_independiente import catalogo_vigente
    claves_en_catalogo = set(catalogo_vigente(vinculado=True).filter(
        clave__in=claves_solicitadas
    ).values_list("clave", flat=True))
    for detalle in detalles:
        unidad = salida[str(detalle.pk)]["unidad_sat"]
        clave = salida[str(detalle.pk)]["clave_sat"]
        if unidad and unidad not in unidades_en_catalogo:
            raise ValidationError(
                f"Partida {detalle.partida}: '{unidad}' no es elegible en el catálogo "
                "fiscal de unidades SAT. Selecciona un código vigente o déjalo vacío."
            )
        if clave and clave not in claves_en_catalogo:
            raise ValidationError(
                f"Partida {detalle.partida}: '{clave}' no está en el catálogo "
                "local de productos/servicios SAT. Verifica el número o déjalo vacío."
            )
    return salida


@transaction.atomic
def guardar_preparacion(*, actor, cotizacion_id, configuracion_id, selecciones,
                       observaciones, version_esperada, condiciones_pago=None):
    cotizacion, config, _ = validar_acceso_editor(
        actor=actor, cotizacion_id=cotizacion_id,
        configuracion_id=configuracion_id, bloquear=True,
    )
    detalles = list(cotizacion.detalles.filter(activo=True).order_by("partida", "pk"))
    if not detalles:
        raise ValidationError("Esta cotización no tiene partidas activas.")
    if not isinstance(selecciones, dict) or set(selecciones) != {str(item.pk) for item in detalles}:
        raise ValidationError("Faltan partidas en la captura o se recibió una partida ajena.")
    # Revalidar también llamadas directas al servicio, no solo POST de la vista.
    if any(not isinstance(item, dict) for item in selecciones.values()):
        raise ValidationError("Selección fiscal inválida.")
    datos = {f"{campo}_{pk}": item.get(nombre) or ""
             for pk, item in selecciones.items()
             for campo, nombre in (("clave", "clave_sat"), ("unidad", "unidad_sat"))}
    selecciones = normalizar_captura(detalles, datos)
    if len(str(observaciones or "")) > 2000:
        raise ValidationError("Las observaciones no pueden superar 2000 caracteres.")
    preparacion = PreparacionPrefacturaVinculada.objects.select_for_update().filter(
        cotizacion=cotizacion
    ).first()
    receptor = obtener_version_vigente(cotizacion.cliente_id)
    condiciones = normalizar_condiciones(
        (preparacion.condiciones_pago if preparacion else {}) if condiciones_pago is None else condiciones_pago,
        receptor.datos_snapshot() if receptor else None)
    if preparacion:
        if preparacion.cotizacion_id != cotizacion.pk or preparacion.prefactura_final_id:
            raise ValidationError("La cadena cambió de versión o ya fue prefacturada.")
        if preparacion.responsable_id != actor.pk and not actor.is_superuser:
            raise PermissionDenied("Solo el responsable puede editar este avance.")
        if str(preparacion.version_control) != str(version_esperada):
            raise ValidationError("Otra sesión actualizó el borrador. Recarga antes de guardar.")
        preparacion.version_control += 1
        preparacion.configuracion_emisor = config
        preparacion.selecciones_fiscales = selecciones
        preparacion.condiciones_pago = condiciones
        preparacion.observaciones = str(observaciones or "").strip()
        preparacion.save(update_fields=(
            "version_control", "configuracion_emisor", "selecciones_fiscales",
            "observaciones", "condiciones_pago", "actualizada_en",
        ))
    else:
        if str(version_esperada) not in {"0", ""}:
            raise ValidationError("El borrador fue creado en otra sesión. Recarga el editor.")
        preparacion = PreparacionPrefacturaVinculada.objects.create(
            cotizacion=cotizacion,
            cotizacion_consecutivo=cotizacion.consecutivo,
            configuracion_emisor=config,
            responsable=actor,
            selecciones_fiscales=selecciones, condiciones_pago=condiciones,
            observaciones=str(observaciones or "").strip(),
        )
    registrar_evento_operativo(
        modulo="FINANZAS", accion="PREPARACION_PREFACTURA_VINCULADA_GUARDADA",
        resultado="EXITOSO", descripcion="Se guardó el avance fiscal sin emitir prefactura.",
        actor=actor, entidad_tipo="finanzas.PreparacionPrefacturaVinculada",
        entidad_id=str(preparacion.pk), entidad_etiqueta=cotizacion.folio_presentacion,
        despues={"version_control": preparacion.version_control,
                 "partidas_capturadas": len(selecciones), **condiciones},
        referencias={"cotizacion_id": cotizacion.pk,
                     "preparacion_id": preparacion.pk},
    )
    return preparacion


@transaction.atomic
def finalizar_preparacion(*, actor, preparacion_id, exigir_condiciones=True):
    # Orden de bloqueos consistente: cadena > preparación > expediente.
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    referencia = PreparacionPrefacturaVinculada.objects.only(
        "cotizacion_id"
    ).get(pk=preparacion_id)
    cotizacion = Cotizacion.objects.select_for_update().get(pk=referencia.cotizacion_id)
    preparacion = PreparacionPrefacturaVinculada.objects.select_for_update().get(
        pk=preparacion_id
    )
    if not puede_crear_prefactura(actor) or (preparacion.responsable_id != actor.pk and not actor.is_superuser):
        raise PermissionDenied("Solo el responsable puede completar este avance.")
    if preparacion.prefactura_final_id:
        return preparacion.prefactura_final
    validar_acceso_editor(
        actor=actor, cotizacion_id=cotizacion.pk,
        configuracion_id=preparacion.configuracion_emisor_id, bloquear=False,
    )
    receptor = obtener_version_vigente(cotizacion.cliente_id)
    condiciones = normalizar_condiciones(preparacion.condiciones_pago, receptor.datos_snapshot() if receptor else None, completas=exigir_condiciones)
    resultado = crear_prefactura_vinculada(
        actor=actor, cotizacion_id=cotizacion.pk,
        configuracion_id=preparacion.configuracion_emisor_id,
        observaciones=preparacion.observaciones,
        clave_idempotencia=preparacion.clave_idempotencia,
        selecciones_fiscales=preparacion.selecciones_fiscales, condiciones_pago=condiciones,
        exigir_condiciones=exigir_condiciones,
    )
    preparacion.prefactura_final = resultado
    preparacion.save(update_fields=("prefactura_final", "actualizada_en"))
    return resultado
