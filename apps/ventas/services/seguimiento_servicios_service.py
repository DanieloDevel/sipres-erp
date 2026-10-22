"""Lectura derivada del avance de un expediente de servicio.



Este módulo no ejecuta transiciones ni escribe en base de datos. Los códigos de

etapa son una proyección del estado real conservado por Ventas y Almacén.

"""



from dataclasses import dataclass



from apps.almacen.models import (

    CompraExternaServicio,

    ConclusionVisitaAlmacen,

    IncidenciaDevolucionAlmacen,

    PreparacionServicioAlmacen,

    ValidacionRequisicionAlmacen,

    ValeSalidaAlmacen,

)

from apps.almacen.services import (

    obtener_conciliacion_servicio,

    obtener_conciliacion_visita,

)

from apps.sistema.models import EventoOperativo
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from apps.ventas.models import (

    ControlAnticipoCotizacion,

    CorreccionCotizacion,

    Cotizacion,

    ExpedienteServicio,

    RevisionCotizacion,

)





ESTADO_EN_PROCESO = "EN_PROCESO"

ESTADO_REQUIERE_ATENCION = "REQUIERE_ATENCION"

ESTADO_TERMINADO = "TERMINADO"

HITO_COMPLETADO = "COMPLETADO"
HITO_ACTUAL = "ACTUAL"
HITO_PENDIENTE = "PENDIENTE"
HITO_BLOQUEADO = "BLOQUEADO"
HITO_CANCELADO = "CANCELADO"

CONFIABILIDAD_ALTA = "ALTA"
CONFIABILIDAD_MEDIA = "MEDIA"
CONFIABILIDAD_BAJA = "BAJA"



RESPONSABLE_VENTAS = "VENTAS"

RESPONSABLE_DIRECCION = "DIRECCION"

RESPONSABLE_PROYECTOS = "PROYECTOS"

RESPONSABLE_ALMACEN = "ALMACEN"

RESPONSABLE_INSTALADORES = "INSTALADORES"

RESPONSABLE_TERMINADO = "TERMINADO"





@dataclass(frozen=True)

class DefinicionEtapa:

    nombre: str

    responsable: str

    accion_codigo: str

    accion_texto: str

    permiso: str = "ver"





ETAPAS = {

    "RECEPCION_SITE_SURVEY": DefinicionEtapa("Site Survey recibido", RESPONSABLE_VENTAS, "REVISAR_SITE_SURVEY", "Revisar Site Survey", "editar"),

    "VINCULACION_COMERCIAL": DefinicionEtapa("Vinculación comercial", RESPONSABLE_VENTAS, "VINCULAR_CLIENTE", "Vincular cliente y expediente", "editar"),

    "COTIZACION_ELABORACION": DefinicionEtapa("Elaboración de cotización", RESPONSABLE_VENTAS, "CREAR_COTIZACION", "Crear cotización", "crear"),

    "VALIDACION_COMERCIAL": DefinicionEtapa("Validación comercial", RESPONSABLE_VENTAS, "VALIDAR_COTIZACION", "Validar cotización", "editar"),

    "AUTORIZACION_DIRECCION": DefinicionEtapa("Autorización de cotización", RESPONSABLE_DIRECCION, "AUTORIZAR_COTIZACION", "Autorizar cotización", "autorizar"),

    "CORRECCION_COTIZACION": DefinicionEtapa("Corrección de cotización", RESPONSABLE_VENTAS, "CORREGIR_COTIZACION", "Corregir cotización", "editar"),

    "ENVIO_CLIENTE": DefinicionEtapa("Envío al cliente", RESPONSABLE_VENTAS, "ENVIAR_CLIENTE", "Enviar cotización al cliente", "enviar"),

    "RESPUESTA_CLIENTE": DefinicionEtapa("Respuesta del cliente", RESPONSABLE_VENTAS, "REGISTRAR_RESPUESTA_CLIENTE", "Registrar respuesta del cliente", "editar"),

    "CONDICION_COMERCIAL": DefinicionEtapa("Condición comercial", RESPONSABLE_VENTAS, "REGISTRAR_CONDICION_COMERCIAL", "Registrar anticipo o condición comercial", "editar"),

    "TRASPASO_PROYECTOS": DefinicionEtapa("Traspaso a Proyectos", RESPONSABLE_VENTAS, "ENTREGAR_PROYECTOS", "Entregar servicio a Proyectos", "enviar"),

    "REQUISICION_PROYECTOS": DefinicionEtapa("Requisición operativa", RESPONSABLE_PROYECTOS, "GENERAR_REQUISICION", "Generar requisición operativa", "crear"),

    "PROGRAMACION_VISITA": DefinicionEtapa("Programación del servicio", RESPONSABLE_DIRECCION, "PROGRAMAR_VISITA", "Programar fecha y personal", "editar"),

    "ENVIO_ALMACEN": DefinicionEtapa("Envío a Almacén", RESPONSABLE_PROYECTOS, "ENVIAR_ALMACEN", "Enviar requisición o visita a Almacén", "enviar"),

    "VALIDACION_ALMACEN": DefinicionEtapa("Validación de materiales", RESPONSABLE_ALMACEN, "VALIDAR_MATERIALES", "Validar materiales", "editar"),

    "DECISION_TECNICA": DefinicionEtapa("Decisión técnica", RESPONSABLE_PROYECTOS, "RESOLVER_DECISIONES", "Resolver y confirmar decisiones técnicas", "editar"),

    "PREPARACION_MATERIALES": DefinicionEtapa("Preparación de materiales", RESPONSABLE_ALMACEN, "PREPARAR_MATERIALES", "Preparar materiales", "editar"),

    "GENERACION_VALE": DefinicionEtapa("Generación de vale", RESPONSABLE_ALMACEN, "GENERAR_VALE", "Generar vale de salida", "crear"),

    "ENTREGA_MATERIAL": DefinicionEtapa("Entrega de material", RESPONSABLE_ALMACEN, "CONFIRMAR_ENTREGA", "Completar evidencias y confirmar entrega", "editar"),

    "TRABAJO_EN_SITIO": DefinicionEtapa("Trabajo en sitio", RESPONSABLE_INSTALADORES, "REGISTRAR_DEVOLUCION", "Registrar devolución al finalizar la visita", "ver"),

    "DEVOLUCION": DefinicionEtapa("Devolución de materiales", RESPONSABLE_ALMACEN, "REGISTRAR_DEVOLUCION", "Registrar devolución", "editar"),

    "CONCILIACION": DefinicionEtapa("Conciliación de materiales", RESPONSABLE_ALMACEN, "CONCILIAR", "Conciliar materiales y compras externas", "editar"),

    "RESOLUCION_INCIDENCIAS": DefinicionEtapa("Resolución de incidencias", RESPONSABLE_ALMACEN, "RESOLVER_CUARENTENA", "Resolver incidencias y cuarentenas", "editar"),

    "RESULTADO_VISITA": DefinicionEtapa("Resultado de visita", RESPONSABLE_PROYECTOS, "DEFINIR_RESULTADO_VISITA", "Definir resultado de la visita", "editar"),

    "SIGUIENTE_VISITA": DefinicionEtapa("Siguiente visita", RESPONSABLE_PROYECTOS, "PREPARAR_SIGUIENTE_VISITA", "Preparar siguiente visita", "crear"),

    "CIERRE_TECNICO": DefinicionEtapa("Cierre técnico", RESPONSABLE_PROYECTOS, "CERRAR_SERVICIO", "Cerrar técnicamente el servicio", "autorizar"),

    "SERVICIO_CONCLUIDO": DefinicionEtapa("Servicio concluido", RESPONSABLE_TERMINADO, "SIN_ACCION", "Servicio concluido"),

    "SERVICIO_CANCELADO": DefinicionEtapa("Servicio cancelado", RESPONSABLE_TERMINADO, "SIN_ACCION", "Servicio cancelado"),

}





