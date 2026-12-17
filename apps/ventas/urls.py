from django.urls import path

from apps.proyectos import views as proyectos_views

from . import views, views_media, views_folios

app_name = "ventas"

urlpatterns = [
    path("folios/", views_folios.folios_index, name="folios_index"),
    path("folios/conciliacion/", views_folios.folios_conciliar, name="folios_conciliar"),
    path("folios/reservar-excel/", views_folios.folios_reservar_excel, name="folios_reservar_excel"),
    path("folios/<int:pk>/", views_folios.folio_detalle, name="folio_detalle"),
    path("folios/<int:pk>/utilizar/", views_folios.folio_marcar_utilizado, name="folio_marcar_utilizado"),
    path("folios/<int:pk>/cancelar/", views_folios.folio_cancelar, name="folio_cancelar"),
    path("folios/<int:pk>/corregir/", views_folios.folio_corregir, name="folio_corregir"),
    path(
        "imagenes/catalogo/<path:nombre>",
        views_media.imagen_cotizacion_protegida,
        {"coleccion": "catalogo"},
        name="imagen_catalogo_protegida",
    ),
    path(
        "imagenes/conceptos/<path:nombre>",
        views_media.imagen_cotizacion_protegida,
        {"coleccion": "conceptos"},
        name="imagen_concepto_protegida",
    ),
    path(
        "imagenes/almacen/<path:nombre>",
        views_media.imagen_cotizacion_protegida,
        {"coleccion": "almacen"},
        name="imagen_almacen_protegida",
    ),
    path("adicionales/", views.adicionales_por_cotizar, name="adicionales_por_cotizar"),
    path("cotizaciones/<int:original_pk>/adicional/crear/", views.cotizacion_adicional_crear, name="cotizacion_adicional_crear"),
    path("cotizaciones/<int:pk>/adicionales/<int:concepto_pk>/importar/", views.cotizacion_adicional_importar, name="cotizacion_adicional_importar"),
    path("cotizaciones/<int:pk>/adicionales/importar-varios/", views.cotizacion_adicional_importar_varios, name="cotizacion_adicional_importar_varios"),
    path("", views.ventas_index, name="index"),
    path(
        "seguimiento-servicios/",
        views.seguimiento_servicios_index,
        name="seguimiento_servicios",
    ),
    path("clientes/", views.clientes_index, name="clientes"),
    path("clientes/nuevo/", views.cliente_create, name="cliente_create"),
    path("clientes/<int:pk>/", views.cliente_detail, name="cliente_detail"),
    path("clientes/<int:pk>/editar/", views.cliente_update, name="cliente_update"),
    path(
        "clientes/<int:cliente_pk>/fiscal/",
        views.cliente_fiscal_update,
        name="cliente_fiscal_update",
    ),
    path(
        "clientes/<int:cliente_pk>/contactos/nuevo/",
        views.contacto_create,
        name="contacto_create",
    ),
    path("contactos/<int:pk>/editar/", views.contacto_update, name="contacto_update"),
    path(
        "clientes/<int:cliente_pk>/direcciones/nueva/",
        views.direccion_create,
        name="direccion_create",
    ),
    path(
        "direcciones/<int:pk>/editar/", views.direccion_update, name="direccion_update"
    ),
    path("expedientes/", views.expedientes_index, name="expedientes"),
    path("expedientes/nuevo/", views.expediente_create, name="expediente_create"),
    path("expedientes/<int:pk>/", views.expediente_detail, name="expediente_detail"),
    path(
        "expedientes/<int:pk>/editar/",
        views.expediente_update,
        name="expediente_update",
    ),
    path(
        "catalogo/productos/", views.catalogo_productos_index, name="catalogo_productos"
    ),
    path(
        "catalogo/servicios/", views.catalogo_servicios_index, name="catalogo_servicios"
    ),
    path("catalogo/", views.catalogo_index, name="catalogo"),
    path("catalogo/nuevo/", views.producto_create, name="producto_create"),
    path("catalogo/<int:pk>/", views.producto_detail, name="producto_detail"),
    path("catalogo/<int:pk>/editar/", views.producto_update, name="producto_update"),
    path(
        "catalogo/<int:producto_pk>/precios/nuevo/",
        views.precio_producto_create,
        name="precio_producto_create",
    ),
    path(
        "catalogo/precios/<int:pk>/editar/",
        views.precio_producto_update,
        name="precio_producto_update",
    ),
    path("cotizaciones/", views.cotizaciones_index, name="cotizaciones"),
    path("cotizaciones/revision-ventas/", views.cotizaciones_revision_ventas, name="cotizaciones_revision_ventas"),
    path("cotizaciones/revision/<int:pk>/", views.cotizacion_revision_ventas_detail, name="cotizacion_revision_ventas_detail"),
    path("cotizaciones/revision/<int:pk>/aprobar/", views.cotizacion_revision_ventas_aprobar, name="cotizacion_revision_ventas_aprobar"),
    path("cotizaciones/revision/<int:pk>/corregir/", views.cotizacion_revision_ventas_corregir, name="cotizacion_revision_ventas_corregir"),
    path(
        "expedientes/<int:expediente_pk>/cotizaciones/nueva/",
        views.cotizacion_create,
        name="cotizacion_create",
    ),
    path("cotizaciones/<int:pk>/", views.cotizacion_detail, name="cotizacion_detail"),
    path(
        "cotizaciones/<int:pk>/consulta/",
        views.cotizacion_consulta_transversal,
        name="cotizacion_consulta_transversal",
    ),
    path(
        "cotizaciones/<int:pk>/agregar-producto/",
        views.cotizacion_agregar_producto,
        name="cotizacion_agregar_producto",
    ),
    path(
        "cotizaciones/<int:pk>/agregar-manual/",
        views.cotizacion_agregar_manual,
        name="cotizacion_agregar_manual",
    ),
    path(
        "cotizaciones/detalles/<int:pk>/eliminar/",
        views.cotizacion_detalle_delete,
        name="cotizacion_detalle_delete",
    ),
    path(
        "cotizaciones/detalles/<int:pk>/editar/",
        views.cotizacion_detalle_update,
        name="cotizacion_detalle_update",
    ),
    path(
        "ajax/cotizaciones/detalles/<int:pk>/duplicar/",
        views.cotizacion_detalle_duplicar,
        name="cotizacion_detalle_duplicar",
    ),
    path(
        "ajax/cotizaciones/detalles/<int:pk>/mejorar-titulo/",
        views.cotizacion_detalle_mejorar_titulo,
        name="cotizacion_detalle_mejorar_titulo",
    ),
    path(
        "cotizaciones/detalles/<int:pk>/guardar-catalogo/",
        views.cotizacion_detalle_guardar_catalogo,
        name="cotizacion_detalle_guardar_catalogo",
    ),
    path(
        "cotizaciones/detalles/<int:pk>/actualizar-linea/",
        views.cotizacion_detalle_inline_update,
        name="cotizacion_detalle_inline_update",
    ),
    path(
        "cotizaciones/<int:pk>/enviar-revision/",
        views.cotizacion_enviar_revision,
        name="cotizacion_enviar_revision",
    ),
    path(
        "cotizaciones/<int:pk>/sugerencias/<int:regla_pk>/agregar/",
        views.cotizacion_agregar_servicio_sugerido,
        name="cotizacion_agregar_servicio_sugerido",
    ),
    path(
        "cotizaciones/<int:pk>/sugerencias/<int:regla_pk>/ignorar/",
        views.cotizacion_ignorar_servicio_sugerido,
        name="cotizacion_ignorar_servicio_sugerido",
    ),
    path(
        "cotizaciones/<int:pk>/vista-previa/",
        views.cotizacion_preview,
        name="cotizacion_preview",
    ),
    path(
        "cotizaciones/enviar/",
        views.cotizaciones_envio_index,
        name="cotizaciones_envio",
    ),
    path(
        "cotizaciones/<int:pk>/enviar/whatsapp/",
        views.cotizacion_envio_whatsapp,
        name="cotizacion_envio_whatsapp",
    ),
    path(
        "cotizaciones/<int:pk>/enviar/correo/",
        views.cotizacion_envio_correo,
        name="cotizacion_envio_correo",
    ),
    path(
        "cotizaciones/<int:pk>/enviar/marcar-impresa/",
        views.cotizacion_envio_marcar_impresa,
        name="cotizacion_envio_marcar_impresa",
    ),
    path("cotizaciones/<int:pk>/pdf/", views.cotizacion_pdf, name="cotizacion_pdf"),
    path(
        "cotizaciones/<int:pk>/revision-pdf/",
        views.cotizacion_revision_pdf,
        name="cotizacion_revision_pdf",
    ),
    path(
        "cotizaciones/<int:pk>/reordenar-partidas/",
        views.cotizacion_reordenar_detalles,
        name="cotizacion_reordenar_detalles",
    ),
    path(
        "ajax/cotizaciones/detalles/<int:pk>/producto-imagen/guardar/",
        views.cotizacion_producto_imagen_guardar_ajax,
        name="cotizacion_producto_imagen_guardar_ajax",
    ),
    path(
        "ajax/cotizaciones/detalles/<int:pk>/producto-imagen/eliminar/",
        views.cotizacion_producto_imagen_eliminar_ajax,
        name="cotizacion_producto_imagen_eliminar_ajax",
    ),
    path(
        "ajax/cotizaciones/<int:pk>/configuracion/",
        views.cotizacion_configuracion_ajax,
        name="cotizacion_configuracion_ajax",
    ),
    path(
        "ajax/cotizaciones/<int:pk>/validar/",
        views.cotizacion_validar_ajax,
        name="cotizacion_validar_ajax",
    ),
    path(
        "ajax/cotizaciones/<int:pk>/detalles/guardar-cambios/",
        views.cotizacion_detalles_guardar_cambios_ajax,
        name="cotizacion_detalles_guardar_cambios_ajax",
    ),
    path(
        "ajax/cotizaciones/<int:pk>/duplicados/aceptar/",
        views.cotizacion_duplicado_aceptar_ajax,
        name="cotizacion_duplicado_aceptar_ajax",
    ),
    path(
        "ajax/cotizaciones/<int:pk>/duplicados/eliminar/",
        views.cotizacion_duplicado_eliminar_ajax,
        name="cotizacion_duplicado_eliminar_ajax",
    ),
    path(
        "cotizaciones/<int:pk>/enviar/confirmar/",
        views.cotizacion_envio_confirmar,
        name="cotizacion_envio_confirmar",
    ),
    path(
        "cotizaciones/<int:pk>/cliente/acepta/",
        views.cotizacion_cliente_acepta,
        name="cotizacion_cliente_acepta",
    ),
    path(
        "cotizaciones/<int:pk>/cliente/rechaza/",
        views.cotizacion_cliente_rechaza,
        name="cotizacion_cliente_rechaza",
    ),
    path(
        "cotizaciones/aceptadas/",
        views.cotizaciones_aceptadas_index,
        name="cotizaciones_aceptadas",
    ),
    path(
        "cotizaciones/<int:pk>/anticipo/",
        views.cotizacion_registrar_anticipo,
        name="cotizacion_registrar_anticipo",
    ),
    path(
        "cotizaciones/<int:pk>/nota-remision/<int:pago_id>/",
        views.cotizacion_nota_remision_pdf,
        name="cotizacion_nota_remision_pdf",
    ),
    path(
        "cotizaciones/<int:pk>/enviar-proyectos/",
        views.cotizacion_enviar_proyectos,
        name="cotizacion_enviar_proyectos",
    ),
    path(
        "proyectos/cotizaciones-aprobadas/",
        proyectos_views.proyectos_cotizaciones_aprobadas,
        name="proyectos_cotizaciones_aprobadas",
    ),
    path(
        "cotizaciones/<int:pk>/solicitar-ajuste-cliente/",
        views.cotizacion_solicitar_ajuste_cliente,
        name="cotizacion_solicitar_ajuste_cliente",
    ),
    path(
        "cotizaciones/<int:pk>/copiar-version/",
        views.cotizacion_copiar_nueva_version,
        name="cotizacion_copiar_nueva_version",
    ),
    path(
        "cotizaciones/grupo/<int:consecutivo>/versiones/",
        views.cotizacion_versiones_index,
        name="cotizacion_versiones",
    ),
    path(
        "cotizaciones/<int:pk>/generar-requisicion-material/",
        proyectos_views.cotizacion_generar_requisicion_material,
        name="cotizacion_generar_requisicion_material",
    ),
    path(
        "requisiciones/material/<int:pk>/",
        views.requisicion_material_detail,
        name="requisicion_material_detail",
    ),
    path(
        "proyectos/visitas/<int:pk>/conciliacion-materiales/",
        proyectos_views.proyectos_conciliacion_visita,
        name="proyectos_conciliacion_visita",
    ),
    path(
        "visitas/<int:pk>/conciliacion-materiales/",
        views.ventas_conciliacion_visita,
        name="ventas_conciliacion_visita",
    ),
    path(
        "proyectos/requisiciones/<int:pk>/conciliacion-servicio/",
        proyectos_views.proyectos_conciliacion_servicio,
        name="proyectos_conciliacion_servicio",
    ),
    path(
        "requisiciones/<int:pk>/conciliacion-servicio/",
        views.ventas_conciliacion_servicio,
        name="ventas_conciliacion_servicio",
    ),
    path(
        "proyectos/requisiciones/<int:pk>/enviar-almacen/",
        proyectos_views.proyectos_enviar_requisicion_almacen,
        name="proyectos_enviar_requisicion_almacen",
    ),
    path(
        "requisiciones/material/<int:pk>/pdf/",
        views.requisicion_material_pdf,
        name="requisicion_material_pdf",
    ),
    path(
        "proyectos/requisiciones/<int:pk>/resultado-almacen/",
        proyectos_views.proyectos_resultado_almacen,
        name="proyectos_resultado_almacen",
    ),
    path(
        "proyectos/requisiciones/<int:pk>/resultado-almacen/<int:validacion_pk>/decidir/",
        proyectos_views.requisicion_material_decidir_validacion_proyectos,
        name="requisicion_material_decidir_validacion_proyectos",
    ),
    path(
        "proyectos/requisiciones/<int:pk>/resultado-almacen/confirmar/",
        proyectos_views.requisicion_material_confirmar_decisiones_proyectos,
        name="requisicion_material_confirmar_decisiones_proyectos",
    ),
    path(
        "proyectos/requisiciones/<int:requisicion_pk>/visitas/<int:pk>/programar/",
        proyectos_views.proyectos_programar_visita,
        name="proyectos_programar_visita",
    ),
    path(
        "proyectos/resultados-almacen/",
        proyectos_views.proyectos_resultados_almacen_index,
        name="proyectos_resultados_almacen",
    ),
    path(
        "ajax/productos-almacen/buscar/",
        views.buscar_productos_almacen_ajax,
        name="buscar_productos_almacen_ajax",
    ),
    path(
        "ajax/cotizaciones/detalles/<int:pk>/existencia/",
        views.consultar_existencia_detalle_ajax,
        name="consultar_existencia_detalle_ajax",
    ),
    path(
        "ajax/claves-sat/buscar/",
        views.buscar_claves_sat_ajax,
        name="buscar_claves_sat_ajax",
    ),
    path(
        "ajax/cotizaciones/detalles/<int:pk>/guardar-clave-sat/",
        views.guardar_clave_sat_detalle_ajax,
        name="guardar_clave_sat_detalle_ajax",
    ),
    path(
        "asignacion-site-surveys/",
        views.site_surveys_asignacion_index,
        name="site_surveys_asignacion_index",
    ),
    path(
        "asignacion-site-surveys/<int:pk>/reasignar/",
        views.site_survey_reasignar_expediente,
        name="site_survey_reasignar_expediente",
    ),
    path(
        "site-surveys/",
        views.site_surveys_index,
        name="site_surveys_index",
    ),
    path(
        "site-surveys/importar/",
        views.site_survey_importar_archivo,
        name="site_survey_importar_archivo",
    ),
    path(
        "site-surveys/<int:pk>/",
        views.site_survey_detail,
        name="site_survey_detail",
    ),
    path(
        "site-surveys/<int:pk>/asignar-cotizador/",
        views.site_survey_asignar_cotizador,
        name="site_survey_asignar_cotizador",
    ),
    path(
        "site-surveys/<int:pk>/consulta/",
        views.site_survey_consulta_transversal,
        name="site_survey_consulta_transversal",
    ),
    path(
        "site-surveys/<int:pk>/marcar-revisado/",
        views.site_survey_marcar_revisado,
        name="site_survey_marcar_revisado",
    ),
    path(
        "site-surveys/<int:pk>/instaladores/<int:asignacion_pk>/vincular/",
        views.site_survey_vincular_instalador,
        name="site_survey_vincular_instalador",
    ),
    path(
        "site-surveys/<int:pk>/registrar-cliente/",
        views.site_survey_registrar_cliente,
        name="site_survey_registrar_cliente",
    ),
    path(
        "site-surveys/<int:pk>/vincular-cliente/",
        views.site_survey_vincular_cliente,
        name="site_survey_vincular_cliente",
    ),
    path(
        "site-surveys/<int:pk>/crear-expediente/",
        views.site_survey_crear_expediente,
        name="site_survey_crear_expediente",
    ),
    path(
        "site-surveys/<int:pk>/crear-cotizacion/",
        views.site_survey_crear_cotizacion,
        name="site_survey_crear_cotizacion",
    ),
    path(
        "site-surveys/<int:pk>/sugerencias-cotizacion/",
        views.site_survey_sugerencias_cotizacion,
        name="site_survey_sugerencias_cotizacion",
    ),
    path(
        "site-surveys/<int:pk>/sugerencias-cotizacion/agregar/",
        views.site_survey_agregar_sugerencia_cotizacion,
        name="site_survey_agregar_sugerencia_cotizacion",
    ),
    path(
        "site-surveys/<int:pk>/sugerencias-cotizacion/agregar-varias/",
        views.site_survey_agregar_sugerencias_masivas,
        name="site_survey_agregar_sugerencias_masivas",
    ),
    path(
        "site-surveys/<int:pk>/sugerencias-cotizacion/completar/",
        views.site_survey_completar_revision_propuestas,
        name="site_survey_completar_revision_propuestas",
    ),
    path(
        "site-surveys/<int:pk>/sugerencias-cotizacion/<int:revision_pk>/recuperar/",
        views.site_survey_recuperar_propuesta,
        name="site_survey_recuperar_propuesta",
    ),
    path(
        "ajax/clientes/opciones/",
        views.cliente_opciones_ajax,
        name="cliente_opciones_ajax",
    ),
]

