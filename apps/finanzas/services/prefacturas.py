"""Dominio transaccional de prefacturas independientes en BORRADOR."""

import hashlib
import json
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q  # LIC-UX-LIC-21

from apps.recursos_humanos.models import Area
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.sistema.services.permisos_service import roles_efectivos_perfil
from apps.ventas.models import CatalogoClaveSAT, ClaveSAT, Cliente, Cotizacion
from apps.proyectos.models import AutorizacionFacturacionPostoperativa
from apps.proyectos.services.evaluacion_facturacion import evaluar_preparacion_autorizacion
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import resolver_evento_flujo

from ..models import (
    ConfiguracionFiscalEmisor,
    DINERO_CENTAVOS,
    PRECISION_IMPUESTO,
    EmisorFiscal,
    ExpedienteFacturacion,
    Prefactura,
    PrefacturaConcepto,
    PrefacturaConceptoImpuesto,
    TASA_IVA_GENERAL,
    VersionDatosFiscalesCliente,
)
from . import auditoria  # noqa: F401: registra las políticas de auditoría
from .permisos_prefacturas import (
    filtrar_prefacturas_por_alcance,
    puede_crear_prefactura,
    puede_editar_prefactura,
)
from .receptores import (
    obtener_version_vigente,
    snapshot_receptor_para_prefactura,
    version_vigente_coincide_con_maestro,
)
from .clasificacion_fiscal import obtener_clasificacion_aprobada
from .condiciones_pago import normalizar_condiciones
from .unidades_prefactura import unidades_para_prefactura
from .clave_sat_independiente import referencia_independiente, catalogo_vigente
from .respaldo_catalogos_sat import respaldo_concepto


def _error(mensaje, campo=None):
    raise ValidationError({campo: mensaje} if campo else mensaje)


