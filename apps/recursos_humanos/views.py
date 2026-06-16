from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from django.db.models import Q
from django.http import FileResponse, Http404
from .models import (
    Trabajador,
    PlantillaDocumento,
    ContratoTrabajador,
    DocumentoTrabajador,
    ResguardoTrabajador,
    SolicitudVacaciones,
    ConstanciaLaboral,
    IncapacidadTrabajador,
    HorarioLaboral,
    DetalleHorarioLaboral,
)
from .forms import (
    TrabajadorForm,
    PlantillaDocumentoForm,
    ContratoTrabajadorForm,
    ContratoFirmadoForm,
    DocumentoTrabajadorForm,
    ResguardoTrabajadorForm,
    DetalleResguardoFormSet,
    ResguardoFirmadoForm,
    SolicitudVacacionesForm,
    ConstanciaLaboralForm,
    ConstanciaLaboralFirmadaForm,
    HorarioLaboralForm,
    DetalleHorarioLaboralForm,
)
from .services.contratos_service import generar_contrato_docx
from .services.resguardos_service import generar_resguardo_docx
from .services.constancias_service import generar_constancia_docx
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from apps.sistema.decorators import permiso_modulo_required

from .models import IncapacidadTrabajador
from .forms import IncapacidadTrabajadorForm
from django.utils import timezone

def render_rh_page(request, title, subtitle, icon):
    return render(request, 'recursos_humanos/base_rh_page.html', {
        'title': title,
        'subtitle': subtitle,
        'icon': icon,
    })

@login_required
def trabajadores_index(request):
    trabajadores = Trabajador.objects.select_related('area', 'puesto').all()

    return render(request, 'recursos_humanos/trabajadores/index.html', {
        'trabajadores': trabajadores,
    })

@login_required
def trabajador_create(request):
    if request.method == 'POST':
        form = TrabajadorForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect('/recursos-humanos/trabajadores/?embed=1')
    else:
        form = TrabajadorForm()

    return render(request, 'recursos_humanos/trabajadores/form.html', {
        'form': form,
        'modo': 'crear',
        'titulo': 'Nuevo trabajador',
    })


@login_required
def trabajador_update(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)

    if request.method == 'POST':
        form = TrabajadorForm(request.POST, instance=trabajador)

        if form.is_valid():
            form.save()
            return redirect('/recursos-humanos/trabajadores/?embed=1')
    else:
        form = TrabajadorForm(instance=trabajador)

    return render(request, 'recursos_humanos/trabajadores/form.html', {
        'form': form,
        'trabajador': trabajador,
        'modo': 'editar',
        'titulo': 'Editar trabajador',
    })


@login_required
def trabajador_detail(request, pk):
    trabajador = get_object_or_404(
    Trabajador.objects.select_related(
        'empresa',
        'area',
        'puesto',
        'horario_laboral',
    ).prefetch_related(
        'horario_laboral__detalles',
    ),
    pk=pk
)

    return render(request, 'recursos_humanos/trabajadores/detail.html', {
        'trabajador': trabajador,
    })

@login_required
def expedientes_index(request):
    trabajadores = Trabajador.objects.select_related(
        'empresa',
        'horario_laboral',
        'area',
        'puesto'
    ).prefetch_related(
        'documentos',
        'contratos',
        'resguardos',
    ).all()

    return render(request, 'recursos_humanos/expedientes/index.html', {
        'trabajadores': trabajadores,
    })
@login_required
def expediente_detail(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related('area', 'puesto').prefetch_related(
            'documentos',
            'contratos',
            'contratos__plantilla',
            'incapacidades',
        ),
        pk=trabajador_id
    )

    contratos = trabajador.contratos.select_related('plantilla').all()
    documentos = trabajador.documentos.all()
    resguardos = trabajador.resguardos.prefetch_related('detalles').all()
    constancias = trabajador.constancias_laborales.select_related('plantilla').all()
    incapacidades = trabajador.incapacidades.all()

    documentos_requeridos = [
        {
            'tipo': DocumentoTrabajador.TipoDocumento.INE,
            'nombre': 'INE',
            'requerido': True,
        },
        {
            'tipo': DocumentoTrabajador.TipoDocumento.CURP,
            'nombre': 'CURP',
            'requerido': True,
        },
        {
            'tipo': DocumentoTrabajador.TipoDocumento.RFC,
            'nombre': 'RFC',
            'requerido': True,
        },
        {
            'tipo': DocumentoTrabajador.TipoDocumento.NSS,
            'nombre': 'Número de Seguridad Social',
            'requerido': True,
        },
        {
            'tipo': DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO,
            'nombre': 'Comprobante de domicilio',
            'requerido': True,
        },
        {
            'tipo': DocumentoTrabajador.TipoDocumento.ACTA_NACIMIENTO,
            'nombre': 'Acta de nacimiento',
            'requerido': True,
        },
        {
            'tipo': DocumentoTrabajador.TipoDocumento.CARTILLA_MILITAR,
            'nombre': 'Cartilla militar',
            'requerido': trabajador.sexo == Trabajador.Sexo.MASCULINO,
        },
    ]

    tipos_cargados = set(documentos.filter(activo=True).values_list('tipo_documento', flat=True))

    for item in documentos_requeridos:
        item['cargado'] = item['tipo'] in tipos_cargados

    return render(request, 'recursos_humanos/expedientes/detail.html', {
        'trabajador': trabajador,
        'contratos': contratos,
        'documentos': documentos,
        'documentos_requeridos': documentos_requeridos,
        'resguardos': resguardos,
        'constancias': constancias,
        'incapacidades': incapacidades,
    })


