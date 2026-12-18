# apps/reglamento/views.py
import uuid
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_safe

from apps.core.respuestas_archivos import respuesta_archivo_privado
from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh

from .forms import ChecklistInduccionCreateForm, ChecklistInduccionFirmadoForm
from .models import ChecklistInduccion
from .services.checklist_induccion_docx_service import generar_checklist_induccion_docx
from .services.checklist_induccion_service import crear_checklist_induccion

from django.http import Http404


from .forms import ReglamentoInternoForm
from .models import ReglamentoInterno


def _puede_registrar_trabajador(usuario):
    return usuario_tiene_permiso(usuario, 'RRHH', 'crear')


@transaction.atomic
def guardar_documento_generado_checklist(checklist, usuario):
    nombre_archivo, contenido_docx = generar_checklist_induccion_docx(checklist)

    checklist.documento_generado.save(
        nombre_archivo,
        ContentFile(contenido_docx),
        save=False
    )

    checklist.estado = ChecklistInduccion.EstadoChecklist.LISTO_PARA_FIRMA
    checklist.fecha_generacion_documento = timezone.now()
    checklist.save(update_fields=[
        'documento_generado',
        'estado',
        'fecha_generacion_documento',
        'actualizado_en',
    ])
    registrar_evento_rrhh(
        accion="CHECKLIST_INDUCCION_DOCUMENTO_GENERADO",
        descripcion="Se generó el documento de un checklist de inducción.",
        entidad_tipo="ChecklistInduccion", entidad_id=checklist.pk,
        entidad_etiqueta=f"Checklist {checklist.pk}", actor=usuario,
        despues={"estado": checklist.estado},
        referencias={"checklist_id": checklist.pk,
                     "trabajador_id": checklist.trabajador_id},
        metadatos={"tipo_documento": "CHECKLIST_INDUCCION",
                   "estado_documento": checklist.estado}, modulo="REGLAMENTO",
        clave_deduplicacion=f"reglamento:checklist:{checklist.pk}:documento",
    )

    return checklist.documento_generado


@login_required
@permiso_modulo_required('REGLAMENTO', 'ver')
def checklist_induccion_index(request):
    form = ChecklistInduccionCreateForm()

    checklists = ChecklistInduccion.objects.select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__area',
        'trabajador__puesto',
        'registrado_por',
        'documento_expediente',
    ).prefetch_related(
        'detalles'
    ).filter(
        activo=True
    ).order_by(
        '-fecha_induccion',
        '-id'
    )

    return render(request, 'reglamento/checklist_induccion/index.html', {
        'form': form,
        'checklists': checklists,
        'puede_crear_checklist': request.user.is_superuser or (
            hasattr(request.user, 'perfil_sistema')
            and request.user.perfil_sistema.tiene_permiso('REGLAMENTO', 'crear')
        ),
        'puede_registrar_trabajador': _puede_registrar_trabajador(request.user),
    })


@login_required
@permiso_modulo_required('REGLAMENTO', 'crear')
def checklist_induccion_create(request):
    if request.method != 'POST':
        return redirect('/reglamento/checklist-induccion/?embed=1')

    form = ChecklistInduccionCreateForm(request.POST)

    if form.is_valid():
        checklist = crear_checklist_induccion(
            nombre_persona=form.cleaned_data['nombre_persona'],
            empresa_texto=form.empresa_institucional.nombre_comercial,
            area_texto=form.cleaned_data['area'].nombre,
            puesto_texto=form.cleaned_data['puesto'].nombre,
            fecha_induccion=form.cleaned_data['fecha_induccion'],
            usuario=request.user,
            observaciones=form.cleaned_data.get('observaciones', '')
        )

        messages.success(
            request,
            'Checklist de inducción creado correctamente. Marca todos los puntos para generar el documento Word de firma física.'
        )

        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    messages.error(request, 'Revisa los datos del formulario para crear el checklist.')

    checklists = ChecklistInduccion.objects.select_related(
        'trabajador',
        'trabajador__empresa',
        'trabajador__area',
        'trabajador__puesto',
        'registrado_por',
        'documento_expediente',
    ).prefetch_related(
        'detalles'
    ).filter(
        activo=True
    ).order_by(
        '-fecha_induccion',
        '-id'
    )

    return render(request, 'reglamento/checklist_induccion/index.html', {
        'form': form,
        'checklists': checklists,
        'puede_crear_checklist': True,
        'puede_registrar_trabajador': _puede_registrar_trabajador(request.user),
    })

