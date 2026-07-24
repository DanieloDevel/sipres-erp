# apps/recursos_humanos/views.py
from datetime import date, datetime, time, timedelta
from io import BytesIO
from django.http import JsonResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import FieldError, ValidationError
from django.db import transaction
from django.db.models import Q, F
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from apps.direccion.models import Empresa
from apps.sistema.decorators import (
    permiso_modulo_required,
    permiso_cualquier_modulo_required,
)

from .forms import (
    ConstanciaLaboralFirmadaForm,
    ConstanciaLaboralForm,
    ContratoFirmadoForm,
    ContratoTrabajadorForm,
    DetalleHorarioLaboralForm,
    DetalleResguardoFormSet,
    DiaNoLaborableForm,
    DocumentoTrabajadorForm,
    HorarioLaboralForm,
    ImportacionAsistenciaForm,
    IncapacidadTrabajadorForm,
    PlantillaDocumentoForm,
    ResguardoFirmadoForm,
    ResguardoTrabajadorForm,
    SolicitudVacacionesForm,
    TrabajadorForm,
    BajaTrabajadorForm,
    DocumentoExpedienteTipoForm,
    ActaAdministrativaFirmadaForm,
    ActaAdministrativaForm,
    MemorandumForm,
    MemorandumFirmadoForm,
    CartaRecomendacionForm,
    CartaRecomendacionFirmadaForm,
    RenunciaVoluntariaFirmadaForm,
)
from .models import (
    Area,
    AsistenciaDiaria,
    ConstanciaLaboral,
    ContratoTrabajador,
    DetalleHorarioLaboral,
    DiaNoLaborable,
    DocumentoTrabajador,
    HorarioLaboral,
    ImportacionAsistencia,
    IncapacidadTrabajador,
    PlantillaDocumento,
    ResguardoTrabajador,
    SolicitudVacaciones,
    Trabajador,
    BajaTrabajador,
    ActaAdministrativa,
    Memorandum,
    CartaRecomendacion,
    IntencionRenuncia,
    RenunciaVoluntaria,
)
from .services.constancias_service import generar_constancia_docx
from .services.contratos_service import generar_contrato_docx
from .services.resguardos_service import generar_resguardo_docx
from .services.asistencia_automaticos_service import (
    aplicar_estados_automaticos_a_importacion,
)
from .services.vacaciones_service import (
    preparar_solicitud_vacaciones,
    aprobar_solicitud_vacaciones,
    rechazar_solicitud_vacaciones,
    cancelar_solicitud_vacaciones,
)
from .services.vacaciones_documentos_service import generar_documento_vacaciones_docx
from .services.bajas_service import (
    confirmar_baja_trabajador,
    cancelar_baja_trabajador,
    obtener_resguardos_pendientes_devolucion,
)

from .services.expedientes_service import (
    DOCUMENTOS_REPORTE_EXPEDIENTE,
    construir_reporte_documentos_faltantes,
    obtener_nombre_documento_por_clave,
)
from .services.expedientes_service import obtener_estado_expediente_completo
from .constants import obtener_documentos_expediente
from .services.vacaciones_service import obtener_resumen_vacaciones_trabajador
from django.db.models import Case, When, Value, IntegerField

from .services.contratos_flujo_service import preparar_contrato_flujo
from .services.actas_service import generar_acta_administrativa_docx
from .services.memorandums_service import generar_memorandum_docx
from .services.cartas_recomendacion_service import generar_carta_recomendacion_docx


@login_required
def renuncias_notificaciones(request):
    total_pendientes = IntencionRenuncia.objects.filter(
        activo=True, estado=IntencionRenuncia.EstadoIntencion.PENDIENTE
    ).count()

    ultimas_intenciones = (
        IntencionRenuncia.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
        )
        .filter(activo=True, estado=IntencionRenuncia.EstadoIntencion.PENDIENTE)
        .order_by("-fecha_ingreso", "-id")[:5]
    )

    notificaciones = []

    for intencion in ultimas_intenciones:
        notificaciones.append(
            {
                "id": intencion.id,
                "trabajador": intencion.trabajador.nombre_completo,
                "empresa": (
                    str(intencion.trabajador.empresa)
                    if intencion.trabajador.empresa
                    else "Sin empresa"
                ),
                "area": (
                    str(intencion.trabajador.area)
                    if intencion.trabajador.area
                    else "Sin área"
                ),
                "puesto": (
                    str(intencion.trabajador.puesto)
                    if intencion.trabajador.puesto
                    else "Sin puesto"
                ),
                "fecha": intencion.fecha_ingreso.strftime("%d/%m/%Y %H:%M"),
                "mensaje": f"{intencion.trabajador.nombre_completo} ingresó al apartado de renuncia voluntaria.",
            }
        )

    return JsonResponse(
        {
            "total_pendientes": total_pendientes,
            "hay_pendientes": total_pendientes > 0,
            "notificaciones": notificaciones,
            "url_renuncias": "/recursos-humanos/renuncias/?embed=1",
        }
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def renuncia_download_generada(request, pk):
    renuncia = get_object_or_404(RenunciaVoluntaria, pk=pk, activo=True)

    if not renuncia.documento_generado:
        raise Http404("La renuncia no tiene documento generado.")

    return FileResponse(
        renuncia.documento_generado.open("rb"),
        as_attachment=True,
        filename=renuncia.documento_generado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def renuncia_download_firmada(request, pk):
    renuncia = get_object_or_404(RenunciaVoluntaria, pk=pk, activo=True)

    if not renuncia.documento_firmado:
        raise Http404("La renuncia no tiene documento firmado.")

    return FileResponse(
        renuncia.documento_firmado.open("rb"),
        as_attachment=True,
        filename=renuncia.documento_firmado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "editar"),
    ]
)
def renuncia_subir_firmada(request, pk):
    renuncia = get_object_or_404(
        RenunciaVoluntaria.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
        ),
        pk=pk,
        activo=True,
    )

    if request.method == "POST":
        form = RenunciaVoluntariaFirmadaForm(
            request.POST, request.FILES, instance=renuncia
        )

        if form.is_valid():
            renuncia = form.save(commit=False)
            renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.FIRMADA
            renuncia.save()

            messages.success(request, "Renuncia firmada guardada correctamente.")
            return redirect(f"/recursos-humanos/renuncias/?embed=1")
    else:
        form = RenunciaVoluntariaFirmadaForm(instance=renuncia)

    return render(
        request,
        "recursos_humanos/renuncias/subir_firmada.html",
        {
            "form": form,
            "renuncia": renuncia,
            "titulo": "Subir renuncia firmada",
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def renuncias_index(request):
    intenciones = (
        IntencionRenuncia.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
            "usuario",
            "atendido_por",
        )
        .filter(activo=True)
        .order_by("-fecha_ingreso", "-id")
    )

    renuncias = (
        RenunciaVoluntaria.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
            "intencion_renuncia",
            "registrado_por",
        )
        .filter(activo=True)
        .order_by("-fecha_renuncia", "-id")
    )

    return render(
        request,
        "recursos_humanos/renuncias/index.html",
        {
            "intenciones": intenciones,
            "renuncias": renuncias,
        },
    )


def render_rh_page(request, title, subtitle, icon):
    return render(
        request,
        "recursos_humanos/base_rh_page.html",
        {
            "title": title,
            "subtitle": subtitle,
            "icon": icon,
        },
    )


@login_required
def trabajadores_index(request):
    trabajadores = Trabajador.objects.select_related("area", "puesto").all()

    return render(
        request,
        "recursos_humanos/trabajadores/index.html",
        {
            "trabajadores": trabajadores,
        },
    )


@login_required
def trabajador_create(request):
    if request.method == "POST":
        form = TrabajadorForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect("/recursos-humanos/trabajadores/?embed=1")
    else:
        form = TrabajadorForm()

    return render(
        request,
        "recursos_humanos/trabajadores/form.html",
        {
            "form": form,
            "modo": "crear",
            "titulo": "Nuevo trabajador",
        },
    )


@login_required
def trabajador_update(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)

    if request.method == "POST":
        form = TrabajadorForm(request.POST, instance=trabajador)

        if form.is_valid():
            form.save()
            return redirect("/recursos-humanos/trabajadores/?embed=1")
    else:
        form = TrabajadorForm(instance=trabajador)

    return render(
        request,
        "recursos_humanos/trabajadores/form.html",
        {
            "form": form,
            "trabajador": trabajador,
            "modo": "editar",
            "titulo": "Editar trabajador",
        },
    )