ESTADOS_COTIZACION_TERMINALES = {

    Cotizacion.EstadoCotizacion.RECHAZADA,

    Cotizacion.EstadoCotizacion.CANCELADA,

}





def _resolver_cotizacion_vigente(cotizaciones):

    """Prefiere la cotización activa más reciente que aún pueda conducir el flujo.



    No existe hoy una FK de sustitución o una marca explícita de vigencia. Por

    ello se excluyen primero RECHAZADA y CANCELADA; dentro de las restantes se

    usa creación, versión e id como desempate determinista. Si todas terminaron,

    se devuelve la rechazada más reciente para poder explicar el bloqueo; una

    cancelada aislada no se presenta como flujo comercial vigente.

    """

    activas = [item for item in cotizaciones if item.activo]

    no_terminales = [

        item for item in activas if item.estado not in ESTADOS_COTIZACION_TERMINALES

    ]

    clave = lambda item: (item.creado_en, item.version or 0, item.pk)

    if no_terminales:

        return max(no_terminales, key=clave)

    rechazadas = [

        item

        for item in activas

        if item.estado == Cotizacion.EstadoCotizacion.RECHAZADA

    ]

    return max(rechazadas, key=clave) if rechazadas else None





def _conclusion_visita(preparacion):

    conclusiones = [

        getattr(vale, "conclusion_visita", None)

        for vale in preparacion.vales_salida.all()

    ]

    conclusiones = [item for item in conclusiones if item is not None]

    return max(conclusiones, key=lambda item: (item.fecha_conclusion, item.pk), default=None)





def _visita_tiene_instaladores(preparacion):
    return (
        preparacion.instaladores_operativos.exists()
        or preparacion.instaladores_programados.exists()
    )


def _personas_visita(preparacion, *, responsables=True):
    canonicas = list(
        preparacion.instaladores_operativos.all()
        if responsables else preparacion.participantes_operativos.all()
    )
    trabajadores_canonicos = {
        persona.trabajador_id for persona in canonicas if persona.trabajador_id
    }
    legacy = list(
        (preparacion.instaladores_programados if responsables else preparacion.participantes_adicionales)
        .exclude(pk__in=trabajadores_canonicos)
    )
    return canonicas + legacy





def _fecha_y_referencia_etapa(codigo, contexto):

    cotizacion = contexto["cotizacion_vigente"]

    requisicion = contexto["requisicion"]

    visita = contexto["visita_actual"]

    vale = contexto.get("vale_operativo")

    evento_cierre = _evento_operativo_exitoso(
        contexto,
        "SERVICIO_CERRADO",
        entidad_tipo="ventas.ExpedienteServicio",
        entidad_id=contexto["expediente"].pk,
    )

    mapa = {

        "COTIZACION_ELABORACION": (getattr(cotizacion, "creado_en", None), cotizacion),

        "VALIDACION_COMERCIAL": (getattr(cotizacion, "creado_en", None), cotizacion),

        "AUTORIZACION_DIRECCION": (None, cotizacion),

        "CORRECCION_COTIZACION": (None, cotizacion),

        "ENVIO_CLIENTE": (getattr(cotizacion, "fecha_aprobacion", None), cotizacion),

        "RESPUESTA_CLIENTE": (getattr(cotizacion, "fecha_envio", None), cotizacion),

        "CONDICION_COMERCIAL": (None, cotizacion),

        "TRASPASO_PROYECTOS": (None, cotizacion),

        "REQUISICION_PROYECTOS": (getattr(cotizacion, "fecha_envio_proyectos", None), cotizacion),

        "PROGRAMACION_VISITA": (getattr(visita, "creado_en", None), visita),

        "ENVIO_ALMACEN": (getattr(visita, "fecha_programacion", None), visita),

        "VALIDACION_ALMACEN": (getattr(requisicion, "fecha_envio_almacen", None), requisicion),

        "DECISION_TECNICA": (getattr(requisicion, "fecha_resultado_almacen_enviado", None), requisicion),

        "PREPARACION_MATERIALES": (getattr(visita, "fecha_inicio", None) or getattr(visita, "fecha_solicitud", None), visita),

        "GENERACION_VALE": (getattr(visita, "fecha_lista_entrega", None), visita),

        "ENTREGA_MATERIAL": (getattr(vale, "fecha_generacion", None), vale),

        "TRABAJO_EN_SITIO": (getattr(vale, "fecha_entrega", None), vale),

        "DEVOLUCION": (getattr(vale, "fecha_entrega", None), vale),

        "CONCILIACION": (getattr(vale, "fecha_entrega", None), vale),

        "RESOLUCION_INCIDENCIAS": (None, visita),

        "RESULTADO_VISITA": (getattr(vale, "fecha_visita_terminada", None), visita),

        "SIGUIENTE_VISITA": (getattr(contexto.get("conclusion_actual"), "fecha_conclusion", None), visita),

        "CIERRE_TECNICO": (getattr(contexto.get("conclusion_actual"), "fecha_conclusion", None), visita),

        "SERVICIO_CONCLUIDO": (
            getattr(evento_cierre, "ocurrido_en", None),
            contexto["expediente"],
        ),

        "SERVICIO_CANCELADO": (None, contexto["expediente"]),

    }

    return mapa.get(codigo, (None, contexto["expediente"]))





