from django.urls import path
from . import views, navegacion_areas
from apps.compras import views_autorizaciones as compras_autorizaciones
from apps.compras import views_adquisiciones as compras_adquisiciones

app_name = "direccion"

urlpatterns = [
    path("", views.direccion_index, name="index"),
    path("area/servicios/", navegacion_areas.servicios, name="area_servicios"),
    path("area/pagos/", navegacion_areas.pagos, name="area_pagos"),
    path("area/personal/", navegacion_areas.personal, name="area_personal"),
    path("servicios/programacion/", views.servicios_programacion_index, name="programacion_servicios"),
    path("servicios/anticipos/", views.anticipos_operacion_index, name="anticipos_operacion"),
    path("servicios/anticipos/<int:pk>/decidir/", views.decidir_anticipo_operacion, name="decidir_anticipo_operacion"),
    path("servicios/requisiciones/<int:requisicion_pk>/visitas/<int:pk>/programar/", views.direccion_programar_servicio, name="programar_servicio"),
    path("servicios/visitas/<int:pk>/disponibilidad-personal/", views.direccion_disponibilidad_personal, name="disponibilidad_personal"),
    path("autorizaciones/", views.autorizaciones_index, name="autorizaciones"),
    path("autorizaciones/compras/", compras_autorizaciones.autorizaciones_direccion, name="autorizaciones_compras"),
    path("autorizaciones/compras/alcances/", compras_autorizaciones.validaciones_alcance_direccion, name="validaciones_alcance_compras"),
    path("autorizaciones/compras/alcances/<int:pk>/", compras_autorizaciones.validacion_alcance_direccion_detalle, name="validacion_alcance_compra_detalle"),
    path("autorizaciones/compras/alcances/<int:pk>/decidir/", compras_autorizaciones.decidir_validacion_alcance_view, name="validacion_alcance_compra_decidir"),
    path("autorizaciones/compras/candidatos/", compras_autorizaciones.presentaciones_candidatos_direccion, name="presentaciones_candidatos"),
    path("autorizaciones/compras/candidatos/<int:pk>/", compras_autorizaciones.presentacion_candidatos_direccion_detalle, name="presentacion_candidatos_detalle"),
    path("autorizaciones/compras/candidatos/<int:pk>/devolver/", compras_autorizaciones.devolver_presentacion_candidatos_view, name="presentacion_candidatos_devolver"),
    path("autorizaciones/compras/candidatos/<int:pk>/adjudicar/", compras_autorizaciones.decidir_adjudicacion_view, name="presentacion_candidatos_adjudicar"),
    path("autorizaciones/compras/adjudicaciones/<int:pk>/delegar/", compras_autorizaciones.delegar_adjudicacion_view, name="adjudicacion_delegar"),
    path("autorizaciones/compras/adjudicaciones/delegaciones/<int:pk>/revocar/", compras_autorizaciones.revocar_delegacion_adjudicacion_view, name="adjudicacion_delegacion_revocar"),
    path("pagos-compras/", compras_adquisiciones.pagos_direccion, name="solicitudes_pago_compras"),
    path("pagos-compras/<int:pk>/", compras_adquisiciones.pago_direccion_detalle, name="solicitud_pago_compra_detalle"),
    path("pagos-compras/<int:pk>/registrar/", compras_adquisiciones.registrar_pago_view, name="registrar_pago_compra"),
    path("pagos-compras/<int:pk>/devolver/", compras_adquisiciones.devolver_pago_view, name="devolver_pago_compra"),
    path("autorizaciones/compras/<int:pk>/", compras_autorizaciones.autorizacion_direccion_detalle, name="autorizacion_compra_detalle"),
    path("autorizaciones/compras/<int:pk>/decidir/", compras_autorizaciones.decidir_autorizacion_view, name="autorizacion_compra_decidir"),
    path("autorizaciones/compras/<int:pk>/delegar/", compras_autorizaciones.delegar_autorizacion_view, name="autorizacion_compra_delegar"),
    path("autorizaciones/compras/<int:pk>/delegaciones/<int:delegacion_id>/revocar/", compras_autorizaciones.revocar_delegacion_view, name="autorizacion_compra_revocar_delegacion"),
    path(
        "autorizaciones/vacaciones/",
        views.vacaciones_pendientes,
        name="autorizaciones_vacaciones",
    ),
    path(
        "autorizaciones/vacaciones/<int:pk>/",
        views.vacaciones_detail,
        name="autorizaciones_vacaciones_detail",
    ),
    path(
        "autorizaciones/vacaciones/<int:pk>/autorizar/",
        views.vacaciones_autorizar,
        name="autorizaciones_vacaciones_autorizar",
    ),
    path(
        "autorizaciones/vacaciones/<int:pk>/rechazar/",
        views.vacaciones_rechazar,
        name="autorizaciones_vacaciones_rechazar",
    ),
    path(
        "autorizaciones/cotizaciones/",
        views.cotizaciones_autorizacion_index,
        name="autorizaciones_cotizaciones",
    ),
    path(
        "autorizaciones/facturacion-postoperativa/",
        views.autorizaciones_facturacion_index,
        name="autorizaciones_facturacion",
    ),
    path(
        "autorizaciones/facturacion-postoperativa/<int:pk>/",
        views.autorizacion_facturacion_detalle,
        name="autorizacion_facturacion_detalle",
    ),
    path(
        "autorizaciones/facturacion-postoperativa/<int:pk>/cierre-tecnico/",
        views.cierre_tecnico_direccion_decidir,
        name="cierre_tecnico_direccion_decidir",
    ),
    path(
        "autorizaciones/facturacion-postoperativa/<int:pk>/reabrir/",
        views.decision_facturacion_reabrir,
        name="decision_facturacion_reabrir",
    ),
    path(
        "autorizaciones/facturacion-postoperativa/<int:pk>/decidir/",
        views.autorizacion_facturacion_decidir,
        name="autorizacion_facturacion_decidir",
    ),
    path(
        "autorizaciones/cotizaciones/<int:pk>/",
        views.cotizacion_autorizacion_detail,
        name="autorizaciones_cotizacion_detail",
    ),
    path(
        "autorizaciones/cotizaciones/<int:pk>/aprobar/",
        views.cotizacion_autorizacion_aprobar,
        name="autorizaciones_cotizacion_aprobar",
    ),
    path(
        "autorizaciones/cotizaciones/<int:pk>/correccion/",
        views.cotizacion_autorizacion_solicitar_correccion,
        name="autorizaciones_cotizacion_correccion",
    ),
    path("empresas/", views.empresas_index, name="empresas"),
    path("empresas/nueva/", views.empresa_create, name="empresa_create"),
    path("empresas/<int:pk>/", views.empresa_detail, name="empresa_detail"),
    path("empresas/<int:pk>/editar/", views.empresa_update, name="empresa_update"),
    path(
        "empresas/<int:pk>/toggle-activa/",
        views.empresa_toggle_activa,
        name="empresa_toggle_activa",
    ),
    path(
        "empresas/<int:pk>/organigrama/",
        views.empresa_organigrama_update,
        name="empresa_organigrama_update",
    ),
    path(
        "empresas/<int:pk>/organigrama/archivo/",
        views.empresa_organigrama_archivo,
        name="empresa_organigrama_archivo",
    ),
    path(
        "salarios-contractuales/",
        views.salarios_contractuales_index,
        name="salarios_contractuales",
    ),
    path(
        "salarios-contractuales/nuevo/",
        views.salario_contractual_create,
        name="salario_contractual_create",
    ),
    path(
        "salarios-contractuales/<int:pk>/editar/",
        views.salario_contractual_update,
        name="salario_contractual_update",
    ),
    path(
        "asistencias/", views.asistencias_diarias_direccion, name="asistencias_diarias"
    ),
    path(
        "asistencias/importar-excel/",
        views.asistencias_direccion_importar_excel,
        name="asistencias_importar_excel",
    ),
    path(
        "asistencias/exportar-excel/",
        views.asistencias_direccion_exportar_excel,
        name="asistencias_exportar_excel",
    ),
    path("reportes-ejecutivos/", views.reportes_ejecutivos, name="reportes_ejecutivos"),
    path("dashboard-ejecutivo/", views.dashboard_ejecutivo, name="dashboard_ejecutivo"),
]

