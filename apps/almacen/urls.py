from django.urls import path
from . import views

app_name = 'almacen'

urlpatterns = [
    path('', views.almacen_index, name='index'),
    path('requisiciones/', views.requisiciones_pendientes, name='requisiciones_pendientes'),
]