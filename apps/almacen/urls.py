from django.urls import path

from apps.proyectos import views as proyectos_views
from . import views
from . import views_longitudinal
from . import views_evidencias_devolucion_privadas
from . import views_evidencias_privadas
from . import views_paqueteria
from . import views_entregas_internas
from . import views_solicitudes_compra
from apps.compras import views as compras_views

app_name = "almacen"

urlpatterns = [
    path("", views.almacen_index, name="index"),
    path(
        "solicitudes-compra/",
        views_solicitudes_compra.solicitudes_compra_enviadas,
        name="solicitudes_compra_enviadas",
    ),
    path(
        "solicitudes-compra/nueva/",
        compras_views.reabastecimiento_nuevo,
        name="solicitud_compra_nueva",
    ),
    path(
        "solicitudes-compra/<int:pk>/",
        views_solicitudes_compra.solicitud_compra_detalle,
        name="solicitud_compra_detalle",
    ),
    path(
        "solicitudes-compra/<int:pk>/documento/",
        views_solicitudes_compra.solicitud_compra_documento,
        name="solicitud_compra_documento",
    ),
    path("paqueteria/", views_paqueteria.paqueteria_index, name="paqueteria"),
    path("paqueteria/registrar/", views_paqueteria.paqueteria_registrar, name="paqueteria_registrar"),
    path("paqueteria/<int:pk>/", views_paqueteria.paqueteria_detalle, name="paqueteria_detalle"),
    path("paqueteria/<int:pk>/verificar/", views_paqueteria.paqueteria_verificar_guiada, name="paqueteria_verificar_guiada"),
    path("paqueteria/<int:pk>/identificar/", views_paqueteria.paqueteria_identificar, name="paqueteria_identificar"),
    path("paqueteria/<int:pk>/evidencias/", views_paqueteria.paqueteria_evidencia, name="paqueteria_evidencia"),
    path("paqueteria/<int:pk>/contenido/", views_paqueteria.paqueteria_contenido, name="paqueteria_contenido"),
    path("paqueteria/<int:pk>/conciliar-compra/", views_paqueteria.paqueteria_conciliar_compra, name="paqueteria_conciliar_compra"),
    path("paqueteria/<int:pk>/asignar-destino/", views_paqueteria.paqueteria_asignar_destino, name="paqueteria_asignar_destino"),
    path("paqueteria/<int:pk>/vincular-compra/", views_paqueteria.paqueteria_vincular_compra, name="paqueteria_vincular_compra"),
    path("paqueteria/<int:pk>/ingresar-inventario/", views_paqueteria.paqueteria_ingresar_inventario, name="paqueteria_ingresar_inventario"),
    path("paqueteria/<int:pk>/entregar/", views_paqueteria.paqueteria_entregar, name="paqueteria_entregar"),
    path("entregas-internas/", views_entregas_internas.entregas_internas_index, name="entregas_internas"),
    path("entregas-internas/registrar/", views_entregas_internas.entrega_interna_registrar, name="entrega_interna_registrar"),
    path("entregas-internas/<int:pk>/", views_entregas_internas.entrega_interna_detalle, name="entrega_interna_detalle"),
    path(
        "requisiciones/",
        views.requisiciones_pendientes,
        name="requisiciones_pendientes",
    ),
    path(
        "requisiciones/<int:pk>/consulta/",
        views.requisicion_consulta,
        name="requisicion_consulta",
    ),
    path(
        "requisiciones/<int:pk>/orden-preparacion/partidas/<int:validacion_pk>/registrar-alta/",
        views.registrar_alta_compra_requisicion,
        name="registrar_alta_compra_requisicion",
    ),
    path("productos/", views.productos_index, name="productos"),
    path("categorias/", views.categorias_index, name="categorias"),
    path("categorias/nueva/", views.categoria_create, name="categoria_create"),
    path("categorias/<int:pk>/editar/", views.categoria_update, name="categoria_update"),
    path("unidades/", views.unidades_index, name="unidades"),
    path("unidades/nueva/", views.unidad_create, name="unidad_create"),
    path("unidades/<int:pk>/editar/", views.unidad_update, name="unidad_update"),
    path("productos/nuevo/", views.producto_create, name="producto_create"),
    path(
        "requisiciones/<int:pk>/validar/<int:validacion_pk>/dar-alta-producto/",
        views.requisicion_dar_alta_producto,
        name="requisicion_dar_alta_producto",
    ),
    path("productos/<int:pk>/", views.producto_detail, name="producto_detail"),
    path("productos/<int:pk>/unidades-longitudinales/", views_longitudinal.unidades_longitudinales, name="unidades_longitudinales"),
    path("productos/<int:pk>/unidades-longitudinales/preparar/", views_longitudinal.preparar_inventario, name="preparar_inventario_longitudinal"),
    path("productos/<int:pk>/unidades-longitudinales/activar/", views_longitudinal.activar_inventario, name="activar_inventario_longitudinal"),
    path("productos/<int:pk>/unidades-longitudinales/nueva/", views_longitudinal.operacion_longitudinal, {"tipo": "ENTRADA"}, name="alta_longitudinal_preparatoria"),
    path("productos/<int:pk>/unidades-longitudinales/<uuid:codigo>/ajustar/", views_longitudinal.operacion_longitudinal, {"tipo": "AJUSTE"}, name="ajuste_longitudinal_preparatorio"),
    path("productos/<int:pk>/unidades-longitudinales/<uuid:codigo>/trasladar/", views_longitudinal.operacion_longitudinal, {"tipo": "TRASLADO"}, name="traslado_longitudinal_preparatorio"),
    path("productos/<int:pk>/unidades-longitudinales/<uuid:codigo>/", views_longitudinal.unidad_longitudinal_detalle, name="unidad_longitudinal_detalle"),
    path("productos/<int:pk>/medicion-longitudinal/", views_longitudinal.medicion_longitudinal, name="medicion_longitudinal"),
    path("productos/<int:pk>/agregar-existencias/", views.producto_agregar_existencias, name="producto_agregar_existencias"),
    path("requisiciones/<int:pk>/validar/<int:validacion_pk>/productos/<int:producto_pk>/presentaciones/",
         views.requisicion_presentaciones, name="requisicion_presentaciones"),
    path(
        "requisiciones/<int:pk>/validar/<int:validacion_pk>/productos/<int:producto_pk>/agregar-existencias/",
        views.requisicion_agregar_existencias,
        name="requisicion_agregar_existencias",
    ),
    path(
        "preparaciones/<int:pk>/detalles/<int:detalle_pk>/agregar-existencias/",
        views.preparacion_agregar_existencias,
        name="preparacion_agregar_existencias",
    ),
    path("api/productos/buscar/", views.buscar_productos_ajax, name="buscar_productos_ajax"),
    path("productos/<int:pk>/editar/", views.producto_update, name="producto_update"),
    path("ubicaciones/", views.ubicaciones_index, name="ubicaciones"),
    path("ubicaciones/nueva/", views.ubicacion_create, name="ubicacion_create"),
    path("ubicaciones/<int:pk>/", views.ubicacion_detail, name="ubicacion_detail"),
    path(
        "ubicaciones/<int:pk>/editar/", views.ubicacion_update, name="ubicacion_update"
    ),
    path("existencias/", views.existencias_index, name="existencias"),
    path("existencias/nueva/", views.existencia_create, name="existencia_create"),
    path("existencias/<int:pk>/", views.existencia_detail, name="existencia_detail"),
    path(
        "existencias/<int:pk>/ajustar/",
        views.existencia_ajustar,
        name="existencia_ajustar",
    ),
    path(
        "existencias/<int:pk>/trasladar/",
        views.existencia_trasladar,
        name="existencia_trasladar",
    ),
    path(
        "existencias/<int:pk>/restaurar-visibilidad/",
        views.existencia_restaurar_visibilidad,
        name="existencia_restaurar_visibilidad",
    ),
    path(
        "api/almacenes/<int:almacen_id>/ubicaciones/",
        views.ubicaciones_almacen_ajax,
        name="ubicaciones_almacen_ajax",
    ),
    path("cuarentenas/", views.cuarentenas_index, name="cuarentenas"),
    path("cuarentenas/<int:pk>/resolver/", views.cuarentena_resolver, name="cuarentena_resolver"),
    path("incidencias/", views.incidencias_index, name="incidencias"),
    path("incidencias/<int:pk>/resolver/", views.incidencia_resolver, name="incidencia_resolver"),
    path("devoluciones/correcciones/", views.correcciones_devolucion, name="correcciones_devolucion"),
    path("devoluciones/correcciones/solicitar/", views.correccion_devolucion_solicitar, name="correccion_devolucion_solicitar"),
    path("devoluciones/correcciones/<int:pk>/resolver/", views.correccion_devolucion_resolver, name="correccion_devolucion_resolver"),
    path("historial/", views.historial_movimientos, name="historial_movimientos"),
    path("bajas/", views.bajas_index, name="bajas"),
    path("bajas/<int:pk>/", views.baja_detalle, name="baja_detalle"),
    path("bajas/<int:pk>/accion/", views.baja_accion, name="baja_accion"),
    path("bajas/<int:pk>/imprimir/", views.baja_imprimir, name="baja_imprimir"),
    path(
        "cuarentenas/<int:pk>/solicitar-baja/",
        views.baja_solicitar,
        name="baja_solicitar",
    ),
    path(
        "existencias/<int:pk>/editar/",
        views.existencia_update,
        name="existencia_update",
    ),
    path(
        "requisiciones/<int:pk>/validar/",
        views.validar_requisicion,
        name="validar_requisicion",
    ),
    path(
        "requisiciones/<int:pk>/validar/<int:validacion_pk>/verificar-coincidencia/",
        views.verificar_coincidencia_requisicion,
        name="verificar_coincidencia_requisicion",
    ),
    path(
        "requisiciones/<int:pk>/validar/<int:validacion_pk>/detalle/",
        views.validar_requisicion_detalle,
        name="validar_requisicion_detalle",
    ),
    path(
        "requisiciones/<int:pk>/validar/<int:validacion_pk>/reabrir/",
        views.reabrir_validacion_requisicion,
        name="reabrir_validacion_requisicion",
    ),
    path(
        "requisiciones/<int:pk>/recalcular-validacion/",
        views.recalcular_validacion_requisicion,
        name="recalcular_validacion_requisicion",
    ),
    path(
        "requisiciones/<int:pk>/finalizar-validacion/",
        views.finalizar_validacion_requisicion,
        name="finalizar_validacion_requisicion",
    ),
    path(
        "requisiciones/<int:pk>/orden-preparacion/",
        views.orden_preparacion_servicio,
        name="orden_preparacion_servicio",
    ),
    path(
        "preparaciones/<int:pk>/agregar-elemento/",
        views.agregar_elemento_preparacion,
        name="agregar_elemento_preparacion",
    ),
    path(
        "requisiciones/<int:pk>/iniciar-preparacion/",
        views.iniciar_preparacion_servicio,
        name="iniciar_preparacion_servicio",
    ),
    path(
        "preparaciones/<int:pk>/",
        views.preparacion_servicio,
        name="preparacion_servicio",
    ),
    path(
        "preparaciones/<int:pk>/detalles/<int:detalle_pk>/apartado/",
        views.actualizar_apartado_preparacion,
        name="actualizar_apartado_preparacion",
    ),
    path(
        "preparaciones/<int:pk>/detalles/<int:detalle_pk>/apartado-longitudinal/",
        views.actualizar_apartado_longitudinal,
        name="actualizar_apartado_longitudinal",
    ),
    path(
        "preparaciones/<int:pk>/solicitar-reprogramacion/",
        views.solicitar_reprogramacion_entrega,
        name="solicitar_reprogramacion_entrega",
    ),
    path(
        "preparaciones/<int:pk>/finalizar/",
        views.finalizar_preparacion_entrega,
        name="finalizar_preparacion_entrega",
    ),
    path(
        "preparaciones/<int:pk>/generar-vale/",
        views.generar_vale_salida,
        name="generar_vale_salida",
    ),
    path(
        "preparaciones/<int:pk>/salida-adicional/",
        views.generar_salida_adicional,
        name="generar_salida_adicional",
    ),
    path(
        "preparaciones/<int:pk>/material-urgente/",
        views.material_urgente_servicio,
        name="material_urgente_servicio",
    ),
    path(
        "preparaciones/<int:pk>/compra-externa/",
        views.registrar_compra_externa_servicio,
        name="registrar_compra_externa_servicio",
    ),
    path(
        "preparaciones/<int:pk>/compras-externas/nueva/",
        views.compra_externa_servicio,
        name="compra_externa_servicio",
    ),
    path(
        "preparaciones/<int:pk>/compra-externa/<int:compra_pk>/conciliar/",
        views.conciliar_compra_externa_servicio,
        name="conciliar_compra_externa_servicio",
    ),
    path(
        "vales/<int:vale_id>/imprimir/",
        views.imprimir_vale_salida,
        name="imprimir_vale_salida",
    ),
    path(
        "vales/<int:vale_id>/evidencias/",
        views.cargar_evidencia_entrega,
        name="cargar_evidencia_entrega",
    ),
    path(
        "vales/evidencias/<int:evidencia_id>/archivo/",
        views_evidencias_privadas.ver_evidencia_entrega,
        name="ver_evidencia_entrega",
    ),
    path(
        "devoluciones/evidencias/<int:evidencia_id>/archivo/",
        views_evidencias_devolucion_privadas.ver_evidencia_devolucion,
        name="ver_evidencia_devolucion",
    ),
    path(
        "vales/<int:vale_id>/devoluciones/registrar/",
        views.registrar_devolucion,
        name="registrar_devolucion",
    ),
    path(
        "vales/<int:vale_id>/conclusion/",
        proyectos_views.conclusion_visita,
        name="conclusion_visita",
    ),
    path(
        "requisiciones/<int:pk>/visitas/siguiente/",
        proyectos_views.preparar_siguiente_visita,
        name="preparar_siguiente_visita",
    ),
    path(
        "preparaciones/<int:pk>/enviar-almacen/",
        proyectos_views.enviar_siguiente_visita_almacen,
        name="enviar_siguiente_visita_almacen",
    ),
    path(
        "vales/<int:vale_id>/cerrar-servicio/",
        proyectos_views.cerrar_servicio,
        name="cerrar_servicio",
    ),
    path(
        "preparaciones/<int:pk>/confirmar-entrega/",
        views.confirmar_entrega_servicio,
        name="confirmar_entrega_servicio",
    ),
    path(
        "preparaciones/<int:pk>/liberar-personal/",
        views.liberar_personal_visita,
        name="liberar_personal_visita",
    ),
]

# LIC-RC4-D
from apps.licitaciones import views_logistica as logistica_licitacion_views
urlpatterns += [path("paqueteria/licitaciones/<int:pk>/", logistica_licitacion_views.almacen_detalle, name="paqueteria_licitacion")]