def _etapa_operativa(contexto):

    requisicion = contexto["requisicion"]

    visita = contexto["visita_actual"]

    if not requisicion:

        return None

    if not visita:

        return "PROGRAMACION_VISITA"



    conclusion = contexto["conclusion_actual"]

    if conclusion:

        if conclusion.resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:

            return "SIGUIENTE_VISITA"

        return "CIERRE_TECNICO"



    if not visita.fecha_programada or not _visita_tiene_instaladores(visita):

        return "PROGRAMACION_VISITA"

    if visita.fecha_solicitud is None:

        return "ENVIO_ALMACEN"

    if not requisicion.resultado_almacen_enviado:

        return "VALIDACION_ALMACEN"

    if not requisicion.proyectos_reviso_resultado_almacen:

        return "DECISION_TECNICA"



    conciliacion = contexto["conciliacion_visita"]

    if conciliacion["cuarentenas_pendientes"] or any(

        item["incidencia"].estado == IncidenciaDevolucionAlmacen.Estado.ABIERTA

        for item in conciliacion["incidencias"]

    ):

        return "RESOLUCION_INCIDENCIAS"



    vales = list(visita.vales_salida.all())

    vale_pendiente_entrega = next(

        (

            vale

            for vale in vales

            if vale.estado

            in {ValeSalidaAlmacen.Estado.BORRADOR, ValeSalidaAlmacen.Estado.IMPRESO}

        ),

        None,

    )

    contexto["vale_operativo"] = vale_pendiente_entrega

    if vale_pendiente_entrega:

        return "ENTREGA_MATERIAL"

    if not vales:

        if visita.estado == PreparacionServicioAlmacen.Estado.LISTA_ENTREGA:

            return "GENERACION_VALE"

        return "PREPARACION_MATERIALES"



    entregados = [vale for vale in vales if vale.estado == ValeSalidaAlmacen.Estado.ENTREGADO]

    if entregados:

        contexto["vale_operativo"] = entregados[-1]

        hay_regreso = any(vale.devoluciones.exists() for vale in entregados)

        hay_compra_pendiente = any(

            item["compra"].estado == CompraExternaServicio.Estado.PENDIENTE_CONCILIACION

            for item in conciliacion["compras_externas"]

        )

        if not hay_regreso and not hay_compra_pendiente:

            return "TRABAJO_EN_SITIO"

        return "CONCILIACION"

    if not conciliacion["conciliada"]:

        return "CONCILIACION"

    return "RESULTADO_VISITA"





def determinar_etapa_actual(contexto):

    expediente = contexto["expediente"]

    if expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:

        codigo = "SERVICIO_CONCLUIDO"

    elif expediente.estado == ExpedienteServicio.EstadoExpediente.CANCELADO:

        codigo = "SERVICIO_CANCELADO"

    elif contexto["requisicion"]:

        codigo = _etapa_operativa(contexto)

    else:

        cotizacion = contexto["cotizacion_vigente"]

        if not cotizacion:

            codigo = "COTIZACION_ELABORACION"

        elif cotizacion.estado == Cotizacion.EstadoCotizacion.BORRADOR:

            # Una validación comercial terminada todavía pertenece a Ventas;

            # Dirección solo es responsable cuando el estado cambia a revisión.

            codigo = "VALIDACION_COMERCIAL"

        elif cotizacion.estado == Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION:

            codigo = "AUTORIZACION_DIRECCION"

        elif cotizacion.estado == Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA:

            codigo = "CORRECCION_COTIZACION"

        elif cotizacion.estado == Cotizacion.EstadoCotizacion.APROBADA:

            codigo = "ENVIO_CLIENTE"

        elif cotizacion.estado == Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE:

            codigo = "RESPUESTA_CLIENTE"

        elif cotizacion.estado == Cotizacion.EstadoCotizacion.RECHAZADA:

            codigo = "RESPUESTA_CLIENTE"

        elif cotizacion.estado == Cotizacion.EstadoCotizacion.ACEPTADA:

            control = contexto["control_anticipo"]

            liberada = control and control.estado in {

                ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,

                ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,

            }

            if not liberada:

                codigo = "CONDICION_COMERCIAL"

            elif not cotizacion.fecha_envio_proyectos:

                codigo = "TRASPASO_PROYECTOS"

            else:

                codigo = "REQUISICION_PROYECTOS"

        else:

            codigo = "COTIZACION_ELABORACION"



    definicion = ETAPAS[codigo]

    fecha, referencia = _fecha_y_referencia_etapa(codigo, contexto)

    return {

        "codigo": codigo,

        "nombre": definicion.nombre,

        "responsable": definicion.responsable,

        "fecha_inicio": fecha,

        "referencia": referencia,

    }





def determinar_responsable_actual(etapa):

    return etapa["responsable"]





def construir_siguiente_accion(contexto, usuario=None):

    etapa = contexto["etapa_actual"]

    definicion = ETAPAS[etapa["codigo"]]

    accion_codigo = definicion.accion_codigo

    accion_texto = definicion.accion_texto

    permiso = definicion.permiso

    modulo = definicion.responsable

    cotizacion = contexto["cotizacion_vigente"]

    requisicion = contexto["requisicion"]

    if (

        etapa["codigo"] == "VALIDACION_COMERCIAL"

        and cotizacion

        and cotizacion.validada

    ):

        accion_codigo = "ENVIAR_DIRECCION"

        accion_texto = "Enviar cotización a Dirección"

        permiso = "enviar"

    elif etapa["codigo"] == "DECISION_TECNICA" and requisicion:

        pendientes = requisicion.validaciones_almacen.filter(

            requiere_decision_proyectos=True,

            decision_proyectos=ValidacionRequisicionAlmacen.DecisionProyectos.PENDIENTE,

        ).exists()

        if not pendientes:

            accion_codigo = "CONFIRMAR_DECISIONES"

            accion_texto = "Confirmar decisiones técnicas"

            permiso = "autorizar"

    habilitada = False

    if usuario is not None and modulo not in {

        RESPONSABLE_TERMINADO,

        RESPONSABLE_INSTALADORES,

    }:

        habilitada = usuario_tiene_permiso(

            usuario, modulo, permiso

        )

    return {

        "codigo": accion_codigo,

        "texto": accion_texto,

        "modulo_responsable": modulo,

        "url": None,

        "habilitada_para_usuario": habilitada,

    }