def _json_normalizado(datos):
    return json.dumps(
        datos,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _huella(datos):
    return hashlib.sha256(_json_normalizado(datos).encode("utf-8")).hexdigest()


def _decimal_positivo(valor, campo):
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({campo: "Captura un valor decimal válido."}) from exc
    if not numero.is_finite() or numero <= 0:
        _error("El valor debe ser mayor que cero.", campo)
    return numero


def areas_competentes_para_usuario(actor):
    """Áreas explícitas que corresponden a algún rol efectivo del actor."""
    if not actor or not actor.is_authenticated or not actor.is_active:
        return Area.objects.none()
    consulta = Area.objects.filter(activa=True).exclude(area_sistema__isnull=True).exclude(
        area_sistema=""
    )
    if actor.is_superuser:
        return consulta.order_by("nombre")
    perfil = getattr(actor, "perfil_sistema", None)
    codigos = {rol.area for rol in roles_efectivos_perfil(perfil)}
    return consulta.filter(area_sistema__in=codigos).order_by("nombre")


def _validar_area(actor, area_id=None, *, bloquear=False):
    consulta = areas_competentes_para_usuario(actor)
    if bloquear:
        consulta = consulta.select_for_update()

    if area_id is not None:
        area = consulta.filter(pk=area_id).first()
        if area:
            return area
        _error(
            "Selecciona un área activa que corresponda a un rol efectivo del responsable.",
            "area_competente",
        )

    perfil = getattr(actor, "perfil_sistema", None)
    if perfil and perfil.activo and perfil.area_id:
        area = consulta.filter(pk=perfil.area_id).first()
        if area:
            return area
        _error(
            "El área institucional del perfil no corresponde a las funciones autorizadas "
            "del responsable. Solicita la corrección de su adscripción antes de continuar."
        )

    candidatas = list(consulta.values_list("pk", flat=True)[:2])
    if len(candidatas) == 1:
        return consulta.get(pk=candidatas[0])
    if not candidatas:
        _error(
            "No fue posible determinar un área institucional autorizada para el responsable."
        )
    _error(
        "El responsable tiene más de un área autorizada y no cuenta con una adscripción "
        "institucional inequívoca. Solicita la corrección de su perfil antes de continuar."
    )


def configuraciones_vigentes_para_prefactura():
    return ConfiguracionFiscalEmisor.objects.filter(
        estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
        vigencia_slot=ConfiguracionFiscalEmisor.SLOT_VIGENTE,
        emisor__activo=True,
    ).select_related("emisor").order_by("emisor__orden", "emisor__alias")


def _validar_configuracion(configuracion_id, *, bloquear=False):
    if bloquear:
        referencia = ConfiguracionFiscalEmisor.objects.filter(
            pk=configuracion_id
        ).values("emisor_id").first()
        if not referencia:
            config = None
        else:
            # El servicio de activación usa el mismo orden: emisor y después
            # configuraciones. Así se evita una inversión de bloqueos.
            EmisorFiscal.objects.select_for_update().filter(
                pk=referencia["emisor_id"], activo=True
            ).first()
            config = configuraciones_vigentes_para_prefactura().select_for_update().filter(
                pk=configuracion_id
            ).first()
    else:
        config = configuraciones_vigentes_para_prefactura().filter(
            pk=configuracion_id
        ).first()
    if not config:
        _error(
            "Selecciona un emisor activo con configuración fiscal vigente.",
            "configuracion_emisor",
        )
    return config


def _validar_receptor(cliente_id, *, bloquear=False):
    clientes = Cliente.objects.filter(pk=cliente_id, activo=True)
    if bloquear:
        clientes = clientes.select_for_update()
    cliente = clientes.first()
    if not cliente:
        _error("El cliente seleccionado no está activo.", "cliente")
    version = obtener_version_vigente(cliente.pk)
    if not version:
        _error(
            "El cliente no tiene una versión fiscal vigente. Regístrala de forma explícita antes de continuar.",
            "cliente",
        )
    if not version_vigente_coincide_con_maestro(cliente.pk):
        _error(
            "Los datos fiscales actuales difieren de la última versión auditada. Crea una nueva versión antes de continuar.",
            "cliente",
        )
    if bloquear:
        version = VersionDatosFiscalesCliente.objects.select_for_update().get(pk=version.pk)
    return cliente, version


def _normalizar_conceptos(conceptos):
    salida = []
    for numero, bruto in enumerate(conceptos or (), start=1):
        datos = dict(bruto)
        clave = referencia_independiente(pk=datos.get("clave_sat_catalogo_id"), codigo=datos.get("codigo_clave_sat"))
        unidad = unidades_para_prefactura().filter(pk=datos.get("unidad_sat_catalogo_id")).first()
        if not clave:
            _error(f"El concepto {numero} requiere una clave SAT vigente del catálogo local.")
        if not unidad:
            _error(f"El concepto {numero} requiere una unidad SAT válida del catálogo local.")
        descripcion = " ".join(str(datos.get("descripcion") or "").split())
        if not descripcion:
            _error(f"El concepto {numero} requiere una descripción fiscal.")
        if len(descripcion) > 4000:
            _error(f"La descripción del concepto {numero} excede 4000 caracteres.")
        tratamiento = datos.get("tratamiento_fiscal") or PrefacturaConcepto.TratamientoFiscal.IVA_16
        if tratamiento != PrefacturaConcepto.TratamientoFiscal.IVA_16:
            _error("Esta fase solo admite operaciones gravadas con IVA trasladado al 16 %.")
        cantidad = _decimal_positivo(datos.get("cantidad"), f"conceptos-{numero}-cantidad")
        valor = _decimal_positivo(datos.get("valor_unitario"), f"conceptos-{numero}-valor_unitario")
        importe = (cantidad * valor).quantize(DINERO_CENTAVOS, rounding=ROUND_HALF_UP)
        impuesto = (importe * TASA_IVA_GENERAL).quantize(PRECISION_IMPUESTO, rounding=ROUND_HALF_UP)
        salida.append({
            "numero": numero,
            "clave_sat_catalogo": clave,
            "unidad_sat_catalogo": unidad,
            "respaldo_catalogos_sat": respaldo_concepto(clave.clave, unidad.clave),
            "descripcion_origen": str(datos.get("descripcion_origen") or descripcion).strip(),
            "descripcion": descripcion,
            "cantidad": cantidad,
            "valor_unitario": valor,
            "importe": importe,
            "tratamiento_fiscal": tratamiento,
            "impuesto": impuesto,
        })
    if not salida:
        _error("La prefactura requiere al menos un concepto.")
    return salida


def _resumen_conceptos(conceptos):
    subtotal = sum((item["importe"] for item in conceptos), Decimal("0.00"))
    impuestos = sum((item["impuesto"] for item in conceptos), Decimal("0.00"))
    subtotal = subtotal.quantize(DINERO_CENTAVOS, rounding=ROUND_HALF_UP)
    impuestos = impuestos.quantize(DINERO_CENTAVOS, rounding=ROUND_HALF_UP)
    return subtotal, impuestos, (subtotal + impuestos).quantize(DINERO_CENTAVOS)


def _contenido_para_huella(*, config, version, observaciones, conceptos, subtotal, impuestos, total, condiciones=None):
    return {
        "configuracion_emisor_id": config.pk,
        "version_receptor_id": version.pk,
        "observaciones": str(observaciones or "").strip(),
        "conceptos": [
            {
                "numero": item["numero"],
                "clave_sat": item["clave_sat_catalogo"].clave,
                "unidad_sat": item["unidad_sat_catalogo"].clave,
                "descripcion": item["descripcion"],
                "cantidad": item["cantidad"],
                "valor_unitario": item["valor_unitario"],
                "tratamiento": item["tratamiento_fiscal"],
            }
            for item in conceptos
        ],
        "subtotal": subtotal,
        "impuestos": impuestos,
        "total": total,
        **({"condiciones_pago": condiciones} if condiciones else {}),
    }


def _guardar_conceptos(prefactura, conceptos):
    for item in conceptos:
        concepto = PrefacturaConcepto(
            prefactura=prefactura,
            numero=item["numero"],
            clave_sat_catalogo=item["clave_sat_catalogo"],
            unidad_sat_catalogo=item["unidad_sat_catalogo"],
            respaldo_catalogos_sat=item["respaldo_catalogos_sat"],
            descripcion_origen=item["descripcion_origen"],
            descripcion=item["descripcion"],
            cantidad=item["cantidad"],
            valor_unitario=item["valor_unitario"],
            tratamiento_fiscal=item["tratamiento_fiscal"],
        )
        concepto._permitir_guardado_servicio = True
        concepto.save(force_insert=True)
        impuesto = PrefacturaConceptoImpuesto(concepto=concepto)
        impuesto._permitir_guardado_servicio = True
        impuesto.save(force_insert=True)


def _auditar(accion, actor, prefactura, *, version_anterior=None):
    registrar_evento_operativo(
        modulo="FINANZAS",
        accion=accion,
        resultado="EXITOSO",
        descripcion=(
            ("Se creó una prefactura de licitación en borrador." if prefactura.expediente.origen == "LICITACION" else "Se creó una prefactura independiente en borrador.")
            if accion == "PREFACTURA_BORRADOR_CREADA"
            else (
                "Se creó una prefactura vinculada desde una cotización autorizada."
                if accion == "PREFACTURA_VINCULADA_CREADA"
                else ("Se completó una prefactura para revisión sin timbrar." if accion == "PREFACTURA_COMPLETADA" else "Se actualizó una prefactura en borrador.")
            )
        ),
        actor=actor,
        entidad_tipo="finanzas.Prefactura",
        entidad_id=prefactura.pk,
        entidad_etiqueta=prefactura.identificador_corto,
        antes=(
            {"estado": {"estado": Prefactura.Estado.BORRADOR, "version": version_anterior}}
            if version_anterior is not None else {}
        ),
        despues={
            "estado": {
                "estado": prefactura.estado,
                "version": prefactura.version_contenido,
                "subtotal": prefactura.subtotal,
                "impuestos": prefactura.total_impuestos_trasladados,
                "total": prefactura.total,
                "lista_revision": prefactura.lista_revision,
                **prefactura.condiciones_pago,
            }
        },
        referencias={
            "prefactura_id": prefactura.pk,
            "expediente_id": prefactura.expediente_id,
            "emisor_id": prefactura.emisor_id,
            "configuracion_id": prefactura.configuracion_emisor_id,
            "version_receptor_id": prefactura.receptor_version_id,
            "responsable_id": prefactura.responsable_id,
            "area_id": prefactura.area_competente_id,
            "cotizacion_id": prefactura.expediente.cotizacion_id,
            "consecutivo_cadena": prefactura.expediente.cotizacion_consecutivo,
        },
        clave_deduplicacion=(
            f"finanzas:prefactura:{prefactura.pk}:contenido:v{prefactura.version_contenido}"
        ),
    )


def _auditar_cambio_emisor(
    actor, prefactura, *, emisor_anterior_id, configuracion_anterior_id
):
    registrar_evento_operativo(
        modulo="FINANZAS",
        accion="PREFACTURA_EMISOR_CAMBIADO",
        resultado="EXITOSO",
        descripcion=(
            "Se cambió el emisor fiscal de una prefactura vinculada sin modificar "
            "sus partidas ni importes comerciales."
        ),
        actor=actor,
        entidad_tipo="finanzas.Prefactura",
        entidad_id=prefactura.pk,
        entidad_etiqueta=prefactura.identificador_corto,
        antes={
            "estado": {
                "emisor_id": emisor_anterior_id,
                "configuracion_id": configuracion_anterior_id,
            }
        },
        despues={
            "estado": {
                "emisor_id": prefactura.emisor_id,
                "configuracion_id": prefactura.configuracion_emisor_id,
            }
        },
        referencias={
            "prefactura_id": prefactura.pk,
            "expediente_id": prefactura.expediente_id,
            "cotizacion_id": prefactura.expediente.cotizacion_id,
            "consecutivo_cadena": prefactura.expediente.cotizacion_consecutivo,
        },
        clave_deduplicacion=(
            f"finanzas:prefactura:{prefactura.pk}:emisor:v{prefactura.version_contenido}"
        ),
    )


@transaction.atomic
def crear_prefactura_independiente(
    *, actor, cliente_id, configuracion_id, conceptos, area_id=None,
    observaciones="", clave_idempotencia=None, condiciones_pago=None, completar=False,
    solicitud_licitacion_id=None, datos_dependencia=None,  # LIC-UX-LIC-23
):
    if not puede_crear_prefactura(actor):
        raise PermissionDenied("No cuentas con permiso para crear prefacturas.")
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    solicitud_lic = None
    if solicitud_licitacion_id is not None:
        from apps.licitaciones.models import SolicitudFacturacionLicitacion
        from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
        if not acceso_finanzas_licitacion(actor):
            raise PermissionDenied("No tienes acceso a solicitudes de Licitaciones.")
        solicitud_lic = SolicitudFacturacionLicitacion.objects.select_for_update().get(pk=solicitud_licitacion_id)
        if solicitud_lic.prefactura_id:
            _error("Esta solicitud ya tiene una prefactura vinculada.")
    try:
        clave = clave_idempotencia if isinstance(clave_idempotencia, uuid.UUID) else uuid.UUID(str(clave_idempotencia))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError({"clave_idempotencia": "La clave de idempotencia no es válida."}) from exc

    if solicitud_lic:
        areas_lic = areas_competentes_para_usuario(actor).filter(area_sistema='LICITACIONES')
        perfil = getattr(actor, 'perfil_sistema', None)
        area_lic = areas_lic.filter(pk=getattr(perfil, 'area_id', None)).first()
        if area_lic is None:
            candidatas = list(areas_lic[:2])
            if len(candidatas) != 1:
                _error('No se pudo identificar un área institucional única de Licitaciones.')
            area_lic = candidatas[0]
        if area_id is not None and str(area_id) != str(area_lic.pk):
            raise PermissionDenied('El origen Licitación debe pertenecer a Licitaciones.')
        area_id = area_lic.pk
    area = _validar_area(actor, area_id, bloquear=True)
    config = _validar_configuracion(configuracion_id, bloquear=True)
    if solicitud_lic:
        from .receptores import versionar_receptor_dependencia
        cliente = None
        version = versionar_receptor_dependencia(actor=actor,solicitud=solicitud_lic,datos=datos_dependencia)
    else:
        cliente, version = _validar_receptor(cliente_id, bloquear=True)
    condiciones = normalizar_condiciones(condiciones_pago, version.datos_snapshot(), completas=completar)
    conceptos_limpios = _normalizar_conceptos(conceptos)
    subtotal, impuestos, total = _resumen_conceptos(conceptos_limpios)
    contenido = _contenido_para_huella(
        config=config, version=version, observaciones=observaciones,
        conceptos=conceptos_limpios, subtotal=subtotal, impuestos=impuestos, total=total, condiciones=condiciones,
    )
    if solicitud_lic:
        from apps.licitaciones.services.facturacion import validar_prefactura
        validar_prefactura(solicitud_lic, config, version, conceptos_limpios, subtotal, impuestos, total)
    solicitud = _huella({"cliente_id": getattr(cliente,"pk",None), "area_id": area.pk, **contenido,
                         **({"solicitud_licitacion": solicitud_lic.pk} if solicitud_lic else {})})
    existente = Prefactura.objects.filter(clave_idempotencia=clave).first()
    if existente:
        if solicitud_lic or existente.expediente.origen == ExpedienteFacturacion.Origen.LICITACION:
            _error("La solicitud fiscal ya fue procesada.")
        # Una repetición de una solicitud anterior a la ampliación de precisión
        # conserva su documento y su huella original, sin crear duplicados.
        iva_anterior = sum((item["impuesto"].quantize(
            DINERO_CENTAVOS, rounding=ROUND_HALF_UP
        ) for item in conceptos_limpios), Decimal("0.00"))
        contenido_anterior = dict(contenido, impuestos=iva_anterior,
                                  total=(subtotal + iva_anterior).quantize(DINERO_CENTAVOS))
        solicitud_anterior = _huella({"cliente_id": getattr(cliente,"pk",None), "area_id": area.pk,
                                    **contenido_anterior})
        if (existente.creador_original_id == actor.pk
                and existente.huella_solicitud in (solicitud, solicitud_anterior)):
            if completar and not existente.lista_revision:
                _error("Ya existe un borrador para esta solicitud. Ábrelo desde Finanzas para completarlo.")
            return existente
        _error("La clave de idempotencia ya fue utilizada para otra operación.")

    expediente = ExpedienteFacturacion(
        cliente=cliente, area=area, creado_por=actor,
    )
    if solicitud_lic:
        expediente._permitir_origen_licitacion = True
    expediente.save(force_insert=True)
    snapshot = snapshot_receptor_para_prefactura(version)
    prefactura = Prefactura(
        expediente=expediente,
        emisor=config.emisor,
        configuracion_emisor=config,
        receptor_version=version,
        receptor_snapshot=snapshot,
        receptor_hash=version.huella_contenido,
        creador_original=actor,
        responsable=actor,
        area_competente=area,
        observaciones=str(observaciones or "").strip(),
        condiciones_pago=condiciones,
        lista_revision=completar,
        subtotal=subtotal,
        total_impuestos_trasladados=impuestos,
        total=total,
        huella_contenido=_huella(contenido),
        clave_idempotencia=clave,
        huella_solicitud=solicitud,
        actualizada_por=actor,
    )
    try:
        prefactura.save(force_insert=True)
    except IntegrityError as exc:
        raise ValidationError("La solicitud ya fue procesada o entró en conflicto.") from exc
    _guardar_conceptos(prefactura, conceptos_limpios)
    if solicitud_lic:
        solicitud_lic.prefactura = prefactura
        solicitud_lic.save(update_fields=["prefactura"])
    _auditar("PREFACTURA_COMPLETADA" if completar else "PREFACTURA_BORRADOR_CREADA", actor, prefactura)
    return prefactura


def _conceptos_desde_cotizacion(cotizacion, *, selecciones_fiscales=None):
    detalles = list(
        cotizacion.detalles.filter(activo=True).order_by("partida", "pk")
    )
    if not detalles:
        _error("La cotización aceptada no contiene partidas activas.")
    if Decimal(cotizacion.iva_porcentaje) != Decimal("16.00"):
        _error(
            "La prefacturación actual solo admite el tratamiento fiscal IVA 16 %. "
            "La cotización debe revisarse fiscalmente antes de vincularla."
        )

    if selecciones_fiscales is None:
        # Compatibilidad con las clasificaciones previamente aprobadas.
        clasificacion = obtener_clasificacion_aprobada(cotizacion)
        if not clasificacion:
            _error("La cotización no tiene una clasificación fiscal aprobada para esta versión.")
        asignaciones = {
            item.detalle_id: item
            for item in clasificacion.asignaciones.select_related(
                "clave_sat", "unidad_sat", "lote_clave", "lote_unidad"
            )
        }
    else:
        # El facturador revisa y confirma las 14 claves/unidades en su propia
        # mesa. No toca la cotización aceptada ni reclama una segunda aprobación.
        if not isinstance(selecciones_fiscales, dict) or (
            set(selecciones_fiscales) != {str(item.pk) for item in detalles}
        ):
            _error("La preparación fiscal debe contener todas y solo las partidas de la cotización.")
        asignaciones = {}
    conceptos = []
    for numero, detalle in enumerate(detalles, start=1):
        if selecciones_fiscales is None:
            asignacion = asignaciones.get(detalle.pk)
            if not asignacion:
                _error(f"La partida {detalle.partida} no tiene clasificación fiscal aprobada.")
            from .clasificacion_fiscal import verificar_vigencia_asignacion
            try:
                verificar_vigencia_asignacion(asignacion)
            except ValidationError as exc:
                _error(f"La clasificación fiscal de la partida {detalle.partida} no está vigente: {exc}")
            clave = asignacion.clave_sat
            unidad = asignacion.unidad_sat
        else:
            codigos = selecciones_fiscales[str(detalle.pk)]
            if not isinstance(codigos, dict):
                _error(f"La partida {detalle.partida} contiene datos SAT inválidos.")
            codigo_clave = str(codigos.get("clave_sat") or "").strip()
            codigo_unidad = str(codigos.get("unidad_sat") or "").strip().upper()
            # Validación de catálogo, sin aprobaciones o activaciones administrativas.
            # Un borrador NO es un CFDI. Las claves se contrastan contra el
            # catálogo local y se verifica su vigencia declarada cuando exista.
            catalogada = catalogo_vigente(vinculado=True).filter(clave=codigo_clave).first()
            unidad = unidades_para_prefactura().filter(clave=codigo_unidad).first()
            if not catalogada:
                _error(
                    f"Partida {detalle.partida}: clave SAT {codigo_clave or '(vacía)'} "
                    "no encontrada o fuera de vigencia en el catálogo local."
                )
            if not unidad:
                _error(
                    f"Partida {detalle.partida}: unidad SAT {codigo_unidad or '(vacía)'} "
                    "no elegible en el catálogo fiscal local."
                )
            # ClaveSAT se conserva como referencia FK de conceptos. Si el código
            # procede del catálogo amplio, crear la referencia NO lo activa para
            # procesos antiguos ni modifica el original de Ventas.
            clave, _ = ClaveSAT.objects.get_or_create(
                clave=codigo_clave,
                defaults={"descripcion": catalogada.descripcion, "activo": False},
            )
        # También protege la ruta antigua de clasificación aprobada.
        if selecciones_fiscales is None and not unidades_para_prefactura().filter(pk=unidad.pk).exists():
            _error(f"Partida {detalle.partida}: unidad SAT {unidad.clave} no elegible en el catálogo fiscal local.")
        descripcion = " ".join(str(detalle.descripcion or detalle.nombre_concepto or "").split())
        if not descripcion:
            _error(f"La partida {detalle.partida} no tiene descripción fiscal.")
        cantidad = Decimal(detalle.cantidad)
        valor = Decimal(detalle.precio_unitario)
        if cantidad <= 0 or valor < 0:
            _error(f"La partida {detalle.partida} contiene cantidad o precio inválido.")
        importe = (cantidad * valor).quantize(DINERO_CENTAVOS, rounding=ROUND_HALF_UP)
        if importe != Decimal(detalle.importe).quantize(DINERO_CENTAVOS):
            _error(
                f"La partida {detalle.partida} no coincide con el importe comercial aprobado."
            )
        conceptos.append(
            {
                "numero": numero,
                "clave_sat_catalogo": clave,
                "unidad_sat_catalogo": unidad,
                "respaldo_catalogos_sat": respaldo_concepto(clave.clave, unidad.clave),
                "descripcion_origen": descripcion,
                "descripcion": descripcion,
                "cantidad": cantidad,
                "valor_unitario": valor,
                "importe": importe,
                "tratamiento_fiscal": PrefacturaConcepto.TratamientoFiscal.IVA_16,
                "impuesto": (importe * TASA_IVA_GENERAL).quantize(
                    PRECISION_IMPUESTO, rounding=ROUND_HALF_UP
                ),
            }
        )
    subtotal, impuestos, total = _resumen_conceptos(conceptos)
    esperados = (
        Decimal(cotizacion.subtotal).quantize(DINERO_CENTAVOS),
        Decimal(cotizacion.iva).quantize(DINERO_CENTAVOS),
        Decimal(cotizacion.total).quantize(DINERO_CENTAVOS),
    )
    if (subtotal, impuestos, total) != esperados:
        _error(
            "Los importes de las partidas no reproducen subtotal, IVA y total de la "
            "cotización aceptada; la cadena requiere corrección antes de prefacturar."
        )
    return conceptos, subtotal, impuestos, total


@transaction.atomic
def crear_prefactura_vinculada(
    *, actor, cotizacion_id, configuracion_id, area_id=None, observaciones="",
    clave_idempotencia=None, selecciones_fiscales=None, condiciones_pago=None, exigir_condiciones=False,
):
    """Crea una única prefactura por cadena; admite selección fiscal del editor."""
    if not puede_crear_prefactura(actor):
        raise PermissionDenied("No cuentas con permiso para crear prefacturas.")
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    try:
        clave = (
            clave_idempotencia
            if isinstance(clave_idempotencia, uuid.UUID)
            else uuid.UUID(str(clave_idempotencia))
        )
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError({"clave_idempotencia": "La clave de idempotencia no es válida."}) from exc

    referencia = Cotizacion.objects.filter(pk=cotizacion_id).values("consecutivo").first()
    if not referencia or not referencia["consecutivo"]:
        _error("La cotización no pertenece a una cadena comercial estable.")
    cadena = list(
        Cotizacion.objects.select_for_update()
        .filter(consecutivo=referencia["consecutivo"])
        .select_related("cliente", "expediente")
        .order_by("-version", "-pk")
    )
    cotizacion = cadena[0]
    if cotizacion.pk != int(cotizacion_id):
        _error("Solo la última versión de la cadena puede vincularse.")
    if not cotizacion.activo or cotizacion.estado != Cotizacion.EstadoCotizacion.ACEPTADA:
        _error("La última versión debe estar activa y aceptada.")
    if (
        not actor.is_superuser
        and cotizacion.expediente.cotizador_responsable_id != actor.pk
    ):
        raise PermissionDenied("Solo el responsable comercial actual puede iniciar la vinculación.")

    autorizacion = (
        AutorizacionFacturacionPostoperativa.objects.select_for_update()
        .filter(cotizacion=cotizacion)
        .first()
    )
    if not autorizacion or not autorizacion.autorizada_para_prefactura:
        _error("La cadena no cuenta con las autorizaciones postoperativas vigentes.")
    evaluacion = evaluar_preparacion_autorizacion(cotizacion.pk)
    if not evaluacion.preparada_para_revision:
        raise ValidationError(list(evaluacion.bloqueos))
    # Consultar después de adquirir los candados de actor y cadena. Un
    # reintento legítimo no debe pasar por el estado YA_VINCULADA del selector.
    existente = Prefactura.objects.filter(clave_idempotencia=clave).select_related("expediente").first()
    if existente is not None:
        if (existente.creador_original_id != actor.pk
                or existente.expediente.cotizacion_id != cotizacion.pk
                or existente.expediente.cotizacion_consecutivo != cotizacion.consecutivo):
            _error("La clave de idempotencia ya fue utilizada para otra operación.")
    else:
        # La validación del servidor vuelve a comprobar clasificación y receptor;
        # el estado visual del selector nunca constituye autorización.
        from .cotizaciones_facturables import (
            EstadoEvaluacionCotizacion,
            evaluar_cotizacion_para_prefactura,
        )
        evaluacion_fiscal = evaluar_cotizacion_para_prefactura(cotizacion)
        estados_preparables = {
            EstadoEvaluacionCotizacion.AUTORIZADA,
            EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
            EstadoEvaluacionCotizacion.PENDIENTE_RECEPTOR_FISCAL,
        }
        if (evaluacion_fiscal.estado not in estados_preparables
                if selecciones_fiscales is not None
                else evaluacion_fiscal.estado != EstadoEvaluacionCotizacion.AUTORIZADA):
            _error(evaluacion_fiscal.motivo)
        if ExpedienteFacturacion.objects.filter(
            cotizacion_consecutivo=cotizacion.consecutivo
        ).exists():
            _error("La cadena comercial ya tiene una prefactura vinculada.")

    area = _validar_area(actor, area_id, bloquear=True)
    config = _validar_configuracion(configuracion_id, bloquear=True)
    cliente, version = _validar_receptor(cotizacion.cliente_id, bloquear=True)
    condiciones = normalizar_condiciones(condiciones_pago, version.datos_snapshot(), completas=exigir_condiciones)
    conceptos, subtotal, impuestos, total = _conceptos_desde_cotizacion(
        cotizacion, selecciones_fiscales=selecciones_fiscales,
    )
    contenido = _contenido_para_huella(
        config=config,
        version=version,
        observaciones=observaciones,
        conceptos=conceptos,
        subtotal=subtotal,
        impuestos=impuestos,
        total=total, condiciones=condiciones,
    )
    solicitud = _huella(
        {
            "cotizacion_id": cotizacion.pk,
            "consecutivo": cotizacion.consecutivo,
            "area_id": area.pk,
            **contenido,
        }
    )
    if existente is not None:
        if existente.huella_solicitud != solicitud:
            _error("La clave de idempotencia ya fue utilizada para otra operación.")
        return existente

    expediente = ExpedienteFacturacion(
        cliente=cliente,
        area=area,
        creado_por=actor,
        cotizacion=cotizacion,
        cotizacion_consecutivo=cotizacion.consecutivo,
    )
    expediente._permitir_origen_cotizacion = True
    try:
        expediente.save(force_insert=True)
    except IntegrityError as exc:
        raise ValidationError("La cadena fue vinculada concurrentemente; recarga la bandeja.") from exc

    prefactura = Prefactura(
        expediente=expediente,
        emisor=config.emisor,
        configuracion_emisor=config,
        receptor_version=version,
        receptor_snapshot=snapshot_receptor_para_prefactura(version),
        receptor_hash=version.huella_contenido,
        creador_original=actor,
        responsable=actor,
        area_competente=area,
        observaciones=str(observaciones or "").strip(),
        condiciones_pago=condiciones,
        subtotal=subtotal,
        total_impuestos_trasladados=impuestos,
        total=total,
        huella_contenido=_huella(contenido),
        clave_idempotencia=clave,
        huella_solicitud=solicitud,
        actualizada_por=actor,
    )
    try:
        prefactura.save(force_insert=True)
    except IntegrityError as exc:
        raise ValidationError("La solicitud ya fue procesada o entró en conflicto.") from exc
    _guardar_conceptos(prefactura, conceptos)
    _auditar("PREFACTURA_VINCULADA_CREADA", actor, prefactura)
    resolver_evento_flujo(
        evento="COTIZACION_LISTA_PREFACTURA",
        referencia_id=cotizacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.FINANZAS,
    )
    return prefactura


@transaction.atomic
def actualizar_prefactura_borrador(
    *, actor, prefactura_id, configuracion_id, conceptos, observaciones="",
    version_esperada, condiciones_pago=None, completar=False, datos_dependencia=None,
):
    if not puede_editar_prefactura(actor):
        raise PermissionDenied("No cuentas con permiso para editar prefacturas.")
    prefactura = Prefactura.objects.select_for_update().select_related(
        "expediente", "responsable", "receptor_version"
    ).get(pk=prefactura_id)
    if prefactura.responsable_id != actor.pk:
        raise PermissionDenied("Solo el responsable actual puede editar este borrador.")
    if prefactura.estado != Prefactura.Estado.BORRADOR:
        _error("La operación solo está permitida en estado BORRADOR.")
    if prefactura.expediente.origen not in (ExpedienteFacturacion.Origen.INDEPENDIENTE, ExpedienteFacturacion.Origen.LICITACION):
        _error(
            "Las partidas de una prefactura vinculada son inmutables para impedir "
            "facturación parcial o diferencias con la cotización aceptada."
        )
    solicitud_lic = None
    if prefactura.expediente.origen == ExpedienteFacturacion.Origen.LICITACION:
        from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
        if not acceso_finanzas_licitacion(actor): raise PermissionDenied("Sin acceso a facturación de Licitaciones.")
        solicitud_lic = prefactura.solicitud_licitacion
        if hasattr(solicitud_lic, 'factura'):
            _error("La prefactura ya tiene un CFDI externo registrado y no se puede editar.")
    try:
        version_recibida = int(version_esperada)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            {"version_contenido": "La versión de control del borrador no es válida."}
        ) from exc
    if version_recibida != prefactura.version_contenido:
        _error("El borrador cambió en otra sesión. Recarga la página antes de continuar.")

    config = _validar_configuracion(configuracion_id, bloquear=True)
    if solicitud_lic:
        from .receptores import versionar_receptor_dependencia
        version = versionar_receptor_dependencia(actor=actor,solicitud=solicitud_lic,datos=datos_dependencia)
    else:
        _cliente, version = _validar_receptor(prefactura.expediente.cliente_id, bloquear=True)
    lista_revision = prefactura.lista_revision or completar
    condiciones = normalizar_condiciones(prefactura.condiciones_pago if condiciones_pago is None else condiciones_pago, version.datos_snapshot(), completas=lista_revision)
    conceptos_limpios = _normalizar_conceptos(conceptos)
    subtotal, impuestos, total = _resumen_conceptos(conceptos_limpios)
    contenido = _contenido_para_huella(
        config=config, version=version, observaciones=observaciones,
        conceptos=conceptos_limpios, subtotal=subtotal, impuestos=impuestos, total=total, condiciones=condiciones,
    )
    if solicitud_lic:
        from apps.licitaciones.services.facturacion import validar_prefactura
        validar_prefactura(solicitud_lic, config, version, conceptos_limpios, subtotal, impuestos, total)
    nueva_huella = _huella(contenido)
    respaldos_anteriores = list(prefactura.conceptos.order_by("numero").values_list("respaldo_catalogos_sat", flat=True))
    contenido_cambio = (nueva_huella != prefactura.huella_contenido or
        respaldos_anteriores != [item["respaldo_catalogos_sat"] for item in conceptos_limpios])
    if not contenido_cambio and lista_revision == prefactura.lista_revision:
        return prefactura

    version_anterior = prefactura.version_contenido
    if contenido_cambio:
        prefactura.conceptos.all().delete()
    prefactura.lista_revision = lista_revision
    prefactura.emisor = config.emisor
    prefactura.configuracion_emisor = config
    prefactura.receptor_version = version
    prefactura.receptor_snapshot = snapshot_receptor_para_prefactura(version)
    prefactura.receptor_hash = version.huella_contenido
    prefactura.observaciones = str(observaciones or "").strip()
    prefactura.condiciones_pago = condiciones
    prefactura.subtotal = subtotal
    prefactura.total_impuestos_trasladados = impuestos
    prefactura.total = total
    prefactura.version_contenido += 1
    prefactura.huella_contenido = nueva_huella
    prefactura.actualizada_por = actor
    prefactura._permitir_edicion_borrador = True
    prefactura.save()
    if contenido_cambio:
        _guardar_conceptos(prefactura, conceptos_limpios)
    _auditar(
        "PREFACTURA_COMPLETADA" if completar else "PREFACTURA_BORRADOR_EDITADA", actor, prefactura,
        version_anterior=version_anterior,
    )
    return prefactura