@login_required
@permiso_modulo_required('REGLAMENTO', 'ver')
def checklist_induccion_detail(request, pk):
    checklist = get_object_or_404(
        ChecklistInduccion.objects.select_related(
            'trabajador',
            'trabajador__empresa',
            'trabajador__area',
            'trabajador__puesto',
            'registrado_por',
            'documento_expediente',
        ).prefetch_related(
            'detalles'
        ),
        pk=pk,
        activo=True
    )

    detalles = checklist.detalles.all().order_by('orden', 'id')
    firmado_form = ChecklistInduccionFirmadoForm(instance=checklist)

    return render(request, 'reglamento/checklist_induccion/detail.html', {
        'checklist': checklist,
        'detalles': detalles,
        'firmado_form': firmado_form,
        'puede_editar_checklist': usuario_tiene_permiso(
            request.user,
            'REGLAMENTO',
            'editar',
        ),
        'puede_registrar_trabajador': _puede_registrar_trabajador(request.user),
        'puede_ver_trabajador': usuario_tiene_permiso(
            request.user,
            'RRHH',
            'ver',
        ),
    })


@login_required
@permiso_modulo_required('REGLAMENTO', 'editar')
def checklist_induccion_actualizar(request, pk):
    checklist = get_object_or_404(
        ChecklistInduccion.objects.prefetch_related('detalles'),
        pk=pk,
        activo=True
    )

    if checklist.estado != ChecklistInduccion.EstadoChecklist.EN_PROCESO:
        messages.error(request, 'Solo se pueden modificar los puntos de un checklist en proceso.')
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    if request.method != 'POST':
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    detalles_marcados = set(request.POST.getlist('detalles'))

    modificados = []
    with transaction.atomic():
        for detalle in checklist.detalles.all():
            nuevo = str(detalle.id) in detalles_marcados
            if detalle.marcado != nuevo:
                detalle.marcado = nuevo
                detalle.save(update_fields=['marcado', 'marcado_en'])
                modificados.append(detalle.pk)
        if modificados:
            registrar_evento_rrhh(
                accion="CHECKLIST_INDUCCION_ACTUALIZADO",
                descripcion="Se actualizó el avance de un checklist de inducción.",
                entidad_tipo="ChecklistInduccion", entidad_id=checklist.pk,
                entidad_etiqueta=f"Checklist {checklist.pk}", actor=request.user,
                referencias={"checklist_id": checklist.pk,
                             "trabajador_id": checklist.trabajador_id},
                metadatos={"campos_modificados": ["detalles_marcados"]},
                modulo="REGLAMENTO",
            )

    if checklist.esta_completo:
        messages.success(
            request,
            'Checklist completo. Ya puedes generar el documento Word para firma física.'
        )
    else:
        faltantes = checklist.total_items - checklist.total_marcados

        messages.warning(
            request,
            f'Avance guardado. Faltan {faltantes} puntos por marcar.'
        )

    return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')


@login_required
@permiso_modulo_required('REGLAMENTO', 'editar')
def checklist_induccion_generar_documento(request, pk):
    checklist = get_object_or_404(
        ChecklistInduccion.objects.select_related(
            'trabajador',
            'trabajador__empresa',
            'trabajador__area',
            'trabajador__puesto',
        ).prefetch_related(
            'detalles'
        ),
        pk=pk,
        activo=True
    )

    if request.method != 'POST':
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    if checklist.estado != ChecklistInduccion.EstadoChecklist.EN_PROCESO:
        messages.error(request, 'Solo se puede generar el documento de un checklist en proceso.')
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    if not checklist.puede_generar_documento:
        messages.error(
            request,
            'No puedes generar el documento hasta marcar todos los puntos del checklist.'
        )
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    guardar_documento_generado_checklist(checklist, request.user)

    messages.success(
        request,
        'Documento Word generado correctamente. Descárgalo, imprímelo y solicita la firma física.'
    )

    return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')


