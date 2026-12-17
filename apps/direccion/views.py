# apps/direccion/forms.py

from datetime import date
from io import BytesIO

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q, Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe
from django.views.decorators.csrf import csrf_protect

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from apps.recursos_humanos.models import (
    Area,
    AsistenciaDiaria,
    IncapacidadTrabajador,
    SolicitudVacaciones,
    Trabajador,
    ImportacionAsistencia,
)
from apps.recursos_humanos.services.vacaciones_service import (
    aprobar_solicitud_vacaciones,
    rechazar_solicitud_vacaciones,
)
from apps.recursos_humanos.views import (
    _importar_asistencia_compartida,
    obtener_accion_sugerida_asistencia,
    obtener_asistencias_filtradas,
    obtener_nombre_dia,
)
from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.services.permisos_service import usuario_tiene_permiso

from .forms import (
    EmpresaForm,
    OrganigramaEmpresaForm,
    SalarioMinimoGeneralForm,
)

from .models import Empresa, SalarioMinimoGeneral

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import (
    notificar_evento_flujo,
    resolver_evento_flujo,
)
from apps.ventas.models import Cotizacion, RevisionCotizacion, SolicitudInicioOperacion
from apps.almacen.models import PreparacionServicioAlmacen
from apps.ventas.services.activacion_operativa import decidir_inicio_excepcional
from apps.ventas.services.autorizaciones import (
    aprobar_revision,
    notificar_correccion,
    solicitar_correccion,
)
from apps.proyectos.models import AutorizacionFacturacionPostoperativa
from apps.proyectos.services.cierre_postoperativo import (
    candidatos_autorizacion_direccion,
    decidir_autorizacion_direccion,
    decidir_cierre_tecnico_direccion,
    reabrir_decision_direccion,
    obtener_candidato,
)

from django.contrib import messages
from django.http import Http404
from apps.core.respuestas_archivos import respuesta_archivo_privado
from django.utils import timezone


@login_required
@permiso_modulo_required("DIRECCION", "ver")
def servicios_programacion_index(request):
    preparaciones = list(
        PreparacionServicioAlmacen.objects.select_related(
            "requisicion__cotizacion", "requisicion__cliente", "requisicion__expediente"
        )
        .prefetch_related(
            "instaladores_programados", "participantes_adicionales",
            "instaladores_operativos__trabajador",
            "participantes_operativos__trabajador",
            "vales_salida__devoluciones", "vales_salida__incidencias_devolucion",
            "vales_salida__conclusion_visita",
        )
        .filter(requisicion__cotizacion__fecha_envio_proyectos__isnull=False)
        .exclude(estado=PreparacionServicioAlmacen.Estado.CANCELADA)
        .order_by("fecha_programada", "hora_programada", "pk")
    )
    for preparacion in preparaciones:
        responsables_canonicos = list(preparacion.instaladores_operativos.all())
        acompanantes_canonicos = list(preparacion.participantes_operativos.all())
        responsables_trabajadores = {
            item.trabajador_id for item in responsables_canonicos if item.trabajador_id
        }
        acompanantes_trabajadores = {
            item.trabajador_id for item in acompanantes_canonicos if item.trabajador_id
        }
        preparacion.total_responsables = len(responsables_canonicos) + (
            preparacion.instaladores_programados.exclude(
                pk__in=responsables_trabajadores
            ).count()
        )
        preparacion.total_acompanantes = len(acompanantes_canonicos) + (
            preparacion.participantes_adicionales.exclude(
                pk__in=acompanantes_trabajadores
            ).count()
        )
        expediente_cerrado = preparacion.requisicion.expediente.estado == "CERRADO"
        vales = list(preparacion.vales_salida.all())
        conclusion = next(
            (getattr(vale, "conclusion_visita", None) for vale in reversed(vales) if hasattr(vale, "conclusion_visita")),
            None,
        )
        hecho_operativo = preparacion.estado == PreparacionServicioAlmacen.Estado.ENTREGADA or any(
            vale.fecha_entrega is not None
            or vale.estado in {"ENTREGADO", "VISITA_TERMINADA"}
            or bool(vale.devoluciones.all()) or bool(vale.incidencias_devolucion.all())
            for vale in vales
        )
        preparacion.solo_consulta = expediente_cerrado or hecho_operativo
        if expediente_cerrado:
            preparacion.estado_operativo_texto, preparacion.estado_operativo_clase = "Servicio cerrado", "sipres-badge--success"
        elif conclusion and conclusion.resultado == "REQUIERE_OTRA_VISITA":
            preparacion.estado_operativo_texto, preparacion.estado_operativo_clase = "Requiere otra visita", "sipres-badge--attention"
        elif conclusion:
            preparacion.estado_operativo_texto, preparacion.estado_operativo_clase = "Trabajo concluido", "sipres-badge--success"
        elif hecho_operativo:
            preparacion.estado_operativo_texto, preparacion.estado_operativo_clase = "En ejecución o conciliación", "sipres-badge--warning"
        elif preparacion.fecha_programada:
            preparacion.estado_operativo_texto, preparacion.estado_operativo_clase = "Programado", "sipres-badge--info"
        else:
            preparacion.estado_operativo_texto, preparacion.estado_operativo_clase = "Pendiente de programación", "sipres-badge--pending"
    return render(request, "direccion/programacion_servicios.html", {"preparaciones": preparaciones})


@login_required
@permiso_modulo_required("DIRECCION", "ver")
def direccion_programar_servicio(request, requisicion_pk, pk):
    from apps.proyectos.views import _programar_servicio_direccion

    puede_editar = usuario_tiene_permiso(request.user, "DIRECCION", "editar")
    if request.method == "POST" and not puede_editar:
        return render(request, "sistema/acceso_denegado.html", status=403)
    request.puede_editar_programacion = puede_editar
    return _programar_servicio_direccion(request, requisicion_pk, pk)


@login_required
@permiso_modulo_required("DIRECCION", "editar")
@require_POST
def direccion_disponibilidad_personal(request, pk):
    from apps.proyectos.views import _disponibilidad_personal_direccion

    return _disponibilidad_personal_direccion(request, pk)


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
def anticipos_operacion_index(request):
    solicitudes = SolicitudInicioOperacion.objects.select_related(
        "cotizacion__cliente", "cotizacion__expediente", "decidida_por"
    ).order_by("-solicitada_en")
    return render(request, "direccion/anticipos_operacion.html", {"solicitudes": solicitudes})


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
@require_POST
def decidir_anticipo_operacion(request, pk):
    try:
        solicitud = decidir_inicio_excepcional(
            pk, request.user, request.POST.get("decision", ""), request.POST.get("motivo", "")
        )
    except (ValidationError, SolicitudInicioOperacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        messages.success(request, f"La solicitud de {solicitud.cotizacion.folio} fue {solicitud.get_estado_display().lower()}.")
    return redirect("direccion:anticipos_operacion")


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def direccion_index(request):
    vacaciones_pendientes = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).count()

    return render(request, 'direccion/index.html', {
        'vacaciones_pendientes': vacaciones_pendientes,
    })


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def salarios_contractuales_index(request):
    salarios_minimos = SalarioMinimoGeneral.objects.select_related(
        'creado_por'
    ).all()
    return render(request, 'direccion/salarios_contractuales/index.html', {
        'salarios_minimos': salarios_minimos,
        'hoy': timezone.localdate(),
    })