def prefacturas_visibles_para(actor):
    consulta = Prefactura.objects.select_related(
        "expediente__cliente", "expediente__cotizacion", "emisor", "responsable",
        "area_competente"
    ).prefetch_related("conceptos")
    from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
    # Aplicar el alcance existente a otros orígenes, sin que la consulta global
    # (ni el acceso individual a Finanzas) exponga los documentos de Licitaciones.
    otros = filtrar_prefacturas_por_alcance(consulta.exclude(expediente__origen="LICITACION"), actor)
    if not acceso_finanzas_licitacion(actor):
        return otros
    # Todos los roles efectivos de Licitaciones consultan los documentos del área.
    # La edición y registro de cobros mantienen el control del responsable.
    return consulta.filter(Q(expediente__origen="LICITACION") | Q(pk__in=otros.order_by().values('pk')))


@transaction.atomic
def actualizar_condiciones_pago(*, actor, prefactura_id, version_esperada, datos):
    """Edita exclusivamente datos fiscales de un documento preliminar existente."""
    if not puede_editar_prefactura(actor):
        raise PermissionDenied("No cuentas con permiso para editar prefacturas.")
    pf = Prefactura.objects.select_for_update().get(pk=prefactura_id)
    if pf.responsable_id != actor.pk:
        raise PermissionDenied("Solo el responsable puede editar las condiciones.")
    if pf.estado != Prefactura.Estado.BORRADOR or str(pf.version_contenido) != str(version_esperada):
        _error("El documento cambió o no es editable. Recarga la página.")
    if pf.expediente.origen == ExpedienteFacturacion.Origen.LICITACION:
        from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
        if not acceso_finanzas_licitacion(actor): raise PermissionDenied("Sin acceso a facturación de Licitaciones.")
        if hasattr(pf.solicitud_licitacion, 'factura') or pf.solicitud_licitacion.expediente.estado != 'EN_CUMPLIMIENTO':
            _error("El documento vinculado ya no es editable.")
    condiciones = normalizar_condiciones(datos, pf.receptor_snapshot, completas=True)
    anterior = pf.condiciones_pago
    if condiciones == anterior:
        return pf
    # Reutilizar el formato canónico de huella y conservar los conceptos persistidos.
    conceptos = [{"numero": c.numero, "clave_sat_catalogo": c.clave_sat_catalogo,
                  "unidad_sat_catalogo": c.unidad_sat_catalogo, "descripcion": c.descripcion,
                  "cantidad": c.cantidad, "valor_unitario": c.valor_unitario,
                  "tratamiento_fiscal": c.tratamiento_fiscal}
                 for c in pf.conceptos.select_related("clave_sat_catalogo", "unidad_sat_catalogo").order_by("numero")]
    version_anterior = pf.version_contenido
    pf.condiciones_pago = condiciones
    pf.version_contenido += 1
    pf.huella_contenido = _huella(_contenido_para_huella(
        config=pf.configuracion_emisor, version=pf.receptor_version, observaciones=pf.observaciones,
        conceptos=conceptos, subtotal=pf.subtotal, impuestos=pf.total_impuestos_trasladados,
        total=pf.total, condiciones=condiciones))
    pf.actualizada_por = actor
    pf._permitir_edicion_borrador = True
    pf.save(update_fields=("condiciones_pago", "version_contenido", "huella_contenido", "actualizada_por", "actualizada_en"))
    registrar_evento_operativo(modulo="FINANZAS", accion="PREFACTURA_CONDICIONES_EDITADAS",
        resultado="EXITOSO", descripcion="Se actualizaron condiciones fiscales de la prefactura sin modificar importes.",
        actor=actor, entidad_tipo="finanzas.Prefactura", entidad_id=pf.pk, entidad_etiqueta=pf.identificador_corto,
        antes={"estado": {"version": version_anterior, **anterior}},
        despues={"estado": {"version": pf.version_contenido, **condiciones}},
        referencias={"prefactura_id": pf.pk})
    return pf


