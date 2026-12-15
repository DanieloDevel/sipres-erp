from django.urls import path

from . import views


app_name = "finanzas"

urlpatterns = [
    path("", views.index, name="index"),
    path("emisores/", views.emisores, name="emisores"),
    path("emisores/nuevo/", views.emisor_nuevo, name="emisor_nuevo"),
    path("emisores/<int:pk>/", views.emisor_detalle, name="emisor_detalle"),
    path("emisores/<int:pk>/editar/", views.emisor_editar, name="emisor_editar"),
    path("emisores/<int:pk>/desactivar/", views.emisor_desactivar, name="emisor_desactivar"),
    path("emisores/<int:emisor_pk>/configuraciones/nueva/", views.configuracion_nueva, name="configuracion_nueva"),
    path("configuraciones/<int:pk>/editar/", views.configuracion_editar, name="configuracion_editar"),
    path("configuraciones/<int:pk>/activar/", views.configuracion_activar, name="configuracion_activar"),
    path("prefacturas/", views.prefacturas, name="prefacturas"),
    path("prefacturas/preparacion-fiscal/", views.clasificaciones_fiscales, name="clasificaciones_fiscales"),
    path("prefacturas/preparacion-fiscal/<int:cotizacion_pk>/", views.clasificacion_fiscal_detalle, name="clasificacion_fiscal_detalle"),
    path("prefacturas/catalogo-fiscal/buscar/", views.buscar_catalogo_fiscal, name="buscar_catalogo_fiscal"),
    path("prefacturas/claves-sat/buscar/", views.buscar_claves_sat, name="buscar_claves_sat"),
    path("prefacturas/nueva/", views.prefactura_nueva, name="prefactura_nueva"),
    path("prefacturas/vinculadas/crear/", views.prefactura_vinculada_crear, name="prefactura_vinculada_crear"),
    path("prefacturas/vinculadas/preparar/", views.prefactura_vinculada_preparar, name="prefactura_vinculada_preparar"),
    path("prefacturas/vinculadas/unidades/buscar/", views.buscar_unidades_editor, name="buscar_unidades_editor"),
    path("prefacturas/vinculadas/borrador/<int:pk>/pdf/", views.prefactura_vinculada_borrador_pdf, name="prefactura_vinculada_borrador_pdf"),
    path("prefacturas/<int:pk>/", views.prefactura_detalle, name="prefactura_detalle"),
    path("prefacturas/<int:pk>/pdf/", views.prefactura_pdf, name="prefactura_pdf"),
    path("prefacturas/<int:pk>/editar/", views.prefactura_editar, name="prefactura_editar"),
    path("receptores/versionar/", views.receptor_versionar, name="receptor_versionar"),
    path("catalogos-sat/", views.catalogos_sat, name="catalogos_sat"),
    path("catalogos-sat/<int:pk>/", views.catalogo_sat_detalle, name="catalogo_sat_detalle"),
    path("catalogos-sat/<int:pk>/validar/", views.catalogo_sat_validar, name="catalogo_sat_validar"),
    path("catalogos-sat/<int:pk>/aprobar/", views.catalogo_sat_aprobar, name="catalogo_sat_aprobar"),
    path("catalogos-sat/<int:pk>/promover/", views.catalogo_sat_promover, name="catalogo_sat_promover"),
]

# LIC-RC4-F: solicitudes fiscales de Licitaciones.
from apps.licitaciones import views_facturacion
urlpatterns += [path('licitaciones/',views_facturacion.bandeja,name='licitaciones_bandeja'),path('licitaciones/<int:pk>/preparar/',views_facturacion.preparar,name='licitacion_preparar'),path('licitaciones/<int:pk>/cobros/',views_facturacion.cobros,name='licitacion_cobros'),path('licitaciones/<int:pk>/<str:tipo>/<int:registro>/archivo/',views_facturacion.archivo,name='licitacion_archivo')]
