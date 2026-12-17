# apps/recursos_humanos/views.py
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import re
import zipfile
from django.http import JsonResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import FieldError, ValidationError
from django.forms.utils import ErrorList
from django.db import transaction, IntegrityError
from django.db.models import Q, F, Prefetch, Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from openpyxl import Workbook
from .services.excel_asistencia_service import abrir_hoja_asistencia
from .validators import MAX_COLUMNAS_ASISTENCIA
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from apps.direccion.models import Empresa
from apps.direccion.services.salarios_service import asignar_salario_contractual_nuevo
from apps.core.respuestas_archivos import respuesta_archivo_privado
from apps.sistema.decorators import (
    permiso_modulo_required,
    permiso_cualquier_modulo_required,
)
from apps.sistema.models import EventoOperativo, NotificacionSistema
from apps.sistema.services.notificaciones_service import crear_notificacion_sistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh
from .services.calendario_laboral_service import obtener_dia_no_laborable_trabajador


def _auditar_documento_laboral(*, objeto, usuario, operacion, tipo_documento,
                               trabajador_id=None, estado_anterior=None,
                               campos_modificados=None):
    accion = {
        "CREADO": "DOCUMENTO_LABORAL_CREADO",
        "EDITADO": "DOCUMENTO_LABORAL_EDITADO",
        "GENERADO": "DOCUMENTO_LABORAL_GENERADO",
        "FIRMADO": "DOCUMENTO_LABORAL_FIRMADO",
        "CANCELADO": "DOCUMENTO_LABORAL_CANCELADO",
    }[operacion]
    estado = getattr(objeto, "estado", "")
    registrar_evento_rrhh(
        accion=accion,
        descripcion=f"Se registró la operación {operacion.lower()} de un documento laboral.",
        entidad_tipo=objeto.__class__.__name__, entidad_id=objeto.pk,
        entidad_etiqueta=f"{tipo_documento} {objeto.pk}", actor=usuario,
        antes={"estado": estado_anterior} if estado_anterior is not None else {},
        despues={"estado": estado},
        referencias={"documento_id": objeto.pk, "trabajador_id": trabajador_id},
        metadatos={"tipo_documento": tipo_documento,
                   "estado_documento": estado,
                   "version": getattr(objeto, "version", None),
                   "campos_modificados": list(campos_modificados or [])},
        clave_deduplicacion=(
            f"rrhh:documento:{objeto.__class__.__name__}:{objeto.pk}:{operacion.lower()}"
            if operacion in {"CREADO", "FIRMADO", "CANCELADO"} else None
        ),
    )


def _auditar_rechazo_rrhh(*, usuario, operacion, entidad_tipo, entidad_id,
                          referencias=None, codigo_error="VALIDACION_NEGOCIO"):
    """Registra rechazos operativos sin copiar mensajes ni datos capturados."""
    registrar_evento_rrhh(
        accion="OPERACION_RRHH_RECHAZADA",
        resultado=EventoOperativo.Resultado.RECHAZADO,
        descripcion="Una operación de RRHH fue rechazada por sus reglas vigentes.",
        entidad_tipo=entidad_tipo, entidad_id=entidad_id,
        entidad_etiqueta=f"{entidad_tipo} {entidad_id}", actor=usuario,
        referencias=referencias or {},
        metadatos={"operacion": operacion, "codigo_error": codigo_error},
    )


def _auditar_error_rrhh_seguro(*, usuario, operacion, entidad_tipo, entidad_id,
                               referencias=None):
    """Auditoría best-effort posterior al rollback; nunca reemplaza el error original."""
    try:
        registrar_evento_rrhh(
            accion="ERROR_RRHH_OPERATIVO",
            resultado=EventoOperativo.Resultado.ERROR,
            descripcion="Una operación de RRHH terminó con un error interno.",
            entidad_tipo=entidad_tipo, entidad_id=entidad_id,
            entidad_etiqueta=f"{entidad_tipo} {entidad_id}", actor=usuario,
            referencias=referencias or {},
            metadatos={"operacion": operacion, "codigo_error": "ERROR_INTERNO"},
        )
    except Exception:
        return None

from .forms import (
    ConstanciaLaboralFirmadaForm,
    ConstanciaLaboralForm,
    ContratoFirmadoForm,
    ContratoBorradorForm,
    DetalleHorarioLaboralForm,
    DetalleResguardoFormSet,
    DiaNoLaborableForm,
    DocumentoTrabajadorForm,
    HorarioLaboralForm,
    ImportacionAsistenciaForm,
    IncapacidadTrabajadorForm,
    PlantillaContratoNuevaForm,
    PlantillaDocumentoForm,
    ResguardoFirmadoForm,
    ResguardoTrabajadorForm,
    SolicitudVacacionesForm,
    TrabajadorForm,
    BajaTrabajadorForm,
    CancelacionBajaForm,
    DocumentoExpedienteTipoForm,
    ActaAdministrativaFirmadaForm,
    ActaAdministrativaForm,
    MemorandumForm,
    MemorandumFirmadoForm,
    CartaRecomendacionForm,
    CartaRecomendacionFirmadaForm,
    RenunciaVoluntariaFirmadaForm,
    CierreResguardoForm,
    MovimientoCierreResguardoFormSet,
    ResguardoColectivoForm,
    ParticipanteResguardoColectivoFormSet,
    DetalleResguardoColectivoFormSet,
    AsignacionDetalleResguardoColectivoFormSet,
    crear_asignacion_detalle_resguardo_colectivo_formset,
    ResguardoColectivoFirmadoForm,
    MovimientoArticuloColectivoForm,
    ReposicionIndividualColectivaForm,
    ReposicionCompartidaForm,
    SalidaParticipanteColectivoForm,
    ReincorporacionParticipanteColectivoForm,
    SeguimientoIntencionRenunciaForm,
    ConfirmacionReincorporacionIncapacidadForm,
    AvisoInfonavitForm,
    VerificacionCreditoInfonavitForm,
    PersonalExternoForm,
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
    Puesto,
    ResguardoTrabajador,
    DetalleResguardoTrabajador,
    CierreResguardoTrabajador,
    DetalleCierreResguardoTrabajador,
    SolicitudVacaciones,
    Trabajador,
    BajaTrabajador,
    ActaAdministrativa,
    Memorandum,
    CartaRecomendacion,
    IntencionRenuncia,
    RenunciaVoluntaria,
    ResguardoColectivo,
    ParticipanteResguardoColectivo,
    DetalleResguardoColectivo,
    AsignacionDetalleResguardoColectivo,
    MovimientoArticuloResguardoColectivo,
    AvisoInfonavit,
    CreditoInfonavit,
    DescuentoProgramadoInfonavit,
    PersonalExterno,
)
from .services.contratos_service import generar_contrato_docx_nuevo
from .services.resguardos_cierre_service import (
    cantidad_pendiente_detalle,
    cantidad_resuelta_detalle,
    registrar_cierre_resguardo,
)
from .services.resguardos_colectivos_service import (
    cantidad_pendiente_detalle_colectivo,
    cerrar_resguardo_colectivo,
    registrar_movimiento_articulo_colectivo,
    registrar_reincorporacion_participante_colectivo,
    registrar_reposicion_asignacion_colectiva,
    registrar_reposicion_compartida,
    registrar_salida_participante_colectivo,
)
from .services.resguardos_colectivos_documento_service import (
    generar_resguardo_colectivo_docx,
    tipo_plantilla_resguardo_colectivo,
)
from .services.plantillas_service import obtener_plantilla_para_empresa
from .services.constancias_service import generar_constancia_docx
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
    obtener_participaciones_colectivas_pendientes,
    obtener_resguardos_pendientes_devolucion,
    recibir_renuncia_firmada,
)
from .services.intenciones_renuncia_service import registrar_seguimiento_intencion
from .services.infonavit_service import (
    registrar_aviso_infonavit,
    sincronizar_declaracion_trabajador,
    verificar_credito_infonavit,
    confirmar_descuento_programado,
    omitir_descuento_programado,
    sincronizar_notificaciones_descuentos_infonavit,
)
from .services.incapacidades_service import (
    confirmar_reincorporacion_incapacidad,
    incapacidades_pendientes_reincorporacion,
)

from .services.expedientes_service import (
    DOCUMENTOS_REPORTE_EXPEDIENTE,
    construir_reporte_documentos_faltantes,
    obtener_nombre_documento_por_clave,
)
from .services.expedientes_service import obtener_estado_expediente_completo
from .constants import obtener_documentos_expediente
from .services.vacaciones_service import calcular_resumen_vacaciones
from django.db.models import Case, When, Value, IntegerField

from .services.actas_service import generar_acta_administrativa_docx
from .services.memorandums_service import generar_memorandum_docx
from .services.cartas_recomendacion_service import generar_carta_recomendacion_docx
from .services.documentos_trabajador_service import guardar_documento_trabajador

from apps.recursos_humanos.services.cuentas_trabajador_service import (
    actualizar_rol_cuenta_trabajador,
    crear_cuenta_trabajador,
    validar_edicion_propia_trabajador,
    validar_autoridad_administrativa_trabajador,
)

from django.views.decorators.http import require_POST


def _preparar_resguardo_para_consulta(resguardo):
    """Calcula el avance del resguardo sin persistir información."""
    total_entregado = 0
    total_resuelto = 0
    tiene_pendientes = False
    tiene_articulos_por_clasificar = False

    for detalle in resguardo.detalles.all():
        resuelto = cantidad_resuelta_detalle(detalle)
        pendiente = cantidad_pendiente_detalle(detalle)
        detalle.cantidad_resuelta_visual = resuelto
        detalle.cantidad_pendiente_visual = pendiente
        total_entregado += detalle.cantidad
        total_resuelto += resuelto
        tiene_pendientes = tiene_pendientes or pendiente > 0
        tiene_articulos_por_clasificar = (
            tiene_articulos_por_clasificar
            or detalle.tipo_control == detalle.TipoControl.POR_CLASIFICAR
        )

    resguardo.total_entregado_visual = total_entregado
    resguardo.total_resuelto_visual = total_resuelto
    resguardo.total_pendiente_visual = total_entregado - total_resuelto
    resguardo.tiene_pendientes_visual = tiene_pendientes
    resguardo.tiene_articulos_por_clasificar_visual = tiene_articulos_por_clasificar
    return resguardo


@login_required
@permiso_modulo_required("RRHH", "ver")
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


