# apps/mi_espacio/views.py

from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from apps.recursos_humanos.models import (
    Trabajador,
    SolicitudVacaciones,
    DiaNoLaborable,
    DetalleHorarioLaboral,
)

from .forms import SolicitudVacacionesEmpleadoForm

from datetime import datetime, date, timedelta

from django.http import JsonResponse
from django.core.exceptions import ValidationError

from apps.recursos_humanos.services.vacaciones_service import (
    calcular_preview_solicitud_vacaciones,
)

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
from apps.recursos_humanos.models import (
    IntencionRenuncia,
    RenunciaVoluntaria,
    Trabajador,
)
from apps.recursos_humanos.services.renuncias_service import (
    generar_renuncia_voluntaria_docx,
)
from apps.recursos_humanos.services.intenciones_renuncia_service import (
    obtener_o_crear_intencion_abierta,
)
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema

from django.db.models import Q

from apps.reglamento.models import ReglamentoInterno
from apps.almacen.models import PreparacionServicioAlmacen


def obtener_trabajador_usuario(usuario):
    trabajador = getattr(usuario, "trabajador", None)

    if trabajador:
        return trabajador

    perfil = getattr(usuario, "perfil_sistema", None)

    if perfil and getattr(perfil, "trabajador", None):
        return perfil.trabajador

    trabajador = (
        Trabajador.objects.filter(usuario=usuario, activo=True)
        .select_related("empresa", "area", "puesto")
        .first()
    )

    return trabajador


def obtener_o_crear_intencion_renuncia(usuario, trabajador):
    intencion, creada = obtener_o_crear_intencion_abierta(
        trabajador=trabajador,
        usuario=usuario,
    )
    if not creada:
        return intencion

    crear_notificacion_sistema(
        titulo="Intención de renuncia",
        mensaje=f"{trabajador.nombre_completo} ingresó al apartado de renuncia voluntaria.",
        tipo=NotificacionSistema.TipoNotificacion.ALERTA,
        modulo_origen="RECURSOS_HUMANOS",
        modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
        url_destino="/recursos-humanos/renuncias/?embed=1",
        tab_id="direccion-renuncias-voluntarias",
        tab_title="Dirección - Renuncias voluntarias",
        tab_icon="bi-file-earmark-text",
        referencia_modelo="IntencionRenuncia",
        referencia_id=intencion.id,
    )

    return intencion


@login_required
def renuncia_inicio(request):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        messages.error(request, "No se encontró un trabajador asociado a tu usuario.")
        return redirect("/mi-espacio/")

    renuncia_existente = (
        RenunciaVoluntaria.objects.filter(trabajador=trabajador, activo=True)
        .exclude(estado=RenunciaVoluntaria.EstadoRenuncia.CANCELADA)
        .order_by("-creado_en")
        .first()
    )

    intencion = (
        renuncia_existente.intencion_renuncia
        if renuncia_existente and renuncia_existente.intencion_renuncia_id
        else obtener_o_crear_intencion_renuncia(request.user, trabajador)
    )

    return render(
        request,
        "mi_espacio/renuncias/inicio.html",
        {
            "trabajador": trabajador,
            "intencion": intencion,
            "renuncia_existente": renuncia_existente,
        },
    )


@login_required
def renuncia_create(request):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        messages.error(request, "No se encontró un trabajador asociado a tu usuario.")
        return redirect("/mi-espacio/")

    renuncia_existente = (
        RenunciaVoluntaria.objects.filter(trabajador=trabajador, activo=True)
        .exclude(estado=RenunciaVoluntaria.EstadoRenuncia.CANCELADA)
        .order_by("-creado_en")
        .first()
    )

    if renuncia_existente:
        messages.info(request, "Ya tienes una renuncia voluntaria registrada.")
        return redirect(f"/mi-espacio/renuncia/{renuncia_existente.id}/")

    intencion = obtener_o_crear_intencion_renuncia(request.user, trabajador)

    if request.method == "POST":
        form = RenunciaVoluntariaEmpleadoForm(request.POST, trabajador=trabajador)

        if form.is_valid():
            renuncia = form.save(commit=False)
            renuncia.trabajador = trabajador
            renuncia.intencion_renuncia = intencion
            renuncia.registrado_por = request.user
            renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.BORRADOR
            renuncia.save()

            try:
                generar_renuncia_voluntaria_docx(renuncia)

                messages.success(
                    request, "Tu renuncia voluntaria fue generada correctamente."
                )
                return redirect(f"/mi-espacio/renuncia/{renuncia.id}/")

            except Exception as error:
                messages.error(
                    request,
                    f"La renuncia se guardó, pero no se pudo generar el documento: {error}",
                )
                return redirect(f"/mi-espacio/renuncia/{renuncia.id}/")
    else:
        form = RenunciaVoluntariaEmpleadoForm(trabajador=trabajador)

    return render(
        request,
        "mi_espacio/renuncias/form.html",
        {
            "form": form,
            "trabajador": trabajador,
            "intencion": intencion,
        },
    )


