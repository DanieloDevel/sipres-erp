from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.db.models import Q
from django.utils import timezone

from apps.sistema.decorators import (
    permiso_cualquier_modulo_required,
    permiso_modulo_required,
)
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)
from apps.ventas.models import RequisicionMaterialVenta

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Q

from .forms import (
    UbicacionAlmacenForm,
    ProductoAlmacenForm,
    ExistenciaAlmacenForm,
)

from .models import (
    AlmacenFisico,
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
)

from .models import (
    ProductoAlmacen,
    ExistenciaAlmacen,
    ValidacionRequisicionAlmacen,
    SugerenciaTomaExistenciaRequisicion,
)

from decimal import Decimal, InvalidOperation
import uuid

from apps.ventas.models import (
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
)

from .models import (
    ProductoAlmacen,
    ExistenciaAlmacen,
    ValidacionRequisicionAlmacen,
    PreparacionServicioAlmacen,
    PreparacionServicioDetalle,
    CorreccionValidacionAlmacen,
)
import unicodedata
from difflib import SequenceMatcher

import unicodedata
from difflib import SequenceMatcher
from decimal import Decimal, InvalidOperation

from django.urls import reverse
from django.db import transaction
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse

from .services import (
    ErrorCierrePreparacion,
    ErrorEntregaAlmacen,
    ErrorReservaMaterial,
    cerrar_preparacion_para_entrega,
    confirmar_entrega_preparacion,
    instaladores_programados_preparacion,
    evidencias_faltantes,
    generar_vale_preparacion,
    generar_salida_adicional_visita,
    ErrorCompraExterna,
    conciliar_compra_externa,
    registrar_compra_externa_directa,
    registrar_impresion_vale,
    ErrorDevolucionAlmacen,
    cantidad_consumida_detalle,
    cantidad_devuelta_detalle,
    cantidad_pendiente_detalle,
    cantidad_perdida_reportada_detalle,
    registrar_devolucion_vale,
    liberar_reservas_detalle,
    reservar_material_detalle,
    cantidad_disponible_devolucion_detalle,
    vale_operativo_preparacion,
    vales_preparacion_terminados,
    ErrorResolucionAlmacen,
    resolver_cuarentena,
    resolver_incidencia,
    ErrorBajaAlmacen, solicitar_baja, generar_formato_baja, cargar_formato_baja, aplicar_baja,
    ErrorConclusionVisita, registrar_conclusion_visita, cerrar_servicio_desde_visita,
    crear_preparacion_siguiente_visita,
    asegurar_preparacion_enviada_almacen,
    enviar_visita_sucesiva_almacen,
    ErrorSolicitudPreparacion,
    preparacion_enviada_almacen,
    ErrorCorreccionDevolucion, solicitar_correccion_devolucion, resolver_correccion_devolucion,
    construir_historial_almacen,
)
from .services.imagenes_productos import asignar_imagenes_referencia_ventas

from .models import (
    DevolucionAlmacenDetalle,
    EvidenciaEntregaAlmacen,
    EvidenciaDevolucionAlmacen,
    ValeSalidaAlmacen,
    CuarentenaAlmacen,
    IncidenciaDevolucionAlmacen,
    BajaAlmacen,
    ConclusionVisitaAlmacen,
    CorreccionDevolucionAlmacen,
    CompraExternaServicio,
)


def asegurar_requisicion_enviada_almacen(requisicion):
    """Impide operar el borrador que Proyectos usa para programar la visita."""
    if requisicion.estado == RequisicionMaterialVenta.EstadoRequisicion.GENERADA:
        raise PermissionDenied(
            "La requisición todavía no fue enviada formalmente a Almacén."
        )


def normalizar_texto_almacen(texto):
    if not texto:
        return ""

    texto = str(texto).lower().strip()

    texto = "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto)
        if unicodedata.category(caracter) != "Mn"
    )

    for caracter in ["-", "_", "/", ".", ",", ":", ";", "(", ")", "[", "]"]:
        texto = texto.replace(caracter, " ")

    return " ".join(texto.split())


def obtener_tokens_almacen(texto):
    texto = normalizar_texto_almacen(texto)

    palabras_ignoradas = {
        "de",
        "del",
        "la",
        "el",
        "los",
        "las",
        "para",
        "por",
        "con",
        "sin",
        "en",
        "un",
        "una",
        "unos",
        "unas",
        "y",
        "o",
        "pieza",
        "piezas",
        "pza",
        "pz",
        "metro",
        "metros",
        "m",
        "servicio",
        "material",
        "equipo",
    }

    return [
        token
        for token in texto.split()
        if token and token not in palabras_ignoradas and len(token) > 1
    ]


def obtener_texto_busqueda_detalle(detalle):
    partes = [
        detalle.descripcion,
        detalle.tipo,
        detalle.unidad,
    ]

    if detalle.producto_cotizable:
        partes.extend(
            [
                getattr(detalle.producto_cotizable, "nombre", ""),
                getattr(detalle.producto_cotizable, "descripcion", ""),
                getattr(detalle.producto_cotizable, "descripcion_cotizacion", ""),
                getattr(detalle.producto_cotizable, "marca", ""),
                getattr(detalle.producto_cotizable, "modelo", ""),
            ]
        )

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def obtener_texto_busqueda_producto_almacen(producto):
    partes = [
        producto.codigo,
        producto.sku,
        producto.codigo_barras,
        producto.nombre,
        producto.descripcion,
        producto.marca,
        producto.modelo,
        producto.numero_parte,
        producto.categoria.nombre if producto.categoria else "",
        producto.unidad.nombre if producto.unidad else "",
    ]

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def calcular_score_producto_para_detalle(detalle, producto):
    texto_detalle = obtener_texto_busqueda_detalle(detalle)
    texto_producto = obtener_texto_busqueda_producto_almacen(producto)

    if not texto_detalle or not texto_producto:
        return Decimal("0.00")

    score = Decimal(str(SequenceMatcher(None, texto_detalle, texto_producto).ratio()))

    tokens_detalle = set(obtener_tokens_almacen(texto_detalle))
    tokens_producto = set(obtener_tokens_almacen(texto_producto))

    if tokens_detalle:
        coincidencias = tokens_detalle.intersection(tokens_producto)
        porcentaje_tokens = Decimal(len(coincidencias)) / Decimal(len(tokens_detalle))
        score += porcentaje_tokens * Decimal("0.35")

    detalle_marca = ""
    detalle_modelo = ""

    if detalle.producto_cotizable:
        detalle_marca = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "marca", "")
        )
        detalle_modelo = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "modelo", "")
        )

    producto_marca = normalizar_texto_almacen(producto.marca)
    producto_modelo = normalizar_texto_almacen(producto.modelo)
    producto_codigo = normalizar_texto_almacen(producto.codigo)

    if detalle_modelo and producto_modelo and detalle_modelo == producto_modelo:
        score += Decimal("0.35")

    if detalle_marca and producto_marca and detalle_marca == producto_marca:
        score += Decimal("0.20")

    if producto_modelo and producto_modelo in texto_detalle:
        score += Decimal("0.25")

    if producto_marca and producto_marca in texto_detalle:
        score += Decimal("0.15")

    if producto_codigo and producto_codigo in texto_detalle:
        score += Decimal("0.30")

    if texto_producto in texto_detalle or texto_detalle in texto_producto:
        score += Decimal("0.20")

    if score > Decimal("1.00"):
        score = Decimal("1.00")

    return score.quantize(Decimal("0.01"))


def buscar_candidatos_almacen_para_detalle(detalle):
    productos = ProductoAlmacen.objects.select_related(
        "categoria",
        "unidad",
        "ubicacion_predeterminada",
    ).filter(activo=True)

    candidatos = []

    for producto in productos:
        score = calcular_score_producto_para_detalle(detalle, producto)

        if score >= Decimal("0.35"):
            candidatos.append(
                {
                    "producto": producto,
                    "score": score,
                    "stock": producto.stock_disponible,
                }
            )

    candidatos.sort(
        key=lambda item: (
            item["score"],
            item["stock"],
        ),
        reverse=True,
    )

    return candidatos


def crear_sugerencias_toma(validacion, producto, cantidad_requerida, tipo_sugerencia):
    SugerenciaTomaExistenciaRequisicion.objects.filter(
        validacion=validacion,
        tipo_sugerencia=tipo_sugerencia,
    ).delete()

    cantidad_pendiente = cantidad_requerida
    cantidad_cubierta = Decimal("0.00")
    cantidad_disponible_total = Decimal("0.00")

    existencias = (
        ExistenciaAlmacen.objects.select_related(
            "producto",
            "ubicacion",
            "ubicacion__almacen",
        )
        .filter(
            producto=producto,
            activo=True,
            cantidad_disponible__gt=0,
            ubicacion__activo=True,
            ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
        )
        .order_by(
            "ubicacion__almacen__empresa",
            "ubicacion__almacen__nombre",
            "ubicacion__nombre",
        )
    )

    for existencia in existencias:
        disponible = existencia.cantidad_disponible or Decimal("0.00")
        cantidad_disponible_total += disponible

        if cantidad_pendiente <= Decimal("0.00"):
            cantidad_tomar = Decimal("0.00")
        else:
            cantidad_tomar = min(disponible, cantidad_pendiente)

        cantidad_despues = disponible - cantidad_tomar

        if cantidad_tomar > Decimal("0.00"):
            SugerenciaTomaExistenciaRequisicion.objects.create(
                validacion=validacion,
                existencia=existencia,
                tipo_sugerencia=tipo_sugerencia,
                cantidad_disponible_antes=disponible,
                cantidad_sugerida_tomar=cantidad_tomar,
                cantidad_disponible_despues=cantidad_despues,
            )

            cantidad_cubierta += cantidad_tomar
            cantidad_pendiente -= cantidad_tomar

    return cantidad_disponible_total, cantidad_cubierta


def limpiar_sugerencias_validacion(validacion):
    validacion.sugerencias_toma.all().delete()


def aplicar_prevalidacion_automatica_detalle(detalle):

    validacion = detalle.validacion_almacen

    cantidad_requerida = detalle.cantidad_requerida or Decimal("0.00")

    # ============================================================
    # VALIDACIÓN AJUSTADA MANUALMENTE
    #
    # Conservamos el producto elegido por el almacenista,
    # pero SIEMPRE refrescamos la existencia real mientras
    # la requisición siga abierta en Almacén.
    # ============================================================

    if validacion.validado_por and not validacion.prevalidado_automaticamente:

        validacion.cantidad_requerida = cantidad_requerida

        limpiar_sugerencias_validacion(validacion)

        # ========================================================
        # PRODUCTO EXACTO ELEGIDO MANUALMENTE
        # ========================================================

        if validacion.producto_exacto:

            disponible_total, cubierta = crear_sugerencias_toma(
                validacion=validacion,
                producto=validacion.producto_exacto,
                cantidad_requerida=cantidad_requerida,
                tipo_sugerencia=(
                    SugerenciaTomaExistenciaRequisicion.TipoSugerencia.EXACTO
                ),
            )

            validacion.cantidad_disponible_exacta = disponible_total

            validacion.cantidad_disponible_alternativa = Decimal("0.00")

            validacion.cantidad_cubierta = cubierta

            validacion.producto_requiere_alta = False

            if disponible_total >= cantidad_requerida:

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
                )

                validacion.cantidad_cubierta = cantidad_requerida

                validacion.mensaje_autovalidacion = (
                    "La existencia fue actualizada con el "
                    "inventario actual. El producto seleccionado "
                    "ya cubre completamente la cantidad requerida."
                )

            elif disponible_total > Decimal("0.00"):

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL
                )

                validacion.cantidad_cubierta = disponible_total

                validacion.mensaje_autovalidacion = (
                    "La existencia fue actualizada con el "
                    "inventario actual. Hay material disponible, "
                    "pero todavía no cubre toda la cantidad requerida."
                )

            else:

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
                )

                validacion.cantidad_cubierta = Decimal("0.00")

                validacion.mensaje_autovalidacion = (
                    "El producto seleccionado continúa registrado, "
                    "pero actualmente no tiene existencia disponible."
                )

        # ========================================================
        # ALTERNATIVA ELEGIDA MANUALMENTE
        # ========================================================

        elif validacion.producto_alternativo:

            disponible_total, cubierta = crear_sugerencias_toma(
                validacion=validacion,
                producto=validacion.producto_alternativo,
                cantidad_requerida=cantidad_requerida,
                tipo_sugerencia=(
                    SugerenciaTomaExistenciaRequisicion.TipoSugerencia.ALTERNATIVA
                ),
            )

            validacion.cantidad_disponible_exacta = Decimal("0.00")

            validacion.cantidad_disponible_alternativa = disponible_total

            validacion.cantidad_cubierta = cubierta

            validacion.producto_requiere_alta = False

            if disponible_total > Decimal("0.00"):

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
                )

                validacion.requiere_decision_proyectos = True

                validacion.mensaje_autovalidacion = (
                    "La existencia de la alternativa seleccionada "
                    "fue actualizada con el inventario actual."
                )

            else:

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
                )

                validacion.cantidad_cubierta = Decimal("0.00")

                validacion.mensaje_autovalidacion = (
                    "La alternativa seleccionada continúa "
                    "registrada, pero actualmente no tiene "
                    "existencia disponible."
                )

        # ========================================================
        # AJUSTE MANUAL SIN PRODUCTO
        #
        # Se conserva el criterio del almacenista.
        # ========================================================

        else:

            validacion.cantidad_disponible_exacta = Decimal("0.00")

            validacion.cantidad_disponible_alternativa = Decimal("0.00")

            validacion.cantidad_cubierta = Decimal("0.00")

        # Sigue siendo un ajuste manual.
        # No debe convertirse en prevalidación automática.
        validacion.prevalidado_automaticamente = False

        validacion.save()

        return validacion

    # ============================================================
    # PREVALIDACIÓN COMPLETAMENTE AUTOMÁTICA
    # ============================================================

    limpiar_sugerencias_validacion(validacion)
    producto_relacionado = None

    if detalle.producto_cotizable:
        producto_relacionado = getattr(
            detalle.producto_cotizable,
            "producto_almacen_relacionado",
            None,
        )

        if producto_relacionado and not producto_relacionado.activo:
            producto_relacionado = None

    candidatos = buscar_candidatos_almacen_para_detalle(detalle)

    producto_exacto = producto_relacionado
    alternativas = []

    for candidato in candidatos:
        producto = candidato["producto"]
        score = candidato["score"]

        if producto_relacionado and producto.pk == producto_relacionado.pk:
            continue

        if score >= Decimal("0.90") and producto_exacto is None:
            producto_exacto = producto
        elif score >= Decimal("0.45"):
            alternativas.append(producto)

    validacion.cantidad_requerida = cantidad_requerida
    validacion.producto_exacto = None
    validacion.producto_alternativo = None
    validacion.cantidad_disponible_exacta = Decimal("0.00")
    validacion.cantidad_disponible_alternativa = Decimal("0.00")
    validacion.cantidad_cubierta = Decimal("0.00")
    validacion.producto_requiere_alta = False
    validacion.requiere_decision_proyectos = False
    validacion.prevalidado_automaticamente = True
    validacion.validado_por = None

    if producto_exacto:
        disponible_total, cubierta = crear_sugerencias_toma(
            validacion=validacion,
            producto=producto_exacto,
            cantidad_requerida=cantidad_requerida,
            tipo_sugerencia=SugerenciaTomaExistenciaRequisicion.TipoSugerencia.EXACTO,
        )

        validacion.producto_exacto = producto_exacto
        validacion.cantidad_disponible_exacta = disponible_total
        validacion.cantidad_cubierta = cubierta

        if disponible_total >= cantidad_requerida:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
            )

            if producto_relacionado:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto relacionado directamente entre Ventas y Almacén "
                    "con existencia suficiente. La tabla de ubicaciones muestra de dónde "
                    "se puede tomar y cuánto quedaría disponible."
                )
            else:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto exacto en almacén con existencia suficiente. "
                    "La tabla de ubicaciones muestra de dónde se puede tomar y cuánto quedaría disponible."
                )

        elif disponible_total > Decimal("0.00"):
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL
            )

            if producto_relacionado:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto relacionado directamente entre Ventas y Almacén, "
                    "pero la existencia disponible no cubre la cantidad requerida. "
                    "Se debe abastecer la cantidad faltante."
                )
            else:
                validacion.mensaje_autovalidacion = (
                    "Se encontró producto exacto en almacén, pero la existencia disponible no cubre "
                    "la cantidad requerida. Se debe abastecer la cantidad faltante."
                )

        else:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )

            if producto_relacionado:
                validacion.mensaje_autovalidacion = (
                    "El producto relacionado directamente entre Ventas y Almacén existe, "
                    "pero no tiene existencia disponible. Se debe solicitar abastecimiento."
                )
            else:
                validacion.mensaje_autovalidacion = (
                    "El producto parece estar dado de alta en almacén, pero no tiene existencia disponible. "
                    "Se debe solicitar abastecimiento."
                )

    elif alternativas:
        alternativa_con_stock = None
        alternativa_sin_stock = alternativas[0]

        for producto in alternativas:
            if producto.stock_disponible > Decimal("0.00"):
                alternativa_con_stock = producto
                break

        if alternativa_con_stock:
            disponible_total, cubierta = crear_sugerencias_toma(
                validacion=validacion,
                producto=alternativa_con_stock,
                cantidad_requerida=cantidad_requerida,
                tipo_sugerencia=SugerenciaTomaExistenciaRequisicion.TipoSugerencia.ALTERNATIVA,
            )

            validacion.producto_alternativo = alternativa_con_stock
            validacion.cantidad_disponible_alternativa = disponible_total
            validacion.cantidad_cubierta = cubierta
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
            )
            validacion.requiere_decision_proyectos = True
            validacion.mensaje_autovalidacion = (
                "No se encontró producto exacto con coincidencia suficiente, pero se encontró "
                "un producto parecido con existencia. Proyectos debe decidir si acepta la alternativa."
            )

        else:
            validacion.producto_alternativo = alternativa_sin_stock
            validacion.cantidad_disponible_alternativa = Decimal("0.00")
            validacion.cantidad_cubierta = Decimal("0.00")
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )
            validacion.mensaje_autovalidacion = (
                "Se encontraron productos parecidos dados de alta, pero ninguno tiene existencia disponible. "
                "Se debe abastecer o comprar el material requerido."
            )

    else:
        validacion.estado = ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
        validacion.producto_requiere_alta = True
        validacion.cantidad_cubierta = Decimal("0.00")
        validacion.mensaje_autovalidacion = (
            "No se encontró producto exacto ni producto parecido dado de alta en almacén. "
            "Puede tratarse de una primera compra; se recomienda dar de alta el producto y enviarlo a Compras."
        )

    validacion.observaciones_almacen = validacion.mensaje_autovalidacion
    validacion.save()

    return validacion