@login_required
def documento_trabajador_create(request, trabajador_id):
    trabajador = get_object_or_404(Trabajador, pk=trabajador_id)

    if request.method == 'POST':
        form = DocumentoTrabajadorForm(request.POST, request.FILES)

        if form.is_valid():
            documento = form.save(commit=False)
            documento.trabajador = trabajador
            documento.save()

            return redirect(f'/recursos-humanos/expedientes/{trabajador.id}/?embed=1')
    else:
        form = DocumentoTrabajadorForm()

    return render(request, 'recursos_humanos/expedientes/documento_form.html', {
        'form': form,
        'trabajador': trabajador,
        'titulo': 'Subir documento',
    })


@login_required
def documento_trabajador_download(request, pk):
    documento = get_object_or_404(DocumentoTrabajador, pk=pk)

    if not documento.archivo:
        raise Http404('El documento no tiene archivo asociado.')

    return FileResponse(
        documento.archivo.open('rb'),
        as_attachment=True,
        filename=documento.archivo.name.split('/')[-1]
    )

@login_required
def plantillas_index(request):
    plantillas = PlantillaDocumento.objects.all()

    return render(request, 'recursos_humanos/plantillas/index.html', {
        'plantillas': plantillas,
    })

@login_required
def plantilla_create(request):
    if request.method == 'POST':
        form = PlantillaDocumentoForm(request.POST, request.FILES)

        if form.is_valid():
            form.save()
            return redirect('/recursos-humanos/plantillas/?embed=1')
    else:
        form = PlantillaDocumentoForm()

    return render(request, 'recursos_humanos/plantillas/form.html', {
        'form': form,
        'titulo': 'Nueva plantilla',
        'modo': 'crear',
    })


@login_required
def plantilla_update(request, pk):
    plantilla = get_object_or_404(PlantillaDocumento, pk=pk)

    if request.method == 'POST':
        form = PlantillaDocumentoForm(request.POST, request.FILES, instance=plantilla)

        if form.is_valid():
            form.save()
            return redirect('/recursos-humanos/plantillas/?embed=1')
    else:
        form = PlantillaDocumentoForm(instance=plantilla)

    return render(request, 'recursos_humanos/plantillas/form.html', {
        'form': form,
        'plantilla': plantilla,
        'titulo': 'Editar plantilla',
        'modo': 'editar',
    })


@login_required
def plantilla_download(request, pk):
    plantilla = get_object_or_404(PlantillaDocumento, pk=pk)

    if not plantilla.archivo:
        raise Http404('La plantilla no tiene archivo asociado.')

    return FileResponse(
        plantilla.archivo.open('rb'),
        as_attachment=True,
        filename=plantilla.archivo.name.split('/')[-1]
    )


@login_required
def contratos_index(request):
    contratos = ContratoTrabajador.objects.select_related(
        'trabajador',
        'plantilla'
    ).all()

    return render(request, 'recursos_humanos/contratos/index.html', {
        'contratos': contratos,
    })
@login_required
def contrato_create(request):
    if request.method == 'POST':
        form = ContratoTrabajadorForm(request.POST)

        if form.is_valid():
            contrato = form.save(commit=False)
            contrato.estado = ContratoTrabajador.EstadoContrato.GENERADO
            contrato.save()

            trabajador = contrato.trabajador
            if contrato.tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS:
                trabajador.estado_laboral = Trabajador.EstadoLaboral.EN_PRUEBA
            elif contrato.tipo_contrato == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO:
                trabajador.estado_laboral = Trabajador.EstadoLaboral.ACTIVO
            trabajador.save(update_fields=['estado_laboral'])

            generar_contrato_docx(contrato)

            return redirect('/recursos-humanos/contratos/?embed=1')
    else:
        form = ContratoTrabajadorForm()

    trabajadores_con_prueba_ids = list(
        ContratoTrabajador.objects.filter(
            tipo_contrato=ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
        ).exclude(
            estado=ContratoTrabajador.EstadoContrato.CANCELADO
        ).values_list('trabajador_id', flat=True).distinct()
    )

    return render(request, 'recursos_humanos/contratos/form.html', {
        'form': form,
        'titulo': 'Generar contrato',
        'trabajadores_con_prueba_ids': trabajadores_con_prueba_ids,
    })


@login_required
def contrato_download(request, pk):
    contrato = get_object_or_404(ContratoTrabajador, pk=pk)

    if not contrato.archivo_generado:
        raise Http404('El contrato no tiene archivo generado.')

    if contrato.estado == ContratoTrabajador.EstadoContrato.GENERADO:
        contrato.estado = ContratoTrabajador.EstadoContrato.DESCARGADO
        contrato.save(update_fields=['estado', 'actualizado_en'])

    return FileResponse(
        contrato.archivo_generado.open('rb'),
        as_attachment=True,
        filename=contrato.archivo_generado.name.split('/')[-1]
    )
