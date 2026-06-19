from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone

from apps.recursos_humanos.models import SolicitudVacaciones


from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required

from apps.sistema.decorators import permiso_modulo_required

from .models import Empresa
from .forms import EmpresaForm

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.db.models import Q

from apps.sistema.decorators import permiso_modulo_required
from apps.recursos_humanos.models import AsistenciaDiaria, Trabajador, Area
from apps.direccion.models import Empresa

def es_usuario_direccion(user):
    """
    Temporalmente permitimos staff o superusuario.
    Después podemos cambiarlo por grupo/permiso específico: Dirección.
    """
    return user.is_authenticated and (user.is_staff or user.is_superuser)


@login_required
@user_passes_test(es_usuario_direccion)
def direccion_index(request):
    vacaciones_pendientes = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).count()

    return render(request, 'direccion/index.html', {
        'vacaciones_pendientes': vacaciones_pendientes,
    })


@login_required
@user_passes_test(es_usuario_direccion)
def autorizaciones_index(request):
    vacaciones_pendientes = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        activo=True
    ).count()

    return render(request, 'direccion/autorizaciones/index.html', {
        'vacaciones_pendientes': vacaciones_pendientes,
    })


@login_required
@user_passes_test(es_usuario_direccion)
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
@user_passes_test(es_usuario_direccion)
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
@user_passes_test(es_usuario_direccion)
def vacaciones_autorizar(request, pk):
    solicitud = get_object_or_404(SolicitudVacaciones, pk=pk)

    if request.method == 'POST' and solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        nombre_usuario = request.user.get_full_name() or request.user.username

        solicitud.estado = SolicitudVacaciones.EstadoSolicitud.AUTORIZADA
        solicitud.autorizado_por = nombre_usuario
        solicitud.fecha_autorizacion = timezone.localdate()
        solicitud.observacion_direccion = request.POST.get('observacion_direccion', '').strip()

        solicitud.save(update_fields=[
            'estado',
            'autorizado_por',
            'fecha_autorizacion',
            'observacion_direccion',
            'actualizado_en',
        ])

    return redirect('/direccion/autorizaciones/vacaciones/?embed=1')


@login_required
@user_passes_test(es_usuario_direccion)
def vacaciones_rechazar(request, pk):
    solicitud = get_object_or_404(SolicitudVacaciones, pk=pk)

    if request.method == 'POST' and solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        nombre_usuario = request.user.get_full_name() or request.user.username

        solicitud.estado = SolicitudVacaciones.EstadoSolicitud.RECHAZADA
        solicitud.autorizado_por = nombre_usuario
        solicitud.fecha_autorizacion = timezone.localdate()
        solicitud.observacion_direccion = request.POST.get('observacion_direccion', '').strip()

        solicitud.save(update_fields=[
            'estado',
            'autorizado_por',
            'fecha_autorizacion',
            'observacion_direccion',
            'actualizado_en',
        ])

    return redirect('/direccion/autorizaciones/vacaciones/?embed=1')


@login_required
@permiso_modulo_required('DIRECCION', 'ver')
def empresas_index(request):
    empresas = Empresa.objects.all().order_by('nombre_comercial')

    return render(request, 'direccion/empresas/index.html', {
        'empresas': empresas,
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
        'area',
        'puesto',
        'horario_laboral',
    ).order_by(
        'nombre',
        'apellido_paterno',
        'apellido_materno',
    )

    return render(request, 'direccion/empresas/detail.html', {
        'empresa': empresa,
        'trabajadores': trabajadores,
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