@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def salario_contractual_create(request):
    form = SalarioMinimoGeneralForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        salario_minimo = form.save(commit=False)
        salario_minimo.creado_por = request.user
        salario_minimo.save()
        messages.success(request, 'Salario mínimo general registrado correctamente.')
        return redirect('/direccion/salarios-contractuales/?embed=1')
    return render(request, 'direccion/salarios_contractuales/form.html', {
        'form': form,
        'titulo': 'Nuevo salario mínimo general',
    })


@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def salario_contractual_update(request, pk):
    salario_minimo = get_object_or_404(SalarioMinimoGeneral, pk=pk)
    form = SalarioMinimoGeneralForm(
        request.POST or None,
        instance=salario_minimo,
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Salario mínimo general actualizado.')
        return redirect('/direccion/salarios-contractuales/?embed=1')
    return render(request, 'direccion/salarios_contractuales/form.html', {
        'form': form,
        'salario_minimo': salario_minimo,
        'titulo': 'Editar salario mínimo general',
    })


@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def autorizaciones_index(request):
    vacaciones_pendientes = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).count()

    cotizaciones_pendientes = Cotizacion.objects.filter(
        estado=Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
        activo=True
    ).count()

    cierres_postoperativos_pendientes = sum(
        1 for item in candidatos_autorizacion_direccion()
        if item.estado_cierre_tecnico == AutorizacionFacturacionPostoperativa.Estado.PENDIENTE
        or (item.estado_cierre_tecnico == AutorizacionFacturacionPostoperativa.Estado.APROBADA
            and item.estado_direccion == AutorizacionFacturacionPostoperativa.Estado.PENDIENTE)
    )

    pendientes_generales = (
        vacaciones_pendientes + cotizaciones_pendientes
        + cierres_postoperativos_pendientes
    )

    return render(request, 'direccion/autorizaciones/index.html', {
        'vacaciones_pendientes': vacaciones_pendientes,
        'cotizaciones_pendientes': cotizaciones_pendientes,
        'pendientes_generales': pendientes_generales,
        'cierres_postoperativos_pendientes': cierres_postoperativos_pendientes,
    })


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
def autorizaciones_facturacion_index(request):
    return render(
        request,
        "direccion/autorizaciones/facturacion_postoperativa/index.html",
        {"candidatos": candidatos_autorizacion_direccion()},
    )


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
def autorizacion_facturacion_detalle(request, pk):
    try:
        candidato = obtener_candidato(pk)
    except Cotizacion.DoesNotExist:
        candidato = None
    if candidato is None or (
        not candidato.evaluacion.preparada_para_revision and candidato.autorizacion is None
    ):
        return render(request, "sistema/acceso_denegado.html", status=404)
    return render(
        request,
        "proyectos/facturacion_postoperativa/detalle.html",
        {"candidato": candidato, "es_direccion": True},
    )


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
@require_POST
def cierre_tecnico_direccion_decidir(request, pk):
    try:
        autorizacion = decidir_cierre_tecnico_direccion(
            actor=request.user,
            cotizacion_id=pk,
            decision=request.POST.get("decision"),
            observaciones=request.POST.get("observaciones", ""),
        )
    except (ValidationError, Cotizacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        messages.success(
            request,
            f"Cierre técnico de Dirección: {autorizacion.get_estado_cierre_tecnico_display().lower()}.",
        )
    return redirect("direccion:autorizacion_facturacion_detalle", pk=pk)


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
@require_POST
def decision_facturacion_reabrir(request, pk):
    try:
        reabrir_decision_direccion(
            actor=request.user,
            cotizacion_id=pk,
            etapa=request.POST.get("etapa"),
            motivo=request.POST.get("motivo", ""),
        )
    except (ValidationError, Cotizacion.DoesNotExist) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        messages.success(request, "Decisión reabierta con auditoría; puede revisarse nuevamente.")
    return redirect("direccion:autorizacion_facturacion_detalle", pk=pk)


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
@require_POST
def autorizacion_facturacion_decidir(request, pk):
    try:
        autorizacion = decidir_autorizacion_direccion(
            actor=request.user,
            cotizacion_id=pk,
            decision=request.POST.get("decision"),
            observaciones=request.POST.get("observaciones", ""),
        )
    except (
        ValidationError,
        Cotizacion.DoesNotExist,
        AutorizacionFacturacionPostoperativa.DoesNotExist,
    ) as exc:
        messages.error(request, "; ".join(getattr(exc, "messages", [str(exc)])))
    else:
        messages.success(
            request,
            f"La autorización de Dirección quedó {autorizacion.get_estado_direccion_display().lower()}.",
        )
    return redirect("direccion:autorizacion_facturacion_detalle", pk=pk)


@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def vacaciones_pendientes(request):
    solicitudes = SolicitudVacaciones.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto'
    ).filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).order_by('fecha_solicitud', 'fecha_inicio')

    return render(request, 'direccion/autorizaciones/vacaciones/index.html', {
        'solicitudes': solicitudes,
    })


@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def vacaciones_detail(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto'
        ),
        pk=pk
    )

    return render(request, 'direccion/autorizaciones/vacaciones/detail.html', {
        'solicitud': solicitud,
    })

@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def vacaciones_autorizar(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
            'trabajador__horario_laboral',
            'trabajador__empresa',
        ),
        pk=pk
    )

    if request.method == 'POST':
        observacion = request.POST.get('observacion_direccion', '').strip()

        try:
            resultado = aprobar_solicitud_vacaciones(
                solicitud=solicitud,
                usuario_autoriza=request.user,
                observacion=observacion
            )

            messages.success(
                request,
                f'Solicitud de vacaciones aprobada correctamente. '
                f'Asistencias actualizadas: {resultado["asistencias_actualizadas"]}.'
            )

        except ValidationError as error:
            messages.error(request, error)

    return redirect(f'/direccion/autorizaciones/?embed=1')
@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def vacaciones_rechazar(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
        ),
        pk=pk
    )

    if request.method == 'POST':
        observacion = request.POST.get('observacion_direccion', '').strip()

        if not observacion:
            messages.error(request, 'Debes escribir el motivo del rechazo.')
            return redirect(f'/direccion/autorizaciones/?embed=1')

        try:
            rechazar_solicitud_vacaciones(
                solicitud=solicitud,
                usuario_rechaza=request.user,
                observacion=observacion
            )

            messages.success(request, 'Solicitud de vacaciones rechazada correctamente.')

        except ValidationError as error:
            messages.error(request, error)

    return redirect(f'/direccion/autorizaciones/?embed=1')


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def empresas_index(request):
    empresas = Empresa.objects.annotate(
        total_trabajadores=Count('trabajadores')
    ).order_by(
        '-activa',
        'nombre_comercial'
    )

    total_empresas = empresas.count()
    total_activas = empresas.filter(activa=True).count()
    total_inactivas = empresas.filter(activa=False).count()
    total_trabajadores = sum(empresa.total_trabajadores for empresa in empresas)

    return render(request, 'direccion/empresas/index.html', {
        'empresas': empresas,
        'total_empresas': total_empresas,
        'total_activas': total_activas,
        'total_inactivas': total_inactivas,
        'total_trabajadores': total_trabajadores,
    })