@login_required
def contrato_firmado_download(request, pk):
    contrato = get_object_or_404(ContratoTrabajador, pk=pk)

    if not contrato.archivo_firmado:
        raise Http404('El contrato no tiene archivo firmado asociado.')

    return FileResponse(
        contrato.archivo_firmado.open('rb'),
        as_attachment=True,
        filename=contrato.archivo_firmado.name.split('/')[-1]
    )
@login_required
def resguardos_index(request):
    resguardos = ResguardoTrabajador.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto',
        'plantilla',
    ).prefetch_related(
        'detalles'
    ).all()

    return render(request, 'recursos_humanos/resguardos/index.html', {
        'resguardos': resguardos,
    })


@login_required
def resguardo_create(request):
    if request.method == 'POST':
        form = ResguardoTrabajadorForm(request.POST, request.FILES)
        formset = DetalleResguardoFormSet(request.POST)

        if form.is_valid() and formset.is_valid():
            resguardo = form.save(commit=False)
            resguardo.save()

            formset.instance = resguardo
            formset.save()

            return redirect('/recursos-humanos/resguardos/?embed=1')
    else:
        form = ResguardoTrabajadorForm()
        formset = DetalleResguardoFormSet()

    return render(request, 'recursos_humanos/resguardos/form.html', {
        'form': form,
        'formset': formset,
        'titulo': 'Nuevo resguardo',
        'modo': 'crear',
    })


@login_required
def resguardo_create_trabajador(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related('area', 'puesto'),
        pk=trabajador_id
    )

    if request.method == 'POST':
        form = ResguardoTrabajadorForm(
            request.POST,
            request.FILES,
            trabajador=trabajador
        )
        formset = DetalleResguardoFormSet(request.POST)

        if form.is_valid() and formset.is_valid():
            resguardo = form.save(commit=False)
            resguardo.trabajador = trabajador
            resguardo.save()

            formset.instance = resguardo
            formset.save()

            return redirect(f'/recursos-humanos/expedientes/{trabajador.id}/?embed=1')
    else:
        form = ResguardoTrabajadorForm(trabajador=trabajador)
        formset = DetalleResguardoFormSet()

    return render(request, 'recursos_humanos/resguardos/form.html', {
        'form': form,
        'formset': formset,
        'trabajador': trabajador,
        'titulo': 'Nuevo resguardo',
        'modo': 'crear',
    })


@login_required
def resguardo_update(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related('trabajador'),
        pk=pk
    )

    if request.method == 'POST':
        form = ResguardoTrabajadorForm(
            request.POST,
            request.FILES,
            instance=resguardo,
            trabajador=resguardo.trabajador
        )
        formset = DetalleResguardoFormSet(request.POST, instance=resguardo)

        if form.is_valid() and formset.is_valid():
            resguardo_actualizado = form.save(commit=False)
            resguardo_actualizado.trabajador = resguardo.trabajador
            resguardo_actualizado.save()

            formset.instance = resguardo_actualizado
            formset.save()

            return redirect('/recursos-humanos/resguardos/?embed=1')
    else:
        form = ResguardoTrabajadorForm(
            instance=resguardo,
            trabajador=resguardo.trabajador
        )
        formset = DetalleResguardoFormSet(instance=resguardo)

    return render(request, 'recursos_humanos/resguardos/form.html', {
        'form': form,
        'formset': formset,
        'resguardo': resguardo,
        'trabajador': resguardo.trabajador,
        'titulo': 'Editar resguardo',
        'modo': 'editar',
    })


@login_required
def resguardo_detail(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
            'plantilla',
        ).prefetch_related(
            'detalles'
        ),
        pk=pk
    )

    return render(request, 'recursos_humanos/resguardos/detail.html', {
        'resguardo': resguardo,
    })


@login_required
def resguardo_download_file(request, pk, campo):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    campos_permitidos = {
        'generado': resguardo.documento_generado,
        'firmado': resguardo.documento_firmado,
        'foto1': resguardo.evidencia_fotografica_1,
        'foto2': resguardo.evidencia_fotografica_2,
        'foto3': resguardo.evidencia_fotografica_3,
    }

    archivo = campos_permitidos.get(campo)

    if not archivo:
        raise Http404('Archivo no disponible.')

    return FileResponse(
        archivo.open('rb'),
        as_attachment=True,
        filename=archivo.name.split('/')[-1]
    )

@login_required
def resguardo_generar_documento(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            'trabajador',
            'plantilla'
        ).prefetch_related(
            'detalles'
        ),
        pk=pk
    )

    generar_resguardo_docx(resguardo)

    return redirect(f'/recursos-humanos/resguardos/{resguardo.id}/?embed=1')


@login_required
def resguardo_download_generado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_generado:
        raise Http404('El resguardo no tiene documento generado.')

    return FileResponse(
        resguardo.documento_generado.open('rb'),
        as_attachment=True,
        filename=resguardo.documento_generado.name.split('/')[-1]
    )


