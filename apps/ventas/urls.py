from django.urls import path

from . import views

app_name = "ventas"

urlpatterns = [
    path("", views.ventas_index, name="index"),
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
    path(
        "expedientes/<int:expediente_pk>/cotizaciones/nueva/",
        views.cotizacion_create,
        name="cotizacion_create",
    ),
    path("cotizaciones/<int:pk>/", views.cotizacion_detail, name="cotizacion_detail"),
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
        views.cotizacion_generar_requisicion_material,
        name="cotizacion_generar_requisicion_material",
    ),
    path(
        "requisiciones/material/<int:pk>/",
        views.requisicion_material_detail,
        name="requisicion_material_detail",
    ),
    path(
        "requisiciones/material/<int:pk>/pdf/",
        views.requisicion_material_pdf,
        name="requisicion_material_pdf",
    ),
    path(
        "requisiciones/material/<int:pk>/resultado-almacen/",
        views.requisicion_material_resultado_almacen,
        name="requisicion_material_resultado_almacen",
    ),
    path(
        "requisiciones/material/<int:pk>/resultado-almacen/<int:validacion_pk>/decidir/",
        views.requisicion_material_decidir_validacion,
        name="requisicion_material_decidir_validacion",
    ),
    path(
        "resultados-almacen/", views.resultados_almacen_index, name="resultados_almacen"
    ),
    path(
        "ajax/productos-almacen/buscar/",
        views.buscar_productos_almacen_ajax,
        name="buscar_productos_almacen_ajax",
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
        "site-surveys/",
        views.site_surveys_index,
        name="site_surveys_index",
    ),
    path(
        "site-surveys/<int:pk>/",
        views.site_survey_detail,
        name="site_survey_detail",
    ),
    path(
        "site-surveys/<int:pk>/marcar-revisado/",
        views.site_survey_marcar_revisado,
        name="site_survey_marcar_revisado",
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
        "ajax/clientes/opciones/",
        views.cliente_opciones_ajax,
        name="cliente_opciones_ajax",
    ),
]
