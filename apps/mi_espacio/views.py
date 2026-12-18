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

from datetime import datetime, date, time, timedelta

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
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe, require_http_methods
from django.views.decorators.csrf import csrf_protect
from django.http import HttpResponseBadRequest
from apps.core.respuestas_archivos import respuesta_archivo_privado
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
    ESTADOS_ABIERTOS,
    obtener_o_crear_intencion_abierta,
)
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema

from apps.sistema.models import NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema

from django.db.models import Q
from django.db import transaction
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh
from apps.recursos_humanos.services.vacaciones_service import cancelar_solicitud_vacaciones
from apps.recursos_humanos.services.personas_operativas_service import resolver_desde_usuario

from apps.reglamento.models import ReglamentoInterno
from apps.almacen.models import PreparacionServicioAlmacen
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .models import EventoCalendarioPersonal


def _eventos_personales(usuario, fecha_inicio, fecha_fin):
    zona = timezone.get_current_timezone()
    inicio_rango = timezone.make_aware(datetime.combine(fecha_inicio, time.min), zona)
    fin_exclusivo = timezone.make_aware(datetime.combine(fecha_fin + timedelta(days=1), time.min), zona)
    eventos = []
    for item in EventoCalendarioPersonal.objects.filter(
        usuario=usuario, inicio__lt=fin_exclusivo
    ).filter(Q(fin__isnull=True, inicio__gte=inicio_rango) | Q(fin__gte=inicio_rango)):
        eventos.append({
            "id": f"personal-{item.pk}", "title": item.titulo,
            "start": item.inicio.isoformat(),
            "end": item.fin.isoformat() if item.fin else None,
            "allDay": item.todo_el_dia, "backgroundColor": "#0d6efd",
            "borderColor": "#0b5ed7", "textColor": "#ffffff",
            "extendedProps": {"tipo": "PERSONAL", "descripcion": item.descripcion, "evento_id": item.pk},
        })
    return eventos


def _puede_consultar_servicios(usuario):
    return any(usuario_tiene_permiso(usuario, modulo, "ver") for modulo in ("DIRECCION", "PROYECTOS", "ALMACEN"))


def _eventos_servicio_consulta(usuario, fecha_inicio, fecha_fin):
    if not _puede_consultar_servicios(usuario):
        return []
    eventos = []
    visitas = PreparacionServicioAlmacen.objects.filter(
        fecha_programada__range=(fecha_inicio, fecha_fin)
    ).exclude(estado=PreparacionServicioAlmacen.Estado.CANCELADA).select_related("requisicion", "requisicion__expediente")
    for visita in visitas:
        inicio = datetime.combine(visita.fecha_programada, visita.hora_programada or time.min)
        inicio = timezone.make_aware(inicio, timezone.get_current_timezone())
        eventos.append({
            "title": f"Visita {visita.numero_visita} · {visita.requisicion.folio}",
            "start": inicio.isoformat(), "allDay": visita.hora_programada is None,
            "backgroundColor": "#6f42c1", "borderColor": "#6f42c1",
            "extendedProps": {"tipo": "VISITA_SERVICIO", "visita_id": visita.pk, "rol_participacion": "CONSULTA_OPERATIVA"},
        })
    return eventos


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


