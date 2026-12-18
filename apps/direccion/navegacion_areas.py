"""Navegación de Dirección: no modifica permisos, estados ni datos de negocio."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.licitaciones.services.permisos import exigir_permiso, exigir_direccion


def accesos(user):
    ver = usuario_tiene_permiso(user, "DIRECCION", "ver")
    autorizar = usuario_tiene_permiso(user, "DIRECCION", "autorizar")
    pagar = usuario_tiene_permiso(user, "DIRECCION", "registrar_pago")
    participacion = institucional = False
    if ver and autorizar:
        try:
            exigir_permiso(user, "autorizar", "DIRECCION")
            participacion = True
        except PermissionDenied:
            pass
        if participacion:
            try:
                exigir_direccion(user)
                institucional = True
            except PermissionDenied:
                pass
    return dict(ver=ver, autorizar=autorizar, pagos_compras=ver or pagar,
                lic_participacion=participacion, lic_institucional=institucional,
                cartas=ver and (usuario_tiene_permiso(user, "DIRECCION", "crear") or
                    usuario_tiene_permiso(user, "RRHH", "crear")))


def enlace(ruta, titulo, icono, descripcion, tab_id="", extra=""):
    return dict(ruta=ruta, titulo=titulo, icono=icono, descripcion=descripcion,
                url=reverse(ruta)+"?embed=1"+extra, tab_id=tab_id)


def catalogo(a):
    def l(r,t,i,d,tab="",extra=""):
        return enlace(r,t,i,d,tab,extra)
    servicios = []
    if a["ver"]:
        servicios += [
            l("direccion:programacion_servicios","Programación de servicios","calendar-check","Agenda de visitas, personal e inicio excepcional."),
            l("ventas:seguimiento_servicios","Seguimiento de servicios","signpost-split","Consulta del avance de los servicios.", "seguimiento-servicios"),
        ]
    if a["autorizar"]:
        # El acceso secundario no sustituye la opción dentro de Programación.
        if not a["ver"]:
            servicios.append(l("direccion:anticipos_operacion","Inicio excepcional de servicios","shield-exclamation","Decidir solicitudes de inicio sin anticipo completo."))
        servicios.append(l("direccion:autorizaciones_facturacion","Cierre técnico y autorización de facturación","clipboard-check","Decisiones de cierre técnico y liberación para facturación."))
    ventas = [l("direccion:autorizaciones_cotizaciones","Cotizaciones por autorizar","file-earmark-check","Revisión de propuestas comerciales.")] if a["autorizar"] else []
    compras = [
        l("direccion:validaciones_alcance_compras","Validación de materiales y cantidades","clipboard-check","Validar el alcance de las solicitudes de compra."),
        l("direccion:presentaciones_candidatos","Selección de proveedores (compras)","people","Comparar candidatos y decidir adjudicaciones."),
        l("direccion:autorizaciones_compras","Solicitudes de autorización de compra","cart-check","Autorizar o devolver solicitudes de compra."),
    ] if a["autorizar"] else []
    lic = []
    if a["lic_participacion"]:
        lic.append(l("direccion:autorizaciones_licitaciones","Participación en licitaciones","person-check","Decidir la participación institucional."))
    if a["lic_institucional"]:
        lic += [
            l("direccion:propuestas_economicas_licitaciones","Propuestas económicas","calculator","Revisar y preparar las propuestas económicas."),
            l("direccion:revisiones_finales_licitaciones","Revisión final","clipboard-check","Revisar las propuestas antes de su presentación."),
            l("direccion:rentabilidad_licitaciones","Conciliación y rentabilidad","graph-up","Consultar los resultados y la rentabilidad."),
        ]
    pagos = []
    if a["pagos_compras"]:
        pagos.append(l("direccion:solicitudes_pago_compras","Solicitudes de pago de compras","cart-check","Bandeja de órdenes de compra y desembolsos registrados."))
    if a["lic_institucional"]:
        pagos.append(l("direccion:adquisiciones_licitaciones","Solicitudes de pago de licitaciones","folder-check","Autorizaciones y transferencias externas de adquisiciones de licitación."))
    personal = []
    if a["ver"]:
        personal.append(l("direccion:asistencias_diarias","Asistencias","calendar-week","Consulta de registros y acceso a la importación según permisos."))
    if a["autorizar"]:
        personal.append(l("direccion:autorizaciones_vacaciones","Solicitudes de vacaciones","calendar2-check","Revisar y decidir solicitudes de vacaciones."))
    if a["ver"]:
        personal += [
            l("recursos_humanos:memorandums","Memorándums","megaphone","Consultar los memorándums del personal.","direccion-memorandums"),
            l("recursos_humanos:renuncias","Renuncias voluntarias","file-earmark-text","Consultar solicitudes de renuncia.","direccion-renuncias-voluntarias"),
        ]
        if a["cartas"]:
            personal.append(l("recursos_humanos:cartas_recomendacion","Cartas de recomendación","file-earmark-person","Gestionar cartas de recomendación.","direccion-cartas-recomendacion"))
        personal.append(l("direccion:salarios_contractuales","Salario mínimo general","cash-coin","Consultar los valores registrados y su vigencia."))
    return dict(servicios=servicios, ventas=ventas, compras=compras, licitaciones=lic, pagos=pagos, personal=personal)


# Stable WorkTab identifiers: preserve identifiers already used by SiPREs.
TAB_IDS = {
    "direccion:programacion_servicios": "direccion-programacion-servicios",
    "direccion:anticipos_operacion": "direccion-anticipos-operacion",
    "direccion:autorizaciones_facturacion": "direccion-autorizacion-postoperativa",
    "direccion:autorizaciones_cotizaciones": "direccion-autorizaciones-cotizaciones",
    "direccion:validaciones_alcance_compras": "direccion-validaciones-alcance-compras",
    "direccion:presentaciones_candidatos": "direccion-candidatos-compras",
    "direccion:autorizaciones_compras": "direccion-autorizaciones-compras",
    "direccion:autorizaciones_licitaciones": "direccion-autorizaciones-licitaciones",
    "direccion:propuestas_economicas_licitaciones": "direccion-propuestas-economicas",
    "direccion:revisiones_finales_licitaciones": "direccion-revisiones-finales",
    "direccion:rentabilidad_licitaciones": "direccion-rentabilidad-licitaciones",
    "direccion:solicitudes_pago_compras": "direccion-pagos-compras",
    "direccion:adquisiciones_licitaciones": "direccion-pagos-licitaciones",
    "direccion:asistencias_diarias": "direccion-asistencias-diarias",
    "direccion:autorizaciones_vacaciones": "direccion-autorizaciones-vacaciones",
    "direccion:salarios_contractuales": "direccion-salarios-contractuales",
}
MENU_LABELS = {
    "direccion:autorizaciones_facturacion": "Cierre técnico y facturación",
    "direccion:validaciones_alcance_compras": "Materiales y cantidades",
    "direccion:presentaciones_candidatos": "Selección de proveedores",
    "direccion:autorizaciones_compras": "Autorizaciones de compra",
    "direccion:autorizaciones_licitaciones": "Participación",
    "direccion:solicitudes_pago_compras": "Pagos de compras",
    "direccion:adquisiciones_licitaciones": "Pagos de licitaciones",
}


def grupos_sidebar(a):
    """Reuse the exact access catalogue; labels are compact for the RRHH menu."""
    if not a["ver"]:
        return []
    c = catalogo(a)

    def items(key):
        return [dict(i, tab_id=i["tab_id"] or TAB_IDS[i["ruta"]],
                     etiqueta=MENU_LABELS.get(i["ruta"], i["titulo"])) for i in c[key]]

    def seccion(key, label=""):
        return dict(titulo=label, items=items(key))

    grupos = [
        dict(id="direccion-servicios", titulo="Gestión de servicios", icono="calendar-check",
             secciones=[seccion("servicios")]),
        dict(id="direccion-comercial", titulo="Autorizaciones comerciales", icono="patch-check",
             secciones=[seccion(k, label) for k, label in (
                 ("ventas", "Ventas"), ("compras", "Compras"), ("licitaciones", "Licitaciones")) if c[k]]),
        dict(id="direccion-pagos", titulo="Pagos y transferencias", icono="bank",
             secciones=[seccion("pagos")]),
        dict(id="direccion-personal", titulo="Gestión del personal", icono="people",
             secciones=[seccion("personal")]),
    ]
    return [g for g in grupos if any(s["items"] for s in g["secciones"])]


def menu_direccion(user):
    return grupos_sidebar(accesos(user))


def render_area(request, area):
    """Compatibilidad de enlaces guardados: nunca muestra una pantalla intermedia."""
    a = accesos(request.user)
    c = catalogo(a)
    if area == "comercial":
        if not a["autorizar"]:
            raise PermissionDenied
        grupos = [k for k in ("ventas", "compras", "licitaciones") if c[k]]
        grupo = request.GET.get("grupo")
        enlaces = c[grupo if grupo in grupos else grupos[0]] if grupos else []
    else:
        enlaces = c[area]
    if not enlaces:
        raise PermissionDenied
    return redirect(enlaces[0]["url"])


@login_required
def servicios(request):
    return render_area(request, "servicios")


@login_required
def pagos(request):
    return render_area(request, "pagos")


@login_required
def personal(request):
    return render_area(request, "personal")


def inicio(request):
    if not accesos(request.user)["ver"]:
        raise PermissionDenied
    return redirect(reverse("direccion:dashboard_ejecutivo") + "?embed=1")