def prevalidar_requisicion_automaticamente(requisicion):
    detalles = obtener_o_crear_validaciones_requisicion(requisicion)

    for detalle in detalles:
        aplicar_prevalidacion_automatica_detalle(detalle)

    actualizar_estado_requisicion_por_validaciones(requisicion)

    return detalles


@transaction.atomic
def generar_preparacion_servicio(requisicion, usuario):
    """
    Genera la preparación física de una requisición cuya revisión
    ya fue completamente resuelta por Proyectos.

    Es idempotente:
    - crea o recupera únicamente la preparación de la visita inicial;
    - si se vuelve a ejecutar, no duplica partidas;
    - no sobrescribe ajustes hechos posteriormente por Almacén.
    """

    requisicion = RequisicionMaterialVenta.objects.select_for_update().get(
        pk=requisicion.pk
    )

    # ============================================================
    # VALIDACIONES PREVIAS
    # ============================================================

    if not requisicion.resultado_almacen_enviado:
        raise ValueError("Almacén todavía no ha enviado el resultado de la revisión.")

    if not requisicion.proyectos_reviso_resultado_almacen:
        raise ValueError("Proyectos todavía no termina de revisar todas las partidas.")

    estados_preparables = [
        RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
        RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
    ]

    if requisicion.estado not in estados_preparables:
        raise ValueError(
            "La requisición todavía no está lista para generar una preparación."
        )

    # ============================================================
    # PREPARACIÓN PRINCIPAL
    # ============================================================

    preparacion, creada = PreparacionServicioAlmacen.objects.get_or_create(
        requisicion=requisicion,
        numero_visita=1,
        defaults={
            "estado": PreparacionServicioAlmacen.Estado.EN_PREPARACION,
            "iniciada_por": usuario,
            "fecha_inicio": timezone.now(),
        },
    )

    # Si por alguna razón ya existía pero todavía estaba PENDIENTE,
    # el primer acceso a preparación la inicia.
    if preparacion.estado == PreparacionServicioAlmacen.Estado.PENDIENTE:
        preparacion.estado = PreparacionServicioAlmacen.Estado.EN_PREPARACION
        preparacion.iniciada_por = preparacion.iniciada_por or usuario
        preparacion.fecha_inicio = preparacion.fecha_inicio or timezone.now()

        preparacion.save(
            update_fields=[
                "estado",
                "iniciada_por",
                "fecha_inicio",
                "actualizado_en",
            ]
        )

    # ============================================================
    # VALIDACIONES DE ALMACÉN / DECISIONES DE PROYECTOS
    # ============================================================

    validaciones = ValidacionRequisicionAlmacen.objects.select_related(
        "detalle_requisicion",
        "producto_exacto",
        "producto_alternativo",
    ).filter(
        requisicion=requisicion,
        detalle_requisicion__activo=True,
    )

    validaciones_por_detalle = {
        validacion.detalle_requisicion_id: validacion for validacion in validaciones
    }

    detalles_requisicion = requisicion.detalles.filter(activo=True).order_by(
        "partida", "id"
    )

    for detalle in detalles_requisicion:

        validacion = validaciones_por_detalle.get(detalle.pk)

        if not validacion:
            raise ValueError(
                f"La partida {detalle.partida} no tiene validación de Almacén."
            )

        decision = validacion.decision_proyectos

        if decision == ValidacionRequisicionAlmacen.DecisionProyectos.PENDIENTE:
            raise ValueError(
                f"La partida {detalle.partida} todavía no tiene decisión de Proyectos."
            )

        cantidad_cotizada = detalle.cantidad_requerida or Decimal("0.00")

        cantidad_cubierta = validacion.cantidad_cubierta or Decimal("0.00")

        cantidad_objetivo = cantidad_cotizada

        producto = None

        estado_detalle = PreparacionServicioDetalle.Estado.PENDIENTE

        D = ValidacionRequisicionAlmacen.DecisionProyectos

        # ========================================================
        # USAR EXISTENCIA ACTUAL
        # ========================================================

        if decision in [
            D.USAR_EXISTENCIA,
            # Compatibilidad histórica
            D.SIN_ACCION,
        ]:

            producto = validacion.producto_exacto
            cantidad_objetivo = cantidad_cotizada

            estado_detalle = PreparacionServicioDetalle.Estado.PENDIENTE

        # ========================================================
        # USAR LO DISPONIBLE + COMPRAR FALTANTE
        # ========================================================

        elif decision == D.USAR_PARCIAL_Y_COMPRAR:

            producto = validacion.producto_exacto

            # El objetivo final sigue siendo cubrir todo lo solicitado.
            cantidad_objetivo = cantidad_cotizada

            # Pero Almacén ya puede comenzar con la existencia disponible.
            estado_detalle = PreparacionServicioDetalle.Estado.PARCIAL

        # ========================================================
        # COMPRAR TODO
        #
        # Proyectos decidió NO utilizar la existencia actual.
        # La partida espera el material adquirido.
        # ========================================================

        elif decision == D.COMPRAR_TODO:

            producto = validacion.producto_exacto

            cantidad_objetivo = cantidad_cotizada

            estado_detalle = PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL

        # ========================================================
        # PROYECTOS ACEPTÓ LA ALTERNATIVA
        # ========================================================

        elif decision == D.ACEPTAR_ALTERNATIVA:

            producto = validacion.producto_alternativo

            # No podemos pedir a Almacén que prepare más de lo que
            # realmente fue cubierto por la alternativa.
            cantidad_objetivo = min(
                cantidad_cotizada,
                cantidad_cubierta,
            )

            estado_detalle = PreparacionServicioDetalle.Estado.PENDIENTE

        # ========================================================
        # COMPRAR MATERIAL SOLICITADO
        #
        # No se usa alternativa ni existencia actual.
        # ========================================================

        elif decision in [
            D.COMPRAR_SOLICITADO,
            # Compatibilidad histórica
            D.ENVIAR_A_COMPRAS,
            D.RECHAZAR_ALTERNATIVA,
        ]:

            producto = validacion.producto_exacto

            cantidad_objetivo = cantidad_cotizada

            estado_detalle = PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL

        # ========================================================
        # CONTINUAR SOLO CON LO DISPONIBLE
        #
        # No se compra el faltante.
        # ========================================================

        elif decision == D.CONTINUAR_CON_DISPONIBLE:

            producto = validacion.producto_exacto or validacion.producto_alternativo

            cantidad_objetivo = cantidad_cubierta

            if cantidad_objetivo > Decimal("0.00"):

                estado_detalle = PreparacionServicioDetalle.Estado.PENDIENTE

            else:

                cantidad_objetivo = Decimal("0.00")

                estado_detalle = PreparacionServicioDetalle.Estado.OMITIDO

        # ========================================================
        # CONTINUAR SIN ESTE MATERIAL
        # ========================================================

        elif decision in [
            D.CONTINUAR_SIN_MATERIAL,
            # Compatibilidad histórica
            D.CONTINUAR,
        ]:

            producto = validacion.producto_exacto or validacion.producto_alternativo

            cantidad_objetivo = Decimal("0.00")

            estado_detalle = PreparacionServicioDetalle.Estado.OMITIDO

        # ========================================================
        # SEGURIDAD
        # ========================================================

        else:

            raise ValueError(
                (
                    f"La decisión de Proyectos de la partida "
                    f"{detalle.partida} no puede procesarse: "
                    f"{decision}."
                )
            )
        # ========================================================
        # CREAR PARTIDA DE PREPARACIÓN
        # ========================================================

        PreparacionServicioDetalle.objects.get_or_create(
            preparacion=preparacion,
            detalle_requisicion=detalle,
            defaults={
                "producto": producto,
                "cantidad_cotizada": cantidad_cotizada,
                "cantidad_objetivo": cantidad_objetivo,
                "estado": estado_detalle,
                "observaciones": (
                    validacion.observaciones_proyectos
                    or validacion.observaciones_almacen
                    or None
                ),
            },
        )

    return preparacion, creada


def configurar_estado_operativo_requisicion(requisicion):
    preparaciones = getattr(requisicion, "preparaciones_almacen", None)
    preparacion = (
        preparaciones.filter(
            Q(numero_visita=1) | Q(fecha_solicitud__isnull=False)
        ).order_by("-numero_visita", "-pk").first()
        if preparaciones is not None
        else None
    )
    requisicion.preparacion_operativa = preparacion
    requisicion.vale_operativo = (
        vale_operativo_preparacion(preparacion) if preparacion else None
    )
    if not preparacion:
        return False
    if preparacion.estado == PreparacionServicioAlmacen.Estado.EN_PREPARACION:
        requisicion.asistente_estado, requisicion.asistente_prioridad = "PREPARACION", 1
    elif preparacion.estado == PreparacionServicioAlmacen.Estado.LISTA_ENTREGA:
        requisicion.asistente_estado = (
            "EVIDENCIAS" if requisicion.vale_operativo else "GENERAR_VALE"
        )
        requisicion.asistente_prioridad = 1
    elif preparacion.estado == PreparacionServicioAlmacen.Estado.ENTREGADA:
        vale = requisicion.vale_operativo
        if vale and vale.estado in {
            ValeSalidaAlmacen.Estado.BORRADOR,
            ValeSalidaAlmacen.Estado.IMPRESO,
        }:
            requisicion.asistente_estado, requisicion.asistente_prioridad = "EVIDENCIAS", 1
            return True

        visita_terminada = vales_preparacion_terminados(preparacion)
        compra_externa_pendiente = preparacion.compras_externas.filter(
            estado=CompraExternaServicio.Estado.PENDIENTE_CONCILIACION,
        ).exists()
        if compra_externa_pendiente:
            requisicion.asistente_estado, requisicion.asistente_prioridad = (
                "CONCILIACION_EXTERNA",
                1,
            )
        elif visita_terminada:
            conclusion = (
                ConclusionVisitaAlmacen.objects.filter(
                    vale__preparacion=preparacion,
                )
                .order_by("-pk")
                .first()
            )
            if requisicion.expediente.estado == requisicion.expediente.EstadoExpediente.CERRADO:
                requisicion.asistente_estado, requisicion.asistente_prioridad = "SERVICIO_CERRADO", 9
            elif conclusion and conclusion.resultado == ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA:
                requisicion.asistente_estado, requisicion.asistente_prioridad = "REQUIERE_OTRA_VISITA", 3
            elif conclusion:
                requisicion.asistente_estado, requisicion.asistente_prioridad = "LISTO_CERRAR_SERVICIO", 2
            else:
                requisicion.asistente_estado, requisicion.asistente_prioridad = "VISITA_TERMINADA", 1
        else:
            requisicion.asistente_estado, requisicion.asistente_prioridad = "DEVOLUCION", 2
    else:
        requisicion.asistente_estado, requisicion.asistente_prioridad = "SEGUIMIENTO", 6
    return True


