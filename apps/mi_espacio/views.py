from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from apps.recursos_humanos.models import Trabajador, SolicitudVacaciones
from .forms import SolicitudVacacionesEmpleadoForm

from datetime import datetime

from django.http import JsonResponse
from django.core.exceptions import ValidationError

from apps.recursos_humanos.services.vacaciones_service import calcular_preview_solicitud_vacaciones

from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils import timezone

from docx import Document

from apps.recursos_humanos.models import PlantillaDocumento, RenunciaVoluntaria
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from apps.recursos_humanos.forms import RenunciaVoluntariaEmpleadoForm
from apps.recursos_humanos.models import IntencionRenuncia, RenunciaVoluntaria, Trabajador
from apps.recursos_humanos.services.renuncias_service import generar_renuncia_voluntaria_docx
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema

def obtener_trabajador_usuario(usuario):
    trabajador = getattr(usuario, 'trabajador', None)

    if trabajador:
        return trabajador

    perfil = getattr(usuario, 'perfil_sistema', None)

    if perfil and getattr(perfil, 'trabajador', None):
        return perfil.trabajador

    trabajador = Trabajador.objects.filter(
        usuario=usuario,
        activo=True
    ).select_related(
        'empresa',
        'area',
        'puesto'
    ).first()

    return trabajador


def obtener_o_crear_intencion_renuncia(usuario, trabajador):
    intencion = IntencionRenuncia.objects.create(
        trabajador=trabajador,
        usuario=usuario,
        estado=IntencionRenuncia.EstadoIntencion.PENDIENTE
    )

    crear_notificacion_sistema(
        titulo='Intención de renuncia',
        mensaje=f'{trabajador.nombre_completo} ingresó al apartado de renuncia voluntaria.',
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        modulo_origen='RECURSOS_HUMANOS',
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino='/recursos-humanos/renuncias/?embed=1',
        tab_id='direccion-renuncias-voluntarias',
        tab_title='Dirección - Renuncias voluntarias',
        tab_icon='bi-file-earmark-text',
        referencia_modelo='IntencionRenuncia',
        referencia_id=intencion.id,
    )

    return intencion

@login_required
def renuncia_inicio(request):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        messages.error(request, 'No se encontró un trabajador asociado a tu usuario.')
        return redirect('/mi-espacio/')

    intencion = obtener_o_crear_intencion_renuncia(request.user, trabajador)

    renuncia_existente = RenunciaVoluntaria.objects.filter(
        trabajador=trabajador,
        activo=True
    ).exclude(
        estado=RenunciaVoluntaria.EstadoRenuncia.CANCELADA
    ).order_by('-creado_en').first()

    return render(request, 'mi_espacio/renuncias/inicio.html', {
        'trabajador': trabajador,
        'intencion': intencion,
        'renuncia_existente': renuncia_existente,
    })


@login_required
def renuncia_create(request):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        messages.error(request, 'No se encontró un trabajador asociado a tu usuario.')
        return redirect('/mi-espacio/')

    intencion = obtener_o_crear_intencion_renuncia(request.user, trabajador)

    renuncia_existente = RenunciaVoluntaria.objects.filter(
        trabajador=trabajador,
        activo=True
    ).exclude(
        estado=RenunciaVoluntaria.EstadoRenuncia.CANCELADA
    ).order_by('-creado_en').first()

    if renuncia_existente:
        messages.info(request, 'Ya tienes una renuncia voluntaria registrada.')
        return redirect(f'/mi-espacio/renuncia/{renuncia_existente.id}/')

    if request.method == 'POST':
        form = RenunciaVoluntariaEmpleadoForm(
            request.POST,
            trabajador=trabajador
        )

        if form.is_valid():
            renuncia = form.save(commit=False)
            renuncia.trabajador = trabajador
            renuncia.intencion_renuncia = intencion
            renuncia.registrado_por = request.user
            renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.BORRADOR
            renuncia.save()

            try:
                generar_renuncia_voluntaria_docx(renuncia)

                intencion.estado = IntencionRenuncia.EstadoIntencion.CONVERTIDO_RENUNCIA
                intencion.fecha_atencion = timezone.now()
                intencion.save(update_fields=[
                    'estado',
                    'fecha_atencion',
                    'actualizado_en',
                ])

                messages.success(request, 'Tu renuncia voluntaria fue generada correctamente.')
                return redirect(f'/mi-espacio/renuncia/{renuncia.id}/')

            except Exception as error:
                messages.error(request, f'La renuncia se guardó, pero no se pudo generar el documento: {error}')
                return redirect(f'/mi-espacio/renuncia/{renuncia.id}/')
    else:
        form = RenunciaVoluntariaEmpleadoForm(
            trabajador=trabajador
        )

    return render(request, 'mi_espacio/renuncias/form.html', {
        'form': form,
        'trabajador': trabajador,
        'intencion': intencion,
    })


