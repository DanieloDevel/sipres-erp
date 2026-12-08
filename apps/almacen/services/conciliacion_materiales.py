from decimal import Decimal

from django.db.models import Prefetch

from apps.almacen.models import (
    CompraExternaServicio,
    DevolucionLongitudinalAlmacenDetalle,
    DevolucionAlmacenDetalle,
    IncidenciaDevolucionAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
    ValeSalidaAlmacenDetalle,
    ValeSalidaLongitudinalDetalle,
    ValidacionRequisicionAlmacen,
)
from apps.almacen.services.devoluciones import (
    cantidad_disponible_devolucion_detalle,
)
from apps.almacen.services.longitudinal_operativo import (
    metraje_pendiente_devolucion_longitudinal,
)
from apps.almacen.services.incidencias import cuarentenas_bloqueantes_visita


CERO = Decimal("0.00")
CLAVES_CANTIDAD_CONCILIACION = (
    "entregado",
    "devuelto_bueno",
    "consumido",
    "danado",
    "incompleto",
    "perdido",
    "pendiente",
)


def _sumar_condicion(detalles, condicion):
    return sum(
        (item.cantidad for item in detalles if item.condicion == condicion),
        CERO,
    )


def obtener_conciliacion_visita(preparacion):
    """Construye una fotografía de solo lectura de una visita, sin tocar inventario."""
    if not isinstance(preparacion, PreparacionServicioAlmacen):
        preparacion = PreparacionServicioAlmacen.objects.get(pk=preparacion)

    vales = (
        ValeSalidaAlmacen.objects.filter(preparacion=preparacion)
        .prefetch_related(
            Prefetch(
                "detalles",
                queryset=ValeSalidaAlmacenDetalle.objects.select_related(
                    "producto", "existencia_origen__ubicacion"
                ).prefetch_related(
                    "detalles_devolucion",
                    "incidencias_devolucion",
                ),
            ),
            Prefetch(
                "detalles_longitudinales",
                queryset=ValeSalidaLongitudinalDetalle.objects.select_related(
                    "producto", "unidad", "existencia_origen__ubicacion"
                ).prefetch_related("detalle_devolucion"),
            ),
            "incidencias_devolucion",
        )
        .order_by("numero_salida", "pk")
    )

    # ``totales_visita`` se conserva para consumidores históricos. La UI debe
    # usar el desglose por unidad para no sumar magnitudes incompatibles.
    totales = {clave: CERO for clave in CLAVES_CANTIDAD_CONCILIACION}
    totales_por_unidad = {}
    vales_resultado = []
    incidencias_resultado = []

    for vale in vales:
        partidas = []
        vale_conciliado = True
        for detalle in vale.detalles.all():
            devoluciones_vigentes = [
                item for item in detalle.detalles_devolucion.all() if not item.anulada
            ]
            incidencias_vigentes = [
                item
                for item in detalle.incidencias_devolucion.all()
                if item.estado != IncidenciaDevolucionAlmacen.Estado.CANCELADA
            ]
            perdido = sum(
                (
                    item.cantidad
                    for item in incidencias_vigentes
                    if item.tipo == IncidenciaDevolucionAlmacen.Tipo.PERDIDA
                ),
                CERO,
            )
            datos = {
                "detalle": detalle,
                "producto": detalle.producto,
                "producto_nombre": detalle.producto_nombre,
                "unidad": detalle.unidad,
                "entregado": detalle.cantidad or CERO,
                "devuelto_bueno": _sumar_condicion(
                    devoluciones_vigentes, DevolucionAlmacenDetalle.Condicion.BUENO
                ),
                "consumido": _sumar_condicion(
                    devoluciones_vigentes,
                    DevolucionAlmacenDetalle.Condicion.CONSUMIDO,
                ),
                "danado": _sumar_condicion(
                    devoluciones_vigentes, DevolucionAlmacenDetalle.Condicion.DANADO
                ),
                "incompleto": _sumar_condicion(
                    devoluciones_vigentes,
                    DevolucionAlmacenDetalle.Condicion.INCOMPLETO,
                ),
                "perdido": perdido,
                "pendiente": cantidad_disponible_devolucion_detalle(detalle),
                "incidencias": incidencias_vigentes,
            }
            datos["conciliado"] = datos["pendiente"] <= CERO
            vale_conciliado = vale_conciliado and datos["conciliado"]
            partidas.append(datos)
            for clave in totales:
                totales[clave] += datos[clave]
            unidad = (detalle.unidad or "Sin unidad").strip() or "Sin unidad"
            resumen_unidad = totales_por_unidad.setdefault(
                unidad,
                {
                    "unidad": unidad,
                    **{
                        clave: CERO
                        for clave in CLAVES_CANTIDAD_CONCILIACION
                    },
                },
            )
            for clave in CLAVES_CANTIDAD_CONCILIACION:
                resumen_unidad[clave] += datos[clave]
            for incidencia in incidencias_vigentes:
                incidencias_resultado.append(
                    {"incidencia": incidencia, "vale": vale, "detalle": detalle}
                )

        for detalle in vale.detalles_longitudinales.all():
            try:
                retorno = detalle.detalle_devolucion
            except DevolucionLongitudinalAlmacenDetalle.DoesNotExist:
                retorno = None
            recuperado = retorno.metraje_recuperado if retorno else CERO
            diferencia = retorno.metraje_diferencia if retorno else CERO
            destino = retorno.destino_diferencia if retorno else "PENDIENTE"
            datos = {
                "detalle": detalle,
                "producto": detalle.producto,
                "producto_nombre": (
                    f"{detalle.producto_nombre} · {detalle.identificador}"
                ),
                "unidad": "m",
                "entregado": detalle.metraje_fisico or CERO,
                "devuelto_bueno": recuperado,
                "consumido": (
                    diferencia if destino == "CONSUMIDO" else CERO
                ),
                "danado": diferencia if destino == "DANADO" else CERO,
                "incompleto": CERO,
                "perdido": diferencia if destino == "PERDIDO" else CERO,
                "pendiente": metraje_pendiente_devolucion_longitudinal(detalle),
                "incidencias": [],
                "longitudinal": True,
                "identificador": detalle.identificador,
            }
            datos["conciliado"] = datos["pendiente"] <= CERO
            vale_conciliado = vale_conciliado and datos["conciliado"]
            partidas.append(datos)
            for clave in totales:
                totales[clave] += datos[clave]
            resumen_unidad = totales_por_unidad.setdefault(
                "m",
                {
                    "unidad": "m",
                    **{
                        clave: CERO
                        for clave in CLAVES_CANTIDAD_CONCILIACION
                    },
                },
            )
            for clave in CLAVES_CANTIDAD_CONCILIACION:
                resumen_unidad[clave] += datos[clave]

        vale_conciliado = vale_conciliado and vale.estado in {
            ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
            ValeSalidaAlmacen.Estado.CANCELADO,
        }
        vales_resultado.append(
            {
                "vale": vale,
                "tipo": vale.get_tipo_salida_display(),
                "partidas": partidas,
                "conciliado": vale_conciliado,
            }
        )

    compras = list(
        CompraExternaServicio.objects.select_related(
            "producto", "existencia_destino__ubicacion"
        )
        .filter(preparacion=preparacion)
        .order_by("fecha_compra", "pk")
    )
    compras_resultado = [
        {
            "compra": compra,
            "conciliada": compra.estado
            in {
                CompraExternaServicio.Estado.CONCILIADA,
                CompraExternaServicio.Estado.CANCELADA,
            },
        }
        for compra in compras
    ]
    cuarentenas_pendientes = list(
        cuarentenas_bloqueantes_visita(preparacion).select_related(
            "producto", "detalle_devolucion"
        ).order_by("pk")
    )
    motivos_pendientes = []
    if cuarentenas_pendientes:
        motivos_pendientes.append(
            f"{len(cuarentenas_pendientes)} material(es) en cuarentena pendiente de revisión o reparación."
        )
    conciliada = (
        bool(vales_resultado or compras_resultado)
        and all(item["conciliado"] for item in vales_resultado)
        and all(item["conciliada"] for item in compras_resultado)
        and not any(
            item["incidencia"].estado
            == IncidenciaDevolucionAlmacen.Estado.ABIERTA
            for item in incidencias_resultado
        )
        and not cuarentenas_pendientes
    )
    return {
        "visita": preparacion,
        "vales": vales_resultado,
        "compras_externas": compras_resultado,
        "incidencias": incidencias_resultado,
        "cuarentenas_pendientes": cuarentenas_pendientes,
        "motivos_pendientes": motivos_pendientes,
        "totales_visita": totales,
        "totales_por_unidad": list(totales_por_unidad.values()),
        "conciliada": conciliada,
    }


