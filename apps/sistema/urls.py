from django.urls import path

from . import views
from .views_busqueda_global import busqueda_global

app_name = 'sistema'

urlpatterns = [
    path('buscar/', busqueda_global, name='busqueda_global'),
    path('', views.sistema_dashboard, name='dashboard'),

    path('roles/', views.roles_index, name='roles'),
    path('roles/<int:pk>/', views.rol_detail, name='rol_detail'),
    path('roles/<int:pk>/permisos/', views.rol_permisos_update, name='rol_permisos_update'),
    path('asignar-roles/', views.asignar_roles_index, name='asignar_roles'),
    path('asignar-roles/<int:pk>/', views.asignar_roles_detail, name='asignar_roles_detail'),
    path('asignar-roles/<int:pk>/guardar/', views.asignar_roles_update, name='asignar_roles_update'),
    
    path('usuarios/', views.usuarios_index, name='usuarios'),
    path('usuarios/nuevo/', views.usuario_create, name='usuario_create'),
    path('usuarios/<int:pk>/', views.usuario_detail, name='usuario_detail'),
    path('usuarios/<int:pk>/editar/', views.usuario_update, name='usuario_update'),
    path('usuarios/<int:pk>/password/', views.usuario_password_update, name='usuario_password_update'),
    path('usuarios/<int:pk>/toggle-activo/', views.usuario_toggle_activo, name='usuario_toggle_activo'),
    path('usuarios/<int:pk>/permisos/', views.usuario_permisos_update, name='usuario_permisos_update'),

    path('logs-operativos/', views.logs_operativos_index, name='logs_operativos'),
    path('logs-operativos/<int:pk>/', views.logs_operativos_detail, name='logs_operativos_detail'),
    
    path('notificaciones/', views.notificaciones_sistema, name='notificaciones_sistema'),
    path('notificaciones/<int:pk>/vista/', views.notificacion_marcar_vista, name='notificacion_marcar_vista'),
]