def configurar_seguimiento_requisicion(requisicion):
    """Construye el seguimiento visual sin modificar el estado persistido."""
    etapa_actual = 1

    if requisicion.validaciones_almacen.exists():
        etapa_actual = 2
    if requisicion.resultado_almacen_enviado:
        etapa_actual = 3
    if requisicion.proyectos_reviso_resultado_almacen:
        etapa_actual = 4

    estado_operativo = getattr(requisicion, "asistente_estado", "")
    if estado_operativo in {"DEVOLUCION", "CONCILIACION_EXTERNA"}:
        etapa_actual = 5
    elif estado_operativo in {
        "VISITA_TERMINADA",
        "REQUIERE_OTRA_VISITA",
        "LISTO_CERRAR_SERVICIO",
        "SERVICIO_CERRADO",
    }:
        etapa_actual = 6

    nombres = (
        "Requisición recibida",
        "En revisión de Almacén",
        "Enviada a Proyectos",
        "Proyectos revisó",
        "En sitio / instalación",
        "Visita / servicio terminado",
    )
    requisicion.seguimiento_requisicion = [
        {
            "numero": numero,
            "nombre": nombre,
            "estado": (
                "completada"
                if numero < etapa_actual
                else "actual" if numero == etapa_actual else "pendiente"
            ),
        }
        for numero, nombre in enumerate(nombres, start=1)
    ]


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def orden_preparacion_servicio(request, pk):

    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "resultado_proyectos_revisado_por",
        ),
        pk=pk,
        activo=True,
    )
    asegurar_requisicion_enviada_almacen(requisicion)

    # ============================================================
    # LA ORDEN SOLO EXISTE DESPUÉS DEL CIERRE FORMAL DE PROYECTOS
    # ============================================================

    if not requisicion.resultado_almacen_enviado:

        messages.warning(
            request,
            "Almacén todavía no ha terminado la revisión de esta requisición.",
        )

        return redirect(f"{reverse('almacen:index')}?embed=1")

    if not requisicion.proyectos_reviso_resultado_almacen:

        messages.warning(
            request,
            "Proyectos todavía no ha confirmado sus decisiones.",
        )

        return redirect(f"{reverse('almacen:index')}?embed=1")

    validaciones = list(
        ValidacionRequisicionAlmacen.objects.select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
        )
        .filter(
            requisicion=requisicion,
            detalle_requisicion__activo=True,
        )
        .order_by(
            "detalle_requisicion__partida",
            "detalle_requisicion__id",
        )
    )

    D = ValidacionRequisicionAlmacen.DecisionProyectos

    # ============================================================
    # GRUPOS DE LA ORDEN
    # ============================================================

    preparar_ahora = []
    esperando_compra = []
    omitidos = []

    for validacion in validaciones:

        detalle = validacion.detalle_requisicion

        cantidad_solicitada = detalle.cantidad_requerida or Decimal("0.00")

        cantidad_cubierta = validacion.cantidad_cubierta or Decimal("0.00")

        decision = validacion.decision_proyectos

        producto = None

        cantidad_preparar = Decimal("0.00")
        cantidad_compra = Decimal("0.00")

        # ========================================================
        # USAR EXISTENCIA
        # ========================================================

        if decision in [
            D.USAR_EXISTENCIA,
            # Compatibilidad histórica
            D.SIN_ACCION,
        ]:

            producto = validacion.producto_exacto

            cantidad_preparar = cantidad_solicitada

        # ========================================================
        # USAR DISPONIBLE + COMPRAR FALTANTE
        # ========================================================

        elif decision == D.USAR_PARCIAL_Y_COMPRAR:

            producto = validacion.producto_exacto

            cantidad_preparar = min(
                cantidad_solicitada,
                cantidad_cubierta,
            )

            cantidad_compra = max(
                cantidad_solicitada - cantidad_preparar,
                Decimal("0.00"),
            )

        # ========================================================
        # COMPRAR TODO
        # ========================================================

        elif decision == D.COMPRAR_TODO:

            producto = validacion.producto_exacto

            cantidad_compra = cantidad_solicitada

        # ========================================================
        # USAR ALTERNATIVA
        # ========================================================

        elif decision == D.ACEPTAR_ALTERNATIVA:

            producto = validacion.producto_alternativo

            cantidad_preparar = min(
                cantidad_solicitada,
                cantidad_cubierta,
            )

        # ========================================================
        # COMPRAR PRODUCTO SOLICITADO
        # ========================================================

        elif decision in [
            D.COMPRAR_SOLICITADO,
            # Compatibilidad histórica
            D.ENVIAR_A_COMPRAS,
            D.RECHAZAR_ALTERNATIVA,
        ]:

            producto = validacion.producto_exacto

            cantidad_compra = cantidad_solicitada

        # ========================================================
        # CONTINUAR SOLO CON LO DISPONIBLE
        # ========================================================

        elif decision == D.CONTINUAR_CON_DISPONIBLE:

            producto = validacion.producto_exacto or validacion.producto_alternativo

            cantidad_preparar = min(
                cantidad_solicitada,
                cantidad_cubierta,
            )

        # ========================================================
        # CONTINUAR SIN MATERIAL
        # ========================================================

        elif decision in [
            D.CONTINUAR_SIN_MATERIAL,
            # Compatibilidad histórica
            D.CONTINUAR,
        ]:

            producto = validacion.producto_exacto or validacion.producto_alternativo

        # ========================================================
        # DECISIÓN INVÁLIDA
        # ========================================================

        else:

            messages.error(
                request,
                (
                    f"La partida {detalle.partida} tiene una decisión "
                    "de Proyectos que no puede convertirse en una orden "
                    "de preparación."
                ),
            )

            return redirect(f"{reverse('almacen:index')}?embed=1")

        # ========================================================
        # DATOS COMUNES
        # ========================================================

        item = {
            "validacion": validacion,
            "detalle": detalle,
            "producto": producto,
            "cantidad_solicitada": cantidad_solicitada,
            "cantidad_preparar": cantidad_preparar,
            "cantidad_compra": cantidad_compra,
            "unidad": detalle.unidad or "",
            "decision": decision,
            "decision_label": validacion.get_decision_proyectos_display(),
        }

        # ========================================================
        # PREPARAR AHORA
        # ========================================================

        if cantidad_preparar > Decimal("0.00"):

            preparar_ahora.append(item)

        # ========================================================
        # ESPERANDO COMPRA
        # ========================================================

        if cantidad_compra > Decimal("0.00"):

            esperando_compra.append(item)

        # ========================================================
        # NO SE UTILIZARÁ
        # ========================================================

        if cantidad_preparar <= Decimal("0.00") and cantidad_compra <= Decimal("0.00"):

            omitidos.append(item)

    context = {
        "requisicion": requisicion,
        "preparar_ahora": preparar_ahora,
        "esperando_compra": esperando_compra,
        "omitidos": omitidos,
        "total_materiales": len(validaciones),
        "total_preparar": len(preparar_ahora),
        "total_esperando_compra": len(esperando_compra),
        "total_omitidos": len(omitidos),
    }

    return render(
        request,
        "almacen/preparaciones/orden_preparacion.html",
        context,
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def iniciar_preparacion_servicio(request, pk):

    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
        ),
        pk=pk,
        activo=True,
    )
    asegurar_requisicion_enviada_almacen(requisicion)

    if request.method != "POST":
        return redirect(f"{reverse('almacen:index')}?embed=1")

    try:
        preparacion, creada = generar_preparacion_servicio(
            requisicion,
            request.user,
        )

        resolver_evento_flujo(
            evento="DECISION_PROYECTOS_CONFIRMADA",
            referencia_id=requisicion.pk,
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        )

    except ValueError as exc:
        messages.error(
            request,
            str(exc),
        )

        return redirect(f"{reverse('almacen:index')}?embed=1")

    if creada:
        messages.success(
            request,
            "La preparación del servicio fue iniciada correctamente.",
        )

    else:
        messages.info(
            request,
            "La preparación de este servicio ya había sido iniciada.",
        )

    return redirect(
        f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def preparacion_servicio(request, pk):

    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion",
            "requisicion__cotizacion",
            "requisicion__cliente",
            "requisicion__expediente",
            "iniciada_por",
        ),
        pk=pk,
    )
    asegurar_requisicion_enviada_almacen(preparacion.requisicion)
    try:
        asegurar_preparacion_enviada_almacen(preparacion)
    except ErrorSolicitudPreparacion as exc:
        raise PermissionDenied(str(exc)) from exc
    detalles = list(
        PreparacionServicioDetalle.objects.select_related(
            "detalle_requisicion",
            "producto",
            "producto__unidad",
            "producto__categoria",
            "producto__ubicacion_predeterminada",
            "producto__ubicacion_predeterminada__almacen",
            "agregado_por",
        )
        .prefetch_related(
            "reservas",
            "reservas__existencia",
            "reservas__existencia__ubicacion",
            "reservas__existencia__ubicacion__almacen",
            "producto__existencias",
            "producto__existencias__ubicacion",
            "producto__existencias__ubicacion__almacen",
        )
        .filter(
            preparacion=preparacion,
        )
        .order_by(
            "creado_en",
            "id",
        )
    )

    # ============================================================
    # DATOS OPERATIVOS PARA EL CHECKLIST
    # ============================================================

    estados_preparacion_modificables = {
        PreparacionServicioAlmacen.Estado.PENDIENTE,
        PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        PreparacionServicioAlmacen.Estado.ESPERANDO_MATERIAL,
    }
    preparacion_modificable = (
        preparacion.estado in estados_preparacion_modificables
        and usuario_tiene_permiso(request.user, "ALMACEN", "editar")
    )

    for detalle in detalles:

        producto = detalle.producto

        detalle.cantidad_apartar = detalle.cantidad_objetivo or Decimal("0.00")

        detalle.disponible_actual = Decimal("0.00")
        detalle.cantidad_quedaria = Decimal("0.00")

        detalle.ubicacion_visual = None
        detalle.almacen_visual = None
        detalle.ubicacion_mapa_visual = None

        detalle.reservas_activas_visual = [
            reserva
            for reserva in detalle.reservas.all()
            if reserva.estado == reserva.Estado.ACTIVA
        ]
        detalle.cantidad_reservada_actual = sum(
            (reserva.cantidad for reserva in detalle.reservas_activas_visual),
            Decimal("0.00"),
        )
        detalle.cantidad_pendiente_actual = max(
            detalle.cantidad_apartar - detalle.cantidad_reservada_actual,
            Decimal("0.00"),
        )
        detalle.esta_apartado = detalle.cantidad_apartar > Decimal(
            "0.00"
        ) and detalle.cantidad_pendiente_actual == Decimal("0.00")
        detalle.tiene_reserva_parcial = (
            detalle.cantidad_reservada_actual > Decimal("0.00")
            and not detalle.esta_apartado
        )
        detalle.puede_modificar_reserva = (
            preparacion_modificable
            and detalle.producto_id is not None
            and detalle.estado
            not in {
                PreparacionServicioDetalle.Estado.OMITIDO,
                PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL,
            }
        )

        if producto:

            existencias = [
                existencia
                for existencia in producto.existencias.all()
                if existencia.es_operativa
            ]

            # ========================================================
            # DISPONIBILIDAD TOTAL DEL PRODUCTO
            # ========================================================

            detalle.disponible_actual = sum(
                (existencia.cantidad_disponible or Decimal("0.00"))
                for existencia in existencias
            )

            # ========================================================
            # CANTIDAD LIBRE QUE QUEDARÍA AL APARTAR EL PENDIENTE
            # ========================================================

            detalle.cantidad_quedaria = max(
                detalle.disponible_actual - detalle.cantidad_pendiente_actual,
                Decimal("0.00"),
            )

            # ========================================================
            # UBICACIÓN PRINCIPAL PARA MOSTRAR
            # Primero ubicación predeterminada.
            # Si no existe, toma la primera con stock disponible.
            # ========================================================

            if (
                producto.ubicacion_predeterminada
                and producto.ubicacion_predeterminada.es_operativa
            ):

                detalle.ubicacion_visual = producto.ubicacion_predeterminada.etiqueta_completa
                detalle.ubicacion_mapa_visual = producto.ubicacion_predeterminada

                if producto.ubicacion_predeterminada.almacen:
                    detalle.almacen_visual = (
                        producto.ubicacion_predeterminada.almacen.nombre
                    )

            else:

                existencia_con_stock = next(
                    (
                        existencia
                        for existencia in existencias
                        if (existencia.cantidad_disponible or Decimal("0.00"))
                        > Decimal("0.00")
                    ),
                    None,
                )

                if existencia_con_stock:

                    detalle.ubicacion_visual = existencia_con_stock.ubicacion.etiqueta_completa
                    detalle.ubicacion_mapa_visual = existencia_con_stock.ubicacion

                    if existencia_con_stock.ubicacion.almacen:
                        detalle.almacen_visual = (
                            existencia_con_stock.ubicacion.almacen.nombre
                        )

        # ============================================================
        # TEXTO DE ORIGEN
        # ============================================================

        detalle.origen_visual = detalle.get_origen_display()

        # ============================================================
        # TIPO OPERATIVO
        # ============================================================

        if producto:

            detalle.tipo_control_visual = producto.get_tipo_control_display()

        else:

            detalle.tipo_control_visual = "Sin producto relacionado"

    total_partidas = len(detalles)

    total_apartadas = sum(
        1
        for detalle in detalles
        if detalle.estado == PreparacionServicioDetalle.Estado.APARTADO
    )

    total_pendientes_material = sum(
        1
        for detalle in detalles
        if detalle.estado == PreparacionServicioDetalle.Estado.PENDIENTE_MATERIAL
    )

    total_omitidas = sum(
        1
        for detalle in detalles
        if detalle.estado == PreparacionServicioDetalle.Estado.OMITIDO
    )

    detalles_operativos = [
        detalle
        for detalle in detalles
        if detalle.estado != PreparacionServicioDetalle.Estado.OMITIDO
    ]
    detalles_bloqueantes_cierre = [
        detalle
        for detalle in detalles_operativos
        if (
            detalle.estado != PreparacionServicioDetalle.Estado.APARTADO
            or not detalle.esta_apartado
        )
    ]
    puede_cerrar_preparacion = (
        preparacion_modificable
        and bool(detalles_operativos)
        and not detalles_bloqueantes_cierre
    )

    vales_salida = list(
        ValeSalidaAlmacen.objects.prefetch_related(
            "instaladores", "evidencias", "detalles"
        )
        .filter(preparacion=preparacion)
        .order_by("-numero_salida", "-pk")
    )
    vale_salida = vale_operativo_preparacion(preparacion)
    faltantes_evidencia = evidencias_faltantes(vale_salida) if vale_salida else []
    evidencias_entrega = {}
    if vale_salida:
        for evidencia in vale_salida.evidencias.all():
            evidencias_entrega[evidencia.tipo] = evidencia
    instaladores_programados = instaladores_programados_preparacion(preparacion)
    compras_externas = list(
        preparacion.compras_externas.select_related(
            "producto", "existencia_destino__ubicacion"
        ).all()
    )

    productos_agregables = (
        ProductoAlmacen.objects.select_related(
            "categoria",
            "unidad",
            "ubicacion_predeterminada",
            "ubicacion_predeterminada__almacen",
        )
        .prefetch_related(
            "existencias",
            "existencias__ubicacion",
            "existencias__ubicacion__almacen",
        )
        .filter(
            activo=True,
        )
        .order_by(
            "nombre",
        )
    )

    for producto in productos_agregables:

        existencias = [
            existencia
            for existencia in producto.existencias.all()
            if existencia.es_operativa
        ]

        producto.disponible_visual = sum(
            (existencia.cantidad_disponible or Decimal("0.00"))
            for existencia in existencias
        )

        producto.ubicacion_visual = None

        if (
            producto.ubicacion_predeterminada
            and producto.ubicacion_predeterminada.es_operativa
        ):

            producto.ubicacion_visual = producto.ubicacion_predeterminada.etiqueta_completa

        else:

            existencia_con_stock = next(
                (
                    existencia
                    for existencia in existencias
                    if (existencia.cantidad_disponible or Decimal("0.00"))
                    > Decimal("0.00")
                ),
                None,
            )

            if existencia_con_stock:
                producto.ubicacion_visual = existencia_con_stock.ubicacion.etiqueta_completa

    context = {
        "preparacion": preparacion,
        "requisicion": preparacion.requisicion,
        "detalles": detalles,
        "total_partidas": total_partidas,
        "total_apartadas": total_apartadas,
        "total_pendientes_material": total_pendientes_material,
        "total_omitidas": total_omitidas,
        "productos_agregables": productos_agregables,
        "preparacion_modificable": preparacion_modificable,
        "detalles_bloqueantes_cierre": detalles_bloqueantes_cierre,
        "puede_cerrar_preparacion": puede_cerrar_preparacion,
        "vale_salida": vale_salida,
        "vales_salida": vales_salida,
        "faltantes_evidencia": faltantes_evidencia,
        "evidencia_material_actual": evidencias_entrega.get(
            EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO
        ),
        "evidencia_herramienta_actual": evidencias_entrega.get(
            EvidenciaEntregaAlmacen.Tipo.HERRAMIENTA_DETALLE
        ),
        "evidencia_vale_firmado_actual": evidencias_entrega.get(
            EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO
        ),
        "instaladores_programados": instaladores_programados,
        "programacion_vale_completa": bool(preparacion.fecha_programada)
        and bool(instaladores_programados),
        "compras_externas": compras_externas,
    }

    return render(
        request,
        "almacen/preparaciones/detalle.html",
        context,
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def finalizar_preparacion_entrega(request, pk):
    preparacion = get_object_or_404(PreparacionServicioAlmacen, pk=pk)

    try:
        resultado = cerrar_preparacion_para_entrega(preparacion.pk, request.user)

        if resultado.sin_cambios:
            messages.info(
                request,
                "La preparación ya estaba lista para entrega.",
            )
        else:
            messages.success(
                request,
                (
                    f"Preparación cerrada con {resultado.total_partidas} partida(s) "
                    f"y {resultado.total_reservado} unidades reservadas."
                ),
            )
            resolver_evento_flujo(
                evento="VISITA_ADICIONAL_SOLICITADA",
                referencia_id=preparacion.pk,
                modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
            )
            notificar_evento_flujo(
                evento="MATERIAL_LISTO_ENTREGA",
                referencia_id=preparacion.pk,
                titulo="Material listo para entrega",
                mensaje=(
                    f"La visita {preparacion.numero_visita} de "
                    f"{preparacion.requisicion.folio} está preparada."
                ),
                modulo_origen="ALMACEN",
                modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
                tipo=NotificacionSistema.TipoNotificacion.INFO,
                url_destino=(
                    f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}"
                    "?embed=1"
                ),
                tab_id=f"almacen-preparacion-{preparacion.pk}",
                tab_title="Almacén - Material listo",
                tab_icon="bi-box-seam",
            )

    except ErrorCierrePreparacion as error:
        messages.error(request, str(error))

    return redirect(
        f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def confirmar_entrega_servicio(request, pk):

    preparacion = get_object_or_404(
        PreparacionServicioAlmacen,
        pk=pk,
    )

    recibido_por_nombre = request.POST.get(
        "recibido_por_nombre",
        "",
    ).strip()

    observaciones = request.POST.get(
        "observaciones",
        "",
    ).strip()

    try:

        resultado = confirmar_entrega_preparacion(
            preparacion_id=preparacion.pk,
            usuario=request.user,
            recibido_por_nombre=recibido_por_nombre,
            observaciones=observaciones,
        )

        if resultado.sin_cambios:

            messages.info(
                request,
                (f"La entrega ya había sido confirmada. " f"Vale {resultado.folio}."),
            )

        else:

            messages.success(
                request,
                (
                    f"Entrega confirmada correctamente. "
                    f"Se generó el vale {resultado.folio} "
                    f"con {resultado.total_partidas} partida(s)."
                ),
            )
            resolver_evento_flujo(
                evento="MATERIAL_LISTO_ENTREGA",
                referencia_id=preparacion.pk,
                modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
            )
            notificar_evento_flujo(
                evento="MATERIAL_ENTREGADO",
                referencia_id=preparacion.pk,
                titulo="Material entregado a instaladores",
                mensaje=(
                    f"La visita {preparacion.numero_visita} de "
                    f"{preparacion.requisicion.folio} está en sitio / instalación."
                ),
                modulo_origen="ALMACEN",
                modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
                tipo=NotificacionSistema.TipoNotificacion.INFO,
                url_destino=(
                    f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}"
                    "?embed=1"
                ),
                tab_id=f"almacen-entrega-{preparacion.pk}",
                tab_title="Almacén - Entrega confirmada",
                tab_icon="bi-truck",
            )

    except ErrorEntregaAlmacen as error:

        messages.error(
            request,
            str(error),
        )

    return redirect(
        f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def generar_vale_salida(request, pk):
    try:
        vale, existente = generar_vale_preparacion(
            pk,
            request.user,
            request.POST.get("observaciones"),
        )
        if existente:
            messages.info(request, f"El vale {vale.folio} ya estaba generado.")
        return redirect("almacen:imprimir_vale_salida", vale_id=vale.pk)
    except (ErrorEntregaAlmacen, ValueError) as error:
        messages.error(request, str(error))
        return redirect(f"{reverse('almacen:preparacion_servicio', args=[pk])}?embed=1")


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def generar_salida_adicional(request, pk):

    producto_ids = request.POST.getlist(
        "producto_id"
    )

    cantidades = request.POST.getlist(
        "cantidad"
    )

    if len(producto_ids) != len(cantidades):

        messages.error(
            request,
            "La lista de materiales recibida no es válida.",
        )

        return redirect(
            f"{reverse('almacen:material_urgente_servicio', args=[pk])}?embed=1"
        )

    partidas = []

    for producto_id, cantidad in zip(
        producto_ids,
        cantidades,
    ):

        if not producto_id and not cantidad:
            continue

        partidas.append(
            {
                "producto_id": producto_id,
                "cantidad": cantidad,
            }
        )

    try:

        vale = generar_salida_adicional_visita(
            preparacion_id=pk,
            usuario=request.user,
            partidas=partidas,
            observaciones=request.POST.get(
                "observaciones"
            ),
        )

        messages.success(
            request,
            (
                f"Se generó el vale adicional {vale.folio} "
                f"con {vale.detalles.count()} partida(s). "
                "Ahora imprime el vale y registra sus evidencias "
                "antes de confirmar la entrega."
            ),
        )

        return redirect(
            f"{reverse('almacen:material_urgente_servicio', args=[pk])}?embed=1"
        )

    except (
        ErrorEntregaAlmacen,
        ValueError,
    ) as error:

        messages.error(
            request,
            str(error),
        )

        return redirect(
            f"{reverse('almacen:material_urgente_servicio', args=[pk])}?embed=1"
        )

@login_required
@permiso_modulo_required("ALMACEN", "editar")
def material_urgente_servicio(request, pk):
    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion__cliente", "requisicion__expediente"
        ),
        pk=pk,
        estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
    )
    productos = list(
        ProductoAlmacen.objects.filter(activo=True)
        .select_related("unidad")
        .prefetch_related("existencias")
        .order_by("nombre")
    )
    for producto in productos:
        producto.disponible_visual = sum(
            (existencia.cantidad_disponible or Decimal("0.00"))
            for existencia in producto.existencias.all()
            if existencia.es_operativa
        )
    return render(
        request,
        "almacen/preparaciones/material_urgente.html",
        {
            "preparacion": preparacion,
            "productos": productos,
            "compras_externas": preparacion.compras_externas.select_related(
                "producto", "existencia_destino__ubicacion"
            ).all(),
            "vales_adicionales": preparacion.vales_salida.filter(
                tipo_salida=ValeSalidaAlmacen.TipoSalida.ADICIONAL
            ).order_by("-numero_salida"),
        },
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def compra_externa_servicio(request, pk):
    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion__cliente", "requisicion__expediente"
        ),
        pk=pk,
        estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
    )
    productos = ProductoAlmacen.objects.filter(activo=True).order_by("nombre")
    return render(
        request,
        "almacen/preparaciones/compra_externa.html",
        {
            "preparacion": preparacion,
            "productos": productos,
            "compras_externas": preparacion.compras_externas.select_related(
                "producto", "existencia_destino__ubicacion"
            ).all(),
        },
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def registrar_compra_externa_servicio(request, pk):
    try:
        compra = registrar_compra_externa_directa(
            pk, request.user,
            request.POST.get("descripcion"), request.POST.get("unidad"),
            request.POST.get("cantidad"), request.POST.get("costo_unitario"),
            request.POST.get("motivo"), request.FILES.get("comprobante"),
            request.POST.get("producto_id"), request.POST.get("proveedor"),
        )
        for destino in (
            NotificacionSistema.ModuloDestino.PROYECTOS,
            NotificacionSistema.ModuloDestino.VENTAS,
        ):
            notificar_evento_flujo(
                evento="COMPRA_EXTERNA_SERVICIO_REGISTRADA",
                referencia_id=compra.pk,
                titulo="Compra externa registrada en servicio",
                mensaje=(
                    f"Se compraron {compra.cantidad_comprada} {compra.unidad} de "
                    f"{compra.descripcion} directamente para la visita."
                ),
                modulo_origen="ALMACEN",
                modulo_destino=destino,
                tipo=NotificacionSistema.TipoNotificacion.ALERTA,
                url_destino=f"{reverse('almacen:preparacion_servicio', args=[pk])}?embed=1",
                tab_id=f"almacen-preparacion-{pk}",
                tab_title="Almacén - Compra externa",
                tab_icon="bi-receipt",
            )
        messages.success(request, "Compra externa registrada; queda pendiente de conciliación.")
    except (ErrorCompraExterna, ValueError) as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('almacen:compra_externa_servicio', args=[pk])}?embed=1")


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def conciliar_compra_externa_servicio(request, pk, compra_pk):
    get_object_or_404(
        CompraExternaServicio,
        pk=compra_pk,
        preparacion_id=pk,
    )
    try:
        compra = conciliar_compra_externa(
            compra_pk, request.user,
            request.POST.get("cantidad_utilizada"),
            request.POST.get("cantidad_sobrante"),
            request.POST.get("cantidad_merma"),
            request.POST.get("observaciones"),
            request.FILES.get("evidencia_conciliacion"),
        )
        for destino in (
            NotificacionSistema.ModuloDestino.PROYECTOS,
            NotificacionSistema.ModuloDestino.VENTAS,
        ):
            notificar_evento_flujo(
                evento="COMPRA_EXTERNA_SERVICIO_CONCILIADA",
                referencia_id=compra.pk,
                titulo="Compra externa conciliada",
                mensaje=(
                    f"{compra.descripcion}: utilizado {compra.cantidad_utilizada}, "
                    f"sobrante recibido {compra.cantidad_sobrante_recibida}, "
                    f"merma {compra.cantidad_merma}."
                ),
                modulo_origen="ALMACEN",
                modulo_destino=destino,
                tipo=NotificacionSistema.TipoNotificacion.INFO,
                url_destino=f"{reverse('almacen:preparacion_servicio', args=[pk])}?embed=1",
                tab_id=f"almacen-preparacion-{pk}",
                tab_title="Almacén - Compra externa conciliada",
                tab_icon="bi-check2-circle",
            )
        messages.success(request, "Compra externa conciliada correctamente.")
    except (ErrorCompraExterna, ValueError) as error:
        messages.error(request, str(error))
    if request.GET.get("origen") == "devolucion" and request.GET.get("vale_id"):
        return redirect(
            f"{reverse('almacen:registrar_devolucion', args=[request.GET['vale_id']])}"
            "?embed=1#compras-externas"
        )
    return redirect(f"{reverse('almacen:compra_externa_servicio', args=[pk])}?embed=1")


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def imprimir_vale_salida(request, vale_id):
    vale = get_object_or_404(
        ValeSalidaAlmacen.objects.select_related(
            "preparacion__requisicion__cliente", "generado_por"
        ).prefetch_related(
            "instaladores",
            "detalles__producto",
            "detalles__detalle_preparacion__detalle_requisicion__cotizacion_detalle__producto_cotizable",
        ),
        pk=vale_id,
    )
    registrar_impresion_vale(vale.pk)
    vale.refresh_from_db()
    return render(request, "almacen/vales/salida_imprimir.html", {"vale": vale})


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def cargar_evidencia_entrega(request, vale_id):
    vale = get_object_or_404(ValeSalidaAlmacen, pk=vale_id)
    if vale.estado == ValeSalidaAlmacen.Estado.ENTREGADO:
        messages.error(
            request, "La entrega ya fue confirmada; el expediente está cerrado."
        )
        return redirect(
            f"{reverse('almacen:preparacion_servicio', args=[vale.preparacion_id])}?embed=1"
        )
    tipos_campos = {
        EvidenciaEntregaAlmacen.Tipo.MATERIAL_CONJUNTO: "foto_material",
        EvidenciaEntregaAlmacen.Tipo.HERRAMIENTA_DETALLE: "foto_herramienta",
        EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO: "vale_firmado",
    }
    cargadas = 0
    for tipo, campo in tipos_campos.items():
        for archivo in request.FILES.getlist(campo):
            if archivo.size > 15 * 1024 * 1024:
                messages.error(request, f"{archivo.name} supera el límite de 15 MB.")
                continue
            permitidos = {"image/jpeg", "image/png", "image/webp"}
            if tipo == EvidenciaEntregaAlmacen.Tipo.VALE_FIRMADO:
                permitidos.add("application/pdf")
            if archivo.content_type not in permitidos:
                messages.error(
                    request, f"El formato de {archivo.name} no está permitido."
                )
                continue
            EvidenciaEntregaAlmacen.objects.create(
                vale=vale,
                tipo=tipo,
                archivo=archivo,
                observaciones=request.POST.get("observaciones_evidencia") or None,
                cargada_por=request.user,
            )
            cargadas += 1
    if cargadas:
        messages.success(request, f"Se cargaron {cargadas} evidencia(s).")
    else:
        messages.warning(request, "No se recibió ningún archivo válido.")
    return redirect(
        f"{reverse('almacen:preparacion_servicio', args=[vale.preparacion_id])}?embed=1"
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def registrar_devolucion(request, vale_id):

    vale = get_object_or_404(
        ValeSalidaAlmacen.objects.select_related(
            "preparacion__requisicion__cliente",
            "preparacion__requisicion__cotizacion",
        ).prefetch_related(
            "detalles__producto",
            (
                "detalles__detalle_preparacion__detalle_requisicion"
                "__cotizacion_detalle__producto_cotizable"
            ),
            "detalles__evidencias_devolucion",
            "detalles__detalles_devolucion",
            "detalles__incidencias_devolucion",
            "instaladores",
        ),
        pk=vale_id,
    )

    detalles = list(vale.detalles.all())

    # ============================================================
    # REGISTRAR DEVOLUCIÓN
    # ============================================================

    if request.method == "POST":

        partidas = {}

        for detalle in detalles:

            partidas[detalle.pk] = {
                "cantidad": request.POST.get(
                    f"cantidad_{detalle.pk}",
                    "0",
                ),
                "condicion": request.POST.get(
                    f"condicion_{detalle.pk}",
                    DevolucionAlmacenDetalle.Condicion.BUENO,
                ),
                "observaciones": request.POST.get(
                    f"observaciones_{detalle.pk}",
                    "",
                ),
                "foto": request.FILES.get(f"foto_{detalle.pk}"),
                "confirmacion_perdida": (
                    request.POST.get(f"confirmacion_perdida_{detalle.pk}") == "1"
                ),
            }

        try:

            resultado = registrar_devolucion_vale(
                vale_id=vale.pk,
                usuario=request.user,
                clave_idempotencia=request.POST.get("clave_idempotencia"),
                partidas=partidas,
                observaciones=request.POST.get("observaciones"),
                foto_general=request.FILES.get("foto_general"),
            )

            if resultado.sin_cambios:

                messages.info(
                    request,
                    "Esta devolución ya había sido registrada.",
                )

            else:

                if resultado.total_incidencias:

                    messages.success(
                        request,
                        (
                            "Registro guardado correctamente: "
                            f"{resultado.total_cantidad} unidad(es) "
                            "regresaron físicamente y se generaron "
                            f"{resultado.total_incidencias} "
                            "incidencia(s)."
                        ),
                    )

                else:

                    messages.success(
                        request,
                        (
                            "Devolución registrada correctamente: "
                            f"{resultado.total_cantidad} unidad(es) "
                            "recibidas."
                        ),
                    )

                vale.refresh_from_db(fields=["estado"])
                if vale.estado == ValeSalidaAlmacen.Estado.VISITA_TERMINADA:
                    resolver_evento_flujo(
                        evento="MATERIAL_ENTREGADO",
                        referencia_id=vale.preparacion_id,
                        modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
                    )
                    notificar_evento_flujo(
                        evento="DEVOLUCION_VISITA_COMPLETA",
                        referencia_id=vale.pk,
                        titulo="Devolución de visita registrada",
                        mensaje=(
                            f"El vale {vale.folio} quedó resuelto; Proyectos debe "
                            "concluir la visita."
                        ),
                        modulo_origen="ALMACEN",
                        modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
                        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
                        url_destino=(
                            f"{reverse('almacen:conclusion_visita', args=[vale.pk])}"
                            "?embed=1"
                        ),
                        tab_id=f"proyectos-conclusion-visita-{vale.pk}",
                        tab_title="Proyectos - Concluir visita",
                        tab_icon="bi-flag",
                    )

            # Cada vale conserva su devolución independiente. Cuando la salida
            # actual ya quedó conciliada, continúa con la siguiente salida de
            # esta misma visita para no dejar ocultos los vales adicionales.
            vale.refresh_from_db(fields=["estado"])
            siguiente_vale = None
            if vale.estado == ValeSalidaAlmacen.Estado.VISITA_TERMINADA:
                for candidato in (
                    ValeSalidaAlmacen.objects.filter(
                        preparacion_id=vale.preparacion_id,
                        estado=ValeSalidaAlmacen.Estado.ENTREGADO,
                    )
                    .exclude(pk=vale.pk)
                    .prefetch_related("detalles__detalles_devolucion", "detalles__incidencias_devolucion")
                    .order_by("numero_salida", "pk")
                ):
                    if any(
                        cantidad_disponible_devolucion_detalle(detalle)
                        > Decimal("0.00")
                        for detalle in candidato.detalles.all()
                    ):
                        siguiente_vale = candidato
                        break

            return redirect(
                "almacen:registrar_devolucion",
                vale_id=(siguiente_vale or vale).pk,
            )

        except (
            ErrorDevolucionAlmacen,
            ValueError,
        ) as error:

            messages.error(
                request,
                str(error),
            )

    # ============================================================
    # ESTADO ACTUAL DE CADA PARTIDA
    # ============================================================

    for detalle in detalles:

        detalle.cantidad_devuelta_visual = cantidad_devuelta_detalle(detalle)

        detalle.cantidad_consumida_visual = cantidad_consumida_detalle(detalle)

        detalle.cantidad_disponible_devolucion_visual = (
            cantidad_disponible_devolucion_detalle(detalle)
        )

        detalle.cantidad_perdida_visual = cantidad_perdida_reportada_detalle(detalle)

        detalle.cantidad_pendiente_visual = cantidad_pendiente_detalle(detalle)

        detalle.retorno_resuelto = (
            detalle.cantidad_disponible_devolucion_visual <= Decimal("0.00")
        )

        # --------------------------------------------------------
        # Última evidencia individual existente.
        # Sirve para comparar SALIDA ↔ REGRESO.
        # --------------------------------------------------------

        evidencias = sorted(
            detalle.evidencias_devolucion.all(),
            key=lambda evidencia: (
                evidencia.creado_en,
                evidencia.pk,
            ),
            reverse=True,
        )

        detalle.ultima_evidencia_regreso = evidencias[0] if evidencias else None

        # --------------------------------------------------------
        # Conservar datos si hubo un error de validación.
        # --------------------------------------------------------

        if request.method == "POST":

            detalle.cantidad_form = request.POST.get(
                f"cantidad_{detalle.pk}",
                "0",
            )

            detalle.condicion_form = request.POST.get(
                f"condicion_{detalle.pk}",
                DevolucionAlmacenDetalle.Condicion.BUENO,
            )

            detalle.observaciones_form = request.POST.get(
                f"observaciones_{detalle.pk}",
                "",
            )

            detalle.confirmacion_perdida_form = (
                request.POST.get(f"confirmacion_perdida_{detalle.pk}") == "1"
            )

        else:

            detalle.cantidad_form = "0"

            detalle.condicion_form = DevolucionAlmacenDetalle.Condicion.BUENO

            detalle.observaciones_form = ""

            detalle.confirmacion_perdida_form = False

    # ============================================================
    # RESUMEN
    # ============================================================

    total_entregado = sum(
        (detalle.cantidad or Decimal("0.00") for detalle in detalles),
        Decimal("0.00"),
    )

    total_devuelto = sum(
        (detalle.cantidad_devuelta_visual for detalle in detalles),
        Decimal("0.00"),
    )

    total_perdido = sum(
        (detalle.cantidad_perdida_visual for detalle in detalles),
        Decimal("0.00"),
    )

    total_consumido = sum(
        (detalle.cantidad_consumida_visual for detalle in detalles),
        Decimal("0.00"),
    )

    total_pendiente = sum(
        (detalle.cantidad_pendiente_visual for detalle in detalles),
        Decimal("0.00"),
    )
    total_disponible_devolucion = sum(
        (detalle.cantidad_disponible_devolucion_visual for detalle in detalles),
        Decimal("0.00"),
    )

    vales_visita = list(
        ValeSalidaAlmacen.objects.filter(
            preparacion_id=vale.preparacion_id,
            estado__in=[
                ValeSalidaAlmacen.Estado.ENTREGADO,
                ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
            ],
        )
        .prefetch_related(
            "detalles__detalles_devolucion",
            "detalles__incidencias_devolucion",
        )
        .order_by("numero_salida", "pk")
    )
    for vale_visita in vales_visita:
        vale_visita.es_actual_devolucion = vale_visita.pk == vale.pk
        vale_visita.partidas_devolucion = list(vale_visita.detalles.all())
        vale_visita.cantidad_pendiente_registro = sum(
            (
                cantidad_disponible_devolucion_detalle(detalle)
                for detalle in vale_visita.partidas_devolucion
            ),
            Decimal("0.00"),
        )
        vale_visita.devolucion_resuelta = (
            vale_visita.cantidad_pendiente_registro <= Decimal("0.00")
        )
    compras_externas_visita = list(
        vale.preparacion.compras_externas.select_related(
            "producto", "existencia_destino__ubicacion"
        ).order_by("fecha_compra", "pk")
    )

    return render(
        request,
        "almacen/devoluciones/registrar.html",
        {
            "vale": vale,
            "detalles": detalles,
            "clave_idempotencia": uuid.uuid4(),
            "condiciones_devolucion": (DevolucionAlmacenDetalle.Condicion.choices),
            "total_entregado": total_entregado,
            "total_devuelto": total_devuelto,
            "total_perdido": total_perdido,
            "total_consumido": total_consumido,
            "total_pendiente": total_pendiente,
            "total_disponible_devolucion": total_disponible_devolucion,
            "vales_visita": vales_visita,
            "compras_externas_visita": compras_externas_visita,
        },
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def actualizar_apartado_preparacion(request, pk, detalle_pk):
    detalle = get_object_or_404(
        PreparacionServicioDetalle,
        pk=detalle_pk,
        preparacion_id=pk,
    )
    accion = request.POST.get("accion", "").strip().lower()

    try:
        if accion == "reservar":
            resultado = reservar_material_detalle(detalle.pk, request.user)

            if resultado.sin_cambios:
                messages.info(
                    request,
                    "La partida ya conserva todo el material que puede apartarse.",
                )
            elif resultado.completa:
                messages.success(
                    request,
                    f"Se apartaron {resultado.cantidad_modificada} unidades.",
                )
            else:
                messages.warning(
                    request,
                    (
                        f"Se apartaron {resultado.cantidad_modificada} unidades; "
                        f"faltan {resultado.cantidad_pendiente}."
                    ),
                )

        elif accion == "liberar":
            resultado = liberar_reservas_detalle(detalle.pk, request.user)

            if resultado.sin_cambios:
                messages.info(request, "La partida ya no tenía reservas activas.")
            else:
                messages.success(
                    request,
                    f"Se liberaron {resultado.cantidad_modificada} unidades.",
                )

        else:
            messages.error(request, "La acción de apartado no es válida.")

    except ErrorReservaMaterial as error:
        messages.error(request, str(error))

    return redirect(f"{reverse('almacen:preparacion_servicio', args=[pk])}?embed=1")


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@transaction.atomic
def agregar_elemento_preparacion(request, pk):

    preparacion = get_object_or_404(
        PreparacionServicioAlmacen.objects.select_for_update().select_related(
            "requisicion"
        ),
        pk=pk,
    )
    asegurar_requisicion_enviada_almacen(preparacion.requisicion)
    try:
        asegurar_preparacion_enviada_almacen(preparacion)
    except ErrorSolicitudPreparacion as exc:
        raise PermissionDenied(str(exc)) from exc

    if request.method != "POST":
        return redirect(
            f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
        )

    if preparacion.estado not in {
        PreparacionServicioAlmacen.Estado.PENDIENTE,
        PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        PreparacionServicioAlmacen.Estado.ESPERANDO_MATERIAL,
    }:
        messages.error(
            request,
            "La preparación ya no admite materiales adicionales.",
        )
        return redirect(
            f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
        )

    producto_id = request.POST.get("producto_id", "").strip()

    cantidad = limpiar_decimal_almacen(request.POST.get("cantidad"))

    if not producto_id:

        messages.error(
            request,
            "Selecciona un material o herramienta.",
        )

        return redirect(
            f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
        )

    producto = get_object_or_404(
        ProductoAlmacen,
        pk=producto_id,
        activo=True,
    )

    if cantidad <= Decimal("0.00"):

        messages.error(
            request,
            "La cantidad debe ser mayor a cero.",
        )

        return redirect(
            f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
        )

    # ============================================================
    # EL PRODUCTO DEBE ESTAR CLASIFICADO
    # ============================================================

    if producto.tipo_control == ProductoAlmacen.TipoControl.SIN_CLASIFICAR:

        messages.warning(
            request,
            (
                f"{producto.nombre} todavía no está clasificado "
                "como consumible o herramienta retornable."
            ),
        )

        return redirect(
            f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
        )

    # ============================================================
    # VALIDAR EXISTENCIA ACTUAL
    # ============================================================

    disponible = producto.stock_disponible

    if cantidad > disponible:

        messages.error(
            request,
            (
                f"No hay suficiente existencia de {producto.nombre}. "
                f"Disponible: {disponible}."
            ),
        )

        return redirect(
            f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
        )

    # ============================================================
    # DEFINIR ORIGEN
    # ============================================================

    if producto.tipo_control == ProductoAlmacen.TipoControl.RETORNABLE:

        origen = PreparacionServicioDetalle.Origen.HERRAMIENTA

    else:

        origen = PreparacionServicioDetalle.Origen.EXTRA

    # ============================================================
    # EVITAR DUPLICADOS
    #
    # Si ya estaba agregado como extra/herramienta,
    # simplemente aumentamos la cantidad.
    # ============================================================

    detalle_existente = (
        PreparacionServicioDetalle.objects.select_for_update()
        .filter(
            preparacion=preparacion,
            producto=producto,
            detalle_requisicion__isnull=True,
            origen=origen,
        )
        .first()
    )

    if detalle_existente:

        nueva_cantidad = detalle_existente.cantidad_objetivo + cantidad

        cantidad_ya_reservada = detalle_existente.cantidad_reservada
        capacidad_actual = disponible + cantidad_ya_reservada

        if nueva_cantidad > capacidad_actual:

            messages.error(
                request,
                (
                    f"No puedes agregar esa cantidad. "
                    f"{producto.nombre} permite apartar hasta "
                    f"{capacidad_actual} unidades considerando lo ya reservado."
                ),
            )

            return redirect(
                f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
            )

        detalle_existente.cantidad_objetivo = nueva_cantidad
        detalle_existente.agregado_por = request.user
        detalle_existente.estado = (
            PreparacionServicioDetalle.Estado.PARCIAL
            if cantidad_ya_reservada > Decimal("0.00")
            else PreparacionServicioDetalle.Estado.PENDIENTE
        )

        detalle_existente.save(
            update_fields=[
                "cantidad_objetivo",
                "agregado_por",
                "estado",
                "actualizado_en",
            ]
        )

        messages.success(
            request,
            (f"Se aumentó la cantidad de {producto.nombre} " f"a {nueva_cantidad}."),
        )

    else:

        PreparacionServicioDetalle.objects.create(
            preparacion=preparacion,
            detalle_requisicion=None,
            producto=producto,
            origen=origen,
            cantidad_cotizada=Decimal("0.00"),
            cantidad_objetivo=cantidad,
            estado=PreparacionServicioDetalle.Estado.PENDIENTE,
            agregado_por=request.user,
        )

        if origen == PreparacionServicioDetalle.Origen.HERRAMIENTA:

            texto_tipo = "herramienta"

        else:

            texto_tipo = "material extra"

        messages.success(
            request,
            f"Se agregó {producto.nombre} como {texto_tipo}.",
        )

    return redirect(
        f"{reverse('almacen:preparacion_servicio', args=[preparacion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def almacen_index(request):

    estados_visibles = [
        RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN,
        RequisicionMaterialVenta.EstadoRequisicion.CON_FALTANTES,
        RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES,
        RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
        RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
    ]

    requisiciones = list(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
        )
        .prefetch_related("preparaciones_almacen__vales_salida")
        .filter(
            activo=True,
            estado__in=estados_visibles,
        )
        .order_by(
            "-fecha_envio_almacen",
            "-fecha_generacion",
            "-creado_en",
        )[:30]
    )

    # ============================================================
    # ESTADO OPERATIVO PARA EL ASISTENTE
    # No modifica la BD.
    # ============================================================

    for requisicion in requisiciones:
        if configurar_estado_operativo_requisicion(requisicion):
            continue

        # --------------------------------------------------------
        # 1. ALMACÉN TODAVÍA NO ENVÍA RESULTADO
        # --------------------------------------------------------

        if not requisicion.resultado_almacen_enviado:

            if (
                requisicion.estado
                == RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN
            ):
                requisicion.asistente_estado = "NUEVA"
                requisicion.asistente_prioridad = 1

            else:
                requisicion.asistente_estado = "EN_REVISION"
                requisicion.asistente_prioridad = 2

        # --------------------------------------------------------
        # 2. RESULTADO ENVIADO, PROYECTOS TODAVÍA NO RESPONDE
        # --------------------------------------------------------

        elif not requisicion.proyectos_reviso_resultado_almacen:

            requisicion.asistente_estado = "ESPERANDO_PROYECTOS"
            requisicion.asistente_prioridad = 4

        # --------------------------------------------------------
        # 3. PROYECTOS YA CONFIRMÓ SUS DECISIONES
        # --------------------------------------------------------

        else:

            if requisicion.estado in [
                RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
                RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
            ]:

                requisicion.asistente_estado = "ORDEN_PREPARACION"
                requisicion.asistente_prioridad = 3

            else:

                requisicion.asistente_estado = "PROYECTOS_REVISO"
                requisicion.asistente_prioridad = 6

    # Primero lo que Almacén puede hacer ahora.
    # sorted() conserva el orden por fecha dentro de cada grupo.
    requisiciones.sort(key=lambda r: r.asistente_prioridad)

    # ============================================================
    # CONTADORES
    # ============================================================

    total_nuevas = sum(1 for r in requisiciones if r.asistente_estado == "NUEVA")

    total_en_revision = sum(
        1 for r in requisiciones if r.asistente_estado == "EN_REVISION"
    )

    total_esperando_proyectos = sum(
        1 for r in requisiciones if r.asistente_estado == "ESPERANDO_PROYECTOS"
    )

    total_ordenes_preparacion = sum(
        1 for r in requisiciones if r.asistente_estado == "ORDEN_PREPARACION"
    )

    total_esperando_compra = sum(
        1 for r in requisiciones if r.asistente_estado == "ESPERANDO_COMPRA"
    )

    # "Por atender" conserva el significado actual:
    # solicitudes que todavía necesitan revisión de Almacén.
    total_por_atender = total_nuevas + total_en_revision

    context = {
        "total_por_atender": total_por_atender,
        "total_nuevas": total_nuevas,
        "total_en_revision": total_en_revision,
        "total_esperando_proyectos": total_esperando_proyectos,
        "total_ordenes_preparacion": total_ordenes_preparacion,
        "total_esperando_compra": total_esperando_compra,
        "total_asistente": len(requisiciones),
        "requisiciones_atencion": requisiciones[:6],
        "total_cuarentenas": CuarentenaAlmacen.objects.filter(estado__in=[CuarentenaAlmacen.Estado.PENDIENTE_REVISION, CuarentenaAlmacen.Estado.REPARACION]).count(),
        "total_incidencias_abiertas": IncidenciaDevolucionAlmacen.objects.filter(estado=IncidenciaDevolucionAlmacen.Estado.ABIERTA).count(),
        "total_bajas_pendientes": BajaAlmacen.objects.filter(
            estado__in=[
                BajaAlmacen.Estado.BORRADOR,
                BajaAlmacen.Estado.PENDIENTE_FIRMA,
                BajaAlmacen.Estado.FIRMADA,
            ]
        ).count(),
        "total_correcciones_pendientes": CorreccionDevolucionAlmacen.objects.filter(
            estado=CorreccionDevolucionAlmacen.Estado.SOLICITADA
        ).count(),
    }

    return render(
        request,
        "almacen/index.html",
        context,
    )


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def requisiciones_pendientes(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()

    estados_visibles_almacen = [
        RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
        RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN,
        RequisicionMaterialVenta.EstadoRequisicion.CON_FALTANTES,
        RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES,
        RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
        RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,
    ]

    requisiciones = (
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
        )
        .prefetch_related("preparaciones_almacen__vales_salida")
        .filter(
            activo=True,
            estado__in=estados_visibles_almacen,
        )
        .order_by(
            "-fecha_envio_almacen",
            "-fecha_generacion",
            "-creado_en",
        )
    )

    if estado:
        requisiciones = requisiciones.filter(estado=estado)

    if q:
        requisiciones = requisiciones.filter(
            Q(folio__icontains=q)
            | Q(cotizacion__folio__icontains=q)
            | Q(cliente__nombre_comercial__icontains=q)
            | Q(expediente__folio__icontains=q)
            | Q(cotizacion__asunto__icontains=q)
        )

    requisiciones = list(requisiciones)
    for requisicion in requisiciones:
        configurar_estado_operativo_requisicion(requisicion)
        configurar_seguimiento_requisicion(requisicion)

    context = {
        "requisiciones": requisiciones,
        "q": q,
        "estado": estado,
        "estados_requisicion": RequisicionMaterialVenta.EstadoRequisicion.choices,
    }

    return render(request, "almacen/requisiciones_pendientes.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def productos_index(request):
    q = request.GET.get("q", "").strip()

    productos = (
        ProductoAlmacen.objects.select_related(
            "categoria",
            "unidad",
            "ubicacion_predeterminada",
            "ubicacion_predeterminada__almacen",
        )
        .filter(activo=True)
        .order_by("nombre")
    )

    if q:
        productos = productos.filter(
            Q(codigo__icontains=q)
            | Q(nombre__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
            | Q(numero_parte__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(categoria__nombre__icontains=q)
        )

    productos = asignar_imagenes_referencia_ventas(productos)

    context = {
        "productos": productos,
        "q": q,
    }

    return render(request, "almacen/productos/index.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "crear")
def producto_create(request):
    if request.method == "POST":
        form = ProductoAlmacenForm(
            request.POST,
            request.FILES,
            mostrar_ubicacion_predeterminada=False,
        )

        if form.is_valid():
            producto = form.save(commit=False)
            producto.creado_por = request.user
            producto.actualizado_por = request.user
            producto.save()

            messages.success(request, "Producto de almacén registrado correctamente.")
            return redirect("almacen:productos")
    else:
        form = ProductoAlmacenForm(mostrar_ubicacion_predeterminada=False)

    context = {
        "form": form,
        "titulo": "Nuevo producto de almacén",
        "accion": "Crear producto",
    }

    return render(request, "almacen/productos/form.html", context)


@login_required
@permiso_cualquier_modulo_required(
    [("ALMACEN", "ver"), ("ALMACEN", "crear"), ("ALMACEN", "editar")],
    denegar_con_403=True,
)
def buscar_productos_ajax(request):
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})

    productos = ProductoAlmacen.objects.select_related(
        "categoria", "unidad", "ubicacion_predeterminada"
    ).filter(activo=True)
    for termino in q.split():
        productos = productos.filter(
            Q(codigo__icontains=termino)
            | Q(sku__icontains=termino)
            | Q(codigo_barras__icontains=termino)
            | Q(nombre__icontains=termino)
            | Q(descripcion__icontains=termino)
            | Q(marca__icontains=termino)
            | Q(modelo__icontains=termino)
            | Q(numero_parte__icontains=termino)
            | Q(categoria__nombre__icontains=termino)
        )

    resultados = []
    for producto in productos.order_by("nombre")[:15]:
        resultados.append(
            {
                "id": producto.pk,
                "codigo": producto.codigo or "",
                "nombre": producto.nombre,
                "marca": producto.marca or "",
                "modelo": producto.modelo or "",
                "categoria": producto.categoria.nombre if producto.categoria else "",
                "unidad": producto.unidad.nombre if producto.unidad else "",
                "stock": str(producto.stock_disponible),
            }
        )
    return JsonResponse({"results": resultados})


@login_required
@permiso_cualquier_modulo_required(
    [("ALMACEN", "ver"), ("ALMACEN", "crear"), ("ALMACEN", "editar")],
    denegar_con_403=True,
)
def ubicaciones_almacen_ajax(request, almacen_id):
    almacen = get_object_or_404(
        AlmacenFisico,
        pk=almacen_id,
        activo=True,
        empresa__in=AlmacenFisico.Empresa.values,
    )
    ubicaciones = almacen.ubicaciones.filter(activo=True).order_by(
        "rack", "espacio", "nivel", "nombre"
    )
    return JsonResponse(
        {
            "almacen": {
                "id": almacen.pk,
                "etiqueta": str(almacen),
            },
            "ubicaciones": [
                {
                    "id": ubicacion.pk,
                    "nombre": ubicacion.nombre,
                    "etiqueta": ubicacion.etiqueta_completa,
                    "mapa": ubicacion.clave_mapa_almacen,
                    "zona": ubicacion.clave_zona_mapa,
                    "rack": ubicacion.rack or "",
                    "espacio": ubicacion.espacio,
                    "nivel": ubicacion.nivel,
                    "tiene_mapa": ubicacion.tiene_mapa_rack,
                }
                for ubicacion in ubicaciones
            ],
        }
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def producto_update(request, pk):
    producto = get_object_or_404(
        ProductoAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        form = ProductoAlmacenForm(request.POST, request.FILES, instance=producto)

        if form.is_valid():
            producto = form.save(commit=False)
            producto.actualizado_por = request.user
            producto.save()

            messages.success(request, "Producto de almacén actualizado correctamente.")
            return redirect("almacen:productos")
    else:
        form = ProductoAlmacenForm(instance=producto)

    asignar_imagenes_referencia_ventas([producto])

    context = {
        "form": form,
        "producto": producto,
        "titulo": "Editar producto de almacén",
        "accion": "Actualizar producto",
    }

    return render(request, "almacen/productos/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def ubicaciones_index(request):
    q = request.GET.get("q", "").strip()

    ubicaciones = (
        UbicacionAlmacen.objects.select_related("almacen")
        .filter(
            activo=True,
            almacen__activo=True,
            almacen__empresa__in=AlmacenFisico.Empresa.values,
        )
        .order_by("almacen__empresa", "almacen__nombre", "nombre")
    )

    if q:
        ubicaciones = ubicaciones.filter(
            Q(nombre__icontains=q)
            | Q(descripcion__icontains=q)
            | Q(tipo_ubicacion__icontains=q)
            | Q(almacen__empresa__icontains=q)
            | Q(almacen__nombre__icontains=q)
        )

    context = {
        "ubicaciones": ubicaciones,
        "q": q,
    }

    return render(request, "almacen/ubicaciones/index.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "crear")
def ubicacion_create(request):
    if request.method == "POST":
        form = UbicacionAlmacenForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(request, "Ubicación registrada correctamente.")
            return redirect("almacen:ubicaciones")
    else:
        form = UbicacionAlmacenForm()

    context = {
        "form": form,
        "titulo": "Nueva ubicación",
        "accion": "Crear ubicación",
    }

    return render(request, "almacen/ubicaciones/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def ubicacion_update(request, pk):
    ubicacion = get_object_or_404(
        UbicacionAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        form = UbicacionAlmacenForm(request.POST, instance=ubicacion)

        if form.is_valid():
            form.save()

            messages.success(request, "Ubicación actualizada correctamente.")
            return redirect("almacen:ubicaciones")
    else:
        form = UbicacionAlmacenForm(instance=ubicacion)

    context = {
        "form": form,
        "ubicacion": ubicacion,
        "titulo": "Editar ubicación",
        "accion": "Actualizar ubicación",
    }

    return render(request, "almacen/ubicaciones/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def existencias_index(request):
    q = request.GET.get("q", "").strip()

    existencias = (
        ExistenciaAlmacen.objects.select_related(
            "producto",
            "ubicacion",
        )
        .filter(activo=True)
        .filter(
            ubicacion__activo=True,
            ubicacion__almacen__activo=True,
            ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values,
        )
        .order_by("producto__nombre", "ubicacion__nombre")
    )

    if q:
        existencias = existencias.filter(
            Q(producto__codigo__icontains=q)
            | Q(producto__nombre__icontains=q)
            | Q(producto__marca__icontains=q)
            | Q(producto__modelo__icontains=q)
            | Q(ubicacion__nombre__icontains=q)
            | Q(ubicacion__almacen__empresa__icontains=q)
            | Q(ubicacion__almacen__nombre__icontains=q)
        )

    existencias = list(existencias)
    asignar_imagenes_referencia_ventas(
        {existencia.producto_id: existencia.producto for existencia in existencias}.values()
    )

    context = {
        "existencias": existencias,
        "q": q,
    }

    return render(request, "almacen/existencias/index.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "crear")
def existencia_create(request):
    if request.method == "POST":
        form = ExistenciaAlmacenForm(request.POST)

        if form.is_valid():
            form.save()

            messages.success(request, "Existencia registrada correctamente.")
            return redirect("almacen:existencias")
    else:
        form = ExistenciaAlmacenForm()

    context = {
        "form": form,
        "titulo": "Nueva existencia",
        "accion": "Crear existencia",
        "producto_seleccionado": (
            ProductoAlmacen.objects.filter(pk=request.POST.get("producto")).first()
            if request.method == "POST"
            else None
        ),
    }

    return render(request, "almacen/existencias/form.html", context)


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def existencia_update(request, pk):
    existencia = get_object_or_404(
        ExistenciaAlmacen,
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        form = ExistenciaAlmacenForm(request.POST, instance=existencia)

        if form.is_valid():
            form.save()

            messages.success(request, "Existencia actualizada correctamente.")
            return redirect("almacen:existencias")
    else:
        form = ExistenciaAlmacenForm(instance=existencia)

    context = {
        "form": form,
        "existencia": existencia,
        "producto_seleccionado": existencia.producto,
        "titulo": "Editar existencia",
        "accion": "Actualizar existencia",
    }

    return render(request, "almacen/existencias/form.html", context)


def limpiar_decimal_almacen(valor, default=Decimal("0.00")):
    if valor in [None, ""]:
        return default

    try:
        return Decimal(str(valor).replace(",", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return default


def obtener_stock_producto(producto):
    if not producto:
        return Decimal("0.00")

    return producto.stock_disponible or Decimal("0.00")


def obtener_o_crear_validaciones_requisicion(requisicion):
    detalles = requisicion.detalles.filter(activo=True).order_by("partida", "id")

    for detalle in detalles:
        ValidacionRequisicionAlmacen.objects.get_or_create(
            requisicion=requisicion,
            detalle_requisicion=detalle,
            defaults={
                "estado": ValidacionRequisicionAlmacen.EstadoValidacion.PENDIENTE_VALIDAR,
            },
        )

    return detalles


def actualizar_estado_requisicion_por_validaciones(requisicion):
    detalles = requisicion.detalles.filter(activo=True)
    total_detalles = detalles.count()

    validaciones = ValidacionRequisicionAlmacen.objects.filter(
        requisicion=requisicion,
        detalle_requisicion__activo=True,
    )

    if total_detalles == 0 or validaciones.count() < total_detalles:
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN
        requisicion.save(update_fields=["estado", "actualizado_en"])
        return

    estados = list(validaciones.values_list("estado", flat=True))

    if ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA in estados:
        requisicion.estado = (
            RequisicionMaterialVenta.EstadoRequisicion.CON_ALTERNATIVAS_PENDIENTES
        )

    elif any(
        estado in estados
        for estado in [
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL,
            ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO,
            ValidacionRequisicionAlmacen.EstadoValidacion.ENVIAR_A_COMPRAS,
        ]
    ):
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.CON_FALTANTES

    elif all(
        estado == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
        for estado in estados
    ):
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.COMPLETA

    else:
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN

    requisicion.save(update_fields=["estado", "actualizado_en"])


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def validar_requisicion(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
        ),
        pk=pk,
        activo=True,
    )
    asegurar_requisicion_enviada_almacen(requisicion)

    if not requisicion.resultado_almacen_enviado:
        prevalidar_requisicion_automaticamente(requisicion)

    validaciones = (
        ValidacionRequisicionAlmacen.objects.select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
            "producto_exacto__unidad",
            "producto_alternativo__unidad",
        )
        .prefetch_related(
            "sugerencias_toma",
            "sugerencias_toma__existencia",
            "sugerencias_toma__existencia__producto",
            "sugerencias_toma__existencia__ubicacion",
            "sugerencias_toma__existencia__ubicacion__almacen",
        )
        .filter(
            requisicion=requisicion,
            detalle_requisicion__activo=True,
        )
        .order_by(
            "detalle_requisicion__partida",
            "detalle_requisicion__id",
        )
    )
    validaciones = list(validaciones)

    validaciones_atencion = []
    validaciones_listas = []

    total_completas = 0
    total_parciales = 0
    total_alternativas = 0
    total_sin_existencia = 0

    for validacion in validaciones:
        sugerencias = list(validacion.sugerencias_toma.all())

        validacion.primera_sugerencia = sugerencias[0] if sugerencias else None
        validacion.producto_resultado = (
            validacion.producto_exacto or validacion.producto_alternativo
        )

        if validacion.producto_exacto:
            validacion.disponible_visual = validacion.cantidad_disponible_exacta
        elif validacion.producto_alternativo:
            validacion.disponible_visual = validacion.cantidad_disponible_alternativa
        else:
            validacion.disponible_visual = Decimal("0.00")
        if (
            validacion.estado
            == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
        ):
            total_completas += 1
            validaciones_listas.append(validacion)

        else:
            validaciones_atencion.append(validacion)

            if (
                validacion.estado
                == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL
            ):
                total_parciales += 1

            elif (
                validacion.estado
                == ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
            ):
                total_alternativas += 1

            elif validacion.estado in [
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO,
                ValidacionRequisicionAlmacen.EstadoValidacion.ENVIAR_A_COMPRAS,
            ]:
                total_sin_existencia += 1

    context = {
        "requisicion": requisicion,
        "validaciones": validaciones,
        "validaciones_atencion": validaciones_atencion,
        "validaciones_listas": validaciones_listas,
        "total_partidas": len(validaciones),
        "total_completas": total_completas,
        "total_atencion": len(validaciones_atencion),
        "total_parciales": total_parciales,
        "total_alternativas": total_alternativas,
        "total_sin_existencia": total_sin_existencia,
    }

    return render(request, "almacen/requisiciones/validar_requisicion.html", context)


def serializar_validacion_historial(validacion):
    """
    Convierte el estado actual de una validación en datos
    seguros para guardar dentro de un JSONField.
    """

    return {
        "estado": validacion.estado,
        "estado_display": validacion.get_estado_display(),
        "producto_exacto_id": validacion.producto_exacto_id,
        "producto_exacto": (
            validacion.producto_exacto.nombre if validacion.producto_exacto else None
        ),
        "producto_alternativo_id": validacion.producto_alternativo_id,
        "producto_alternativo": (
            validacion.producto_alternativo.nombre
            if validacion.producto_alternativo
            else None
        ),
        "cantidad_requerida": str(validacion.cantidad_requerida or Decimal("0.00")),
        "cantidad_disponible_exacta": str(
            validacion.cantidad_disponible_exacta or Decimal("0.00")
        ),
        "cantidad_disponible_alternativa": str(
            validacion.cantidad_disponible_alternativa or Decimal("0.00")
        ),
        "cantidad_cubierta": str(validacion.cantidad_cubierta or Decimal("0.00")),
        "cantidad_faltante": str(validacion.cantidad_faltante or Decimal("0.00")),
        "cantidad_a_comprar": str(validacion.cantidad_a_comprar or Decimal("0.00")),
        "decision_proyectos": validacion.decision_proyectos,
        "decision_proyectos_display": (validacion.get_decision_proyectos_display()),
        "observaciones_almacen": (validacion.observaciones_almacen or ""),
        "observaciones_proyectos": (validacion.observaciones_proyectos or ""),
    }


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@transaction.atomic
def reabrir_validacion_requisicion(request, pk, validacion_pk):

    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_for_update(),
        pk=pk,
        activo=True,
    )
    asegurar_requisicion_enviada_almacen(requisicion)

    if request.method != "POST":
        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    if (
        requisicion.proyectos_reviso_resultado_almacen
        or PreparacionServicioDetalle.objects.filter(
            preparacion__requisicion=requisicion
        ).exists()
    ):
        messages.error(
            request,
            (
                "Esta requisición ya fue confirmada por Proyectos o tiene una "
                "preparación generada. La partida no puede reabrirse mediante "
                "el flujo normal; debe registrarse como una incidencia posterior."
            ),
        )
        return redirect(
            f"{reverse('almacen:validar_requisicion_detalle', args=[requisicion.pk, validacion_pk])}?embed=1"
        )

    # ============================================================
    # SOLO TIENE SENTIDO REABRIR SI YA FUE ENVIADA A PROYECTOS
    # ============================================================

    if not requisicion.resultado_almacen_enviado:

        messages.info(
            request,
            "Esta requisición todavía está abierta en Almacén. "
            "Puedes modificar la partida normalmente.",
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    validacion = get_object_or_404(
        ValidacionRequisicionAlmacen.objects.select_for_update().select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
            "decision_proyectos_por",
        ),
        pk=validacion_pk,
        requisicion=requisicion,
    )
    modo_diferencia_fisica = (
        "&modo=diferencia_fisica"
        if validacion.estado
        == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
        else ""
    )

    # ============================================================
    # MOTIVO OBLIGATORIO
    # ============================================================

    motivo = request.POST.get("motivo", "").strip()

    if not motivo:

        messages.error(
            request,
            "Debes indicar por qué necesitas corregir esta partida.",
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    # ============================================================
    # EVITAR DOS CORRECCIONES ABIERTAS DE LA MISMA PARTIDA
    # ============================================================

    correccion_abierta = CorreccionValidacionAlmacen.objects.filter(
        validacion=validacion,
        estado=CorreccionValidacionAlmacen.Estado.ABIERTA,
    ).first()

    if correccion_abierta:

        messages.info(
            request,
            f"La partida {validacion.detalle_requisicion.partida} "
            "ya tiene una corrección pendiente.",
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion_detalle', args=[requisicion.pk, validacion.pk])}"
            f"?embed=1{modo_diferencia_fisica}"
        )

    # ============================================================
    # GUARDAR SNAPSHOT DE LO QUE PROYECTOS HABÍA RECIBIDO
    # ============================================================

    datos_anteriores = serializar_validacion_historial(validacion)

    CorreccionValidacionAlmacen.objects.create(
        validacion=validacion,
        motivo=motivo,
        datos_anteriores=datos_anteriores,
        reabierta_por=request.user,
        estado=CorreccionValidacionAlmacen.Estado.ABIERTA,
    )

    # ============================================================
    # INVALIDAR SOLO LA DECISIÓN DE PROYECTOS DE ESTA PARTIDA
    # ============================================================

    validacion.decision_proyectos = ValidacionRequisicionAlmacen.DecisionProyectos.PENDIENTE

    validacion.decision_proyectos_por = None
    validacion.fecha_decision_proyectos = None
    validacion.observaciones_proyectos = None

    # Al estar en corrección manual, una recalculación automática
    # no debe pisar el resultado.
    validacion.prevalidado_automaticamente = False

    validacion.save()

    # `save()` conserva compatibilidad histórica convirtiendo una existencia
    # exacta pendiente en SIN_ACCION. En una reapertura eso sería incorrecto:
    # la decisión anterior debe quedar invalidada incluso si antes era exacta,
    # porque el nuevo conteo todavía puede convertirla en parcial o faltante.
    ValidacionRequisicionAlmacen.objects.filter(pk=validacion.pk).update(
        decision_proyectos=ValidacionRequisicionAlmacen.DecisionProyectos.PENDIENTE,
        decision_proyectos_por=None,
        fecha_decision_proyectos=None,
        observaciones_proyectos=None,
        requiere_decision_proyectos=True,
        prevalidado_automaticamente=False,
    )
    validacion.decision_proyectos = (
        ValidacionRequisicionAlmacen.DecisionProyectos.PENDIENTE
    )

    # ============================================================
    # LA REQUISICIÓN YA NO PUEDE CONSIDERARSE REVISADA POR PROYECTOS
    # ============================================================

    requisicion.proyectos_reviso_resultado_almacen = False
    requisicion.fecha_revision_resultado_proyectos = None
    requisicion.resultado_proyectos_revisado_por = None

    requisicion.save(
        update_fields=[
            "proyectos_reviso_resultado_almacen",
            "fecha_revision_resultado_proyectos",
            "resultado_proyectos_revisado_por",
            "actualizado_en",
        ]
    )

    messages.warning(
        request,
        (
            f"La partida {validacion.detalle_requisicion.partida} "
            "fue reabierta para corrección. "
            "La decisión anterior de Proyectos quedó invalidada."
        ),
    )

    return redirect(
        f"{reverse('almacen:validar_requisicion_detalle', args=[requisicion.pk, validacion.pk])}"
        f"?embed=1{modo_diferencia_fisica}"
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def validar_requisicion_detalle(request, pk, validacion_pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
            "generada_por",
        ),
        pk=pk,
        activo=True,
    )
    asegurar_requisicion_enviada_almacen(requisicion)
    validacion = get_object_or_404(
        ValidacionRequisicionAlmacen.objects.select_related(
            "detalle_requisicion",
            "producto_exacto",
            "producto_alternativo",
        ).prefetch_related(
            "sugerencias_toma",
            "sugerencias_toma__existencia",
            "sugerencias_toma__existencia__producto",
            "sugerencias_toma__existencia__ubicacion",
            "sugerencias_toma__existencia__ubicacion__almacen",
        ),
        pk=validacion_pk,
        requisicion=requisicion,
    )
    modo_revision = (
        request.POST.get("modo_revision") or request.GET.get("modo") or ""
    ).strip()
    es_diferencia_fisica = modo_revision == "diferencia_fisica"

    correccion_abierta = (
        validacion.correcciones.filter(
            estado=CorreccionValidacionAlmacen.Estado.ABIERTA
        )
        .order_by("-fecha_reapertura")
        .first()
    )

    # ============================================================
    # RESULTADO ENVIADO:
    # SOLO SE PUEDE EDITAR SI ESTA PARTIDA FUE REABIERTA
    # ============================================================

    if requisicion.resultado_almacen_enviado and not correccion_abierta:

        messages.warning(
            request,
            (
                "Esta validación ya fue enviada a Proyectos. "
                "Para modificarla primero debes reabrir esta partida."
            ),
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    detalle = validacion.detalle_requisicion
    detalle.validacion_precalculada = validacion

    sugerencias = list(validacion.sugerencias_toma.all())

    validacion.primera_sugerencia = sugerencias[0] if sugerencias else None

    validacion.producto_resultado = (
        validacion.producto_exacto or validacion.producto_alternativo
    )

    if validacion.producto_exacto:
        validacion.disponible_visual = validacion.cantidad_disponible_exacta

    elif validacion.producto_alternativo:
        validacion.disponible_visual = validacion.cantidad_disponible_alternativa

    else:
        validacion.disponible_visual = Decimal("0.00")

    productos_almacen = (
        ProductoAlmacen.objects.select_related(
            "categoria",
            "unidad",
            "ubicacion_predeterminada",
        )
        .filter(activo=True)
        .order_by("nombre")
    )

    if request.method == "POST":
        accion_validacion = request.POST.get(
            "accion_validacion",
            "ajustar",
        ).strip()
        estado = request.POST.get(f"estado_{detalle.pk}", "").strip()
        producto_exacto_id = request.POST.get(
            f"producto_exacto_{detalle.pk}", ""
        ).strip()
        producto_alternativo_id = request.POST.get(
            f"producto_alternativo_{detalle.pk}", ""
        ).strip()

        cantidad_disponible_exacta = limpiar_decimal_almacen(
            request.POST.get(f"cantidad_disponible_exacta_{detalle.pk}")
        )

        cantidad_disponible_alternativa = limpiar_decimal_almacen(
            request.POST.get(f"cantidad_disponible_alternativa_{detalle.pk}")
        )

        cantidad_cubierta = limpiar_decimal_almacen(
            request.POST.get(f"cantidad_cubierta_{detalle.pk}")
        )

        observaciones_almacen = request.POST.get(
            f"observaciones_almacen_{detalle.pk}", ""
        ).strip()

        if es_diferencia_fisica and not observaciones_almacen:
            messages.error(
                request,
                "Explica la diferencia física encontrada antes de guardar el ajuste.",
            )
            return redirect(
                f"{reverse('almacen:validar_requisicion_detalle', args=[requisicion.pk, validacion.pk])}"
                "?embed=1&modo=diferencia_fisica"
            )

        producto_exacto = None
        producto_alternativo = None

        if producto_exacto_id:
            producto_exacto = ProductoAlmacen.objects.filter(
                pk=producto_exacto_id,
                activo=True,
            ).first()

        if producto_alternativo_id:
            producto_alternativo = ProductoAlmacen.objects.filter(
                pk=producto_alternativo_id,
                activo=True,
            ).first()

        if estado not in dict(ValidacionRequisicionAlmacen.EstadoValidacion.choices):
            estado = ValidacionRequisicionAlmacen.EstadoValidacion.PENDIENTE_VALIDAR

        validacion.producto_exacto = producto_exacto
        validacion.producto_alternativo = producto_alternativo

        validacion.cantidad_requerida = detalle.cantidad_requerida or Decimal("0.00")

        validacion.cantidad_disponible_exacta = cantidad_disponible_exacta

        validacion.cantidad_disponible_alternativa = cantidad_disponible_alternativa

        validacion.cantidad_cubierta = cantidad_cubierta

        validacion.observaciones_almacen = observaciones_almacen or None

        validacion.validado_por = request.user

        # ============================================================
        # RECALCULAR ESTADO SEGÚN LA SITUACIÓN REAL
        # ============================================================

        requerido = validacion.cantidad_requerida or Decimal("0.00")

        disponible_exacto = validacion.cantidad_disponible_exacta or Decimal("0.00")

        disponible_alternativo = validacion.cantidad_disponible_alternativa or Decimal(
            "0.00"
        )

        if validacion.producto_exacto:

            if disponible_exacto >= requerido:

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
                )

                validacion.cantidad_cubierta = requerido

            elif disponible_exacto > Decimal("0.00"):

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL
                )

                validacion.cantidad_cubierta = disponible_exacto

            else:

                validacion.estado = (
                    ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
                )

                validacion.cantidad_cubierta = Decimal("0.00")

        elif validacion.producto_alternativo and disponible_alternativo > Decimal(
            "0.00"
        ):

            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
            )

            validacion.cantidad_cubierta = min(
                requerido,
                disponible_alternativo,
            )

        elif estado == (ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO):

            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
            )

            validacion.cantidad_cubierta = Decimal("0.00")

        else:

            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )

            validacion.cantidad_cubierta = Decimal("0.00")

        if accion_validacion == "confirmar":
            # El almacenista confirmó el cálculo de SiPREs.
            # Puede volver a recalcularse si cambia el stock.
            validacion.prevalidado_automaticamente = True
        else:
            # Fue corregido manualmente.
            # Recalcular no debe pisar este ajuste.
            validacion.prevalidado_automaticamente = False
        validacion.producto_requiere_alta = (
            estado == ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
        )
        validacion.requiere_decision_proyectos = (
            estado
            == ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
        )
        validacion.save()

        actualizar_estado_requisicion_por_validaciones(requisicion)

        if correccion_abierta:

            correccion_abierta.datos_corregidos = serializar_validacion_historial(
                validacion
            )

            correccion_abierta.estado = CorreccionValidacionAlmacen.Estado.CERRADA

            correccion_abierta.corregida_por = request.user
            correccion_abierta.fecha_correccion = timezone.now()

            correccion_abierta.save(
                update_fields=[
                    "datos_corregidos",
                    "estado",
                    "corregida_por",
                    "fecha_correccion",
                    "actualizado_en",
                ]
            )

        if correccion_abierta:

            messages.success(
                request,
                (
                    f"La corrección de la partida {detalle.partida} "
                    "fue guardada correctamente. "
                    "Proyectos deberá revisar nuevamente esta partida."
                ),
            )

        elif accion_validacion == "confirmar":

            messages.success(
                request,
                f"Partida {detalle.partida} confirmada correctamente.",
            )

        else:

            messages.success(
                request,
                f"Se guardó el ajuste de la partida {detalle.partida}.",
            )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    context = {
        "requisicion": requisicion,
        "detalle": detalle,
        "validacion": validacion,
        "detalles": [detalle],
        "productos_almacen": productos_almacen,
        "estados_validacion": ValidacionRequisicionAlmacen.EstadoValidacion.choices,
        "correccion_abierta": correccion_abierta,
        "modo_revision": modo_revision,
        "es_diferencia_fisica": es_diferencia_fisica,
    }

    return render(
        request, "almacen/requisiciones/validar_requisicion_detalle.html", context
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def recalcular_validacion_requisicion(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta.objects.select_related(
            "cotizacion",
            "cliente",
            "expediente",
        ),
        pk=pk,
        activo=True,
    )
    asegurar_requisicion_enviada_almacen(requisicion)

    if request.method != "POST":
        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    if requisicion.resultado_almacen_enviado:
        messages.warning(
            request,
            "Esta requisición ya fue enviada a Proyectos. Para evitar inconsistencias, no se puede recalcular automáticamente después del envío.",
        )
        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    prevalidar_requisicion_automaticamente(requisicion)

    messages.success(
        request,
        "Validación automática recalculada correctamente. Se respetaron las partidas editadas manualmente.",
    )

    return redirect(
        f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
    )


@login_required
@permiso_modulo_required("ALMACEN", "editar")
def finalizar_validacion_requisicion(request, pk):
    requisicion = get_object_or_404(
        RequisicionMaterialVenta,
        pk=pk,
        activo=True,
    )
    asegurar_requisicion_enviada_almacen(requisicion)

    if request.method != "POST":
        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )
    if requisicion.resultado_almacen_enviado:
        messages.warning(
            request,
            "La validación de esta requisición ya fue enviada a Proyectos.",
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    validaciones = ValidacionRequisicionAlmacen.objects.filter(
        requisicion=requisicion,
        detalle_requisicion__activo=True,
    )

    pendientes = validaciones.filter(
        estado=ValidacionRequisicionAlmacen.EstadoValidacion.PENDIENTE_VALIDAR
    ).exists()

    if pendientes:
        messages.error(
            request,
            "No puedes enviar a Proyectos porque todavía hay partidas pendientes de validar.",
        )

        return redirect(
            f"{reverse('almacen:validar_requisicion', args=[requisicion.pk])}?embed=1"
        )

    actualizar_estado_requisicion_por_validaciones(requisicion)

    requisicion.resultado_almacen_enviado = True
    requisicion.fecha_resultado_almacen_enviado = timezone.now()
    requisicion.resultado_almacen_enviado_por = request.user
    requisicion.proyectos_reviso_resultado_almacen = False
    requisicion.fecha_revision_resultado_proyectos = None
    requisicion.resultado_proyectos_revisado_por = None

    observacion = f"Validación de existencia enviada a Proyectos por {request.user.get_full_name() or request.user.username}."

    if requisicion.observaciones:
        requisicion.observaciones = f"{requisicion.observaciones}\n{observacion}"
    else:
        requisicion.observaciones = observacion

    requisicion.save(
        update_fields=[
            "estado",
            "observaciones",
            "resultado_almacen_enviado",
            "fecha_resultado_almacen_enviado",
            "resultado_almacen_enviado_por",
            "proyectos_reviso_resultado_almacen",
            "fecha_revision_resultado_proyectos",
            "resultado_proyectos_revisado_por",
            "actualizado_en",
        ]
    )
    resolver_evento_flujo(
        evento="REQUISICION_ENVIADA_ALMACEN",
        referencia_id=requisicion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
    )
    notificar_evento_flujo(
        evento="RESULTADO_ALMACEN_ENVIADO",
        referencia_id=requisicion.pk,
        titulo="Resultado de Almacén listo para revisión",
        mensaje=f"{requisicion.folio} requiere revisión técnica de Proyectos.",
        modulo_origen="ALMACEN",
        modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        url_destino=(
            f"{reverse('proyectos:resultado_almacen', args=[requisicion.pk])}"
            "?embed=1"
        ),
        tab_id=f"proyectos-resultado-almacen-{requisicion.pk}",
        tab_title="Proyectos - Resultado de Almacén",
        tab_icon="bi-clipboard2-check",
    )
    messages.success(
        request,
        f"La validación de la requisición {requisicion.folio} fue enviada a Proyectos.",
    )

    return redirect("almacen:requisiciones_pendientes")


def normalizar_texto_almacen(texto):
    if not texto:
        return ""

    texto = str(texto).lower().strip()

    texto = "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto)
        if unicodedata.category(caracter) != "Mn"
    )

    reemplazos = {
        "-": " ",
        "_": " ",
        "/": " ",
        ".": " ",
        ",": " ",
        "  ": " ",
    }

    for viejo, nuevo in reemplazos.items():
        texto = texto.replace(viejo, nuevo)

    return " ".join(texto.split())


def obtener_texto_busqueda_detalle(detalle):
    partes = [
        detalle.descripcion,
        detalle.tipo,
        detalle.unidad,
    ]

    if detalle.producto_cotizable:
        partes.extend(
            [
                detalle.producto_cotizable.nombre,
                detalle.producto_cotizable.descripcion_cotizacion,
                detalle.producto_cotizable.marca,
                detalle.producto_cotizable.modelo,
            ]
        )

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def obtener_texto_busqueda_producto_almacen(producto):
    partes = [
        producto.codigo,
        producto.sku,
        producto.codigo_barras,
        producto.nombre,
        producto.descripcion,
        producto.marca,
        producto.modelo,
        producto.numero_parte,
        producto.categoria.nombre if producto.categoria else "",
        producto.unidad.nombre if producto.unidad else "",
    ]

    return normalizar_texto_almacen(" ".join([str(p) for p in partes if p]))


def calcular_similitud_texto(texto_a, texto_b):
    if not texto_a or not texto_b:
        return 0

    return SequenceMatcher(None, texto_a, texto_b).ratio()


def calcular_score_producto_para_detalle(detalle, producto):
    texto_detalle = obtener_texto_busqueda_detalle(detalle)
    texto_producto = obtener_texto_busqueda_producto_almacen(producto)

    descripcion_detalle = normalizar_texto_almacen(detalle.descripcion)
    nombre_producto = normalizar_texto_almacen(producto.nombre)

    nombre_catalogo_ventas = ""
    marca_catalogo_ventas = ""
    modelo_catalogo_ventas = ""

    if detalle.producto_cotizable:
        nombre_catalogo_ventas = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "nombre", "")
        )
        marca_catalogo_ventas = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "marca", "")
        )
        modelo_catalogo_ventas = normalizar_texto_almacen(
            getattr(detalle.producto_cotizable, "modelo", "")
        )

    marca_producto = normalizar_texto_almacen(producto.marca)
    modelo_producto = normalizar_texto_almacen(producto.modelo)
    codigo_producto = normalizar_texto_almacen(producto.codigo)
    numero_parte_producto = normalizar_texto_almacen(producto.numero_parte)

    # 1. Coincidencia exacta por descripción de la requisición vs nombre de almacén.
    if (
        descripcion_detalle
        and nombre_producto
        and descripcion_detalle == nombre_producto
    ):
        return Decimal("1.00")

    # 2. Coincidencia exacta por catálogo de ventas vs nombre de almacén.
    if (
        nombre_catalogo_ventas
        and nombre_producto
        and nombre_catalogo_ventas == nombre_producto
    ):
        return Decimal("1.00")

    # 3. Si el nombre de almacén está contenido completo en lo solicitado.
    if nombre_producto and nombre_producto in texto_detalle:
        return Decimal("0.95")

    # 4. Si lo solicitado está contenido completo en el nombre del producto.
    if descripcion_detalle and descripcion_detalle in nombre_producto:
        return Decimal("0.95")

    if not texto_detalle or not texto_producto:
        return Decimal("0.00")

    score = Decimal(str(SequenceMatcher(None, texto_detalle, texto_producto).ratio()))

    tokens_detalle = set(obtener_tokens_almacen(texto_detalle))
    tokens_producto = set(obtener_tokens_almacen(nombre_producto))

    if tokens_detalle:
        coincidencias = tokens_detalle.intersection(tokens_producto)
        porcentaje_tokens = Decimal(len(coincidencias)) / Decimal(len(tokens_detalle))

        # Si todos los tokens importantes del detalle están en el nombre del producto,
        # lo tratamos como coincidencia fuerte.
        if porcentaje_tokens >= Decimal("0.90"):
            score += Decimal("0.45")
        else:
            score += porcentaje_tokens * Decimal("0.35")

    if (
        modelo_catalogo_ventas
        and modelo_producto
        and modelo_catalogo_ventas == modelo_producto
    ):
        score += Decimal("0.35")

    if (
        marca_catalogo_ventas
        and marca_producto
        and marca_catalogo_ventas == marca_producto
    ):
        score += Decimal("0.20")

    if modelo_producto and modelo_producto in texto_detalle:
        score += Decimal("0.25")

    if marca_producto and marca_producto in texto_detalle:
        score += Decimal("0.15")

    if codigo_producto and codigo_producto in texto_detalle:
        score += Decimal("0.30")

    if numero_parte_producto and numero_parte_producto in texto_detalle:
        score += Decimal("0.30")

    if score > Decimal("1.00"):
        score = Decimal("1.00")

    return score.quantize(Decimal("0.01"))


def buscar_producto_exacto_y_alternativas(detalle, productos_almacen):
    candidatos = []

    for producto in productos_almacen:
        score = calcular_score_producto_para_detalle(detalle, producto)

        if score > 0:
            candidatos.append(
                {
                    "producto": producto,
                    "score": score,
                    "stock": producto.stock_disponible,
                }
            )

    candidatos.sort(
        key=lambda item: (
            item["score"],
            item["stock"],
        ),
        reverse=True,
    )

    producto_exacto = None
    alternativas = []

    for candidato in candidatos:
        producto = candidato["producto"]
        score = candidato["score"]

        if score >= 0.82 and not producto_exacto:
            producto_exacto = producto
        elif score >= 0.45:
            alternativas.append(producto)

    return producto_exacto, alternativas[:5]


def autovalidar_detalle_requisicion(detalle, productos_almacen):
    validacion = detalle.validacion_almacen

    # No sobrescribir validaciones que Almacén ya editó.
    if validacion.fecha_validacion:
        return validacion

    producto_exacto, alternativas = buscar_producto_exacto_y_alternativas(
        detalle, productos_almacen
    )

    requerido = detalle.cantidad_requerida or Decimal("0.00")

    if producto_exacto:
        stock_exacto = producto_exacto.stock_disponible or Decimal("0.00")

        validacion.producto_exacto = producto_exacto
        validacion.cantidad_disponible_exacta = stock_exacto

        if stock_exacto >= requerido:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO
            )
            validacion.observaciones_almacen = "Prevalidación automática: se encontró producto exacto con existencia suficiente."

        elif stock_exacto > Decimal("0.00"):
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL
            )
            validacion.observaciones_almacen = "Prevalidación automática: se encontró producto exacto, pero la existencia no cubre la cantidad requerida."

        else:
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )
            validacion.observaciones_almacen = "Prevalidación automática: el producto parece estar dado de alta, pero no tiene existencia disponible."

    elif alternativas:
        alternativa = None

        for producto in alternativas:
            if producto.stock_disponible > Decimal("0.00"):
                alternativa = producto
                break

        if alternativa:
            validacion.producto_alternativo = alternativa
            validacion.cantidad_disponible_alternativa = alternativa.stock_disponible
            validacion.cantidad_disponible_exacta = Decimal("0.00")
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA
            )
            validacion.requiere_decision_proyectos = True
            validacion.observaciones_almacen = (
                "Prevalidación automática: no se encontró producto exacto disponible, "
                "pero se encontró una posible alternativa en almacén."
            )
        else:
            validacion.cantidad_disponible_exacta = Decimal("0.00")
            validacion.estado = (
                ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE
            )
            validacion.observaciones_almacen = "Prevalidación automática: se encontraron productos parecidos, pero sin existencia disponible."

    else:
        validacion.cantidad_disponible_exacta = Decimal("0.00")
        validacion.estado = ValidacionRequisicionAlmacen.EstadoValidacion.NO_REGISTRADO
        validacion.observaciones_almacen = (
            "Prevalidación automática: no se encontró producto exacto ni similar dado de alta en almacén. "
            "Puede tratarse de primera compra."
        )

    validacion.save()
    return validacion


def autovalidar_requisicion_si_pendiente(requisicion, productos_almacen):
    detalles = obtener_o_crear_validaciones_requisicion(requisicion)

    for detalle in detalles:
        autovalidar_detalle_requisicion(detalle, productos_almacen)

    actualizar_estado_requisicion_por_validaciones(requisicion)

    return detalles


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def cuarentenas_index(request):
    estado = request.GET.get("estado", "ABIERTAS")
    items = CuarentenaAlmacen.objects.select_related("producto", "existencia_origen__ubicacion", "detalle_devolucion__devolucion__vale", "solicitud_baja__baja").order_by("-creado_en")
    if estado == "ABIERTAS":
        items = items.filter(estado__in=[CuarentenaAlmacen.Estado.PENDIENTE_REVISION, CuarentenaAlmacen.Estado.REPARACION])
    elif estado in dict(CuarentenaAlmacen.Estado.choices):
        items = items.filter(estado=estado)
    return render(request, "almacen/incidencias/cuarentenas.html", {"cuarentenas": items, "estados": CuarentenaAlmacen.Estado.choices})


@login_required
@permiso_modulo_required("ALMACEN", "autorizar")
@require_POST
def cuarentena_resolver(request, pk):
    try:
        resolver_cuarentena(pk, request.POST.get("accion"), request.user, request.POST.get("resolucion"))
        messages.success(request, "La cuarentena fue actualizada correctamente.")
    except (ErrorResolucionAlmacen, CuarentenaAlmacen.DoesNotExist) as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('almacen:cuarentenas')}?embed=1")


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def incidencias_index(request):
    estado = request.GET.get("estado", IncidenciaDevolucionAlmacen.Estado.ABIERTA)
    items = IncidenciaDevolucionAlmacen.objects.select_related("vale", "detalle_vale", "resuelta_por").prefetch_related("instaladores").order_by("-creado_en")
    if estado in dict(IncidenciaDevolucionAlmacen.Estado.choices):
        items = items.filter(estado=estado)
    return render(request, "almacen/incidencias/incidencias.html", {"incidencias": items, "estados": IncidenciaDevolucionAlmacen.Estado.choices})


