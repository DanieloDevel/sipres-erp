from django.urls import path

from . import views

app_name = "compras"

urlpatterns = [
    path("", views.index, name="index"),
    path("solicitudes/", views.solicitudes, name="solicitudes"),
    path("solicitudes/productos/buscar/", views.buscar_productos, name="buscar_productos"),
    path("solicitudes/<int:pk>/", views.solicitud_detalle, name="solicitud_detalle"),
    path("solicitudes/<int:pk>/documento/", views.solicitud_documento, name="solicitud_documento"),
    path("solicitudes/<int:pk>/partidas/<int:partida_id>/revisar/", views.revisar_partida, name="revisar_partida"),
]