def obtener_conciliacion_servicio(requisicion):
    """Acumula todas las visitas sin perder sus resultados individuales."""
    from apps.ventas.models import RequisicionMaterialVenta

    if not isinstance(requisicion, RequisicionMaterialVenta):
        requisicion = RequisicionMaterialVenta.objects.get(pk=requisicion)

    visitas = [
        obtener_conciliacion_visita(preparacion)
        for preparacion in requisicion.preparaciones_almacen.order_by(
            "numero_visita", "pk"
        )
    ]
    validaciones = {
        item.detalle_requisicion_id: item
        for item in ValidacionRequisicionAlmacen.objects.select_related(
            "producto_exacto", "producto_alternativo"
        ).filter(requisicion=requisicion, detalle_requisicion__activo=True)
    }

    productos = {}

    def fila_producto(producto):
        return productos.setdefault(
            producto.pk,
            {
                "producto": producto,
                "planeado": CERO,
                "entregado_inicial": CERO,
                "entregado_adicional": CERO,
                "entregado_total": CERO,
                "devuelto_bueno": CERO,
                "consumido": CERO,
                "danado": CERO,
                "incompleto": CERO,
                "perdido": CERO,
                "pendiente": CERO,
                "externo_comprado": CERO,
                "externo_utilizado": CERO,
                "externo_sobrante": CERO,
                "externo_merma": CERO,
                "origenes": [],
                "origenes_externos": [],
            },
        )

    planeado_sin_producto = []
    detalles_requisicion = requisicion.detalles.filter(activo=True).select_related(
        "producto_cotizable__producto_almacen_relacionado",
        "cotizacion_detalle__producto_cotizable__producto_almacen_relacionado",
    ).order_by("partida", "pk")
    for detalle in detalles_requisicion:
        validacion = validaciones.get(detalle.pk)
        producto_cotizable = detalle.producto_cotizable or getattr(
            detalle.cotizacion_detalle, "producto_cotizable", None
        )
        producto = getattr(
            producto_cotizable, "producto_almacen_relacionado", None
        ) or (validacion.producto_exacto if validacion else None)
        if producto:
            fila_producto(producto)["planeado"] += detalle.cantidad_requerida or CERO
        else:
            planeado_sin_producto.append(
                {"detalle": detalle, "cantidad": detalle.cantidad_requerida or CERO}
            )

    compras_sin_vinculo = []
    for visita in visitas:
        for bloque in visita["vales"]:
            es_inicial = bloque["vale"].tipo_salida == ValeSalidaAlmacen.TipoSalida.INICIAL
            for partida in bloque["partidas"]:
                producto = partida["producto"]
                if not producto:
                    continue
                fila = fila_producto(producto)
                fila["entregado_inicial" if es_inicial else "entregado_adicional"] += partida["entregado"]
                fila["entregado_total"] += partida["entregado"]
                for clave in ("devuelto_bueno", "consumido", "danado", "incompleto", "perdido", "pendiente"):
                    fila[clave] += partida[clave]
                fila["origenes"].append(
                    {"visita": visita["visita"], "vale": bloque["vale"], "partida": partida}
                )
        for item in visita["compras_externas"]:
            compra = item["compra"]
            if not compra.producto_id:
                compras_sin_vinculo.append(
                    {"visita": visita["visita"], "compra": compra, "conciliada": item["conciliada"]}
                )
                continue
            fila = fila_producto(compra.producto)
            fila["externo_comprado"] += compra.cantidad_comprada or CERO
            fila["externo_utilizado"] += compra.cantidad_utilizada or CERO
            fila["externo_sobrante"] += compra.cantidad_sobrante_recibida or CERO
            fila["externo_merma"] += compra.cantidad_merma or CERO
            fila["origenes_externos"].append(
                {"visita": visita["visita"], "compra": compra}
            )

    diferencias = []
    for fila in productos.values():
        fila["diferencia_entregado_planeado"] = fila["entregado_total"] - fila["planeado"]
        if fila["diferencia_entregado_planeado"] > CERO:
            diferencias.append(
                f"Se entregaron {fila['diferencia_entregado_planeado']} unidades adicionales de {fila['producto'].nombre}."
            )
        if fila["externo_utilizado"] > CERO:
            diferencias.append(
                f"Se utilizaron {fila['externo_utilizado']} unidades de compra externa de {fila['producto'].nombre}."
            )
        if fila["perdido"] > CERO:
            diferencias.append(
                f"Se registraron {fila['perdido']} unidades perdidas de {fila['producto'].nombre}."
            )

    totales = {
        clave: sum((fila[clave] for fila in productos.values()), CERO)
        for clave in (
            "planeado", "entregado_inicial", "entregado_adicional", "entregado_total",
            "devuelto_bueno", "consumido", "danado", "incompleto", "perdido", "pendiente",
            "externo_comprado", "externo_utilizado", "externo_sobrante", "externo_merma",
        )
    }
    conciliado = bool(visitas) and all(visita["conciliada"] for visita in visitas)
    if not conciliado:
        diferencias.append("Existen materiales o visitas pendientes de conciliación.")
    total_cuarentenas = sum(
        len(visita["cuarentenas_pendientes"]) for visita in visitas
    )
    if total_cuarentenas:
        diferencias.append(
            f"Existen {total_cuarentenas} material(es) en cuarentena pendiente de resolución."
        )
    if compras_sin_vinculo and any(item["compra"].cantidad_utilizada > CERO for item in compras_sin_vinculo):
        diferencias.append("El servicio utilizó material externo no vinculado al catálogo.")

    return {
        "requisicion": requisicion,
        "visitas": visitas,
        "resumen_productos": list(productos.values()),
        "planeado_sin_producto": planeado_sin_producto,
        "compras_externas_sin_vinculo": compras_sin_vinculo,
        "totales_servicio": totales,
        "diferencias": diferencias,
        "conciliado": conciliado,
    }