def _construir_alertas(contexto):

    alertas = []

    cotizacion = contexto["cotizacion_vigente"]

    requisicion = contexto["requisicion"]

    visita = contexto["visita_actual"]

    if cotizacion and cotizacion.estado == Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA:

        alertas.append({"codigo": "CORRECCION_DIRECCION", "texto": "Dirección solicitó corregir la cotización."})

    if cotizacion and cotizacion.estado == Cotizacion.EstadoCotizacion.RECHAZADA:

        alertas.append({"codigo": "RECHAZO_CLIENTE", "texto": "El cliente rechazó la cotización."})

    if visita and (not visita.fecha_programada or not _visita_tiene_instaladores(visita)):

        alertas.append({"codigo": "VISITA_SIN_PROGRAMACION", "texto": "La visita no tiene programación completa."})

    if requisicion:

        estados_conflicto = {

            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL,

            ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,

            ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO,

            ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA,

            ValidacionRequisicionAlmacen.EstadoValidacion.ENVIAR_A_COMPRAS,

        }

        if requisicion.validaciones_almacen.filter(estado__in=estados_conflicto).exists():

            alertas.append({"codigo": "MATERIAL_CON_INCIDENCIA", "texto": "La requisición contiene faltantes, alternativas o material no disponible."})

        if requisicion.validaciones_almacen.filter(

            requiere_decision_proyectos=True,

            decision_proyectos=ValidacionRequisicionAlmacen.DecisionProyectos.PENDIENTE,

        ).exists():

            alertas.append({"codigo": "DECISION_TECNICA_PENDIENTE", "texto": "Existen decisiones técnicas pendientes."})

    if contexto.get("conciliacion_visita"):

        conciliacion = contexto["conciliacion_visita"]

        if conciliacion["cuarentenas_pendientes"]:

            alertas.append({"codigo": "CUARENTENA_PENDIENTE", "texto": "Existen materiales en cuarentena pendientes de resolver."})

        if any(item["incidencia"].estado == IncidenciaDevolucionAlmacen.Estado.ABIERTA for item in conciliacion["incidencias"]):

            alertas.append({"codigo": "INCIDENCIA_ABIERTA", "texto": "Existen incidencias de devolución abiertas."})

        if any(not item["conciliada"] for item in conciliacion["compras_externas"]):

            alertas.append({"codigo": "COMPRA_EXTERNA_PENDIENTE", "texto": "Existen compras externas pendientes de conciliación."})

        if conciliacion["vales"] and not conciliacion["conciliada"] and contexto["etapa_actual"]["codigo"] in {"CONCILIACION", "RESOLUCION_INCIDENCIAS"}:

            alertas.append({"codigo": "CONCILIACION_PENDIENTE", "texto": "La visita tiene materiales pendientes de conciliación."})

    return alertas





def _referencia_texto(objeto):
    if objeto is None:
        return None

    for atributo in ("folio", "numero", "numero_visita", "pk"):
        valor = getattr(objeto, atributo, None)
        if valor not in (None, ""):
            return str(valor)
    return None


def _crear_hito(
    codigo,
    nombre,
    grupo,
    *,
    fecha=None,
    usuario=None,
    referencia=None,
    confiabilidad=CONFIABILIDAD_ALTA,
    estado=HITO_COMPLETADO,
    detalle=None,
):
    return {
        "codigo": codigo,
        "nombre": nombre,
        "grupo": grupo,
        "estado": estado,
        "fecha": fecha,
        "usuario": usuario,
        "referencia": referencia,
        "referencia_texto": _referencia_texto(referencia),
        "confiabilidad": confiabilidad,
        "detalle": detalle,
    }


def _agregar_hito(lista, *args, **kwargs):
    hito = _crear_hito(*args, **kwargs)
    clave = (
        hito["codigo"],
        type(hito["referencia"]).__name__ if hito["referencia"] is not None else None,
        getattr(hito["referencia"], "pk", None),
        hito["fecha"],
    )
    existentes = {
        (
            item["codigo"],
            type(item["referencia"]).__name__ if item["referencia"] is not None else None,
            getattr(item["referencia"], "pk", None),
            item["fecha"],
        )
        for item in lista
    }
    if clave not in existentes:
        lista.append(hito)


def _evento_operativo_exitoso(contexto, accion, *, entidad_tipo=None, entidad_id=None):
    """Devuelve una coincidencia exacta de la auditoría central ya cargada.

    La auditoría no es retroactiva. Si no existe una coincidencia inequívoca,
    el hito debe conservar la ausencia de fecha en vez de aproximarla con la
    fecha de otro objeto.
    """

    entidad_id = str(entidad_id) if entidad_id is not None else None
    candidatos = [
        evento
        for evento in contexto.get("eventos_operativos", [])
        if evento.accion == accion
        and (entidad_tipo is None or evento.entidad_tipo == entidad_tipo)
        and (entidad_id is None or evento.entidad_id == entidad_id)
    ]
    return max(
        candidatos,
        key=lambda evento: (evento.ocurrido_en, evento.pk),
        default=None,
    )


