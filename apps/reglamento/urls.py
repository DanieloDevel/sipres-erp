from django.urls import path

from . import views

app_name = 'reglamento'

urlpatterns = [
    path(
        'checklist-induccion/',
        views.checklist_induccion_index,
        name='checklist_induccion'
    ),

    path(
        'checklist-induccion/<int:pk>/',
        views.checklist_induccion_detail,
        name='checklist_induccion_detail'
    ),

    path(
        'checklist-induccion/<int:pk>/actualizar/',
        views.checklist_induccion_actualizar,
        name='checklist_induccion_actualizar'
    ),

    path(
        'checklist-induccion/<int:pk>/generar-documento/',
        views.checklist_induccion_generar_documento,
        name='checklist_induccion_generar_documento'
    ),

    path(
        'checklist-induccion/<int:pk>/documento/',
        views.checklist_induccion_descargar_documento,
        name='checklist_induccion_descargar_documento'
    ),

    path(
        'checklist-induccion/<int:pk>/subir-firmado/',
        views.checklist_induccion_subir_firmado,
        name='checklist_induccion_subir_firmado'
    ),
]