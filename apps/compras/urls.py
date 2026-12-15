from django.urls import path

from . import views, views_adquisiciones, views_autorizaciones, views_cotizaciones, views_proveedores

app_name = "compras"

urlpatterns = [
    path("", views.index, name="index"),
    path("solicitudes/", views.solicitudes, name="solicitudes"),
    path("solicitudes/productos/buscar/", views.buscar_productos, name="buscar_productos"),
    path("solicitudes/<int:pk>/", views.solicitud_detalle, name="solicitud_detalle"),
    path("solicitudes/<int:pk>/documento/", views.solicitud_documento, name="solicitud_documento"),
    path("solicitudes/<int:pk>/partidas/<int:partida_id>/revisar/", views.revisar_partida, name="revisar_partida"),
    path("solicitudes/<int:solicitud_id>/alcance/solicitar/", views_autorizaciones.solicitar_validacion_alcance_view, name="solicitar_validacion_alcance"),
    path("alcances/<int:pk>/", views_autorizaciones.validacion_alcance_detalle_compras, name="validacion_alcance_detalle"),
    path("proveedores/", views_proveedores.proveedores, name="proveedores"),
    path("proveedores/nuevo/", views_proveedores.proveedor_nuevo, name="proveedor_nuevo"),
    path("proveedores/<int:pk>/editar/", views_proveedores.proveedor_editar, name="proveedor_editar"),
    path("capturar-propuestas/", views_cotizaciones.propuestas_autorizadas, name="propuestas_autorizadas"),
    path("cotizaciones-proveedor/", views_cotizaciones.cotizaciones_proveedor, name="cotizaciones_proveedor"),
    path("comparativos/", views_cotizaciones.comparativos_compra, name="comparativos_compra"),
    path("solicitudes/<int:solicitud_id>/cotizaciones/nueva/", views_cotizaciones.cotizacion_nueva, name="cotizacion_nueva"),
    path("cotizaciones-proveedor/<int:pk>/", views_cotizaciones.cotizacion_detalle, name="cotizacion_detalle"),
    path("cotizaciones-proveedor/<int:pk>/editar/", views_cotizaciones.cotizacion_editar, name="cotizacion_editar"),
    path("documentos-proveedor/<int:pk>/", views_cotizaciones.documento_cotizacion, name="documento_cotizacion"),
    path("solicitudes/<int:solicitud_id>/comparativo/", views_cotizaciones.comparativo, name="comparativo"),
    path("solicitudes/<int:solicitud_id>/comparativo/partidas/<int:partida_id>/seleccionar/", views_cotizaciones.seleccionar, name="seleccionar_oferta"),
    path("solicitudes/<int:solicitud_id>/comparativo/candidatos/actualizar/", views_cotizaciones.candidato_oferta, name="candidato_oferta"),
    path("solicitudes/<int:solicitud_id>/comparativo/candidatos/presentar/", views_cotizaciones.presentar_candidatos_view, name="presentar_candidatos"),
    path("solicitudes/<int:solicitud_id>/comparativo/preparar/", views_cotizaciones.preparar, name="preparar_comparativo"),
    path("comparativos/<int:comparativo_id>/solicitar-autorizacion/", views_autorizaciones.solicitar_autorizacion, name="solicitar_autorizacion"),
    path("autorizaciones/<int:pk>/", views_autorizaciones.autorizacion_detalle_compras, name="autorizacion_detalle"),
    path("adjudicaciones/<int:pk>/", views_autorizaciones.adjudicacion_detalle_compras, name="adjudicacion_detalle"),
    path("adjudicaciones/<int:adjudicacion_id>/crear-ordenes/", views_adquisiciones.crear_ordenes_adjudicacion, name="crear_ordenes_adjudicacion"),
    path("autorizaciones/<int:autorizacion_id>/crear-ordenes/", views_adquisiciones.crear_ordenes, name="crear_ordenes"),
    path("ordenes/", views_adquisiciones.ordenes, name="ordenes"),
    path("ordenes/<int:pk>/", views_adquisiciones.orden_detalle, name="orden_detalle"),
    path("ordenes/<int:pk>/solicitar-pago/", views_adquisiciones.solicitar_pago_view, name="solicitar_pago"),
    path("ordenes/<int:pk>/confirmar-proveedor/", views_adquisiciones.confirmar_proveedor_view, name="confirmar_proveedor"),
    path("ordenes/<int:pk>/envios/", views_adquisiciones.registrar_envio_view, name="registrar_envio"),
    path("envios/<int:envio_id>/reportar-entrega/", views_adquisiciones.reportar_entrega_envio_view, name="reportar_entrega_envio"),
    path("documentos-adquisicion/<str:tipo>/<int:pk>/", views_adquisiciones.documento_pago, name="documento_adquisicion"),
    path("ofertas/<int:oferta_id>/validar-alternativa/", views_cotizaciones.validar_alternativa_view, name="validar_alternativa"),
]

# LIC-RC4-C
from apps.licitaciones import views_pagos as pagos_licitacion_views
urlpatterns += [path("licitaciones/adquisiciones/", pagos_licitacion_views.compras_bandeja, name="licitaciones_adquisiciones"), path("licitaciones/adquisiciones/<int:pk>/", pagos_licitacion_views.compras_detalle, name="licitacion_adquisicion_detalle"), path("licitaciones/adquisiciones/<int:pk>/evidencia/", pagos_licitacion_views.evidencia_compras, name="licitacion_adquisicion_evidencia"), path("licitaciones/comprobantes/<int:pk>/", pagos_licitacion_views.comprobante_compras, name="licitacion_comprobante_pago")]
