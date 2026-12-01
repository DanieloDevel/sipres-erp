from django.urls import path

from . import views


app_name = "proyectos"

urlpatterns = [
    path("adicionales/", views.adicionales_servicio_index, name="adicionales_servicio"),
    path("adicionales/preparaciones/<int:preparacion_pk>/sincronizar/", views.adicionales_sincronizar, name="adicionales_sincronizar"),
    path("adicionales/preparaciones/<int:preparacion_pk>/servicios/registrar/", views.servicio_adicional_registrar, name="servicio_adicional_registrar"),
    path("adicionales/<int:pk>/decidir/", views.adicional_decidir, name="adicional_decidir"),
    path("cotizaciones-revision/", views.cotizaciones_revision_index, name="cotizaciones_revision"),
    path("cotizaciones-revision/<int:pk>/", views.cotizacion_revision_detail, name="cotizacion_revision_detail"),
    path("cotizaciones-revision/<int:pk>/aprobar/", views.cotizacion_revision_aprobar, name="cotizacion_revision_aprobar"),
    path("cotizaciones-revision/<int:pk>/corregir/", views.cotizacion_revision_corregir, name="cotizacion_revision_corregir"),
    path("cierres-postoperativos/", views.cierres_postoperativos_index, name="cierres_postoperativos"),
    path("cierres-postoperativos/<int:pk>/", views.cierre_postoperativo_detail, name="cierre_postoperativo_detail"),
    path("cierres-postoperativos/<int:pk>/decidir/", views.cierre_postoperativo_decidir, name="cierre_postoperativo_decidir"),
    path("", views.proyectos_index, name="index"),
    path("cotizaciones-aprobadas/", views.proyectos_cotizaciones_aprobadas, name="cotizaciones_aprobadas"),
    path("cotizaciones/<int:pk>/generar-requisicion/", views.cotizacion_generar_requisicion_material, name="generar_requisicion"),
    path("requisiciones/<int:pk>/", views.requisicion_material_detail, name="requisicion_detail"),
    path("requisiciones/<int:pk>/enviar-almacen/", views.proyectos_enviar_requisicion_almacen, name="enviar_requisicion_almacen"),
    path("requisiciones/<int:pk>/resultado-almacen/", views.proyectos_resultado_almacen, name="resultado_almacen"),
    path("requisiciones/<int:pk>/resultado-almacen/<int:validacion_pk>/decidir/", views.requisicion_material_decidir_validacion_proyectos, name="decidir_validacion"),
    path("requisiciones/<int:pk>/resultado-almacen/confirmar/", views.requisicion_material_confirmar_decisiones_proyectos, name="confirmar_decisiones"),
    path("requisiciones/<int:requisicion_pk>/visitas/<int:pk>/programar/", views.proyectos_programar_visita, name="programar_visita"),
    path("requisiciones/<int:requisicion_pk>/visitas/<int:pk>/programacion/", views.proyectos_consultar_programacion, name="consultar_programacion"),
    path("visitas/<int:pk>/disponibilidad-personal/", views.proyectos_disponibilidad_personal, name="disponibilidad_personal"),
    path("servicios-programados/", views.servicios_programados_index, name="servicios_programados"),
    path("resultados-almacen/", views.proyectos_resultados_almacen_index, name="resultados_almacen"),
    path("visitas/<int:pk>/conciliacion/", views.proyectos_conciliacion_visita, name="conciliacion_visita"),
    path("requisiciones/<int:pk>/conciliacion/", views.proyectos_conciliacion_servicio, name="conciliacion_servicio"),
    path("vales/<int:vale_id>/conclusion/", views.conclusion_visita, name="conclusion_visita"),
    path("requisiciones/<int:pk>/visitas/siguiente/", views.preparar_siguiente_visita, name="preparar_siguiente_visita"),
    path("preparaciones/<int:pk>/enviar-almacen/", views.enviar_siguiente_visita_almacen, name="enviar_siguiente_visita_almacen"),
    path("vales/<int:vale_id>/cerrar-servicio/", views.cerrar_servicio, name="cerrar_servicio"),
]