@login_required
@permiso_modulo_required("ALMACEN", "autorizar")
@require_POST
def incidencia_resolver(request, pk):
    try:
        resolver_incidencia(pk, request.POST.get("accion"), request.user, request.POST.get("resolucion"))
        messages.success(request, "La incidencia fue actualizada correctamente.")
    except (ErrorResolucionAlmacen, IncidenciaDevolucionAlmacen.DoesNotExist) as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('almacen:incidencias')}?embed=1")

@login_required
@permiso_modulo_required("ALMACEN", "ver")
def bajas_index(request):
    bajas = BajaAlmacen.objects.select_related("creada_por", "formato_cargado_por", "aplicada_por").prefetch_related("detalles__cuarentena__producto")
    return render(request, "almacen/bajas/index.html", {"bajas": bajas})


def _baja_con_detalles(pk):
    baja = get_object_or_404(
        BajaAlmacen.objects.select_related(
            "creada_por", "formato_cargado_por", "aplicada_por"
        ).prefetch_related(
            "detalles__cuarentena__producto__unidad",
            "detalles__cuarentena__detalle_devolucion__devolucion",
            "detalles__cuarentena__detalle_devolucion__detalle_vale__evidencias_devolucion",
        ),
        pk=pk,
    )
    for detalle in baja.detalles.all():
        devolucion = detalle.cuarentena.detalle_devolucion.devolucion
        evidencias = detalle.cuarentena.detalle_devolucion.detalle_vale.evidencias_devolucion.all()
        detalle.foto_baja = next(
            (
                evidencia
                for evidencia in evidencias
                if evidencia.devolucion_id == devolucion.pk
                and evidencia.tipo == EvidenciaDevolucionAlmacen.Tipo.CONDICION
            ),
            None,
        )
    return baja

