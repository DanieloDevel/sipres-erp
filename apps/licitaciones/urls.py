from django.urls import path
from . import views, views_expedientes

app_name = "licitaciones"
urlpatterns = [
    path("expedientes/", views_expedientes.expedientes, name="expedientes"),
    path("expedientes/nuevo/", views_expedientes.expediente_form, name="expediente_nuevo"),
    path("expedientes/<uuid:uuid>/", views_expedientes.expediente_detalle, name="expediente_detalle"),
    path("expedientes/<uuid:uuid>/editar/", views_expedientes.expediente_form, name="expediente_editar"),
    path("", views.index, name="index"),
    path("dependencias/", views.dependencias, name="dependencias"),
    path("dependencias/nueva/", views.dependencia_form, name="dependencia_nueva"),
    path("dependencias/<int:pk>/editar/", views.dependencia_form, name="dependencia_editar"),
    path("empresas/", views.empresas, name="empresas"),
    path("empresas/<int:pk>/configurar/", views.empresa_configurar, name="empresa_configurar"),
]

# LIC-RC3-A: documentación del expediente.
from . import views_documentos
urlpatterns += [
    path("expedientes/<uuid:uuid>/documentos/", views_documentos.documentos, name="expediente_documentos"),
    path("expedientes/<uuid:uuid>/documentos/<int:pk>/descargar/", views_documentos.descargar, name="expediente_documento_descargar"),
]

# LIC-RC3-B: repositorio empresarial.
from . import views_repositorio
urlpatterns += [
    path("repositorio/", views_repositorio.repositorio, name="repositorio"),
    path("repositorio/version/<int:pk>/descargar/", views_repositorio.descargar, name="repositorio_descargar"),
    path("expedientes/<uuid:uuid>/documentos/reutilizar/", views_repositorio.reutilizar, name="expediente_documento_reutilizar"),
]

# LIC-RC3-C: calendario y agenda.
from . import views_eventos
urlpatterns += [
    path("calendario/", views_eventos.calendario, name="calendario"),
    path("expedientes/<uuid:uuid>/agenda/", views_eventos.agenda, name="expediente_agenda"),
]

# LIC-RC3-D: investigación de mercado.
from . import views_mercado
urlpatterns += [
    path("expedientes/<uuid:uuid>/mercado/", views_mercado.mercado, name="expediente_mercado"),
]

# LIC-RC3-E: propuesta económica.
from . import views_economia
urlpatterns += [
    path("expedientes/<uuid:uuid>/economia/", views_economia.economia, name="expediente_economia"),
]

# LIC-RC3-F: revisión de propuesta.
from . import views_revision
urlpatterns += [path("expedientes/<uuid:uuid>/revision-final/", views_revision.revision, name="expediente_revision")]

# LIC-RC4-A
from . import views_seguimiento
urlpatterns += [path("expedientes/<uuid:uuid>/seguimiento/", views_seguimiento.seguimiento, name="expediente_seguimiento"), path("expedientes/<uuid:uuid>/seguimiento/<str:tipo>/archivo/", views_seguimiento.descargar, name="seguimiento_descargar")]

# LIC-RC4-B
from . import views_adquisiciones
urlpatterns += [path("expedientes/<uuid:uuid>/adquisiciones/", views_adquisiciones.adquisiciones, name="expediente_adquisiciones"), path("expedientes/<uuid:uuid>/adquisiciones/<int:pk>/", views_adquisiciones.detalle, name="adquisicion_detalle")]

# LIC-RC4-D
from apps.licitaciones import views_logistica as logistica_licitacion_views
urlpatterns += [path("expedientes/<uuid:uuid>/adquisiciones/<int:pk>/solicitar-entrega/", logistica_licitacion_views.solicitar_entrega, name="solicitar_entrega_adquisicion")]
# LIC-RC4-E
from . import views_cumplimiento
urlpatterns += [path("expedientes/<uuid:uuid>/cumplimiento/",views_cumplimiento.cumplimiento,name="expediente_cumplimiento"),path("expedientes/<uuid:uuid>/cumplimiento/<str:tipo>/<int:pk>/archivo/",views_cumplimiento.descargar,name="contrato_archivo")]

# LIC-RC4-F
from . import views_facturacion
urlpatterns += [path('expedientes/<uuid:uuid>/facturacion/',views_facturacion.facturacion,name='expediente_facturacion'),path('expedientes/<uuid:uuid>/facturacion/<str:tipo>/<int:registro>/archivo/',views_facturacion.archivo_licitacion,name='facturacion_archivo')]

# LIC-RC4-G
from . import views_reportes
urlpatterns += [path('reportes/', views_reportes.reportes, name='reportes'), path('expedientes/<uuid:uuid>/cierre/', views_reportes.cierre, name='expediente_cierre')]

# LIC-UX-LIC-09: entrega de investigación a Dirección.
from . import views_transferencia_economica
urlpatterns += [path('expedientes/<uuid:uuid>/solicitar-economia/',views_transferencia_economica.solicitar_economia,name='solicitar_economia')]

# LIC-UX-LIC-27: operaciones documentales por lote.
from . import views_documentos_lote
urlpatterns += [
    path('expedientes/<uuid:uuid>/documentos/lote/',views_documentos_lote.lote,name='expediente_documentos_lote'),
    path('expedientes/<uuid:uuid>/documentos/plantilla/',views_documentos_lote.plantilla,name='expediente_documentos_plantilla'),
    path('expedientes/<uuid:uuid>/documentos/paquete/',views_documentos_lote.paquete,name='expediente_documentos_paquete'),
]

# LIC-UX-LIC-28
from . import views_exportacion
urlpatterns += [
    path('expedientes/<uuid:uuid>/exportar/partidas/', views_exportacion.exportar_partidas, name='exportar_partidas'),
    path('expedientes/<uuid:uuid>/exportar/propuesta/<int:version>/', views_exportacion.exportar_propuesta, name='exportar_propuesta'),
]

# LIC-UX-LIC-30
from . import views_equipos
urlpatterns += [
    path('expedientes/<uuid:uuid>/equipos/exportar/',views_equipos.exportar,name='exportar_equipos'),
    path('expedientes/<uuid:uuid>/equipos/fotos/<int:pk>/<str:area>/',views_equipos.foto,name='foto_recepcion'),
]

# LIC-UX-LIC-31
from . import views_garantias
urlpatterns += [
    path('garantias/',views_garantias.centro,name='garantias'),
    path('garantias/exportar/',views_garantias.exportar,name='garantias_exportar'),
    path('garantias/<int:pk>/archivo/',views_garantias.descargar,name='garantia_descargar'),
    path('garantias/<int:pk>/historial/',views_garantias.historial,name='garantia_historial'),
    path('expedientes/<uuid:uuid>/garantias/nueva/',views_garantias.registrar,name='garantia_registrar'),
    path('expedientes/<uuid:uuid>/garantias/<int:pk>/rectificar/',views_garantias.registrar,name='garantia_rectificar'),
]
