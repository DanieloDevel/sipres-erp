from django.urls import path
from . import views

app_name = "almacen"

urlpatterns = [
    path("", views.almacen_index, name="index"),
    path(
        "requisiciones/",
        views.requisiciones_pendientes,
        name="requisiciones_pendientes",
    ),
    path("productos/", views.productos_index, name="productos"),
    path("productos/nuevo/", views.producto_create, name="producto_create"),
    path("productos/<int:pk>/editar/", views.producto_update, name="producto_update"),
    path("ubicaciones/", views.ubicaciones_index, name="ubicaciones"),
    path("ubicaciones/nueva/", views.ubicacion_create, name="ubicacion_create"),
    path(
        "ubicaciones/<int:pk>/editar/", views.ubicacion_update, name="ubicacion_update"
    ),
    path("existencias/", views.existencias_index, name="existencias"),
    path("existencias/nueva/", views.existencia_create, name="existencia_create"),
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
]