@login_required
@permiso_modulo_required('DIRECCION', 'crear')
def empresa_create(request):
    if request.method == 'POST':
        form = EmpresaForm(request.POST)

        if form.is_valid():
            empresa = form.save()
            return redirect(f'/direccion/empresas/{empresa.id}/?embed=1')
    else:
        form = EmpresaForm()

    return render(request, 'direccion/empresas/form.html', {
        'form': form,
        'titulo': 'Nueva empresa',
        'modo': 'crear',
    })


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def empresa_detail(request, pk):
    empresa = get_object_or_404(
        Empresa.objects.prefetch_related('trabajadores'),
        pk=pk
    )

    trabajadores = empresa.trabajadores.select_related(
        'empresa',
        'area',
        'puesto',
        'horario_laboral',
    ).order_by(
        'nombre',
        'apellido_paterno',
        'apellido_materno',
    )

    total_trabajadores = trabajadores.count()
    total_activos = trabajadores.filter(estado_laboral='ACTIVO').count()
    total_bajas = trabajadores.filter(estado_laboral='BAJA').count()
    total_sin_horario = trabajadores.filter(horario_laboral__isnull=True).count()

    return render(request, 'direccion/empresas/detail.html', {
        'empresa': empresa,
        'trabajadores': trabajadores,
        'total_trabajadores': total_trabajadores,
        'total_activos': total_activos,
        'total_bajas': total_bajas,
        'total_sin_horario': total_sin_horario,
    })

@login_required
@permiso_modulo_required('DIRECCION', 'editar')
def empresa_update(request, pk):
    empresa = get_object_or_404(Empresa, pk=pk)

    if request.method == 'POST':
        form = EmpresaForm(request.POST, instance=empresa)

        if form.is_valid():
            form.save()
            return redirect(f'/direccion/empresas/{empresa.id}/?embed=1')
    else:
        form = EmpresaForm(instance=empresa)

    return render(request, 'direccion/empresas/form.html', {
        'form': form,
        'empresa': empresa,
        'titulo': 'Editar empresa',
        'modo': 'editar',
    })


@login_required
@permiso_modulo_required('DIRECCION', 'editar')
def empresa_organigrama_update(request, pk):
    empresa = get_object_or_404(
        Empresa,
        pk=pk,
    )

    archivo_anterior = (
        empresa.organigrama_pdf.name
        if empresa.organigrama_pdf
        else None
    )

    almacenamiento = (
        empresa._meta
        .get_field('organigrama_pdf')
        .storage
    )

    if request.method == 'POST':
        form = OrganigramaEmpresaForm(
            request.POST,
            request.FILES,
            instance=empresa,
        )

        if form.is_valid():
            empresa = form.save(
                commit=False
            )

            empresa.organigrama_actualizado_por = (
                request.user
            )

            empresa.organigrama_actualizado_en = (
                timezone.now()
            )

            empresa.save()

            if (
                archivo_anterior
                and archivo_anterior
                != empresa.organigrama_pdf.name
            ):
                almacenamiento.delete(
                    archivo_anterior
                )

            messages.success(
                request,
                'Organigrama actualizado correctamente.'
            )

            return redirect(
                f'/direccion/empresas/{empresa.id}/'
                '?embed=1'
            )

    else:
        form = OrganigramaEmpresaForm(
            instance=empresa
        )

    return render(
        request,
        'direccion/empresas/organigrama_form.html',
        {
            'empresa': empresa,
            'form': form,
            'titulo': (
                'Reemplazar organigrama'
                if empresa.organigrama_pdf
                else 'Subir organigrama'
            ),
        },
    )


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
@require_safe
def empresa_organigrama_archivo(request, pk):
    empresa = get_object_or_404(
        Empresa,
        pk=pk,
    )

    if not empresa.organigrama_pdf:
        raise Http404(
            'Esta empresa no tiene un organigrama registrado.'
        )

    return respuesta_archivo_privado(
        empresa.organigrama_pdf.open('rb'),
        nombre=f'organigrama_{empresa.nombre_comercial}.pdf',
        content_type='application/pdf',
        inline=True,
    )

@login_required
@permiso_modulo_required('DIRECCION', 'editar')
def empresa_toggle_activa(request, pk):
    empresa = get_object_or_404(Empresa, pk=pk)

    if request.method == 'POST':
        empresa.activa = not empresa.activa
        empresa.save(update_fields=['activa', 'actualizado_en'])

    return redirect(f'/direccion/empresas/{empresa.id}/?embed=1')

@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def asistencias_diarias_direccion(request):
    fecha_inicio = request.GET.get('fecha_inicio', '').strip()
    fecha_fin = request.GET.get('fecha_fin', '').strip()
    trabajador_id = request.GET.get('trabajador', '').strip()
    empresa_id = request.GET.get('empresa', '').strip()
    area_id = request.GET.get('area', '').strip()
    estado = request.GET.get('estado', '').strip()
    busqueda = request.GET.get('q', '').strip()

    asistencias = AsistenciaDiaria.objects.select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__area',
        'trabajador__puesto',
        'trabajador__horario_laboral',
        'importacion',
    ).order_by(
        'fecha',
        'trabajador__empresa__nombre_comercial',
        'trabajador__area__nombre',
        'trabajador__nombre',
        'trabajador__apellido_paterno',
        'trabajador__apellido_materno',
        'nombre_biometrico',
    )

    if fecha_inicio:
        asistencias = asistencias.filter(fecha__gte=fecha_inicio)

    if fecha_fin:
        asistencias = asistencias.filter(fecha__lte=fecha_fin)

    if trabajador_id:
        asistencias = asistencias.filter(trabajador_id=trabajador_id)

    if empresa_id:
        asistencias = asistencias.filter(trabajador__empresa_id=empresa_id)

    if area_id:
        asistencias = asistencias.filter(trabajador__area_id=area_id)

    if estado:
        asistencias = asistencias.filter(estado=estado)

    if busqueda:
        asistencias = asistencias.filter(
            Q(trabajador__nombre__icontains=busqueda) |
            Q(trabajador__apellido_paterno__icontains=busqueda) |
            Q(trabajador__apellido_materno__icontains=busqueda) |
            Q(nombre_biometrico__icontains=busqueda) |
            Q(id_biometrico__icontains=busqueda) |
            Q(departamento_biometrico__icontains=busqueda) |
            Q(cargo_biometrico__icontains=busqueda)
        )

    total_registros = asistencias.count()
    total_completas = asistencias.filter(estado='COMPLETA').count()
    total_retardos = asistencias.filter(estado='RETARDO').count()
    total_salidas_anticipadas = asistencias.filter(estado='SALIDA_ANTICIPADA').count()
    total_retardo_salida = asistencias.filter(estado='RETARDO_Y_SALIDA_ANTICIPADA').count()
    total_faltas = asistencias.filter(estado='FALTA').count()
    total_incompletas = asistencias.filter(estado='REGISTRO_INCOMPLETO').count()
    total_no_laborables = asistencias.filter(estado='NO_LABORABLE').count()
    total_sin_trabajador = asistencias.filter(estado='SIN_TRABAJADOR').count()
    total_sin_horario = asistencias.filter(estado='SIN_HORARIO').count()

    dias_semana = {
        0: 'Lunes',
        1: 'Martes',
        2: 'Miércoles',
        3: 'Jueves',
        4: 'Viernes',
        5: 'Sábado',
        6: 'Domingo',
    }

    meses = {
        1: 'enero',
        2: 'febrero',
        3: 'marzo',
        4: 'abril',
        5: 'mayo',
        6: 'junio',
        7: 'julio',
        8: 'agosto',
        9: 'septiembre',
        10: 'octubre',
        11: 'noviembre',
        12: 'diciembre',
    }

    asistencias_por_dia = []
    fecha_actual = None
    grupo_actual = None

    for asistencia in asistencias:
        if asistencia.fecha != fecha_actual:
            fecha_actual = asistencia.fecha

            grupo_actual = {
                'fecha': fecha_actual,
                'fecha_larga': f'{dias_semana[fecha_actual.weekday()]} {fecha_actual.day} de {meses[fecha_actual.month]} de {fecha_actual.year}',
                'fecha_corta': fecha_actual.strftime('%d/%m/%Y'),
                'asistencias': [],
                'total': 0,
                'completas': 0,
                'incidencias': 0,
                'criticas': 0,
            }

            asistencias_por_dia.append(grupo_actual)

        grupo_actual['asistencias'].append(asistencia)
        grupo_actual['total'] += 1

        if asistencia.estado in ['COMPLETA', 'DESCANSO', 'NO_LABORABLE', 'VACACIONES', 'INCAPACIDAD']:
            grupo_actual['completas'] += 1
        elif asistencia.estado in ['RETARDO', 'SALIDA_ANTICIPADA', 'RETARDO_Y_SALIDA_ANTICIPADA', 'REGISTRO_INCOMPLETO']:
            grupo_actual['incidencias'] += 1
        else:
            grupo_actual['criticas'] += 1

    trabajadores = Trabajador.objects.filter(
        activo=True
    ).order_by(
        'nombre',
        'apellido_paterno',
        'apellido_materno'
    )

    empresas = Empresa.objects.filter(
        activa=True
    ).order_by(
        'nombre_comercial'
    )

    areas = Area.objects.filter(
        activa=True
    ).order_by(
        'nombre'
    )


    return render(request, 'direccion/asistencias/diarias.html', {
        'asistencias_por_dia': asistencias_por_dia,
        'puede_importar_asistencia': usuario_tiene_permiso(request.user, 'DIRECCION', 'crear'),

        'trabajadores': trabajadores,
        'empresas': empresas,
        'areas': areas,
        'estado_choices': AsistenciaDiaria.ESTADO_CHOICES,

        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'trabajador_id': trabajador_id,
        'empresa_id': empresa_id,
        'area_id': area_id,
        'estado_actual': estado,
        'busqueda': busqueda,

        'total_registros': total_registros,
        'total_completas': total_completas,
        'total_retardos': total_retardos,
        'total_salidas_anticipadas': total_salidas_anticipadas,
        'total_retardo_salida': total_retardo_salida,
        'total_faltas': total_faltas,
        'total_incompletas': total_incompletas,
        'total_no_laborables': total_no_laborables,
        'total_sin_trabajador': total_sin_trabajador,
        'total_sin_horario': total_sin_horario,
    })