@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def baja_solicitar(request, pk):
    try: baja=solicitar_baja(pk,request.user,request.POST.get("resolucion")); messages.success(request,"Material agregado a la relación de baja.")
    except (ErrorBajaAlmacen,CuarentenaAlmacen.DoesNotExist) as e: messages.error(request,str(e)); return redirect(f"{reverse('almacen:cuarentenas')}?embed=1")
    return redirect(f"{reverse('almacen:baja_detalle',args=[baja.pk])}?embed=1")

@login_required
@permiso_modulo_required("ALMACEN", "ver")
def baja_detalle(request, pk):
    return render(request, "almacen/bajas/detalle.html", {"baja": _baja_con_detalles(pk)})

@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def baja_accion(request, pk):
    try:
        accion=request.POST.get("accion")
        if accion=="GENERAR": generar_formato_baja(pk)
        elif accion=="CARGAR": cargar_formato_baja(pk,request.FILES.get("formato_firmado"),request.user)
        elif accion=="APLICAR":
            if not usuario_tiene_permiso(request.user, "ALMACEN", "autorizar"):
                messages.error(request, "Se requiere autorización de la jefatura para aplicar la baja.")
                return redirect(f"{reverse('almacen:baja_detalle',args=[pk])}?embed=1")
            aplicar_baja(pk,request.user)
        else: raise ErrorBajaAlmacen("Acción no válida.")
        messages.success(request,"Expediente de baja actualizado.")
    except ErrorBajaAlmacen as e: messages.error(request,str(e))
    return redirect(f"{reverse('almacen:baja_detalle',args=[pk])}?embed=1")