@login_required
def resguardo_subir_firmado(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto'
        ).prefetch_related(
            'detalles'
        ),
        pk=pk
    )

    if request.method == 'POST':
        form = ResguardoFirmadoForm(request.POST, request.FILES, instance=resguardo)

        if form.is_valid():
            resguardo = form.save(commit=False)

            if resguardo.estado in [
                ResguardoTrabajador.EstadoResguardo.BORRADOR,
                ResguardoTrabajador.EstadoResguardo.GENERADO,
            ]:
                resguardo.estado = ResguardoTrabajador.EstadoResguardo.ACTIVO

            resguardo.save()

            return redirect(f'/recursos-humanos/resguardos/{resguardo.id}/?embed=1')
    else:
        form = ResguardoFirmadoForm(instance=resguardo)

    return render(request, 'recursos_humanos/resguardos/subir_firmado.html', {
        'form': form,
        'resguardo': resguardo,
        'titulo': 'Subir resguardo firmado',
    })


@login_required
def resguardo_download_firmado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_firmado:
        raise Http404('El resguardo no tiene documento firmado.')

    return FileResponse(
        resguardo.documento_firmado.open('rb'),
        as_attachment=True,
        filename=resguardo.documento_firmado.name.split('/')[-1]
    )

@login_required
def nomina_index(request):
    return render_rh_page(
        request,
        'Nómina',
        'Registro administrativo de nómina, PDF, XML y datos de timbrado.',
        'bi-receipt'
    )


@login_required
def vacaciones_index(request):
    solicitudes = SolicitudVacaciones.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto'
    ).all()

    return render(request, 'recursos_humanos/vacaciones/index.html', {
        'solicitudes': solicitudes,
    })


@login_required
def vacaciones_create(request):
    if request.method == 'POST':
        form = SolicitudVacacionesForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect('/recursos-humanos/vacaciones/?embed=1')
    else:
        form = SolicitudVacacionesForm()

    return render(request, 'recursos_humanos/vacaciones/form.html', {
        'form': form,
        'titulo': 'Nueva solicitud',
        'modo': 'crear',
    })


@login_required
def vacaciones_update(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related('trabajador'),
        pk=pk
    )

    if request.method == 'POST':
        form = SolicitudVacacionesForm(
            request.POST,
            instance=solicitud,
            trabajador=solicitud.trabajador
        )

        if form.is_valid():
            solicitud_actualizada = form.save(commit=False)
            solicitud_actualizada.trabajador = solicitud.trabajador
            solicitud_actualizada.save()

            return redirect('/recursos-humanos/vacaciones/?embed=1')
    else:
        form = SolicitudVacacionesForm(
            instance=solicitud,
            trabajador=solicitud.trabajador
        )

    return render(request, 'recursos_humanos/vacaciones/form.html', {
        'form': form,
        'solicitud': solicitud,
        'trabajador': solicitud.trabajador,
        'titulo': 'Editar solicitud',
        'modo': 'editar',
    })


@login_required
def vacaciones_detail(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto'
        ),
        pk=pk
    )

    return render(request, 'recursos_humanos/vacaciones/detail.html', {
        'solicitud': solicitud,
    })


@login_required
def imss_infonavit_index(request):
    return render_rh_page(
        request,
        'IMSS / INFONAVIT',
        'Datos de seguridad social, crédito INFONAVIT y documentación relacionada.',
        'bi-hospital'
    )


@login_required
def finiquitos_index(request):
    return render_rh_page(
        request,
        'Finiquitos',
        'Registro de baja, finiquito y cierre de expediente laboral.',
        'bi-person-x'
    )


@login_required
def reportes_index(request):
    return render_rh_page(
        request,
        'Reportes RH',
        'Reportes de trabajadores, contratos, vacaciones, resguardos y nómina.',
        'bi-bar-chart'
    )

@login_required
def contrato_subir_firmado(request, pk):
    contrato = get_object_or_404(
        ContratoTrabajador.objects.select_related('trabajador', 'plantilla'),
        pk=pk
    )

    if request.method == 'POST':
        form = ContratoFirmadoForm(request.POST, request.FILES, instance=contrato)

        if form.is_valid():
            contrato = form.save(commit=False)
            contrato.estado = ContratoTrabajador.EstadoContrato.FIRMADO
            contrato.save()

            return redirect('/recursos-humanos/contratos/?embed=1')
    else:
        form = ContratoFirmadoForm(instance=contrato)

    return render(request, 'recursos_humanos/contratos/subir_firmado.html', {
        'form': form,
        'contrato': contrato,
        'titulo': 'Subir contrato firmado',
    })

@login_required
def resguardo_generar_documento(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            'trabajador',
            'plantilla'
        ).prefetch_related('detalles'),
        pk=pk
    )

    generar_resguardo_docx(resguardo)

    return redirect(f'/recursos-humanos/resguardos/{resguardo.id}/?embed=1')


@login_required
def resguardo_download_generado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_generado:
        raise Http404('El resguardo no tiene documento generado.')

    return FileResponse(
        resguardo.documento_generado.open('rb'),
        as_attachment=True,
        filename=resguardo.documento_generado.name.split('/')[-1]
    )
    
@login_required
def constancias_index(request):
    constancias = ConstanciaLaboral.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto',
        'plantilla',
    ).all()

    return render(request, 'recursos_humanos/constancias/index.html', {
        'constancias': constancias,
    })


@login_required
def constancia_create(request):
    if request.method == 'POST':
        form = ConstanciaLaboralForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect('/recursos-humanos/constancias/?embed=1')
    else:
        form = ConstanciaLaboralForm()

    return render(request, 'recursos_humanos/constancias/form.html', {
        'form': form,
        'titulo': 'Nueva constancia laboral',
        'modo': 'crear',
    })


