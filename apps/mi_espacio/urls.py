# apps/mi_espacio/urls.py

from django.urls import path
from . import views

app_name = "mi_espacio"

urlpatterns = [
    path("", views.mi_espacio_index, name="index"),
    path(
        "calendario/eventos/",
        views.mi_espacio_calendario_eventos,
        name="calendario_eventos",
    ),
    path("calendario/personal/crear/", views.mi_espacio_calendario_evento_crear, name="calendario_evento_crear"),
    path("calendario/personal/<int:pk>/eliminar/", views.mi_espacio_calendario_evento_eliminar, name="calendario_evento_eliminar"),
    path("solicitudes/", views.mis_solicitudes_index, name="solicitudes"),
    path(
        "solicitudes/vacaciones/nueva/",
        views.mis_solicitudes_vacaciones_create,
        name="vacaciones_create",
    ),
    path(
        "solicitudes/vacaciones/<int:pk>/cancelar/",
        views.mis_solicitudes_vacaciones_cancelar,
        name="vacaciones_cancelar",
    ),
    path("vacaciones/preview/", views.vacaciones_preview, name="vacaciones_preview"),
    path(
        "organigrama/",
        views.mi_espacio_organigrama_archivo,
        name="organigrama",
    ),
    # =========================
    # RENUNCIA VOLUNTARIA
    # =========================
    path("renuncia/", views.renuncia_inicio, name="renuncia_inicio"),
    path("renuncia/nueva/", views.renuncia_create, name="renuncia_create"),
    path("renuncia/<int:pk>/", views.renuncia_detail, name="renuncia_detail"),
    path(
        "renuncia/<int:pk>/descargar/",
        views.renuncia_download,
        name="renuncia_download",
    ),
    # REGLAMENTO INTERNO PARA TRABAJADOR
    path(
        "reglamento-interno/",
        views.mi_espacio_reglamento_interno,
        name="reglamento_interno",
    ),
    path(
        "reglamento-interno/archivo/",
        views.mi_espacio_reglamento_interno_archivo,
        name="reglamento_interno_archivo",
    ),
]
