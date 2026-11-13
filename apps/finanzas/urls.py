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
]
