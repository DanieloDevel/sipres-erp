from django.contrib import admin
from apps.sistema.admin_mixins import AdminAuditableMixin, AdminSoloLecturaOperativaMixin

from .models import (
    Area,
    AsistenciaDiaria,
    ConstanciaLaboral,
    ContratoTrabajador,
    DetalleHorarioLaboral,
    DetalleResguardoTrabajador,
    DiaNoLaborable,
    DocumentoTrabajador,
    HorarioLaboral,
    ImportacionAsistencia,
    IncapacidadTrabajador,
    PlantillaDocumento,
    Puesto,
    ResguardoTrabajador,
    ResguardoColectivo,
    ParticipanteResguardoColectivo,
    DetalleResguardoColectivo,
    AsignacionDetalleResguardoColectivo,
    SolicitudVacaciones,
    Trabajador,
    AvisoInfonavit,
    CreditoInfonavit,
)
@admin.register(Area)
class AreaAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = ('nombre', 'activa', 'creado_en')
    search_fields = ('nombre',)
    list_filter = ('activa',)


@admin.register(Puesto)
class PuestoAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        'id',
        'nombre',
        'activo',
    )

    list_filter = (
        'activo',
    )

    search_fields = (
        'nombre',
        'descripcion',
    )


@admin.register(Trabajador)
class TrabajadorAdmin(admin.ModelAdmin):
    list_display = (
        'nombre_completo',
        'curp',
        'rfc',
        'nss',
        'area',
        'puesto',
        'estado_laboral',
        'estado_expediente',
        'activo',
    )

    search_fields = (
        'nombre',
        'apellido_paterno',
        'apellido_materno',
        'curp',
        'rfc',
        'nss',
    )

    list_filter = (
        'sexo',
        'estado_laboral',
        'estado_expediente',
        'area',
        'puesto',
        'activo',
        'tiene_credito_infonavit',
        'estado_cartilla_militar',
    )

    readonly_fields = (
        'creado_en',
        'actualizado_en',
        'estado_expediente',
        'informacion_pendiente',
    )

    fieldsets = (
        ('Datos personales', {
            'fields': (
                'nombre',
                'apellido_paterno',
                'apellido_materno',
                'fecha_nacimiento',
                'nacionalidad',
                'sexo',
                'estado_civil',
                'curp',
                'rfc',
                'nss',
                'telefono',
                'correo',
                'domicilio',
                'conyuge_hijos',
            )
        }),
        ('Beneficiario', {
            'fields': (
                'beneficiario_nombre',
                'beneficiario_parentesco',
            )
        }),
        ('Cartilla militar', {
            'fields': (
                'estado_cartilla_militar',
                'numero_cartilla_militar',
            )
        }),
        ('Datos laborales', {
            'fields': (
                'area',
                'puesto',
                'fecha_ingreso',
                'fecha_alta_imss',
                'lugar_trabajo',
                'jornada_horas',
                'salario_real_diario',
                'estado_laboral',
            )
        }),
        ('INFONAVIT', {
            'fields': (
                'tiene_credito_infonavit',
                'numero_credito_infonavit',
                'descuento_infonavit',
            )
        }),
        ('Control', {
            'fields': (
                'activo',
                'estado_expediente',
                'informacion_pendiente',
                'observaciones',
                'creado_en',
                'actualizado_en',
            )
        }),
    )
@admin.register(PlantillaDocumento)
class PlantillaDocumentoAdmin(AdminAuditableMixin, admin.ModelAdmin):
    list_display = (
        'nombre',
        'empresa',
        'tipo_documento',
        'activa',
        'es_predeterminada',
        'creado_en',
    )

    search_fields = (
        'nombre',
        'descripcion',
        'variables_detectadas',
    )

    list_filter = (
        'empresa',
        'tipo_documento',
        'activa',
        'es_predeterminada',
    )

    readonly_fields = (
        'creado_en',
        'actualizado_en',
    )