# LIC-RC2-D: participación en licitaciones, dentro de Dirección.
from . import views_licitaciones as licitaciones_autorizaciones
urlpatterns += [
    path("autorizaciones/licitaciones/", licitaciones_autorizaciones.bandeja, name="autorizaciones_licitaciones"),
    path("autorizaciones/licitaciones/<int:pk>/", licitaciones_autorizaciones.detalle, name="autorizacion_licitacion_detalle"),
]

# LIC-RC3-F: bandeja de revisión final de propuestas.
from apps.licitaciones import views_revision as revision_final_licitaciones
urlpatterns += [
    path("autorizaciones/licitaciones/revision-final/", revision_final_licitaciones.bandeja, name="revisiones_finales_licitaciones"),
    path("autorizaciones/licitaciones/revision-final/<int:pk>/", revision_final_licitaciones.detalle, name="revision_final_licitacion_detalle"),
    path("autorizaciones/licitaciones/revision-final/<int:pk>/documento/<int:version_id>/", revision_final_licitaciones.descargar, name="revision_final_licitacion_descargar"),
]

# LIC-RC4-B
from apps.licitaciones import views_adquisiciones as adquisiciones_licitaciones_views
urlpatterns += [path("autorizaciones/licitaciones/pagos/", adquisiciones_licitaciones_views.bandeja, name="adquisiciones_licitaciones"), path("autorizaciones/licitaciones/pagos/<int:pk>/", adquisiciones_licitaciones_views.direccion_detalle, name="adquisicion_licitacion_detalle"), path("autorizaciones/licitaciones/pagos/<int:pk>/evidencia/", adquisiciones_licitaciones_views.evidencia_direccion, name="adquisicion_licitacion_evidencia")]

# LIC-RC4-C
from apps.licitaciones import views_pagos as pagos_licitacion_views
urlpatterns += [path("autorizaciones/licitaciones/pagos/comprobantes/<int:pk>/", pagos_licitacion_views.comprobante_direccion, name="licitacion_comprobante_pago")]

# LIC-UX-LIC-09: bandeja y editor económico de Dirección.
from apps.licitaciones import views_transferencia_economica, views_economia
urlpatterns += [
    path('autorizaciones/licitaciones/propuestas-economicas/',views_transferencia_economica.bandeja_economia,name='propuestas_economicas_licitaciones'),
    path('autorizaciones/licitaciones/propuestas-economicas/<uuid:uuid>/',views_economia.economia,{'en_direccion':True},name='propuesta_economica_licitacion'),
]

# LIC-UX-LIC-32
from . import views_rentabilidad_licitaciones
urlpatterns += [path('autorizaciones/licitaciones/rentabilidad/', views_rentabilidad_licitaciones.rentabilidad, name='rentabilidad_licitaciones')]