@login_required
def trabajador_detail(request, pk):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related(
            "empresa",
            "area",
            "puesto",
            "horario_laboral",
        ).prefetch_related(
            "horario_laboral__detalles",
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/trabajadores/detail.html",
        {
            "trabajador": trabajador,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def expediente_documento_tipo_upload(request, trabajador_id, tipo_documento):
    trabajador = get_object_or_404(Trabajador, pk=trabajador_id)

    documentos_validos = [
        documento["clave"] for documento in obtener_documentos_expediente()
    ]

    if tipo_documento not in documentos_validos:
        messages.error(request, "Tipo de documento no válido.")
        return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")

    if request.method != "POST":
        messages.error(
            request,
            "El documento solo se puede subir desde el formulario correspondiente.",
        )
        return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")

    form = DocumentoExpedienteTipoForm(
        request.POST, request.FILES, tipo_documento=tipo_documento
    )

    if form.is_valid():
        documento = form.save(commit=False)
        documento.trabajador = trabajador
        documento.tipo_documento = tipo_documento

        if not documento.nombre:
            documento.nombre = obtener_nombre_documento_por_clave(tipo_documento)

        documento.activo = True

        # Para documentos base del expediente, solo debe quedar uno activo por tipo.
        # Si se reemplaza, el anterior queda histórico/inactivo.
        if tipo_documento != DocumentoTrabajador.TipoDocumento.OTRO:
            DocumentoTrabajador.objects.filter(
                trabajador=trabajador, tipo_documento=tipo_documento, activo=True
            ).update(activo=False)

        documento.save()

        messages.success(
            request,
            f'Documento "{obtener_nombre_documento_por_clave(tipo_documento)}" guardado correctamente.',
        )
    else:
        messages.error(
            request,
            "No se pudo guardar el documento. Revisa el archivo y los datos capturados.",
        )

    return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")


@login_required
def expedientes_index(request):
    trabajadores = (
        Trabajador.objects.select_related(
            "empresa", "horario_laboral", "area", "puesto"
        )
        .prefetch_related(
            "documentos",
            "contratos",
            "resguardos",
        )
        .all()
    )

    return render(
        request,
        "recursos_humanos/expedientes/index.html",
        {
            "trabajadores": trabajadores,
            "empresas": Empresa.objects.filter(activa=True).order_by(
                "nombre_comercial"
            ),
            "areas": Area.objects.filter(activa=True).order_by("nombre"),
            "documentos_reporte": DOCUMENTOS_REPORTE_EXPEDIENTE,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def expedientes_documentos_faltantes_exportar(request):
    documentos_seleccionados = request.GET.getlist("documentos")
    modo_filtro = request.GET.get("modo_filtro", "cualquiera").strip()
    estado_laboral = request.GET.get("estado_laboral", "ACTIVO").strip()
    empresa_id = request.GET.get("empresa", "").strip()
    area_id = request.GET.get("area", "").strip()
    busqueda = request.GET.get("q", "").strip()

    if modo_filtro not in ["cualquiera", "todos"]:
        modo_filtro = "cualquiera"

    trabajadores = (
        Trabajador.objects.select_related(
            "empresa",
            "area",
            "puesto",
        )
        .prefetch_related("documentos")
        .order_by("nombre", "apellido_paterno", "apellido_materno")
    )

    if estado_laboral == "ACTIVO":
        trabajadores = trabajadores.filter(activo=True)
    elif estado_laboral == "BAJA":
        trabajadores = trabajadores.filter(estado_laboral=Trabajador.EstadoLaboral.BAJA)
    elif estado_laboral == "TODOS":
        pass
    else:
        trabajadores = trabajadores.filter(activo=True)

    if empresa_id:
        trabajadores = trabajadores.filter(empresa_id=empresa_id)

    if area_id:
        trabajadores = trabajadores.filter(area_id=area_id)

    if busqueda:
        trabajadores = trabajadores.filter(
            Q(nombre__icontains=busqueda)
            | Q(apellido_paterno__icontains=busqueda)
            | Q(apellido_materno__icontains=busqueda)
            | Q(curp__icontains=busqueda)
            | Q(rfc__icontains=busqueda)
        )

    reporte = construir_reporte_documentos_faltantes(
        trabajadores=trabajadores,
        documentos_seleccionados=documentos_seleccionados,
        modo_filtro=modo_filtro,
    )

    wb = Workbook()

    ws_resumen = wb.active
    ws_resumen.title = "Resumen"

    ws_detalle = wb.create_sheet("Documentos faltantes")

    azul = "071F73"
    azul_suave = "EAF2FF"
    gris_suave = "F2F4F7"
    gris_texto = "667085"
    blanco = "FFFFFF"
    rojo = "FEE4E2"
    verde = "D1FADF"
    amarillo = "FEF0C7"

    thin = Side(style="thin", color="D0D5DD")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    header_fill = PatternFill("solid", fgColor=azul)
    header_font = Font(color=blanco, bold=True)
    title_font = Font(color=azul, bold=True, size=16)
    subtitle_font = Font(color=gris_texto, size=11)

    # =========================
    # HOJA RESUMEN
    # =========================
    ws_resumen["A1"] = "Reporte de documentos faltantes"
    ws_resumen["A1"].font = title_font

    ws_resumen["A2"] = "Sistema de Planeación de Recursos Empresariales"
    ws_resumen["A2"].font = subtitle_font

    documentos_texto = ", ".join(
        obtener_nombre_documento_por_clave(clave)
        for clave in reporte["documentos_requeridos"]
    )

    filtros = [
        ("Generado por", request.user.get_full_name() or request.user.username),
        ("Fecha de generación", timezone.localtime().strftime("%d/%m/%Y %H:%M")),
        ("Estado laboral", estado_laboral),
        ("Empresa", empresa_id or "Todas"),
        ("Área", area_id or "Todas"),
        ("Búsqueda", busqueda or "Sin búsqueda"),
        (
            "Modo filtro",
            "Falta cualquiera" if modo_filtro == "cualquiera" else "Faltan todos",
        ),
        ("Documentos revisados", documentos_texto),
    ]

    fila = 4

    for etiqueta, valor in filtros:
        ws_resumen[f"A{fila}"] = etiqueta
        ws_resumen[f"B{fila}"] = valor
        ws_resumen[f"A{fila}"].font = Font(bold=True, color=azul)
        ws_resumen[f"A{fila}"].border = border
        ws_resumen[f"B{fila}"].border = border
        fila += 1

    fila += 1

    resumen = [
        ("Trabajadores en reporte", reporte["total_trabajadores"]),
        ("Expedientes completos", reporte["total_completos"]),
        ("Expedientes incompletos", reporte["total_incompletos"]),
    ]

    ws_resumen[f"A{fila}"] = "Indicador"
    ws_resumen[f"B{fila}"] = "Total"

    for cell in ws_resumen[fila]:
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center")

    fila += 1

    for indicador, total in resumen:
        ws_resumen[f"A{fila}"] = indicador
        ws_resumen[f"B{fila}"] = total
        ws_resumen[f"A{fila}"].border = border
        ws_resumen[f"B{fila}"].border = border
        fila += 1

    ws_resumen.column_dimensions["A"].width = 34
    ws_resumen.column_dimensions["B"].width = 70

    # =========================
    # HOJA DETALLE
    # =========================
    headers = [
        "Trabajador",
        "CURP",
        "RFC",
        "Empresa",
        "Área",
        "Puesto",
        "Estado laboral",
        "Documentos cargados",
        "Documentos faltantes",
        "Estado expediente",
    ]

    for clave in reporte["documentos_requeridos"]:
        headers.append(obtener_nombre_documento_por_clave(clave))

    ws_detalle.append(headers)

    for col in range(1, len(headers) + 1):
        cell = ws_detalle.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for fila_reporte in reporte["filas"]:
        trabajador = fila_reporte["trabajador"]

        documentos_cargados = (
            ", ".join(fila_reporte["documentos_presentes"]) or "Ninguno"
        )
        documentos_faltantes = (
            ", ".join(fila_reporte["documentos_faltantes"]) or "Ninguno"
        )

        row = [
            trabajador.nombre_completo,
            trabajador.curp,
            trabajador.rfc,
            trabajador.empresa.nombre_comercial if trabajador.empresa else "",
            trabajador.area.nombre if trabajador.area else "",
            trabajador.puesto.nombre if trabajador.puesto else "",
            trabajador.get_estado_laboral_display(),
            documentos_cargados,
            documentos_faltantes,
            "Completo" if fila_reporte["expediente_completo"] else "Incompleto",
        ]

        for clave in reporte["documentos_requeridos"]:
            estado_doc = fila_reporte["estado_por_documento"].get(clave)
            row.append(estado_doc["estado"] if estado_doc else "No revisado")

        ws_detalle.append(row)

        fila_actual = ws_detalle.max_row

        for col in range(1, len(headers) + 1):
            cell = ws_detalle.cell(row=fila_actual, column=col)
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True)

            if cell.value == "Faltante" or cell.value == "Incompleto":
                cell.fill = PatternFill("solid", fgColor=rojo)

            elif cell.value == "Cargado" or cell.value == "Completo":
                cell.fill = PatternFill("solid", fgColor=verde)

    ws_detalle.freeze_panes = "A2"
    ws_detalle.auto_filter.ref = ws_detalle.dimensions

    widths = {
        "A": 34,
        "B": 24,
        "C": 20,
        "D": 28,
        "E": 24,
        "F": 26,
        "G": 18,
        "H": 48,
        "I": 48,
        "J": 20,
    }

    for col, width in widths.items():
        ws_detalle.column_dimensions[col].width = width

    for index in range(11, len(headers) + 1):
        column_letter = get_column_letter(index)
        ws_detalle.column_dimensions[column_letter].width = 24

    for ws in [ws_resumen, ws_detalle]:
        for row in ws.iter_rows():
            for cell in row:
                cell.alignment = Alignment(
                    vertical=cell.alignment.vertical or "center",
                    horizontal=cell.alignment.horizontal or "left",
                    wrap_text=cell.alignment.wrap_text,
                )

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f'documentos_faltantes_{timezone.localdate().strftime("%Y-%m-%d")}.xlsx'

    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    return response


@login_required
@permiso_modulo_required("RRHH", "ver")
def expediente_documentos_manage(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related(
            "empresa",
            "area",
            "puesto",
            "horario_laboral",
        ).prefetch_related(
            "documentos",
        ),
        pk=trabajador_id,
    )

    estado_expediente = obtener_estado_expediente_completo(trabajador)

    return render(
        request,
        "recursos_humanos/expedientes/documentos_manage.html",
        {
            "trabajador": trabajador,
            "estado_expediente": estado_expediente,
        },
    )


@login_required
def expediente_detail(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related("area", "puesto").prefetch_related(
            "documentos",
            "contratos",
            "contratos__plantilla",
            "incapacidades",
        ),
        pk=trabajador_id,
    )
    estado_expediente = obtener_estado_expediente_completo(trabajador)
    documentos_catalogo = obtener_documentos_expediente()

    contratos = trabajador.contratos.select_related("plantilla").all()
    documentos = trabajador.documentos.all()
    resguardos = trabajador.resguardos.prefetch_related("detalles").all()
    constancias = trabajador.constancias_laborales.select_related("plantilla").all()
    incapacidades = trabajador.incapacidades.all()
    actas_administrativas = trabajador.actas_administrativas.all()

    documentos_requeridos = [
        {
            "tipo": DocumentoTrabajador.TipoDocumento.INE,
            "nombre": "INE",
            "requerido": True,
        },
        {
            "tipo": DocumentoTrabajador.TipoDocumento.CURP,
            "nombre": "CURP",
            "requerido": True,
        },
        {
            "tipo": DocumentoTrabajador.TipoDocumento.RFC,
            "nombre": "RFC",
            "requerido": True,
        },
        {
            "tipo": DocumentoTrabajador.TipoDocumento.NSS,
            "nombre": "Número de Seguridad Social",
            "requerido": True,
        },
        {
            "tipo": DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO,
            "nombre": "Comprobante de domicilio",
            "requerido": True,
        },
        {
            "tipo": DocumentoTrabajador.TipoDocumento.ACTA_NACIMIENTO,
            "nombre": "Acta de nacimiento",
            "requerido": True,
        },
        {
            "tipo": DocumentoTrabajador.TipoDocumento.CARTILLA_MILITAR,
            "nombre": "Cartilla militar",
            "requerido": trabajador.sexo == Trabajador.Sexo.MASCULINO,
        },
    ]

    tipos_cargados = set(
        documentos.filter(activo=True).values_list("tipo_documento", flat=True)
    )

    for item in documentos_requeridos:
        item["cargado"] = item["tipo"] in tipos_cargados

    return render(
        request,
        "recursos_humanos/expedientes/detail.html",
        {
            "trabajador": trabajador,
            "contratos": contratos,
            "documentos": documentos,
            "estado_expediente": estado_expediente,
            "documentos_catalogo": documentos_catalogo,
            "documentos_requeridos": documentos_requeridos,
            "resguardos": resguardos,
            "constancias": constancias,
            "incapacidades": incapacidades,
            "actas_administrativas": actas_administrativas,
        },
    )


@login_required
def documento_trabajador_create(request, trabajador_id):
    trabajador = get_object_or_404(Trabajador, pk=trabajador_id)

    if request.method == "POST":
        form = DocumentoTrabajadorForm(request.POST, request.FILES)

        if form.is_valid():
            documento = form.save(commit=False)
            documento.trabajador = trabajador
            documento.save()

            return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")
    else:
        form = DocumentoTrabajadorForm()

    return render(
        request,
        "recursos_humanos/expedientes/documento_form.html",
        {
            "form": form,
            "trabajador": trabajador,
            "titulo": "Subir documento",
        },
    )


@login_required
def documento_trabajador_download(request, pk):
    documento = get_object_or_404(DocumentoTrabajador, pk=pk)

    if not documento.archivo:
        raise Http404("El documento no tiene archivo asociado.")

    return FileResponse(
        documento.archivo.open("rb"),
        as_attachment=True,
        filename=documento.archivo.name.split("/")[-1],
    )


@login_required
def plantillas_index(request):
    plantillas = PlantillaDocumento.objects.all()

    return render(
        request,
        "recursos_humanos/plantillas/index.html",
        {
            "plantillas": plantillas,
        },
    )


@login_required
def plantilla_create(request):
    if request.method == "POST":
        form = PlantillaDocumentoForm(request.POST, request.FILES)

        if form.is_valid():
            form.save()
            return redirect("/recursos-humanos/plantillas/?embed=1")
    else:
        form = PlantillaDocumentoForm()

    return render(
        request,
        "recursos_humanos/plantillas/form.html",
        {
            "form": form,
            "titulo": "Nueva plantilla",
            "modo": "crear",
        },
    )


@login_required
def plantilla_update(request, pk):
    plantilla = get_object_or_404(PlantillaDocumento, pk=pk)

    if request.method == "POST":
        form = PlantillaDocumentoForm(request.POST, request.FILES, instance=plantilla)

        if form.is_valid():
            form.save()
            return redirect("/recursos-humanos/plantillas/?embed=1")
    else:
        form = PlantillaDocumentoForm(instance=plantilla)

    return render(
        request,
        "recursos_humanos/plantillas/form.html",
        {
            "form": form,
            "plantilla": plantilla,
            "titulo": "Editar plantilla",
            "modo": "editar",
        },
    )


@login_required
def plantilla_download(request, pk):
    plantilla = get_object_or_404(PlantillaDocumento, pk=pk)

    if not plantilla.archivo:
        raise Http404("La plantilla no tiene archivo asociado.")

    return FileResponse(
        plantilla.archivo.open("rb"),
        as_attachment=True,
        filename=plantilla.archivo.name.split("/")[-1],
    )


@login_required
def contratos_index(request):
    contratos = ContratoTrabajador.objects.select_related(
        "trabajador", "plantilla"
    ).all()

    return render(
        request,
        "recursos_humanos/contratos/index.html",
        {
            "contratos": contratos,
        },
    )


@login_required
def contrato_create(request):
    if request.method == "POST":
        form = ContratoTrabajadorForm(request.POST)

        if form.is_valid():
            try:
                contrato = form.save(commit=False)
                contrato.estado = ContratoTrabajador.EstadoContrato.GENERADO

                preparar_contrato_flujo(contrato)

                contrato.save()

                trabajador = contrato.trabajador

                if (
                    contrato.tipo_contrato
                    == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
                ):
                    trabajador.estado_laboral = Trabajador.EstadoLaboral.EN_PRUEBA

                elif (
                    contrato.tipo_contrato
                    == ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO
                ):
                    trabajador.estado_laboral = Trabajador.EstadoLaboral.ACTIVO

                trabajador.save(update_fields=["estado_laboral"])

                generar_contrato_docx(contrato)

                messages.success(
                    request,
                    f"{contrato.tipo_contrato_flujo_display} generado correctamente.",
                )

                return redirect("/recursos-humanos/contratos/?embed=1")

            except ValidationError as error:
                form.add_error(None, error)

    else:
        form = ContratoTrabajadorForm()

    return render(
        request,
        "recursos_humanos/contratos/form.html",
        {
            "form": form,
            "titulo": "Generar contrato",
        },
    )


@login_required
def contrato_download(request, pk):
    contrato = get_object_or_404(ContratoTrabajador, pk=pk)

    if not contrato.archivo_generado:
        raise Http404("El contrato no tiene archivo generado.")

    if contrato.estado == ContratoTrabajador.EstadoContrato.GENERADO:
        contrato.estado = ContratoTrabajador.EstadoContrato.DESCARGADO
        contrato.save(update_fields=["estado", "actualizado_en"])

    return FileResponse(
        contrato.archivo_generado.open("rb"),
        as_attachment=True,
        filename=contrato.archivo_generado.name.split("/")[-1],
    )


@login_required
def contrato_firmado_download(request, pk):
    contrato = get_object_or_404(ContratoTrabajador, pk=pk)

    if not contrato.archivo_firmado:
        raise Http404("El contrato no tiene archivo firmado asociado.")

    return FileResponse(
        contrato.archivo_firmado.open("rb"),
        as_attachment=True,
        filename=contrato.archivo_firmado.name.split("/")[-1],
    )


@login_required
def resguardos_index(request):
    resguardos = (
        ResguardoTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
        )
        .prefetch_related("detalles")
        .all()
    )

    return render(
        request,
        "recursos_humanos/resguardos/index.html",
        {
            "resguardos": resguardos,
        },
    )


@login_required
def resguardo_create(request):
    if request.method == "POST":
        form = ResguardoTrabajadorForm(request.POST, request.FILES)
        formset = DetalleResguardoFormSet(request.POST)

        if form.is_valid() and formset.is_valid():
            resguardo = form.save(commit=False)
            resguardo.save()

            formset.instance = resguardo
            formset.save()

            return redirect("/recursos-humanos/resguardos/?embed=1")
    else:
        form = ResguardoTrabajadorForm()
        formset = DetalleResguardoFormSet()

    return render(
        request,
        "recursos_humanos/resguardos/form.html",
        {
            "form": form,
            "formset": formset,
            "titulo": "Nuevo resguardo",
            "modo": "crear",
        },
    )


@login_required
def resguardo_create_trabajador(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related("area", "puesto"), pk=trabajador_id
    )

    if request.method == "POST":
        form = ResguardoTrabajadorForm(
            request.POST, request.FILES, trabajador=trabajador
        )
        formset = DetalleResguardoFormSet(request.POST)

        if form.is_valid() and formset.is_valid():
            resguardo = form.save(commit=False)
            resguardo.trabajador = trabajador
            resguardo.save()

            formset.instance = resguardo
            formset.save()

            return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")
    else:
        form = ResguardoTrabajadorForm(trabajador=trabajador)
        formset = DetalleResguardoFormSet()

    return render(
        request,
        "recursos_humanos/resguardos/form.html",
        {
            "form": form,
            "formset": formset,
            "trabajador": trabajador,
            "titulo": "Nuevo resguardo",
            "modo": "crear",
        },
    )


@login_required
def resguardo_update(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related("trabajador"), pk=pk
    )

    if request.method == "POST":
        form = ResguardoTrabajadorForm(
            request.POST,
            request.FILES,
            instance=resguardo,
            trabajador=resguardo.trabajador,
        )
        formset = DetalleResguardoFormSet(request.POST, instance=resguardo)

        if form.is_valid() and formset.is_valid():
            resguardo_actualizado = form.save(commit=False)
            resguardo_actualizado.trabajador = resguardo.trabajador
            resguardo_actualizado.save()

            formset.instance = resguardo_actualizado
            formset.save()

            return redirect("/recursos-humanos/resguardos/?embed=1")
    else:
        form = ResguardoTrabajadorForm(
            instance=resguardo, trabajador=resguardo.trabajador
        )
        formset = DetalleResguardoFormSet(instance=resguardo)

    return render(
        request,
        "recursos_humanos/resguardos/form.html",
        {
            "form": form,
            "formset": formset,
            "resguardo": resguardo,
            "trabajador": resguardo.trabajador,
            "titulo": "Editar resguardo",
            "modo": "editar",
        },
    )


@login_required
def resguardo_detail(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
        ).prefetch_related("detalles"),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/resguardos/detail.html",
        {
            "resguardo": resguardo,
        },
    )


@login_required
def resguardo_download_file(request, pk, campo):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    campos_permitidos = {
        "generado": resguardo.documento_generado,
        "firmado": resguardo.documento_firmado,
        "foto1": resguardo.evidencia_fotografica_1,
        "foto2": resguardo.evidencia_fotografica_2,
        "foto3": resguardo.evidencia_fotografica_3,
    }

    archivo = campos_permitidos.get(campo)

    if not archivo:
        raise Http404("Archivo no disponible.")

    return FileResponse(
        archivo.open("rb"), as_attachment=True, filename=archivo.name.split("/")[-1]
    )


@login_required
def resguardo_generar_documento(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador", "plantilla"
        ).prefetch_related("detalles"),
        pk=pk,
    )

    generar_resguardo_docx(resguardo)

    return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")


@login_required
def resguardo_download_generado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_generado:
        raise Http404("El resguardo no tiene documento generado.")

    return FileResponse(
        resguardo.documento_generado.open("rb"),
        as_attachment=True,
        filename=resguardo.documento_generado.name.split("/")[-1],
    )


@login_required
def resguardo_subir_firmado(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto"
        ).prefetch_related("detalles"),
        pk=pk,
    )

    if request.method == "POST":
        form = ResguardoFirmadoForm(request.POST, request.FILES, instance=resguardo)

        if form.is_valid():
            resguardo = form.save(commit=False)

            if resguardo.estado in [
                ResguardoTrabajador.EstadoResguardo.BORRADOR,
                ResguardoTrabajador.EstadoResguardo.GENERADO,
            ]:
                resguardo.estado = ResguardoTrabajador.EstadoResguardo.ACTIVO

            resguardo.save()

            return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")
    else:
        form = ResguardoFirmadoForm(instance=resguardo)

    return render(
        request,
        "recursos_humanos/resguardos/subir_firmado.html",
        {
            "form": form,
            "resguardo": resguardo,
            "titulo": "Subir resguardo firmado",
        },
    )


@login_required
def resguardo_download_firmado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_firmado:
        raise Http404("El resguardo no tiene documento firmado.")

    return FileResponse(
        resguardo.documento_firmado.open("rb"),
        as_attachment=True,
        filename=resguardo.documento_firmado.name.split("/")[-1],
    )


@login_required
def nomina_index(request):
    return render_rh_page(
        request,
        "Nómina",
        "Registro administrativo de nómina, PDF, XML y datos de timbrado.",
        "bi-receipt",
    )