@admin.register(ContratoTrabajador)
class ContratoTrabajadorAdmin(admin.ModelAdmin):
    list_display = (
        'trabajador',
        'tipo_contrato',
        'plantilla',
        'estado',
        'fecha_generacion',
    )

    search_fields = (
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'trabajador__curp',
        'trabajador__rfc',
    )

    list_filter = (
        'tipo_contrato',
        'estado',
        'fecha_generacion',
    )

    readonly_fields = (
        'fecha_generacion',
        'creado_en',
        'actualizado_en',
    )

@admin.register(DocumentoTrabajador)
class DocumentoTrabajadorAdmin(admin.ModelAdmin):
    list_display = (
        'trabajador',
        'tipo_documento',
        'nombre',
        'activo',
        'creado_en',
    )

    search_fields = (
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'trabajador__curp',
        'nombre',
    )

    list_filter = (
        'tipo_documento',
        'activo',
        'creado_en',
    )

    readonly_fields = (
        'creado_en',
        'actualizado_en',
    )


class DetalleResguardoTrabajadorInline(admin.TabularInline):
    model = DetalleResguardoTrabajador
    extra = 1


@admin.register(ResguardoTrabajador)
class ResguardoTrabajadorAdmin(admin.ModelAdmin):
    inlines = [DetalleResguardoTrabajadorInline]

    list_display = (
        'id',
        'trabajador',
        'responsable_entrega',
        'fecha_entrega',
        'estado',
        'activo',
    )

    search_fields = (
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'trabajador__curp',
        'responsable_entrega',
        'detalles__nombre_articulo',
        'detalles__marca',
        'detalles__modelo',
        'detalles__numero_serie',
    )

    list_filter = (
        'estado',
        'activo',
        'fecha_entrega',
    )

    readonly_fields = (
        'creado_en',
        'actualizado_en',
    )


@admin.register(DetalleResguardoTrabajador)
class DetalleResguardoTrabajadorAdmin(admin.ModelAdmin):
    list_display = (
        'resguardo',
        'tipo_articulo',
        'nombre_articulo',
        'cantidad',
        'marca',
        'modelo',
        'numero_serie',
    )

    search_fields = (
        'nombre_articulo',
        'marca',
        'modelo',
        'numero_serie',
        'resguardo__trabajador__nombre',
        'resguardo__trabajador__apellido_paterno',
        'resguardo__trabajador__apellido_materno',
    )

    list_filter = (
        'tipo_articulo',
    )


class ParticipanteResguardoColectivoInline(admin.TabularInline):
    model = ParticipanteResguardoColectivo
    extra = 1


class DetalleResguardoColectivoInline(admin.TabularInline):
    model = DetalleResguardoColectivo
    extra = 1


@admin.register(ResguardoColectivo)
class ResguardoColectivoAdmin(admin.ModelAdmin):
    inlines = [ParticipanteResguardoColectivoInline, DetalleResguardoColectivoInline]
    list_display = (
        'id',
        'nombre_colectivo',
        'empresa',
        'tipo_grupo',
        'fecha_entrega',
        'estado',
        'activo',
    )
    list_filter = ('empresa', 'tipo_grupo', 'estado', 'activo')
    search_fields = ('nombre_grupo', 'area__nombre', 'responsable_entrega')
    readonly_fields = ('creado_en', 'actualizado_en')


@admin.register(AsignacionDetalleResguardoColectivo)
class AsignacionDetalleResguardoColectivoAdmin(admin.ModelAdmin):
    list_display = ('detalle', 'participante', 'identificador', 'cantidad')
    search_fields = (
        'detalle__nombre_articulo',
        'participante__nombre_snapshot',
        'identificador',
    )


@admin.register(SolicitudVacaciones)
class SolicitudVacacionesAdmin(admin.ModelAdmin):
    list_display = (
        'trabajador',
        'fecha_solicitud',
        'fecha_inicio',
        'fecha_fin',
        'dias_solicitados',
        'estado',
        'activo',
    )

    search_fields = (
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'trabajador__curp',
        'autorizado_por',
    )

    list_filter = (
        'estado',
        'activo',
        'fecha_solicitud',
        'fecha_inicio',
    )

    readonly_fields = (
        'creado_en',
        'actualizado_en',
    )