def construir_hitos(contexto):
    """Construye hitos globales verificables del servicio.

    Los hitos de cada visita viven dentro de ``construir_visitas()`` para no
    mezclar la historia comercial con la logística de visitas sucesivas.
    """

    hitos = []
    expediente = contexto["expediente"]
    cotizacion = contexto["cotizacion_vigente"]
    control = contexto["control_anticipo"]
    requisicion = contexto["requisicion"]

    for site in contexto["site_surveys"]:
        _agregar_hito(
            hitos,
            "SITE_SURVEY_RECIBIDO",
            "Site Survey recibido",
            "RECEPCION",
            fecha=site.recibido_en,
            referencia=site,
        )
        if site.fecha_revision:
            _agregar_hito(
                hitos,
                "SITE_SURVEY_REVISADO",
                "Site Survey revisado",
                "RECEPCION",
                fecha=site.fecha_revision,
                usuario=site.revisado_por,
                referencia=site,
            )

    _agregar_hito(
        hitos,
        "EXPEDIENTE_CREADO",
        "Expediente creado",
        "RECEPCION",
        fecha=expediente.creado_en,
        usuario=expediente.creado_por,
        referencia=expediente,
    )

    if getattr(expediente, "cliente_id", None):
        _agregar_hito(
            hitos,
            "CLIENTE_VINCULADO",
            "Cliente vinculado al servicio",
            "RECEPCION",
            referencia=expediente,
            confiabilidad=CONFIABILIDAD_MEDIA,
            detalle="La vinculación existe, pero no hay una fecha dedicada para este hito.",
        )

    if cotizacion:
        _agregar_hito(
            hitos,
            "COTIZACION_CREADA",
            "Cotización creada",
            "COMERCIAL",
            fecha=cotizacion.creado_en,
            usuario=cotizacion.creada_por,
            referencia=cotizacion,
        )

        if cotizacion.validada:
            _agregar_hito(
                hitos,
                "COTIZACION_VALIDADA",
                "Cotización validada",
                "COMERCIAL",
                fecha=cotizacion.validada_en,
                usuario=cotizacion.validada_por,
                referencia=cotizacion,
            )

        estados_enviada_direccion = {
            Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
            Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
            Cotizacion.EstadoCotizacion.APROBADA,
            Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE,
            Cotizacion.EstadoCotizacion.ACEPTADA,
            Cotizacion.EstadoCotizacion.RECHAZADA,
        }
        if cotizacion.estado in estados_enviada_direccion:
            revision_proyectos = max(
                (
                    revision
                    for revision in cotizacion.revisiones_autorizacion.all()
                    if revision.etapa == RevisionCotizacion.Etapa.PROYECTOS
                    and revision.decision == RevisionCotizacion.Decision.APROBADA
                ),
                key=lambda revision: (revision.creado_en, revision.pk),
                default=None,
            )
            _agregar_hito(
                hitos,
                "COTIZACION_ENVIADA_DIRECCION",
                "Cotización enviada a Dirección",
                "DIRECCION",
                fecha=getattr(revision_proyectos, "creado_en", None),
                usuario=getattr(revision_proyectos, "usuario", None),
                referencia=cotizacion,
                confiabilidad=(
                    CONFIABILIDAD_ALTA if revision_proyectos else CONFIABILIDAD_BAJA
                ),
                detalle=(
                    None
                    if revision_proyectos
                    else "El sistema demuestra que pasó por Dirección, pero no conserva un timestamp histórico dedicado."
                ),
            )

        if cotizacion.estado == Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA:
            correccion_direccion = max(
                (
                    correccion
                    for correccion in cotizacion.correcciones.all()
                    if correccion.etapa_origen == RevisionCotizacion.Etapa.DIRECCION
                ),
                key=lambda correccion: (correccion.solicitada_en, correccion.pk),
                default=None,
            )
            _agregar_hito(
                hitos,
                "CORRECCION_DIRECCION",
                "Dirección solicitó corrección",
                "DIRECCION",
                fecha=getattr(correccion_direccion, "solicitada_en", None),
                usuario=getattr(correccion_direccion, "solicitada_por", None),
                referencia=cotizacion,
                confiabilidad=(
                    CONFIABILIDAD_ALTA if correccion_direccion else CONFIABILIDAD_BAJA
                ),
                detalle=(
                    None
                    if correccion_direccion
                    else "No existe un timestamp histórico estructurado para el ciclo de corrección."
                ),
            )

        if cotizacion.fecha_aprobacion:
            _agregar_hito(
                hitos,
                "COTIZACION_APROBADA",
                "Cotización autorizada por Dirección",
                "DIRECCION",
                fecha=cotizacion.fecha_aprobacion,
                usuario=cotizacion.aprobada_por,
                referencia=cotizacion,
            )

        if cotizacion.fecha_envio:
            _agregar_hito(
                hitos,
                "COTIZACION_ENVIADA_CLIENTE",
                "Cotización enviada al cliente",
                "CLIENTE",
                fecha=cotizacion.fecha_envio,
                usuario=cotizacion.enviada_por,
                referencia=cotizacion,
            )

        if cotizacion.estado in {
            Cotizacion.EstadoCotizacion.ACEPTADA,
            Cotizacion.EstadoCotizacion.RECHAZADA,
        }:
            aceptada = cotizacion.estado == Cotizacion.EstadoCotizacion.ACEPTADA
            evento_respuesta = _evento_operativo_exitoso(
                contexto,
                "COTIZACION_RESPUESTA_CLIENTE",
                entidad_tipo="ventas.Cotizacion",
                entidad_id=cotizacion.pk,
            )
            _agregar_hito(
                hitos,
                "CLIENTE_ACEPTO" if aceptada else "CLIENTE_RECHAZO",
                "Cliente aceptó la cotización" if aceptada else "Cliente rechazó la cotización",
                "CLIENTE",
                fecha=getattr(evento_respuesta, "ocurrido_en", None),
                usuario=getattr(evento_respuesta, "actor_usuario", None),
                referencia=cotizacion,
                confiabilidad=(
                    CONFIABILIDAD_ALTA if evento_respuesta else CONFIABILIDAD_BAJA
                ),
                detalle=(
                    None
                    if evento_respuesta
                    else "La respuesta está registrada en el estado, pero no existe una fecha/usuario dedicados."
                ),
            )

        if control:
            if getattr(control, "fecha_solicitud", None):
                _agregar_hito(
                    hitos,
                    "CONDICION_COMERCIAL_SOLICITADA",
                    "Condición comercial / anticipo solicitado",
                    "COMERCIAL",
                    fecha=control.fecha_solicitud,
                    usuario=getattr(control, "solicitado_por", None),
                    referencia=control,
                    confiabilidad=CONFIABILIDAD_MEDIA,
                )

            if control.estado in {
                ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
                ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
            }:
                no_requiere = (
                    control.estado
                    == ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE
                )
                _agregar_hito(
                    hitos,
                    "CONDICION_COMERCIAL_LIBERADA",
                    "No requiere anticipo / crédito autorizado"
                    if no_requiere
                    else "Anticipo recibido",
                    "COMERCIAL",
                    fecha=getattr(control, "fecha_pago", None),
                    usuario=getattr(control, "registrado_por", None),
                    referencia=control,
                )

        if cotizacion.fecha_envio_proyectos:
            _agregar_hito(
                hitos,
                "SERVICIO_ENTREGADO_PROYECTOS",
                "Servicio entregado a Proyectos",
                "PROYECTOS",
                fecha=cotizacion.fecha_envio_proyectos,
                usuario=cotizacion.enviada_proyectos_por,
                referencia=cotizacion,
            )

    if requisicion:
        _agregar_hito(
            hitos,
            "REQUISICION_GENERADA",
            "Requisición generada",
            "PROYECTOS",
            fecha=requisicion.fecha_generacion,
            usuario=requisicion.generada_por,
            referencia=requisicion,
        )

        if requisicion.fecha_envio_almacen:
            _agregar_hito(
                hitos,
                "REQUISICION_ENVIADA_ALMACEN",
                "Requisición enviada a Almacén",
                "PROYECTOS",
                fecha=requisicion.fecha_envio_almacen,
                referencia=requisicion,
                confiabilidad=CONFIABILIDAD_MEDIA,
                detalle="Existe fecha de envío; la requisición no conserva actor directo para este evento.",
            )

        if requisicion.fecha_resultado_almacen_enviado:
            _agregar_hito(
                hitos,
                "RESULTADO_ALMACEN_ENVIADO",
                "Resultado de Almacén enviado a Proyectos",
                "ALMACEN",
                fecha=requisicion.fecha_resultado_almacen_enviado,
                usuario=requisicion.resultado_almacen_enviado_por,
                referencia=requisicion,
            )

        if requisicion.fecha_revision_resultado_proyectos:
            _agregar_hito(
                hitos,
                "DECISIONES_PROYECTOS_CONFIRMADAS",
                "Decisiones técnicas confirmadas",
                "PROYECTOS",
                fecha=requisicion.fecha_revision_resultado_proyectos,
                usuario=requisicion.resultado_proyectos_revisado_por,
                referencia=requisicion,
            )

    if expediente.estado == ExpedienteServicio.EstadoExpediente.CERRADO:
        evento_cierre = _evento_operativo_exitoso(
            contexto,
            "SERVICIO_CERRADO",
            entidad_tipo="ventas.ExpedienteServicio",
            entidad_id=expediente.pk,
        )
        _agregar_hito(
            hitos,
            "SERVICIO_CONCLUIDO",
            "Servicio técnicamente concluido",
            "CIERRE",
            fecha=getattr(evento_cierre, "ocurrido_en", None),
            usuario=getattr(evento_cierre, "actor_usuario", None),
            referencia=expediente,
            confiabilidad=(
                CONFIABILIDAD_ALTA if evento_cierre else CONFIABILIDAD_BAJA
            ),
            detalle=(
                None
                if evento_cierre
                else "El estado confirma el cierre, pero no existe fecha_cierre ni cerrado_por dedicados."
            ),
        )
    elif expediente.estado == ExpedienteServicio.EstadoExpediente.CANCELADO:
        _agregar_hito(
            hitos,
            "SERVICIO_CANCELADO",
            "Servicio cancelado",
            "CIERRE",
            referencia=expediente,
            confiabilidad=CONFIABILIDAD_BAJA,
            detalle="El estado confirma la cancelación, pero no existe un timestamp dedicado.",
        )

    return hitos


