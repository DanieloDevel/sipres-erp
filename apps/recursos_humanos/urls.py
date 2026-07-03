from django.urls import path
from . import views

app_name = 'recursos_humanos'

urlpatterns = [
    # =========================
    # DASHBOARD RH
    # =========================
    path('dashboard/', views.rh_dashboard, name='rh_dashboard'),

    # =========================
    # TRABAJADORES
    # =========================
    path('trabajadores/', views.trabajadores_index, name='trabajadores'),
    path('trabajadores/nuevo/', views.trabajador_create, name='trabajador_create'),
    path('trabajadores/<int:pk>/editar/', views.trabajador_update, name='trabajador_update'),
    path('trabajadores/<int:pk>/', views.trabajador_detail, name='trabajador_detail'),

    # =========================
    # EXPEDIENTES
    # =========================
    path('expedientes/', views.expedientes_index, name='expedientes'),
    path(
        'expedientes/documentos-faltantes/exportar/',
        views.expedientes_documentos_faltantes_exportar,
        name='expedientes_documentos_faltantes_exportar'
    ),
    path(
        'expedientes/<int:trabajador_id>/documentos/<str:tipo_documento>/subir/',
        views.expediente_documento_tipo_upload,
        name='expediente_documento_tipo_upload'
    ),
    path(
        'expedientes/<int:trabajador_id>/documentos/',
        views.expediente_documentos_manage,
        name='expediente_documentos_manage'
    ),
    path(
        'expedientes/<int:trabajador_id>/documentos/subir/',
        views.documento_trabajador_create,
        name='documento_trabajador_create'
    ),
    path('expedientes/<int:trabajador_id>/', views.expediente_detail, name='expediente_detail'),
    path('documentos/<int:pk>/descargar/', views.documento_trabajador_download, name='documento_trabajador_download'),

    # =========================
    # PLANTILLAS
    # =========================
    path('plantillas/', views.plantillas_index, name='plantillas'),
    path('plantillas/nueva/', views.plantilla_create, name='plantilla_create'),
    path('plantillas/<int:pk>/editar/', views.plantilla_update, name='plantilla_update'),
    path('plantillas/<int:pk>/descargar/', views.plantilla_download, name='plantilla_download'),

    # =========================
    # CONTRATOS
    # =========================
    path('contratos/', views.contratos_index, name='contratos'),
    path('contratos/generar/', views.contrato_create, name='contrato_create'),
    path('contratos/<int:pk>/descargar/', views.contrato_download, name='contrato_download'),
    path('contratos/<int:pk>/subir-firmado/', views.contrato_subir_firmado, name='contrato_subir_firmado'),
    path('contratos/<int:pk>/descargar-firmado/', views.contrato_firmado_download, name='contrato_firmado_download'),

    # =========================
    # ACTAS ADMINISTRATIVAS
    # =========================
    path('actas/', views.actas_index, name='actas'),
    path('actas/nueva/', views.acta_create, name='acta_create'),
    path('actas/<int:pk>/editar/', views.acta_update, name='acta_update'),
    path('actas/<int:pk>/generar-documento/', views.acta_generar_documento, name='acta_generar_documento'),
    path('actas/<int:pk>/descargar/', views.acta_download_generada, name='acta_download_generada'),
    path('actas/<int:pk>/descargar-firmada/', views.acta_download_firmada, name='acta_download_firmada'),
    path('actas/<int:pk>/subir-firmada/', views.acta_subir_firmada, name='acta_subir_firmada'),
    path('actas/<int:pk>/cancelar/', views.acta_cancelar, name='acta_cancelar'),
    path('actas/<int:pk>/', views.acta_detail, name='acta_detail'),
    
    
    # =========================
    # MEMORÁNDUMS
    # =========================
    path('memorandums/', views.memorandums_index, name='memorandums'),
    path('memorandums/nuevo/', views.memorandum_create, name='memorandum_create'),
    path('memorandums/<int:pk>/editar/', views.memorandum_update, name='memorandum_update'),
    path('memorandums/<int:pk>/generar-documento/', views.memorandum_generar_documento, name='memorandum_generar_documento'),
    path('memorandums/<int:pk>/descargar/', views.memorandum_download_generado, name='memorandum_download_generado'),
    path('memorandums/<int:pk>/descargar-firmado/', views.memorandum_download_firmado, name='memorandum_download_firmado'),
    path('memorandums/<int:pk>/subir-firmado/', views.memorandum_subir_firmado, name='memorandum_subir_firmado'),
    path('memorandums/<int:pk>/cancelar/', views.memorandum_cancelar, name='memorandum_cancelar'),
    path('memorandums/<int:pk>/', views.memorandum_detail, name='memorandum_detail'),
    
    # =========================
    # CARTAS DE RECOMENDACIÓN
    # =========================
    path('cartas-recomendacion/', views.cartas_recomendacion_index, name='cartas_recomendacion'),
    path('cartas-recomendacion/nueva/', views.carta_recomendacion_create, name='carta_recomendacion_create'),
    path('cartas-recomendacion/<int:pk>/editar/', views.carta_recomendacion_update, name='carta_recomendacion_update'),
    path('cartas-recomendacion/<int:pk>/generar-documento/', views.carta_recomendacion_generar_documento, name='carta_recomendacion_generar_documento'),
    path('cartas-recomendacion/<int:pk>/descargar/', views.carta_recomendacion_download_generada, name='carta_recomendacion_download_generada'),
    path('cartas-recomendacion/<int:pk>/descargar-firmada/', views.carta_recomendacion_download_firmada, name='carta_recomendacion_download_firmada'),
    path('cartas-recomendacion/<int:pk>/subir-firmada/', views.carta_recomendacion_subir_firmada, name='carta_recomendacion_subir_firmada'),
    path('cartas-recomendacion/<int:pk>/cancelar/', views.carta_recomendacion_cancelar, name='carta_recomendacion_cancelar'),
    path('cartas-recomendacion/<int:pk>/', views.carta_recomendacion_detail, name='carta_recomendacion_detail'),
    
    # =========================
    # RENUNCIAS VOLUNTARIAS
    # =========================
    path('renuncias/', views.renuncias_index, name='renuncias'),
    path('renuncias/notificaciones/', views.renuncias_notificaciones, name='renuncias_notificaciones'),
    path('renuncias/<int:pk>/descargar/', views.renuncia_download_generada, name='renuncia_download_generada'),
    path('renuncias/<int:pk>/descargar-firmada/', views.renuncia_download_firmada, name='renuncia_download_firmada'),
    path('renuncias/<int:pk>/subir-firmada/', views.renuncia_subir_firmada, name='renuncia_subir_firmada'),

    # =========================
    # RESGUARDOS
    # =========================
    path('resguardos/', views.resguardos_index, name='resguardos'),
    path('resguardos/nuevo/', views.resguardo_create, name='resguardo_create'),
    path(
        'resguardos/trabajador/<int:trabajador_id>/nuevo/',
        views.resguardo_create_trabajador,
        name='resguardo_create_trabajador'
    ),
    path('resguardos/<int:pk>/editar/', views.resguardo_update, name='resguardo_update'),
    path('resguardos/<int:pk>/descargar/<str:campo>/', views.resguardo_download_file, name='resguardo_download_file'),
    path('resguardos/<int:pk>/generar-documento/', views.resguardo_generar_documento, name='resguardo_generar_documento'),
    path('resguardos/<int:pk>/descargar-generado/', views.resguardo_download_generado, name='resguardo_download_generado'),
    path('resguardos/<int:pk>/subir-firmado/', views.resguardo_subir_firmado, name='resguardo_subir_firmado'),
    path('resguardos/<int:pk>/descargar-firmado/', views.resguardo_download_firmado, name='resguardo_download_firmado'),
    path('resguardos/<int:pk>/', views.resguardo_detail, name='resguardo_detail'),

    # =========================
    # CONSTANCIAS
    # =========================
    path('constancias/', views.constancias_index, name='constancias'),
    path('constancias/nueva/', views.constancia_create, name='constancia_create'),
    path(
        'constancias/trabajador/<int:trabajador_id>/nueva/',
        views.constancia_create_trabajador,
        name='constancia_create_trabajador'
    ),
    path('constancias/<int:pk>/editar/', views.constancia_update, name='constancia_update'),
    path('constancias/<int:pk>/descargar/<str:campo>/', views.constancia_download_file, name='constancia_download_file'),
    path('constancias/<int:pk>/generar-documento/', views.constancia_generar_documento, name='constancia_generar_documento'),
    path('constancias/<int:pk>/subir-firmada/', views.constancia_subir_firmada, name='constancia_subir_firmada'),
    path('constancias/<int:pk>/', views.constancia_detail, name='constancia_detail'),

    # =========================
    # VACACIONES
    # =========================
    path('vacaciones/', views.vacaciones_index, name='vacaciones'),
    path('vacaciones/nueva/', views.vacaciones_create, name='vacaciones_create'),
    path('vacaciones/<int:pk>/editar/', views.vacaciones_update, name='vacaciones_update'),
    path('vacaciones/<int:pk>/aprobar/', views.vacaciones_aprobar, name='vacaciones_aprobar'),
    path('vacaciones/<int:pk>/rechazar/', views.vacaciones_rechazar, name='vacaciones_rechazar'),
    path('vacaciones/<int:pk>/cancelar/', views.vacaciones_cancelar, name='vacaciones_cancelar'),
    path('vacaciones/<int:pk>/generar-documento/', views.vacaciones_generar_documento, name='vacaciones_generar_documento'),
    path('vacaciones/<int:pk>/', views.vacaciones_detail, name='vacaciones_detail'),

    # =========================
    # INCAPACIDADES
    # =========================
    path('incapacidades/', views.incapacidades_index, name='incapacidades'),
    path('incapacidades/nueva/', views.incapacidad_create, name='incapacidad_create'),
    path('incapacidades/<int:pk>/editar/', views.incapacidad_update, name='incapacidad_update'),
    path('incapacidades/<int:pk>/cancelar/', views.incapacidad_cancelar, name='incapacidad_cancelar'),
    path('incapacidades/<int:pk>/', views.incapacidad_detail, name='incapacidad_detail'),

    # =========================
    # BAJAS LABORALES
    # =========================
    path('bajas/', views.bajas_index, name='bajas'),
    path('bajas/nueva/', views.baja_create, name='baja_create'),
    path('bajas/<int:pk>/confirmar/', views.baja_confirmar, name='baja_confirmar'),
    path('bajas/<int:pk>/cancelar/', views.baja_cancelar, name='baja_cancelar'),
    path('bajas/<int:pk>/documento/', views.baja_documento_download, name='baja_documento_download'),
    path('bajas/<int:pk>/', views.baja_detail, name='baja_detail'),

    # =========================
    # HORARIOS LABORALES
    # =========================
    path('horarios/', views.horarios_index, name='horarios'),
    path('horarios/nuevo/', views.horario_create, name='horario_create'),
    path('horarios/<int:pk>/editar/', views.horario_update, name='horario_update'),
    path('horarios/<int:pk>/detalles/', views.horario_detalle_update, name='horario_detalle_update'),
    path('horarios/<int:pk>/toggle-activo/', views.horario_toggle_activo, name='horario_toggle_activo'),
    path('horarios/<int:pk>/', views.horario_detail, name='horario_detail'),

    # =========================
    # ASISTENCIAS
    # =========================
    path('asistencias/configuracion/', views.asistencias_configuracion, name='asistencias_configuracion'),

    path('asistencias/importaciones/', views.asistencias_importaciones, name='asistencias_importaciones'),
    path('asistencias/importaciones/nueva/', views.asistencias_importar_excel, name='asistencias_importar_excel'),
    path(
        'asistencias/importaciones/<int:pk>/reprocesar/',
        views.asistencias_reprocesar_importacion,
        name='asistencias_reprocesar_importacion'
    ),
    path(
        'asistencias/importaciones/<int:pk>/generar-faltas/',
        views.asistencias_generar_faltas_importacion,
        name='asistencias_generar_faltas_importacion'
    ),
    path(
        'asistencias/importaciones/<int:pk>/',
        views.asistencias_importacion_detalle,
        name='asistencias_importacion_detalle'
    ),

    path('asistencias/diarias/', views.asistencias_diarias, name='asistencias_diarias'),
    path('asistencias/diarias/exportar-excel/', views.asistencias_diarias_exportar_excel, name='asistencias_diarias_exportar_excel'),

    path('asistencias/dias-no-laborables/', views.dias_no_laborables, name='dias_no_laborables'),
    path('asistencias/dias-no-laborables/nuevo/', views.dia_no_laborable_create, name='dia_no_laborable_create'),
    path(
        'asistencias/dias-no-laborables/<int:pk>/editar/',
        views.dia_no_laborable_update,
        name='dia_no_laborable_update'
    ),
    path(
        'asistencias/dias-no-laborables/<int:pk>/toggle/',
        views.dia_no_laborable_toggle,
        name='dia_no_laborable_toggle'
    ),
    path(
        'asistencias/dias-no-laborables/<int:pk>/',
        views.dia_no_laborable_detail,
        name='dia_no_laborable_detail'
    ),

    # =========================
    # OTROS MÓDULOS RH
    # =========================
    path('nomina/', views.nomina_index, name='nomina'),
    path('imss-infonavit/', views.imss_infonavit_index, name='imss_infonavit'),
    path('finiquitos/', views.finiquitos_index, name='finiquitos'),
    path('reportes/', views.reportes_index, name='reportes'),
    
]