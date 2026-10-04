from django.urls import path

from . import views


app_name = "proyectos"

urlpatterns = [
    path("", views.proyectos_index, name="index"),
    path("cotizaciones-aprobadas/", views.proyectos_cotizaciones_aprobadas, name="cotizaciones_aprobadas"),
    path("cotizaciones/<int:pk>/generar-requisicion/", views.cotizacion_generar_requisicion_material, name="generar_requisicion"),
    path("requisiciones/<int:pk>/", views.requisicion_material_detail, name="requisicion_detail"),
    path("requisiciones/<int:pk>/enviar-almacen/", views.proyectos_enviar_requisicion_almacen, name="enviar_requisicion_almacen"),
    path("requisiciones/<int:pk>/resultado-almacen/", views.proyectos_resultado_almacen, name="resultado_almacen"),
    path("requisiciones/<int:pk>/resultado-almacen/<int:validacion_pk>/decidir/", views.requisicion_material_decidir_validacion_proyectos, name="decidir_validacion"),
    path("requisiciones/<int:pk>/resultado-almacen/confirmar/", views.requisicion_material_confirmar_decisiones_proyectos, name="confirmar_decisiones"),
    path("requisiciones/<int:requisicion_pk>/visitas/<int:pk>/programar/", views.proyectos_programar_visita, name="programar_visita"),
    path("resultados-almacen/", views.proyectos_resultados_almacen_index, name="resultados_almacen"),
    path("visitas/<int:pk>/conciliacion/", views.proyectos_conciliacion_visita, name="conciliacion_visita"),
    path("requisiciones/<int:pk>/conciliacion/", views.proyectos_conciliacion_servicio, name="conciliacion_servicio"),
    path("vales/<int:vale_id>/conclusion/", views.conclusion_visita, name="conclusion_visita"),
    path("requisiciones/<int:pk>/visitas/siguiente/", views.preparar_siguiente_visita, name="preparar_siguiente_visita"),
    path("preparaciones/<int:pk>/enviar-almacen/", views.enviar_siguiente_visita_almacen, name="enviar_siguiente_visita_almacen"),
    path("vales/<int:vale_id>/cerrar-servicio/", views.cerrar_servicio, name="cerrar_servicio"),
]