def _construir_hitos_visita(preparacion, conciliacion, conclusion):
    hitos = []

    if preparacion.estado == PreparacionServicioAlmacen.Estado.CANCELADA:
        _agregar_hito(
            hitos,
            "VISITA_CANCELADA",
            f"Visita {preparacion.numero_visita} cancelada",
            "VISITA",
            referencia=preparacion,
            confiabilidad=CONFIABILIDAD_BAJA,
            estado=HITO_CANCELADO,
            detalle="No existe un timestamp dedicado de cancelación en la preparación.",
        )
        return hitos

    _agregar_hito(
        hitos,
        "VISITA_CREADA",
        f"Visita {preparacion.numero_visita} creada",
        "VISITA",
        fecha=preparacion.creado_en,
        usuario=preparacion.solicitada_por,
        referencia=preparacion,
        confiabilidad=CONFIABILIDAD_MEDIA,
    )

    if preparacion.fecha_programacion:
        _agregar_hito(
            hitos,
            "VISITA_PROGRAMADA",
            f"Visita {preparacion.numero_visita} programada",
            "VISITA",
            fecha=preparacion.fecha_programacion,
            usuario=preparacion.programada_por,
            referencia=preparacion,
        )

    if preparacion.fecha_solicitud:
        _agregar_hito(
            hitos,
            "VISITA_ENVIADA_ALMACEN",
            f"Visita {preparacion.numero_visita} enviada a Almacén",
            "VISITA",
            fecha=preparacion.fecha_solicitud,
            usuario=preparacion.solicitada_por,
            referencia=preparacion,
        )

    if preparacion.fecha_inicio:
        _agregar_hito(
            hitos,
            "PREPARACION_INICIADA",
            "Preparación de materiales iniciada",
            "ALMACEN",
            fecha=preparacion.fecha_inicio,
            usuario=preparacion.iniciada_por,
            referencia=preparacion,
        )

    if preparacion.fecha_lista_entrega:
        _agregar_hito(
            hitos,
            "PREPARACION_LISTA",
            "Material listo para entrega",
            "ALMACEN",
            fecha=preparacion.fecha_lista_entrega,
            usuario=preparacion.lista_entrega_por,
            referencia=preparacion,
        )

    for vale in preparacion.vales_salida.all():
        cancelado = vale.estado == ValeSalidaAlmacen.Estado.CANCELADO
        if cancelado:
            continue

        _agregar_hito(
            hitos,
            "VALE_GENERADO",
            f"Vale {vale.folio} generado",
            "ALMACEN",
            fecha=vale.fecha_generacion,
            usuario=vale.generado_por,
            referencia=vale,
        )

        if getattr(vale, "fecha_ultima_impresion", None):
            _agregar_hito(
                hitos,
                "VALE_IMPRESO",
                f"Vale {vale.folio} impreso",
                "ALMACEN",
                fecha=vale.fecha_ultima_impresion,
                referencia=vale,
                confiabilidad=CONFIABILIDAD_MEDIA,
            )

        if vale.fecha_entrega:
            _agregar_hito(
                hitos,
                "MATERIAL_ENTREGADO",
                f"Material entregado - {vale.folio}",
                "ALMACEN",
                fecha=vale.fecha_entrega,
                usuario=vale.entregado_por,
                referencia=vale,
            )

        for devolucion in vale.devoluciones.all():
            _agregar_hito(
                hitos,
                "DEVOLUCION_RECIBIDA",
                f"Devolución #{devolucion.pk} recibida · Vale {vale.folio}",
                "ALMACEN",
                fecha=getattr(devolucion, "fecha_recepcion", None),
                usuario=getattr(devolucion, "recibida_por", None),
                referencia=devolucion,
            )

        if vale.fecha_visita_terminada:
            _agregar_hito(
                hitos,
                "VISITA_LOGISTICA_TERMINADA",
                f"Logística de visita {preparacion.numero_visita} terminada",
                "VISITA",
                fecha=vale.fecha_visita_terminada,
                usuario=vale.visita_terminada_por,
                referencia=vale,
            )

    if conciliacion:
        for item in conciliacion.get("compras_externas", []):
            compra = item.get("compra")
            if compra is None:
                continue
            _agregar_hito(
                hitos,
                "COMPRA_EXTERNA_REGISTRADA",
                "Compra externa registrada",
                "ALMACEN",
                fecha=getattr(compra, "fecha_compra", None),
                usuario=getattr(compra, "registrada_por", None),
                referencia=compra,
            )
            if getattr(compra, "fecha_conciliacion", None):
                _agregar_hito(
                    hitos,
                    "COMPRA_EXTERNA_CONCILIADA",
                    "Compra externa conciliada",
                    "ALMACEN",
                    fecha=compra.fecha_conciliacion,
                    usuario=getattr(compra, "conciliada_por", None),
                    referencia=compra,
                )

        for item in conciliacion.get("incidencias", []):
            incidencia = item.get("incidencia")
            if incidencia is None:
                continue
            _agregar_hito(
                hitos,
                "INCIDENCIA_CREADA",
                "Incidencia de devolución registrada",
                "ALMACEN",
                fecha=getattr(incidencia, "creado_en", None),
                usuario=getattr(incidencia, "creada_por", None),
                referencia=incidencia,
            )
            if getattr(incidencia, "fecha_resolucion", None):
                _agregar_hito(
                    hitos,
                    "INCIDENCIA_RESUELTA",
                    "Incidencia de devolución resuelta",
                    "ALMACEN",
                    fecha=incidencia.fecha_resolucion,
                    usuario=getattr(incidencia, "resuelta_por", None),
                    referencia=incidencia,
                )

        if conciliacion.get("conciliada"):
            _agregar_hito(
                hitos,
                "VISITA_CONCILIADA",
                f"Visita {preparacion.numero_visita} conciliada",
                "VISITA",
                referencia=preparacion,
                confiabilidad=CONFIABILIDAD_MEDIA,
                detalle="La conciliación se deriva del estado actual; no existe un timestamp único de conciliación de visita.",
            )

    if conclusion:
        _agregar_hito(
            hitos,
            "RESULTADO_VISITA",
            "Resultado técnico de visita registrado",
            "PROYECTOS",
            fecha=conclusion.fecha_conclusion,
            usuario=conclusion.registrada_por,
            referencia=conclusion,
            detalle=getattr(conclusion, "get_resultado_display", lambda: None)(),
        )

    return hitos


