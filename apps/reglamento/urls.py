# apps/reglamento/views.py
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
        'checklist-induccion/crear/',
        views.checklist_induccion_create,
        name='checklist_induccion_create'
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
        # REGLAMENTO INTERNO
    path(
        'reglamento-interno/',
        views.reglamento_interno_index,
        name='reglamento_interno'
    ),

    path(
        'reglamento-interno/nuevo/',
        views.reglamento_interno_create,
        name='reglamento_interno_create'
    ),

    path(
        'reglamento-interno/<int:pk>/',
        views.reglamento_interno_detail,
        name='reglamento_interno_detail'
    ),

    path(
        'reglamento-interno/<int:pk>/archivo/',
        views.reglamento_interno_archivo,
        name='reglamento_interno_archivo'
    ),

    path(
        'reglamento-interno/vigente/archivo/',
        views.reglamento_interno_vigente_archivo,
        name='reglamento_interno_vigente_archivo'
    ),
]