# Defensa en profundidad para acceso directo: protege también POST/JSON y no
# solo enlaces de las bandejas. Se excluyen deliberadamente las revisiones
# de Dirección/Proyectos y las vistas de consulta transversal por expediente.
from apps.ventas.services.bandeja_cotizador import (
    proteger_cotizacion_trabajo,
    proteger_site_survey_trabajo,
)

_RUTAS_COTIZACION_TRABAJO = {
    "cotizacion_detail", "cotizacion_agregar_producto", "cotizacion_agregar_manual",
    "cotizacion_enviar_revision", "cotizacion_agregar_servicio_sugerido",
    "cotizacion_ignorar_servicio_sugerido", "cotizacion_preview",
    "cotizacion_reordenar_detalles", "cotizacion_configuracion_ajax",
    "cotizacion_validar_ajax", "cotizacion_detalles_guardar_cambios_ajax",
    "cotizacion_duplicado_aceptar_ajax", "cotizacion_duplicado_eliminar_ajax",
    "cotizacion_copiar_nueva_version",
    "cotizacion_adicional_importar", "cotizacion_adicional_importar_varios",
}
_RUTAS_DETALLE_TRABAJO = {
    "cotizacion_detalle_delete", "cotizacion_detalle_update",
    "cotizacion_detalle_duplicar", "cotizacion_detalle_mejorar_titulo",
    "cotizacion_detalle_guardar_catalogo", "cotizacion_detalle_inline_update",
    "cotizacion_producto_imagen_guardar_ajax", "cotizacion_producto_imagen_eliminar_ajax",
    "consultar_existencia_detalle_ajax", "guardar_clave_sat_detalle_ajax",
}
_RUTAS_SITE_SURVEY_TRABAJO = {
    "site_survey_detail", "site_survey_marcar_revisado",
    "site_survey_vincular_instalador", "site_survey_registrar_cliente",
    "site_survey_vincular_cliente",
    "site_survey_crear_expediente", "site_survey_crear_cotizacion",
    "site_survey_sugerencias_cotizacion", "site_survey_agregar_sugerencia_cotizacion",
    "site_survey_agregar_sugerencias_masivas",
    "site_survey_completar_revision_propuestas", "site_survey_recuperar_propuesta",
}
for _patron in urlpatterns:
    if _patron.name in _RUTAS_COTIZACION_TRABAJO:
        _patron.callback = proteger_cotizacion_trabajo(_patron.callback)
    elif _patron.name in _RUTAS_DETALLE_TRABAJO:
        _patron.callback = proteger_cotizacion_trabajo(_patron.callback, tipo="detalle")
    elif _patron.name in {"cotizacion_pdf", "cotizacion_revision_pdf"}:
        _patron.callback = proteger_cotizacion_trabajo(_patron.callback, tipo="pdf")
    elif _patron.name == "cotizacion_versiones":
        _patron.callback = proteger_cotizacion_trabajo(_patron.callback, tipo="versiones")
    elif _patron.name in _RUTAS_SITE_SURVEY_TRABAJO:
        _patron.callback = proteger_site_survey_trabajo(_patron.callback)
