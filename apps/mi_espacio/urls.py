from django.urls import path
from . import views

app_name = 'mi_espacio'

urlpatterns = [
    path('', views.mi_espacio_index, name='index'),
    path('solicitudes/', views.mis_solicitudes_index, name='solicitudes'),
    path('solicitudes/vacaciones/nueva/', views.mis_solicitudes_vacaciones_create, name='vacaciones_create'),
    path('solicitudes/vacaciones/<int:pk>/cancelar/', views.mis_solicitudes_vacaciones_cancelar, name='vacaciones_cancelar'),
    path('vacaciones/preview/', views.vacaciones_preview, name='vacaciones_preview'),
]