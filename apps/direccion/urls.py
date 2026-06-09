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
]