@login_required
@permiso_modulo_required('REGLAMENTO', 'ver')
@require_safe
def checklist_induccion_descargar_documento(request, pk):
    checklist = get_object_or_404(
        ChecklistInduccion,
        pk=pk,
        activo=True
    )

    if not checklist.documento_generado:
        messages.error(request, 'Este checklist todavía no tiene documento generado.')
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    nombre_archivo = Path(checklist.documento_generado.name).name
    return respuesta_archivo_privado(
        checklist.documento_generado.open('rb'),
        nombre=nombre_archivo,
        content_type=(
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        ),
    )


@login_required
@permiso_modulo_required('REGLAMENTO', 'editar')
def checklist_induccion_subir_firmado(request, pk):
    checklist = get_object_or_404(
        ChecklistInduccion,
        pk=pk,
        activo=True
    )

    if checklist.esta_firmado:
        messages.error(request, 'Este checklist ya tiene documento firmado registrado.')
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    if not checklist.puede_subir_firmado:
        messages.error(
            request,
            'Primero debes generar el documento Word para firma física antes de subir el firmado.'
        )
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    if request.method != 'POST':
        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    form = ChecklistInduccionFirmadoForm(
        request.POST,
        request.FILES,
        instance=checklist
    )

    if not form.is_valid():
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)

        return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

    archivo = form.cleaned_data['documento_firmado']
    extension = Path(archivo.name).suffix.lower() or '.pdf'

    nombre_base = slugify(
        f'checklist-induccion-firmado-{checklist.nombre_mostrado}-{checklist.id}'
    )

    nombre_archivo = f'{nombre_base or "checklist-induccion-firmado"}-{uuid.uuid4().hex}{extension}'
    archivo_contenido = archivo.read()

    with transaction.atomic():
        estado_anterior = checklist.estado
        checklist.documento_firmado.save(
            nombre_archivo, ContentFile(archivo_contenido), save=False
        )
        checklist.estado = ChecklistInduccion.EstadoChecklist.FIRMADO_FISICO
        checklist.fecha_subida_firmado = timezone.now()
        checklist.save(update_fields=[
            'documento_firmado', 'estado', 'fecha_subida_firmado', 'actualizado_en',
        ])
        registrar_evento_rrhh(
            accion="CHECKLIST_INDUCCION_FIRMADO",
            descripcion="Se registró el documento firmado de un checklist de inducción.",
            entidad_tipo="ChecklistInduccion", entidad_id=checklist.pk,
            entidad_etiqueta=f"Checklist {checklist.pk}", actor=request.user,
            antes={"estado": estado_anterior}, despues={"estado": checklist.estado},
            referencias={"checklist_id": checklist.pk,
                         "trabajador_id": checklist.trabajador_id},
            metadatos={"tipo_documento": "CHECKLIST_INDUCCION",
                       "estado_documento": checklist.estado}, modulo="REGLAMENTO",
            clave_deduplicacion=f"reglamento:checklist:{checklist.pk}:firmado",
        )

    messages.success(
        request,
        'Documento firmado subido correctamente y guardado en el módulo Reglamento.'
    )

    return redirect(f'/reglamento/checklist-induccion/{checklist.id}/?embed=1')

@login_required
@permiso_modulo_required('REGLAMENTO', 'ver')
def reglamento_interno_index(request):
    if request.method == 'POST':
        # Both ver (this view) and crear (the original create view) are required.
        return reglamento_interno_create(request, desde_modal=True)
    return _render_reglamento_interno_index(request)


def _render_reglamento_interno_index(request, form=None, abrir_importacion=False):
    reglamentos = ReglamentoInterno.objects.filter(
        activo=True
    ).order_by(
        '-fecha_vigencia',
        '-id'
    )

    reglamento_vigente = reglamentos.filter(
        estado=ReglamentoInterno.EstadoReglamento.VIGENTE
    ).first()

    return render(request, 'reglamento/reglamento_interno/index.html', {
        'reglamentos': reglamentos,
        'reglamento_vigente': reglamento_vigente,
        'puede_importar': usuario_tiene_permiso(request.user, 'REGLAMENTO', 'crear'),
        'form': form if form is not None else ReglamentoInternoForm(),
        'abrir_importacion': abrir_importacion,
    }, status=422 if abrir_importacion else 200)