@transaction.atomic
def actualizar_prefactura_vinculada(
    *, actor, prefactura_id, version_esperada, configuracion_id,
    selecciones_fiscales, observaciones, condiciones_pago
):
    """Actualización fiscal del mismo documento, nunca una segunda vinculación."""
    if not puede_editar_prefactura(actor):
        raise PermissionDenied("No cuentas con permiso para editar prefacturas.")
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    ref = Prefactura.objects.select_related("expediente").get(pk=prefactura_id)
    if ref.responsable_id != actor.pk:
        raise PermissionDenied("Solo el responsable puede editar esta prefactura.")
    if ref.expediente.origen != ExpedienteFacturacion.Origen.COTIZACION:
        _error("El documento no es una prefactura vinculada.")
    cadena = list(Cotizacion.objects.select_for_update().filter(
        consecutivo=ref.expediente.cotizacion_consecutivo).order_by("-version", "-pk"))
    if not cadena or cadena[0].pk != ref.expediente.cotizacion_id:
        _error("La cotización vinculada ya no es la última versión.")
    cot = cadena[0]
    if not cot.activo or cot.estado != Cotizacion.EstadoCotizacion.ACEPTADA:
        _error("La cotización ya no está activa y aceptada.")
    if not actor.is_superuser and cot.expediente.cotizador_responsable_id != actor.pk:
        raise PermissionDenied("Solo el responsable comercial actual puede editar.")
    autorizacion = AutorizacionFacturacionPostoperativa.objects.select_for_update().filter(cotizacion=cot).first()
    if not autorizacion or not autorizacion.autorizada_para_prefactura:
        _error("La autorización postoperativa ya no está vigente.")
    evaluacion = evaluar_preparacion_autorizacion(cot.pk)
    if not evaluacion.preparada_para_revision:
        raise ValidationError(list(evaluacion.bloqueos))
    pf = Prefactura.objects.select_for_update().get(pk=prefactura_id)
    if pf.responsable_id != actor.pk:
        raise PermissionDenied("Solo el responsable puede editar esta prefactura.")
    if pf.estado != Prefactura.Estado.BORRADOR or str(pf.version_contenido) != str(version_esperada):
        _error("El documento cambió o no es editable. Recarga la página.")
    if len(str(observaciones or "")) > 2000:
        _error("Las observaciones no pueden superar 2000 caracteres.")
    emisor_anterior_id = pf.emisor_id
    configuracion_anterior_id = pf.configuracion_emisor_id
    config = _validar_configuracion(configuracion_id, bloquear=True)
    _cliente, version = _validar_receptor(cot.cliente_id, bloquear=True)
    condiciones = normalizar_condiciones(condiciones_pago, version.datos_snapshot(), completas=True)
    conceptos, subtotal, impuestos, total = _conceptos_desde_cotizacion(cot, selecciones_fiscales=selecciones_fiscales)
    originales = list(pf.conceptos.select_for_update().order_by("numero"))
    if len(originales) != len(conceptos) or (subtotal, impuestos, total) != (pf.subtotal, pf.total_impuestos_trasladados, pf.total):
        _error("Los importes o partidas originales cambiaron. No se puede editar este documento.")
    for anterior, nuevo in zip(originales, conceptos):
        if any(getattr(anterior, k) != nuevo[k] for k in ("numero", "descripcion", "descripcion_origen", "cantidad", "valor_unitario", "importe", "tratamiento_fiscal")):
            _error("Una partida comercial cambió. No se puede editar este documento.")
    huella = _huella(_contenido_para_huella(config=config, version=version,
        observaciones=observaciones, conceptos=conceptos, subtotal=subtotal,
        impuestos=impuestos, total=total, condiciones=condiciones))
    if huella == pf.huella_contenido and all(a.respaldo_catalogos_sat == n["respaldo_catalogos_sat"] for a, n in zip(originales, conceptos)):
        return pf
    anterior_version = pf.version_contenido
    for anterior, nuevo in zip(originales, conceptos):
        anterior.clave_sat_catalogo = nuevo["clave_sat_catalogo"]
        anterior.unidad_sat_catalogo = nuevo["unidad_sat_catalogo"]
        anterior.respaldo_catalogos_sat = nuevo["respaldo_catalogos_sat"]
        anterior._permitir_guardado_servicio = True
        anterior.save()
    pf.receptor_version = version
    pf.receptor_snapshot = snapshot_receptor_para_prefactura(version)
    pf.receptor_hash = version.huella_contenido
    pf.emisor = config.emisor
    pf.configuracion_emisor = config
    pf.condiciones_pago = condiciones
    pf.observaciones = str(observaciones or "").strip()
    pf.version_contenido += 1
    pf.huella_contenido = huella
    pf.actualizada_por = actor
    pf._permitir_edicion_borrador = True
    pf.save()
    if configuracion_anterior_id != pf.configuracion_emisor_id:
        _auditar_cambio_emisor(
            actor,
            pf,
            emisor_anterior_id=emisor_anterior_id,
            configuracion_anterior_id=configuracion_anterior_id,
        )
    _auditar("PREFACTURA_BORRADOR_EDITADA", actor, pf, version_anterior=anterior_version)
    return pf