@login_required
def vacaciones_index(request):
    solicitudes = (
        SolicitudVacaciones.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
        )
        .annotate(
            prioridad_estado=Case(
                When(
                    estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA, then=Value(0)
                ),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        .order_by("prioridad_estado", "-fecha_solicitud")
    )

    trabajadores_resumen = (
        Trabajador.objects.select_related(
            "empresa",
            "area",
            "puesto",
        )
        .filter(activo=True)
        .order_by("nombre", "apellido_paterno", "apellido_materno")
    )

    resumen_vacaciones_trabajadores = [
        obtener_resumen_vacaciones_trabajador(trabajador)
        for trabajador in trabajadores_resumen
    ]

    return render(
        request,
        "recursos_humanos/vacaciones/index.html",
        {
            "solicitudes": solicitudes,
            "resumen_vacaciones_trabajadores": resumen_vacaciones_trabajadores,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def vacaciones_create(request):
    if request.method == "POST":
        form = SolicitudVacacionesForm(request.POST)

        if form.is_valid():
            try:
                solicitud = form.save(commit=False)
                solicitud.estado = SolicitudVacaciones.EstadoSolicitud.SOLICITADA
                solicitud.fecha_solicitud = timezone.now().date()

                preparar_solicitud_vacaciones(solicitud)
                solicitud.save()

                messages.success(
                    request, "Solicitud de vacaciones registrada correctamente."
                )

                return redirect("/recursos-humanos/vacaciones/?embed=1")

            except ValidationError as error:
                form.add_error(None, error)
    else:
        form = SolicitudVacacionesForm()

    return render(
        request,
        "recursos_humanos/vacaciones/form.html",
        {
            "form": form,
            "titulo": "Nueva solicitud",
            "modo": "crear",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def vacaciones_update(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related("trabajador"), pk=pk
    )

    if solicitud.estado not in [
        SolicitudVacaciones.EstadoSolicitud.SOLICITADA,
        SolicitudVacaciones.EstadoSolicitud.CANCELADA,
    ]:
        messages.error(
            request, "Solo se pueden editar solicitudes solicitadas o canceladas."
        )
        return redirect(f"/recursos-humanos/vacaciones/{solicitud.id}/?embed=1")

    if request.method == "POST":
        form = SolicitudVacacionesForm(
            request.POST, instance=solicitud, trabajador=solicitud.trabajador
        )

        if form.is_valid():
            try:
                solicitud_actualizada = form.save(commit=False)
                solicitud_actualizada.trabajador = solicitud.trabajador

                preparar_solicitud_vacaciones(solicitud_actualizada)
                solicitud_actualizada.save()

                messages.success(
                    request, "Solicitud de vacaciones actualizada correctamente."
                )

                return redirect("/recursos-humanos/vacaciones/?embed=1")

            except ValidationError as error:
                form.add_error(None, error)
    else:
        form = SolicitudVacacionesForm(
            instance=solicitud, trabajador=solicitud.trabajador
        )

    return render(
        request,
        "recursos_humanos/vacaciones/form.html",
        {
            "form": form,
            "solicitud": solicitud,
            "trabajador": solicitud.trabajador,
            "titulo": "Editar solicitud",
            "modo": "editar",
        },
    )


@login_required
def vacaciones_detail(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto"
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/vacaciones/detail.html",
        {
            "solicitud": solicitud,
        },
    )


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
def vacaciones_aprobar(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "trabajador__horario_laboral",
            "trabajador__empresa",
        ),
        pk=pk,
    )

    if request.method == "POST":
        observacion = request.POST.get("observacion_direccion", "").strip()

        try:
            resultado = aprobar_solicitud_vacaciones(
                solicitud=solicitud,
                usuario_autoriza=request.user,
                observacion=observacion,
            )

            messages.success(
                request,
                f"Solicitud aprobada correctamente. "
                f'Asistencias actualizadas: {resultado["asistencias_actualizadas"]}.',
            )

        except ValidationError as error:
            messages.error(request, error)

    return redirect(f"/recursos-humanos/vacaciones/{solicitud.id}/?embed=1")


@login_required
@permiso_modulo_required("DIRECCION", "autorizar")
def vacaciones_rechazar(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
        ),
        pk=pk,
    )

    if request.method == "POST":
        observacion = request.POST.get("observacion_direccion", "").strip()

        if not observacion:
            messages.error(request, "Debes escribir el motivo del rechazo.")
            return redirect(f"/recursos-humanos/vacaciones/{solicitud.id}/?embed=1")

        try:
            rechazar_solicitud_vacaciones(
                solicitud=solicitud,
                usuario_rechaza=request.user,
                observacion=observacion,
            )

            messages.success(request, "Solicitud rechazada correctamente.")

        except ValidationError as error:
            messages.error(request, error)

    return redirect(f"/recursos-humanos/vacaciones/{solicitud.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "editar")
def vacaciones_cancelar(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
        ),
        pk=pk,
    )

    if request.method == "POST":
        observacion = request.POST.get("observaciones_rh", "").strip()

        try:
            resultado = cancelar_solicitud_vacaciones(
                solicitud=solicitud, observacion=observacion
            )

            messages.success(
                request,
                f"Solicitud cancelada correctamente. "
                f'Asistencias recalculadas: {resultado["asistencias_actualizadas"]}.',
            )

        except ValidationError as error:
            messages.error(request, error)

    return redirect(f"/recursos-humanos/vacaciones/{solicitud.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "editar")
def vacaciones_generar_documento(request, pk):
    solicitud = get_object_or_404(
        SolicitudVacaciones.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "trabajador__empresa",
            "autorizado_por",
        ),
        pk=pk,
    )

    if request.method == "POST":
        try:
            generar_documento_vacaciones_docx(solicitud)
            messages.success(request, "Documento de vacaciones generado correctamente.")

        except Exception as error:
            messages.error(request, f"No se pudo generar el documento: {error}")

    return redirect(f"/recursos-humanos/vacaciones/{solicitud.id}/?embed=1")


@login_required
def imss_infonavit_index(request):
    return render_rh_page(
        request,
        "IMSS / INFONAVIT",
        "Datos de seguridad social, crédito INFONAVIT y documentación relacionada.",
        "bi-hospital",
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandums_index(request):
    memorandums = Memorandum.objects.select_related(
        "empresa",
        "area",
        "trabajador",
        "trabajador__puesto",
        "plantilla",
        "registrado_por",
    ).all()

    return render(
        request,
        "recursos_humanos/memorandums/index.html",
        {
            "memorandums": memorandums,
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_create(request):
    if request.method == "POST":
        form = MemorandumForm(request.POST)

        if form.is_valid():
            memorandum = form.save(commit=False)
            memorandum.registrado_por = request.user
            memorandum.estado = Memorandum.EstadoMemorandum.BORRADOR
            memorandum.save()

            messages.success(request, "Memorándum registrado correctamente.")
            return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")
    else:
        form = MemorandumForm()

    return render(
        request,
        "recursos_humanos/memorandums/form.html",
        {
            "form": form,
            "titulo": "Nuevo memorándum",
            "modo": "crear",
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_update(request, pk):
    memorandum = get_object_or_404(
        Memorandum.objects.select_related(
            "empresa",
            "area",
            "trabajador",
        ),
        pk=pk,
    )

    if memorandum.estado == Memorandum.EstadoMemorandum.FIRMADO:
        messages.error(request, "No se puede editar un memorándum firmado.")
        return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")

    if request.method == "POST":
        form = MemorandumForm(request.POST, instance=memorandum)

        if form.is_valid():
            memorandum = form.save(commit=False)

            if memorandum.documento_generado:
                memorandum.estado = Memorandum.EstadoMemorandum.BORRADOR
                memorandum.documento_generado = None

            memorandum.save()

            messages.success(request, "Memorándum actualizado correctamente.")
            return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")
    else:
        form = MemorandumForm(instance=memorandum)

    return render(
        request,
        "recursos_humanos/memorandums/form.html",
        {
            "form": form,
            "memorandum": memorandum,
            "titulo": "Editar memorándum",
            "modo": "editar",
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_detail(request, pk):
    memorandum = get_object_or_404(
        Memorandum.objects.select_related(
            "empresa",
            "area",
            "trabajador",
            "trabajador__puesto",
            "plantilla",
            "registrado_por",
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/memorandums/detail.html",
        {
            "memorandum": memorandum,
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_generar_documento(request, pk):
    memorandum = get_object_or_404(
        Memorandum.objects.select_related(
            "empresa",
            "area",
            "trabajador",
            "plantilla",
        ),
        pk=pk,
    )

    if request.method == "POST":
        try:
            generar_memorandum_docx(memorandum)
            messages.success(request, "Memorándum generado correctamente.")

        except Exception as error:
            messages.error(request, f"No se pudo generar el memorándum: {error}")

    return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_download_generado(request, pk):
    memorandum = get_object_or_404(Memorandum, pk=pk)

    if not memorandum.documento_generado:
        raise Http404("El memorándum no tiene documento generado.")

    return FileResponse(
        memorandum.documento_generado.open("rb"),
        as_attachment=True,
        filename=memorandum.documento_generado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_download_firmado(request, pk):
    memorandum = get_object_or_404(Memorandum, pk=pk)

    if not memorandum.documento_firmado:
        raise Http404("El memorándum no tiene documento firmado.")

    return FileResponse(
        memorandum.documento_firmado.open("rb"),
        as_attachment=True,
        filename=memorandum.documento_firmado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_subir_firmado(request, pk):
    memorandum = get_object_or_404(
        Memorandum.objects.select_related(
            "empresa",
            "area",
            "trabajador",
        ),
        pk=pk,
    )

    if request.method == "POST":
        form = MemorandumFirmadoForm(request.POST, request.FILES, instance=memorandum)

        if form.is_valid():
            memorandum = form.save(commit=False)
            memorandum.estado = Memorandum.EstadoMemorandum.FIRMADO
            memorandum.save()

            messages.success(request, "Memorándum firmado guardado correctamente.")
            return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")
    else:
        form = MemorandumFirmadoForm(instance=memorandum)

    return render(
        request,
        "recursos_humanos/memorandums/subir_firmado.html",
        {
            "form": form,
            "memorandum": memorandum,
            "titulo": "Subir memorándum firmado",
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_cancelar(request, pk):
    memorandum = get_object_or_404(Memorandum, pk=pk)

    if request.method == "POST":
        memorandum.estado = Memorandum.EstadoMemorandum.CANCELADO
        memorandum.save(update_fields=["estado", "actualizado_en"])

        messages.success(request, "Memorándum cancelado correctamente.")

    return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def cartas_recomendacion_index(request):
    cartas = CartaRecomendacion.objects.select_related(
        "empresa",
        "trabajador",
        "trabajador__puesto",
        "plantilla",
        "registrado_por",
    ).all()

    return render(
        request,
        "recursos_humanos/cartas_recomendacion/index.html",
        {
            "cartas": cartas,
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_create(request):
    if request.method == "POST":
        form = CartaRecomendacionForm(request.POST)

        if form.is_valid():
            carta = form.save(commit=False)
            carta.registrado_por = request.user
            carta.estado = CartaRecomendacion.EstadoCarta.BORRADOR
            carta.save()

            messages.success(
                request, "Carta de recomendación registrada correctamente."
            )
            return redirect(
                f"/recursos-humanos/cartas-recomendacion/{carta.id}/?embed=1"
            )
    else:
        form = CartaRecomendacionForm()

    return render(
        request,
        "recursos_humanos/cartas_recomendacion/form.html",
        {
            "form": form,
            "titulo": "Nueva carta de recomendación",
            "modo": "crear",
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_update(request, pk):
    carta = get_object_or_404(
        CartaRecomendacion.objects.select_related(
            "empresa",
            "trabajador",
        ),
        pk=pk,
    )

    if carta.estado == CartaRecomendacion.EstadoCarta.FIRMADA:
        messages.error(request, "No se puede editar una carta firmada.")
        return redirect(f"/recursos-humanos/cartas-recomendacion/{carta.id}/?embed=1")

    if request.method == "POST":
        form = CartaRecomendacionForm(request.POST, instance=carta)

        if form.is_valid():
            carta = form.save(commit=False)

            if carta.documento_generado:
                carta.estado = CartaRecomendacion.EstadoCarta.BORRADOR
                carta.documento_generado = None

            carta.save()

            messages.success(
                request, "Carta de recomendación actualizada correctamente."
            )
            return redirect(
                f"/recursos-humanos/cartas-recomendacion/{carta.id}/?embed=1"
            )
    else:
        form = CartaRecomendacionForm(instance=carta)

    return render(
        request,
        "recursos_humanos/cartas_recomendacion/form.html",
        {
            "form": form,
            "carta": carta,
            "titulo": "Editar carta de recomendación",
            "modo": "editar",
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_detail(request, pk):
    carta = get_object_or_404(
        CartaRecomendacion.objects.select_related(
            "empresa",
            "trabajador",
            "trabajador__puesto",
            "plantilla",
            "registrado_por",
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/cartas_recomendacion/detail.html",
        {
            "carta": carta,
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_generar_documento(request, pk):
    carta = get_object_or_404(
        CartaRecomendacion.objects.select_related(
            "empresa",
            "trabajador",
            "plantilla",
        ),
        pk=pk,
    )

    if request.method == "POST":
        try:
            generar_carta_recomendacion_docx(carta)
            messages.success(request, "Carta de recomendación generada correctamente.")

        except Exception as error:
            messages.error(
                request, f"No se pudo generar la carta de recomendación: {error}"
            )

    return redirect(f"/recursos-humanos/cartas-recomendacion/{carta.id}/?embed=1")


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_download_generada(request, pk):
    carta = get_object_or_404(CartaRecomendacion, pk=pk)

    if not carta.documento_generado:
        raise Http404("La carta de recomendación no tiene documento generado.")

    return FileResponse(
        carta.documento_generado.open("rb"),
        as_attachment=True,
        filename=carta.documento_generado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_download_firmada(request, pk):
    carta = get_object_or_404(CartaRecomendacion, pk=pk)

    if not carta.documento_firmado:
        raise Http404("La carta de recomendación no tiene documento firmado.")

    return FileResponse(
        carta.documento_firmado.open("rb"),
        as_attachment=True,
        filename=carta.documento_firmado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_subir_firmada(request, pk):
    carta = get_object_or_404(
        CartaRecomendacion.objects.select_related(
            "empresa",
            "trabajador",
        ),
        pk=pk,
    )

    if request.method == "POST":
        form = CartaRecomendacionFirmadaForm(
            request.POST, request.FILES, instance=carta
        )

        if form.is_valid():
            carta = form.save(commit=False)
            carta.estado = CartaRecomendacion.EstadoCarta.FIRMADA
            carta.save()

            messages.success(request, "Carta firmada guardada correctamente.")
            return redirect(
                f"/recursos-humanos/cartas-recomendacion/{carta.id}/?embed=1"
            )
    else:
        form = CartaRecomendacionFirmadaForm(instance=carta)

    return render(
        request,
        "recursos_humanos/cartas_recomendacion/subir_firmada.html",
        {
            "form": form,
            "carta": carta,
            "titulo": "Subir carta firmada",
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def carta_recomendacion_cancelar(request, pk):
    carta = get_object_or_404(CartaRecomendacion, pk=pk)

    if request.method == "POST":
        carta.estado = CartaRecomendacion.EstadoCarta.CANCELADA
        carta.save(update_fields=["estado", "actualizado_en"])

        messages.success(request, "Carta de recomendación cancelada correctamente.")

    return redirect(f"/recursos-humanos/cartas-recomendacion/{carta.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
def bajas_index(request):
    busqueda = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    tipo_baja = request.GET.get("tipo_baja", "").strip()

    bajas = BajaTrabajador.objects.select_related(
        "trabajador",
        "trabajador__area",
        "trabajador__puesto",
        "registrado_por",
        "confirmado_por",
        "cancelado_por",
    ).all()

    if busqueda:
        bajas = bajas.filter(
            Q(trabajador__nombre__icontains=busqueda)
            | Q(trabajador__apellido_paterno__icontains=busqueda)
            | Q(trabajador__apellido_materno__icontains=busqueda)
            | Q(motivo__icontains=busqueda)
        )

    if estado:
        bajas = bajas.filter(estado=estado)

    if tipo_baja:
        bajas = bajas.filter(tipo_baja=tipo_baja)

    return render(
        request,
        "recursos_humanos/bajas/index.html",
        {
            "bajas": bajas,
            "busqueda": busqueda,
            "estado_actual": estado,
            "tipo_baja_actual": tipo_baja,
            "estado_choices": BajaTrabajador.EstadoBaja.choices,
            "tipo_baja_choices": BajaTrabajador.TipoBaja.choices,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def baja_create(request):
    if request.method == "POST":
        form = BajaTrabajadorForm(request.POST, request.FILES)

        if form.is_valid():
            baja = form.save(commit=False)
            baja.registrado_por = request.user
            baja.estado = BajaTrabajador.EstadoBaja.REGISTRADA
            baja.save()

            messages.success(request, "Baja laboral registrada correctamente.")
            return redirect(f"/recursos-humanos/bajas/{baja.id}/?embed=1")
    else:
        form = BajaTrabajadorForm()

    return render(
        request,
        "recursos_humanos/bajas/form.html",
        {
            "form": form,
            "titulo": "Registrar baja laboral",
            "modo": "crear",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def baja_detail(request, pk):
    baja = get_object_or_404(
        BajaTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "trabajador__empresa",
            "registrado_por",
            "confirmado_por",
            "cancelado_por",
        ),
        pk=pk,
    )

    resguardos_pendientes = (
        obtener_resguardos_pendientes_devolucion(baja.trabajador)
        .select_related("trabajador")
        .prefetch_related("detalles")
    )

    return render(
        request,
        "recursos_humanos/bajas/detail.html",
        {
            "baja": baja,
            "resguardos_pendientes": resguardos_pendientes,
            "total_resguardos_pendientes": resguardos_pendientes.count(),
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def baja_confirmar(request, pk):
    baja = get_object_or_404(
        BajaTrabajador.objects.select_related(
            "trabajador",
            "trabajador__usuario",
        ),
        pk=pk,
    )

    if request.method == "POST":
        try:
            confirmar_baja_trabajador(baja=baja, usuario_confirma=request.user)

            messages.success(
                request,
                "Baja confirmada correctamente. El trabajador y su usuario fueron desactivados.",
            )

        except ValidationError as error:
            messages.error(request, error)

    return redirect(f"/recursos-humanos/bajas/{baja.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "editar")
def baja_cancelar(request, pk):
    baja = get_object_or_404(BajaTrabajador, pk=pk)

    if request.method == "POST":
        try:
            cancelar_baja_trabajador(baja=baja, usuario_cancela=request.user)

            messages.success(request, "Baja laboral cancelada correctamente.")

        except ValidationError as error:
            messages.error(request, error)

    return redirect(f"/recursos-humanos/bajas/{baja.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
def baja_documento_download(request, pk):
    baja = get_object_or_404(BajaTrabajador, pk=pk)

    if not baja.documento_baja:
        raise Http404("La baja no tiene documento adjunto.")

    return FileResponse(
        baja.documento_baja.open("rb"),
        as_attachment=True,
        filename=baja.documento_baja.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def actas_index(request):
    actas = ActaAdministrativa.objects.select_related(
        "trabajador",
        "trabajador__empresa",
        "trabajador__area",
        "trabajador__puesto",
        "plantilla",
        "registrado_por",
    ).all()

    return render(
        request,
        "recursos_humanos/actas/index.html",
        {
            "actas": actas,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def acta_create(request):
    if request.method == "POST":
        form = ActaAdministrativaForm(request.POST)

        if form.is_valid():
            acta = form.save(commit=False)
            acta.registrado_por = request.user
            acta.estado = ActaAdministrativa.EstadoActa.BORRADOR
            acta.save()

            messages.success(request, "Acta administrativa registrada correctamente.")
            return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")
    else:
        form = ActaAdministrativaForm()

    return render(
        request,
        "recursos_humanos/actas/form.html",
        {
            "form": form,
            "titulo": "Nueva acta administrativa",
            "modo": "crear",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def acta_update(request, pk):
    acta = get_object_or_404(
        ActaAdministrativa.objects.select_related("trabajador"), pk=pk
    )

    if acta.estado == ActaAdministrativa.EstadoActa.FIRMADA:
        messages.error(request, "No se puede editar un acta administrativa firmada.")
        return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")

    if request.method == "POST":
        form = ActaAdministrativaForm(request.POST, instance=acta)

        if form.is_valid():
            acta = form.save(commit=False)

            if acta.documento_generado:
                acta.estado = ActaAdministrativa.EstadoActa.BORRADOR
                acta.documento_generado = None

            acta.save()

            messages.success(request, "Acta administrativa actualizada correctamente.")
            return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")
    else:
        form = ActaAdministrativaForm(instance=acta)

    return render(
        request,
        "recursos_humanos/actas/form.html",
        {
            "form": form,
            "acta": acta,
            "titulo": "Editar acta administrativa",
            "modo": "editar",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def acta_detail(request, pk):
    acta = get_object_or_404(
        ActaAdministrativa.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
            "registrado_por",
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/actas/detail.html",
        {
            "acta": acta,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def acta_generar_documento(request, pk):
    acta = get_object_or_404(
        ActaAdministrativa.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
        ),
        pk=pk,
    )

    if request.method == "POST":
        try:
            generar_acta_administrativa_docx(acta)
            messages.success(request, "Acta administrativa generada correctamente.")

        except Exception as error:
            messages.error(
                request, f"No se pudo generar el acta administrativa: {error}"
            )

    return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
def acta_download_generada(request, pk):
    acta = get_object_or_404(ActaAdministrativa, pk=pk)

    if not acta.documento_generado:
        raise Http404("El acta administrativa no tiene documento generado.")

    return FileResponse(
        acta.documento_generado.open("rb"),
        as_attachment=True,
        filename=acta.documento_generado.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def acta_download_firmada(request, pk):
    acta = get_object_or_404(ActaAdministrativa, pk=pk)

    if not acta.documento_firmado:
        raise Http404("El acta administrativa no tiene documento firmado.")

    return FileResponse(
        acta.documento_firmado.open("rb"),
        as_attachment=True,
        filename=acta.documento_firmado.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def acta_subir_firmada(request, pk):
    acta = get_object_or_404(
        ActaAdministrativa.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
        ),
        pk=pk,
    )

    if request.method == "POST":
        form = ActaAdministrativaFirmadaForm(request.POST, request.FILES, instance=acta)

        if form.is_valid():
            acta = form.save(commit=False)
            acta.estado = ActaAdministrativa.EstadoActa.FIRMADA
            acta.save()

            messages.success(
                request, "Acta administrativa firmada guardada correctamente."
            )
            return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")
    else:
        form = ActaAdministrativaFirmadaForm(instance=acta)

    return render(
        request,
        "recursos_humanos/actas/subir_firmada.html",
        {
            "form": form,
            "acta": acta,
            "titulo": "Subir acta firmada",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def acta_cancelar(request, pk):
    acta = get_object_or_404(ActaAdministrativa, pk=pk)

    if request.method == "POST":
        acta.estado = ActaAdministrativa.EstadoActa.CANCELADA
        acta.save(update_fields=["estado", "actualizado_en"])

        messages.success(request, "Acta administrativa cancelada correctamente.")

    return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")


@login_required
def finiquitos_index(request):
    return render_rh_page(
        request,
        "Finiquitos",
        "Registro de baja, finiquito y cierre de expediente laboral.",
        "bi-person-x",
    )


@login_required
def reportes_index(request):
    return render_rh_page(
        request,
        "Reportes RH",
        "Reportes de trabajadores, contratos, vacaciones, resguardos y nómina.",
        "bi-bar-chart",
    )


@login_required
def contrato_subir_firmado(request, pk):
    contrato = get_object_or_404(
        ContratoTrabajador.objects.select_related("trabajador", "plantilla"), pk=pk
    )

    if request.method == "POST":
        form = ContratoFirmadoForm(request.POST, request.FILES, instance=contrato)

        if form.is_valid():
            contrato = form.save(commit=False)
            contrato.estado = ContratoTrabajador.EstadoContrato.FIRMADO
            contrato.save()

            return redirect("/recursos-humanos/contratos/?embed=1")
    else:
        form = ContratoFirmadoForm(instance=contrato)

    return render(
        request,
        "recursos_humanos/contratos/subir_firmado.html",
        {
            "form": form,
            "contrato": contrato,
            "titulo": "Subir contrato firmado",
        },
    )


@login_required
def resguardo_generar_documento(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador", "plantilla"
        ).prefetch_related("detalles"),
        pk=pk,
    )

    generar_resguardo_docx(resguardo)

    return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")


@login_required
def resguardo_download_generado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_generado:
        raise Http404("El resguardo no tiene documento generado.")

    return FileResponse(
        resguardo.documento_generado.open("rb"),
        as_attachment=True,
        filename=resguardo.documento_generado.name.split("/")[-1],
    )


@login_required
def constancias_index(request):
    constancias = ConstanciaLaboral.objects.select_related(
        "trabajador",
        "trabajador__area",
        "trabajador__puesto",
        "plantilla",
    ).all()

    return render(
        request,
        "recursos_humanos/constancias/index.html",
        {
            "constancias": constancias,
        },
    )


@login_required
def constancia_create(request):
    if request.method == "POST":
        form = ConstanciaLaboralForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect("/recursos-humanos/constancias/?embed=1")
    else:
        form = ConstanciaLaboralForm()

    return render(
        request,
        "recursos_humanos/constancias/form.html",
        {
            "form": form,
            "titulo": "Nueva constancia laboral",
            "modo": "crear",
        },
    )


@login_required
def constancia_create_trabajador(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related("area", "puesto"), pk=trabajador_id
    )

    if request.method == "POST":
        form = ConstanciaLaboralForm(request.POST, trabajador=trabajador)

        if form.is_valid():
            constancia = form.save(commit=False)
            constancia.trabajador = trabajador
            constancia.save()

            return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")
    else:
        form = ConstanciaLaboralForm(trabajador=trabajador)

    return render(
        request,
        "recursos_humanos/constancias/form.html",
        {
            "form": form,
            "trabajador": trabajador,
            "titulo": "Nueva constancia laboral",
            "modo": "crear",
        },
    )


@login_required
def constancia_update(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related("trabajador"), pk=pk
    )

    if request.method == "POST":
        form = ConstanciaLaboralForm(
            request.POST, instance=constancia, trabajador=constancia.trabajador
        )

        if form.is_valid():
            constancia_actualizada = form.save(commit=False)
            constancia_actualizada.trabajador = constancia.trabajador
            constancia_actualizada.save()

            return redirect("/recursos-humanos/constancias/?embed=1")
    else:
        form = ConstanciaLaboralForm(
            instance=constancia, trabajador=constancia.trabajador
        )

    return render(
        request,
        "recursos_humanos/constancias/form.html",
        {
            "form": form,
            "constancia": constancia,
            "trabajador": constancia.trabajador,
            "titulo": "Editar constancia laboral",
            "modo": "editar",
        },
    )


@login_required
def constancia_detail(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/constancias/detail.html",
        {
            "constancia": constancia,
        },
    )


@login_required
def constancia_download_file(request, pk, campo):
    constancia = get_object_or_404(ConstanciaLaboral, pk=pk)

    campos_permitidos = {
        "generado": constancia.documento_generado,
        "firmado": constancia.documento_firmado,
    }

    archivo = campos_permitidos.get(campo)

    if not archivo:
        raise Http404("Archivo no disponible.")

    return FileResponse(
        archivo.open("rb"), as_attachment=True, filename=archivo.name.split("/")[-1]
    )


@login_required
def constancia_generar_documento(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
        ),
        pk=pk,
    )

    generar_constancia_docx(constancia)

    return redirect(f"/recursos-humanos/constancias/{constancia.id}/?embed=1")


@login_required
def constancia_subir_firmada(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
        ),
        pk=pk,
    )

    if request.method == "POST":
        form = ConstanciaLaboralFirmadaForm(
            request.POST, request.FILES, instance=constancia
        )

        if form.is_valid():
            constancia = form.save(commit=False)

            if constancia.estado in [
                ConstanciaLaboral.EstadoConstancia.BORRADOR,
                ConstanciaLaboral.EstadoConstancia.GENERADA,
            ]:
                constancia.estado = ConstanciaLaboral.EstadoConstancia.ENTREGADA

            constancia.save()

            return redirect(f"/recursos-humanos/constancias/{constancia.id}/?embed=1")
    else:
        form = ConstanciaLaboralFirmadaForm(instance=constancia)

    return render(
        request,
        "recursos_humanos/constancias/subir_firmada.html",
        {
            "form": form,
            "constancia": constancia,
            "titulo": "Subir constancia firmada",
        },
    )


@login_required
def constancias_index(request):
    constancias = ConstanciaLaboral.objects.select_related(
        "trabajador",
        "trabajador__area",
        "trabajador__puesto",
        "plantilla",
    ).all()

    return render(
        request,
        "recursos_humanos/constancias/index.html",
        {
            "constancias": constancias,
        },
    )


@login_required
def constancia_create(request):
    if request.method == "POST":
        form = ConstanciaLaboralForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect("/recursos-humanos/constancias/?embed=1")
    else:
        form = ConstanciaLaboralForm()

    return render(
        request,
        "recursos_humanos/constancias/form.html",
        {
            "form": form,
            "titulo": "Nueva constancia laboral",
            "modo": "crear",
        },
    )


@login_required
def constancia_create_trabajador(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related("area", "puesto"), pk=trabajador_id
    )

    if request.method == "POST":
        form = ConstanciaLaboralForm(request.POST, trabajador=trabajador)

        if form.is_valid():
            constancia = form.save(commit=False)
            constancia.trabajador = trabajador
            constancia.save()

            return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")
    else:
        form = ConstanciaLaboralForm(trabajador=trabajador)

    return render(
        request,
        "recursos_humanos/constancias/form.html",
        {
            "form": form,
            "trabajador": trabajador,
            "titulo": "Nueva constancia laboral",
            "modo": "crear",
        },
    )


@login_required
def constancia_update(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related("trabajador"), pk=pk
    )

    if request.method == "POST":
        form = ConstanciaLaboralForm(
            request.POST, instance=constancia, trabajador=constancia.trabajador
        )

        if form.is_valid():
            constancia_actualizada = form.save(commit=False)
            constancia_actualizada.trabajador = constancia.trabajador
            constancia_actualizada.save()

            return redirect("/recursos-humanos/constancias/?embed=1")
    else:
        form = ConstanciaLaboralForm(
            instance=constancia, trabajador=constancia.trabajador
        )

    return render(
        request,
        "recursos_humanos/constancias/form.html",
        {
            "form": form,
            "constancia": constancia,
            "trabajador": constancia.trabajador,
            "titulo": "Editar constancia laboral",
            "modo": "editar",
        },
    )


@login_required
def constancia_detail(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/constancias/detail.html",
        {
            "constancia": constancia,
        },
    )


@login_required
def constancia_download_file(request, pk, campo):
    constancia = get_object_or_404(ConstanciaLaboral, pk=pk)

    campos_permitidos = {
        "generado": constancia.documento_generado,
        "firmado": constancia.documento_firmado,
    }

    archivo = campos_permitidos.get(campo)

    if not archivo:
        raise Http404("Archivo no disponible.")

    return FileResponse(
        archivo.open("rb"), as_attachment=True, filename=archivo.name.split("/")[-1]
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def rh_dashboard(request):
    hoy = timezone.localdate()
    hace_30_dias = hoy - timedelta(days=30)

    # =========================
    # TRABAJADORES
    # =========================
    trabajadores_total = Trabajador.objects.count()

    trabajadores_activos = Trabajador.objects.filter(activo=True).count()

    trabajadores_baja = Trabajador.objects.filter(
        estado_laboral=Trabajador.EstadoLaboral.BAJA
    ).count()

    trabajadores_prueba = Trabajador.objects.filter(
        estado_laboral=Trabajador.EstadoLaboral.EN_PRUEBA
    ).count()

    ultimos_trabajadores = Trabajador.objects.select_related("area", "puesto").order_by(
        "-id"
    )[:6]

    # =========================
    # CONTRATOS
    # =========================
    contratos_total = ContratoTrabajador.objects.count()

    contratos_firmados = ContratoTrabajador.objects.filter(
        archivo_firmado__isnull=False
    ).count()

    contratos_pendientes_firma = ContratoTrabajador.objects.filter(
        archivo_generado__isnull=False, archivo_firmado__isnull=True
    ).count()

    contratos_pendientes = (
        ContratoTrabajador.objects.select_related("trabajador", "plantilla")
        .filter(archivo_generado__isnull=False, archivo_firmado__isnull=True)
        .order_by("-creado_en")[:8]
    )

    trabajadores_sin_contrato_firmado = (
        Trabajador.objects.filter(activo=True)
        .exclude(contratos__archivo_firmado__isnull=False)
        .distinct()[:8]
    )

    # =========================
    # RESGUARDOS
    # =========================
    resguardos_activos = (
        ResguardoTrabajador.objects.filter(activo=True)
        .exclude(estado=ResguardoTrabajador.EstadoResguardo.DEVUELTO)
        .count()
    )

    resguardos_pendientes_firma = ResguardoTrabajador.objects.filter(
        documento_generado__isnull=False, documento_firmado__isnull=True
    ).count()

    resguardos_pendientes = (
        ResguardoTrabajador.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto"
        )
        .filter(documento_generado__isnull=False, documento_firmado__isnull=True)
        .order_by("-creado_en")[:8]
    )

    ultimos_resguardos = ResguardoTrabajador.objects.select_related(
        "trabajador"
    ).order_by("-creado_en")[:6]

    # =========================
    # CONSTANCIAS
    # =========================
    constancias_total = ConstanciaLaboral.objects.count()

    constancias_pendientes_entrega = ConstanciaLaboral.objects.filter(
        documento_generado__isnull=False, documento_firmado__isnull=True
    ).count()

    constancias_pendientes = (
        ConstanciaLaboral.objects.select_related("trabajador")
        .filter(documento_generado__isnull=False, documento_firmado__isnull=True)
        .order_by("-creado_en")[:8]
    )

    ultimas_constancias = ConstanciaLaboral.objects.select_related(
        "trabajador"
    ).order_by("-creado_en")[:6]

    # =========================
    # VACACIONES
    # =========================
    vacaciones_solicitadas = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA
    ).count()

    vacaciones_aprobadas = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.APROBADA
    ).count()

    vacaciones_sin_firmado = SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.APROBADA,
        documento_firmado__isnull=True,
    ).count()

    vacaciones_pendientes = (
        SolicitudVacaciones.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto"
        )
        .filter(estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA)
        .order_by("-fecha_solicitud")[:8]
    )

    ultimas_vacaciones = SolicitudVacaciones.objects.select_related(
        "trabajador"
    ).order_by("-creado_en")[:6]

    # =========================
    # INCAPACIDADES
    # =========================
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
        fecha_fin__gte=hoy,
    ).count()

    ultimas_incapacidades = IncapacidadTrabajador.objects.select_related(
        "trabajador", "trabajador__area", "trabajador__puesto"
    ).order_by("-creado_en")[:5]

    lista_incapacidades_activas = (
        IncapacidadTrabajador.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto"
        )
        .filter(
            estado=IncapacidadTrabajador.Estado.REGISTRADA,
            fecha_inicio__lte=hoy,
            fecha_fin__gte=hoy,
        )
        .order_by("fecha_fin")[:8]
    )

    # =========================
    # BAJAS LABORALES
    # =========================
    bajas_recientes = (
        BajaTrabajador.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto"
        )
        .filter(
            estado=BajaTrabajador.EstadoBaja.CONFIRMADA, fecha_baja__gte=hace_30_dias
        )
        .order_by("-fecha_baja")[:8]
    )

    total_bajas_recientes = BajaTrabajador.objects.filter(
        estado=BajaTrabajador.EstadoBaja.CONFIRMADA, fecha_baja__gte=hace_30_dias
    ).count()

    bajas_pendientes_confirmar = (
        BajaTrabajador.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto"
        )
        .filter(estado=BajaTrabajador.EstadoBaja.REGISTRADA, activo=True)
        .order_by("-creado_en")[:8]
    )

    total_bajas_pendientes_confirmar = BajaTrabajador.objects.filter(
        estado=BajaTrabajador.EstadoBaja.REGISTRADA, activo=True
    ).count()

    # =========================
    # EXPEDIENTES INCOMPLETOS
    # =========================
    trabajadores_expediente = (
        Trabajador.objects.select_related("empresa", "area", "puesto")
        .prefetch_related("documentos")
        .filter(activo=True)
        .order_by("nombre", "apellido_paterno", "apellido_materno")
    )

    reporte_expedientes = construir_reporte_documentos_faltantes(
        trabajadores=trabajadores_expediente,
        documentos_seleccionados=None,
        modo_filtro="cualquiera",
    )

    expedientes_incompletos = reporte_expedientes["total_incompletos"]
    lista_expedientes_incompletos = reporte_expedientes["filas"][:8]

    # =========================
    # TOTAL ALERTAS
    # =========================
    total_alertas_rh = (
        expedientes_incompletos
        + vacaciones_solicitadas
        + incapacidades_activas
        + total_bajas_pendientes_confirmar
        + resguardos_pendientes_firma
        + contratos_pendientes_firma
    )

    return render(
        request,
        "recursos_humanos/dashboard/index.html",
        {
            # Trabajadores
            "trabajadores_total": trabajadores_total,
            "trabajadores_activos": trabajadores_activos,
            "trabajadores_baja": trabajadores_baja,
            "trabajadores_prueba": trabajadores_prueba,
            "ultimos_trabajadores": ultimos_trabajadores,
            # Contratos
            "contratos_total": contratos_total,
            "contratos_firmados": contratos_firmados,
            "contratos_pendientes_firma": contratos_pendientes_firma,
            "contratos_pendientes": contratos_pendientes,
            "trabajadores_sin_contrato_firmado": trabajadores_sin_contrato_firmado,
            # Resguardos
            "resguardos_activos": resguardos_activos,
            "resguardos_pendientes_firma": resguardos_pendientes_firma,
            "resguardos_pendientes": resguardos_pendientes,
            "ultimos_resguardos": ultimos_resguardos,
            # Constancias
            "constancias_total": constancias_total,
            "constancias_pendientes_entrega": constancias_pendientes_entrega,
            "constancias_pendientes": constancias_pendientes,
            "ultimas_constancias": ultimas_constancias,
            # Vacaciones
            "vacaciones_solicitadas": vacaciones_solicitadas,
            "vacaciones_autorizadas": vacaciones_aprobadas,
            "vacaciones_aprobadas": vacaciones_aprobadas,
            "vacaciones_sin_firmado": vacaciones_sin_firmado,
            "vacaciones_pendientes": vacaciones_pendientes,
            "ultimas_vacaciones": ultimas_vacaciones,
            # Incapacidades
            "total_incapacidades": total_incapacidades,
            "incapacidades_total": total_incapacidades,
            "incapacidades_registradas": incapacidades_registradas,
            "incapacidades_canceladas": incapacidades_canceladas,
            "incapacidades_activas": incapacidades_activas,
            "ultimas_incapacidades": ultimas_incapacidades,
            "lista_incapacidades_activas": lista_incapacidades_activas,
            # Bajas
            "bajas_recientes": bajas_recientes,
            "total_bajas_recientes": total_bajas_recientes,
            "bajas_pendientes_confirmar": bajas_pendientes_confirmar,
            "total_bajas_pendientes_confirmar": total_bajas_pendientes_confirmar,
            # Expedientes
            "expedientes_incompletos": expedientes_incompletos,
            "lista_expedientes_incompletos": lista_expedientes_incompletos,
            # Alertas
            "total_alertas_rh": total_alertas_rh,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def incapacidades_index(request):
    incapacidades = IncapacidadTrabajador.objects.select_related(
        "trabajador",
        "trabajador__area",
        "trabajador__puesto",
        "registrado_por",
    ).all()

    return render(
        request,
        "recursos_humanos/incapacidades/index.html",
        {
            "incapacidades": incapacidades,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def incapacidad_create(request):
    if request.method == "POST":
        form = IncapacidadTrabajadorForm(request.POST, request.FILES)

        if form.is_valid():
            incapacidad = form.save(commit=False)
            incapacidad.registrado_por = request.user
            incapacidad.save()

            aplicar_incapacidad_a_asistencias(incapacidad)

            return redirect(
                f"/recursos-humanos/incapacidades/{incapacidad.id}/?embed=1"
            )
    else:
        initial = {}

        trabajador_id = request.GET.get("trabajador")

        if trabajador_id:
            initial["trabajador"] = trabajador_id

        form = IncapacidadTrabajadorForm(initial=initial)

    return render(
        request,
        "recursos_humanos/incapacidades/form.html",
        {
            "form": form,
            "titulo": "Registrar incapacidad",
            "modo": "crear",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def incapacidad_detail(request, pk):
    incapacidad = get_object_or_404(
        IncapacidadTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "registrado_por",
        ),
        pk=pk,
    )

    return render(
        request,
        "recursos_humanos/incapacidades/detail.html",
        {
            "incapacidad": incapacidad,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def incapacidad_update(request, pk):
    incapacidad = get_object_or_404(IncapacidadTrabajador, pk=pk)

    if request.method == "POST":
        form = IncapacidadTrabajadorForm(
            request.POST, request.FILES, instance=incapacidad
        )

        if form.is_valid():
            trabajador_anterior = incapacidad.trabajador
            fecha_inicio_anterior = incapacidad.fecha_inicio
            fecha_fin_anterior = incapacidad.fecha_fin

            incapacidad = form.save()

            recalcular_rango_asistencia_trabajador(
                trabajador_anterior, fecha_inicio_anterior, fecha_fin_anterior
            )

            aplicar_incapacidad_a_asistencias(incapacidad)

            return redirect(
                f"/recursos-humanos/incapacidades/{incapacidad.id}/?embed=1"
            )
    else:
        form = IncapacidadTrabajadorForm(instance=incapacidad)

    return render(
        request,
        "recursos_humanos/incapacidades/form.html",
        {
            "form": form,
            "incapacidad": incapacidad,
            "titulo": "Editar incapacidad",
            "modo": "editar",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def incapacidad_cancelar(request, pk):
    incapacidad = get_object_or_404(IncapacidadTrabajador, pk=pk)

    if request.method == "POST":
        trabajador = incapacidad.trabajador
        fecha_inicio = incapacidad.fecha_inicio
        fecha_fin = incapacidad.fecha_fin

        incapacidad.estado = IncapacidadTrabajador.Estado.CANCELADA
        incapacidad.save(update_fields=["estado", "actualizado_en"])

        recalcular_rango_asistencia_trabajador(trabajador, fecha_inicio, fecha_fin)

    return redirect(f"/recursos-humanos/incapacidades/{incapacidad.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
def horarios_index(request):
    horarios = HorarioLaboral.objects.prefetch_related("detalles").all()

    return render(
        request,
        "recursos_humanos/horarios/index.html",
        {
            "horarios": horarios,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def horario_create(request):
    if request.method == "POST":
        form = HorarioLaboralForm(request.POST)

        if form.is_valid():
            horario = form.save()

            dias_default = [
                (1, True, "09:00", "19:00"),
                (2, True, "09:00", "19:00"),
                (3, True, "09:00", "19:00"),
                (4, True, "09:00", "19:00"),
                (5, True, "09:00", "19:00"),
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

            return redirect(f"/recursos-humanos/horarios/{horario.id}/?embed=1")
    else:
        form = HorarioLaboralForm()

    return render(
        request,
        "recursos_humanos/horarios/form.html",
        {
            "form": form,
            "titulo": "Crear horario laboral",
            "modo": "crear",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def horario_detail(request, pk):
    horario = get_object_or_404(
        HorarioLaboral.objects.prefetch_related("detalles", "trabajadores"), pk=pk
    )

    detalles = horario.detalles.all()

    trabajadores = horario.trabajadores.select_related("area", "puesto").order_by(
        "nombre", "apellido_paterno", "apellido_materno"
    )

    return render(
        request,
        "recursos_humanos/horarios/detail.html",
        {
            "horario": horario,
            "detalles": detalles,
            "trabajadores": trabajadores,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def horario_update(request, pk):
    horario = get_object_or_404(HorarioLaboral, pk=pk)

    if request.method == "POST":
        form = HorarioLaboralForm(request.POST, instance=horario)

        if form.is_valid():
            form.save()
            return redirect(f"/recursos-humanos/horarios/{horario.id}/?embed=1")
    else:
        form = HorarioLaboralForm(instance=horario)

    return render(
        request,
        "recursos_humanos/horarios/form.html",
        {
            "form": form,
            "horario": horario,
            "titulo": "Editar horario laboral",
            "modo": "editar",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def horario_detalle_update(request, pk):
    horario = get_object_or_404(
        HorarioLaboral.objects.prefetch_related("detalles"), pk=pk
    )

    detalles = list(horario.detalles.all())

    if request.method == "POST":
        for detalle in detalles:
            prefix = f"dia_{detalle.dia_semana}"

            detalle.labora = request.POST.get(f"{prefix}_labora") == "on"

            hora_entrada = request.POST.get(f"{prefix}_entrada")
            hora_salida = request.POST.get(f"{prefix}_salida")

            detalle.hora_entrada = hora_entrada or None
            detalle.hora_salida = hora_salida or None

            detalle.save()

        return redirect(f"/recursos-humanos/horarios/{horario.id}/?embed=1")

    return render(
        request,
        "recursos_humanos/horarios/detalles_form.html",
        {
            "horario": horario,
            "detalles": detalles,
        },
    )


def queryset_tiene_campo(queryset, campo):
    try:
        queryset.model._meta.get_field(campo)
        return True
    except Exception:
        return False


def filtrar_por_estado_aprobado(queryset):
    """
    Intenta filtrar vacaciones/incapacidades aprobadas si el modelo tiene campo de estado.
    Si no existe campo estado, regresa el queryset completo.
    """
    posibles_campos_estado = [
        "estado",
        "estatus",
        "estado_solicitud",
    ]

    posibles_valores_aprobados = [
        "APROBADA",
        "APROBADO",
        "AUTORIZADA",
        "AUTORIZADO",
        "VALIDADA",
        "VALIDADO",
    ]

    for campo in posibles_campos_estado:
        if queryset_tiene_campo(queryset, campo):
            try:
                return queryset.filter(**{f"{campo}__in": posibles_valores_aprobados})
            except FieldError:
                pass

    return queryset


def existe_registro_en_rango(queryset, fecha):
    """
    Revisa si existe un registro relacionado con el trabajador que cubra una fecha.
    Sirve para vacaciones e incapacidades aunque el modelo use distintos nombres de campos.
    """

    combinaciones_rango = [
        ("fecha_inicio", "fecha_fin"),
        ("fecha_inicial", "fecha_final"),
        ("inicio", "fin"),
        ("desde", "hasta"),
    ]

    for campo_inicio, campo_fin in combinaciones_rango:
        if queryset_tiene_campo(queryset, campo_inicio) and queryset_tiene_campo(
            queryset, campo_fin
        ):
            try:
                return queryset.filter(
                    **{
                        f"{campo_inicio}__lte": fecha,
                        f"{campo_fin}__gte": fecha,
                    }
                ).exists()
            except FieldError:
                pass

    posibles_campos_fecha_unica = [
        "fecha",
        "dia",
        "fecha_permiso",
        "fecha_incapacidad",
        "fecha_vacacion",
    ]

    for campo in posibles_campos_fecha_unica:
        if queryset_tiene_campo(queryset, campo):
            try:
                return queryset.filter(**{campo: fecha}).exists()
            except FieldError:
                pass

    return False


def trabajador_en_vacaciones(trabajador, fecha):
    """
    Usa el related_name detectado en tu modelo:
    trabajador.solicitudes_vacaciones
    """
    if not hasattr(trabajador, "solicitudes_vacaciones"):
        return False

    queryset = trabajador.solicitudes_vacaciones.all()
    queryset = filtrar_por_estado_aprobado(queryset)

    return existe_registro_en_rango(queryset, fecha)


def trabajador_con_incapacidad(trabajador, fecha):
    if not trabajador or not fecha:
        return None

    return (
        IncapacidadTrabajador.objects.filter(
            trabajador=trabajador,
            fecha_inicio__lte=fecha,
            fecha_fin__gte=fecha,
        )
        .exclude(estado=IncapacidadTrabajador.Estado.CANCELADA)
        .first()
    )


def rango_fechas(fecha_inicio, fecha_fin):
    fecha_actual = fecha_inicio

    while fecha_actual <= fecha_fin:
        yield fecha_actual
        fecha_actual += timedelta(days=1)


def trabajador_vigente_en_fecha(trabajador, fecha):
    """
    Valida si un trabajador debe considerarse en asistencias para una fecha.

    Regla:
    - No debe generar ni mostrar falta antes de fecha_ingreso.
    - No debe generar ni mostrar asistencia después de fecha_baja.
    """
    if not trabajador or not fecha:
        return False

    if trabajador.fecha_ingreso and fecha < trabajador.fecha_ingreso:
        return False

    if trabajador.fecha_baja and fecha > trabajador.fecha_baja:
        return False

    return True


def generar_faltas_para_importacion(importacion):
    if not importacion.periodo_inicio or not importacion.periodo_fin:
        raise ValueError("La importación no tiene periodo detectado.")

    trabajadores = (
        Trabajador.objects.select_related("horario_laboral")
        .filter(activo=True)
        .exclude(id_biometrico__isnull=True)
        .exclude(id_biometrico__exact="")
    )

    faltas_generadas = 0
    vacaciones_generadas = 0
    incapacidades_generadas = 0
    omitidos_con_asistencia = 0
    omitidos_descanso = 0
    omitidos_sin_horario = 0
    omitidos_fuera_vigencia = 0

    for trabajador in trabajadores:
        for fecha in rango_fechas(importacion.periodo_inicio, importacion.periodo_fin):

            if not trabajador_vigente_en_fecha(trabajador, fecha):
                omitidos_fuera_vigencia += 1
                continue

            ya_existe = AsistenciaDiaria.objects.filter(
                trabajador=trabajador,
                fecha=fecha,
            ).exists()

            if ya_existe:
                omitidos_con_asistencia += 1
                continue

            if not trabajador.horario_laboral_id:
                omitidos_sin_horario += 1
                continue

            detalle = obtener_detalle_horario_trabajador(trabajador, fecha)

            if not detalle:
                omitidos_sin_horario += 1
                continue

            if not detalle_horario_es_laborable(detalle):
                omitidos_descanso += 1
                continue

            dia_no_laborable = obtener_dia_no_laborable_trabajador(trabajador, fecha)

            if dia_no_laborable:
                estado = "NO_LABORABLE"
                observaciones = f"Día no laborable: {dia_no_laborable.nombre}."

            elif trabajador_en_vacaciones(trabajador, fecha):
                estado = "VACACIONES"
                observaciones = (
                    "El trabajador cuenta con vacaciones registradas para esta fecha."
                )
                vacaciones_generadas += 1

            else:
                incapacidad = trabajador_con_incapacidad(trabajador, fecha)

                if incapacidad:
                    estado = "INCAPACIDAD"
                    observaciones = f"El trabajador cuenta con incapacidad registrada del {incapacidad.fecha_inicio} al {incapacidad.fecha_fin}."
                    incapacidades_generadas += 1
                else:
                    estado = "FALTA"
                    observaciones = (
                        "No se encontró registro biométrico para un día laborable."
                    )
                    faltas_generadas += 1

            AsistenciaDiaria.objects.create(
                importacion=importacion,
                trabajador=trabajador,
                id_biometrico=trabajador.id_biometrico,
                nombre_biometrico=trabajador.nombre_completo,
                departamento_biometrico=(
                    trabajador.area.nombre if trabajador.area else ""
                ),
                cargo_biometrico=trabajador.puesto.nombre if trabajador.puesto else "",
                fecha=fecha,
                cantidad_checadas=0,
                checadas_raw="",
                hora_entrada=None,
                hora_salida=None,
                estado=estado,
                observaciones=observaciones,
            )

    return {
        "faltas_generadas": faltas_generadas,
        "vacaciones_generadas": vacaciones_generadas,
        "incapacidades_generadas": incapacidades_generadas,
        "omitidos_con_asistencia": omitidos_con_asistencia,
        "omitidos_descanso": omitidos_descanso,
        "omitidos_sin_horario": omitidos_sin_horario,
        "omitidos_fuera_vigencia": omitidos_fuera_vigencia,
    }


def obtener_checadas_desde_asistencia(asistencia):
    checadas = []

    if asistencia.hora_entrada:
        checadas.append(asistencia.hora_entrada)

    if asistencia.hora_salida and asistencia.hora_salida != asistencia.hora_entrada:
        checadas.append(asistencia.hora_salida)

    return checadas


def aplicar_incapacidad_a_asistencias(incapacidad):
    """
    Aplica una incapacidad activa a las asistencias del trabajador.

    Regla definida:
    - Incapacidades SÍ cuentan domingos.
    - Incapacidades SÍ cuentan días festivos/no laborables.
    - Tiene prioridad sobre vacaciones y faltas.
    """

    if not incapacidad or not incapacidad.trabajador:
        return {
            "actualizadas": 0,
            "creadas": 0,
            "omitidas": 0,
        }

    if incapacidad.estado == IncapacidadTrabajador.Estado.CANCELADA:
        return {
            "actualizadas": 0,
            "creadas": 0,
            "omitidas": 0,
        }

    trabajador = incapacidad.trabajador

    actualizadas = 0
    creadas = 0
    omitidas = 0

    for fecha in rango_fechas(incapacidad.fecha_inicio, incapacidad.fecha_fin):

        asistencia = AsistenciaDiaria.objects.filter(
            trabajador=trabajador,
            fecha=fecha,
        ).first()

        observaciones = (
            f"El trabajador cuenta con incapacidad registrada "
            f'del {incapacidad.fecha_inicio.strftime("%d/%m/%Y")} '
            f'al {incapacidad.fecha_fin.strftime("%d/%m/%Y")}.'
        )

        if asistencia:
            asistencia.estado = "INCAPACIDAD"
            asistencia.observaciones = observaciones
            asistencia.save(
                update_fields=[
                    "estado",
                    "observaciones",
                ]
            )

            actualizadas += 1

        else:
            AsistenciaDiaria.objects.create(
                importacion=None,
                trabajador=trabajador,
                id_biometrico=trabajador.id_biometrico or "",
                nombre_biometrico=trabajador.nombre_completo,
                departamento_biometrico=(
                    trabajador.area.nombre if trabajador.area else ""
                ),
                cargo_biometrico=trabajador.puesto.nombre if trabajador.puesto else "",
                fecha=fecha,
                cantidad_checadas=0,
                checadas_raw="",
                hora_entrada=None,
                hora_salida=None,
                estado="INCAPACIDAD",
                observaciones=observaciones,
            )

            creadas += 1

    return {
        "actualizadas": actualizadas,
        "creadas": creadas,
        "omitidas": omitidas,
    }


def recalcular_asistencia_trabajador_fecha(trabajador, fecha):
    """
    Recalcula una asistencia específica cuando se edita o cancela una incapacidad.
    """

    if not trabajador or not fecha:
        return None

    incapacidad = trabajador_con_incapacidad(trabajador, fecha)

    if incapacidad:
        asistencia = AsistenciaDiaria.objects.filter(
            trabajador=trabajador,
            fecha=fecha,
        ).first()

        observaciones = (
            f"El trabajador cuenta con incapacidad registrada "
            f'del {incapacidad.fecha_inicio.strftime("%d/%m/%Y")} '
            f'al {incapacidad.fecha_fin.strftime("%d/%m/%Y")}.'
        )

        if asistencia:
            asistencia.estado = "INCAPACIDAD"
            asistencia.observaciones = observaciones
            asistencia.save(update_fields=["estado", "observaciones"])
        else:
            asistencia = AsistenciaDiaria.objects.create(
                importacion=None,
                trabajador=trabajador,
                id_biometrico=trabajador.id_biometrico or "",
                nombre_biometrico=trabajador.nombre_completo,
                departamento_biometrico=(
                    trabajador.area.nombre if trabajador.area else ""
                ),
                cargo_biometrico=trabajador.puesto.nombre if trabajador.puesto else "",
                fecha=fecha,
                cantidad_checadas=0,
                checadas_raw="",
                hora_entrada=None,
                hora_salida=None,
                estado="INCAPACIDAD",
                observaciones=observaciones,
            )

        return asistencia

    asistencia = AsistenciaDiaria.objects.filter(
        trabajador=trabajador,
        fecha=fecha,
    ).first()

    if not trabajador.horario_laboral_id:
        if asistencia:
            asistencia.estado = "SIN_HORARIO"
            asistencia.observaciones = (
                "El trabajador no tiene horario laboral asignado."
            )
            asistencia.save(update_fields=["estado", "observaciones"])
        return asistencia

    detalle = obtener_detalle_horario_trabajador(trabajador, fecha)

    if not detalle:
        if asistencia:
            asistencia.estado = "SIN_HORARIO"
            asistencia.observaciones = (
                "No se encontró detalle de horario laboral para esta fecha."
            )
            asistencia.save(update_fields=["estado", "observaciones"])
        return asistencia

    if not detalle_horario_es_laborable(detalle):
        if asistencia and asistencia.cantidad_checadas == 0:
            asistencia.delete()
            return None

        return asistencia

    dia_no_laborable = obtener_dia_no_laborable_trabajador(trabajador, fecha)

    if dia_no_laborable:
        if asistencia:
            asistencia.estado = "NO_LABORABLE"
            asistencia.observaciones = f"Día no laborable: {dia_no_laborable.nombre}."
            asistencia.save(update_fields=["estado", "observaciones"])
        else:
            asistencia = AsistenciaDiaria.objects.create(
                importacion=None,
                trabajador=trabajador,
                id_biometrico=trabajador.id_biometrico,
                nombre_biometrico=trabajador.nombre_completo,
                departamento_biometrico=(
                    trabajador.area.nombre if trabajador.area else ""
                ),
                cargo_biometrico=trabajador.puesto.nombre if trabajador.puesto else "",
                fecha=fecha,
                cantidad_checadas=0,
                checadas_raw="",
                hora_entrada=None,
                hora_salida=None,
                estado="NO_LABORABLE",
                observaciones=f"Día no laborable: {dia_no_laborable.nombre}.",
            )

        return asistencia

    if trabajador_en_vacaciones(trabajador, fecha):
        estado = "VACACIONES"
        observaciones = (
            "El trabajador cuenta con vacaciones registradas para esta fecha."
        )

    else:
        incapacidad = trabajador_con_incapacidad(trabajador, fecha)

        if incapacidad:
            estado = "INCAPACIDAD"
            observaciones = (
                f"El trabajador cuenta con incapacidad registrada "
                f'del {incapacidad.fecha_inicio.strftime("%d/%m/%Y")} '
                f'al {incapacidad.fecha_fin.strftime("%d/%m/%Y")}.'
            )

        elif asistencia and asistencia.cantidad_checadas > 0:
            checadas = obtener_checadas_desde_asistencia(asistencia)
            resultado = clasificar_asistencia_por_horario(trabajador, fecha, checadas)

            if isinstance(resultado, dict):
                estado = resultado.get("estado", "ERROR")
                observaciones = resultado.get("observaciones", "")
            else:
                estado = resultado[0] if len(resultado) > 0 else "ERROR"
                observaciones = resultado[1] if len(resultado) > 1 else ""

        else:
            estado = "FALTA"
            observaciones = "No se encontró registro biométrico para un día laborable."

    if asistencia:
        asistencia.estado = estado
        asistencia.observaciones = observaciones
        asistencia.save(
            update_fields=[
                "estado",
                "observaciones",
            ]
        )

    else:
        asistencia = AsistenciaDiaria.objects.create(
            importacion=None,
            trabajador=trabajador,
            id_biometrico=trabajador.id_biometrico,
            nombre_biometrico=trabajador.nombre_completo,
            departamento_biometrico=trabajador.area.nombre if trabajador.area else "",
            cargo_biometrico=trabajador.puesto.nombre if trabajador.puesto else "",
            fecha=fecha,
            cantidad_checadas=0,
            checadas_raw="",
            hora_entrada=None,
            hora_salida=None,
            estado=estado,
            observaciones=observaciones,
        )

    return asistencia


def recalcular_rango_asistencia_trabajador(trabajador, fecha_inicio, fecha_fin):
    """
    Recalcula un rango específico de asistencias para un trabajador.
    """

    if not trabajador or not fecha_inicio or not fecha_fin:
        return {
            "recalculadas": 0,
        }

    recalculadas = 0

    for fecha in rango_fechas(fecha_inicio, fecha_fin):
        recalcular_asistencia_trabajador_fecha(trabajador, fecha)
        recalculadas += 1

    return {
        "recalculadas": recalculadas,
    }


@login_required
@permiso_modulo_required("RRHH", "editar")
def horario_toggle_activo(request, pk):
    horario = get_object_or_404(HorarioLaboral, pk=pk)

    if request.method == "POST":
        horario.activo = not horario.activo
        horario.save(update_fields=["activo", "actualizado_en"])

    return redirect(f"/recursos-humanos/horarios/{horario.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
def asistencias_configuracion(request):
    trabajadores = (
        Trabajador.objects.select_related(
            "empresa",
            "area",
            "puesto",
            "horario_laboral",
            "usuario",
        )
        .filter(activo=True)
        .order_by("nombre", "apellido_paterno", "apellido_materno")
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
            pendientes.append("Sin empresa")
            sin_empresa += 1

        if not trabajador.area_id:
            pendientes.append("Sin área")

        if not trabajador.puesto_id:
            pendientes.append("Sin puesto")

        if not trabajador.horario_laboral_id:
            pendientes.append("Sin horario")
            sin_horario += 1

        if not trabajador.id_biometrico:
            pendientes.append("Sin ID biométrico")
            sin_id_biometrico += 1

        if not trabajador.usuario_id:
            sin_usuario += 1

        listo_para_asistencia = (
            trabajador.horario_laboral_id and trabajador.id_biometrico
        )

        if listo_para_asistencia:
            listos_asistencia += 1
        else:
            pendientes_asistencia += 1

        filas.append(
            {
                "trabajador": trabajador,
                "pendientes": pendientes,
                "listo_para_asistencia": listo_para_asistencia,
                "tiene_usuario": bool(trabajador.usuario_id),
            }
        )

    return render(
        request,
        "recursos_humanos/asistencias/configuracion.html",
        {
            "filas": filas,
            "total_trabajadores": total_trabajadores,
            "listos_asistencia": listos_asistencia,
            "pendientes_asistencia": pendientes_asistencia,
            "sin_empresa": sin_empresa,
            "sin_horario": sin_horario,
            "sin_id_biometrico": sin_id_biometrico,
            "sin_usuario": sin_usuario,
        },
    )


def normalizar_texto_excel(valor):
    if valor is None:
        return ""

    return str(valor).strip()


def convertir_fecha_excel(valor):
    if valor is None:
        return None

    if isinstance(valor, datetime):
        return valor.date()

    if isinstance(valor, date):
        return valor

    texto = str(valor).strip()

    formatos = [
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%m/%d/%Y",
    ]

    for formato in formatos:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue

    return None


def convertir_hora_excel(valor):
    if valor is None:
        return None

    if isinstance(valor, datetime):
        return valor.time().replace(microsecond=0)

    if isinstance(valor, time):
        return valor.replace(microsecond=0)

    texto = str(valor).strip()

    formatos = [
        "%H:%M:%S",
        "%H:%M",
    ]

    for formato in formatos:
        try:
            return datetime.strptime(texto, formato).time()
        except ValueError:
            continue

    return None


def extraer_checadas(valor):
    if valor is None:
        return []

    texto = str(valor).strip()

    if not texto:
        return []

    partes = [parte.strip() for parte in texto.split(",") if parte.strip()]
    checadas = []

    for parte in partes:
        hora = convertir_hora_excel(parte)

        if hora:
            checadas.append(hora)

    checadas.sort()

    return checadas


def buscar_fila_encabezados(hoja):
    for numero_fila, fila in enumerate(hoja.iter_rows(values_only=True), start=1):
        valores = [normalizar_texto_excel(celda) for celda in fila]

        if "ID de Empleado" in valores and "Fecha" in valores and "Hora" in valores:
            return numero_fila, valores

    return None, []


def obtener_numero_dia_semana(fecha):
    """
    Python maneja:
    lunes = 0
    martes = 1
    miércoles = 2
    jueves = 3
    viernes = 4
    sábado = 5
    domingo = 6
    """
    return fecha.weekday()


def normalizar_valor_dia_semana(valor, usa_base_uno=True):
    if valor is None:
        return None

    texto = str(valor).strip().upper()

    equivalencias = {
        "LUNES": 0,
        "LUN": 0,
        "MONDAY": 0,
        "MON": 0,
        "MARTES": 1,
        "MAR": 1,
        "TUESDAY": 1,
        "TUE": 1,
        "MIERCOLES": 2,
        "MIÉRCOLES": 2,
        "MIE": 2,
        "MIÉ": 2,
        "WEDNESDAY": 2,
        "WED": 2,
        "JUEVES": 3,
        "JUE": 3,
        "THURSDAY": 3,
        "THU": 3,
        "VIERNES": 4,
        "VIE": 4,
        "FRIDAY": 4,
        "FRI": 4,
        "SABADO": 5,
        "SÁBADO": 5,
        "SAB": 5,
        "SÁB": 5,
        "SATURDAY": 5,
        "SAT": 5,
        "DOMINGO": 6,
        "DOM": 6,
        "SUNDAY": 6,
        "SUN": 6,
    }

    if texto in equivalencias:
        return equivalencias[texto]

    try:
        numero = int(texto)
    except ValueError:
        return None

    # Si la base de datos guarda Lunes=1 ... Domingo=7
    if usa_base_uno:
        if 1 <= numero <= 7:
            return numero - 1

    # Si la base de datos guarda Lunes=0 ... Domingo=6
    if 0 <= numero <= 6:
        return numero

    return None


def obtener_detalle_horario_trabajador(trabajador, fecha):
    if not trabajador or not trabajador.horario_laboral_id or not fecha:
        return None

    dia_objetivo = fecha.weekday()  # lunes=0, martes=1, ..., sábado=5, domingo=6

    detalles = list(
        DetalleHorarioLaboral.objects.filter(
            horario=trabajador.horario_laboral
        ).order_by("dia_semana")
    )

    if not detalles:
        return None

    valores_numericos = []

    for detalle in detalles:
        valor_dia = getattr(detalle, "dia_semana", None)

        try:
            valores_numericos.append(int(valor_dia))
        except (TypeError, ValueError):
            pass

    # Si no existe ningún 0, asumimos que la BD trabaja con Lunes=1 ... Domingo=7
    usa_base_uno = True
    if 0 in valores_numericos:
        usa_base_uno = False

    for detalle in detalles:
        valor_dia = getattr(detalle, "dia_semana", None)
        dia_detalle = normalizar_valor_dia_semana(valor_dia, usa_base_uno=usa_base_uno)

        if dia_detalle == dia_objetivo:
            return detalle

    return None


def detalle_horario_es_laborable(detalle):
    if not detalle:
        return False

    if hasattr(detalle, "labora"):
        return bool(detalle.labora)

    if hasattr(detalle, "es_laborable"):
        return bool(detalle.es_laborable)

    if hasattr(detalle, "laborable"):
        return bool(detalle.laborable)

    if hasattr(detalle, "activo"):
        return bool(detalle.activo)

    if hasattr(detalle, "activa"):
        return bool(detalle.activa)

    return True


def obtener_hora_entrada_detalle(detalle):
    if not detalle:
        return None

    if hasattr(detalle, "hora_entrada"):
        return detalle.hora_entrada

    if hasattr(detalle, "entrada"):
        return detalle.entrada

    return None


def obtener_hora_salida_detalle(detalle):
    if not detalle:
        return None

    if hasattr(detalle, "hora_salida"):
        return detalle.hora_salida

    if hasattr(detalle, "salida"):
        return detalle.salida

    return None


def clasificar_asistencia_por_horario(trabajador, fecha, checadas):
    if not trabajador:
        return (
            "SIN_TRABAJADOR",
            "No se encontró trabajador activo con el ID biométrico.",
        )

    incapacidad = trabajador_con_incapacidad(trabajador, fecha)

    if incapacidad:
        return {
            "estado": "INCAPACIDAD",
            "observaciones": f"El trabajador cuenta con incapacidad registrada del {incapacidad.fecha_inicio} al {incapacidad.fecha_fin}.",
        }

    if not trabajador.horario_laboral_id:
        return "SIN_HORARIO", "El trabajador no tiene horario laboral asignado."

    detalle = obtener_detalle_horario_trabajador(trabajador, fecha)

    if not detalle:
        return "SIN_HORARIO", "No se encontró detalle de horario para este día."

    if not detalle_horario_es_laborable(detalle):
        return "DESCANSO", "El trabajador tiene descanso asignado para este día."

    hora_entrada_esperada = obtener_hora_entrada_detalle(detalle)
    hora_salida_esperada = obtener_hora_salida_detalle(detalle)

    if not hora_entrada_esperada or not hora_salida_esperada:
        return (
            "SIN_HORARIO",
            "El detalle del horario no tiene entrada o salida configurada.",
        )

    if len(checadas) < 2:
        return "REGISTRO_INCOMPLETO", "El registro tiene menos de dos checadas."

    hora_entrada_real = checadas[0]
    hora_salida_real = checadas[-1]

    hora_entrada_real_minuto = hora_entrada_real.replace(second=0, microsecond=0)
    hora_entrada_esperada_minuto = hora_entrada_esperada.replace(
        second=0, microsecond=0
    )

    tiene_retardo = hora_entrada_real_minuto > hora_entrada_esperada_minuto
    tiene_salida_anticipada = hora_salida_real < hora_salida_esperada

    if tiene_retardo and tiene_salida_anticipada:
        return (
            "RETARDO_Y_SALIDA_ANTICIPADA",
            f'Entrada esperada {hora_entrada_esperada.strftime("%H:%M:%S")}, entrada real {hora_entrada_real.strftime("%H:%M:%S")}. '
            f'Salida esperada {hora_salida_esperada.strftime("%H:%M:%S")}, salida real {hora_salida_real.strftime("%H:%M:%S")}.',
        )

    if tiene_retardo:
        return (
            "RETARDO",
            f'Entrada esperada {hora_entrada_esperada.strftime("%H:%M:%S")}, entrada real {hora_entrada_real.strftime("%H:%M:%S")}.',
        )

    if tiene_salida_anticipada:
        return (
            "SALIDA_ANTICIPADA",
            f'Salida esperada {hora_salida_esperada.strftime("%H:%M:%S")}, salida real {hora_salida_real.strftime("%H:%M:%S")}.',
        )

    return (
        "COMPLETA",
        f'Registro completo. Horario esperado {hora_entrada_esperada.strftime("%H:%M:%S")} - {hora_salida_esperada.strftime("%H:%M:%S")}.',
    )


def procesar_excel_asistencia(importacion):
    wb = load_workbook(importacion.archivo.path, data_only=True)
    hoja = wb.active

    fila_encabezado, encabezados = buscar_fila_encabezados(hoja)

    if not fila_encabezado:
        raise ValueError(
            "No se encontró la fila de encabezados. El archivo debe contener ID de Empleado, Fecha y Hora."
        )

    indices = {}

    for indice, encabezado in enumerate(encabezados):
        indices[encabezado] = indice

    columnas_requeridas = [
        "ID de Empleado",
        "Nombre",
        "Apellido",
        "Departamento",
        "Cargo",
        "Fecha",
        "Cantidad de Checadas",
        "Hora",
    ]

    for columna in columnas_requeridas:
        if columna not in indices:
            raise ValueError(f"No se encontró la columna requerida: {columna}")

    total_registros = 0
    registros_procesados = 0
    registros_con_error = 0
    registros_sin_trabajador = 0
    registros_incompletos = 0

    fechas_detectadas = []

    AsistenciaDiaria.objects.filter(importacion=importacion).delete()

    for fila in hoja.iter_rows(min_row=fila_encabezado + 1, values_only=True):
        id_biometrico = normalizar_texto_excel(fila[indices["ID de Empleado"]])
        nombre = normalizar_texto_excel(fila[indices["Nombre"]])
        apellido = normalizar_texto_excel(fila[indices["Apellido"]])
        departamento = normalizar_texto_excel(fila[indices["Departamento"]])
        cargo = normalizar_texto_excel(fila[indices["Cargo"]])
        fecha = convertir_fecha_excel(fila[indices["Fecha"]])
        cantidad_checadas_raw = fila[indices["Cantidad de Checadas"]]
        checadas_raw = normalizar_texto_excel(fila[indices["Hora"]])

        if not id_biometrico and not fecha and not checadas_raw:
            continue

        total_registros += 1

        nombre_biometrico = f"{nombre} {apellido}".strip()

        if fecha:
            fechas_detectadas.append(fecha)

        try:
            cantidad_checadas = int(cantidad_checadas_raw or 0)
        except (TypeError, ValueError):
            cantidad_checadas = 0

        checadas = extraer_checadas(checadas_raw)

        trabajador = None
        estado = "ERROR"
        observaciones = ""

        trabajadores_match = Trabajador.objects.filter(
            id_biometrico=id_biometrico, activo=True
        )

        if trabajadores_match.count() > 1:
            estado = "DUPLICADO"
            observaciones = (
                f"Hay más de un trabajador activo con el ID biométrico {id_biometrico}."
            )
            registros_con_error += 1

        elif not trabajadores_match.exists():
            estado = "SIN_TRABAJADOR"
            observaciones = (
                f"No se encontró trabajador activo con ID biométrico {id_biometrico}."
            )
            registros_sin_trabajador += 1
            registros_con_error += 1

        else:
            trabajador = trabajadores_match.first()

            if not trabajador_vigente_en_fecha(trabajador, fecha):
                estado = "SIN_TRABAJADOR"
                observaciones = (
                    f"El ID biométrico pertenece a {trabajador.nombre_completo}, "
                    f'pero la fecha {fecha.strftime("%d/%m/%Y")} está fuera de su vigencia laboral.'
                )
                trabajador = None
                registros_sin_trabajador += 1
                registros_con_error += 1

            else:
                estado, observaciones = clasificar_asistencia_por_horario(
                    trabajador=trabajador, fecha=fecha, checadas=checadas
                )

                if estado == "REGISTRO_INCOMPLETO":
                    registros_incompletos += 1

                elif estado in ["SIN_HORARIO", "ERROR"]:
                    registros_con_error += 1

                elif estado in [
                    "COMPLETA",
                    "RETARDO",
                    "SALIDA_ANTICIPADA",
                    "RETARDO_Y_SALIDA_ANTICIPADA",
                    "DESCANSO",
                ]:
                    registros_procesados += 1

        hora_entrada = checadas[0] if checadas else None
        hora_salida = checadas[-1] if len(checadas) >= 2 else None

        AsistenciaDiaria.objects.create(
            importacion=importacion,
            trabajador=trabajador,
            id_biometrico=id_biometrico,
            nombre_biometrico=nombre_biometrico,
            departamento_biometrico=departamento,
            cargo_biometrico=cargo,
            fecha=fecha if fecha else date.today(),
            cantidad_checadas=cantidad_checadas if cantidad_checadas else len(checadas),
            checadas_raw=checadas_raw,
            hora_entrada=hora_entrada,
            hora_salida=hora_salida,
            estado=estado,
            observaciones=observaciones,
        )

    importacion.total_registros = total_registros
    importacion.registros_procesados = registros_procesados
    importacion.registros_con_error = registros_con_error
    importacion.registros_sin_trabajador = registros_sin_trabajador
    importacion.registros_incompletos = registros_incompletos

    if fechas_detectadas:
        importacion.periodo_inicio = min(fechas_detectadas)
        importacion.periodo_fin = max(fechas_detectadas)

    if registros_con_error > 0:
        importacion.estado = "CON_ERRORES"
    else:
        importacion.estado = "PROCESADO"

    importacion.save()


@login_required
@permiso_modulo_required("RRHH", "ver")
def asistencias_importaciones(request):
    importaciones = ImportacionAsistencia.objects.select_related(
        "usuario_importo"
    ).all()

    return render(
        request,
        "recursos_humanos/asistencias/importaciones.html",
        {
            "importaciones": importaciones,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def asistencias_importar_excel(request):
    if request.method == "POST":
        form = ImportacionAsistenciaForm(request.POST, request.FILES)

        if form.is_valid():
            try:
                with transaction.atomic():
                    importacion = form.save(commit=False)
                    importacion.nombre_archivo_original = request.FILES["archivo"].name
                    importacion.usuario_importo = request.user
                    importacion.estado = "PENDIENTE"
                    importacion.save()

                    procesar_excel_asistencia(importacion)
                    resultado_faltas = generar_faltas_para_importacion(importacion)
                    resultado_automaticos = aplicar_estados_automaticos_a_importacion(
                        importacion
                    )

                    observaciones_actuales = importacion.observaciones or ""

                    importacion.observaciones = (
                        f"{observaciones_actuales}\n"
                        f'Faltas generadas: {resultado_faltas["faltas_generadas"]}. '
                        f'Vacaciones generadas: {resultado_faltas["vacaciones_generadas"]}. '
                        f'Incapacidades generadas: {resultado_faltas["incapacidades_generadas"]}. '
                        f"Estados automáticos aplicados: "
                        f'{resultado_automaticos["total_actualizadas"]} de '
                        f'{resultado_automaticos["total_revisadas"]} asistencias revisadas.'
                    ).strip()

                    importacion.save(update_fields=["observaciones"])

                messages.success(
                    request,
                    "El archivo de asistencia fue importado y las faltas fueron generadas correctamente.",
                )
                return redirect(
                    "recursos_humanos:asistencias_importacion_detalle", importacion.id
                )

            except Exception as error:
                messages.error(request, f"No se pudo procesar el archivo: {error}")

    else:
        form = ImportacionAsistenciaForm()

    return render(
        request,
        "recursos_humanos/asistencias/importar_excel.html",
        {
            "form": form,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def asistencias_importacion_detalle(request, pk):
    importacion = get_object_or_404(ImportacionAsistencia, pk=pk)

    asistencias = importacion.asistencias.select_related(
        "trabajador",
        "trabajador__empresa",
        "trabajador__area",
        "trabajador__puesto",
        "trabajador__horario_laboral",
    ).order_by(
        "fecha",
        "trabajador__nombre",
        "trabajador__apellido_paterno",
        "trabajador__apellido_materno",
        "nombre_biometrico",
    )

    dias_semana = {
        0: "Lunes",
        1: "Martes",
        2: "Miércoles",
        3: "Jueves",
        4: "Viernes",
        5: "Sábado",
        6: "Domingo",
    }

    meses = {
        1: "enero",
        2: "febrero",
        3: "marzo",
        4: "abril",
        5: "mayo",
        6: "junio",
        7: "julio",
        8: "agosto",
        9: "septiembre",
        10: "octubre",
        11: "noviembre",
        12: "diciembre",
    }

    asistencias_por_dia = []

    fecha_actual = None
    grupo_actual = None

    for asistencia in asistencias:
        if asistencia.fecha != fecha_actual:
            fecha_actual = asistencia.fecha

            grupo_actual = {
                "fecha": fecha_actual,
                "fecha_larga": f"{dias_semana[fecha_actual.weekday()]} {fecha_actual.day} de {meses[fecha_actual.month]} de {fecha_actual.year}",
                "fecha_corta": fecha_actual.strftime("%d/%m/%Y"),
                "asistencias": [],
                "total": 0,
                "completas": 0,
                "pendientes": 0,
                "errores": 0,
            }

            asistencias_por_dia.append(grupo_actual)

        grupo_actual["asistencias"].append(asistencia)
        grupo_actual["total"] += 1

        if asistencia.estado in [
            "COMPLETA",
            "DESCANSO",
            "VACACIONES",
            "INCAPACIDAD",
            "NO_LABORABLE",
        ]:
            grupo_actual["completas"] += 1
        elif asistencia.estado in [
            "RETARDO",
            "SALIDA_ANTICIPADA",
            "RETARDO_Y_SALIDA_ANTICIPADA",
            "REGISTRO_INCOMPLETO",
            "SIN_HORARIO",
        ]:
            grupo_actual["pendientes"] += 1
        else:
            grupo_actual["errores"] += 1

    return render(
        request,
        "recursos_humanos/asistencias/importacion_detalle.html",
        {
            "importacion": importacion,
            "asistencias_por_dia": asistencias_por_dia,
        },
    )


ESTADOS_INCIDENCIA_NOMINA = [
    "FALTA",
    "RETARDO",
    "SALIDA_ANTICIPADA",
    "RETARDO_Y_SALIDA_ANTICIPADA",
    "REGISTRO_INCOMPLETO",
    "INCAPACIDAD",
    "VACACIONES",
]


@login_required
@permiso_modulo_required("RRHH", "ver")
def asistencias_diarias(request):
    fecha_inicio = request.GET.get("fecha_inicio", "").strip()
    fecha_fin = request.GET.get("fecha_fin", "").strip()
    trabajador_id = request.GET.get("trabajador", "").strip()
    empresa_id = request.GET.get("empresa", "").strip()
    area_id = request.GET.get("area", "").strip()
    estados = request.GET.getlist("estado")
    estados = [estado.strip() for estado in estados if estado.strip()]
    busqueda = request.GET.get("q", "").strip()

    asistencias = AsistenciaDiaria.objects.select_related(
        "trabajador",
        "trabajador__empresa",
        "trabajador__area",
        "trabajador__puesto",
        "trabajador__horario_laboral",
        "importacion",
    ).order_by(
        "fecha",
        "trabajador__nombre",
        "trabajador__apellido_paterno",
        "trabajador__apellido_materno",
        "nombre_biometrico",
    )
    asistencias = asistencias.filter(
        Q(trabajador__isnull=True)
        | (
            (
                Q(trabajador__fecha_ingreso__isnull=True)
                | Q(fecha__gte=F("trabajador__fecha_ingreso"))
            )
            & (
                Q(trabajador__fecha_baja__isnull=True)
                | Q(fecha__lte=F("trabajador__fecha_baja"))
            )
        )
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

    if estados:
        asistencias = asistencias.filter(estado__in=estados)

    if busqueda:
        asistencias = asistencias.filter(
            Q(trabajador__nombre__icontains=busqueda)
            | Q(trabajador__apellido_paterno__icontains=busqueda)
            | Q(trabajador__apellido_materno__icontains=busqueda)
            | Q(nombre_biometrico__icontains=busqueda)
            | Q(id_biometrico__icontains=busqueda)
            | Q(departamento_biometrico__icontains=busqueda)
            | Q(cargo_biometrico__icontains=busqueda)
        )

    total_registros = asistencias.count()
    total_completas = asistencias.filter(estado="COMPLETA").count()
    total_incompletas = asistencias.filter(estado="REGISTRO_INCOMPLETO").count()
    total_retardos = asistencias.filter(estado="RETARDO").count()
    total_salidas_anticipadas = asistencias.filter(estado="SALIDA_ANTICIPADA").count()
    total_retardo_salida = asistencias.filter(
        estado="RETARDO_Y_SALIDA_ANTICIPADA"
    ).count()
    total_sin_trabajador = asistencias.filter(estado="SIN_TRABAJADOR").count()
    total_sin_horario = asistencias.filter(estado="SIN_HORARIO").count()
    total_errores = asistencias.exclude(
        estado__in=["COMPLETA", "REGISTRO_INCOMPLETO", "SIN_HORARIO", "NO_LABORABLE"]
    ).count()

    dias_semana = {
        0: "Lunes",
        1: "Martes",
        2: "Miércoles",
        3: "Jueves",
        4: "Viernes",
        5: "Sábado",
        6: "Domingo",
    }

    meses = {
        1: "enero",
        2: "febrero",
        3: "marzo",
        4: "abril",
        5: "mayo",
        6: "junio",
        7: "julio",
        8: "agosto",
        9: "septiembre",
        10: "octubre",
        11: "noviembre",
        12: "diciembre",
    }

    asistencias_por_dia = []
    fecha_actual = None
    grupo_actual = None

    for asistencia in asistencias:
        if asistencia.fecha != fecha_actual:
            fecha_actual = asistencia.fecha

            grupo_actual = {
                "fecha": fecha_actual,
                "fecha_larga": f"{dias_semana[fecha_actual.weekday()]} {fecha_actual.day} de {meses[fecha_actual.month]} de {fecha_actual.year}",
                "fecha_corta": fecha_actual.strftime("%d/%m/%Y"),
                "asistencias": [],
                "total": 0,
                "completas": 0,
                "pendientes": 0,
                "errores": 0,
            }

            asistencias_por_dia.append(grupo_actual)

        grupo_actual["asistencias"].append(asistencia)
        grupo_actual["total"] += 1

        if asistencia.estado in [
            "COMPLETA",
            "DESCANSO",
            "VACACIONES",
            "INCAPACIDAD",
            "NO_LABORABLE",
        ]:
            grupo_actual["completas"] += 1
        elif asistencia.estado in [
            "RETARDO",
            "SALIDA_ANTICIPADA",
            "RETARDO_Y_SALIDA_ANTICIPADA",
            "REGISTRO_INCOMPLETO",
            "SIN_HORARIO",
        ]:
            grupo_actual["pendientes"] += 1
        else:
            grupo_actual["errores"] += 1

    trabajadores = Trabajador.objects.filter(activo=True).order_by(
        "nombre", "apellido_paterno", "apellido_materno"
    )

    empresas = Empresa.objects.filter(activa=True).order_by("nombre_comercial")

    areas = Area.objects.filter(activa=True).order_by("nombre")

    return render(
        request,
        "recursos_humanos/asistencias/asistencias_diarias.html",
        {
            "asistencias_por_dia": asistencias_por_dia,
            "trabajadores": trabajadores,
            "empresas": empresas,
            "areas": areas,
            "estado_choices": AsistenciaDiaria.ESTADO_CHOICES,
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,
            "trabajador_id": trabajador_id,
            "empresa_id": empresa_id,
            "area_id": area_id,
            "estados_actuales": estados,
            "estados_incidencia_nomina": ESTADOS_INCIDENCIA_NOMINA,
            "busqueda": busqueda,
            "total_registros": total_registros,
            "total_completas": total_completas,
            "total_incompletas": total_incompletas,
            "total_sin_trabajador": total_sin_trabajador,
            "total_sin_horario": total_sin_horario,
            "total_errores": total_errores,
            "total_retardos": total_retardos,
            "total_salidas_anticipadas": total_salidas_anticipadas,
            "total_retardo_salida": total_retardo_salida,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def asistencias_reprocesar_importacion(request, pk):
    importacion = get_object_or_404(ImportacionAsistencia, pk=pk)

    if request.method != "POST":
        messages.error(
            request,
            "La importación solo se puede reprocesar desde el botón correspondiente.",
        )
        return redirect(
            "recursos_humanos:asistencias_importacion_detalle", pk=importacion.id
        )

    try:
        with transaction.atomic():
            importacion.estado = "PENDIENTE"
            importacion.total_registros = 0
            importacion.registros_procesados = 0
            importacion.registros_con_error = 0
            importacion.registros_sin_trabajador = 0
            importacion.registros_incompletos = 0
            importacion.observaciones = ""
            importacion.save()

            procesar_excel_asistencia(importacion)
            resultado_faltas = generar_faltas_para_importacion(importacion)
            resultado_automaticos = aplicar_estados_automaticos_a_importacion(
                importacion
            )

            observaciones_actuales = importacion.observaciones or ""

            importacion.observaciones = (
                f"{observaciones_actuales}\n"
                f'Faltas generadas: {resultado_faltas["faltas_generadas"]}. '
                f'Vacaciones generadas: {resultado_faltas["vacaciones_generadas"]}. '
                f'Incapacidades generadas: {resultado_faltas["incapacidades_generadas"]}. '
                f"Estados automáticos aplicados: "
                f'{resultado_automaticos["total_actualizadas"]} de '
                f'{resultado_automaticos["total_revisadas"]} asistencias revisadas.'
            ).strip()

            importacion.save(update_fields=["observaciones"])

        messages.success(request, "La importación fue reprocesada correctamente.")
    except Exception as error:
        importacion.estado = "FALLIDO"
        importacion.observaciones = str(error)
        importacion.save()

        messages.error(request, f"No se pudo reprocesar la importación: {error}")

    return redirect(
        "recursos_humanos:asistencias_importacion_detalle", pk=importacion.id
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def asistencias_generar_faltas_importacion(request, pk):
    importacion = get_object_or_404(ImportacionAsistencia, pk=pk)

    if request.method != "POST":
        messages.error(
            request, "Las faltas solo se pueden generar desde el botón correspondiente."
        )
        return redirect(
            "recursos_humanos:asistencias_importacion_detalle", pk=importacion.id
        )

    try:
        with transaction.atomic():
            AsistenciaDiaria.objects.filter(
                importacion=importacion,
                estado__in=["FALTA", "VACACIONES", "INCAPACIDAD"],
            ).delete()

            resultado = generar_faltas_para_importacion(importacion)
            resultado_automaticos = aplicar_estados_automaticos_a_importacion(
                importacion
            )

        messages.success(
            request,
            f"Proceso terminado. "
            f"Faltas: {resultado['faltas_generadas']}, "
            f"Vacaciones: {resultado['vacaciones_generadas']}, "
            f"Incapacidades: {resultado['incapacidades_generadas']}. "
            f"Estados automáticos aplicados: "
            f"{resultado_automaticos['total_actualizadas']} de "
            f"{resultado_automaticos['total_revisadas']} revisadas.",
        )

    except Exception as error:
        messages.error(request, f"No se pudieron generar faltas: {error}")

    return redirect(
        "recursos_humanos:asistencias_importacion_detalle", pk=importacion.id
    )


def obtener_dia_no_laborable_trabajador(trabajador, fecha):
    if not trabajador or not fecha:
        return None

    dias = (
        DiaNoLaborable.objects.filter(
            activo=True,
            fecha_inicio__lte=fecha,
            fecha_fin__gte=fecha,
        )
        .filter(Q(empresa__isnull=True) | Q(empresa=trabajador.empresa))
        .order_by("empresa", "fecha_inicio")
    )

    return dias.first()


@login_required
@permiso_modulo_required("RRHH", "ver")
def dias_no_laborables(request):
    busqueda = request.GET.get("q", "").strip()
    tipo = request.GET.get("tipo", "").strip()
    empresa_id = request.GET.get("empresa", "").strip()
    estado = request.GET.get("estado", "").strip()

    dias = DiaNoLaborable.objects.select_related("empresa").all()

    if busqueda:
        dias = dias.filter(
            Q(nombre__icontains=busqueda)
            | Q(referencia__icontains=busqueda)
            | Q(observaciones__icontains=busqueda)
        )

    if tipo:
        dias = dias.filter(tipo=tipo)

    if empresa_id:
        if empresa_id == "TODAS":
            dias = dias.filter(empresa__isnull=True)
        else:
            dias = dias.filter(empresa_id=empresa_id)

    if estado == "ACTIVO":
        dias = dias.filter(activo=True)
    elif estado == "INACTIVO":
        dias = dias.filter(activo=False)

    total_dias = dias.count()
    total_activos = dias.filter(activo=True).count()
    total_memorandum = dias.filter(tipo="MEMORANDUM_INTERNO").count()
    total_festivos = dias.filter(tipo="FESTIVO_OFICIAL").count()

    empresas = Empresa.objects.filter(activa=True).order_by("nombre_comercial")

    return render(
        request,
        "recursos_humanos/asistencias/dias_no_laborables.html",
        {
            "dias": dias,
            "empresas": empresas,
            "tipo_choices": DiaNoLaborable.TIPO_CHOICES,
            "busqueda": busqueda,
            "tipo_actual": tipo,
            "empresa_id": empresa_id,
            "estado_actual": estado,
            "total_dias": total_dias,
            "total_activos": total_activos,
            "total_memorandum": total_memorandum,
            "total_festivos": total_festivos,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def dia_no_laborable_create(request):
    if request.method == "POST":
        form = DiaNoLaborableForm(request.POST)

        if form.is_valid():
            dia = form.save()
            messages.success(request, "Día no laborable registrado correctamente.")
            return redirect("recursos_humanos:dia_no_laborable_detail", pk=dia.id)
    else:
        form = DiaNoLaborableForm()

    return render(
        request,
        "recursos_humanos/asistencias/dia_no_laborable_form.html",
        {
            "form": form,
            "titulo": "Nuevo día no laborable",
            "modo": "crear",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def dia_no_laborable_detail(request, pk):
    dia = get_object_or_404(DiaNoLaborable.objects.select_related("empresa"), pk=pk)

    asistencias_afectadas = AsistenciaDiaria.objects.select_related(
        "trabajador",
        "trabajador__empresa",
        "trabajador__area",
    ).filter(
        estado="NO_LABORABLE",
        fecha__gte=dia.fecha_inicio,
        fecha__lte=dia.fecha_fin,
    )

    if dia.empresa_id:
        asistencias_afectadas = asistencias_afectadas.filter(
            trabajador__empresa_id=dia.empresa_id
        )

    total_afectadas = asistencias_afectadas.count()

    return render(
        request,
        "recursos_humanos/asistencias/dia_no_laborable_detail.html",
        {
            "dia": dia,
            "asistencias_afectadas": asistencias_afectadas[:50],
            "total_afectadas": total_afectadas,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def dia_no_laborable_update(request, pk):
    dia = get_object_or_404(DiaNoLaborable, pk=pk)

    if request.method == "POST":
        form = DiaNoLaborableForm(request.POST, instance=dia)

        if form.is_valid():
            form.save()
            messages.success(request, "Día no laborable actualizado correctamente.")
            return redirect("recursos_humanos:dia_no_laborable_detail", pk=dia.id)
    else:
        form = DiaNoLaborableForm(instance=dia)

    return render(
        request,
        "recursos_humanos/asistencias/dia_no_laborable_form.html",
        {
            "form": form,
            "titulo": "Editar día no laborable",
            "modo": "editar",
            "dia": dia,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def dia_no_laborable_toggle(request, pk):
    dia = get_object_or_404(DiaNoLaborable, pk=pk)

    dia.activo = not dia.activo
    dia.save(update_fields=["activo", "actualizado_en"])

    if dia.activo:
        messages.success(request, "Día no laborable activado correctamente.")
    else:
        messages.warning(request, "Día no laborable desactivado correctamente.")

    return redirect("recursos_humanos:dias_no_laborables")


def obtener_nombre_dia(fecha):
    dias = {
        0: "Lunes",
        1: "Martes",
        2: "Miércoles",
        3: "Jueves",
        4: "Viernes",
        5: "Sábado",
        6: "Domingo",
    }

    return dias.get(fecha.weekday(), "")


def obtener_accion_sugerida_asistencia(asistencia):
    acciones = {
        "FALTA": "Verificar justificante o ausencia.",
        "RETARDO": "Revisar tolerancia o justificar llegada.",
        "SALIDA_ANTICIPADA": "Confirmar autorización de salida.",
        "RETARDO_Y_SALIDA_ANTICIPADA": "Revisar llegada tarde y salida anticipada.",
        "REGISTRO_INCOMPLETO": "Revisar checada faltante.",
        "SIN_TRABAJADOR": "Vincular ID biométrico con trabajador.",
        "SIN_HORARIO": "Asignar horario laboral al trabajador.",
        "ERROR": "Revisar registro de importación.",
    }

    return acciones.get(asistencia.estado, "")


def obtener_asistencias_filtradas(request):
    fecha_inicio = request.GET.get("fecha_inicio", "").strip()
    fecha_fin = request.GET.get("fecha_fin", "").strip()
    trabajador_id = request.GET.get("trabajador", "").strip()
    empresa_id = request.GET.get("empresa", "").strip()
    area_id = request.GET.get("area", "").strip()
    estados = request.GET.getlist("estado")
    estados = [estado.strip() for estado in estados if estado.strip()]
    busqueda = request.GET.get("q", "").strip()

    asistencias = AsistenciaDiaria.objects.select_related(
        "trabajador",
        "trabajador__empresa",
        "trabajador__area",
        "trabajador__puesto",
        "trabajador__horario_laboral",
        "importacion",
    ).order_by(
        "fecha",
        "trabajador__empresa__nombre_comercial",
        "trabajador__area__nombre",
        "trabajador__nombre",
        "trabajador__apellido_paterno",
        "trabajador__apellido_materno",
        "nombre_biometrico",
    )
    asistencias = asistencias.filter(
        Q(trabajador__isnull=True)
        | (
            (
                Q(trabajador__fecha_ingreso__isnull=True)
                | Q(fecha__gte=F("trabajador__fecha_ingreso"))
            )
            & (
                Q(trabajador__fecha_baja__isnull=True)
                | Q(fecha__lte=F("trabajador__fecha_baja"))
            )
        )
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

    if estados:
        asistencias = asistencias.filter(estado__in=estados)

    if busqueda:
        asistencias = asistencias.filter(
            Q(trabajador__nombre__icontains=busqueda)
            | Q(trabajador__apellido_paterno__icontains=busqueda)
            | Q(trabajador__apellido_materno__icontains=busqueda)
            | Q(nombre_biometrico__icontains=busqueda)
            | Q(id_biometrico__icontains=busqueda)
            | Q(departamento_biometrico__icontains=busqueda)
            | Q(cargo_biometrico__icontains=busqueda)
        )

    filtros = {
        "fecha_inicio": fecha_inicio or "Todas",
        "fecha_fin": fecha_fin or "Todas",
        "trabajador_id": trabajador_id or "Todos",
        "empresa_id": empresa_id or "Todas",
        "area_id": area_id or "Todas",
        "estado": ", ".join(estados) if estados else "Todos",
        "busqueda": busqueda or "Sin búsqueda",
    }

    return asistencias, filtros


@login_required
@permiso_modulo_required("RRHH", "ver")
def asistencias_diarias_exportar_excel(request):
    asistencias, filtros = obtener_asistencias_filtradas(request)

    wb = Workbook()

    ws_resumen = wb.active
    ws_resumen.title = "Resumen"

    ws_detalle = wb.create_sheet("Detalle de asistencias")
    ws_incidencias = wb.create_sheet("Incidencias")

    azul = "071F73"
    azul_medio = "1764FF"
    azul_suave = "EAF2FF"
    gris_suave = "F2F4F7"
    gris_texto = "667085"
    blanco = "FFFFFF"
    verde = "D1FADF"
    rojo = "FEE4E2"
    amarillo = "FEF0C7"
    naranja = "FEDF89"
    gris = "EAECF0"
    morado = "E9D7FE"

    thin = Side(style="thin", color="D0D5DD")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    header_fill = PatternFill("solid", fgColor=azul)
    header_font = Font(color=blanco, bold=True)
    title_font = Font(color=azul, bold=True, size=16)
    subtitle_font = Font(color=gris_texto, size=11)

    estado_colores = {
        "COMPLETA": verde,
        "FALTA": rojo,
        "RETARDO": amarillo,
        "SALIDA_ANTICIPADA": naranja,
        "RETARDO_Y_SALIDA_ANTICIPADA": naranja,
        "REGISTRO_INCOMPLETO": amarillo,
        "INCAPACIDAD": gris,
        "VACACIONES": azul_suave,
        "NO_LABORABLE": gris,
        "DESCANSO": gris,
        "SIN_TRABAJADOR": morado,
        "SIN_HORARIO": amarillo,
        "ERROR": rojo,
    }

    # =========================
    # HOJA 1: RESUMEN
    # =========================
    ws_resumen["A1"] = "Reporte de asistencias"
    ws_resumen["A1"].font = title_font

    ws_resumen["A2"] = "Sistema de Planeación de Recursos Empresariales"
    ws_resumen["A2"].font = subtitle_font

    generado = timezone.localtime()

    datos_reporte = [
        ("Generado por", request.user.get_full_name() or request.user.username),
        ("Fecha de generación", generado.strftime("%d/%m/%Y %H:%M")),
        ("Fecha inicio", filtros["fecha_inicio"]),
        ("Fecha fin", filtros["fecha_fin"]),
        ("Trabajador", filtros["trabajador_id"]),
        ("Empresa", filtros["empresa_id"]),
        ("Área", filtros["area_id"]),
        ("Estado", filtros["estado"]),
        ("Búsqueda", filtros["busqueda"]),
    ]

    fila = 4
    for etiqueta, valor in datos_reporte:
        ws_resumen[f"A{fila}"] = etiqueta
        ws_resumen[f"B{fila}"] = valor
        ws_resumen[f"A{fila}"].font = Font(bold=True, color=azul)
        fila += 1

    total_registros = asistencias.count()

    resumen_estados = [
        ("Total registros", total_registros),
        ("Completas", asistencias.filter(estado="COMPLETA").count()),
        ("Faltas", asistencias.filter(estado="FALTA").count()),
        ("Retardos", asistencias.filter(estado="RETARDO").count()),
        ("Salidas anticipadas", asistencias.filter(estado="SALIDA_ANTICIPADA").count()),
        (
            "Retardo + salida anticipada",
            asistencias.filter(estado="RETARDO_Y_SALIDA_ANTICIPADA").count(),
        ),
        (
            "Registros incompletos",
            asistencias.filter(estado="REGISTRO_INCOMPLETO").count(),
        ),
        ("Incapacidades", asistencias.filter(estado="INCAPACIDAD").count()),
        ("Vacaciones", asistencias.filter(estado="VACACIONES").count()),
        ("Días no laborables", asistencias.filter(estado="NO_LABORABLE").count()),
        ("Sin trabajador", asistencias.filter(estado="SIN_TRABAJADOR").count()),
        ("Sin horario", asistencias.filter(estado="SIN_HORARIO").count()),
        ("Errores", asistencias.filter(estado="ERROR").count()),
    ]

    fila += 2
    ws_resumen[f"A{fila}"] = "Indicador"
    ws_resumen[f"B{fila}"] = "Total"

    for cell in ws_resumen[fila]:
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center")

    fila += 1

    for indicador, total in resumen_estados:
        ws_resumen[f"A{fila}"] = indicador
        ws_resumen[f"B{fila}"] = total

        ws_resumen[f"A{fila}"].border = border
        ws_resumen[f"B{fila}"].border = border

        ws_resumen[f"B{fila}"].alignment = Alignment(horizontal="center")

        fila += 1

    ws_resumen.column_dimensions["A"].width = 34
    ws_resumen.column_dimensions["B"].width = 22

    # =========================
    # HOJA 2: DETALLE
    # =========================
    headers_detalle = [
        "Fecha",
        "Día",
        "ID biométrico",
        "Trabajador",
        "Empresa",
        "Área",
        "Puesto",
        "Horario laboral",
        "Hora entrada",
        "Hora salida",
        "Cantidad checadas",
        "Estado",
        "Observaciones",
        "Archivo importado",
        "Fecha importación",
    ]

    ws_detalle.append(headers_detalle)

    for col in range(1, len(headers_detalle) + 1):
        cell = ws_detalle.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for asistencia in asistencias:
        trabajador = asistencia.trabajador

        empresa = ""
        area = ""
        puesto = ""
        horario = ""

        if trabajador:
            empresa = trabajador.empresa.nombre_comercial if trabajador.empresa else ""
            area = trabajador.area.nombre if trabajador.area else ""
            puesto = trabajador.puesto.nombre if trabajador.puesto else ""
            horario = (
                trabajador.horario_laboral.nombre if trabajador.horario_laboral else ""
            )

        trabajador_nombre = (
            trabajador.nombre_completo if trabajador else asistencia.nombre_biometrico
        )

        archivo = ""
        fecha_importacion = ""

        if asistencia.importacion:
            archivo = asistencia.importacion.nombre_archivo_original
            if asistencia.importacion.fecha_importacion:
                fecha_importacion = timezone.localtime(
                    asistencia.importacion.fecha_importacion
                ).strftime("%d/%m/%Y %H:%M")

        ws_detalle.append(
            [
                asistencia.fecha.strftime("%d/%m/%Y") if asistencia.fecha else "",
                obtener_nombre_dia(asistencia.fecha) if asistencia.fecha else "",
                asistencia.id_biometrico,
                trabajador_nombre,
                empresa,
                area,
                puesto,
                horario,
                (
                    asistencia.hora_entrada.strftime("%H:%M:%S")
                    if asistencia.hora_entrada
                    else ""
                ),
                (
                    asistencia.hora_salida.strftime("%H:%M:%S")
                    if asistencia.hora_salida
                    else ""
                ),
                asistencia.cantidad_checadas,
                asistencia.get_estado_display(),
                asistencia.observaciones or "",
                archivo,
                fecha_importacion,
            ]
        )

        fila_actual = ws_detalle.max_row
        estado_fill = PatternFill(
            "solid", fgColor=estado_colores.get(asistencia.estado, gris_suave)
        )

        for col in range(1, len(headers_detalle) + 1):
            cell = ws_detalle.cell(row=fila_actual, column=col)
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True)

        ws_detalle.cell(row=fila_actual, column=12).fill = estado_fill
        ws_detalle.cell(row=fila_actual, column=12).font = Font(bold=True, color=azul)

    ws_detalle.freeze_panes = "A2"
    ws_detalle.auto_filter.ref = ws_detalle.dimensions

    widths_detalle = {
        "A": 14,
        "B": 14,
        "C": 14,
        "D": 34,
        "E": 18,
        "F": 22,
        "G": 24,
        "H": 24,
        "I": 14,
        "J": 14,
        "K": 18,
        "L": 26,
        "M": 48,
        "N": 32,
        "O": 20,
    }

    for col, width in widths_detalle.items():
        ws_detalle.column_dimensions[col].width = width

    # =========================
    # HOJA 3: INCIDENCIAS
    # =========================
    estados_incidencia = ESTADOS_INCIDENCIA_NOMINA

    headers_incidencias = [
        "Fecha",
        "Día",
        "ID biométrico",
        "Trabajador",
        "Empresa",
        "Área",
        "Estado",
        "Entrada",
        "Salida",
        "Observaciones",
        "Acción sugerida",
    ]

    ws_incidencias.append(headers_incidencias)

    for col in range(1, len(headers_incidencias) + 1):
        cell = ws_incidencias.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    incidencias = asistencias.filter(estado__in=estados_incidencia)

    for asistencia in incidencias:
        trabajador = asistencia.trabajador

        empresa = ""
        area = ""

        if trabajador:
            empresa = trabajador.empresa.nombre_comercial if trabajador.empresa else ""
            area = trabajador.area.nombre if trabajador.area else ""

        trabajador_nombre = (
            trabajador.nombre_completo if trabajador else asistencia.nombre_biometrico
        )

        ws_incidencias.append(
            [
                asistencia.fecha.strftime("%d/%m/%Y") if asistencia.fecha else "",
                obtener_nombre_dia(asistencia.fecha) if asistencia.fecha else "",
                asistencia.id_biometrico,
                trabajador_nombre,
                empresa,
                area,
                asistencia.get_estado_display(),
                (
                    asistencia.hora_entrada.strftime("%H:%M:%S")
                    if asistencia.hora_entrada
                    else ""
                ),
                (
                    asistencia.hora_salida.strftime("%H:%M:%S")
                    if asistencia.hora_salida
                    else ""
                ),
                asistencia.observaciones or "",
                obtener_accion_sugerida_asistencia(asistencia),
            ]
        )

        fila_actual = ws_incidencias.max_row
        estado_fill = PatternFill(
            "solid", fgColor=estado_colores.get(asistencia.estado, gris_suave)
        )

        for col in range(1, len(headers_incidencias) + 1):
            cell = ws_incidencias.cell(row=fila_actual, column=col)
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True)

        ws_incidencias.cell(row=fila_actual, column=7).fill = estado_fill
        ws_incidencias.cell(row=fila_actual, column=7).font = Font(
            bold=True, color=azul
        )

    ws_incidencias.freeze_panes = "A2"
    ws_incidencias.auto_filter.ref = ws_incidencias.dimensions

    widths_incidencias = {
        "A": 14,
        "B": 14,
        "C": 14,
        "D": 34,
        "E": 18,
        "F": 22,
        "G": 28,
        "H": 14,
        "I": 14,
        "J": 48,
        "K": 42,
    }

    for col, width in widths_incidencias.items():
        ws_incidencias.column_dimensions[col].width = width

    # Ajustes generales
    for ws in [ws_resumen, ws_detalle, ws_incidencias]:
        for row in ws.iter_rows():
            for cell in row:
                cell.alignment = Alignment(
                    vertical=cell.alignment.vertical or "center",
                    horizontal=cell.alignment.horizontal or "left",
                    wrap_text=cell.alignment.wrap_text,
                )

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    fecha_inicio = request.GET.get("fecha_inicio") or timezone.localdate().strftime(
        "%Y-%m-%d"
    )
    fecha_fin = request.GET.get("fecha_fin") or timezone.localdate().strftime(
        "%Y-%m-%d"
    )

    filename = f"asistencias_RH_{fecha_inicio}_a_{fecha_fin}.xlsx"

    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    return response