@login_required
@permiso_modulo_required('DIRECCION', 'ver')
@permiso_modulo_required('DIRECCION', 'crear')
@csrf_protect
@require_POST
def asistencias_direccion_importar_excel(request):
    return _importar_asistencia_compartida(request, destino='direccion:asistencias_diarias')


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def asistencias_direccion_exportar_excel(request):
    asistencias, filtros = obtener_asistencias_filtradas(request)

    wb = Workbook()

    ws_resumen = wb.active
    ws_resumen.title = 'Resumen'

    ws_detalle = wb.create_sheet('Detalle de asistencias')
    ws_incidencias = wb.create_sheet('Incidencias')

    azul = '071F73'
    azul_medio = '1764FF'
    azul_suave = 'EAF2FF'
    gris_suave = 'F2F4F7'
    gris_texto = '667085'
    blanco = 'FFFFFF'
    verde = 'D1FADF'
    rojo = 'FEE4E2'
    amarillo = 'FEF0C7'
    naranja = 'FEDF89'
    gris = 'EAECF0'
    morado = 'E9D7FE'

    thin = Side(style='thin', color='D0D5DD')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    header_fill = PatternFill('solid', fgColor=azul)
    header_font = Font(color=blanco, bold=True)
    title_font = Font(color=azul, bold=True, size=16)
    subtitle_font = Font(color=gris_texto, size=11)

    estado_colores = {
        'COMPLETA': verde,
        'FALTA': rojo,
        'RETARDO': amarillo,
        'SALIDA_ANTICIPADA': naranja,
        'RETARDO_Y_SALIDA_ANTICIPADA': naranja,
        'REGISTRO_INCOMPLETO': amarillo,
        'INCAPACIDAD': gris,
        'VACACIONES': azul_suave,
        'NO_LABORABLE': gris,
        'DESCANSO': gris,
        'SIN_TRABAJADOR': morado,
        'SIN_HORARIO': amarillo,
        'ERROR': rojo,
    }

    # =========================
    # HOJA 1: RESUMEN
    # =========================
    ws_resumen['A1'] = 'Reporte de asistencias - Dirección'
    ws_resumen['A1'].font = title_font

    ws_resumen['A2'] = 'Sistema de Planeación de Recursos Empresariales'
    ws_resumen['A2'].font = subtitle_font

    generado = timezone.localtime()

    datos_reporte = [
        ('Generado por', request.user.get_full_name() or request.user.username),
        ('Fecha de generación', generado.strftime('%d/%m/%Y %H:%M')),
        ('Fecha inicio', filtros['fecha_inicio']),
        ('Fecha fin', filtros['fecha_fin']),
        ('Trabajador', filtros['trabajador_id']),
        ('Empresa', filtros['empresa_id']),
        ('Área', filtros['area_id']),
        ('Estado', filtros['estado']),
        ('Búsqueda', filtros['busqueda']),
    ]

    fila = 4

    for etiqueta, valor in datos_reporte:
        ws_resumen[f'A{fila}'] = etiqueta
        ws_resumen[f'B{fila}'] = valor
        ws_resumen[f'A{fila}'].font = Font(bold=True, color=azul)
        fila += 1

    total_registros = asistencias.count()

    resumen_estados = [
        ('Total registros', total_registros),
        ('Completas', asistencias.filter(estado='COMPLETA').count()),
        ('Faltas', asistencias.filter(estado='FALTA').count()),
        ('Retardos', asistencias.filter(estado='RETARDO').count()),
        ('Salidas anticipadas', asistencias.filter(estado='SALIDA_ANTICIPADA').count()),
        ('Retardo + salida anticipada', asistencias.filter(estado='RETARDO_Y_SALIDA_ANTICIPADA').count()),
        ('Registros incompletos', asistencias.filter(estado='REGISTRO_INCOMPLETO').count()),
        ('Incapacidades', asistencias.filter(estado='INCAPACIDAD').count()),
        ('Vacaciones', asistencias.filter(estado='VACACIONES').count()),
        ('Días no laborables', asistencias.filter(estado='NO_LABORABLE').count()),
        ('Sin trabajador', asistencias.filter(estado='SIN_TRABAJADOR').count()),
        ('Sin horario', asistencias.filter(estado='SIN_HORARIO').count()),
        ('Errores', asistencias.filter(estado='ERROR').count()),
    ]

    fila += 2

    ws_resumen[f'A{fila}'] = 'Indicador'
    ws_resumen[f'B{fila}'] = 'Total'

    for cell in ws_resumen[fila]:
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal='center')

    fila += 1

    for indicador, total in resumen_estados:
        ws_resumen[f'A{fila}'] = indicador
        ws_resumen[f'B{fila}'] = total

        ws_resumen[f'A{fila}'].border = border
        ws_resumen[f'B{fila}'].border = border
        ws_resumen[f'B{fila}'].alignment = Alignment(horizontal='center')

        fila += 1

    ws_resumen.column_dimensions['A'].width = 34
    ws_resumen.column_dimensions['B'].width = 22

    # =========================
    # HOJA 2: DETALLE
    # =========================
    headers_detalle = [
        'Fecha',
        'Día',
        'ID biométrico',
        'Trabajador',
        'Empresa',
        'Área',
        'Puesto',
        'Horario laboral',
        'Hora entrada',
        'Hora salida',
        'Cantidad checadas',
        'Estado',
        'Observaciones',
        'Archivo importado',
        'Fecha importación',
    ]

    ws_detalle.append(headers_detalle)

    for col in range(1, len(headers_detalle) + 1):
        cell = ws_detalle.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal='center', vertical='center')

    for asistencia in asistencias:
        trabajador = asistencia.trabajador

        empresa = ''
        area = ''
        puesto = ''
        horario = ''

        if trabajador:
            empresa = trabajador.empresa.nombre_comercial if trabajador.empresa else ''
            area = trabajador.area.nombre if trabajador.area else ''
            puesto = trabajador.puesto.nombre if trabajador.puesto else ''
            horario = trabajador.horario_laboral.nombre if trabajador.horario_laboral else ''

        trabajador_nombre = trabajador.nombre_completo if trabajador else asistencia.nombre_biometrico

        archivo = ''
        fecha_importacion = ''

        if asistencia.importacion:
            archivo = asistencia.importacion.nombre_archivo_original

            if asistencia.importacion.fecha_importacion:
                fecha_importacion = timezone.localtime(
                    asistencia.importacion.fecha_importacion
                ).strftime('%d/%m/%Y %H:%M')

        ws_detalle.append([
            asistencia.fecha.strftime('%d/%m/%Y') if asistencia.fecha else '',
            obtener_nombre_dia(asistencia.fecha) if asistencia.fecha else '',
            asistencia.id_biometrico,
            trabajador_nombre,
            empresa,
            area,
            puesto,
            horario,
            asistencia.hora_entrada.strftime('%H:%M:%S') if asistencia.hora_entrada else '',
            asistencia.hora_salida.strftime('%H:%M:%S') if asistencia.hora_salida else '',
            asistencia.cantidad_checadas,
            asistencia.get_estado_display(),
            asistencia.observaciones or '',
            archivo,
            fecha_importacion,
        ])

        fila_actual = ws_detalle.max_row
        estado_fill = PatternFill('solid', fgColor=estado_colores.get(asistencia.estado, gris_suave))

        for col in range(1, len(headers_detalle) + 1):
            cell = ws_detalle.cell(row=fila_actual, column=col)
            cell.border = border
            cell.alignment = Alignment(vertical='top', wrap_text=True)

        ws_detalle.cell(row=fila_actual, column=12).fill = estado_fill
        ws_detalle.cell(row=fila_actual, column=12).font = Font(bold=True, color=azul)

    ws_detalle.freeze_panes = 'A2'
    ws_detalle.auto_filter.ref = ws_detalle.dimensions

    widths_detalle = {
        'A': 14,
        'B': 14,
        'C': 14,
        'D': 34,
        'E': 18,
        'F': 22,
        'G': 24,
        'H': 24,
        'I': 14,
        'J': 14,
        'K': 18,
        'L': 26,
        'M': 48,
        'N': 32,
        'O': 20,
    }

    for col, width in widths_detalle.items():
        ws_detalle.column_dimensions[col].width = width

    # =========================
    # HOJA 3: INCIDENCIAS
    # =========================
    estados_incidencia = [
        'FALTA',
        'RETARDO',
        'SALIDA_ANTICIPADA',
        'RETARDO_Y_SALIDA_ANTICIPADA',
        'REGISTRO_INCOMPLETO',
        'SIN_TRABAJADOR',
        'SIN_HORARIO',
        'ERROR',
    ]

    headers_incidencias = [
        'Fecha',
        'Día',
        'ID biométrico',
        'Trabajador',
        'Empresa',
        'Área',
        'Estado',
        'Entrada',
        'Salida',
        'Observaciones',
        'Acción sugerida',
    ]

    ws_incidencias.append(headers_incidencias)

    for col in range(1, len(headers_incidencias) + 1):
        cell = ws_incidencias.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal='center', vertical='center')

    incidencias = asistencias.filter(estado__in=estados_incidencia)

    for asistencia in incidencias:
        trabajador = asistencia.trabajador

        empresa = ''
        area = ''

        if trabajador:
            empresa = trabajador.empresa.nombre_comercial if trabajador.empresa else ''
            area = trabajador.area.nombre if trabajador.area else ''

        trabajador_nombre = trabajador.nombre_completo if trabajador else asistencia.nombre_biometrico

        ws_incidencias.append([
            asistencia.fecha.strftime('%d/%m/%Y') if asistencia.fecha else '',
            obtener_nombre_dia(asistencia.fecha) if asistencia.fecha else '',
            asistencia.id_biometrico,
            trabajador_nombre,
            empresa,
            area,
            asistencia.get_estado_display(),
            asistencia.hora_entrada.strftime('%H:%M:%S') if asistencia.hora_entrada else '',
            asistencia.hora_salida.strftime('%H:%M:%S') if asistencia.hora_salida else '',
            asistencia.observaciones or '',
            obtener_accion_sugerida_asistencia(asistencia),
        ])

        fila_actual = ws_incidencias.max_row
        estado_fill = PatternFill('solid', fgColor=estado_colores.get(asistencia.estado, gris_suave))

        for col in range(1, len(headers_incidencias) + 1):
            cell = ws_incidencias.cell(row=fila_actual, column=col)
            cell.border = border
            cell.alignment = Alignment(vertical='top', wrap_text=True)

        ws_incidencias.cell(row=fila_actual, column=7).fill = estado_fill
        ws_incidencias.cell(row=fila_actual, column=7).font = Font(bold=True, color=azul)

    ws_incidencias.freeze_panes = 'A2'
    ws_incidencias.auto_filter.ref = ws_incidencias.dimensions

    widths_incidencias = {
        'A': 14,
        'B': 14,
        'C': 14,
        'D': 34,
        'E': 18,
        'F': 22,
        'G': 28,
        'H': 14,
        'I': 14,
        'J': 48,
        'K': 42,
    }

    for col, width in widths_incidencias.items():
        ws_incidencias.column_dimensions[col].width = width

    # Ajustes generales
    for ws in [ws_resumen, ws_detalle, ws_incidencias]:
        for row in ws.iter_rows():
            for cell in row:
                cell.alignment = Alignment(
                    vertical=cell.alignment.vertical or 'center',
                    horizontal=cell.alignment.horizontal or 'left',
                    wrap_text=cell.alignment.wrap_text,
                )

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    fecha_inicio = request.GET.get('fecha_inicio') or timezone.localdate().strftime('%Y-%m-%d')
    fecha_fin = request.GET.get('fecha_fin') or timezone.localdate().strftime('%Y-%m-%d')

    filename = f'asistencias_Direccion_{fecha_inicio}_a_{fecha_fin}.xlsx'

    response = HttpResponse(
        output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    return response

def _dashboard_distribucion_asistencias(conteos):
    """Cada registro aparece en una sola categoría, incluso los estados desconocidos."""
    grupos = (
        ('Completas', '#12b76a', ('COMPLETA',)),
        ('Faltas', '#f04438', ('FALTA',)),
        ('Retardos', '#f79009', ('RETARDO',)),
        ('Salidas anticipadas', '#fb6514', ('SALIDA_ANTICIPADA',)),
        ('Retardo y salida', '#b45309', ('RETARDO_Y_SALIDA_ANTICIPADA',)),
        ('Incompletas', '#98a2b3', ('REGISTRO_INCOMPLETO',)),
        ('Incapacidades', '#7a5af8', ('INCAPACIDAD',)),
        ('Descanso / no laborable', '#64748b', ('DESCANSO', 'NO_LABORABLE')),
        ('Vacaciones / permisos', '#0891b2', ('VACACIONES', 'PERMISO_SIN_GOCE')),
        ('Registros por corregir', '#b91c1c', ('SIN_TRABAJADOR', 'SIN_HORARIO', 'ERROR', 'DUPLICADO')),
    )
    datos = [(label, color, sum(conteos.get(e, 0) for e in estados))
             for label, color, estados in grupos]
    conocidos = {e for _, _, estados in grupos for e in estados}
    otros = sum(n for e, n in conteos.items() if e not in conocidos)
    if otros:
        datos.append(('Otros estados', '#475569', otros))
    datos = [(label, color, n) for label, color, n in datos if n > 0]
    total = sum(n for _, _, n in datos)
    return {
        'labels': [label for label, _, _ in datos],
        'values': [n for _, _, n in datos],
        'colors': [color for _, color, _ in datos],
        'total': total,
        'detalle': [{'label': label, 'color': color, 'cantidad': n,
                     'porcentaje': n * 100 / total if total else 0}
                    for label, color, n in datos],
    }


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def dashboard_ejecutivo(request):
    seccion = request.GET.get('seccion', '').strip()
    secciones = ('resumen', 'comercial', 'operacion', 'capital-humano')
    if seccion not in secciones:
        # Los enlaces anteriores con filtros de asistencia conservan su significado.
        seccion = ('capital-humano' if any(request.GET.get(k) for k in
                   ('fecha_inicio', 'fecha_fin', 'empresa')) else 'resumen')
    if seccion != 'capital-humano':
        contexto = {'seccion_dashboard': seccion}
        if seccion == 'resumen':
            from .dashboard_indicadores import resumen
            contexto.update(resumen(request.user))
        elif seccion == 'comercial':
            from .dashboard_indicadores import comercial
            contexto.update(comercial(request.user, request.GET))
        elif seccion == 'operacion':
            from .dashboard_indicadores import operacion, detalle_prestamos_herramientas
            contexto.update(operacion(request.user))
            if request.GET.get('detalle') == 'prestamos-herramientas':
                contexto.update(detalle_prestamos_herramientas(request.user, request.GET))
        return render(request, 'direccion/dashboard/ejecutivo.html', contexto)

    hoy = timezone.localdate()

    fecha_inicio = request.GET.get('fecha_inicio', '').strip()
    fecha_fin = request.GET.get('fecha_fin', '').strip()
    empresa_id = request.GET.get('empresa', '').strip()

    ultima_importacion = ImportacionAsistencia.objects.filter(
        periodo_inicio__isnull=False,
        periodo_fin__isnull=False,
    ).order_by(
        '-periodo_fin',
        '-fecha_importacion',
    ).first()

    usando_ultimo_periodo = False

    if not fecha_inicio and not fecha_fin and ultima_importacion:
        fecha_inicio = ultima_importacion.periodo_inicio.strftime('%Y-%m-%d')
        fecha_fin = ultima_importacion.periodo_fin.strftime('%Y-%m-%d')
        usando_ultimo_periodo = True
    else:
        if not fecha_inicio:
            fecha_inicio = hoy.replace(day=1).strftime('%Y-%m-%d')

        if not fecha_fin:
            fecha_fin = hoy.strftime('%Y-%m-%d')

    asistencias = AsistenciaDiaria.objects.select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__area',
        'trabajador__puesto',
    ).filter(
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin,
    )

    trabajadores = Trabajador.objects.select_related(
        'empresa',
        'area',
        'puesto',
    ).filter(
        activo=True,
    )

    empresas = Empresa.objects.filter(
        activa=True
    ).order_by(
        'nombre_comercial'
    )

    if empresa_id:
        asistencias = asistencias.filter(trabajador__empresa_id=empresa_id)
        trabajadores = trabajadores.filter(empresa_id=empresa_id)

    estados_incidencia = [
        'FALTA',
        'RETARDO',
        'SALIDA_ANTICIPADA',
        'RETARDO_Y_SALIDA_ANTICIPADA',
        'REGISTRO_INCOMPLETO',
        'SIN_TRABAJADOR',
        'SIN_HORARIO',
        'ERROR',
    ]

    total_trabajadores = trabajadores.count()
    total_registros = asistencias.count()
    total_completas = asistencias.filter(estado='COMPLETA').count()
    total_faltas = asistencias.filter(estado='FALTA').count()
    total_retardos = asistencias.filter(
        estado__in=['RETARDO', 'RETARDO_Y_SALIDA_ANTICIPADA']
    ).count()
    total_salidas_anticipadas = asistencias.filter(
        estado__in=['SALIDA_ANTICIPADA', 'RETARDO_Y_SALIDA_ANTICIPADA']
    ).count()
    total_incompletas = asistencias.filter(estado='REGISTRO_INCOMPLETO').count()
    total_incapacidades = asistencias.filter(estado='INCAPACIDAD').count()
    conteos_estados = dict(asistencias.order_by().values('estado').annotate(n=Count('pk')).values_list('estado', 'n'))
    grafica_estados = _dashboard_distribucion_asistencias(conteos_estados)
    total_no_laborables = asistencias.filter(estado='NO_LABORABLE').count()
    total_sin_trabajador = asistencias.filter(estado='SIN_TRABAJADOR').count()
    total_sin_horario = asistencias.filter(estado='SIN_HORARIO').count()

    total_incidencias = asistencias.filter(
        estado__in=estados_incidencia
    ).count()

    resumen_empresas = []

    for empresa in empresas:
        trabajadores_empresa = Trabajador.objects.filter(
            empresa=empresa,
            activo=True,
        )

        asistencias_empresa = AsistenciaDiaria.objects.filter(
            trabajador__empresa=empresa,
            fecha__gte=fecha_inicio,
            fecha__lte=fecha_fin,
        )

        if empresa_id and str(empresa.id) != str(empresa_id):
            continue

        incidencias_empresa = asistencias_empresa.filter(
            estado__in=estados_incidencia
        ).count()

        resumen_empresas.append({
            'empresa': empresa,
            'trabajadores': trabajadores_empresa.count(),
            'registros': asistencias_empresa.count(),
            'completas': asistencias_empresa.filter(estado='COMPLETA').count(),
            'faltas': asistencias_empresa.filter(estado='FALTA').count(),
            'retardos': asistencias_empresa.filter(
                estado__in=['RETARDO', 'RETARDO_Y_SALIDA_ANTICIPADA']
            ).count(),
            'salidas': asistencias_empresa.filter(
                estado__in=['SALIDA_ANTICIPADA', 'RETARDO_Y_SALIDA_ANTICIPADA']
            ).count(),
            'incompletas': asistencias_empresa.filter(estado='REGISTRO_INCOMPLETO').count(),
            'incapacidades': asistencias_empresa.filter(estado='INCAPACIDAD').count(),
            'incidencias': incidencias_empresa,
        })

    grafica_empresas = {
        'labels': [
            item['empresa'].nombre_comercial for item in resumen_empresas
        ],
        'values': [
            item['incidencias'] for item in resumen_empresas
        ],
    }

    top_trabajadores = []

    trabajadores_con_asistencia = trabajadores.filter(
        asistencias_diarias__fecha__gte=fecha_inicio,
        asistencias_diarias__fecha__lte=fecha_fin,
    ).distinct()

    for trabajador in trabajadores_con_asistencia:
        asistencias_trabajador = asistencias.filter(
            trabajador=trabajador
        )

        faltas = asistencias_trabajador.filter(estado='FALTA').count()
        retardos = asistencias_trabajador.filter(
            estado__in=['RETARDO', 'RETARDO_Y_SALIDA_ANTICIPADA']
        ).count()
        salidas = asistencias_trabajador.filter(
            estado__in=['SALIDA_ANTICIPADA', 'RETARDO_Y_SALIDA_ANTICIPADA']
        ).count()
        incompletas = asistencias_trabajador.filter(estado='REGISTRO_INCOMPLETO').count()

        total = asistencias_trabajador.filter(estado__in=estados_incidencia).count()

        if total > 0:
            top_trabajadores.append({
                'trabajador': trabajador,
                'faltas': faltas,
                'retardos': retardos,
                'salidas': salidas,
                'incompletas': incompletas,
                'total': total,
            })

    top_trabajadores = sorted(
        top_trabajadores,
        key=lambda item: item['total'],
        reverse=True
    )[:10]

    ultimas_incidencias = asistencias.filter(
        estado__in=estados_incidencia
    ).order_by(
        '-fecha',
        'trabajador__nombre',
        'trabajador__apellido_paterno',
    )[:12]

    incapacidades_activas = IncapacidadTrabajador.objects.select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__area',
    ).exclude(
        estado=IncapacidadTrabajador.Estado.CANCELADA
    ).filter(
        fecha_inicio__lte=fecha_fin,
        fecha_fin__gte=fecha_inicio,
    )

    if empresa_id:
        incapacidades_activas = incapacidades_activas.filter(
            trabajador__empresa_id=empresa_id
        )

    total_incapacidades_activas = incapacidades_activas.count()

    tendencia_por_fecha = {}

    for asistencia in asistencias.order_by('fecha'):
        if not asistencia.fecha:
            continue

        fecha_key = asistencia.fecha.strftime('%d/%m/%Y')

        if fecha_key not in tendencia_por_fecha:
            tendencia_por_fecha[fecha_key] = {
                'completas': 0,
                'incidencias': 0,
            }

        if asistencia.estado == 'COMPLETA':
            tendencia_por_fecha[fecha_key]['completas'] += 1

        if asistencia.estado in estados_incidencia:
            tendencia_por_fecha[fecha_key]['incidencias'] += 1

    grafica_tendencia = {
        'labels': list(tendencia_por_fecha.keys()),
        'completas': [
            item['completas'] for item in tendencia_por_fecha.values()
        ],
        'incidencias': [
            item['incidencias'] for item in tendencia_por_fecha.values()
        ],
    }

    return render(request, 'direccion/dashboard/ejecutivo.html', {
        'seccion_dashboard': seccion,
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'empresa_id': empresa_id,

        'ultima_importacion': ultima_importacion,
        'usando_ultimo_periodo': usando_ultimo_periodo,

        'empresas': empresas,

        'total_trabajadores': total_trabajadores,
        'total_registros': total_registros,
        'total_completas': total_completas,
        'total_faltas': total_faltas,
        'total_retardos': total_retardos,
        'total_salidas_anticipadas': total_salidas_anticipadas,
        'total_incompletas': total_incompletas,
        'total_incapacidades': total_incapacidades,

        'total_no_laborables': total_no_laborables,
        'total_sin_trabajador': total_sin_trabajador,
        'total_sin_horario': total_sin_horario,
        'total_incidencias': total_incidencias,
        'total_incapacidades_activas': total_incapacidades_activas,

        'resumen_empresas': resumen_empresas,
        'top_trabajadores': top_trabajadores,
        'ultimas_incidencias': ultimas_incidencias,
        'incapacidades_activas': incapacidades_activas[:8],
        'grafica_estados_json': grafica_estados,
        'grafica_empresas_json': grafica_empresas,
        'grafica_tendencia_json': grafica_tendencia,
    })

