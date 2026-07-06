from django.urls import path
from . import views

app_name = 'direccion'

urlpatterns = [
    path('', views.direccion_index, name='index'),

    path('autorizaciones/', views.autorizaciones_index, name='autorizaciones'),

    path('autorizaciones/vacaciones/', views.vacaciones_pendientes, name='autorizaciones_vacaciones'),
    path('autorizaciones/vacaciones/<int:pk>/', views.vacaciones_detail, name='autorizaciones_vacaciones_detail'),
    path('autorizaciones/vacaciones/<int:pk>/autorizar/', views.vacaciones_autorizar, name='autorizaciones_vacaciones_autorizar'),
    path('autorizaciones/vacaciones/<int:pk>/rechazar/', views.vacaciones_rechazar, name='autorizaciones_vacaciones_rechazar'),
    path('empresas/', views.empresas_index, name='empresas'),
    path('empresas/nueva/', views.empresa_create, name='empresa_create'),
    path('empresas/<int:pk>/', views.empresa_detail, name='empresa_detail'),
    path('empresas/<int:pk>/editar/', views.empresa_update, name='empresa_update'),
    path('empresas/<int:pk>/toggle-activa/', views.empresa_toggle_activa, name='empresa_toggle_activa'),
    path('asistencias/', views.asistencias_diarias_direccion, name='asistencias_diarias'),
    path('asistencias/exportar-excel/', views.asistencias_direccion_exportar_excel, name='asistencias_exportar_excel'),
    path('reportes-ejecutivos/', views.reportes_ejecutivos, name='reportes_ejecutivos'),
    path('dashboard-ejecutivo/', views.dashboard_ejecutivo, name='dashboard_ejecutivo'),
]