@login_required
def renuncia_detail(request, pk):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        messages.error(request, 'No se encontró un trabajador asociado a tu usuario.')
        return redirect('/mi-espacio/')

    renuncia = get_object_or_404(
        RenunciaVoluntaria.objects.select_related(
            'trabajador',
            'trabajador__empresa',
            'trabajador__area',
            'trabajador__puesto',
            'plantilla',
            'intencion_renuncia',
        ),
        pk=pk,
        trabajador=trabajador,
        activo=True
    )

    return render(request, 'mi_espacio/renuncias/detail.html', {
        'renuncia': renuncia,
        'trabajador': trabajador,
    })


@login_required
def renuncia_download(request, pk):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        raise Http404('Trabajador no encontrado.')

    renuncia = get_object_or_404(
        RenunciaVoluntaria,
        pk=pk,
        trabajador=trabajador,
        activo=True
    )

    if not renuncia.documento_generado:
        raise Http404('La renuncia no tiene documento generado.')

    return FileResponse(
        renuncia.documento_generado.open('rb'),
        as_attachment=True,
        filename=renuncia.documento_generado.name.split('/')[-1]
    )

MESES = {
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


def fecha_larga(fecha):
    if not fecha:
        return ''

    return f'{fecha.day:02d} de {MESES[fecha.month]} del {fecha.year}'


def limpiar_nombre_archivo(texto):
    texto = str(texto or '').upper().strip()
    resultado = []

    for caracter in texto:
        if caracter.isalnum():
            resultado.append(caracter)
        elif caracter in [' ', '-', '_']:
            resultado.append('_')

    return ''.join(resultado).replace('__', '_').strip('_') or 'RENUNCIA_VOLUNTARIA'


def obtener_plantilla_renuncia():
    plantilla = PlantillaDocumento.objects.filter(
        activa=True,
        es_predeterminada=True,
        tipo_documento=PlantillaDocumento.TipoDocumento.RENUNCIA_VOLUNTARIA
    ).first()

    if plantilla:
        return plantilla

    plantilla = PlantillaDocumento.objects.filter(
        activa=True,
        tipo_documento=PlantillaDocumento.TipoDocumento.RENUNCIA_VOLUNTARIA
    ).order_by('nombre').first()

    if plantilla:
        return plantilla

    raise ValidationError(
        'No existe una plantilla activa de tipo Renuncia voluntaria.'
    )


def construir_variables_renuncia(renuncia):
    return {
        '{{lugar_fecha}}': f'{renuncia.lugar_firma or "Xalapa, Ver."}; a {fecha_larga(renuncia.fecha_renuncia)}',
        '{{empresa_nombre}}': renuncia.empresa_nombre or '',
        '{{empresa_domicilio}}': renuncia.empresa_domicilio or '',
        '{{empresa_rfc}}': renuncia.empresa_rfc or '',
        '{{representante_nombre}}': renuncia.representante_nombre or '',
        '{{representante_cargo}}': renuncia.representante_cargo or '',
        '{{trabajador_nombre}}': renuncia.trabajador_nombre or '',
        '{{trabajador_curp}}': renuncia.trabajador_curp or '',
        '{{trabajador_puesto}}': renuncia.trabajador_puesto or '',
        '{{trabajador_area}}': renuncia.trabajador_area or '',
        '{{fecha_renuncia_larga}}': fecha_larga(renuncia.fecha_renuncia),
        '{{fecha_baja_larga}}': fecha_larga(renuncia.fecha_baja),
        '{{motivo_renuncia}}': renuncia.motivo or '',
        '{{testigo_1}}': renuncia.testigo_1 or '',
        '{{testigo_2}}': renuncia.testigo_2 or '',
    }


def reemplazar_texto_parrafo(parrafo, variables):
    texto_original = parrafo.text

    if not texto_original:
        return

    texto_nuevo = texto_original

    for variable, valor in variables.items():
        texto_nuevo = texto_nuevo.replace(variable, str(valor))

    if texto_nuevo == texto_original:
        return

    for run in parrafo.runs:
        run.text = ''

    if parrafo.runs:
        parrafo.runs[0].text = texto_nuevo
    else:
        parrafo.add_run(texto_nuevo)


def reemplazar_variables_documento(documento, variables):
    for parrafo in documento.paragraphs:
        reemplazar_texto_parrafo(parrafo, variables)

    for tabla in documento.tables:
        for fila in tabla.rows:
            for celda in fila.cells:
                for parrafo in celda.paragraphs:
                    reemplazar_texto_parrafo(parrafo, variables)


def generar_renuncia_voluntaria_docx(renuncia):
    if not renuncia.pk:
        raise ValidationError(
            'Primero debes guardar la renuncia antes de generar el documento.'
        )

    plantilla = obtener_plantilla_renuncia()

    if not plantilla.archivo:
        raise ValidationError(
            'La plantilla de renuncia voluntaria no tiene archivo Word asociado.'
        )

    variables = construir_variables_renuncia(renuncia)

    documento = Document(plantilla.archivo.path)
    reemplazar_variables_documento(documento, variables)

    salida = BytesIO()
    documento.save(salida)
    salida.seek(0)

    fecha = renuncia.fecha_renuncia.strftime('%Y%m%d') if renuncia.fecha_renuncia else timezone.localdate().strftime('%Y%m%d')
    trabajador = limpiar_nombre_archivo(renuncia.trabajador_nombre)

    nombre_archivo = f'renuncia_voluntaria_{fecha}_{trabajador}.docx'

    renuncia.documento_generado.save(
        nombre_archivo,
        ContentFile(salida.read()),
        save=False
    )

    renuncia.plantilla = plantilla
    renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.GENERADA
    renuncia.save(update_fields=[
        'plantilla',
        'documento_generado',
        'estado',
        'actualizado_en',
    ])

    return renuncia
@login_required
def mi_espacio_index(request):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    base_template = 'base/base_embed.html' if request.GET.get('embed') == '1' else 'base/base.html'

    return render(request, 'mi_espacio/index.html', {
        'trabajador': trabajador,
        'base_template': base_template,
    })

@login_required
def mis_solicitudes_index(request):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    if not trabajador:
        return render(request, 'mi_espacio/sin_trabajador.html')

    solicitudes = SolicitudVacaciones.objects.filter(
        trabajador=trabajador
    ).order_by('-fecha_solicitud', '-id')

    return render(request, 'mi_espacio/solicitudes/index.html', {
        'trabajador': trabajador,
        'solicitudes': solicitudes,
    })


@login_required
def mis_solicitudes_vacaciones_create(request):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    if not trabajador:
        return render(request, 'mi_espacio/sin_trabajador.html')

    if request.method == 'POST':
        form = SolicitudVacacionesEmpleadoForm(request.POST)

        if form.is_valid():
            solicitud = form.save(commit=False)
            solicitud.trabajador = trabajador
            solicitud.fecha_solicitud = timezone.localdate()
            solicitud.estado = SolicitudVacaciones.EstadoSolicitud.SOLICITADA
            solicitud.save()

            return redirect('/mi-espacio/solicitudes/')
    else:
        form = SolicitudVacacionesEmpleadoForm()

    return render(request, 'mi_espacio/solicitudes/vacaciones_form.html', {
        'form': form,
        'trabajador': trabajador,
        'titulo': 'Solicitar vacaciones',
    })


@login_required
def mis_solicitudes_vacaciones_cancelar(request, pk):
    trabajador = getattr(request.user, 'trabajador_profile', None)

    if not trabajador:
        return render(request, 'mi_espacio/sin_trabajador.html')

    solicitud = get_object_or_404(
        SolicitudVacaciones,
        pk=pk,
        trabajador=trabajador
    )

    if solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        solicitud.estado = SolicitudVacaciones.EstadoSolicitud.CANCELADA
        solicitud.observaciones_rh = 'Cancelada por el trabajador antes de autorización.'
        solicitud.save(update_fields=['estado', 'observaciones_rh', 'actualizado_en'])

    return redirect('/mi-espacio/solicitudes/')

@login_required
def vacaciones_preview(request):
    trabajador = getattr(request.user, 'trabajador', None)

    if not trabajador:
        perfil = getattr(request.user, 'perfil_sistema', None)
        trabajador = getattr(perfil, 'trabajador', None) if perfil else None

    if not trabajador:
        return JsonResponse({
            'ok': False,
            'error': 'No tienes un trabajador vinculado a tu usuario.'
        }, status=400)

    fecha_inicio_raw = request.GET.get('fecha_inicio', '').strip()
    fecha_fin_raw = request.GET.get('fecha_fin', '').strip()

    if not fecha_inicio_raw or not fecha_fin_raw:
        return JsonResponse({
            'ok': False,
            'error': 'Debes seleccionar fecha de inicio y fecha final.'
        }, status=400)

    try:
        fecha_inicio = datetime.strptime(fecha_inicio_raw, '%Y-%m-%d').date()
        fecha_fin = datetime.strptime(fecha_fin_raw, '%Y-%m-%d').date()

        preview = calcular_preview_solicitud_vacaciones(
            trabajador=trabajador,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin
        )

        return JsonResponse({
            'ok': True,
            'dias_solicitados': str(preview['dias_solicitados']),
            'fecha_reintegro': preview['fecha_reintegro'].strftime('%Y-%m-%d'),
            'fecha_reintegro_texto': preview['fecha_reintegro'].strftime('%d/%m/%Y'),
            'periodo_anual_inicio': preview['periodo_anual_inicio'].strftime('%d/%m/%Y') if preview['periodo_anual_inicio'] else '',
            'periodo_anual_fin': preview['periodo_anual_fin'].strftime('%d/%m/%Y') if preview['periodo_anual_fin'] else '',
            'dias_asignados_anio': str(preview['dias_disponibles']),
            'dias_usados': str(preview['dias_usados']),
            'dias_disponibles_actuales': str(preview['dias_restantes']),
            'dias_solicitud': str(preview['dias_solicitados']),
            'dias_restantes_si_envia': str(max(preview['dias_restantes'] - preview['dias_solicitados'], 0)
            ),
        })
    except ValidationError as error:
        return JsonResponse({
            'ok': False,
            'error': str(error)
        }, status=400)

    except Exception as error:
        return JsonResponse({
            'ok': False,
            'error': f'No se pudo calcular la solicitud: {error}'
        }, status=400)