def _clave_fecha(valor):
    return (
        valor.year,
        valor.month,
        valor.day,
        getattr(valor, "hour", 0),
        getattr(valor, "minute", 0),
        getattr(valor, "second", 0),
        getattr(valor, "microsecond", 0),
    )


def _ultimo_hito_con_fecha(hitos):
    fechados = [item for item in hitos if item.get("fecha") is not None]
    return max(fechados, key=lambda item: _clave_fecha(item["fecha"]), default=None)


def construir_visitas(
    contexto,
    preparaciones,
    *,
    visita_actual=None,
    conciliaciones=None,
):
    conciliaciones = conciliaciones or {}
    resultado = []

    for preparacion in preparaciones:
        cancelada = preparacion.estado == PreparacionServicioAlmacen.Estado.CANCELADA
        conciliacion = (
            conciliaciones.get(preparacion.pk)
            if not cancelada
            else None
        )
        if conciliacion is None and not cancelada:
            conciliacion = obtener_conciliacion_visita(preparacion)

        conclusion = _conclusion_visita(preparacion)
        hitos = _construir_hitos_visita(preparacion, conciliacion, conclusion)

        vales = []
        for vale in preparacion.vales_salida.all():
            vales.append(
                {
                    "vale": vale,
                    "folio": vale.folio,
                    "numero_salida": getattr(vale, "numero_salida", None),
                    "tipo_salida": getattr(vale, "tipo_salida", None),
                    "estado": vale.estado,
                    "cancelado": vale.estado == ValeSalidaAlmacen.Estado.CANCELADO,
                    "fecha_generacion": vale.fecha_generacion,
                    "fecha_entrega": vale.fecha_entrega,
                    "fecha_visita_terminada": vale.fecha_visita_terminada,
                }
            )

        resultado.append(
            {
                "preparacion": preparacion,
                "numero_visita": preparacion.numero_visita,
                "cancelada": cancelada,
                "operativa": bool(
                    visita_actual and preparacion.pk == visita_actual.pk
                ),
                "estado": preparacion.estado,
                "estado_display": preparacion.get_estado_display(),
                "fecha_programada": preparacion.fecha_programada,
                "hora_programada": preparacion.hora_programada,
                "fecha_programacion": preparacion.fecha_programacion,
                "programada_por": preparacion.programada_por,
                "instaladores": _personas_visita(preparacion, responsables=True),
                "participantes_adicionales": _personas_visita(
                    preparacion, responsables=False
                ),
                "vales": vales,
                "conciliacion": conciliacion,
                "conciliada": bool(
                    conciliacion and conciliacion.get("conciliada")
                ),
                "incidencias": (
                    conciliacion.get("incidencias", [])
                    if conciliacion
                    else []
                ),
                "cuarentenas_pendientes": (
                    conciliacion.get("cuarentenas_pendientes", [])
                    if conciliacion
                    else []
                ),
                "compras_externas": (
                    conciliacion.get("compras_externas", [])
                    if conciliacion
                    else []
                ),
                "conclusion": conclusion,
                "resultado": getattr(conclusion, "resultado", None),
                "hitos": hitos,
                "ultimo_movimiento": _ultimo_hito_con_fecha(hitos),
            }
        )

    return resultado