@login_required
def constancia_create_trabajador(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related('area', 'puesto'),
        pk=trabajador_id
    )

    if request.method == 'POST':
        form = ConstanciaLaboralForm(request.POST, trabajador=trabajador)

        if form.is_valid():
            constancia = form.save(commit=False)
            constancia.trabajador = trabajador
            constancia.save()

            return redirect(f'/recursos-humanos/expedientes/{trabajador.id}/?embed=1')
    else:
        form = ConstanciaLaboralForm(trabajador=trabajador)

    return render(request, 'recursos_humanos/constancias/form.html', {
        'form': form,
        'trabajador': trabajador,
        'titulo': 'Nueva constancia laboral',
        'modo': 'crear',
    })


@login_required
def constancia_update(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related('trabajador'),
        pk=pk
    )

    if request.method == 'POST':
        form = ConstanciaLaboralForm(
            request.POST,
            instance=constancia,
            trabajador=constancia.trabajador
        )

        if form.is_valid():
            constancia_actualizada = form.save(commit=False)
            constancia_actualizada.trabajador = constancia.trabajador
            constancia_actualizada.save()

            return redirect('/recursos-humanos/constancias/?embed=1')
    else:
        form = ConstanciaLaboralForm(
            instance=constancia,
            trabajador=constancia.trabajador
        )

    return render(request, 'recursos_humanos/constancias/form.html', {
        'form': form,
        'constancia': constancia,
        'trabajador': constancia.trabajador,
        'titulo': 'Editar constancia laboral',
        'modo': 'editar',
    })


@login_required
def constancia_detail(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
            'plantilla',
        ),
        pk=pk
    )

    return render(request, 'recursos_humanos/constancias/detail.html', {
        'constancia': constancia,
    })


@login_required
def constancia_download_file(request, pk, campo):
    constancia = get_object_or_404(ConstanciaLaboral, pk=pk)

    campos_permitidos = {
        'generado': constancia.documento_generado,
        'firmado': constancia.documento_firmado,
    }

    archivo = campos_permitidos.get(campo)

    if not archivo:
        raise Http404('Archivo no disponible.')

    return FileResponse(
        archivo.open('rb'),
        as_attachment=True,
        filename=archivo.name.split('/')[-1]
    )
    
@login_required
def constancia_generar_documento(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
            'plantilla',
        ),
        pk=pk
    )

    generar_constancia_docx(constancia)

    return redirect(f'/recursos-humanos/constancias/{constancia.id}/?embed=1')


@login_required
def constancia_subir_firmada(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
        ),
        pk=pk
    )

    if request.method == 'POST':
        form = ConstanciaLaboralFirmadaForm(request.POST, request.FILES, instance=constancia)

        if form.is_valid():
            constancia = form.save(commit=False)

            if constancia.estado in [
                ConstanciaLaboral.EstadoConstancia.BORRADOR,
                ConstanciaLaboral.EstadoConstancia.GENERADA,
            ]:
                constancia.estado = ConstanciaLaboral.EstadoConstancia.ENTREGADA

            constancia.save()

            return redirect(f'/recursos-humanos/constancias/{constancia.id}/?embed=1')
    else:
        form = ConstanciaLaboralFirmadaForm(instance=constancia)

    return render(request, 'recursos_humanos/constancias/subir_firmada.html', {
        'form': form,
        'constancia': constancia,
        'titulo': 'Subir constancia firmada',
    })

@login_required
def constancias_index(request):
    constancias = ConstanciaLaboral.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto',
        'plantilla',
    ).all()

    return render(request, 'recursos_humanos/constancias/index.html', {
        'constancias': constancias,
    })


@login_required
def constancia_create(request):
    if request.method == 'POST':
        form = ConstanciaLaboralForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect('/recursos-humanos/constancias/?embed=1')
    else:
        form = ConstanciaLaboralForm()

    return render(request, 'recursos_humanos/constancias/form.html', {
        'form': form,
        'titulo': 'Nueva constancia laboral',
        'modo': 'crear',
    })


@login_required
def constancia_create_trabajador(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related('area', 'puesto'),
        pk=trabajador_id
    )

    if request.method == 'POST':
        form = ConstanciaLaboralForm(request.POST, trabajador=trabajador)

        if form.is_valid():
            constancia = form.save(commit=False)
            constancia.trabajador = trabajador
            constancia.save()

            return redirect(f'/recursos-humanos/expedientes/{trabajador.id}/?embed=1')
    else:
        form = ConstanciaLaboralForm(trabajador=trabajador)

    return render(request, 'recursos_humanos/constancias/form.html', {
        'form': form,
        'trabajador': trabajador,
        'titulo': 'Nueva constancia laboral',
        'modo': 'crear',
    })