def _destinatarios_seleccionados_memorandum(request, memorandum=None):
    if request.method == "POST":
        ids = request.POST.getlist("destinatarios")
    elif memorandum and memorandum.pk:
        ids = memorandum.destinatarios.values_list("pk", flat=True)
    else:
        ids = []

    return list(
        Trabajador.objects.filter(pk__in=ids)
        .select_related("empresa", "area", "puesto")
        .order_by("nombre", "apellido_paterno", "apellido_materno")
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandum_buscar_trabajadores(request):
    termino = request.GET.get("q", "").strip()
    empresa_id = request.GET.get("empresa", "").strip()
    if len(termino) < 2:
        return JsonResponse({"resultados": []})

    trabajadores = (
        Trabajador.objects.filter(activo=True)
        .exclude(
            estado_laboral__in=[
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            ]
        )
        .select_related("empresa", "area", "puesto")
    )
    if empresa_id.isdigit():
        trabajadores = trabajadores.filter(empresa_id=empresa_id)
    trabajadores = trabajadores.filter(
        Q(nombre__icontains=termino)
        | Q(apellido_paterno__icontains=termino)
        | Q(apellido_materno__icontains=termino)
        | Q(curp__icontains=termino)
        | Q(rfc__icontains=termino)
        | Q(area__nombre__icontains=termino)
        | Q(puesto__nombre__icontains=termino)
    ).order_by("nombre", "apellido_paterno", "apellido_materno")[:20]

    return JsonResponse(
        {
            "resultados": [
                {
                    "id": trabajador.pk,
                    "nombre": trabajador.nombre_completo,
                    "empresa_id": trabajador.empresa_id,
                    "area": (
                        trabajador.area.nombre if trabajador.area_id else "Sin área"
                    ),
                    "puesto": (
                        trabajador.puesto.nombre
                        if trabajador.puesto_id
                        else "Sin puesto"
                    ),
                }
                for trabajador in trabajadores
            ]
        }
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
@require_safe
def renuncia_download_generada(request, pk):
    renuncia = get_object_or_404(RenunciaVoluntaria, pk=pk, activo=True)

    if not renuncia.documento_generado:
        raise Http404("La renuncia no tiene documento generado.")

    return respuesta_archivo_privado(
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
@require_safe
def renuncia_download_firmada(request, pk):
    renuncia = get_object_or_404(RenunciaVoluntaria, pk=pk, activo=True)

    if not renuncia.documento_firmado:
        raise Http404("La renuncia no tiene documento firmado.")

    return respuesta_archivo_privado(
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
            "intencion_renuncia",
        ),
        pk=pk,
        activo=True,
    )

    if (
        not renuncia.intencion_renuncia_id
        or renuncia.intencion_renuncia.estado
        != IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH
    ):
        messages.error(
            request,
            "Dirección todavía no ha dado luz verde para que RH reciba esta renuncia.",
        )
        return redirect("/recursos-humanos/renuncias/?embed=1")

    if request.method == "POST":
        form = RenunciaVoluntariaFirmadaForm(
            request.POST, request.FILES, instance=renuncia
        )

        if form.is_valid():
            try:
                with transaction.atomic():
                    estado_anterior = renuncia.estado
                    renuncia = form.save(commit=False)
                    renuncia.estado = RenunciaVoluntaria.EstadoRenuncia.FIRMADA
                    renuncia.save()
                    _auditar_documento_laboral(
                        objeto=renuncia, usuario=request.user, operacion="FIRMADO",
                        tipo_documento="RENUNCIA_VOLUNTARIA",
                        trabajador_id=renuncia.trabajador_id,
                        estado_anterior=estado_anterior,
                    )
                    baja, creada = recibir_renuncia_firmada(
                        renuncia=renuncia,
                        usuario_recibe=request.user,
                    )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                mensaje = "Renuncia recibida por RH correctamente."
                if creada:
                    mensaje += " Se preparó la baja laboral para su revisión."
                else:
                    mensaje += " La baja laboral existente fue vinculada al flujo."
                messages.success(request, mensaje)
                return redirect(f"/recursos-humanos/bajas/{baja.id}/?embed=1")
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
        .prefetch_related(
            Prefetch(
                "bajas_laborales_origen",
                queryset=BajaTrabajador.objects.filter(
                    activo=True,
                    estado__in=[
                        BajaTrabajador.EstadoBaja.REGISTRADA,
                        BajaTrabajador.EstadoBaja.CONFIRMADA,
                    ],
                ).order_by("-fecha_baja", "-id"),
                to_attr="bajas_vigentes",
            )
        )
        .filter(activo=True)
        .order_by("-fecha_renuncia", "-id")
    )

    for renuncia in renuncias:
        renuncia.baja_laboral = (
            renuncia.bajas_vigentes[0] if renuncia.bajas_vigentes else None
        )

    return render(
        request,
        "recursos_humanos/renuncias/index.html",
        {
            "intenciones": intenciones,
            "renuncias": renuncias,
        },
    )


@login_required
@permiso_modulo_required("DIRECCION", "editar")
def intencion_renuncia_seguimiento(request, pk):
    intencion = get_object_or_404(
        IntencionRenuncia.objects.select_related(
            "trabajador",
            "trabajador__empresa",
            "trabajador__area",
            "trabajador__puesto",
            "atendido_por",
        ),
        pk=pk,
        activo=True,
    )

    if intencion.estado not in {
        IntencionRenuncia.EstadoIntencion.PENDIENTE,
        IntencionRenuncia.EstadoIntencion.CONTACTADO,
        IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
    }:
        messages.info(request, "La intención ya tiene un resultado definitivo.")
        return redirect("/recursos-humanos/renuncias/?embed=1")

    if request.method == "POST":
        form = SeguimientoIntencionRenunciaForm(request.POST, instance=intencion)
        if form.is_valid():
            estado_nuevo = form.cleaned_data["estado"]
            if (
                estado_nuevo
                == IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH
                and not usuario_tiene_permiso(request.user, "DIRECCION", "autorizar")
            ):
                form.add_error(
                    "estado",
                    "Dar luz verde a RH requiere autorización de Dirección.",
                )
            else:
                try:
                    registrar_seguimiento_intencion(
                        intencion=intencion,
                        estado=estado_nuevo,
                        observaciones=form.cleaned_data.get("observaciones_rh"),
                        usuario=request.user,
                    )
                except ValidationError as error:
                    form.add_error(None, error)
                else:
                    if (
                        estado_nuevo
                        == IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH
                    ):
                        crear_notificacion_sistema(
                            titulo="Renuncia autorizada para recepción",
                            mensaje=(
                                f"Dirección autorizó a RH recibir la renuncia de "
                                f"{intencion.trabajador.nombre_completo}."
                            ),
                            tipo=NotificacionSistema.TipoNotificacion.ALERTA,
                            modulo_origen="DIRECCION",
                            modulo_destino=NotificacionSistema.ModuloDestino.RRHH,
                            url_destino="/recursos-humanos/renuncias/?embed=1",
                            tab_id="rh-renuncias-voluntarias",
                            tab_title="RH - Renuncias voluntarias",
                            tab_icon="bi-file-earmark-check",
                            referencia_modelo="IntencionRenuncia",
                            referencia_id=intencion.id,
                        )
                    messages.success(request, "Seguimiento de intención registrado.")
                    return redirect("/recursos-humanos/renuncias/?embed=1")
    else:
        estado_inicial = (
            intencion.estado
            if intencion.estado
            in {
                IntencionRenuncia.EstadoIntencion.CONTACTADO,
                IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
            }
            else IntencionRenuncia.EstadoIntencion.CONTACTADO
        )
        form = SeguimientoIntencionRenunciaForm(
            instance=intencion,
            initial={"estado": estado_inicial},
        )

    return render(
        request,
        "recursos_humanos/renuncias/seguimiento_intencion.html",
        {"form": form, "intencion": intencion},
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


def _trabajador_tiene_expediente_historico(trabajador):
    return not trabajador.activo or trabajador.estado_laboral in {
        Trabajador.EstadoLaboral.BAJA,
        Trabajador.EstadoLaboral.FINIQUITADO,
    }


def _bloquear_operacion_expediente_historico(request, trabajador):
    if not _trabajador_tiene_expediente_historico(trabajador):
        return None
    messages.error(
        request,
        "El expediente es histórico y no admite nuevas operaciones.",
    )
    return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")


def _trabajadores_filtrados(request, *, solo_bajas=False, incluir_todos=False):
    trabajadores = Trabajador.objects.select_related(
        "empresa", "area", "puesto"
    )

    busqueda = request.GET.get("q", "").strip()
    sexo = request.GET.get("sexo", "").strip()
    empresa_id = request.GET.get("empresa", "").strip()
    area_id = request.GET.get("area", "").strip()
    puesto_id = request.GET.get("puesto", "").strip()
    estado_laboral = request.GET.get("estado_laboral", "").strip()
    estado_expediente = request.GET.get("estado_expediente", "").strip()

    if incluir_todos:
        pass
    elif solo_bajas:
        trabajadores = trabajadores.filter(
            Q(estado_laboral=Trabajador.EstadoLaboral.BAJA)
            | Q(estado_laboral=Trabajador.EstadoLaboral.FINIQUITADO)
            | Q(activo=False)
        )
    elif estado_laboral:
        trabajadores = trabajadores.filter(estado_laboral=estado_laboral)
    else:
        trabajadores = trabajadores.filter(activo=True).exclude(
            estado_laboral__in=[
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            ]
        )

    if busqueda:
        trabajadores = trabajadores.filter(
            Q(nombre__icontains=busqueda)
            | Q(apellido_paterno__icontains=busqueda)
            | Q(apellido_materno__icontains=busqueda)
            | Q(curp__icontains=busqueda)
            | Q(rfc__icontains=busqueda)
            | Q(nss__icontains=busqueda)
        )
    if sexo:
        trabajadores = trabajadores.filter(sexo=sexo)
    if empresa_id:
        trabajadores = trabajadores.filter(empresa_id=empresa_id)
    if area_id:
        trabajadores = trabajadores.filter(area_id=area_id)
    if puesto_id:
        trabajadores = trabajadores.filter(puesto_id=puesto_id)
    if estado_expediente in Trabajador.EstadoExpediente.values:
        trabajadores = trabajadores.filter(estado_expediente=estado_expediente)
    orden = request.GET.get("orden", "antiguedad_desc").strip()
    fecha_orden = (
        F("fecha_ingreso").desc(nulls_last=True)
        if orden == "antiguedad_asc"
        else F("fecha_ingreso").asc(nulls_last=True)
    )
    return trabajadores.order_by(
        fecha_orden, "apellido_paterno", "apellido_materno", "nombre", "pk"
    )


def _contexto_catalogos_trabajadores(request, trabajadores, *, solo_bajas=False):
    filtros_contables = ("q", "empresa", "area", "puesto", "sexo")
    if not solo_bajas:
        filtros_contables += ("estado_laboral", "estado_expediente")
    orden_actual = request.GET.get("orden", "antiguedad_desc")
    parametros_orden = request.GET.copy()
    parametros_orden["orden"] = (
        "antiguedad_desc" if orden_actual == "antiguedad_asc" else "antiguedad_asc"
    )
    contexto = {
        "trabajadores": trabajadores,
        "empresas": Empresa.objects.filter(activa=True).order_by("nombre_comercial"),
        "areas": Area.objects.filter(activa=True).order_by("nombre"),
        "puestos": Puesto.objects.filter(activo=True).order_by("nombre"),
        "estados_laborales": Trabajador.EstadoLaboral.choices,
        "estados_expediente": Trabajador.EstadoExpediente.choices,
        "sexos": Trabajador.Sexo.choices,
        "solo_bajas": solo_bajas,
        "filtros": request.GET,
        "cantidad_filtros_activos": sum(
            bool(request.GET.get(nombre, "").strip()) for nombre in filtros_contables
        ),
        "orden_antiguedad": orden_actual,
        "url_orden_antiguedad": parametros_orden.urlencode(),
    }
    if (
        not solo_bajas
        and usuario_tiene_permiso(request.user, "RRHH", "crear")
    ):
        from apps.reglamento.models import ChecklistInduccion

        contexto["inducciones_pendientes_alta"] = (
            ChecklistInduccion.objects.select_related("registrado_por")
            .filter(activo=True, trabajador__isnull=True)
            .exclude(estado=ChecklistInduccion.EstadoChecklist.CANCELADO)
            .order_by("-fecha_induccion", "-pk")
        )
    return contexto


def _normalizar_referencia_induccion(valor):
    if valor in (None, ""):
        return None

    texto = str(valor).strip()
    if not texto.isdigit() or int(texto) <= 0:
        raise ValidationError("La referencia de inducción no es válida.")
    return int(texto)


def _referencia_induccion_para_alta(request):
    """Exige que GET y POST conserven la misma inducción durante el alta."""
    referencia_get = _normalizar_referencia_induccion(
        request.GET.get("induccion")
    )
    if request.method != "POST":
        return referencia_get

    referencia_post = _normalizar_referencia_induccion(
        request.POST.get("induccion")
    )
    if referencia_get is None and referencia_post is None:
        return None
    if (
        referencia_get is None
        or referencia_post is None
        or referencia_get != referencia_post
    ):
        raise ValidationError(
            "La referencia de inducción cambió durante el alta. "
            "Vuelve a abrir el registro desde la bandeja de RRHH."
        )
    return referencia_get


def _induccion_para_alta(request, *, bloquear=False):
    induccion_id = _referencia_induccion_para_alta(request)
    if induccion_id is None:
        return None

    from apps.reglamento.models import ChecklistInduccion

    # En la sección atómica se bloquea únicamente esta tabla. Evitamos
    # select_related() para no intentar bloquear relaciones anulables en MariaDB.
    queryset = ChecklistInduccion.objects.all()
    if bloquear:
        queryset = queryset.select_for_update()
    try:
        induccion = queryset.get(pk=induccion_id)
    except ChecklistInduccion.DoesNotExist as error:
        raise ValidationError(
            "La inducción indicada no existe o dejó de estar disponible."
        ) from error

    if not induccion.activo:
        raise ValidationError(
            "La inducción está inactiva y no puede iniciar un alta de trabajador."
        )
    if induccion.estado == ChecklistInduccion.EstadoChecklist.CANCELADO:
        raise ValidationError(
            "La inducción está cancelada y no puede iniciar un alta de trabajador."
        )
    return induccion


def _nombre_inicial_desde_induccion(nombre_completo):
    """Separa solo para precarga editable; RRHH conserva la decisión final."""
    partes = " ".join((nombre_completo or "").split()).split(" ")
    if len(partes) >= 3:
        return {
            "nombre": " ".join(partes[:-2]),
            "apellido_paterno": partes[-2],
            "apellido_materno": partes[-1],
        }
    if len(partes) == 2:
        return {"nombre": partes[0], "apellido_paterno": partes[1]}
    return {"nombre": partes[0]} if partes and partes[0] else {}


def _coincidencia_catalogo_unica(queryset, *, etiqueta, valor):
    coincidencias = list(queryset.order_by("pk")[:2])
    if len(coincidencias) == 1:
        return coincidencias[0], None
    if not coincidencias:
        return None, (
            f"No se encontró una opción activa de {etiqueta} para “{valor}”. "
            "RRHH debe seleccionarla manualmente."
        )
    return None, (
        f"Hay más de una opción activa de {etiqueta} para “{valor}”. "
        "RRHH debe seleccionar la correcta manualmente."
    )


def _datos_iniciales_desde_induccion(induccion):
    if not induccion:
        return {}, []

    iniciales = _nombre_inicial_desde_induccion(induccion.nombre_mostrado)
    advertencias = [
        "La fecha de inducción es solo una referencia; confirma por separado "
        "la fecha laboral de ingreso."
    ]

    empresa, advertencia = _coincidencia_catalogo_unica(
        Empresa.objects.filter(
            activa=True,
            nombre_comercial__iexact=induccion.empresa_mostrada,
        ),
        etiqueta="empresa",
        valor=induccion.empresa_mostrada,
    )
    if advertencia:
        advertencias.append(advertencia)
    area, advertencia = _coincidencia_catalogo_unica(
        Area.objects.filter(
            activa=True,
            nombre__iexact=induccion.area_mostrada,
        ),
        etiqueta="área",
        valor=induccion.area_mostrada,
    )
    if advertencia:
        advertencias.append(advertencia)
    puesto, advertencia = _coincidencia_catalogo_unica(
        Puesto.objects.filter(
            activo=True,
            nombre__iexact=induccion.puesto_mostrado,
        ),
        etiqueta="puesto",
        valor=induccion.puesto_mostrado,
    )
    if advertencia:
        advertencias.append(advertencia)
    if empresa:
        iniciales["empresa"] = empresa
    if area:
        iniciales["area"] = area
    if puesto:
        iniciales["puesto"] = puesto
    return iniciales, advertencias


@login_required
@permiso_modulo_required("RRHH", "ver")
def trabajadores_index(request):
    trabajadores = _trabajadores_filtrados(request)

    return render(
        request,
        "recursos_humanos/trabajadores/index.html",
        _contexto_catalogos_trabajadores(request, trabajadores),
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def trabajadores_bajas(request):
    trabajadores = _trabajadores_filtrados(request, solo_bajas=True)
    return render(
        request,
        "recursos_humanos/trabajadores/index.html",
        _contexto_catalogos_trabajadores(request, trabajadores, solo_bajas=True),
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def trabajadores_exportar(request):
    trabajadores = _trabajadores_filtrados(request, incluir_todos=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Trabajadores activos"
    ws_bajas = wb.create_sheet("Bajas")
    encabezados = [
        "ID",
        "TRABAJADOR",
        "EMPRESA",
        "ÁREA",
        "PUESTO",
        "SEXO",
        "FECHA DE INGRESO",
        "ESTADO LABORAL",
        "ACTIVO",
        "TELÉFONO",
        "CORREO",
    ]
    ws.append(encabezados)
    ws_bajas.append(encabezados + ["FECHA DE BAJA"])
    for trabajador in trabajadores:
        es_baja = not trabajador.activo or trabajador.estado_laboral in (
            Trabajador.EstadoLaboral.BAJA,
            Trabajador.EstadoLaboral.FINIQUITADO,
        )
        destino = ws_bajas if es_baja else ws
        destino.append(
            [
                trabajador.pk,
                trabajador.nombre_completo,
                getattr(trabajador.empresa, "nombre_comercial", "") or "",
                trabajador.area.nombre,
                trabajador.puesto.nombre,
                trabajador.get_sexo_display(),
                trabajador.fecha_ingreso,
                trabajador.get_estado_laboral_display(),
                "SÍ" if trabajador.activo else "NO",
                trabajador.telefono or "",
                trabajador.correo or "",
            ]
            + ([trabajador.fecha_baja] if es_baja else [])
        )
    fill = PatternFill("solid", fgColor="17365D")
    for hoja in wb:
        for cell in hoja[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = fill
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )
        hoja.freeze_panes = "A2"
        hoja.auto_filter.ref = hoja.dimensions
        for indice, ancho in enumerate(
            [10, 34, 24, 24, 24, 16, 18, 20, 12, 18, 32, 18], 1
        ):
            hoja.column_dimensions[get_column_letter(indice)].width = ancho
        for fila in hoja.iter_rows(min_row=2):
            for cell in fila:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if isinstance(cell.value, date):
                    cell.number_format = "dd/mm/yyyy"
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0
    output = BytesIO()
    wb.save(output)
    nombre = "trabajadores"
    response = HttpResponse(
        output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{nombre}_{timezone.localdate():%Y-%m-%d}.xlsx"'
    )
    return response


@login_required
@permiso_modulo_required("RRHH", "crear")
def trabajador_create(request):
    error_referencia_induccion = None
    try:
        induccion = _induccion_para_alta(request)
    except ValidationError as error:
        induccion = None
        error_referencia_induccion = error

    if error_referencia_induccion and request.method != "POST":
        for mensaje in error_referencia_induccion.messages:
            messages.error(request, mensaje)
        return redirect("recursos_humanos:trabajadores")

    if induccion and induccion.trabajador_id:
        messages.info(
            request,
            "Esta inducción ya está vinculada a un trabajador registrado.",
        )
        return redirect(
            f"/recursos-humanos/trabajadores/{induccion.trabajador_id}/?embed=1"
        )

    if request.method == "POST":
        form = TrabajadorForm(request.POST, request.FILES)
        if error_referencia_induccion:
            form.is_valid()
            for mensaje in error_referencia_induccion.messages:
                form.add_error(None, mensaje)
        elif form.is_valid():
            try:
                with transaction.atomic():
                    induccion_bloqueada = _induccion_para_alta(
                        request,
                        bloquear=True,
                    )
                    if (
                        induccion_bloqueada
                        and induccion_bloqueada.trabajador_id
                    ):
                        raise ValidationError(
                            "La inducción ya fue utilizada para registrar a otro trabajador."
                        )

                    trabajador = form.save(commit=False)
                    trabajador.estado_laboral = Trabajador.EstadoLaboral.ACTIVO
                    trabajador.activo = True
                    trabajador.fecha_baja = None
                    trabajador.usuario = None
                    validar_autoridad_administrativa_trabajador(request.user, trabajador)
                    trabajador.save()

                    cuenta = crear_cuenta_trabajador(trabajador)

                    credito, creado = sincronizar_declaracion_trabajador(
                        trabajador, actor=request.user
                    )
                    registrar_evento_rrhh(
                        accion="TRABAJADOR_CREADO",
                        descripcion="Se registró un trabajador.",
                        entidad_tipo="Trabajador", entidad_id=trabajador.pk,
                        entidad_etiqueta=f"Trabajador {trabajador.pk}", actor=request.user,
                        despues={"estado": {"estado_laboral": trabajador.estado_laboral,
                                             "activo": trabajador.activo},
                                  "atributos": {"empresa_id": trabajador.empresa_id,
                                                "area_id": trabajador.area_id,
                                                "puesto_id": trabajador.puesto_id}},
                        referencias={"trabajador_id": trabajador.pk,
                                     "empresa_id": trabajador.empresa_id,
                                     "area_id": trabajador.area_id,
                                     "puesto_id": trabajador.puesto_id,
                                     "usuario_id": trabajador.usuario_id},
                        clave_deduplicacion=f"rrhh:trabajador:creado:{trabajador.pk}",
                    )

                    if induccion_bloqueada:
                        induccion_bloqueada.trabajador = trabajador
                        induccion_bloqueada.save(update_fields=[
                            "trabajador", "actualizado_en",
                        ])
                        registrar_evento_rrhh(
                            accion="CHECKLIST_INDUCCION_ACTUALIZADO",
                            descripcion=(
                                "Se vinculó un checklist de inducción con el alta "
                                "formal de un trabajador."
                            ),
                            entidad_tipo="ChecklistInduccion",
                            entidad_id=induccion_bloqueada.pk,
                            entidad_etiqueta=(
                                f"Checklist {induccion_bloqueada.pk}"
                            ),
                            actor=request.user,
                            referencias={
                                "checklist_id": induccion_bloqueada.pk,
                                "trabajador_id": trabajador.pk,
                                "empresa_id": trabajador.empresa_id,
                                "area_id": trabajador.area_id,
                                "puesto_id": trabajador.puesto_id,
                            },
                            metadatos={
                                "campos_modificados": ["trabajador"],
                                "canal": "ALTA_RRHH_DESDE_INDUCCION",
                            },
                            modulo="REGLAMENTO",
                            clave_deduplicacion=(
                                "reglamento:checklist:"
                                f"{induccion_bloqueada.pk}:trabajador:{trabajador.pk}"
                            ),
                        )

            except IntegrityError:
                form.add_error(
                    None,
                    "No se guardó el alta: existe un conflicto de identidad o de cuenta. Revisa si otro usuario acaba de registrar al trabajador.",
                )
            except ValidationError as error:
                for mensaje in error.messages:
                    form.add_error(None, mensaje)

            else:
                messages.success(request, "Trabajador registrado correctamente")
                return render(
                    request,
                    "recursos_humanos/trabajadores/credenciales.html",
                    {
                        "trabajador": trabajador,
                        "username": cuenta["username"],
                        "password_temporal": cuenta["password_temporal"],
                        "rol": cuenta["rol"],
                        "credito_infonavit": credito if creado else None,
                    },
                )

        advertencias_precarga = []
    else:
        iniciales, advertencias_precarga = _datos_iniciales_desde_induccion(
            induccion
        )
        form = TrabajadorForm(
            initial=iniciales,
        )

    return render(
        request,
        "recursos_humanos/trabajadores/form.html",
        {
            "form": form,
            "modo": "crear",
            "titulo": "Nuevo trabajador",
            "induccion_origen": induccion,
            "advertencias_precarga": advertencias_precarga,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def trabajador_update(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)
    estado_anterior = {
        "estado_laboral": trabajador.estado_laboral, "activo": trabajador.activo,
        "empresa_id": trabajador.empresa_id, "area_id": trabajador.area_id,
        "puesto_id": trabajador.puesto_id,
        "estado_expediente": trabajador.estado_expediente,
    }

    if request.method == "POST":
        form = TrabajadorForm(request.POST, request.FILES, instance=trabajador)

        if form.is_valid():
            try:
                with transaction.atomic():
                    anterior_bloqueado = Trabajador.objects.select_for_update().get(pk=trabajador.pk)
                    validar_edicion_propia_trabajador(request.user, anterior_bloqueado, form.instance)
                    validar_autoridad_administrativa_trabajador(request.user, form.instance, anterior=anterior_bloqueado)
                    trabajador = form.save()

                    actualizar_rol_cuenta_trabajador(trabajador)

                    credito, creado = sincronizar_declaracion_trabajador(
                        trabajador, actor=request.user
                    )
                    estado_posterior = {
                        "estado_laboral": trabajador.estado_laboral,
                        "activo": trabajador.activo, "empresa_id": trabajador.empresa_id,
                        "area_id": trabajador.area_id, "puesto_id": trabajador.puesto_id,
                        "estado_expediente": trabajador.estado_expediente,
                    }
                    cambios = sorted(
                        set(form.changed_data)
                        | {
                            campo for campo in estado_posterior
                            if estado_anterior[campo] != estado_posterior[campo]
                        }
                    )
                    if cambios:
                        registrar_evento_rrhh(
                            accion="TRABAJADOR_EDITADO",
                            descripcion="Se actualizaron datos laborales de un trabajador.",
                            entidad_tipo="Trabajador", entidad_id=trabajador.pk,
                            entidad_etiqueta=f"Trabajador {trabajador.pk}", actor=request.user,
                            antes={"atributos": estado_anterior},
                            despues={"atributos": estado_posterior},
                            referencias={"trabajador_id": trabajador.pk,
                                         "empresa_id": trabajador.empresa_id,
                                         "area_id": trabajador.area_id,
                                         "puesto_id": trabajador.puesto_id},
                            metadatos={"campos_modificados": cambios},
                        )
            except ValidationError as error:
                for mensaje in error.messages:
                    form.add_error(None, mensaje)
            else:
                messages.success(request, "Trabajador actualizado correctamente")
                if creado:
                    messages.info(
                        request,
                        "Se abrió el expediente Infonavit. Falta verificarlo en el portal.",
                    )
                    destino = f"/recursos-humanos/infonavit/{credito.id}/?embed=1"
                else:
                    destino = "/recursos-humanos/trabajadores/?embed=1"
                if request.GET.get("wt"):
                    destino += f"&wt={request.GET['wt']}"
                return redirect(destino)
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
@permiso_modulo_required("RRHH", "ver")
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
    memorandums_recibidos = (
        Memorandum.objects.filter(
            Q(trabajador=trabajador) | Q(destinatarios=trabajador),
            activo=True,
        )
        .select_related("empresa")
        .distinct()
        .order_by("-fecha_emision", "-pk")
    )

    return render(
        request,
        "recursos_humanos/trabajadores/detail.html",
        {
            "trabajador": trabajador,
            "memorandums_recibidos": memorandums_recibidos,
        },
    )


def _snapshot_personal_externo(persona):
    return {
        "estado": persona.estado,
        "modalidad": persona.modalidad,
        "empresa_id": persona.empresa_id,
        "area_id": persona.area_id,
        "puesto_id": persona.puesto_id,
        "usuario_id": persona.usuario_id,
        "supervisor_id": persona.supervisor_interno_id,
        "supervisor_trabajador_legacy_id": persona.supervisor_trabajador_legacy_id,
        "fecha_inicio": persona.fecha_inicio.isoformat() if persona.fecha_inicio else None,
        "fecha_termino": persona.fecha_termino.isoformat() if persona.fecha_termino else None,
    }


@login_required
@permiso_modulo_required("RRHH", "ver")
def personal_externo_index(request):
    personas = PersonalExterno.objects.select_related(
        "empresa", "area", "usuario", "supervisor_interno", "supervisor_trabajador_legacy"
    )
    busqueda = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    modalidad = request.GET.get("modalidad", "").strip()
    if busqueda:
        personas = personas.filter(
            Q(nombre__icontains=busqueda)
            | Q(apellido_paterno__icontains=busqueda)
            | Q(apellido_materno__icontains=busqueda)
            | Q(correo__icontains=busqueda)
        )
    if estado in PersonalExterno.Estado.values:
        personas = personas.filter(estado=estado)
    if modalidad:
        personas = personas.filter(modalidad=modalidad)
    modalidades = (
        PersonalExterno.objects.exclude(modalidad="")
        .order_by("modalidad").values_list("modalidad", flat=True).distinct()
    )
    return render(request, "recursos_humanos/personal_externo/index.html", {
        "personas": personas,
        "estados": PersonalExterno.Estado.choices,
        "modalidades": [(valor, valor) for valor in modalidades],
        "filtros": request.GET,
    })


@login_required
@permiso_modulo_required("RRHH", "crear")
def personal_externo_create(request):
    form = PersonalExternoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            persona = form.save(commit=False)
            persona.creado_por = request.user
            persona.actualizado_por = request.user
            persona.save()
            registrar_evento_rrhh(
                accion="PERSONAL_EXTERNO_CREADO",
                descripcion="Se registró una persona externa.",
                entidad_tipo="PersonalExterno", entidad_id=persona.pk,
                entidad_etiqueta=f"Personal externo {persona.pk}", actor=request.user,
                despues={"atributos": _snapshot_personal_externo(persona)},
                referencias={"personal_externo_id": persona.pk,
                             "empresa_id": persona.empresa_id,
                             "area_id": persona.area_id,
                             "usuario_id": persona.usuario_id},
            )
        messages.success(request, "Personal externo registrado correctamente")
        return redirect(f"/recursos-humanos/personal-externo/{persona.pk}/?embed=1")
    return render(request, "recursos_humanos/personal_externo/form.html", {
        "form": form, "titulo": "Registrar personal externo", "modo": "crear",
    })


@login_required
@permiso_modulo_required("RRHH", "ver")
def personal_externo_detail(request, pk):
    persona = get_object_or_404(PersonalExterno.objects.select_related(
        "empresa", "area", "usuario", "supervisor_interno", "supervisor_trabajador_legacy",
    ), pk=pk)
    return render(request, "recursos_humanos/personal_externo/detail.html", {
        "persona": persona,
    })


@login_required
@permiso_modulo_required("RRHH", "editar")
def personal_externo_update(request, pk):
    persona = get_object_or_404(PersonalExterno, pk=pk)
    anterior = _snapshot_personal_externo(persona)
    form = PersonalExternoForm(request.POST or None, instance=persona)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            persona = form.save(commit=False)
            persona.actualizado_por = request.user
            persona.save()
            posterior = _snapshot_personal_externo(persona)
            if form.changed_data:
                accion = (
                    "PERSONAL_EXTERNO_FINALIZADO"
                    if anterior["estado"] != PersonalExterno.Estado.FINALIZADO
                    and posterior["estado"] == PersonalExterno.Estado.FINALIZADO
                    else "PERSONAL_EXTERNO_EDITADO"
                )
                registrar_evento_rrhh(
                    accion=accion,
                    descripcion="Se actualizó el expediente de una persona externa.",
                    entidad_tipo="PersonalExterno", entidad_id=persona.pk,
                    entidad_etiqueta=f"Personal externo {persona.pk}", actor=request.user,
                    antes={"atributos": anterior}, despues={"atributos": posterior},
                    referencias={"personal_externo_id": persona.pk,
                                 "empresa_id": persona.empresa_id,
                                 "area_id": persona.area_id,
                                 "usuario_id": persona.usuario_id},
                    metadatos={"campos_modificados": sorted(form.changed_data)},
                )
        messages.success(request, "Personal externo actualizado correctamente")
        return redirect(f"/recursos-humanos/personal-externo/{persona.pk}/?embed=1")
    return render(request, "recursos_humanos/personal_externo/form.html", {
        "form": form, "persona": persona,
        "titulo": "Editar personal externo", "modo": "editar",
    })


@login_required
@permiso_modulo_required("RRHH", "editar")
def expediente_documento_tipo_upload(request, trabajador_id, tipo_documento):
    trabajador = get_object_or_404(Trabajador, pk=trabajador_id)
    bloqueo = _bloquear_operacion_expediente_historico(request, trabajador)
    if bloqueo:
        return bloqueo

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
        request.POST,
        request.FILES,
        tipo_documento=tipo_documento,
        trabajador=trabajador,
    )

    if form.is_valid():
        documento = form.save(commit=False)
        documento.trabajador = trabajador
        documento.tipo_documento = tipo_documento

        if not documento.nombre:
            documento.nombre = obtener_nombre_documento_por_clave(tipo_documento)

        guardar_documento_trabajador(documento=documento, trabajador=trabajador)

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
@permiso_modulo_required("RRHH", "ver")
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


def _origen_trabajador_detail_valido(request, trabajador_id):
    return request.GET.get("origen") == "trabajador_detail" and request.GET.get(
        "trabajador_id"
    ) == str(trabajador_id)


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
    bloqueo = _bloquear_operacion_expediente_historico(request, trabajador)
    if bloqueo:
        return bloqueo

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
@permiso_modulo_required("RRHH", "ver")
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
    resguardos = trabajador.resguardos.prefetch_related(
        "detalles",
        "cierres",
        "cierres__detalles",
    ).all()
    for resguardo in resguardos:
        _preparar_resguardo_para_consulta(resguardo)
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
            "opciones_descarga": (
                _opciones_descarga_expediente(_archivos_expediente_laboral(trabajador))
                if usuario_tiene_permiso(request.user, "RRHH", "editar")
                else []
            ),
            "resguardos": resguardos,
            "constancias": constancias,
            "incapacidades": incapacidades,
            "actas_administrativas": actas_administrativas,
            "es_expediente_historico": _trabajador_tiene_expediente_historico(
                trabajador
            ),
            "volver_trabajador_detail": _origen_trabajador_detail_valido(
                request, trabajador.id
            ),
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def documento_trabajador_create(request, trabajador_id):
    trabajador = get_object_or_404(Trabajador, pk=trabajador_id)
    bloqueo = _bloquear_operacion_expediente_historico(request, trabajador)
    if bloqueo:
        return bloqueo
    if request.method == "POST":
        form = DocumentoTrabajadorForm(request.POST, request.FILES)

        if form.is_valid():
            documento = form.save(commit=False)
            guardar_documento_trabajador(documento=documento, trabajador=trabajador)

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
@permiso_modulo_required("RRHH", "ver")
@require_safe
def documento_trabajador_download(request, pk):
    documento = get_object_or_404(DocumentoTrabajador, pk=pk)

    if not documento.archivo:
        raise Http404("El documento no tiene archivo asociado.")

    return respuesta_archivo_privado(
        documento.archivo.open("rb"),
        as_attachment=True,
        filename=documento.archivo.name.split("/")[-1],
    )


def _nombre_seguro_archivo(nombre):
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", nombre).strip("._")
    return base or "documento"


def _archivos_expediente_laboral(trabajador):
    """Construye el inventario descargable completo del expediente histórico."""
    archivos = []

    def agregar(carpeta, etiqueta, instancia, campo):
        archivo = getattr(instancia, campo, None)
        if archivo:
            archivos.append((carpeta, etiqueta, archivo))

    for documento in trabajador.documentos.filter(activo=True).order_by(
        "tipo_documento", "id"
    ):
        agregar(
            "01_documentos_personales",
            f"{documento.get_tipo_documento_display()}_{documento.nombre}",
            documento,
            "archivo",
        )
    for contrato in trabajador.contratos.all().order_by("id"):
        etiqueta = f"contrato_{contrato.pk}_{contrato.tipo_contrato_flujo_display}"
        agregar("02_contratos", f"{etiqueta}_generado", contrato, "archivo_generado")
        agregar("02_contratos", f"{etiqueta}_firmado", contrato, "archivo_firmado")
    for renuncia in trabajador.renuncias_voluntarias.all().order_by("id"):
        agregar(
            "03_renuncias_y_bajas",
            f"renuncia_{renuncia.pk}_generada",
            renuncia,
            "documento_generado",
        )
        agregar(
            "03_renuncias_y_bajas",
            f"renuncia_{renuncia.pk}_firmada",
            renuncia,
            "documento_firmado",
        )
    for baja in trabajador.bajas_laborales.all().order_by("id"):
        agregar(
            "03_renuncias_y_bajas",
            f"baja_{baja.pk}_{baja.get_estado_display()}",
            baja,
            "documento_baja",
        )
    for resguardo in trabajador.resguardos.all().order_by("id"):
        agregar(
            "04_resguardos",
            f"resguardo_{resguardo.pk}_generado",
            resguardo,
            "documento_generado",
        )
        agregar(
            "04_resguardos",
            f"resguardo_{resguardo.pk}_firmado",
            resguardo,
            "documento_firmado",
        )
    for acta in trabajador.actas_administrativas.all().order_by("id"):
        agregar("05_actas", f"acta_{acta.pk}_generada", acta, "documento_generado")
        agregar("05_actas", f"acta_{acta.pk}_firmada", acta, "documento_firmado")
    for constancia in trabajador.constancias_laborales.all().order_by("id"):
        agregar(
            "06_constancias",
            f"constancia_{constancia.pk}_generada",
            constancia,
            "documento_generado",
        )
        agregar(
            "06_constancias",
            f"constancia_{constancia.pk}_firmada",
            constancia,
            "documento_firmado",
        )
    for incapacidad in trabajador.incapacidades.all().order_by("id"):
        agregar(
            "07_incapacidades",
            f"incapacidad_{incapacidad.pk}_comprobante",
            incapacidad,
            "comprobante",
        )
    for vacaciones in trabajador.solicitudes_vacaciones.all().order_by("id"):
        agregar(
            "08_vacaciones",
            f"vacaciones_{vacaciones.pk}_generada",
            vacaciones,
            "documento_generado",
        )
        agregar(
            "08_vacaciones",
            f"vacaciones_{vacaciones.pk}_firmada",
            vacaciones,
            "documento_firmado",
        )
    for credito in trabajador.creditos_infonavit.all().order_by("id"):
        for aviso in credito.avisos.all().order_by("id"):
            agregar(
                "09_infonavit",
                f"credito_{credito.pk}_{aviso.get_tipo_display()}_{aviso.fecha_aviso:%Y-%m-%d}",
                aviso,
                "archivo",
            )
    for permiso in trabajador.permisos_laborales.all().order_by("id"):
        agregar(
            "10_permisos_sin_goce",
            f"permiso_{permiso.pk}_evidencia",
            permiso,
            "evidencia",
        )
    return archivos


def _opciones_descarga_expediente(archivos):
    from hashlib import sha256

    return [
        {
            "clave": sha256(
                f"{indice}|{carpeta}|{etiqueta}|{archivo.name}".encode()
            ).hexdigest(),
            "etiqueta": etiqueta,
            "carpeta": carpeta,
            "archivo": archivo,
        }
        for indice, (carpeta, etiqueta, archivo) in enumerate(archivos)
    ]


@login_required
@permiso_modulo_required("RRHH", "editar")
@require_http_methods(["GET", "POST"])
def expediente_documentos_zip(request, trabajador_id):
    trabajador = get_object_or_404(Trabajador, pk=trabajador_id)
    archivos = _archivos_expediente_laboral(trabajador)
    opciones = _opciones_descarga_expediente(archivos)
    error = None
    seleccionados = set(request.POST.getlist("documentos"))
    if request.method == "POST" and request.POST.get("alcance") != "todos":
        permitidos = {opcion["clave"] for opcion in opciones}
        if not seleccionados or not seleccionados.issubset(permitidos):
            error = "Selecciona al menos un documento disponible de este expediente."
        else:
            archivos = [
                (o["carpeta"], o["etiqueta"], o["archivo"])
                for o in opciones
                if o["clave"] in seleccionados
            ]
    if request.method == "GET":
        return render(
            request,
            "recursos_humanos/expedientes/descargar.html",
            {
                "trabajador": trabajador,
                "opciones": opciones,
                "error": None,
            },
        )
    if error and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"error": error}, status=400)
    if error:
        for opcion in opciones:
            opcion["seleccionado"] = opcion["clave"] in seleccionados
        return render(
            request,
            "recursos_humanos/expedientes/descargar.html",
            {
                "trabajador": trabajador,
                "opciones": opciones,
                "error": error,
            },
            status=400 if error else 200,
        )
    if not archivos:
        messages.warning(request, "El expediente no tiene archivos para descargar.")
        return redirect(f"/recursos-humanos/expedientes/{trabajador.id}/?embed=1")

    output = BytesIO()
    indice = [f"EXPEDIENTE: {trabajador.nombre_completo}", "", "DOCUMENTOS INCLUIDOS:"]
    usados = set()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archivo_zip:
        for numero, (carpeta, etiqueta, archivo_campo) in enumerate(archivos, 1):
            extension = Path(archivo_campo.name).suffix.lower()
            nombre_archivo = (
                f"{numero:02d}_{_nombre_seguro_archivo(etiqueta)}{extension}"
            )
            nombre = f"{carpeta}/{nombre_archivo}"
            while nombre in usados:
                nombre_archivo = f"{Path(nombre_archivo).stem}_{numero}{extension}"
                nombre = f"{carpeta}/{nombre_archivo}"
            usados.add(nombre)
            try:
                with archivo_campo.open("rb") as archivo:
                    archivo_zip.writestr(nombre, archivo.read())
                indice.append(f"{numero}. {etiqueta} - {nombre}")
            except (FileNotFoundError, OSError):
                indice.append(f"{numero}. NO DISPONIBLE EN ALMACENAMIENTO - {etiqueta}")
        archivo_zip.writestr("INDICE_DOCUMENTOS.txt", "\n".join(indice).encode("utf-8"))
    output.seek(0)
    nombre_trabajador = _nombre_seguro_archivo(trabajador.nombre_completo)
    return respuesta_archivo_privado(
        output,
        nombre=f"expediente_{nombre_trabajador}.zip",
        content_type="application/zip",
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def plantillas_index(request):
    plantillas = PlantillaDocumento.objects.select_related("empresa").all()
    empresa_id = request.GET.get("empresa", "").strip()
    if empresa_id:
        plantillas = plantillas.filter(empresa_id=empresa_id)

    return render(
        request,
        "recursos_humanos/plantillas/index.html",
        {
            "plantillas": plantillas,
            "empresas": Empresa.objects.filter(activa=True).order_by(
                "nombre_comercial"
            ),
            "empresa_seleccionada": empresa_id,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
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
@permiso_modulo_required("RRHH", "crear")
def plantilla_contrato_create(request):
    if request.method == "POST":
        form = PlantillaContratoNuevaForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, "Plantilla contractual guardada correctamente.")
            return redirect("/recursos-humanos/plantillas/?embed=1")
    else:
        form = PlantillaContratoNuevaForm()

    return render(
        request,
        "recursos_humanos/plantillas/form.html",
        {
            "form": form,
            "titulo": "Nueva plantilla contractual",
            "modo": "crear",
            "es_plantilla_contractual": True,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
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
@permiso_modulo_required("RRHH", "ver")
@require_safe
def plantilla_download(request, pk):
    plantilla = get_object_or_404(PlantillaDocumento, pk=pk)

    if not plantilla.archivo:
        raise Http404("La plantilla no tiene archivo asociado.")

    return respuesta_archivo_privado(
        plantilla.archivo.open("rb"),
        as_attachment=True,
        filename=plantilla.archivo.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def contratos_index(request):
    contratos = ContratoTrabajador.objects.select_related(
        "trabajador",
        "plantilla",
        "configuracion_salarial",
        "salario_minimo_referencia",
    ).all()

    return render(
        request,
        "recursos_humanos/contratos/index.html",
        {
            "contratos": contratos,
        },
    )


def _trabajadores_info_contrato(form):
    from .services.contratos_flujo_service import obtener_etapa_contractual_siguiente

    resultado = {}
    for trabajador in form.fields["trabajador"].queryset:
        try:
            etapa = obtener_etapa_contractual_siguiente(
                trabajador,
                excluir_contrato_id=form.instance.pk,
            )
        except ValidationError as error:
            etapa = {
                "codigo": "BLOQUEADA",
                "nombre": "Revisa el historial contractual",
                "mensaje": " ".join(error.messages),
            }
        resultado[str(trabajador.pk)] = {
            "empresa": (
                trabajador.empresa.nombre_comercial
                if trabajador.empresa
                else "Sin empresa"
            ),
            "empresa_id": trabajador.empresa_id,
            "puesto": trabajador.puesto.nombre if trabajador.puesto else "Sin puesto",
            "area": trabajador.area.nombre if trabajador.area else "Sin área",
            "etapa_codigo": etapa["codigo"],
            "etapa_nombre": etapa["nombre"],
            "etapa_mensaje": etapa.get("mensaje", ""),
            "numero_prueba": etapa.get("numero_prueba"),
            "fecha_inicio_sugerida": (
                etapa["fecha_inicio_sugerida"].isoformat()
                if etapa.get("fecha_inicio_sugerida")
                else ""
            ),
        }
    return resultado


def _plantillas_info_contrato():
    tipos = {
        PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS,
        PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO,
        PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
        PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
        PlantillaDocumento.TipoDocumento.OBRA_DETERMINADA,
        PlantillaDocumento.TipoDocumento.TEMPORADA,
    }
    return [
        {
            "id": plantilla.pk,
            "nombre": plantilla.nombre,
            "empresa_id": plantilla.empresa_id,
            "tipo_documento": plantilla.tipo_documento,
            "predeterminada": plantilla.es_predeterminada,
        }
        for plantilla in PlantillaDocumento.objects.filter(
            activa=True,
            tipo_documento__in=tipos,
        ).order_by("nombre", "id")
    ]


@login_required
@permiso_modulo_required("RRHH", "crear")
@transaction.atomic
def contrato_borrador_create(request):
    if request.method == "POST":
        trabajador_id = request.POST.get("trabajador", "")
        if trabajador_id.isdigit():
            Trabajador.objects.select_for_update().filter(pk=trabajador_id).first()
    form = ContratoBorradorForm(
        request.POST or None,
        aplicar_secuencia_inicial=True,
    )
    if request.method == "POST" and form.is_valid():
        contrato = form.save(commit=False)
        contrato.estado = ContratoTrabajador.EstadoContrato.BORRADOR
        contrato.tipo_contrato = None
        contrato.numero_prueba = form.etapa_secuencia.get("numero_prueba")
        contrato.creado_por = request.user
        contrato.actualizado_por = request.user
        contrato.save()
        _auditar_documento_laboral(
            objeto=contrato, usuario=request.user, operacion="CREADO",
            tipo_documento="CONTRATO", trabajador_id=contrato.trabajador_id,
            campos_modificados=form.changed_data,
        )
        messages.success(request, "Borrador contractual guardado correctamente.")
        return redirect("/recursos-humanos/contratos/?embed=1")

    return render(
        request,
        "recursos_humanos/contratos/borrador_form.html",
        {
            "form": form,
            "titulo": "Nuevo borrador contractual",
            "trabajadores_info": _trabajadores_info_contrato(form),
            "plantillas_info": _plantillas_info_contrato(),
            "es_edicion": False,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def contrato_borrador_update(request, pk):
    contrato = get_object_or_404(
        ContratoTrabajador.objects.select_related("trabajador"),
        pk=pk,
        estado=ContratoTrabajador.EstadoContrato.BORRADOR,
    )
    from .services.contratos_flujo_service import contrato_pertenece_secuencia_inicial

    form = ContratoBorradorForm(
        request.POST or None,
        instance=contrato,
        aplicar_secuencia_inicial=contrato_pertenece_secuencia_inicial(contrato),
    )
    if request.method == "POST" and form.is_valid():
        hubo_cambios = form.has_changed()
        contrato = form.save(commit=False)
        contrato.estado = ContratoTrabajador.EstadoContrato.BORRADOR
        contrato.tipo_contrato = None
        if form.aplicar_secuencia_inicial:
            contrato.numero_prueba = form.etapa_secuencia.get("numero_prueba")
        contrato.actualizado_por = request.user
        contrato.save()
        if hubo_cambios:
            _auditar_documento_laboral(
                objeto=contrato, usuario=request.user, operacion="EDITADO",
                tipo_documento="CONTRATO", trabajador_id=contrato.trabajador_id,
                estado_anterior=ContratoTrabajador.EstadoContrato.BORRADOR,
                campos_modificados=form.changed_data,
            )
        messages.success(request, "Borrador contractual actualizado correctamente.")
        return redirect("/recursos-humanos/contratos/?embed=1")

    return render(
        request,
        "recursos_humanos/contratos/borrador_form.html",
        {
            "form": form,
            "contrato": contrato,
            "titulo": "Editar borrador contractual",
            "trabajadores_info": _trabajadores_info_contrato(form),
            "plantillas_info": _plantillas_info_contrato(),
            "es_edicion": True,
        },
    )


def _datos_validacion_borrador(contrato):
    return {
        "trabajador": contrato.trabajador_id,
        "tipo_relacion": contrato.tipo_relacion or "",
        "plantilla": contrato.plantilla_id or "",
        "fecha_inicio": (
            contrato.fecha_inicio.isoformat() if contrato.fecha_inicio else ""
        ),
        "fecha_fin": contrato.fecha_fin.isoformat() if contrato.fecha_fin else "",
        "tipo_regimen_inicial": contrato.tipo_regimen_inicial or "",
        "dias_regimen_inicial": contrato.dias_regimen_inicial or "",
        "supuesto_temporalidad": contrato.supuesto_temporalidad or "",
        "motivo_temporalidad": contrato.motivo_temporalidad or "",
        "observaciones": contrato.observaciones or "",
    }


def _validar_borrador_para_generacion(contrato):
    if contrato.estado != ContratoTrabajador.EstadoContrato.BORRADOR:
        raise ValidationError("El contrato ya no se encuentra en estado borrador.")
    if contrato.tipo_contrato:
        raise ValidationError("El registro no pertenece al flujo contractual nuevo.")
    if contrato.archivo_generado:
        raise ValidationError("El borrador ya tiene un documento generado.")
    if not contrato.trabajador_id or not contrato.trabajador.empresa_id:
        raise ValidationError("El trabajador no tiene una empresa vigente asociada.")
    if not contrato.trabajador.activo or contrato.trabajador.estado_laboral in (
        Trabajador.EstadoLaboral.BAJA,
        Trabajador.EstadoLaboral.FINIQUITADO,
    ):
        raise ValidationError("El trabajador no está disponible para esta operación.")
    if not contrato.plantilla_id:
        raise ValidationError("Selecciona una plantilla contractual antes de generar.")

    from .services.contratos_flujo_service import contrato_pertenece_secuencia_inicial

    aplicar_secuencia = contrato_pertenece_secuencia_inicial(contrato)
    formulario = ContratoBorradorForm(
        data=_datos_validacion_borrador(contrato),
        instance=contrato,
        aplicar_secuencia_inicial=aplicar_secuencia,
    )
    if not formulario.is_valid():
        errores = []
        for mensajes in formulario.errors.values():
            errores.extend(str(mensaje) for mensaje in mensajes)
        raise ValidationError(errores or ["Revisa los datos del borrador contractual."])
    if aplicar_secuencia:
        etapa = formulario.etapa_secuencia
        if contrato.numero_prueba != etapa.get("numero_prueba"):
            raise ValidationError(
                "El contrato no corresponde con la etapa contractual actual."
            )


@transaction.atomic
def _generar_documento_desde_borrador(*, contrato_id, usuario):
    contrato = get_object_or_404(
        ContratoTrabajador.objects.select_for_update().select_related(
            "trabajador__empresa", "trabajador__puesto", "plantilla"
        ),
        pk=contrato_id,
    )
    _validar_borrador_para_generacion(contrato)
    asignar_salario_contractual_nuevo(contrato)

    archivo_anterior = contrato.archivo_generado.name
    try:
        momento_generacion = timezone.now()
        generar_contrato_docx_nuevo(
            contrato,
            fecha_generacion=momento_generacion,
        )
        contrato.estado = ContratoTrabajador.EstadoContrato.GENERADO
        contrato.fecha_generacion_documento = momento_generacion
        contrato.actualizado_por = usuario
        contrato.save(
            update_fields=[
                "archivo_generado",
                "configuracion_salarial",
                "salario_minimo_referencia",
                "salario_contractual_diario",
                "estado",
                "fecha_generacion_documento",
                "actualizado_por",
                "actualizado_en",
            ]
        )
        _auditar_documento_laboral(
            objeto=contrato, usuario=usuario, operacion="GENERADO",
            tipo_documento="CONTRATO", trabajador_id=contrato.trabajador_id,
            estado_anterior=ContratoTrabajador.EstadoContrato.BORRADOR,
        )
    except Exception:
        archivo_nuevo = contrato.archivo_generado.name
        if archivo_nuevo and archivo_nuevo != archivo_anterior:
            contrato.archivo_generado.storage.delete(archivo_nuevo)
        raise
    return contrato


@login_required
@permiso_modulo_required("RRHH", "crear")
@require_POST
def contrato_borrador_generar(request, pk):
    try:
        contrato = _generar_documento_desde_borrador(
            contrato_id=pk,
            usuario=request.user,
        )
    except ValidationError as error:
        _auditar_rechazo_rrhh(
            usuario=request.user, operacion="GENERAR_CONTRATO",
            entidad_tipo="ContratoTrabajador", entidad_id=pk,
            referencias={"documento_id": pk},
        )
        messages.error(request, " ".join(error.messages))
    except Http404:
        raise
    except Exception:
        _auditar_error_rrhh_seguro(
            usuario=request.user, operacion="GENERAR_CONTRATO",
            entidad_tipo="ContratoTrabajador", entidad_id=pk,
            referencias={"documento_id": pk},
        )
        messages.error(
            request,
            "No fue posible generar el contrato. Revisa la plantilla y vuelve a intentarlo.",
        )
    else:
        messages.success(
            request,
            f"Contrato de {contrato.trabajador.nombre_completo} generado correctamente.",
        )
    return redirect("/recursos-humanos/contratos/?embed=1")


@transaction.atomic
def _regresar_contrato_nuevo_a_borrador(*, contrato_id, usuario):
    contrato = get_object_or_404(
        ContratoTrabajador.objects.select_for_update().select_related(
            "trabajador", "plantilla"
        ),
        pk=contrato_id,
    )
    if contrato.tipo_contrato or not contrato.tipo_relacion:
        raise ValidationError("El registro no pertenece al flujo contractual nuevo.")
    if contrato.estado not in (
        ContratoTrabajador.EstadoContrato.GENERADO,
        ContratoTrabajador.EstadoContrato.DESCARGADO,
    ):
        raise ValidationError("El contrato ya no está disponible para edición.")
    if contrato.archivo_firmado:
        raise ValidationError("El contrato firmado no puede regresar a borrador.")

    # FileField no elimina el archivo físico al retirar la referencia. El DOCX
    # anterior queda conservado en almacenamiento, pero deja de ser el documento
    # vigente del contrato hasta que se genere una nueva versión.
    contrato.archivo_generado = None
    contrato.fecha_generacion_documento = None
    contrato.estado = ContratoTrabajador.EstadoContrato.BORRADOR
    contrato.actualizado_por = usuario
    contrato.save(
        update_fields=[
            "archivo_generado",
            "fecha_generacion_documento",
            "estado",
            "actualizado_por",
            "actualizado_en",
        ]
    )
    return contrato


@login_required
@permiso_modulo_required("RRHH", "editar")
@require_POST
def contrato_regresar_borrador(request, pk):
    try:
        contrato = _regresar_contrato_nuevo_a_borrador(
            contrato_id=pk,
            usuario=request.user,
        )
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    except Http404:
        raise
    else:
        messages.success(
            request,
            f"El contrato de {contrato.trabajador.nombre_completo} está listo para editarse.",
        )
    return redirect("/recursos-humanos/contratos/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "crear")
def contrato_create(request):
    messages.info(
        request,
        "La creación contractual ahora se realiza mediante el nuevo flujo de borrador.",
    )
    return redirect("/recursos-humanos/contratos/borradores/nuevo/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def contrato_download(request, pk):
    contrato = get_object_or_404(ContratoTrabajador, pk=pk)

    if not contrato.archivo_generado:
        raise Http404("El contrato no tiene archivo generado.")

    return respuesta_archivo_privado(
        contrato.archivo_generado.open("rb"),
        nombre=contrato.archivo_generado.name,
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def contrato_firmado_download(request, pk):
    contrato = get_object_or_404(ContratoTrabajador, pk=pk)

    if not contrato.archivo_firmado:
        raise Http404("El contrato no tiene archivo firmado asociado.")

    return respuesta_archivo_privado(
        contrato.archivo_firmado.open("rb"),
        as_attachment=True,
        filename=contrato.archivo_firmado.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def resguardos_index(request):
    resguardos = (
        ResguardoTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "persona_operativa__trabajador__area",
            "persona_operativa__trabajador__puesto",
            "persona_operativa__personal_externo__area",
            "persona_operativa__personal_externo__puesto",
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
@permiso_modulo_required("RRHH", "ver")
def resguardos_colectivos_index(request):
    resguardos = (
        ResguardoColectivo.objects.select_related("empresa", "area", "plantilla")
        .prefetch_related("participantes", "detalles")
        .all()
    )

    estado = request.GET.get("estado", "").strip()
    if estado:
        resguardos = resguardos.filter(estado=estado)

    return render(
        request,
        "recursos_humanos/resguardos_colectivos/index.html",
        {
            "resguardos": resguardos,
            "estados": ResguardoColectivo.EstadoResguardo.choices,
            "estado_seleccionado": estado,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def resguardo_colectivo_trabajadores_area(request, area_id):
    trabajadores = Trabajador.objects.filter(
        area_id=area_id,
        activo=True,
    ).order_by("nombre", "apellido_paterno", "apellido_materno")
    return JsonResponse(
        {
            "trabajadores": [
                {"id": trabajador.pk, "nombre": trabajador.nombre_completo}
                for trabajador in trabajadores
            ]
        }
    )


def _guardar_formsets_resguardo_colectivo(
    resguardo,
    participantes_formset,
    detalles_formset,
):
    participantes_formset.instance = resguardo
    participantes = participantes_formset.save(commit=False)
    participantes_eliminados = participantes_formset.deleted_objects
    for participante in participantes_eliminados:
        participante.asignaciones.filter(
            estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE
        ).delete()
        participante.delete()

    for orden, participante in enumerate(participantes, start=1):
        if not participante.pk:
            participante.estado = (
                ParticipanteResguardoColectivo.EstadoParticipante.PENDIENTE
            )
        participante.resguardo = resguardo
        participante.orden = orden
        participante.save()

    detalles_formset.instance = resguardo
    detalles = detalles_formset.save(commit=False)
    for eliminado in detalles_formset.deleted_objects:
        eliminado.delete()
    for detalle in detalles:
        detalle.resguardo = resguardo
        detalle.modalidad_uso = resguardo.modalidad_uso
        if (
            resguardo.modalidad_uso
            == ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
        ):
            detalle.evidencia_entrega = None
        detalle.save()

    detalle = resguardo.detalles.order_by("pk").first()
    if (
        detalle
        and resguardo.modalidad_uso
        == ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
    ):
        for participante_form in participantes_formset.forms:
            if (
                not participante_form.cleaned_data
                or participante_form.cleaned_data.get("DELETE")
            ):
                continue
            participante = participante_form.instance
            asignacion = (
                participante.asignaciones.filter(
                    detalle=detalle,
                    asignacion_origen__isnull=True,
                )
                .order_by("pk")
                .first()
            )
            if asignacion is None:
                asignacion = AsignacionDetalleResguardoColectivo(
                    detalle=detalle,
                    participante=participante,
                    estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE,
                )
            asignacion.identificador = (
                participante_form.cleaned_data.get("articulo_identificador") or ""
            )
            asignacion.cantidad = (
                participante_form.cleaned_data.get("articulo_cantidad") or 1
            )
            asignacion.talla = (
                participante_form.cleaned_data.get("articulo_talla") or ""
            )
            asignacion.color = (
                participante_form.cleaned_data.get("articulo_color") or ""
            )
            asignacion.marca = (
                participante_form.cleaned_data.get("articulo_marca") or ""
            )
            asignacion.modelo = (
                participante_form.cleaned_data.get("articulo_modelo") or ""
            )
            asignacion.numero_serie = (
                participante_form.cleaned_data.get("articulo_numero_serie") or ""
            )
            asignacion.descripcion = (
                participante_form.cleaned_data.get("articulo_descripcion") or ""
            )
            evidencia = participante_form.cleaned_data.get("articulo_evidencia")
            if evidencia:
                asignacion.evidencia_entrega = evidencia
            asignacion.save()


def _validar_cantidad_asignada_resguardo_colectivo(
    resguardo,
    participantes_formset,
    detalles_formset,
):
    """Valida la distribución individual antes de persistir el borrador."""
    if resguardo.modalidad_uso != ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL:
        return

    detalles = [
        form.cleaned_data
        for form in detalles_formset.forms
        if form.cleaned_data and not form.cleaned_data.get("DELETE")
    ]
    if not detalles:
        return

    cantidad_total = Decimal(str(detalles[0].get("cantidad") or "0"))
    cantidad_asignada = sum(
        (
            Decimal(str(form.cleaned_data.get("articulo_cantidad") or "0"))
            for form in participantes_formset.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE")
        ),
        Decimal("0"),
    )
    if cantidad_asignada != cantidad_total:
        raise ValidationError(
            "La suma de las cantidades asignadas a los participantes "
            f"({cantidad_asignada}) debe ser igual a la cantidad total "
            f"del artículo ({cantidad_total})."
        )


@login_required
@permiso_modulo_required("RRHH", "crear")
@transaction.atomic
def resguardo_colectivo_create(request):
    if request.method == "POST":
        form = ResguardoColectivoForm(request.POST, request.FILES)
        resguardo_temporal = form.save(commit=False) if form.is_valid() else None
        participantes_formset = ParticipanteResguardoColectivoFormSet(
            request.POST,
            request.FILES,
            prefix="participantes",
            instance=resguardo_temporal,
        )
        detalles_formset = DetalleResguardoColectivoFormSet(
            request.POST,
            request.FILES,
            prefix="detalles",
            instance=resguardo_temporal,
        )

        if (
            resguardo_temporal is not None
            and participantes_formset.is_valid()
            and detalles_formset.is_valid()
        ):
            try:
                _validar_cantidad_asignada_resguardo_colectivo(
                    resguardo_temporal,
                    participantes_formset,
                    detalles_formset,
                )
            except ValidationError as error:
                participantes_formset._non_form_errors = ErrorList(error.messages)
            else:
                try:
                    with transaction.atomic():
                        resguardo_temporal.estado = (
                            ResguardoColectivo.EstadoResguardo.BORRADOR
                        )
                        resguardo_temporal.activo = True
                        try:
                            resguardo_temporal.plantilla = (
                                obtener_plantilla_para_empresa(
                                    tipo_documento=tipo_plantilla_resguardo_colectivo(
                                        resguardo_temporal
                                    ),
                                    empresa=resguardo_temporal.empresa,
                                )
                            )
                        except ValidationError:
                            # La generación avisará si falta configurar la plantilla.
                            resguardo_temporal.plantilla = None
                        resguardo_temporal.save()
                        _guardar_formsets_resguardo_colectivo(
                            resguardo_temporal,
                            participantes_formset,
                            detalles_formset,
                        )
                except ValidationError as error:
                    # Respaldo ante concurrencia o datos manipulados: el savepoint
                    # evita conservar un encabezado o participantes incompletos.
                    resguardo_temporal = form.save(commit=False)
                    participantes_formset = ParticipanteResguardoColectivoFormSet(
                        request.POST,
                        request.FILES,
                        prefix="participantes",
                        instance=resguardo_temporal,
                    )
                    detalles_formset = DetalleResguardoColectivoFormSet(
                        request.POST,
                        request.FILES,
                        prefix="detalles",
                        instance=resguardo_temporal,
                    )
                    participantes_formset.is_valid()
                    detalles_formset.is_valid()
                    participantes_formset._non_form_errors = ErrorList(error.messages)
                else:
                    messages.success(
                        request, "El resguardo colectivo fue creado en borrador."
                    )
                    if (
                        resguardo_temporal.modalidad_uso
                        == ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
                    ):
                        return redirect(
                            f"/recursos-humanos/resguardos-colectivos/"
                            f"{resguardo_temporal.pk}/asignaciones/?embed=1"
                        )
                    return redirect(
                        f"/recursos-humanos/resguardos-colectivos/"
                        f"{resguardo_temporal.pk}/?embed=1"
                    )
    else:
        form = ResguardoColectivoForm(initial={"fecha_entrega": timezone.localdate()})
        participantes_formset = ParticipanteResguardoColectivoFormSet(
            prefix="participantes"
        )
        detalles_formset = DetalleResguardoColectivoFormSet(prefix="detalles")

    return render(
        request,
        "recursos_humanos/resguardos_colectivos/form.html",
        {
            "form": form,
            "participantes_formset": participantes_formset,
            "detalles_formset": detalles_formset,
            "titulo": "Nuevo resguardo colectivo",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def resguardo_colectivo_update(request, pk):
    resguardo = get_object_or_404(
        ResguardoColectivo.objects.select_for_update(),
        pk=pk,
    )

    if resguardo.estado != ResguardoColectivo.EstadoResguardo.BORRADOR:
        messages.error(
            request,
            "Solo se puede editar un resguardo colectivo en borrador.",
        )
        return redirect(
            f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1"
        )

    if request.method == "POST":
        form = ResguardoColectivoForm(
            request.POST,
            request.FILES,
            instance=resguardo,
        )
        participantes_formset = ParticipanteResguardoColectivoFormSet(
            request.POST,
            request.FILES,
            prefix="participantes",
            instance=resguardo,
        )
        detalles_formset = DetalleResguardoColectivoFormSet(
            request.POST,
            request.FILES,
            prefix="detalles",
            instance=resguardo,
        )

        if (
            form.is_valid()
            and participantes_formset.is_valid()
            and detalles_formset.is_valid()
        ):
            resguardo = form.save(commit=False)
            try:
                resguardo.plantilla = obtener_plantilla_para_empresa(
                    tipo_documento=tipo_plantilla_resguardo_colectivo(resguardo),
                    empresa=resguardo.empresa,
                )
            except ValidationError:
                resguardo.plantilla = None
            resguardo.save()
            _guardar_formsets_resguardo_colectivo(
                resguardo,
                participantes_formset,
                detalles_formset,
            )
            messages.success(request, "El borrador colectivo fue actualizado.")
            return redirect(
                f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1"
            )
    else:
        form = ResguardoColectivoForm(instance=resguardo)
        participantes_formset = ParticipanteResguardoColectivoFormSet(
            prefix="participantes",
            instance=resguardo,
        )
        detalles_formset = DetalleResguardoColectivoFormSet(
            prefix="detalles",
            instance=resguardo,
        )

    return render(
        request,
        "recursos_humanos/resguardos_colectivos/form.html",
        {
            "form": form,
            "participantes_formset": participantes_formset,
            "detalles_formset": detalles_formset,
            "resguardo": resguardo,
            "titulo": f"Editar resguardo colectivo #{resguardo.pk}",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def resguardo_colectivo_detail(request, pk):
    resguardo = get_object_or_404(
        ResguardoColectivo.objects.select_related(
            "empresa", "area", "plantilla"
        ).prefetch_related(
            "participantes__trabajador__area",
            "participantes__movimientos__registrado_por",
            "detalles__asignaciones__participante",
            "detalles__movimientos__registrado_por",
        ),
        pk=pk,
    )

    for detalle in resguardo.detalles.all():
        detalle.cantidad_pendiente_visual = cantidad_pendiente_detalle_colectivo(
            detalle
        )

    tiene_detalles_individuales = any(
        detalle.modalidad_uso
        == DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
        for detalle in resguardo.detalles.all()
    )

    return render(
        request,
        "recursos_humanos/resguardos_colectivos/detail.html",
        {
            "resguardo": resguardo,
            "tiene_detalles_individuales": tiene_detalles_individuales,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def resguardo_colectivo_asignaciones(request, pk):
    resguardo = get_object_or_404(
        ResguardoColectivo.objects.select_for_update().prefetch_related(
            "participantes",
            "detalles__asignaciones__participante",
        ),
        pk=pk,
    )

    if resguardo.estado != ResguardoColectivo.EstadoResguardo.BORRADOR:
        messages.error(
            request,
            "Las asignaciones iniciales solo pueden editarse en borrador.",
        )
        return redirect(
            f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1"
        )

    detalles = list(
        resguardo.detalles.filter(
            modalidad_uso=(DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL)
        ).order_by("pk")
    )

    if not detalles:
        messages.info(
            request,
            "Este resguardo no tiene artículos de asignación individual.",
        )
        return redirect(
            f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1"
        )

    formsets = []
    todos_validos = True
    for detalle in detalles:
        participantes = list(resguardo.participantes.order_by("orden", "pk"))
        sin_asignaciones = not detalle.asignaciones.exists()
        formset_class = AsignacionDetalleResguardoColectivoFormSet
        initial = None
        if request.method == "GET" and sin_asignaciones:
            formset_class = crear_asignacion_detalle_resguardo_colectivo_formset(
                extra=len(participantes)
            )
            initial = [
                {"participante": participante, "cantidad": 1}
                for participante in participantes
            ]
        formset = formset_class(
            request.POST if request.method == "POST" else None,
            request.FILES if request.method == "POST" else None,
            instance=detalle,
            prefix=f"detalle-{detalle.pk}",
            form_kwargs={"resguardo": resguardo},
            initial=initial,
        )
        formsets.append((detalle, formset))
        if request.method == "POST" and not formset.is_valid():
            todos_validos = False

    if request.method == "POST" and todos_validos:
        for detalle, formset in formsets:
            asignaciones = formset.save(commit=False)
            for eliminada in formset.deleted_objects:
                eliminada.delete()
            for asignacion in asignaciones:
                asignacion.detalle = detalle
                asignacion.estado = (
                    AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE
                )
                asignacion.asignacion_origen = None
                asignacion.save()

        messages.success(
            request,
            "La distribución individual fue guardada correctamente.",
        )
        return redirect(
            f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1"
        )

    return render(
        request,
        "recursos_humanos/resguardos_colectivos/asignaciones.html",
        {
            "resguardo": resguardo,
            "formsets": formsets,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def resguardo_colectivo_generar_documento(request, pk):
    resguardo = get_object_or_404(
        ResguardoColectivo.objects.select_related(
            "empresa", "plantilla"
        ).prefetch_related("participantes", "detalles__asignaciones"),
        pk=pk,
    )
    try:
        generar_resguardo_colectivo_docx(resguardo)
    except (ValidationError, ValueError) as error:
        messages.error(
            request,
            "; ".join(error.messages) if hasattr(error, "messages") else str(error),
        )
    else:
        messages.success(request, "El documento colectivo fue generado.")
    return redirect(f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def resguardo_colectivo_download(request, pk, campo):
    resguardo = get_object_or_404(ResguardoColectivo, pk=pk)
    archivos = {
        "generado": resguardo.documento_generado,
        "firmado": resguardo.documento_firmado,
    }
    archivo = archivos.get(campo)
    if not archivo:
        raise Http404("El archivo solicitado no está disponible.")
    return respuesta_archivo_privado(
        archivo.open("rb"),
        as_attachment=True,
        filename=archivo.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def resguardo_colectivo_subir_firmado(request, pk):
    resguardo = get_object_or_404(
        ResguardoColectivo.objects.select_for_update().prefetch_related(
            "participantes", "detalles__asignaciones"
        ),
        pk=pk,
    )
    if resguardo.estado != ResguardoColectivo.EstadoResguardo.GENERADO:
        messages.error(request, "Solo puede activarse un documento colectivo generado.")
        return redirect(
            f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1"
        )

    if request.method == "POST":
        form = ResguardoColectivoFirmadoForm(
            request.POST, request.FILES, instance=resguardo
        )
        # El trabajador pudo darse de baja después de generar el documento.
        trabajadores = (
            Trabajador.objects.select_for_update()
            .filter(
                pk__in=resguardo.participantes.exclude(
                    estado__in=[
                        ParticipanteResguardoColectivo.EstadoParticipante.CANCELADO,
                        ParticipanteResguardoColectivo.EstadoParticipante.SALIO,
                    ]
                ).values_list("trabajador_id", flat=True)
            )
            .order_by("pk")
        )
        no_disponibles = [
            trabajador.nombre_completo
            for trabajador in trabajadores
            if not trabajador.activo
            or trabajador.estado_laboral
            in (
                Trabajador.EstadoLaboral.BAJA,
                Trabajador.EstadoLaboral.FINIQUITADO,
            )
        ]
        if no_disponibles:
            form.add_error(
                None,
                "No se puede activar el resguardo: estos trabajadores ya no están activos: "
                + ", ".join(no_disponibles)
                + ". Genera un nuevo resguardo con participantes activos para firma. "
                "No se activó ninguna asignación.",
            )
        if form.is_valid():
            resguardo = form.save(commit=False)
            resguardo.estado = ResguardoColectivo.EstadoResguardo.ACTIVO
            resguardo.save()
            resguardo.participantes.filter(
                estado=ParticipanteResguardoColectivo.EstadoParticipante.PENDIENTE
            ).update(estado=ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO)
            for detalle in resguardo.detalles.all():
                if (
                    detalle.modalidad_uso
                    == DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO
                ):
                    MovimientoArticuloResguardoColectivo.objects.create(
                        detalle=detalle,
                        asignacion=None,
                        tipo_movimiento=MovimientoArticuloResguardoColectivo.TipoMovimiento.ENTREGA,
                        cantidad=detalle.cantidad,
                        fecha_movimiento=resguardo.fecha_entrega,
                        responsabilidad=DetalleCierreResguardoTrabajador.Responsabilidad.NO_APLICA,
                        registrado_por=request.user,
                    )
                else:
                    for asignacion in detalle.asignaciones.filter(
                        estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE
                    ):
                        asignacion.estado = (
                            AsignacionDetalleResguardoColectivo.EstadoAsignacion.ACTIVA
                        )
                        asignacion.save(update_fields=["estado"])
                        MovimientoArticuloResguardoColectivo.objects.create(
                            detalle=detalle,
                            asignacion=asignacion,
                            tipo_movimiento=MovimientoArticuloResguardoColectivo.TipoMovimiento.ENTREGA,
                            cantidad=asignacion.cantidad,
                            fecha_movimiento=resguardo.fecha_entrega,
                            responsabilidad=DetalleCierreResguardoTrabajador.Responsabilidad.NO_APLICA,
                            registrado_por=request.user,
                        )
            messages.success(request, "El resguardo colectivo quedó activo.")
            return redirect(
                f"/recursos-humanos/resguardos-colectivos/{resguardo.pk}/?embed=1"
            )
    else:
        form = ResguardoColectivoFirmadoForm(
            instance=resguardo,
            initial={"fecha_firma": timezone.localdate()},
        )
    return render(
        request,
        "recursos_humanos/resguardos_colectivos/subir_firmado.html",
        {"resguardo": resguardo, "form": form},
    )


def _mensaje_error_validacion(error):
    return "; ".join(error.messages) if hasattr(error, "messages") else str(error)


def _render_operacion_colectiva(request, resguardo, form, titulo, descripcion):
    return render(
        request,
        "recursos_humanos/resguardos_colectivos/operacion.html",
        {
            "resguardo": resguardo,
            "form": form,
            "titulo": titulo,
            "descripcion": descripcion,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def resguardo_colectivo_movimiento_articulo(request, pk):
    resguardo = get_object_or_404(ResguardoColectivo, pk=pk)
    form = MovimientoArticuloColectivoForm(
        request.POST or None, request.FILES or None, resguardo=resguardo
    )
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        try:
            registrar_movimiento_articulo_colectivo(
                detalle=datos["detalle"],
                asignacion=datos["asignacion"],
                tipo_movimiento=datos["tipo_movimiento"],
                cantidad=datos["cantidad"],
                fecha_movimiento=datos["fecha_movimiento"],
                causa=datos["causa"] or None,
                responsabilidad=datos["responsabilidad"] or None,
                observaciones=datos["observaciones"],
                evidencia=datos["evidencia"],
                registrado_por=request.user,
            )
        except ValidationError as error:
            form.add_error(None, _mensaje_error_validacion(error))
        else:
            messages.success(request, "El resultado del artículo fue registrado.")
            return redirect(f"/recursos-humanos/resguardos-colectivos/{pk}/?embed=1")
    return _render_operacion_colectiva(
        request,
        resguardo,
        form,
        "Registrar resultado de artículo",
        "Devolución, fin de vida, daño o extravío.",
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def resguardo_colectivo_reposicion_individual(request, pk):
    resguardo = get_object_or_404(ResguardoColectivo, pk=pk)
    form = ReposicionIndividualColectivaForm(
        request.POST or None, request.FILES or None, resguardo=resguardo
    )
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        origen = datos["asignacion_origen"]
        try:
            registrar_reposicion_asignacion_colectiva(
                detalle=origen.detalle,
                asignacion_origen=origen,
                cantidad=datos["cantidad"],
                identificador=datos["identificador"],
                fecha_movimiento=datos["fecha_movimiento"],
                observaciones=datos["observaciones"],
                evidencia=datos["evidencia"],
                registrado_por=request.user,
            )
        except ValidationError as error:
            form.add_error(None, _mensaje_error_validacion(error))
        else:
            messages.success(request, "La reposición individual fue registrada.")
            return redirect(f"/recursos-humanos/resguardos-colectivos/{pk}/?embed=1")
    return _render_operacion_colectiva(
        request,
        resguardo,
        form,
        "Reposición individual",
        "Crea una asignación sustituta sin alterar el historial anterior.",
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def resguardo_colectivo_reposicion_compartida(request, pk):
    resguardo = get_object_or_404(ResguardoColectivo, pk=pk)
    form = ReposicionCompartidaForm(
        request.POST or None, request.FILES or None, resguardo=resguardo
    )
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        origen = datos["movimiento_origen"]
        try:
            registrar_reposicion_compartida(
                detalle=origen.detalle,
                movimiento_origen=origen,
                cantidad=datos["cantidad"],
                fecha_movimiento=datos["fecha_movimiento"],
                observaciones=datos["observaciones"],
                evidencia=datos["evidencia"],
                registrado_por=request.user,
            )
        except ValidationError as error:
            form.add_error(None, _mensaje_error_validacion(error))
        else:
            messages.success(request, "La reposición compartida fue registrada.")
            return redirect(f"/recursos-humanos/resguardos-colectivos/{pk}/?embed=1")
    return _render_operacion_colectiva(
        request,
        resguardo,
        form,
        "Reposición compartida",
        "Repone una cantidad liberada por un movimiento anterior.",
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def resguardo_colectivo_salida_participante(request, pk):
    resguardo = get_object_or_404(ResguardoColectivo, pk=pk)
    form = SalidaParticipanteColectivoForm(
        request.POST or None, request.FILES or None, resguardo=resguardo
    )
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        try:
            registrar_salida_participante_colectivo(
                participante=datos["participante"],
                tipo_salida=datos["tipo_salida"],
                fecha_movimiento=datos["fecha_movimiento"],
                observaciones=datos["observaciones"],
                evidencia=datos["evidencia"],
                registrado_por=request.user,
            )
        except ValidationError as error:
            form.add_error(None, _mensaje_error_validacion(error))
        else:
            messages.success(request, "La salida del participante fue registrada.")
            return redirect(f"/recursos-humanos/resguardos-colectivos/{pk}/?embed=1")
    return _render_operacion_colectiva(
        request,
        resguardo,
        form,
        "Salida de participante",
        "Primero deben resolverse todas sus asignaciones individuales.",
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def resguardo_colectivo_reincorporar_participante(request, pk):
    resguardo = get_object_or_404(ResguardoColectivo, pk=pk)
    form = ReincorporacionParticipanteColectivoForm(
        request.POST or None, request.FILES or None, resguardo=resguardo
    )
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        try:
            registrar_reincorporacion_participante_colectivo(
                participante=datos["participante"],
                fecha_movimiento=datos["fecha_movimiento"],
                observaciones=datos["observaciones"],
                evidencia=datos["evidencia"],
                registrado_por=request.user,
            )
        except ValidationError as error:
            form.add_error(None, _mensaje_error_validacion(error))
        else:
            messages.success(request, "El participante fue reincorporado.")
            return redirect(f"/recursos-humanos/resguardos-colectivos/{pk}/?embed=1")
    return _render_operacion_colectiva(
        request,
        resguardo,
        form,
        "Reincorporar participante",
        "No se reactivarán sus asignaciones históricas.",
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def resguardo_colectivo_cerrar(request, pk):
    if request.method != "POST":
        return redirect(f"/recursos-humanos/resguardos-colectivos/{pk}/?embed=1")
    resguardo = get_object_or_404(ResguardoColectivo, pk=pk)
    try:
        cerrar_resguardo_colectivo(resguardo=resguardo)
    except ValidationError as error:
        messages.error(request, _mensaje_error_validacion(error))
    else:
        messages.success(request, "El resguardo colectivo quedó cerrado.")
    return redirect(f"/recursos-humanos/resguardos-colectivos/{pk}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "crear")
@transaction.atomic
def resguardo_create(request):
    if request.method == "POST":
        form = ResguardoTrabajadorForm(request.POST, request.FILES)
        formset = DetalleResguardoFormSet(request.POST)

        if all([form.is_valid(), formset.is_valid()]):
            resguardo = form.save(commit=False)

            resguardo.estado = ResguardoTrabajador.EstadoResguardo.BORRADOR
            resguardo.activo = True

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
@permiso_modulo_required("RRHH", "crear")
@transaction.atomic
def resguardo_create_trabajador(request, trabajador_id):
    trabajador = get_object_or_404(
        Trabajador.objects.select_related("area", "puesto"), pk=trabajador_id
    )
    bloqueo = _bloquear_operacion_expediente_historico(request, trabajador)
    if bloqueo:
        return bloqueo
    volver_trabajador_detail = _origen_trabajador_detail_valido(request, trabajador.id)

    if request.method == "POST":
        form = ResguardoTrabajadorForm(
            request.POST, request.FILES, trabajador=trabajador
        )
        formset = DetalleResguardoFormSet(request.POST)

        if all([form.is_valid(), formset.is_valid()]):
            resguardo = form.save(commit=False)

            resguardo.trabajador = trabajador
            resguardo.estado = ResguardoTrabajador.EstadoResguardo.BORRADOR
            resguardo.activo = True

            resguardo.save()

            formset.instance = resguardo
            formset.save()

            if volver_trabajador_detail:
                return redirect(
                    f"{reverse('recursos_humanos:trabajador_detail', args=[trabajador.id])}?embed=1"
                )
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
            "volver_trabajador_detail": volver_trabajador_detail,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def resguardo_update(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador", "persona_operativa__trabajador",
            "persona_operativa__personal_externo",
        ), pk=pk
    )

    if resguardo.estado != ResguardoTrabajador.EstadoResguardo.BORRADOR:
        messages.error(
            request,
            "Solo se puede editar un resguardo mientras está en borrador.",
        )
        return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")

    if request.method == "POST":
        form = ResguardoTrabajadorForm(
            request.POST,
            request.FILES,
            instance=resguardo,
            trabajador=resguardo.trabajador,
        )
        formset = DetalleResguardoFormSet(request.POST, instance=resguardo)

        if all([form.is_valid(), formset.is_valid()]):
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
@permiso_modulo_required("RRHH", "ver")
def resguardo_detail(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "persona_operativa__trabajador__area",
            "persona_operativa__trabajador__puesto",
            "persona_operativa__personal_externo__area",
            "persona_operativa__personal_externo__puesto",
            "plantilla",
        ).prefetch_related(
            "detalles",
            "cierres__recibido_por",
            "cierres__detalles__detalle_resguardo",
        ),
        pk=pk,
    )

    _preparar_resguardo_para_consulta(resguardo)

    return render(
        request,
        "recursos_humanos/resguardos/detail.html",
        {
            "resguardo": resguardo,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def resguardo_clasificar_articulos(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_for_update().prefetch_related(
            "detalles",
            "detalles__detalles_cierre",
        ),
        pk=pk,
    )

    if resguardo.estado != ResguardoTrabajador.EstadoResguardo.ACTIVO:
        messages.error(
            request,
            "La clasificación controlada solo está disponible para "
            "resguardos activos.",
        )
        return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")

    detalles_por_clasificar = [
        detalle
        for detalle in resguardo.detalles.all()
        if detalle.tipo_control == DetalleResguardoTrabajador.TipoControl.POR_CLASIFICAR
    ]

    if not detalles_por_clasificar:
        messages.info(request, "Todos los artículos ya están clasificados.")
        return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")

    if request.method == "POST":
        errores = []
        cambios = []
        permitidos = {
            DetalleResguardoTrabajador.TipoControl.RETORNABLE,
            DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
        }

        for detalle in detalles_por_clasificar:
            valor = request.POST.get(f"tipo_control_{detalle.id}", "")
            if valor not in permitidos:
                errores.append(
                    f'Selecciona el tipo de control de "{detalle.nombre_articulo}".'
                )
            elif detalle.detalles_cierre.exists():
                errores.append(
                    f'No se puede reclasificar "{detalle.nombre_articulo}" porque '
                    "ya tiene movimientos registrados."
                )
            else:
                detalle.tipo_control = valor
                cambios.append(detalle)

        if errores:
            for error in errores:
                messages.error(request, error)
        else:
            DetalleResguardoTrabajador.objects.bulk_update(
                cambios,
                ["tipo_control"],
            )
            messages.success(
                request,
                "Los artículos históricos fueron clasificados correctamente.",
            )
            return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")

    return render(
        request,
        "recursos_humanos/resguardos/clasificar.html",
        {
            "resguardo": resguardo,
            "detalles_por_clasificar": detalles_por_clasificar,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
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

    return respuesta_archivo_privado(
        archivo.open("rb"), as_attachment=True, filename=archivo.name.split("/")[-1]
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def resguardo_cierre_download_file(request, pk):
    cierre = get_object_or_404(CierreResguardoTrabajador, pk=pk)
    if not cierre.evidencia:
        raise Http404("El cierre no tiene evidencia general.")
    return respuesta_archivo_privado(
        cierre.evidencia.open("rb"),
        as_attachment=True,
        filename=cierre.evidencia.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def resguardo_movimiento_download_file(request, pk):
    movimiento = get_object_or_404(DetalleCierreResguardoTrabajador, pk=pk)
    if not movimiento.evidencia:
        raise Http404("El movimiento no tiene evidencia individual.")
    return respuesta_archivo_privado(
        movimiento.evidencia.open("rb"),
        as_attachment=True,
        filename=movimiento.evidencia.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def resguardo_subir_firmado(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador", "trabajador__area", "trabajador__puesto",
            "persona_operativa__trabajador__area",
            "persona_operativa__trabajador__puesto",
            "persona_operativa__personal_externo__area",
            "persona_operativa__personal_externo__puesto",
        ).prefetch_related("detalles"),
        pk=pk,
    )

    if resguardo.estado != ResguardoTrabajador.EstadoResguardo.GENERADO:
        messages.error(
            request,
            "El documento firmado solo puede cargarse cuando el resguardo "
            "está generado.",
        )
        return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")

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
@permiso_modulo_required("RRHH", "editar")
def resguardo_registrar_cierre(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "persona_operativa__trabajador__area",
            "persona_operativa__trabajador__puesto",
            "persona_operativa__personal_externo__area",
            "persona_operativa__personal_externo__puesto",
        ).prefetch_related(
            "detalles",
            "cierres",
            "cierres__detalles",
        ),
        pk=pk,
    )
    for detalle in resguardo.detalles.all():
        detalle.cantidad_resuelta_visual = cantidad_resuelta_detalle(detalle)
        detalle.cantidad_pendiente_visual = cantidad_pendiente_detalle(detalle)

    if resguardo.estado != ResguardoTrabajador.EstadoResguardo.ACTIVO:
        messages.error(
            request,
            "Solo se pueden registrar devoluciones o cierres "
            "sobre resguardos activos.",
        )
        return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")

    if request.method == "POST":
        form = CierreResguardoForm(
            request.POST,
            request.FILES,
            prefix="cierre",
        )

        formset = MovimientoCierreResguardoFormSet(
            request.POST,
            request.FILES,
            prefix="movimientos",
            form_kwargs={
                "resguardo": resguardo,
            },
        )

        if form.is_valid() and formset.is_valid():

            movimientos = []

            for movimiento_form in formset:

                if not movimiento_form.cleaned_data:
                    continue

                if movimiento_form.cleaned_data.get("DELETE"):
                    continue

                detalle = movimiento_form.cleaned_data.get("detalle")

                if not detalle:
                    continue

                movimientos.append(
                    {
                        "detalle_id": detalle.pk,
                        "cantidad": (movimiento_form.cleaned_data.get("cantidad")),
                        "resultado": (movimiento_form.cleaned_data.get("resultado")),
                        "causa": (movimiento_form.cleaned_data.get("causa")),
                        "recibido_fisicamente": (
                            movimiento_form.cleaned_data.get(
                                "recibido_fisicamente",
                                False,
                            )
                        ),
                        "responsabilidad": (
                            movimiento_form.cleaned_data.get("responsabilidad")
                        ),
                        "observaciones": (
                            movimiento_form.cleaned_data.get(
                                "observaciones",
                                "",
                            )
                        ),
                        "evidencia": (movimiento_form.cleaned_data.get("evidencia")),
                    }
                )

            try:
                resultado = registrar_cierre_resguardo(
                    resguardo=resguardo,
                    recibido_por=request.user,
                    movimientos=movimientos,
                    fecha_cierre=form.cleaned_data["fecha_cierre"],
                    observaciones=form.cleaned_data.get(
                        "observaciones",
                        "",
                    ),
                    evidencia_general=form.cleaned_data.get("evidencia_general"),
                )

            except ValidationError as error:
                form.add_error(
                    None,
                    error,
                )

            else:
                if resultado["cerrado"]:
                    messages.success(
                        request,
                        "Recepción registrada correctamente. "
                        "Todas las partidas fueron resueltas y "
                        "el resguardo quedó cerrado.",
                    )

                else:
                    messages.success(
                        request,
                        "Recepción parcial registrada correctamente. "
                        "El resguardo continúa activo porque todavía "
                        "existen artículos pendientes.",
                    )

                return redirect(
                    f"/recursos-humanos/resguardos/" f"{resguardo.id}/?embed=1"
                )

    else:
        form = CierreResguardoForm(prefix="cierre")

        formset = MovimientoCierreResguardoFormSet(
            prefix="movimientos",
            form_kwargs={
                "resguardo": resguardo,
            },
        )

    return render(
        request,
        "recursos_humanos/resguardos/cerrar.html",
        {
            "resguardo": resguardo,
            "form": form,
            "formset": formset,
            "titulo": "Registrar devolución / cierre",
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def resguardo_download_firmado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_firmado:
        raise Http404("El resguardo no tiene documento firmado.")

    return respuesta_archivo_privado(
        resguardo.documento_firmado.open("rb"),
        as_attachment=True,
        filename=resguardo.documento_firmado.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def nomina_index(request):
    return render_rh_page(
        request,
        "Nómina",
        "Registro administrativo de nómina, PDF, XML y datos de timbrado.",
        "bi-receipt",
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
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
        calcular_resumen_vacaciones(trabajador) for trabajador in trabajadores_resumen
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

                with transaction.atomic():
                    preparar_solicitud_vacaciones(solicitud)
                    solicitud.save()
                    registrar_evento_rrhh(
                        accion="VACACIONES_SOLICITADAS",
                        descripcion="RRHH registró una solicitud de vacaciones.",
                        entidad_tipo="SolicitudVacaciones", entidad_id=solicitud.pk,
                        entidad_etiqueta=f"Vacaciones {solicitud.pk}", actor=request.user,
                        despues={"estado": solicitud.estado},
                        referencias={"solicitud_id": solicitud.pk,
                                     "trabajador_id": solicitud.trabajador_id},
                        metadatos={"canal": "RRHH"},
                        clave_deduplicacion=f"rrhh:vacaciones:{solicitud.pk}:solicitada",
                    )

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
@permiso_modulo_required("RRHH", "ver")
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
                solicitud=solicitud, observacion=observacion,
                usuario=request.user, canal="RRHH",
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
            with transaction.atomic():
                generar_documento_vacaciones_docx(solicitud)
                _auditar_documento_laboral(
                    objeto=solicitud, usuario=request.user, operacion="GENERADO",
                    tipo_documento="VACACIONES",
                    trabajador_id=solicitud.trabajador_id,
                )
            messages.success(request, "Documento de vacaciones generado correctamente.")

        except Exception as error:
            _auditar_error_rrhh_seguro(
                usuario=request.user, operacion="GENERAR_DOCUMENTO_VACACIONES",
                entidad_tipo="SolicitudVacaciones", entidad_id=solicitud.pk,
                referencias={"documento_id": solicitud.pk,
                             "trabajador_id": solicitud.trabajador_id},
            )
            messages.error(request, f"No se pudo generar el documento: {error}")

    return redirect(f"/recursos-humanos/vacaciones/{solicitud.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
def imss_infonavit_index(request):
    creditos = CreditoInfonavit.objects.select_related(
        "trabajador", "trabajador__area", "trabajador__empresa", "verificado_por"
    ).annotate(total_avisos=Count("avisos"))
    busqueda = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()
    if busqueda:
        creditos = creditos.filter(
            Q(trabajador__nombre__icontains=busqueda)
            | Q(trabajador__apellido_paterno__icontains=busqueda)
            | Q(trabajador__apellido_materno__icontains=busqueda)
            | Q(numero_credito__icontains=busqueda)
        )
    if estado in CreditoInfonavit.Estado.values:
        creditos = creditos.filter(estado=estado)

    return render(
        request,
        "recursos_humanos/infonavit/index.html",
        {
            "creditos": creditos,
            "busqueda": busqueda,
            "estado_seleccionado": estado,
            "estados": CreditoInfonavit.Estado.choices,
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def infonavit_detail(request, pk):
    credito = get_object_or_404(
        CreditoInfonavit.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__empresa",
            "verificado_por",
        ).prefetch_related(
            "avisos__registrado_por",
        ),
        pk=pk,
    )

    descuentos = (
        DescuentoProgramadoInfonavit.objects.filter(
            aviso__credito=credito,
        )
        .select_related(
            "aviso",
            "gestionado_por",
        )
        .order_by(
            "fecha_programada",
            "numero_parcialidad",
            "id",
        )
    )

    return render(
        request,
        "recursos_humanos/infonavit/detail.html",
        {
            "credito": credito,
            "descuentos": descuentos,
            "puede_autorizar": usuario_tiene_permiso(
                request.user,
                "RRHH",
                "autorizar",
            ),
            "puede_crear": usuario_tiene_permiso(
                request.user,
                "RRHH",
                "crear",
            ),
            "puede_editar": usuario_tiene_permiso(
                request.user,
                "RRHH",
                "editar",
            ),
            "hoy": timezone.localdate(),
        },
    )


@login_required
@permiso_modulo_required("RRHH", "autorizar")
def infonavit_verificar(request, pk):
    credito = get_object_or_404(CreditoInfonavit, pk=pk)
    initial = {
        "numero_credito": credito.numero_credito,
        "fecha_verificacion": credito.fecha_verificacion or timezone.localdate(),
        "observaciones": credito.observaciones,
    }
    if request.method == "POST":
        form = VerificacionCreditoInfonavitForm(request.POST)
        if form.is_valid():
            try:
                verificar_credito_infonavit(
                    credito=credito,
                    numero_credito=form.cleaned_data["numero_credito"],
                    fecha_verificacion=form.cleaned_data["fecha_verificacion"],
                    usuario=request.user,
                    observaciones=form.cleaned_data["observaciones"],
                )
            except ValidationError as error:
                form.add_error(None, error)
                _auditar_rechazo_rrhh(
                    usuario=request.user, operacion="VERIFICAR_CREDITO_INFONAVIT",
                    entidad_tipo="CreditoInfonavit", entidad_id=credito.pk,
                    referencias={"credito_infonavit_id": credito.pk,
                                 "trabajador_id": credito.trabajador_id},
                )
            else:
                messages.success(
                    request, "Crédito verificado en el portal correctamente."
                )
                return redirect(f"/recursos-humanos/infonavit/{credito.id}/?embed=1")
    else:
        form = VerificacionCreditoInfonavitForm(initial=initial)
    return render(
        request,
        "recursos_humanos/infonavit/form.html",
        {"form": form, "credito": credito, "titulo": "Verificar crédito en portal"},
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
def infonavit_aviso_create(request, pk):
    credito = get_object_or_404(CreditoInfonavit, pk=pk)
    if request.method == "POST":
        form = AvisoInfonavitForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                registrar_aviso_infonavit(
                    credito=credito,
                    usuario=request.user,
                    datos=form.cleaned_data,
                )
            except ValidationError as error:
                form.add_error(None, error)
                _auditar_rechazo_rrhh(
                    usuario=request.user, operacion="REGISTRAR_AVISO_INFONAVIT",
                    entidad_tipo="CreditoInfonavit", entidad_id=credito.pk,
                    referencias={"credito_infonavit_id": credito.pk,
                                 "trabajador_id": credito.trabajador_id},
                )
            else:
                messages.success(request, "Aviso Infonavit registrado correctamente.")
                return redirect(f"/recursos-humanos/infonavit/{credito.id}/?embed=1")
    else:
        form = AvisoInfonavitForm(
            initial={
                "fecha_aviso": timezone.localdate(),
                "fecha_inicio_aplicacion": timezone.localdate(),
            }
        )
    return render(
        request,
        "recursos_humanos/infonavit/form.html",
        {"form": form, "credito": credito, "titulo": "Registrar aviso Infonavit"},
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def infonavit_aviso_download(request, pk):
    aviso = get_object_or_404(AvisoInfonavit, pk=pk)
    if not aviso.archivo:
        raise Http404("El aviso no tiene documento asociado.")
    return respuesta_archivo_privado(
        aviso.archivo.open("rb"),
        as_attachment=True,
        filename=Path(aviso.archivo.name).name,
    )


@login_required
@require_POST
@permiso_modulo_required("RRHH", "editar")
def infonavit_descuento_confirmar(request, pk):
    descuento = get_object_or_404(
        DescuentoProgramadoInfonavit.objects.select_related(
            "aviso",
            "aviso__credito",
        ),
        pk=pk,
    )

    try:
        confirmar_descuento_programado(
            descuento=descuento,
            usuario=request.user,
            observaciones=request.POST.get(
                "observaciones",
                "",
            ),
        )

    except ValidationError as error:
        _auditar_rechazo_rrhh(
            usuario=request.user, operacion="CONFIRMAR_DESCUENTO_INFONAVIT",
            entidad_tipo="DescuentoProgramadoInfonavit", entidad_id=descuento.pk,
            referencias={"descuento_infonavit_id": descuento.pk,
                         "aviso_infonavit_id": descuento.aviso_id},
        )
        messages.error(
            request,
            " ".join(error.messages),
        )

    else:
        messages.success(
            request,
            (
                f"Parcialidad #{descuento.numero_parcialidad} "
                "confirmada como capturada en nómina."
            ),
        )

    return redirect(
        f"/recursos-humanos/infonavit/" f"{descuento.aviso.credito_id}/?embed=1"
    )


@login_required
@require_POST
@permiso_modulo_required("RRHH", "editar")
def infonavit_descuento_omitir(request, pk):
    descuento = get_object_or_404(
        DescuentoProgramadoInfonavit.objects.select_related(
            "aviso",
            "aviso__credito",
        ),
        pk=pk,
    )

    try:
        omitir_descuento_programado(
            descuento=descuento,
            usuario=request.user,
            observaciones=request.POST.get(
                "observaciones",
                "",
            ),
        )

    except ValidationError as error:
        _auditar_rechazo_rrhh(
            usuario=request.user, operacion="OMITIR_DESCUENTO_INFONAVIT",
            entidad_tipo="DescuentoProgramadoInfonavit", entidad_id=descuento.pk,
            referencias={"descuento_infonavit_id": descuento.pk,
                         "aviso_infonavit_id": descuento.aviso_id},
        )
        messages.error(
            request,
            " ".join(error.messages),
        )

    else:
        messages.warning(
            request,
            (f"Parcialidad #{descuento.numero_parcialidad} " "marcada como omitida."),
        )

    return redirect(
        f"/recursos-humanos/infonavit/" f"{descuento.aviso.credito_id}/?embed=1"
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
def memorandums_index(request):
    memorandums = (
        Memorandum.objects.select_related(
            "empresa",
            "area",
            "trabajador",
            "trabajador__puesto",
            "plantilla",
            "registrado_por",
            "dia_no_laborable",
        )
        .prefetch_related("destinatarios")
        .all()
    )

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
        ("RRHH", "crear"),
        ("DIRECCION", "crear"),
    ]
)
@transaction.atomic
def memorandum_create(request):
    if request.method == "POST":
        form = MemorandumForm(request.POST)

        if form.is_valid():
            memorandum = form.save(commit=False)
            memorandum.registrado_por = request.user
            memorandum.estado = Memorandum.EstadoMemorandum.BORRADOR
            memorandum.save()
            form.save_m2m()
            _auditar_documento_laboral(
                objeto=memorandum, usuario=request.user, operacion="CREADO",
                tipo_documento="MEMORANDUM",
                trabajador_id=memorandum.trabajador_id,
                campos_modificados=form.changed_data,
            )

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
            "destinatarios_seleccionados": _destinatarios_seleccionados_memorandum(
                request
            ),
            "dias_no_laborables_data": list(
                DiaNoLaborable.objects.filter(activo=True).values(
                    "id", "empresa_id", "fecha_inicio", "fecha_fin", "nombre"
                )
            ),
            "empresas_memorandum_data": list(
                Empresa.objects.filter(activa=True).values(
                    "id", "razon_social", "representante_legal", "lugar_firma"
                )
            ),
            "trabajadores_memorandum_data": list(
                Trabajador.objects.filter(activo=True).values("id", "empresa_id")
            ),
        },
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "editar"),
        ("DIRECCION", "editar"),
    ]
)
@transaction.atomic
def memorandum_update(request, pk):
    memorandum = get_object_or_404(
        Memorandum.objects.select_related(
            "empresa",
            "area",
            "trabajador",
        ).prefetch_related("destinatarios"),
        pk=pk,
    )

    if memorandum.estado == Memorandum.EstadoMemorandum.FIRMADO:
        messages.error(request, "No se puede editar un memorándum firmado.")
        return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")

    if request.method == "POST":
        form = MemorandumForm(request.POST, instance=memorandum)

        if form.is_valid():
            hubo_cambios = form.has_changed()
            estado_anterior = memorandum.estado
            memorandum = form.save(commit=False)

            if memorandum.documento_generado:
                memorandum.estado = Memorandum.EstadoMemorandum.BORRADOR
                memorandum.documento_generado = None

            memorandum.save()
            form.save_m2m()
            if hubo_cambios:
                _auditar_documento_laboral(
                    objeto=memorandum, usuario=request.user, operacion="EDITADO",
                    tipo_documento="MEMORANDUM",
                    trabajador_id=memorandum.trabajador_id,
                    estado_anterior=estado_anterior,
                    campos_modificados=form.changed_data,
                )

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
            "destinatarios_seleccionados": _destinatarios_seleccionados_memorandum(
                request, memorandum
            ),
            "dias_no_laborables_data": list(
                DiaNoLaborable.objects.filter(activo=True).values(
                    "id", "empresa_id", "fecha_inicio", "fecha_fin", "nombre"
                )
            ),
            "empresas_memorandum_data": list(
                Empresa.objects.filter(activa=True).values(
                    "id", "razon_social", "representante_legal", "lugar_firma"
                )
            ),
            "trabajadores_memorandum_data": list(
                Trabajador.objects.filter(activo=True).values("id", "empresa_id")
            ),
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
            "dia_no_laborable",
        ).prefetch_related("destinatarios"),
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
        ("RRHH", "editar"),
        ("DIRECCION", "editar"),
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
            with transaction.atomic():
                generar_memorandum_docx(memorandum)
                _auditar_documento_laboral(
                    objeto=memorandum, usuario=request.user, operacion="GENERADO",
                    tipo_documento="MEMORANDUM", trabajador_id=memorandum.trabajador_id,
                )
            messages.success(request, "Memorándum generado correctamente.")

        except Exception as error:
            _auditar_error_rrhh_seguro(
                usuario=request.user, operacion="GENERAR_MEMORANDUM",
                entidad_tipo="Memorandum", entidad_id=memorandum.pk,
                referencias={"documento_id": memorandum.pk,
                             "trabajador_id": memorandum.trabajador_id},
            )
            messages.error(request, f"No se pudo generar el memorándum: {error}")

    return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "ver"),
        ("DIRECCION", "ver"),
    ]
)
@require_safe
def memorandum_download_generado(request, pk):
    memorandum = get_object_or_404(Memorandum, pk=pk)

    if not memorandum.documento_generado:
        raise Http404("El memorándum no tiene documento generado.")

    return respuesta_archivo_privado(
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
@require_safe
def memorandum_download_firmado(request, pk):
    memorandum = get_object_or_404(Memorandum, pk=pk)

    if not memorandum.documento_firmado:
        raise Http404("El memorándum no tiene documento firmado.")

    return respuesta_archivo_privado(
        memorandum.documento_firmado.open("rb"),
        as_attachment=True,
        filename=memorandum.documento_firmado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "editar"),
        ("DIRECCION", "editar"),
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
            with transaction.atomic():
                estado_anterior = memorandum.estado
                memorandum = form.save(commit=False)
                memorandum.estado = Memorandum.EstadoMemorandum.FIRMADO
                memorandum.save()
                _auditar_documento_laboral(
                    objeto=memorandum, usuario=request.user, operacion="FIRMADO",
                    tipo_documento="MEMORANDUM",
                    trabajador_id=memorandum.trabajador_id,
                    estado_anterior=estado_anterior,
                )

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
        ("RRHH", "autorizar"),
        ("DIRECCION", "autorizar"),
    ]
)
def memorandum_cancelar(request, pk):
    memorandum = get_object_or_404(Memorandum, pk=pk)

    if request.method == "POST":
        with transaction.atomic():
            estado_anterior = memorandum.estado
            memorandum.estado = Memorandum.EstadoMemorandum.CANCELADO
            memorandum.save(update_fields=["estado", "actualizado_en"])
            _auditar_documento_laboral(
                objeto=memorandum, usuario=request.user, operacion="CANCELADO",
                tipo_documento="MEMORANDUM",
                trabajador_id=memorandum.trabajador_id,
                estado_anterior=estado_anterior,
            )

        messages.success(request, "Memorándum cancelado correctamente.")

    return redirect(f"/recursos-humanos/memorandums/{memorandum.id}/?embed=1")


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "crear"),
        ("DIRECCION", "crear"),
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
        ("RRHH", "crear"),
        ("DIRECCION", "crear"),
    ]
)
@transaction.atomic
def carta_recomendacion_create(request):
    if request.method == "POST":
        form = CartaRecomendacionForm(request.POST)

        if form.is_valid():
            carta = form.save(commit=False)
            carta.registrado_por = request.user
            carta.estado = CartaRecomendacion.EstadoCarta.BORRADOR
            carta.save()
            _auditar_documento_laboral(
                objeto=carta, usuario=request.user, operacion="CREADO",
                tipo_documento="CARTA_RECOMENDACION",
                trabajador_id=carta.trabajador_id,
                campos_modificados=form.changed_data,
            )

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
        ("RRHH", "editar"),
        ("DIRECCION", "editar"),
    ]
)
@transaction.atomic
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
            hubo_cambios = form.has_changed()
            estado_anterior = carta.estado
            carta = form.save(commit=False)

            if carta.documento_generado:
                carta.estado = CartaRecomendacion.EstadoCarta.BORRADOR
                carta.documento_generado = None

            carta.save()
            if hubo_cambios:
                _auditar_documento_laboral(
                    objeto=carta, usuario=request.user, operacion="EDITADO",
                    tipo_documento="CARTA_RECOMENDACION",
                    trabajador_id=carta.trabajador_id,
                    estado_anterior=estado_anterior,
                    campos_modificados=form.changed_data,
                )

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
        ("RRHH", "editar"),
        ("DIRECCION", "editar"),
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
            with transaction.atomic():
                generar_carta_recomendacion_docx(carta)
                _auditar_documento_laboral(
                    objeto=carta, usuario=request.user, operacion="GENERADO",
                    tipo_documento="CARTA_RECOMENDACION", trabajador_id=carta.trabajador_id,
                )
            messages.success(request, "Carta de recomendación generada correctamente.")

        except Exception as error:
            _auditar_error_rrhh_seguro(
                usuario=request.user, operacion="GENERAR_CARTA_RECOMENDACION",
                entidad_tipo="CartaRecomendacion", entidad_id=carta.pk,
                referencias={"documento_id": carta.pk,
                             "trabajador_id": carta.trabajador_id},
            )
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
@require_safe
def carta_recomendacion_download_generada(request, pk):
    carta = get_object_or_404(CartaRecomendacion, pk=pk)

    if not carta.documento_generado:
        raise Http404("La carta de recomendación no tiene documento generado.")

    return respuesta_archivo_privado(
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
@require_safe
def carta_recomendacion_download_firmada(request, pk):
    carta = get_object_or_404(CartaRecomendacion, pk=pk)

    if not carta.documento_firmado:
        raise Http404("La carta de recomendación no tiene documento firmado.")

    return respuesta_archivo_privado(
        carta.documento_firmado.open("rb"),
        as_attachment=True,
        filename=carta.documento_firmado.name.split("/")[-1],
    )


@login_required
@permiso_cualquier_modulo_required(
    [
        ("RRHH", "editar"),
        ("DIRECCION", "editar"),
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
            with transaction.atomic():
                estado_anterior = carta.estado
                carta = form.save(commit=False)
                carta.estado = CartaRecomendacion.EstadoCarta.FIRMADA
                carta.save()
                _auditar_documento_laboral(
                    objeto=carta, usuario=request.user, operacion="FIRMADO",
                    tipo_documento="CARTA_RECOMENDACION",
                    trabajador_id=carta.trabajador_id,
                    estado_anterior=estado_anterior,
                )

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
        ("RRHH", "autorizar"),
        ("DIRECCION", "autorizar"),
    ]
)
def carta_recomendacion_cancelar(request, pk):
    carta = get_object_or_404(CartaRecomendacion, pk=pk)

    if request.method == "POST":
        with transaction.atomic():
            estado_anterior = carta.estado
            carta.estado = CartaRecomendacion.EstadoCarta.CANCELADA
            carta.save(update_fields=["estado", "actualizado_en"])
            _auditar_documento_laboral(
                objeto=carta, usuario=request.user, operacion="CANCELADO",
                tipo_documento="CARTA_RECOMENDACION",
                trabajador_id=carta.trabajador_id,
                estado_anterior=estado_anterior,
            )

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
@permiso_cualquier_modulo_required([("RRHH", "ver"), ("DIRECCION", "ver")])
def baja_detail(request, pk):
    baja = get_object_or_404(
        BajaTrabajador.objects.select_related(
            "trabajador",
            "trabajador__area",
            "trabajador__puesto",
            "trabajador__empresa",
            "renuncia_origen",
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
    participaciones_colectivas_pendientes = (
        obtener_participaciones_colectivas_pendientes(baja.trabajador)
        .select_related("resguardo", "resguardo__area", "resguardo__empresa")
        .prefetch_related("resguardo__detalles")
    )
    total_resguardos_individuales = resguardos_pendientes.count()
    total_resguardos_colectivos = participaciones_colectivas_pendientes.count()
    puede_corregir_baja = usuario_tiene_permiso(request.user, "RRHH", "editar")
    puede_cancelar_proceso = usuario_tiene_permiso(
        request.user, "DIRECCION", "autorizar"
    )
    cancelacion_form = CancelacionBajaForm(
        puede_corregir=puede_corregir_baja,
        puede_cancelar_proceso=puede_cancelar_proceso,
        tiene_renuncia=bool(baja.renuncia_origen_id),
    )

    return render(
        request,
        "recursos_humanos/bajas/detail.html",
        {
            "baja": baja,
            "resguardos_pendientes": resguardos_pendientes,
            "participaciones_colectivas_pendientes": (
                participaciones_colectivas_pendientes
            ),
            "total_resguardos_individuales": total_resguardos_individuales,
            "total_resguardos_colectivos": total_resguardos_colectivos,
            "total_resguardos_pendientes": (
                total_resguardos_individuales + total_resguardos_colectivos
            ),
            "cancelacion_form": cancelacion_form,
            "puede_cancelar_baja": (
                puede_corregir_baja
                or (puede_cancelar_proceso and baja.renuncia_origen_id)
            ),
        },
    )


@login_required
@permiso_modulo_required("RRHH", "autorizar")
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
@permiso_cualquier_modulo_required([("RRHH", "editar"), ("DIRECCION", "autorizar")])
def baja_cancelar(request, pk):
    baja = get_object_or_404(
        BajaTrabajador.objects.select_related(
            "renuncia_origen",
            "renuncia_origen__intencion_renuncia",
        ),
        pk=pk,
    )

    if request.method == "POST":
        puede_corregir = usuario_tiene_permiso(request.user, "RRHH", "editar")
        puede_cancelar_proceso = usuario_tiene_permiso(
            request.user, "DIRECCION", "autorizar"
        )
        form = CancelacionBajaForm(
            request.POST,
            puede_corregir=puede_corregir,
            puede_cancelar_proceso=puede_cancelar_proceso,
            tiene_renuncia=bool(baja.renuncia_origen_id),
        )
        if form.is_valid():
            try:
                cancelar_baja_trabajador(
                    baja=baja,
                    usuario_cancela=request.user,
                    alcance=form.cleaned_data["alcance"],
                    motivo=form.cleaned_data["motivo"],
                )
            except ValidationError as error:
                messages.error(request, error)
            else:
                messages.success(request, "Baja laboral cancelada correctamente.")
        else:
            messages.error(
                request,
                "No fue posible cancelar: revisa el alcance y captura el motivo.",
            )

    return redirect(f"/recursos-humanos/bajas/{baja.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "editar")
def renuncia_preparar_baja(request, pk):
    renuncia = get_object_or_404(
        RenunciaVoluntaria.objects.select_related(
            "trabajador",
            "intencion_renuncia",
        ),
        pk=pk,
        activo=True,
        estado=RenunciaVoluntaria.EstadoRenuncia.RECIBIDA_RH,
    )
    if request.method == "POST":
        try:
            baja, creada = recibir_renuncia_firmada(
                renuncia=renuncia,
                usuario_recibe=request.user,
            )
        except ValidationError as error:
            messages.error(request, error)
        else:
            if creada:
                messages.success(request, "Se preparó una nueva baja corregida.")
            return redirect(f"/recursos-humanos/bajas/{baja.id}/?embed=1")
    return redirect("/recursos-humanos/renuncias/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def baja_documento_download(request, pk):
    baja = get_object_or_404(BajaTrabajador, pk=pk)

    if not baja.documento_baja:
        raise Http404("La baja no tiene documento adjunto.")

    return respuesta_archivo_privado(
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
@transaction.atomic
def acta_create(request):
    if request.method == "POST":
        form = ActaAdministrativaForm(request.POST)

        if form.is_valid():
            acta = form.save(commit=False)
            acta.registrado_por = request.user
            acta.estado = ActaAdministrativa.EstadoActa.BORRADOR
            acta.save()
            _auditar_documento_laboral(
                objeto=acta, usuario=request.user, operacion="CREADO",
                tipo_documento="ACTA_ADMINISTRATIVA",
                trabajador_id=acta.trabajador_id,
                campos_modificados=form.changed_data,
            )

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
@transaction.atomic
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
            hubo_cambios = form.has_changed()
            estado_anterior = acta.estado
            acta = form.save(commit=False)

            if acta.documento_generado:
                acta.estado = ActaAdministrativa.EstadoActa.BORRADOR
                acta.documento_generado = None

            acta.save()
            if hubo_cambios:
                _auditar_documento_laboral(
                    objeto=acta, usuario=request.user, operacion="EDITADO",
                    tipo_documento="ACTA_ADMINISTRATIVA",
                    trabajador_id=acta.trabajador_id,
                    estado_anterior=estado_anterior,
                    campos_modificados=form.changed_data,
                )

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
            with transaction.atomic():
                generar_acta_administrativa_docx(acta)
                _auditar_documento_laboral(
                    objeto=acta, usuario=request.user, operacion="GENERADO",
                    tipo_documento="ACTA_ADMINISTRATIVA", trabajador_id=acta.trabajador_id,
                )
            messages.success(request, "Acta administrativa generada correctamente.")

        except Exception as error:
            _auditar_error_rrhh_seguro(
                usuario=request.user, operacion="GENERAR_ACTA_ADMINISTRATIVA",
                entidad_tipo="ActaAdministrativa", entidad_id=acta.pk,
                referencias={"documento_id": acta.pk,
                             "trabajador_id": acta.trabajador_id},
            )
            messages.error(
                request, f"No se pudo generar el acta administrativa: {error}"
            )

    return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def acta_download_generada(request, pk):
    acta = get_object_or_404(ActaAdministrativa, pk=pk)

    if not acta.documento_generado:
        raise Http404("El acta administrativa no tiene documento generado.")

    return respuesta_archivo_privado(
        acta.documento_generado.open("rb"),
        as_attachment=True,
        filename=acta.documento_generado.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def acta_download_firmada(request, pk):
    acta = get_object_or_404(ActaAdministrativa, pk=pk)

    if not acta.documento_firmado:
        raise Http404("El acta administrativa no tiene documento firmado.")

    return respuesta_archivo_privado(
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
            with transaction.atomic():
                estado_anterior = acta.estado
                acta = form.save(commit=False)
                acta.estado = ActaAdministrativa.EstadoActa.FIRMADA
                acta.save()
                _auditar_documento_laboral(
                    objeto=acta, usuario=request.user, operacion="FIRMADO",
                    tipo_documento="ACTA_ADMINISTRATIVA",
                    trabajador_id=acta.trabajador_id,
                    estado_anterior=estado_anterior,
                )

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
@permiso_modulo_required("RRHH", "autorizar")
def acta_cancelar(request, pk):
    acta = get_object_or_404(ActaAdministrativa, pk=pk)

    if request.method == "POST":
        with transaction.atomic():
            estado_anterior = acta.estado
            acta.estado = ActaAdministrativa.EstadoActa.CANCELADA
            acta.save(update_fields=["estado", "actualizado_en"])
            _auditar_documento_laboral(
                objeto=acta, usuario=request.user, operacion="CANCELADO",
                tipo_documento="ACTA_ADMINISTRATIVA",
                trabajador_id=acta.trabajador_id,
                estado_anterior=estado_anterior,
            )

        messages.success(request, "Acta administrativa cancelada correctamente.")

    return redirect(f"/recursos-humanos/actas/{acta.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
def finiquitos_index(request):
    return render_rh_page(
        request,
        "Finiquitos",
        "Registro de baja, finiquito y cierre de expediente laboral.",
        "bi-person-x",
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def reportes_index(request):
    return render_rh_page(
        request,
        "Reportes RH",
        "Reportes de trabajadores, contratos, vacaciones, resguardos y nómina.",
        "bi-bar-chart",
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def contrato_subir_firmado(request, pk):
    contrato = get_object_or_404(
        ContratoTrabajador.objects.select_related("trabajador", "plantilla"), pk=pk
    )
    estados_firmables = {
        ContratoTrabajador.EstadoContrato.GENERADO,
        ContratoTrabajador.EstadoContrato.DESCARGADO,
        ContratoTrabajador.EstadoContrato.FIRMADO,
    }
    if contrato.estado not in estados_firmables:
        raise Http404("El contrato no está disponible para registrar su firma.")

    if request.method == "POST":
        form = ContratoFirmadoForm(request.POST, request.FILES, instance=contrato)

        if form.is_valid():
            with transaction.atomic():
                estado_anterior = contrato.estado
                contrato = form.save(commit=False)
                contrato.estado = ContratoTrabajador.EstadoContrato.FIRMADO
                contrato.actualizado_por = request.user
                contrato.save()
                _auditar_documento_laboral(
                    objeto=contrato, usuario=request.user, operacion="FIRMADO",
                    tipo_documento="CONTRATO", trabajador_id=contrato.trabajador_id,
                    estado_anterior=estado_anterior,
                )

            messages.success(request, "Contrato firmado registrado correctamente.")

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
@permiso_modulo_required("RRHH", "editar")
def resguardo_generar_documento(request, pk):
    resguardo = get_object_or_404(
        ResguardoTrabajador.objects.select_related(
            "trabajador", "plantilla"
        ).prefetch_related("detalles"),
        pk=pk,
    )

    if resguardo.estado != ResguardoTrabajador.EstadoResguardo.BORRADOR:
        messages.error(
            request,
            "Solo se puede generar el documento de un resguardo en borrador.",
        )
        return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")

    try:
        with transaction.atomic():
            generar_resguardo_docx(resguardo)
            _auditar_documento_laboral(
                objeto=resguardo, usuario=request.user, operacion="GENERADO",
                tipo_documento="RESGUARDO_INDIVIDUAL", trabajador_id=resguardo.trabajador_id,
            )
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))

    return redirect(f"/recursos-humanos/resguardos/{resguardo.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "ver")
@require_safe
def resguardo_download_generado(request, pk):
    resguardo = get_object_or_404(ResguardoTrabajador, pk=pk)

    if not resguardo.documento_generado:
        raise Http404("El resguardo no tiene documento generado.")

    return respuesta_archivo_privado(
        resguardo.documento_generado.open("rb"),
        as_attachment=True,
        filename=resguardo.documento_generado.name.split("/")[-1],
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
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

    try:
        with transaction.atomic():
            generar_constancia_docx(constancia)
            _auditar_documento_laboral(
                objeto=constancia, usuario=request.user, operacion="GENERADO",
                tipo_documento="CONSTANCIA_LABORAL",
                trabajador_id=constancia.trabajador_id,
            )
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))

    return redirect(f"/recursos-humanos/constancias/{constancia.id}/?embed=1")


@login_required
@permiso_modulo_required("RRHH", "editar")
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
            with transaction.atomic():
                estado_anterior = constancia.estado
                constancia = form.save(commit=False)

                if constancia.estado in [
                    ConstanciaLaboral.EstadoConstancia.BORRADOR,
                    ConstanciaLaboral.EstadoConstancia.GENERADA,
                ]:
                    constancia.estado = ConstanciaLaboral.EstadoConstancia.ENTREGADA

                constancia.save()
                _auditar_documento_laboral(
                    objeto=constancia, usuario=request.user, operacion="FIRMADO",
                    tipo_documento="CONSTANCIA_LABORAL",
                    trabajador_id=constancia.trabajador_id,
                    estado_anterior=estado_anterior,
                )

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
@permiso_modulo_required("RRHH", "ver")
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
@permiso_modulo_required("RRHH", "crear")
@transaction.atomic
def constancia_create(request):
    if request.method == "POST":
        form = ConstanciaLaboralForm(request.POST)

        if form.is_valid():
            constancia = form.save()
            _auditar_documento_laboral(
                objeto=constancia, usuario=request.user, operacion="CREADO",
                tipo_documento="CONSTANCIA_LABORAL",
                trabajador_id=constancia.trabajador_id,
                campos_modificados=form.changed_data,
            )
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
@permiso_modulo_required("RRHH", "crear")
@transaction.atomic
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
            _auditar_documento_laboral(
                objeto=constancia, usuario=request.user, operacion="CREADO",
                tipo_documento="CONSTANCIA_LABORAL",
                trabajador_id=trabajador.pk,
                campos_modificados=form.changed_data,
            )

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
@permiso_modulo_required("RRHH", "editar")
@transaction.atomic
def constancia_update(request, pk):
    constancia = get_object_or_404(
        ConstanciaLaboral.objects.select_related("trabajador"), pk=pk
    )

    if request.method == "POST":
        form = ConstanciaLaboralForm(
            request.POST, instance=constancia, trabajador=constancia.trabajador
        )

        if form.is_valid():
            hubo_cambios = form.has_changed()
            estado_anterior = constancia.estado
            constancia_actualizada = form.save(commit=False)
            constancia_actualizada.trabajador = constancia.trabajador
            constancia_actualizada.save()
            if hubo_cambios:
                _auditar_documento_laboral(
                    objeto=constancia_actualizada, usuario=request.user,
                    operacion="EDITADO", tipo_documento="CONSTANCIA_LABORAL",
                    trabajador_id=constancia.trabajador_id,
                    estado_anterior=estado_anterior,
                    campos_modificados=form.changed_data,
                )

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
@permiso_modulo_required("RRHH", "ver")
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
@permiso_modulo_required("RRHH", "ver")
@require_safe
def constancia_download_file(request, pk, campo):
    constancia = get_object_or_404(ConstanciaLaboral, pk=pk)

    campos_permitidos = {
        "generado": constancia.documento_generado,
        "firmado": constancia.documento_firmado,
    }

    archivo = campos_permitidos.get(campo)

    if not archivo:
        raise Http404("Archivo no disponible.")

    return respuesta_archivo_privado(
        archivo.open("rb"), as_attachment=True, filename=archivo.name.split("/")[-1]
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def rh_dashboard(request):
    hoy = timezone.localdate()
    hace_30_dias = hoy - timedelta(days=30)
    sincronizar_notificaciones_descuentos_infonavit(
        hoy=hoy,
    )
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
    reincorporaciones_pendientes_qs = (
        incapacidades_pendientes_reincorporacion(hoy)
        .select_related("trabajador", "trabajador__area", "trabajador__puesto")
        .order_by("fecha_fin")
    )
    reincorporaciones_pendientes = reincorporaciones_pendientes_qs.count()
    lista_reincorporaciones_pendientes = reincorporaciones_pendientes_qs[:8]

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
    # INFONAVIT
    # =========================

    descuentos_infonavit_pendientes_qs = (
        DescuentoProgramadoInfonavit.objects.filter(
            estado=DescuentoProgramadoInfonavit.Estado.PENDIENTE,
        )
        .select_related(
            "aviso",
            "aviso__credito",
            "aviso__credito__trabajador",
            "aviso__credito__trabajador__area",
            "aviso__credito__trabajador__empresa",
        )
        .order_by(
            "fecha_programada",
            "id",
        )
    )

    total_descuentos_infonavit_pendientes = descuentos_infonavit_pendientes_qs.count()

    total_descuentos_infonavit_hoy = descuentos_infonavit_pendientes_qs.filter(
        fecha_programada=hoy
    ).count()

    total_descuentos_infonavit_vencidos = descuentos_infonavit_pendientes_qs.filter(
        fecha_programada__lt=hoy
    ).count()

    proximos_descuentos_infonavit = list(descuentos_infonavit_pendientes_qs[:8])

    for descuento in proximos_descuentos_infonavit:
        diferencia = (descuento.fecha_programada - hoy).days

        descuento.dias_restantes = max(
            diferencia,
            0,
        )

        descuento.dias_vencido = max(
            -diferencia,
            0,
        )

        if diferencia < 0:
            descuento.estado_temporal = "VENCIDO"

        elif diferencia == 0:
            descuento.estado_temporal = "HOY"

        else:
            descuento.estado_temporal = "PROXIMO"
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
        + total_descuentos_infonavit_hoy
        + total_descuentos_infonavit_vencidos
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
            "reincorporaciones_pendientes": reincorporaciones_pendientes,
            "lista_reincorporaciones_pendientes": lista_reincorporaciones_pendientes,
            # Bajas
            "bajas_recientes": bajas_recientes,
            "total_bajas_recientes": total_bajas_recientes,
            "bajas_pendientes_confirmar": bajas_pendientes_confirmar,
            "total_bajas_pendientes_confirmar": total_bajas_pendientes_confirmar,
            # Expedientes
            "expedientes_incompletos": expedientes_incompletos,
            "lista_expedientes_incompletos": lista_expedientes_incompletos,
            # Infonavit
            "proximos_descuentos_infonavit": proximos_descuentos_infonavit,
            "total_descuentos_infonavit_pendientes": (
                total_descuentos_infonavit_pendientes
            ),
            "total_descuentos_infonavit_hoy": (total_descuentos_infonavit_hoy),
            "total_descuentos_infonavit_vencidos": (
                total_descuentos_infonavit_vencidos
            ),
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
            with transaction.atomic():
                incapacidad = form.save(commit=False)
                incapacidad.registrado_por = request.user
                incapacidad.save()
                aplicar_incapacidad_a_asistencias(incapacidad)
                registrar_evento_rrhh(
                    accion="INCAPACIDAD_REGISTRADA",
                    descripcion="Se registró una incapacidad laboral.",
                    entidad_tipo="IncapacidadTrabajador", entidad_id=incapacidad.pk,
                    entidad_etiqueta=f"Incapacidad {incapacidad.pk}", actor=request.user,
                    despues={"estado": incapacidad.estado},
                    referencias={"incapacidad_id": incapacidad.pk,
                                 "trabajador_id": incapacidad.trabajador_id},
                    metadatos={"canal": "RRHH"},
                    clave_deduplicacion=f"rrhh:incapacidad:{incapacidad.pk}:registrada",
                )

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
            "puede_confirmar_reincorporacion": (
                incapacidad.estado == IncapacidadTrabajador.Estado.REGISTRADA
                and incapacidad.estado_reincorporacion
                == IncapacidadTrabajador.EstadoReincorporacion.PENDIENTE
                and incapacidad.fecha_fin < timezone.localdate()
                and incapacidad.trabajador.activo
            ),
            "reincorporacion_form": ConfirmacionReincorporacionIncapacidadForm(
                initial={"fecha_reincorporacion": timezone.localdate()}
            ),
        },
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
def incapacidad_confirmar_reincorporacion(request, pk):
    incapacidad = get_object_or_404(IncapacidadTrabajador, pk=pk)
    if request.method != "POST":
        return redirect(f"/recursos-humanos/incapacidades/{pk}/?embed=1")
    form = ConfirmacionReincorporacionIncapacidadForm(request.POST)
    if form.is_valid():
        try:
            confirmar_reincorporacion_incapacidad(
                incapacidad=incapacidad,
                resultado=form.cleaned_data["resultado"],
                fecha_reincorporacion=form.cleaned_data["fecha_reincorporacion"],
                observaciones=form.cleaned_data["observaciones"],
                usuario=request.user,
            )
        except ValidationError as error:
            messages.error(request, error)
        else:
            messages.success(request, "Seguimiento de reincorporación registrado.")
    else:
        messages.error(request, "Revisa el resultado, la fecha y las observaciones.")
    return redirect(f"/recursos-humanos/incapacidades/{pk}/?embed=1")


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

            with transaction.atomic():
                incapacidad = form.save()

                cambios = []
                if incapacidad.trabajador_id != trabajador_anterior.id:
                    cambios.append("trabajador_id")
                if incapacidad.fecha_inicio != fecha_inicio_anterior:
                    cambios.append("fecha_inicio")
                if incapacidad.fecha_fin != fecha_fin_anterior:
                    cambios.append("fecha_fin")
                if cambios:
                    IncapacidadTrabajador.objects.filter(pk=incapacidad.pk).update(
                        estado_reincorporacion=IncapacidadTrabajador.EstadoReincorporacion.PENDIENTE,
                        fecha_reincorporacion=None, observaciones_reincorporacion=None,
                        reincorporacion_confirmada_por=None,
                        fecha_confirmacion_reincorporacion=None,
                    )

                recalcular_rango_asistencia_trabajador(
                    trabajador_anterior, fecha_inicio_anterior, fecha_fin_anterior
                )
                aplicar_incapacidad_a_asistencias(incapacidad)
                if cambios:
                    registrar_evento_rrhh(
                        accion="INCAPACIDAD_EDITADA",
                        descripcion="Se actualizaron datos operativos de una incapacidad.",
                        entidad_tipo="IncapacidadTrabajador", entidad_id=incapacidad.pk,
                        entidad_etiqueta=f"Incapacidad {incapacidad.pk}", actor=request.user,
                        referencias={"incapacidad_id": incapacidad.pk,
                                     "trabajador_id": incapacidad.trabajador_id},
                        metadatos={"campos_modificados": cambios},
                    )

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

        with transaction.atomic():
            estado_anterior = incapacidad.estado
            incapacidad.estado = IncapacidadTrabajador.Estado.CANCELADA
            incapacidad.estado_reincorporacion = IncapacidadTrabajador.EstadoReincorporacion.NO_APLICA
            incapacidad.save(update_fields=["estado", "estado_reincorporacion", "actualizado_en"])
            recalcular_rango_asistencia_trabajador(trabajador, fecha_inicio, fecha_fin)
            registrar_evento_rrhh(
                accion="INCAPACIDAD_CANCELADA",
                descripcion="Se canceló una incapacidad laboral.",
                entidad_tipo="IncapacidadTrabajador", entidad_id=incapacidad.pk,
                entidad_etiqueta=f"Incapacidad {incapacidad.pk}", actor=request.user,
                antes={"estado": estado_anterior}, despues={"estado": incapacidad.estado},
                referencias={"incapacidad_id": incapacidad.pk,
                             "trabajador_id": incapacidad.trabajador_id},
                clave_deduplicacion=f"rrhh:incapacidad:{incapacidad.pk}:cancelada",
            )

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
    for numero_fila, fila in enumerate(hoja.iter_rows(values_only=True, max_col=MAX_COLUMNAS_ASISTENCIA), start=1):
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
    with importacion.archivo.open('rb') as archivo:
        with abrir_hoja_asistencia(archivo) as hoja:
            return _procesar_hoja_asistencia(importacion, hoja)


def _procesar_hoja_asistencia(importacion, hoja):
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

    for fila in hoja.iter_rows(min_row=fila_encabezado + 1, max_col=MAX_COLUMNAS_ASISTENCIA, values_only=True):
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
                resultado = clasificar_asistencia_por_horario(
                    trabajador=trabajador, fecha=fecha, checadas=checadas
                )
                if isinstance(resultado, dict):
                    estado = resultado.get("estado", "ERROR")
                    observaciones = resultado.get("observaciones", "")
                else:
                    estado, observaciones = resultado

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
            "puede_importar_asistencia": usuario_tiene_permiso(request.user, "RRHH", "crear"),
        },
    )


@login_required
@permiso_modulo_required("RRHH", "crear")
@csrf_protect
@require_http_methods(["GET", "POST"])
def asistencias_importar_excel(request):
    destinos = {
        "diarias": "recursos_humanos:asistencias_diarias",
        "historial": "recursos_humanos:asistencias_importaciones",
    }
    destino = destinos.get(request.GET.get("origen"))
    # El retorno modal solo existe para usuarios que también pueden consultar RRHH.
    if destino and not usuario_tiene_permiso(request.user, "RRHH", "ver"):
        destino = None
    return _importar_asistencia_compartida(request, destino=destino)


def _importar_asistencia_compartida(request, *, destino=None):
    """Procesamiento único; solo invocado desde vistas autenticadas y autorizadas."""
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
                    registrar_evento_rrhh(
                        accion="ASISTENCIA_IMPORTADA",
                        descripcion="Se procesó una importación de asistencia.",
                        entidad_tipo="ImportacionAsistencia", entidad_id=importacion.pk,
                        entidad_etiqueta=f"Importación {importacion.pk}", actor=request.user,
                        despues={"estado": importacion.estado},
                        referencias={"importacion_id": importacion.pk},
                        metadatos={"total_registros": importacion.total_registros,
                                   "resultado_operacion": importacion.estado},
                        clave_deduplicacion=f"rrhh:asistencia:importacion:{importacion.pk}",
                    )

                messages.success(
                    request,
                    "El archivo de asistencia fue importado y las faltas fueron generadas correctamente.",
                )
                if destino:
                    return redirect(reverse(destino) + "?embed=1")
                return redirect(
                    "recursos_humanos:asistencias_importacion_detalle", importacion.id
                )

            except Exception as error:
                if isinstance(error, ValidationError):
                    detalle = " ".join(error.messages)
                elif isinstance(error, ValueError) and str(error).startswith((
                    "No se encontró la fila de encabezados.",
                    "No se encontró la columna requerida:",
                    "La importación no tiene periodo detectado.",
                )):
                    detalle = str(error)
                else:
                    detalle = "Revisa el formato del archivo o solicita apoyo a soporte."
                messages.error(request, f"No se pudo procesar el archivo: {detalle}")
        elif destino:
            for errores in form.errors.values():
                for error in errores:
                    messages.error(request, str(error))
        if destino:
            return redirect(reverse(destino) + "?embed=1&importar=1")

    else:
        form = ImportacionAsistenciaForm()
        if destino:
            return redirect(reverse(destino) + "?embed=1&importar=1")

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
            "PERMISO_SIN_GOCE",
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
    "PERMISO_SIN_GOCE",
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
        estado__in=[
            "COMPLETA",
            "REGISTRO_INCOMPLETO",
            "SIN_HORARIO",
            "NO_LABORABLE",
            "PERMISO_SIN_GOCE",
        ]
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
            "PERMISO_SIN_GOCE",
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
            "puede_importar_asistencia": usuario_tiene_permiso(request.user, "RRHH", "crear"),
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
    memorandum = None

    memorandum_id = request.POST.get("memorandum_id") or request.GET.get("memorandum")

    if memorandum_id:
        memorandum = get_object_or_404(
            Memorandum.objects.select_related(
                "empresa",
                "dia_no_laborable",
            ),
            pk=memorandum_id,
        )

        if memorandum.estado == Memorandum.EstadoMemorandum.CANCELADO:
            messages.error(
                request,
                "No se puede registrar un día no laborable "
                "desde un memorándum cancelado.",
            )
            return redirect(
                "recursos_humanos:memorandum_detail",
                pk=memorandum.pk,
            )

        if memorandum.dia_no_laborable_id:
            messages.info(
                request, "Este memorándum ya tiene un día no laborable relacionado."
            )
            return redirect(
                "recursos_humanos:dia_no_laborable_detail",
                pk=memorandum.dia_no_laborable_id,
            )

    initial = {}

    if memorandum:
        initial = {
            "nombre": memorandum.asunto,
            "tipo": "MEMORANDUM_INTERNO",
            "fecha_inicio": memorandum.fecha_relacionada,
            "fecha_fin": (memorandum.fecha_fin_periodo or memorandum.fecha_relacionada),
            "empresa": memorandum.empresa_id,
            "referencia": memorandum.folio,
            "activo": True,
        }
        if memorandum.tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADOR:
            initial["alcance"] = DiaNoLaborable.Alcance.TRABAJADORES
            initial["trabajadores"] = [memorandum.trabajador_id]
        elif memorandum.tipo_destinatario == Memorandum.DestinatarioTipo.TRABAJADORES:
            initial["alcance"] = DiaNoLaborable.Alcance.TRABAJADORES
            initial["trabajadores"] = list(
                memorandum.destinatarios.values_list("pk", flat=True)
            )

    if request.method == "POST":
        form = DiaNoLaborableForm(
            request.POST,
            initial=initial,
        )
    else:
        form = DiaNoLaborableForm(
            initial=initial,
        )

    if memorandum:
        form.fields["tipo"].disabled = True
        form.fields["empresa"].disabled = True
        form.fields["referencia"].disabled = True

    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            dia = form.save(commit=False)

            if memorandum:
                dia.tipo = "MEMORANDUM_INTERNO"
                dia.empresa = memorandum.empresa
                dia.referencia = memorandum.folio

            dia.save()
            form.save_m2m()

            if memorandum:
                memorandum.dia_no_laborable = dia
                memorandum.save(
                    update_fields=[
                        "dia_no_laborable",
                        "actualizado_en",
                    ]
                )

        messages.success(request, "Día no laborable registrado correctamente.")

        return redirect(
            "recursos_humanos:dia_no_laborable_detail",
            pk=dia.id,
        )

    return render(
        request,
        "recursos_humanos/asistencias/dia_no_laborable_form.html",
        {
            "form": form,
            "titulo": (
                "Registrar día no laborable desde memorándum"
                if memorandum
                else "Nuevo día no laborable"
            ),
            "modo": "crear",
            "memorandum": memorandum,
            "trabajadores_seleccionados": _trabajadores_seleccionados_dia(
                request, initial=initial
            ),
        },
    )


@login_required
@permiso_modulo_required("RRHH", "ver")
def dia_no_laborable_detail(request, pk):
    dia = get_object_or_404(
        DiaNoLaborable.objects.select_related("empresa").prefetch_related(
            "trabajadores__empresa", "trabajadores__area", "trabajadores__puesto"
        ),
        pk=pk,
    )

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
    if dia.alcance == DiaNoLaborable.Alcance.TRABAJADORES:
        asistencias_afectadas = asistencias_afectadas.filter(
            trabajador__in=dia.trabajadores.all()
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
            "trabajadores_seleccionados": _trabajadores_seleccionados_dia(
                request, dia=dia
            ),
        },
    )


def _trabajadores_seleccionados_dia(request, dia=None, initial=None):
    if request.method == "POST":
        ids = request.POST.getlist("trabajadores")
    elif dia and dia.pk:
        ids = dia.trabajadores.values_list("pk", flat=True)
    else:
        ids = (initial or {}).get("trabajadores", [])
    return list(
        Trabajador.objects.filter(pk__in=ids)
        .select_related("empresa", "area", "puesto")
        .order_by("nombre", "apellido_paterno", "apellido_materno")
    )


@login_required
@permiso_modulo_required("RRHH", "editar")
@require_POST
@csrf_protect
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
        "PERMISO_SIN_GOCE": "Permiso autorizado sin goce: informar a nómina. No es falta injustificada.",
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
        "PERMISO_SIN_GOCE": azul_suave,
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
        ("Permisos sin goce", asistencias.filter(estado="PERMISO_SIN_GOCE").count()),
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