@login_required
@permiso_modulo_required("ALMACEN", "ver")
def baja_imprimir(request, pk):
    baja = _baja_con_detalles(pk)
    if baja.estado == BajaAlmacen.Estado.BORRADOR:
        messages.error(request, "Primero genera el formato para asignarle un folio.")
        return redirect(f"{reverse('almacen:baja_detalle', args=[pk])}?embed=1")
    return render(request, "almacen/bajas/imprimir.html", {"baja": baja})










@login_required
@permiso_modulo_required("ALMACEN", "ver")
def correcciones_devolucion(request):
    correcciones = CorreccionDevolucionAlmacen.objects.select_related(
        "solicitada_por", "autorizada_por",
        "detalle_devolucion__detalle_vale", "detalle_devolucion__devolucion__vale",
        "incidencia_perdida__detalle_vale", "incidencia_perdida__vale",
    )
    detalles = DevolucionAlmacenDetalle.objects.select_related(
        "detalle_vale", "devolucion__vale"
    ).filter(anulada=False, correccion__isnull=True).order_by("-pk")[:50]
    perdidas = IncidenciaDevolucionAlmacen.objects.select_related("detalle_vale", "vale").filter(
        tipo=IncidenciaDevolucionAlmacen.Tipo.PERDIDA,
        estado=IncidenciaDevolucionAlmacen.Estado.ABIERTA,
        correccion_captura__isnull=True,
    ).order_by("-pk")[:50]
    return render(request, "almacen/devoluciones/correcciones.html", {
        "correcciones": correcciones, "detalles_capturados": detalles, "perdidas": perdidas,
    })