@login_required
def constancia_update(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related('trabajador'),
        pk=pk
    )

    if request.method == 'POST':
        form = ConstanciaLaboralForm(
            request.POST,
            instance=constancia,
            trabajador=constancia.trabajador
        )

        if form.is_valid():
            constancia_actualizada = form.save(commit=False)
            constancia_actualizada.trabajador = constancia.trabajador
            constancia_actualizada.save()

            return redirect('/recursos-humanos/constancias/?embed=1')
    else:
        form = ConstanciaLaboralForm(
            instance=constancia,
            trabajador=constancia.trabajador
        )

    return render(request, 'recursos_humanos/constancias/form.html', {
        'form': form,
        'constancia': constancia,
        'trabajador': constancia.trabajador,
        'titulo': 'Editar constancia laboral',
        'modo': 'editar',
    })


@login_required
def constancia_detail(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
            'plantilla',
        ),
        pk=pk
    )

    return render(request, 'recursos_humanos/constancias/detail.html', {
        'constancia': constancia,
    })


@login_required
def constancia_download_file(request, pk, campo):
    constancia = get_object_or_404(ConstanciaLaboral, pk=pk)

    campos_permitidos = {
        'generado': constancia.documento_generado,
        'firmado': constancia.documento_firmado,
    }

    archivo = campos_permitidos.get(campo)

    if not archivo:
        raise Http404('Archivo no disponible.')

    return FileResponse(
        archivo.open('rb'),
        as_attachment=True,
        filename=archivo.name.split('/')[-1]
    )

@login_required
def rh_dashboard(request):
    trabajadores_total = Trabajador.objects.count()
    trabajadores_activos = Trabajador.objects.filter(activo=True).count()

    trabajadores_baja = Trabajador.objects.filter(
        estado_laboral='BAJA'
    ).count()

    trabajadores_prueba = Trabajador.objects.filter(
        estado_laboral='PERIODO_PRUEBA'
    ).count()

    contratos_total = ContratoTrabajador.objects.count()
    contratos_firmados = ContratoTrabajador.objects.filter(
    archivo_firmado__isnull=False
    ).count()

    contratos_pendientes_firma = ContratoTrabajador.objects.filter(
        archivo_generado__isnull=False,
        archivo_firmado__isnull=True
    ).count()

    resguardos_activos = ResguardoTrabajador.objects.filter(
        activo=True
    ).exclude(
        estado='DEVUELTO'
    ).count()

    resguardos_pendientes_firma = ResguardoTrabajador.objects.filter(
        documento_generado__isnull=False,
        documento_firmado__isnull=True
    ).count()

    constancias_total = ConstanciaLaboral.objects.count()
    constancias_pendientes_entrega = ConstanciaLaboral.objects.filter(
        documento_generado__isnull=False,
        documento_firmado__isnull=True
    ).count()

    vacaciones_solicitadas = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA
    ).count()

    vacaciones_autorizadas = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.AUTORIZADA
    ).count()

    vacaciones_sin_firmado = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.AUTORIZADA,
        documento_firmado__isnull=True
    ).count()

    trabajadores_sin_contrato_firmado = Trabajador.objects.filter(
    activo=True
    ).exclude(
        contratos__archivo_firmado__isnull=False
    ).distinct()[:8]

    contratos_pendientes = ContratoTrabajador.objects.select_related(
    'trabajador',
    'plantilla'
    ).filter(
        archivo_generado__isnull=False,
        archivo_firmado__isnull=True
    ).order_by('-creado_en')[:8]

    resguardos_pendientes = ResguardoTrabajador.objects.select_related(
        'trabajador'
    ).filter(
        documento_generado__isnull=False,
        documento_firmado__isnull=True
    ).order_by('-creado_en')[:8]

    constancias_pendientes = ConstanciaLaboral.objects.select_related(
        'trabajador'
    ).filter(
        documento_generado__isnull=False,
        documento_firmado__isnull=True
    ).order_by('-creado_en')[:8]

    vacaciones_pendientes = SolicitudVacaciones.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto'
    ).filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA
    ).order_by('-fecha_solicitud')[:8]

    ultimos_trabajadores = Trabajador.objects.select_related(
        'area',
        'puesto'
    ).order_by('-id')[:6]

    ultimas_constancias = ConstanciaLaboral.objects.select_related(
        'trabajador'
    ).order_by('-creado_en')[:6]

    ultimos_resguardos = ResguardoTrabajador.objects.select_related(
        'trabajador'
    ).order_by('-creado_en')[:6]

    ultimas_vacaciones = SolicitudVacaciones.objects.select_related(
        'trabajador'
    ).order_by('-creado_en')[:6]
    hoy = timezone.localdate()

    total_incapacidades = IncapacidadTrabajador.objects.count()

    incapacidades_registradas = IncapacidadTrabajador.objects.filter(
        estado=IncapacidadTrabajador.Estado.REGISTRADA
    ).count()

    incapacidades_canceladas = IncapacidadTrabajador.objects.filter(
        estado=IncapacidadTrabajador.Estado.CANCELADA
    ).count()

    incapacidades_activas = IncapacidadTrabajador.objects.filter(
        estado=IncapacidadTrabajador.Estado.REGISTRADA,
        fecha_inicio__lte=hoy,
        fecha_fin__gte=hoy
    ).count()

    ultimas_incapacidades = IncapacidadTrabajador.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto'
    ).order_by('-creado_en')[:5]

    return render(request, 'recursos_humanos/dashboard/index.html', {
        'trabajadores_total': trabajadores_total,
        'trabajadores_activos': trabajadores_activos,
        'trabajadores_baja': trabajadores_baja,
        'trabajadores_prueba': trabajadores_prueba,

        'contratos_total': contratos_total,
        'contratos_firmados': contratos_firmados,
        'contratos_pendientes_firma': contratos_pendientes_firma,

        'resguardos_activos': resguardos_activos,
        'resguardos_pendientes_firma': resguardos_pendientes_firma,

        'constancias_total': constancias_total,
        'constancias_pendientes_entrega': constancias_pendientes_entrega,

        'vacaciones_solicitadas': vacaciones_solicitadas,
        'vacaciones_autorizadas': vacaciones_autorizadas,
        'vacaciones_sin_firmado': vacaciones_sin_firmado,

        'trabajadores_sin_contrato_firmado': trabajadores_sin_contrato_firmado,
        'contratos_pendientes': contratos_pendientes,
        'resguardos_pendientes': resguardos_pendientes,
        'constancias_pendientes': constancias_pendientes,
        'vacaciones_pendientes': vacaciones_pendientes,

        'ultimos_trabajadores': ultimos_trabajadores,
        'ultimas_constancias': ultimas_constancias,
        'ultimos_resguardos': ultimos_resguardos,
        'ultimas_vacaciones': ultimas_vacaciones,
        
        'total_incapacidades': total_incapacidades,
        'incapacidades_registradas': incapacidades_registradas,
        'incapacidades_canceladas': incapacidades_canceladas,
        'incapacidades_activas': incapacidades_activas,
        'ultimas_incapacidades': ultimas_incapacidades,
    })