@transaction.atomic
def obtener_o_crear_intencion_renuncia(usuario, trabajador):
    intencion, creada = obtener_o_crear_intencion_abierta(
        trabajador=trabajador,
        usuario=usuario,
    )
    if not creada:
        return intencion

    crear_notificacion_sistema(
        titulo="Intención de renuncia",
        mensaje=f"{trabajador.nombre_completo} confirmó que desea iniciar el proceso de renuncia voluntaria.",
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


def consultar_intencion_renuncia(trabajador):
    return IntencionRenuncia.objects.filter(
        trabajador=trabajador, activo=True, estado__in=ESTADOS_ABIERTOS,
    ).order_by("-fecha_ingreso", "-id").first()


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@csrf_protect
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

    if request.method == "POST":
        if request.POST.get("accion") != "iniciar":
            return HttpResponseBadRequest("Acción de renuncia no válida.")
        if renuncia_existente:
            return redirect("mi_espacio:renuncia_detail", pk=renuncia_existente.pk)
        if not trabajador.activo:
            messages.error(request, "No puedes iniciar una renuncia con un expediente inactivo.")
            return redirect("mi_espacio:renuncia_inicio")
        obtener_o_crear_intencion_renuncia(request.user, trabajador)
        return redirect("mi_espacio:renuncia_create")

    intencion = (
        renuncia_existente.intencion_renuncia
        if renuncia_existente and renuncia_existente.intencion_renuncia_id
        else consultar_intencion_renuncia(trabajador)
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
@require_http_methods(["GET", "HEAD", "POST"])
@csrf_protect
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

    intencion = consultar_intencion_renuncia(trabajador)
    if not trabajador.activo or intencion is None:
        messages.info(request, "Confirma primero que deseas continuar con la renuncia.")
        return redirect("mi_espacio:renuncia_inicio")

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
                with transaction.atomic():
                    generar_renuncia_voluntaria_docx(renuncia)
                    registrar_evento_rrhh(
                        accion="DOCUMENTO_LABORAL_GENERADO",
                        descripcion="Se generó un documento laboral.",
                        entidad_tipo="RenunciaVoluntaria",
                        entidad_id=renuncia.pk,
                        entidad_etiqueta=f"Renuncia {renuncia.pk}",
                        actor=request.user,
                        despues={"estado": renuncia.estado},
                        referencias={
                            "documento_id": renuncia.pk,
                            "trabajador_id": trabajador.pk,
                        },
                        metadatos={
                            "tipo_documento": "RENUNCIA_VOLUNTARIA",
                            "estado_documento": renuncia.estado,
                        },
                    )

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
@require_safe
def renuncia_download(request, pk):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        raise Http404("Trabajador no encontrado.")

    renuncia = get_object_or_404(
        RenunciaVoluntaria, pk=pk, trabajador=trabajador, activo=True
    )

    if not renuncia.documento_generado:
        raise Http404("La renuncia no tiene documento generado.")

    return respuesta_archivo_privado(
        renuncia.documento_generado.open("rb"),
        nombre=renuncia.documento_generado.name,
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


def solo_reglamento_cuenta(usuario):
    """Cuenta de sistema sin expediente laboral ni identidad operativa externa."""
    return not (
        obtener_trabajador_usuario(usuario)
        or getattr(usuario, "personal_externo", None)
        or getattr(usuario, "persona_operativa", None)
    )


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
            "solo_reglamento": solo_reglamento_cuenta(request.user),
            "base_template": base_template,
        },
    )


@login_required
@require_safe
def mi_espacio_organigrama_archivo(request):
    trabajador = obtener_trabajador_usuario(request.user)

    if not trabajador:
        raise Http404("No tienes un trabajador vinculado.")

    if not trabajador.empresa_id:
        raise Http404("No tienes una empresa asignada.")

    empresa = trabajador.empresa

    if not empresa.organigrama_pdf:
        raise Http404("Tu empresa todavía no tiene un organigrama disponible.")

    return respuesta_archivo_privado(
        empresa.organigrama_pdf.open("rb"),
        nombre=f"organigrama_{empresa.nombre_comercial}.pdf",
        content_type="application/pdf",
        inline=True,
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
            with transaction.atomic():
                solicitud = form.save(commit=False)
                solicitud.trabajador = trabajador
                solicitud.fecha_solicitud = timezone.localdate()
                solicitud.estado = SolicitudVacaciones.EstadoSolicitud.SOLICITADA
                solicitud.save()
                registrar_evento_rrhh(
                    accion="VACACIONES_SOLICITADAS",
                    descripcion="Un trabajador registró una solicitud de vacaciones.",
                    entidad_tipo="SolicitudVacaciones", entidad_id=solicitud.pk,
                    entidad_etiqueta=f"Vacaciones {solicitud.pk}", actor=request.user,
                    despues={"estado": solicitud.estado},
                    referencias={"solicitud_id": solicitud.pk,
                                 "trabajador_id": trabajador.pk},
                    metadatos={"canal": "MI_ESPACIO"}, modulo="MI_ESPACIO",
                    clave_deduplicacion=f"rrhh:vacaciones:{solicitud.pk}:solicitada",
                )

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
@require_POST
def mis_solicitudes_vacaciones_cancelar(request, pk):
    trabajador = getattr(request.user, "trabajador_profile", None)

    if not trabajador:
        return render(request, "mi_espacio/sin_trabajador.html")

    solicitud = get_object_or_404(SolicitudVacaciones, pk=pk, trabajador=trabajador)

    if solicitud.estado == SolicitudVacaciones.EstadoSolicitud.SOLICITADA:
        try:
            cancelar_solicitud_vacaciones(
                solicitud,
                observacion="Cancelada por el trabajador antes de autorización.",
                usuario=request.user,
                canal="MI_ESPACIO",
            )
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        else:
            messages.success(request, "La solicitud de vacaciones fue cancelada.")
    else:
        messages.error(
            request,
            "La solicitud ya no se encuentra pendiente y no puede cancelarse.",
        )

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
    if solo_reglamento_cuenta(request.user):
        return JsonResponse({"ok": False, "error": "La agenda personal no está habilitada para esta cuenta."}, status=403)

    hoy = timezone.localdate()

    fecha_inicio = parse_fecha_calendario(request.GET.get("start"), hoy.replace(day=1))

    fecha_fin = parse_fecha_calendario(request.GET.get("end"), hoy + timedelta(days=60))

    # FullCalendar manda end como fecha exclusiva.
    fecha_fin = fecha_fin - timedelta(days=1)

    trabajador = obtener_trabajador_usuario(request.user)
    persona_operativa = resolver_desde_usuario(request.user, requerida=False)
    eventos = _eventos_personales(request.user, fecha_inicio, fecha_fin)

    if not trabajador:
        if persona_operativa:
            visitas_asignadas = (
                PreparacionServicioAlmacen.objects.filter(
                    Q(instaladores_operativos=persona_operativa)
                    | Q(participantes_operativos=persona_operativa),
                    fecha_programada__range=(fecha_inicio, fecha_fin),
                )
                .exclude(estado=PreparacionServicioAlmacen.Estado.CANCELADA)
                .select_related("requisicion", "requisicion__expediente")
                .distinct()
            )
            for visita in visitas_asignadas:
                inicio = datetime.combine(
                    visita.fecha_programada, visita.hora_programada or time.min
                )
                inicio = timezone.make_aware(inicio, timezone.get_current_timezone())
                es_responsable = visita.instaladores_operativos.filter(
                    pk=persona_operativa.pk
                ).exists()
                eventos.append({
                    "title": f"Visita {visita.numero_visita} · {visita.requisicion.folio}",
                    "start": inicio.isoformat(),
                    "allDay": visita.hora_programada is None,
                    "backgroundColor": "#6f42c1",
                    "borderColor": "#6f42c1",
                    "extendedProps": {
                        "tipo": "VISITA_SERVICIO",
                        "visita_id": visita.pk,
                        "rol_participacion": (
                            "RESPONSABLE_TECNICO" if es_responsable
                            else "PARTICIPANTE_ADICIONAL"
                        ),
                    },
                })
        if _puede_consultar_servicios(request.user):
            ids_asignados = {
                item["extendedProps"].get("visita_id") for item in eventos
                if item.get("extendedProps", {}).get("tipo") == "VISITA_SERVICIO"
            }
            eventos.extend(
                item for item in _eventos_servicio_consulta(
                    request.user, fecha_inicio, fecha_fin
                ) if item["extendedProps"].get("visita_id") not in ids_asignados
            )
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
    filtro_participacion = (
        Q(instaladores_programados=trabajador)
        | Q(participantes_adicionales=trabajador)
    )
    if persona_operativa:
        filtro_participacion |= (
            Q(instaladores_operativos=persona_operativa)
            | Q(participantes_operativos=persona_operativa)
        )
    visitas_programadas = (
        PreparacionServicioAlmacen.objects.filter(
            filtro_participacion,
            fecha_programada__gte=fecha_inicio,
            fecha_programada__lte=fecha_fin,
        )
        .exclude(estado=PreparacionServicioAlmacen.Estado.CANCELADA)
        .select_related(
            "requisicion",
            "requisicion__cliente",
            "requisicion__expediente",
        )
        .prefetch_related(
            "instaladores_programados", "participantes_adicionales",
            "instaladores_operativos", "participantes_operativos",
        )
        .distinct()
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
                "rol_participacion": (
                    "RESPONSABLE_TECNICO"
                    if persona_operativa
                    and visita.instaladores_operativos.filter(pk=persona_operativa.pk).exists()
                    or any(item.pk == trabajador.pk for item in visita.instaladores_programados.all())
                    else "PARTICIPANTE_ADICIONAL"
                ),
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
@require_POST
def mi_espacio_calendario_evento_crear(request):
    if solo_reglamento_cuenta(request.user):
        return JsonResponse({"ok": False, "error": "La agenda personal no está habilitada para esta cuenta."}, status=403)

    try:
        inicio = datetime.fromisoformat(request.POST.get("inicio", ""))
        fin_valor = request.POST.get("fin", "").strip()
        fin = datetime.fromisoformat(fin_valor) if fin_valor else None
        if timezone.is_naive(inicio):
            inicio = timezone.make_aware(inicio, timezone.get_current_timezone())
        if fin and timezone.is_naive(fin):
            fin = timezone.make_aware(fin, timezone.get_current_timezone())
        evento = EventoCalendarioPersonal(
            usuario=request.user, titulo=request.POST.get("titulo", "").strip(),
            descripcion=request.POST.get("descripcion", "").strip(),
            inicio=inicio, fin=fin, todo_el_dia=request.POST.get("todo_el_dia") == "1",
        )
        evento.save()
    except (ValueError, ValidationError) as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    return JsonResponse({"ok": True, "id": evento.pk}, status=201)


@login_required
@require_POST
def mi_espacio_calendario_evento_eliminar(request, pk):
    if solo_reglamento_cuenta(request.user):
        return JsonResponse({"ok": False, "error": "La agenda personal no está habilitada para esta cuenta."}, status=403)

    evento = get_object_or_404(EventoCalendarioPersonal, pk=pk, usuario=request.user)
    evento.delete()
    return JsonResponse({"ok": True})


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
@require_safe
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
        return respuesta_archivo_privado(
            archivo,
            nombre=reglamento.archivo.name,
            content_type="application/pdf",
            inline=True,
        )

    return respuesta_archivo_privado(
        archivo,
        nombre=reglamento.archivo.name,
    )