@login_required
def renuncia_detail(request, pk):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        messages.error(request, "No se encontró un trabajador asociado a tu usuario.")
        return redirect("/mi-espacio/")

    renuncia = get_object_or_404(
        RenunciaVoluntaria.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
            "plantilla",
            "intencion_renuncia",
        ),
        pk=pk,
        trabajador=trabajador,
        activo=True,
    )

    return render(
        request,
        "mi_espacio/renuncias/detail.html",
        {
            "renuncia": renuncia,
            "trabajador": trabajador,
        },
    )


@login_required
def renuncia_download(request, pk):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        raise Http404("Trabajador no encontrado.")

    renuncia = get_object_or_404(
        RenunciaVoluntaria, pk=pk, trabajador=trabajador, activo=True
    )

    if not renuncia.documento_generado:
        raise Http404("La renuncia no tiene documento generado.")

    return FileResponse(
        renuncia.documento_generado.open("rb"),
        as_attachment=True,
        filename=renuncia.documento_generado.name.split("/")[-1],
    )


MESES = {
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


def fecha_larga(fecha):
    if not fecha:
        return ""

    return f"{fecha.day:02d} de {MESES[fecha.month]} del {fecha.year}"


def limpiar_nombre_archivo(texto):
    texto = str(texto or "").upper().strip()
    resultado = []

    for caracter in texto:
        if caracter.isalnum():
            resultado.append(caracter)
        elif caracter in [" ", "-", "_"]:
            resultado.append("_")

    return "".join(resultado).replace("__", "_").strip("_") or "RENUNCIA_VOLUNTARIA"


def obtener_plantilla_renuncia():
    plantilla = PlantillaDocumento.objects.filter(
        activa=True,
        es_predeterminada=True,
        tipo_documento=PlantillaDocumento.TipoDocumento.RENUNCIA_VOLUNTARIA,
    ).first()

    if plantilla:
        return plantilla

    plantilla = (
        PlantillaDocumento.objects.filter(
            activa=True,
            tipo_documento=PlantillaDocumento.TipoDocumento.RENUNCIA_VOLUNTARIA,
        )
        .order_by("nombre")
        .first()
    )

    if plantilla:
        return plantilla

    raise ValidationError("No existe una plantilla activa de tipo Renuncia voluntaria.")


def construir_variables_renuncia(renuncia):
    return {
        "{{lugar_fecha}}": f'{renuncia.lugar_firma or "Xalapa, Ver."}; a {fecha_larga(renuncia.fecha_renuncia)}',
        "{{empresa_nombre}}": renuncia.empresa_nombre or "",
        "{{empresa_domicilio}}": renuncia.empresa_domicilio or "",
        "{{empresa_rfc}}": renuncia.empresa_rfc or "",
        "{{representante_nombre}}": renuncia.representante_nombre or "",
        "{{representante_cargo}}": renuncia.representante_cargo or "",
        "{{trabajador_nombre}}": renuncia.trabajador_nombre or "",
        "{{trabajador_curp}}": renuncia.trabajador_curp or "",
        "{{trabajador_puesto}}": renuncia.trabajador_puesto or "",
        "{{trabajador_area}}": renuncia.trabajador_area or "",
        "{{fecha_renuncia_larga}}": fecha_larga(renuncia.fecha_renuncia),
        "{{fecha_baja_larga}}": fecha_larga(renuncia.fecha_baja),
        "{{motivo_renuncia}}": renuncia.motivo or "",
        "{{testigo_1}}": renuncia.testigo_1 or "",
        "{{testigo_2}}": renuncia.testigo_2 or "",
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
        run.text = ""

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
            "Primero debes guardar la renuncia antes de generar el documento."
        )

    plantilla = obtener_plantilla_renuncia()

    if not plantilla.archivo:
        raise ValidationError(
            "La plantilla de renuncia voluntaria no tiene archivo Word asociado."
        )

    variables = construir_variables_renuncia(renuncia)

    documento = Document(plantilla.archivo.path)
    reemplazar_variables_documento(documento, variables)

    salida = BytesIO()
    documento.save(salida)
    salida.seek(0)

    fecha = (
        renuncia.fecha_renuncia.strftime("%Y%m%d")
        if renuncia.fecha_renuncia
        else timezone.localdate().strftime("%Y%m%d")
    )
    trabajador = limpiar_nombre_archivo(renuncia.trabajador_nombre)

    nombre_archivo = f"renuncia_voluntaria_{fecha}_{trabajador}.docx"

    renuncia.documento_generado.save(
        nombre_archivo, ContentFile(salida.read()), save=False
    )

    renuncia.plantilla = plantilla
    renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.GENERADA
    renuncia.save(
        update_fields=[
            "plantilla",
            "documento_generado",
            "estado",
            "actualizado_en",
        ]
    )

    return renuncia


@login_required
def mi_espacio_index(request):
    trabajador = obtener_trabajador_usuario(request.user)

    base_template = (
        "base/base_embed.html" if request.GET.get("embed") == "1" else "base/base.html"
    )

    return render(
        request,
        "mi_espacio/index.html",
        {
            "trabajador": trabajador,
            "base_template": base_template,
        },
    )


@login_required
def mi_espacio_organigrama_archivo(request):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        raise Http404("No tienes un trabajador vinculado.")

    if not trabajador.empresa_id:
        raise Http404("No tienes una empresa asignada.")

    empresa = trabajador.empresa

    if not empresa.organigrama_pdf:
        raise Http404("Tu empresa todavía no tiene un organigrama disponible.")

    return FileResponse(
        empresa.organigrama_pdf.open("rb"),
        content_type="application/pdf",
        as_attachment=False,
        filename=f"organigrama_{empresa.nombre_comercial}.pdf",
    )


@login_required
def mis_solicitudes_index(request):
    trabajador = getattr(request.user, "trabajador_profile", None)

    if not trabajador:
        return render(request, "mi_espacio/sin_trabajador.html")

    solicitudes = SolicitudVacaciones.objects.filter(trabajador=trabajador).order_by(
        "-fecha_solicitud", "-id"
    )

    return render(
        request,
        "mi_espacio/solicitudes/index.html",
        {
            "trabajador": trabajador,
            "solicitudes": solicitudes,
        },
    )


@login_required
def mis_solicitudes_vacaciones_create(request):
    trabajador = getattr(request.user, "trabajador_profile", None)

    if not trabajador:
        return render(request, "mi_espacio/sin_trabajador.html")

    if request.method == "POST":
        form = SolicitudVacacionesEmpleadoForm(request.POST)

        if form.is_valid():
            solicitud = form.save(commit=False)
            solicitud.trabajador = trabajador
            solicitud.fecha_solicitud = timezone.localdate()
            solicitud.estado = SolicitudVacaciones.EstadoSolicitud.SOLICITADA
            solicitud.save()

            return redirect("/mi-espacio/solicitudes/")
    else:
        form = SolicitudVacacionesEmpleadoForm()

    return render(
        request,
        "mi_espacio/solicitudes/vacaciones_form.html",
        {
            "form": form,
            "trabajador": trabajador,
            "titulo": "Solicitar vacaciones",
        },
    )


@login_required
def mis_solicitudes_vacaciones_cancelar(request, pk):
    trabajador = getattr(request.user, "trabajador_profile", None)

    if not trabajador:
        return render(request, "mi_espacio/sin_trabajador.html")

    solicitud = get_object_or_404(SolicitudVacaciones, pk=pk, trabajador=trabajador)

    if solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        solicitud.estado = SolicitudVacaciones.EstadoSolicitud.CANCELADA
        solicitud.observaciones_rh = (
            "Cancelada por el trabajador antes de autorización."
        )
        solicitud.save(update_fields=["estado", "observaciones_rh", "actualizado_en"])

    return redirect("/mi-espacio/solicitudes/")


@login_required
def vacaciones_preview(request):
    trabajador = getattr(request.user, "trabajador", None)

    if not trabajador:
        perfil = getattr(request.user, "perfil_sistema", None)
        trabajador = getattr(perfil, "trabajador", None) if perfil else None

    if not trabajador:
        return JsonResponse(
            {"ok": False, "error": "No tienes un trabajador vinculado a tu usuario."},
            status=400,
        )

    fecha_inicio_raw = request.GET.get("fecha_inicio", "").strip()
    fecha_fin_raw = request.GET.get("fecha_fin", "").strip()

    if not fecha_inicio_raw or not fecha_fin_raw:
        return JsonResponse(
            {"ok": False, "error": "Debes seleccionar fecha de inicio y fecha final."},
            status=400,
        )

    try:
        fecha_inicio = datetime.strptime(fecha_inicio_raw, "%Y-%m-%d").date()
        fecha_fin = datetime.strptime(fecha_fin_raw, "%Y-%m-%d").date()

        preview = calcular_preview_solicitud_vacaciones(
            trabajador=trabajador, fecha_inicio=fecha_inicio, fecha_fin=fecha_fin
        )

        return JsonResponse(
            {
                "ok": True,
                "dias_solicitados": str(preview["dias_solicitados"]),
                "fecha_reintegro": preview["fecha_reintegro"].strftime("%Y-%m-%d"),
                "fecha_reintegro_texto": preview["fecha_reintegro"].strftime(
                    "%d/%m/%Y"
                ),
                "periodo_anual_inicio": (
                    preview["periodo_anual_inicio"].strftime("%d/%m/%Y")
                    if preview["periodo_anual_inicio"]
                    else ""
                ),
                "periodo_anual_fin": (
                    preview["periodo_anual_fin"].strftime("%d/%m/%Y")
                    if preview["periodo_anual_fin"]
                    else ""
                ),
                "dias_asignados_anio": str(preview["dias_disponibles"]),
                "dias_usados": str(preview["dias_usados"]),
                "dias_disponibles_actuales": str(preview["dias_restantes"]),
                "dias_solicitud": str(preview["dias_solicitados"]),
                "dias_restantes_si_envia": str(
                    max(preview["dias_restantes"] - preview["dias_solicitados"], 0)
                ),
            }
        )
    except ValidationError as error:
        return JsonResponse({"ok": False, "error": str(error)}, status=400)

    except Exception as error:
        return JsonResponse(
            {"ok": False, "error": f"No se pudo calcular la solicitud: {error}"},
            status=400,
        )


def parse_fecha_calendario(valor, default):
    if not valor:
        return default

    try:
        return date.fromisoformat(valor[:10])
    except Exception:
        return default


def rango_fechas_calendario(fecha_inicio, fecha_fin):
    actual = fecha_inicio

    while actual <= fecha_fin:
        yield actual
        actual += timedelta(days=1)


def evento_calendario(
    titulo,
    inicio,
    fin=None,
    color="#0f61ff",
    texto="#ffffff",
    display=None,
    descripcion="",
    tipo="",
    all_day=True,
):
    evento = {
        "title": titulo,
        "start": inicio.isoformat(),
        "allDay": all_day,
        "backgroundColor": color,
        "borderColor": color,
        "textColor": texto,
        "extendedProps": {
            "descripcion": descripcion,
            "tipo": tipo,
        },
    }

    if fin:
        evento["end"] = fin.isoformat()

    if display:
        evento["display"] = display

    return evento


def normalizar_dia_semana_mi_espacio(valor):
    try:
        numero = int(valor)
    except Exception:
        return None

    # Si viene lunes=1 ... domingo=7
    if 1 <= numero <= 7:
        return numero - 1

    # Si viene lunes=0 ... domingo=6
    if 0 <= numero <= 6:
        return numero

    return None


def obtener_detalle_horario_mi_espacio(trabajador, fecha):
    if not trabajador or not trabajador.horario_laboral_id:
        return None

    detalles = list(
        DetalleHorarioLaboral.objects.filter(
            horario=trabajador.horario_laboral
        ).order_by("dia_semana")
    )

    if not detalles:
        return None

    dia_objetivo = fecha.weekday()

    for detalle in detalles:
        dia_detalle = normalizar_dia_semana_mi_espacio(detalle.dia_semana)

        if dia_detalle == dia_objetivo:
            return detalle

    return None


def detalle_laborable_mi_espacio(detalle):
    if not detalle:
        return False

    if hasattr(detalle, "labora"):
        return bool(detalle.labora)

    return True


def trabajador_vigente_mi_espacio(trabajador, fecha):
    if not trabajador:
        return False

    if trabajador.fecha_ingreso and fecha < trabajador.fecha_ingreso:
        return False

    if trabajador.fecha_baja and fecha > trabajador.fecha_baja:
        return False

    return True


@login_required
def mi_espacio_calendario_eventos(request):
    hoy = timezone.localdate()

    fecha_inicio = parse_fecha_calendario(request.GET.get("start"), hoy.replace(day=1))

    fecha_fin = parse_fecha_calendario(request.GET.get("end"), hoy + timedelta(days=60))

    # FullCalendar manda end como fecha exclusiva.
    fecha_fin = fecha_fin - timedelta(days=1)

    trabajador = obtener_trabajador_usuario(request.user)
    eventos = []

    if not trabajador:
        return JsonResponse(eventos, safe=False)

    # =========================
    # DÍAS NO LABORABLES
    # =========================
    dias_no_laborables = (
        DiaNoLaborable.objects.filter(
            activo=True,
            fecha_inicio__lte=fecha_fin,
            fecha_fin__gte=fecha_inicio,
        )
        .filter(Q(empresa__isnull=True) | Q(empresa=trabajador.empresa))
        .order_by("fecha_inicio")
    )

    fechas_no_laborables = set()

    for dia in dias_no_laborables:
        inicio = max(dia.fecha_inicio, fecha_inicio)
        fin = min(dia.fecha_fin, fecha_fin)

        for fecha in rango_fechas_calendario(inicio, fin):
            fechas_no_laborables.add(fecha)

        eventos.append(
            evento_calendario(
                titulo=dia.nombre or "Día no laborable",
                inicio=inicio,
                fin=fin + timedelta(days=1),
                color="#dc3545",
                descripcion=getattr(dia, "observaciones", "") or "Día no laborable.",
            )
        )

    # =========================
    # DÍAS LABORABLES EN VERDE
    # =========================
    for fecha in rango_fechas_calendario(fecha_inicio, fecha_fin):
        if not trabajador_vigente_mi_espacio(trabajador, fecha):
            continue

        if fecha in fechas_no_laborables:
            continue

        detalle = obtener_detalle_horario_mi_espacio(trabajador, fecha)

        if detalle and detalle_laborable_mi_espacio(detalle):
            eventos.append(
                evento_calendario(
                    titulo="Día laborable",
                    inicio=fecha,
                    fin=fecha + timedelta(days=1),
                    color="rgba(25, 135, 84, 0.18)",
                    texto="#198754",
                    display="background",
                    descripcion="Día laborable según tu horario asignado.",
                )
            )

    # =========================
    # VACACIONES APROBADAS
    # =========================

    estados_vacaciones_validos = [
        "APROBADA",
        "APROBADO",
        "AUTORIZADA",
        "AUTORIZADO",
    ]

    vacaciones = SolicitudVacaciones.objects.filter(
        trabajador=trabajador,
        activo=True,
        estado__in=estados_vacaciones_validos,
        fecha_inicio__lte=fecha_fin,
        fecha_fin__gte=fecha_inicio,
    ).order_by("fecha_inicio")

    for solicitud in vacaciones:
        inicio = max(solicitud.fecha_inicio, fecha_inicio)
        fin = min(solicitud.fecha_fin, fecha_fin)

        eventos.append(
            evento_calendario(
                titulo="Vacaciones",
                inicio=inicio,
                fin=fin + timedelta(days=1),
                color="#0f61ff",
                tipo="vacaciones",
                descripcion=f'Vacaciones aprobadas del {solicitud.fecha_inicio.strftime("%d/%m/%Y")} al {solicitud.fecha_fin.strftime("%d/%m/%Y")}.',
            )
        )

    # =========================
    # VISITAS DE SERVICIO PROGRAMADAS
    # =========================
    visitas_programadas = (
        PreparacionServicioAlmacen.objects.filter(
            instaladores_programados=trabajador,
            fecha_programada__gte=fecha_inicio,
            fecha_programada__lte=fecha_fin,
        )
        .exclude(estado=PreparacionServicioAlmacen.Estado.CANCELADA)
        .select_related(
            "requisicion",
            "requisicion__cliente",
            "requisicion__expediente",
        )
        .order_by("fecha_programada", "hora_programada", "numero_visita")
    )

    etiquetas_estado_visita = {
        PreparacionServicioAlmacen.Estado.PENDIENTE: "Pendiente de preparación",
        PreparacionServicioAlmacen.Estado.EN_PREPARACION: "Material en preparación",
        PreparacionServicioAlmacen.Estado.ESPERANDO_MATERIAL: "Esperando material",
        PreparacionServicioAlmacen.Estado.LISTA_ENTREGA: "Material listo",
        PreparacionServicioAlmacen.Estado.ENTREGADA: "En sitio / entregada",
    }

    for visita in visitas_programadas:
        requisicion = visita.requisicion
        cliente = requisicion.cliente
        expediente = requisicion.expediente
        nombre_cliente = cliente.nombre_comercial or str(cliente)
        titulo = f"{nombre_cliente} · Visita {visita.numero_visita}"
        inicio_visita = visita.fecha_programada
        es_dia_completo = visita.hora_programada is None

        if visita.hora_programada:
            titulo = f"{visita.hora_programada.strftime('%H:%M')} · {titulo}"
            inicio_visita = datetime.combine(
                visita.fecha_programada,
                visita.hora_programada,
            )
            if timezone.is_aware(timezone.now()):
                inicio_visita = timezone.make_aware(
                    inicio_visita,
                    timezone.get_current_timezone(),
                )

        folio = expediente.folio if expediente and expediente.folio else requisicion.folio
        descripcion_servicio = (
            expediente.descripcion_solicitud if expediente else ""
        )
        descripcion = " · ".join(
            parte
            for parte in [folio, descripcion_servicio]
            if parte
        )

        eventos.append(
            evento_calendario(
                titulo=titulo,
                inicio=inicio_visita,
                color="#6f42c1",
                tipo="VISITA_SERVICIO",
                descripcion=descripcion,
                all_day=es_dia_completo,
            )
        )
        eventos[-1]["extendedProps"].update(
            {
                "visita_id": visita.pk,
                "numero_visita": visita.numero_visita,
                "folio": folio or "",
                "estado": visita.estado,
                "estado_display": etiquetas_estado_visita.get(
                    visita.estado,
                    visita.get_estado_display(),
                ),
                "observaciones": visita.observaciones_programacion or "",
            }
        )

    # =========================
    # CUMPLEAÑOS DE TRABAJADORES
    # =========================
    trabajadores_cumple = Trabajador.objects.filter(
        activo=True, fecha_nacimiento__isnull=False
    ).order_by("nombre", "apellido_paterno", "apellido_materno")

    anios_rango = range(fecha_inicio.year, fecha_fin.year + 1)

    for trabajador_cumple in trabajadores_cumple:
        for anio in anios_rango:
            try:
                fecha_cumple = date(
                    anio,
                    trabajador_cumple.fecha_nacimiento.month,
                    trabajador_cumple.fecha_nacimiento.day,
                )
            except ValueError:
                continue

            if fecha_inicio <= fecha_cumple <= fecha_fin:
                eventos.append(
                    {
                        "title": f"🎂 Cumpleaños de {trabajador_cumple.nombre_completo}",
                        "start": fecha_cumple.isoformat(),
                        "allDay": True,
                        "backgroundColor": "#f59e0b",
                        "borderColor": "#d97706",
                        "textColor": "#ffffff",
                        "extendedProps": {
                            "tipo": "cumpleanos",
                            "trabajador_id": trabajador_cumple.id,
                        },
                    }
                )

    return JsonResponse(eventos, safe=False)


@login_required
def mi_espacio_reglamento_interno(request):
    reglamento = (
        ReglamentoInterno.objects.filter(
            activo=True, estado=ReglamentoInterno.EstadoReglamento.VIGENTE
        )
        .order_by("-fecha_vigencia", "-id")
        .first()
    )

    return render(
        request,
        "mi_espacio/reglamento_interno.html",
        {
            "reglamento": reglamento,
        },
    )


@login_required
def mi_espacio_reglamento_interno_archivo(request):
    reglamento = (
        ReglamentoInterno.objects.filter(
            activo=True, estado=ReglamentoInterno.EstadoReglamento.VIGENTE
        )
        .order_by("-fecha_vigencia", "-id")
        .first()
    )

    if not reglamento:
        raise Http404("No hay reglamento interno vigente.")

    if not reglamento.archivo:
        raise Http404("El reglamento vigente no tiene archivo.")

    try:
        archivo = reglamento.archivo.open("rb")
    except FileNotFoundError:
        raise Http404("No se encontró el archivo del reglamento.")

    if reglamento.es_pdf:
        response = FileResponse(archivo, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="{reglamento.archivo.name.split("/")[-1]}"'
        )
        return response

    response = FileResponse(
        archivo, as_attachment=True, filename=reglamento.archivo.name.split("/")[-1]
    )

    return response