@login_required
@permiso_modulo_required('RRHH', 'ver')
def incapacidades_index(request):
    incapacidades = IncapacidadTrabajador.objects.select_related(
        'trabajador',
        'trabajador__area',
        'trabajador__puesto',
        'registrado_por',
    ).all()

    return render(request, 'recursos_humanos/incapacidades/index.html', {
        'incapacidades': incapacidades,
    })


@login_required
@permiso_modulo_required('RRHH', 'crear')
def incapacidad_create(request):
    if request.method == 'POST':
        form = IncapacidadTrabajadorForm(request.POST, request.FILES)

        if form.is_valid():
            incapacidad = form.save(commit=False)
            incapacidad.registrado_por = request.user
            incapacidad.save()

            return redirect(f'/recursos-humanos/incapacidades/{incapacidad.id}/?embed=1')
    else:
        initial = {}

        trabajador_id = request.GET.get('trabajador')

        if trabajador_id:
            initial['trabajador'] = trabajador_id

        form = IncapacidadTrabajadorForm(initial=initial)

    return render(request, 'recursos_humanos/incapacidades/form.html', {
        'form': form,
        'titulo': 'Registrar incapacidad',
        'modo': 'crear',
    })


@login_required
@permiso_modulo_required('RRHH', 'ver')
def incapacidad_detail(request, pk):
    incapacidad = get_object_or_404(
        IncapacidadTrabajador.objects.select_related(
            'trabajador',
            'trabajador__area',
            'trabajador__puesto',
            'registrado_por',
        ),
        pk=pk
    )

    return render(request, 'recursos_humanos/incapacidades/detail.html', {
        'incapacidad': incapacidad,
    })


@login_required
@permiso_modulo_required('RRHH', 'editar')
def incapacidad_update(request, pk):
    incapacidad = get_object_or_404(IncapacidadTrabajador, pk=pk)

    if request.method == 'POST':
        form = IncapacidadTrabajadorForm(
            request.POST,
            request.FILES,
            instance=incapacidad
        )

        if form.is_valid():
            form.save()
            return redirect(f'/recursos-humanos/incapacidades/{incapacidad.id}/?embed=1')
    else:
        form = IncapacidadTrabajadorForm(instance=incapacidad)

    return render(request, 'recursos_humanos/incapacidades/form.html', {
        'form': form,
        'incapacidad': incapacidad,
        'titulo': 'Editar incapacidad',
        'modo': 'editar',
    })


@login_required
@permiso_modulo_required('RRHH', 'editar')
def incapacidad_cancelar(request, pk):
    incapacidad = get_object_or_404(IncapacidadTrabajador, pk=pk)

    if request.method == 'POST':
        incapacidad.estado = IncapacidadTrabajador.Estado.CANCELADA
        incapacidad.save(update_fields=['estado', 'actualizado_en'])

    return redirect(f'/recursos-humanos/incapacidades/{incapacidad.id}/?embed=1')

@login_required
@permiso_modulo_required('RRHH', 'ver')
def horarios_index(request):
    horarios = HorarioLaboral.objects.prefetch_related(
        'detalles'
    ).all()

    return render(request, 'recursos_humanos/horarios/index.html', {
        'horarios': horarios,
    })


@login_required
@permiso_modulo_required('RRHH', 'crear')
def horario_create(request):
    if request.method == 'POST':
        form = HorarioLaboralForm(request.POST)

        if form.is_valid():
            horario = form.save()

            dias_default = [
                (1, True, '09:00', '19:00'),
                (2, True, '09:00', '19:00'),
                (3, True, '09:00', '19:00'),
                (4, True, '09:00', '19:00'),
                (5, True, '09:00', '19:00'),
                (6, False, None, None),
                (7, False, None, None),
            ]

            for dia, labora, entrada, salida in dias_default:
                DetalleHorarioLaboral.objects.create(
                    horario=horario,
                    dia_semana=dia,
                    labora=labora,
                    hora_entrada=entrada,
                    hora_salida=salida,
                )

            return redirect(f'/recursos-humanos/horarios/{horario.id}/?embed=1')
    else:
        form = HorarioLaboralForm()

    return render(request, 'recursos_humanos/horarios/form.html', {
        'form': form,
        'titulo': 'Crear horario laboral',
        'modo': 'crear',
    })