@login_required
@permiso_modulo_required('REGLAMENTO', 'crear')
def reglamento_interno_create(request, desde_modal=False):
    if request.method == 'POST':
        form = ReglamentoInternoForm(request.POST, request.FILES)

        if form.is_valid():
            with transaction.atomic():
                reglamento = form.save(commit=False)
                reglamento.publicado_por = request.user
                reglamento.save()
                registrar_evento_rrhh(
                    accion="REGLAMENTO_PUBLICADO",
                    descripcion="Se publicó un reglamento interno.",
                    entidad_tipo="ReglamentoInterno", entidad_id=reglamento.pk,
                    entidad_etiqueta=f"Reglamento {reglamento.pk}", actor=request.user,
                    despues={"estado": reglamento.estado},
                    referencias={"reglamento_id": reglamento.pk},
                    metadatos={"tipo_documento": "REGLAMENTO_INTERNO",
                               "estado_documento": reglamento.estado},
                    modulo="REGLAMENTO",
                    clave_deduplicacion=f"reglamento:interno:{reglamento.pk}:publicado",
                )

            messages.success(
                request,
                'Reglamento interno importado correctamente.'
            )

            if desde_modal:
                return redirect('/reglamento/reglamento-interno/?embed=1')
            return redirect(
                f'/reglamento/reglamento-interno/{reglamento.id}/?embed=1'
            )
        if desde_modal:
            return _render_reglamento_interno_index(request, form=form, abrir_importacion=True)
    else:
        form = ReglamentoInternoForm()

    return render(request, 'reglamento/reglamento_interno/form.html', {
        'form': form,
        'titulo': 'Importar reglamento interno',
        'modo': 'crear',
    })


@login_required
@permiso_modulo_required('REGLAMENTO', 'ver')
def reglamento_interno_detail(request, pk):
    reglamento = get_object_or_404(
        ReglamentoInterno,
        pk=pk,
        activo=True
    )

    return render(request, 'reglamento/reglamento_interno/detail.html', {
        'reglamento': reglamento,
    })


@login_required
@permiso_modulo_required('REGLAMENTO', 'ver')
@require_safe
def reglamento_interno_archivo(request, pk):
    reglamento = get_object_or_404(
        ReglamentoInterno,
        pk=pk,
        activo=True
    )

    if not reglamento.archivo:
        raise Http404('El reglamento no tiene archivo.')

    try:
        archivo = reglamento.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('No se encontró el archivo del reglamento.')

    if reglamento.es_pdf:
        return respuesta_archivo_privado(
            archivo,
            nombre=reglamento.archivo.name,
            content_type='application/pdf',
            inline=True,
        )

    return respuesta_archivo_privado(
        archivo,
        nombre=reglamento.archivo.name,
    )


@login_required
@permiso_modulo_required('REGLAMENTO', 'ver')
@require_safe
def reglamento_interno_vigente_archivo(request):
    reglamento = ReglamentoInterno.objects.filter(
        activo=True,
        estado=ReglamentoInterno.EstadoReglamento.VIGENTE
    ).order_by(
        '-fecha_vigencia',
        '-id'
    ).first()

    if not reglamento:
        raise Http404('No hay reglamento interno vigente.')

    if not reglamento.archivo:
        raise Http404('El reglamento vigente no tiene archivo.')

    try:
        archivo = reglamento.archivo.open('rb')
    except FileNotFoundError:
        raise Http404('No se encontró el archivo del reglamento.')

    if reglamento.es_pdf:
        return respuesta_archivo_privado(
            archivo,
            nombre=reglamento.archivo.name,
            content_type='application/pdf',
            inline=True,
        )

    return respuesta_archivo_privado(
        archivo,
        nombre=reglamento.archivo.name,
    )