@admin.register(ConstanciaLaboral)
class ConstanciaLaboralAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'trabajador',
        'fecha_emision',
        'estado',
        'activo',
    )

    search_fields = (
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'trabajador__curp',
        'destinatario',
        'motivo',
    )

    list_filter = (
        'estado',
        'activo',
        'fecha_emision',
    )

    readonly_fields = (
        'creado_en',
        'actualizado_en',
    )
    
@admin.register(IncapacidadTrabajador)
class IncapacidadTrabajadorAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'trabajador',
        'tipo',
        'fecha_inicio',
        'fecha_fin',
        'dias',
        'estado',
        'registrado_por',
    )

    list_filter = (
        'tipo',
        'estado',
        'fecha_inicio',
        'fecha_fin',
    )

    search_fields = (
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'folio',
    )

    readonly_fields = (
        'dias',
        'creado_en',
        'actualizado_en',
    )

class DetalleHorarioLaboralInline(admin.TabularInline):
    model = DetalleHorarioLaboral
    extra = 0


@admin.register(HorarioLaboral)
class HorarioLaboralAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'nombre',
        'activo',
        'creado_en',
    )

    list_filter = (
        'activo',
    )

    search_fields = (
        'nombre',
        'descripcion',
    )

    inlines = [
        DetalleHorarioLaboralInline,
    ]


@admin.register(DetalleHorarioLaboral)
class DetalleHorarioLaboralAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'horario',
        'dia_semana',
        'labora',
        'hora_entrada',
        'hora_salida',
    )

    list_filter = (
        'horario',
        'dia_semana',
        'labora',
    )

@admin.register(ImportacionAsistencia)
class ImportacionAsistenciaAdmin(admin.ModelAdmin):
    list_display = (
        'nombre_archivo_original',
        'fecha_importacion',
        'periodo_inicio',
        'periodo_fin',
        'total_registros',
        'registros_procesados',
        'registros_con_error',
        'estado',
    )
    list_filter = ('estado', 'fecha_importacion')
    search_fields = ('nombre_archivo_original', 'observaciones')
    readonly_fields = (
        'fecha_importacion',
        'total_registros',
        'registros_procesados',
        'registros_con_error',
        'registros_sin_trabajador',
        'registros_incompletos',
    )


@admin.register(AsistenciaDiaria)
class AsistenciaDiariaAdmin(admin.ModelAdmin):
    list_display = (
        'fecha',
        'trabajador',
        'id_biometrico',
        'hora_entrada',
        'hora_salida',
        'cantidad_checadas',
        'estado',
    )
    list_filter = ('estado', 'fecha', 'importacion')
    search_fields = (
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'id_biometrico',
        'nombre_biometrico',
    )

@admin.register(DiaNoLaborable)
class DiaNoLaborableAdmin(admin.ModelAdmin):
    list_display = (
        'nombre',
        'tipo',
        'fecha_inicio',
        'fecha_fin',
        'empresa',
        'referencia',
        'activo',
    )
    list_filter = ('tipo', 'alcance', 'activo', 'empresa')
    filter_horizontal = ('trabajadores',)
    search_fields = ('nombre', 'referencia', 'observaciones')
    ordering = ('-fecha_inicio', 'nombre')


@admin.register(CreditoInfonavit)
class CreditoInfonavitAdmin(AdminSoloLecturaOperativaMixin, admin.ModelAdmin):
    list_display = ('trabajador', 'numero_credito', 'estado', 'verificado_portal', 'fecha_declaracion')
    list_filter = ('estado', 'verificado_portal')
    search_fields = ('numero_credito', 'trabajador__nombre', 'trabajador__apellido_paterno')


@admin.register(AvisoInfonavit)
class AvisoInfonavitAdmin(AdminSoloLecturaOperativaMixin, admin.ModelAdmin):
    list_display = ('credito', 'tipo', 'fecha_aviso', 'fecha_inicio_aplicacion', 'estado', 'descuento_quincenal')
    list_filter = ('tipo', 'estado', 'periodicidad')
    search_fields = ('credito__numero_credito', 'credito__trabajador__nombre')