@login_required
@permiso_modulo_required('RRHH', 'ver')
def horario_detail(request, pk):
    horario = get_object_or_404(
        HorarioLaboral.objects.prefetch_related(
            'detalles',
            'trabajadores'
        ),
        pk=pk
    )

    detalles = horario.detalles.all()

    trabajadores = horario.trabajadores.select_related(
        'area',
        'puesto'
    ).order_by(
        'nombre',
        'apellido_paterno',
        'apellido_materno'
    )

    return render(request, 'recursos_humanos/horarios/detail.html', {
        'horario': horario,
        'detalles': detalles,
        'trabajadores': trabajadores,
    })

@login_required
@permiso_modulo_required('RRHH', 'editar')
def horario_update(request, pk):
    horario = get_object_or_404(HorarioLaboral, pk=pk)

    if request.method == 'POST':
        form = HorarioLaboralForm(request.POST, instance=horario)

        if form.is_valid():
            form.save()
            return redirect(f'/recursos-humanos/horarios/{horario.id}/?embed=1')
    else:
        form = HorarioLaboralForm(instance=horario)

    return render(request, 'recursos_humanos/horarios/form.html', {
        'form': form,
        'horario': horario,
        'titulo': 'Editar horario laboral',
        'modo': 'editar',
    })


@login_required
@permiso_modulo_required('RRHH', 'editar')
def horario_detalle_update(request, pk):
    horario = get_object_or_404(
        HorarioLaboral.objects.prefetch_related('detalles'),
        pk=pk
    )

    detalles = list(horario.detalles.all())

    if request.method == 'POST':
        for detalle in detalles:
            prefix = f'dia_{detalle.dia_semana}'

            detalle.labora = request.POST.get(f'{prefix}_labora') == 'on'

            hora_entrada = request.POST.get(f'{prefix}_entrada')
            hora_salida = request.POST.get(f'{prefix}_salida')

            detalle.hora_entrada = hora_entrada or None
            detalle.hora_salida = hora_salida or None

            detalle.save()

        return redirect(f'/recursos-humanos/horarios/{horario.id}/?embed=1')

    return render(request, 'recursos_humanos/horarios/detalles_form.html', {
        'horario': horario,
        'detalles': detalles,
    })


@login_required
@permiso_modulo_required('RRHH', 'editar')
def horario_toggle_activo(request, pk):
    horario = get_object_or_404(HorarioLaboral, pk=pk)

    if request.method == 'POST':
        horario.activo = not horario.activo
        horario.save(update_fields=['activo', 'actualizado_en'])

    return redirect(f'/recursos-humanos/horarios/{horario.id}/?embed=1')

@login_required
@permiso_modulo_required('RRHH', 'ver')
def asistencias_configuracion(request):
    trabajadores = Trabajador.objects.select_related(
        'empresa',
        'area',
        'puesto',
        'horario_laboral',
        'usuario',
    ).filter(
        activo=True
    ).order_by(
        'nombre',
        'apellido_paterno',
        'apellido_materno'
    )

    filas = []

    total_trabajadores = 0
    listos_asistencia = 0
    pendientes_asistencia = 0
    sin_empresa = 0
    sin_horario = 0
    sin_id_biometrico = 0
    sin_usuario = 0

    for trabajador in trabajadores:
        total_trabajadores += 1

        pendientes = []

        if not trabajador.empresa_id:
            pendientes.append('Sin empresa')
            sin_empresa += 1

        if not trabajador.area_id:
            pendientes.append('Sin área')

        if not trabajador.puesto_id:
            pendientes.append('Sin puesto')

        if not trabajador.horario_laboral_id:
            pendientes.append('Sin horario')
            sin_horario += 1

        if not trabajador.id_biometrico:
            pendientes.append('Sin ID biométrico')
            sin_id_biometrico += 1

        if not trabajador.usuario_id:
            sin_usuario += 1

        listo_para_asistencia = (
            trabajador.horario_laboral_id
            and trabajador.id_biometrico
        )

        if listo_para_asistencia:
            listos_asistencia += 1
        else:
            pendientes_asistencia += 1

        filas.append({
            'trabajador': trabajador,
            'pendientes': pendientes,
            'listo_para_asistencia': listo_para_asistencia,
            'tiene_usuario': bool(trabajador.usuario_id),
        })

    return render(request, 'recursos_humanos/asistencias/configuracion.html', {
        'filas': filas,
        'total_trabajadores': total_trabajadores,
        'listos_asistencia': listos_asistencia,
        'pendientes_asistencia': pendientes_asistencia,
        'sin_empresa': sin_empresa,
        'sin_horario': sin_horario,
        'sin_id_biometrico': sin_id_biometrico,
        'sin_usuario': sin_usuario,
    })