@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def reportes_ejecutivos(request):
    hoy = timezone.localdate()

    fecha_inicio = request.GET.get('fecha_inicio', '').strip()
    fecha_fin = request.GET.get('fecha_fin', '').strip()
    empresa_id = request.GET.get('empresa', '').strip()

    if not fecha_inicio:
        fecha_inicio = hoy.replace(day=1).strftime('%Y-%m-%d')

    if not fecha_fin:
        fecha_fin = hoy.strftime('%Y-%m-%d')

    empresas = Empresa.objects.filter(
        activa=True
    ).order_by(
        'nombre_comercial'
    )

    trabajadores = Trabajador.objects.select_related(
        'empresa',
        'area',
        'puesto',
    ).filter(
        activo=True
    )

    asistencias = AsistenciaDiaria.objects.select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__area',
        'trabajador__puesto',
    ).filter(
        fecha__gte=fecha_inicio,
        fecha__lte=fecha_fin,
    )

    if empresa_id:
        trabajadores = trabajadores.filter(empresa_id=empresa_id)
        asistencias = asistencias.filter(trabajador__empresa_id=empresa_id)

    estados_incidencia = [
        'FALTA',
        'RETARDO',
        'SALIDA_ANTICIPADA',
        'RETARDO_Y_SALIDA_ANTICIPADA',
        'REGISTRO_INCOMPLETO',
        'SIN_TRABAJADOR',
        'SIN_HORARIO',
        'ERROR',
    ]

    total_trabajadores = trabajadores.count()
    total_empresas = empresas.count()
    total_registros = asistencias.count()
    total_completas = asistencias.filter(estado='COMPLETA').count()
    total_faltas = asistencias.filter(estado='FALTA').count()
    total_retardos = asistencias.filter(
        estado__in=['RETARDO', 'RETARDO_Y_SALIDA_ANTICIPADA']
    ).count()
    total_salidas_anticipadas = asistencias.filter(
        estado__in=['SALIDA_ANTICIPADA', 'RETARDO_Y_SALIDA_ANTICIPADA']
    ).count()
    total_incompletas = asistencias.filter(estado='REGISTRO_INCOMPLETO').count()
    total_incidencias = asistencias.filter(estado__in=estados_incidencia).count()

    vacaciones_pendientes = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).count()

    incapacidades_activas = IncapacidadTrabajador.objects.select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__area',
    ).exclude(
        estado=IncapacidadTrabajador.Estado.CANCELADA
    ).filter(
        fecha_inicio__lte=fecha_fin,
        fecha_fin__gte=fecha_inicio,
    )

    if empresa_id:
        incapacidades_activas = incapacidades_activas.filter(
            trabajador__empresa_id=empresa_id
        )

    total_incapacidades_activas = incapacidades_activas.count()

    resumen_empresas = []

    for empresa in empresas:
        if empresa_id and str(empresa.id) != str(empresa_id):
            continue

        trabajadores_empresa = Trabajador.objects.filter(
            empresa=empresa,
            activo=True
        )

        asistencias_empresa = AsistenciaDiaria.objects.filter(
            trabajador__empresa=empresa,
            fecha__gte=fecha_inicio,
            fecha__lte=fecha_fin,
        )

        resumen_empresas.append({
            'empresa': empresa,
            'trabajadores': trabajadores_empresa.count(),
            'registros': asistencias_empresa.count(),
            'completas': asistencias_empresa.filter(estado='COMPLETA').count(),
            'faltas': asistencias_empresa.filter(estado='FALTA').count(),
            'retardos': asistencias_empresa.filter(
                estado__in=['RETARDO', 'RETARDO_Y_SALIDA_ANTICIPADA']
            ).count(),
            'salidas': asistencias_empresa.filter(
                estado__in=['SALIDA_ANTICIPADA', 'RETARDO_Y_SALIDA_ANTICIPADA']
            ).count(),
            'incompletas': asistencias_empresa.filter(estado='REGISTRO_INCOMPLETO').count(),
            'incidencias': asistencias_empresa.filter(estado__in=estados_incidencia).count(),
        })

    top_incidencias = asistencias.filter(
        estado__in=estados_incidencia
    ).order_by(
        '-fecha',
        'trabajador__nombre',
        'trabajador__apellido_paterno'
    )[:10]

    return render(request, 'direccion/reportes/ejecutivos.html', {
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'empresa_id': empresa_id,
        'empresas': empresas,

        'total_empresas': total_empresas,
        'total_trabajadores': total_trabajadores,
        'total_registros': total_registros,
        'total_completas': total_completas,
        'total_faltas': total_faltas,
        'total_retardos': total_retardos,
        'total_salidas_anticipadas': total_salidas_anticipadas,
        'total_incompletas': total_incompletas,
        'total_incidencias': total_incidencias,
        'total_incapacidades_activas': total_incapacidades_activas,
        'vacaciones_pendientes': vacaciones_pendientes,

        'resumen_empresas': resumen_empresas,
        'top_incidencias': top_incidencias,
    })