def _ultimo_movimiento_confiable(hitos, visitas):
    candidatos = [item for item in hitos if item.get("fecha") is not None]
    for visita in visitas:
        candidatos.extend(
            item
            for item in visita.get("hitos", [])
            if item.get("fecha") is not None
        )

    ultimo = max(candidatos, key=lambda item: _clave_fecha(item["fecha"]), default=None)
    if ultimo is None:
        return None

    return {
        "codigo": ultimo["codigo"],
        "nombre": ultimo["nombre"],
        "fecha": ultimo["fecha"],
        "usuario": ultimo["usuario"],
        "referencia": ultimo["referencia"],
        "referencia_texto": ultimo["referencia_texto"],
        "grupo": ultimo["grupo"],
        "confiabilidad": ultimo["confiabilidad"],
    }


def obtener_trazabilidad_servicio(expediente, *, usuario=None):

    """Devuelve la situación derivada de un expediente sin modificar datos."""

    if not isinstance(expediente, ExpedienteServicio):

        expediente = ExpedienteServicio.objects.get(pk=expediente)



    site_surveys = list(expediente.site_surveys_entrada.filter(activo=True).order_by("recibido_en", "pk"))

    cotizaciones = list(

        expediente.cotizaciones.select_related(

            "creada_por", "validada_por", "aprobada_por", "enviada_por", "enviada_proyectos_por"

        ).prefetch_related(

            "revisiones_autorizacion__usuario", "correcciones__solicitada_por"

        ).order_by("creado_en", "version", "pk")

    )

    cotizacion_vigente = _resolver_cotizacion_vigente(cotizaciones)

    requisicion = None

    control_anticipo = None

    if cotizacion_vigente:

        requisicion = getattr(cotizacion_vigente, "requisicion_material", None)

        control_anticipo = getattr(cotizacion_vigente, "control_anticipo", None)



    preparaciones = []

    if requisicion:

        preparaciones = list(

            requisicion.preparaciones_almacen.prefetch_related(

                "instaladores_programados",
                "participantes_adicionales",
                "instaladores_operativos__trabajador",
                "instaladores_operativos__personal_externo",
                "participantes_operativos__trabajador",
                "participantes_operativos__personal_externo",

                "vales_salida__detalles__detalles_devolucion",

                "vales_salida__devoluciones",

                "vales_salida__conclusion_visita",

            ).order_by("numero_visita", "pk")

        )

    activas = [
        preparacion
        for preparacion in preparaciones
        if preparacion.estado != PreparacionServicioAlmacen.Estado.CANCELADA
    ]
    visita_actual = max(
        activas,
        key=lambda preparacion: (preparacion.numero_visita, preparacion.pk),
        default=None,
    )

    conciliaciones_por_visita = {
        preparacion.pk: obtener_conciliacion_visita(preparacion)
        for preparacion in activas
    }
    conclusion_actual = _conclusion_visita(visita_actual) if visita_actual else None
    conciliacion_visita = (
        conciliaciones_por_visita.get(visita_actual.pk)
        if visita_actual
        else None
    )
    conciliacion_servicio = obtener_conciliacion_servicio(requisicion) if requisicion else None

    contexto = {

        "expediente": expediente,

        "site_surveys": site_surveys,

        "cotizaciones": cotizaciones,

        "cotizacion_vigente": cotizacion_vigente,

        "control_anticipo": control_anticipo,

        "requisicion": requisicion,

        "visitas": [],

        "visita_actual": visita_actual,

        "conclusion_actual": conclusion_actual,

        "conciliacion_visita": conciliacion_visita,

        "conciliacion_servicio": conciliacion_servicio,

        "eventos_operativos": list(

            EventoOperativo.objects.filter(

                expediente_id=expediente.pk,

                resultado=EventoOperativo.Resultado.EXITOSO,

                accion__in=("COTIZACION_RESPUESTA_CLIENTE", "SERVICIO_CERRADO"),

            ).select_related("actor_usuario")

        ),

        "vale_operativo": None,

    }

    etapa = determinar_etapa_actual(contexto)
    contexto["etapa_actual"] = etapa

    visitas = construir_visitas(
        contexto,
        preparaciones,
        visita_actual=visita_actual,
        conciliaciones=conciliaciones_por_visita,
    )
    contexto["visitas"] = visitas

    hitos = construir_hitos(contexto)
    alertas = _construir_alertas(contexto)
    estado_general = (
        ESTADO_TERMINADO
        if etapa["codigo"] in {"SERVICIO_CONCLUIDO", "SERVICIO_CANCELADO"}
        else ESTADO_REQUIERE_ATENCION
        if alertas
        else ESTADO_EN_PROCESO
    )

    return {
        "tipo_raiz": "EXPEDIENTE",
        "servicio": expediente,
        "site_surveys": site_surveys,
        "cotizacion_vigente": cotizacion_vigente,
        "cotizaciones": cotizaciones,
        "requisicion": requisicion,
        "estado_general": estado_general,
        "etapa_actual": etapa,
        "responsable_actual": determinar_responsable_actual(etapa),
        "responsables_secundarios": [],
        "siguiente_accion": construir_siguiente_accion(contexto, usuario),
        "alertas": alertas,
        "hitos": hitos,
        "visitas": visitas,
        "visita_actual": visita_actual,
        "ultimo_movimiento": _ultimo_movimiento_confiable(hitos, visitas),
        "conciliacion_servicio": conciliacion_servicio,
    }