@login_required
@permiso_modulo_required("ALMACEN", "editar")
@require_POST
def correccion_devolucion_solicitar(request):
    try:
        tipo = request.POST.get("tipo")
        objeto_id = request.POST.get("objeto_id")
        solicitar_correccion_devolucion(
            request.user, request.POST.get("motivo"),
            detalle_id=objeto_id if tipo == "DETALLE" else None,
            incidencia_id=objeto_id if tipo == "PERDIDA" else None,
        )
        messages.success(request, "La corrección quedó pendiente de autorización.")
    except (ErrorCorreccionDevolucion, ValueError) as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('almacen:correcciones_devolucion')}?embed=1")


@login_required
@permiso_modulo_required("ALMACEN", "autorizar")
@require_POST
def correccion_devolucion_resolver(request, pk):
    try:
        resolver_correccion_devolucion(pk, request.user, request.POST.get("decision"), request.POST.get("resolucion"))
        messages.success(request, "La solicitud de corrección fue resuelta.")
    except (ErrorCorreccionDevolucion, CorreccionDevolucionAlmacen.DoesNotExist) as error:
        messages.error(request, str(error))
    return redirect(f"{reverse('almacen:correcciones_devolucion')}?embed=1")


@login_required
@permiso_modulo_required("ALMACEN", "ver")
def historial_movimientos(request):
    eventos = construir_historial_almacen()
    nombres_tipo = {
        "RESERVA": "Reservas", "LIBERACION": "Liberaciones",
        "ENTREGA": "Salidas a instaladores", "DEVOLUCION": "Devoluciones y consumos",
        "CUARENTENA": "Ingresos a cuarentena", "RESOLUCION_CUARENTENA": "Resoluciones de cuarentena",
        "INCIDENCIA": "Incidencias", "RESOLUCION_INCIDENCIA": "Resoluciones de incidencias",
        "CORRECCION": "Correcciones", "BAJA": "Bajas definitivas",
    }
    tipos = sorted(
        ((clave, nombres_tipo.get(clave, clave.title())) for clave in {e.tipo for e in eventos}),
        key=lambda x: x[1],
    )
    q = request.GET.get("q", "").strip().lower()
    tipo = request.GET.get("tipo", "").strip()
    producto_id = request.GET.get("producto", "").strip()
    vale = request.GET.get("vale", "").strip().lower()
    fecha_desde = request.GET.get("desde", "").strip()
    fecha_hasta = request.GET.get("hasta", "").strip()
    if q:
        eventos = [e for e in eventos if q in " ".join([e.producto, e.vale, e.requisicion, e.usuario, e.detalle]).lower()]
    if tipo:
        eventos = [e for e in eventos if e.tipo == tipo]
    if producto_id.isdigit():
        eventos = [e for e in eventos if e.producto_id == int(producto_id)]
    if vale:
        eventos = [e for e in eventos if vale in e.vale.lower()]
    if fecha_desde:
        eventos = [e for e in eventos if e.fecha.date().isoformat() >= fecha_desde]
    if fecha_hasta:
        eventos = [e for e in eventos if e.fecha.date().isoformat() <= fecha_hasta]
    pagina = Paginator(eventos, 50).get_page(request.GET.get("page"))
    return render(request, "almacen/historial/index.html", {
        "pagina": pagina, "tipos_historial": tipos, "q": request.GET.get("q", ""),
        "tipo": tipo, "producto_id": producto_id, "vale_filtro": request.GET.get("vale", ""),
        "desde": fecha_desde, "hasta": fecha_hasta, "total_eventos": len(eventos),
    })