@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def cotizaciones_autorizacion_index(request):
    q = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '').strip()

    cotizaciones = Cotizacion.objects.select_related(
        'cliente',
        'expediente',
        'creada_por',
        'aprobada_por',
    ).filter(
        estado__in=[
            Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
            Cotizacion.EstadoCotizacion.APROBADA,
            Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
        ],
        activo=True,
    ).order_by('-actualizado_en', '-creado_en')

    if q:
        cotizaciones = cotizaciones.filter(
            Q(folio__icontains=q) |
            Q(cliente__nombre_comercial__icontains=q) |
            Q(asunto__icontains=q) |
            Q(creada_por__first_name__icontains=q) |
            Q(creada_por__last_name__icontains=q)
        )

    if estado:
        cotizaciones = cotizaciones.filter(estado=estado)

    context = {
        'cotizaciones': cotizaciones,
        'q': q,
        'estado': estado,
        'estados_autorizacion': [
            (
                Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
                'En revisión Dirección'
            ),
            (
                Cotizacion.EstadoCotizacion.APROBADA,
                'Aprobada'
            ),
            (
                Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
                'Corrección solicitada'
            ),
        ],
    }

    return render(request, 'direccion/autorizaciones/cotizaciones/index.html', context)


@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def cotizacion_autorizacion_detail(request, pk):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            'cliente',
            'expediente',
            'expediente__cotizador_responsable',
            'creada_por',
            'aprobada_por',
        ),
        pk=pk
    )

    detalles = cotizacion.detalles.select_related(
        'producto_cotizable'
    ).filter(activo=True).order_by('partida', 'id')

    context = {
        'cotizacion': cotizacion,
        'detalles': detalles,
        'etapa': 'DIRECCION',
        'titulo_autorizacion': 'Autorización de Dirección',
        'subtitulo_autorizacion': 'Revisión final de rentabilidad y autorización',
        'titulo_comentarios': 'Comentarios de Dirección',
        'texto_accion_principal': 'Autorizar cotización',
        'estado_revision': Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
        'url_volver': reverse('direccion:autorizaciones_cotizaciones'),
        'url_aprobar': reverse('direccion:autorizaciones_cotizacion_aprobar', args=[pk]),
        'url_corregir': reverse('direccion:autorizaciones_cotizacion_correccion', args=[pk]),
        'campo_observaciones': 'observaciones_direccion',
    }

    return render(request, 'direccion/autorizaciones/cotizaciones/detail.html', context)
