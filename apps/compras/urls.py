from django.urls import path

from . import views, views_autorizaciones, views_cotizaciones, views_proveedores

app_name = "compras"

urlpatterns = [
    path("", views.index, name="index"),
    path("solicitudes/", views.solicitudes, name="solicitudes"),
    path("solicitudes/productos/buscar/", views.buscar_productos, name="buscar_productos"),
    path("solicitudes/<int:pk>/", views.solicitud_detalle, name="solicitud_detalle"),
    path("solicitudes/<int:pk>/documento/", views.solicitud_documento, name="solicitud_documento"),
    path("solicitudes/<int:pk>/partidas/<int:partida_id>/revisar/", views.revisar_partida, name="revisar_partida"),
    path("proveedores/", views_proveedores.proveedores, name="proveedores"),
    path("proveedores/nuevo/", views_proveedores.proveedor_nuevo, name="proveedor_nuevo"),
    path("proveedores/<int:pk>/editar/", views_proveedores.proveedor_editar, name="proveedor_editar"),
    path("cotizaciones-proveedor/", views_cotizaciones.cotizaciones_proveedor, name="cotizaciones_proveedor"),
    path("comparativos/", views_cotizaciones.comparativos_compra, name="comparativos_compra"),
    path("solicitudes/<int:solicitud_id>/cotizaciones/nueva/", views_cotizaciones.cotizacion_nueva, name="cotizacion_nueva"),
    path("cotizaciones-proveedor/<int:pk>/", views_cotizaciones.cotizacion_detalle, name="cotizacion_detalle"),
    path("cotizaciones-proveedor/<int:pk>/editar/", views_cotizaciones.cotizacion_editar, name="cotizacion_editar"),
    path("documentos-proveedor/<int:pk>/", views_cotizaciones.documento_cotizacion, name="documento_cotizacion"),
    path("solicitudes/<int:solicitud_id>/comparativo/", views_cotizaciones.comparativo, name="comparativo"),
    path("solicitudes/<int:solicitud_id>/comparativo/partidas/<int:partida_id>/seleccionar/", views_cotizaciones.seleccionar, name="seleccionar_oferta"),
    path("solicitudes/<int:solicitud_id>/comparativo/preparar/", views_cotizaciones.preparar, name="preparar_comparativo"),
    path("comparativos/<int:comparativo_id>/solicitar-autorizacion/", views_autorizaciones.solicitar_autorizacion, name="solicitar_autorizacion"),
    path("autorizaciones/<int:pk>/", views_autorizaciones.autorizacion_detalle_compras, name="autorizacion_detalle"),
    path("ofertas/<int:oferta_id>/validar-alternativa/", views_cotizaciones.validar_alternativa_view, name="validar_alternativa"),
]