@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def cotizacion_autorizacion_aprobar(request, pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != 'POST':
        return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)

    if cotizacion.estado != Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION:
        messages.error(request, 'Solo se pueden aprobar cotizaciones que estén en revisión de Dirección.')
        return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)

    cotizacion.recalcular_totales()
    try:
        cotizacion = aprobar_revision(
            cotizacion.pk,
            RevisionCotizacion.Etapa.DIRECCION,
            request.user,
            request.POST.get('observaciones_direccion', ''),
        )
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
        return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)

    resolver_evento_flujo(
        evento="COTIZACION_REVISION_DIRECCION",
        referencia_id=cotizacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    notificar_evento_flujo(
        evento="COTIZACION_APROBADA",
        referencia_id=cotizacion.pk,
        titulo="Cotización autorizada por Dirección",
        mensaje=f"{cotizacion.folio} ya puede continuar con el envío al cliente.",
        modulo_origen="DIRECCION",
        modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        url_destino=(
            f"/ventas/cotizaciones/{cotizacion.pk}/"
            "?embed=1&origen=envio&abrir_envio=1"
        ),
        tab_id=f"ventas-cotizacion-{cotizacion.pk}",
        tab_title="Ventas - Cotización autorizada",
        tab_icon="bi-check-circle",
    )

    # Aviso informativo individual: el cotizador deja la gestión en manos
    # de Jefatura de Ventas. No sustituye el aviso operativo de envío.
    cotizador = (
        cotizacion.expediente.cotizador_responsable
        if cotizacion.expediente_id else None
    )
    if cotizador and cotizador.is_active:
        notificar_evento_flujo(
            evento="COTIZACION_AUTORIZADA_COTIZADOR",
            referencia_id=cotizacion.pk,
            titulo="Tu cotización fue autorizada por Dirección",
            mensaje=(
                f"{cotizacion.folio}: no necesitas hacer nada por ahora. "
                "Jefatura de Ventas gestionará el envío al cliente."
            ),
            modulo_origen="DIRECCION",
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
            usuario_destino=cotizador,
            tipo=NotificacionSistema.TipoNotificacion.INFO,
            url_destino=(
                reverse("ventas:cotizacion_detail", args=[cotizacion.pk])
                + "?embed=1&aviso_autorizacion_cotizador=1"
            ),
            tab_id=f"ventas-cotizacion-{cotizacion.pk}",
            tab_title=f"Cotización {cotizacion.folio}",
            tab_icon="bi-check-circle",
        )

    messages.success(request, f'La cotización {cotizacion.folio} fue aprobada correctamente.')

    return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)


@login_required
@permiso_modulo_required('DIRECCION', 'autorizar')
def cotizacion_autorizacion_solicitar_correccion(request, pk):
    cotizacion = get_object_or_404(Cotizacion, pk=pk)

    if request.method != 'POST':
        return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)

    if cotizacion.estado != Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION:
        messages.error(request, 'Solo se puede solicitar corrección de cotizaciones en revisión.')
        return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)

    observaciones = request.POST.get('observaciones_direccion', '').strip()

    if not observaciones:
        messages.error(request, 'Debes escribir el motivo o las observaciones de corrección.')
        return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)

    try:
        cotizacion, correccion = solicitar_correccion(
            cotizacion.pk,
            RevisionCotizacion.Etapa.DIRECCION,
            request.user,
            observaciones,
        )
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
        return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)

    resolver_evento_flujo(
        evento="COTIZACION_REVISION_DIRECCION",
        referencia_id=cotizacion.pk,
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
    )
    notificar_correccion(correccion)

    messages.warning(request, f'Se solicitó corrección para la cotización {cotizacion.folio}.')

    return redirect('direccion:autorizaciones_cotizacion_detail', pk=cotizacion.pk)
