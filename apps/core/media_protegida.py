"""Acceso autenticado a archivos privados que siguen referenciados por SiPREs."""

import mimetypes
from pathlib import PurePosixPath

from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.http import FileResponse, Http404
from django.views.decorators.http import require_GET

from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.almacen.services.acceso_submodulos import (
    usuario_es_consulta_transversal_almacen, ruta_almacen_permitida_para_consulta,
)
from apps.ventas.services.bandeja_cotizador import puede_ver_expediente_cotizador


# Lista cerrada: agregar un campo exige revisar primero quién puede consultarlo.
CAMPOS_PERMITIDOS = {
    "ALMACEN": (
        ("almacen.MovimientoInventarioAlmacen", "evidencia"),
        ("almacen.EvidenciaEntregaAlmacen", "archivo"),
        ("almacen.EvidenciaDevolucionAlmacen", "archivo"),
        ("almacen.BajaAlmacen", "formato_firmado"),
        ("almacen.CompraExternaServicio", "comprobante"),
        ("almacen.CompraExternaServicio", "evidencia_conciliacion"),
        ("almacen.EvidenciaPaqueteAlmacen", "archivo"),
        ("almacen.EvidenciaEntregaInternaAlmacen", "archivo"),
    ),
    "RRHH": (
        ("recursos_humanos.Trabajador", "foto"),
        ("recursos_humanos.IncapacidadTrabajador", "comprobante"),
        ("recursos_humanos.SolicitudVacaciones", "documento_generado"),
    ),
    "VENTAS": (
        ("ventas.ExpedienteServicio", "documento_requerimientos"),
    ),
}

PREFIJOS_PERMITIDOS = {
    "ALMACEN": ("almacen/",),
    "RRHH": ("recursos_humanos/", "rh/"),
    "VENTAS": ("ventas/",),
}


def _nombre_seguro(modulo, nombre):
    ruta = PurePosixPath(str(nombre or ""))
    if (not nombre or ruta.is_absolute() or str(ruta) != str(nombre)
            or ".." in ruta.parts or "\\" in str(nombre) or "\x00" in str(nombre)):
        return False
    return any(str(nombre).startswith(prefijo) for prefijo in PREFIJOS_PERMITIDOS[modulo])


# SEC-02: la política reproduce los permisos de las vistas de origen.
_RUTAS_ALMACEN = {
    ("almacen.MovimientoInventarioAlmacen", "evidencia"): "existencia_detail",
    ("almacen.EvidenciaEntregaAlmacen", "archivo"): "preparacion_servicio",
    ("almacen.EvidenciaDevolucionAlmacen", "archivo"): "registrar_devolucion",
    ("almacen.BajaAlmacen", "formato_firmado"): "baja_detalle",
    ("almacen.CompraExternaServicio", "comprobante"): "compra_externa_servicio",
    ("almacen.CompraExternaServicio", "evidencia_conciliacion"): "registrar_devolucion",
    ("almacen.EvidenciaPaqueteAlmacen", "archivo"): "paqueteria_detalle",
    ("almacen.EvidenciaEntregaInternaAlmacen", "archivo"): "entrega_interna_detalle",
}


def _permiso_base(usuario, modulo):
    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return False
    # El detalle de expediente comercial también es consultable desde
    # Proyectos y Dirección. No extender acceso a otros módulos de Ventas.
    if modulo == "VENTAS":
        return any(usuario_tiene_permiso(usuario, m, "ver")
                   for m in ("VENTAS", "PROYECTOS", "DIRECCION"))
    return usuario_tiene_permiso(usuario, modulo, "ver")


def _registro_autorizado(usuario, modulo, etiqueta, campo, registro):
    if not _permiso_base(usuario, modulo):
        return False
    if (etiqueta, campo) not in CAMPOS_PERMITIDOS.get(modulo, ()):
        return False
    if modulo == "VENTAS":
        return (usuario_tiene_permiso(usuario, "PROYECTOS", "ver")
                or usuario_tiene_permiso(usuario, "DIRECCION", "ver")
                or puede_ver_expediente_cotizador(usuario, registro))
    if modulo == "RRHH":
        # Las tres vistas originales autorizan RRHH/ver sobre todo el registro;
        # Mi Espacio usa sus propias rutas con comprobación de titularidad.
        return True
    if modulo != "ALMACEN":
        return False
    ruta = _RUTAS_ALMACEN.get((etiqueta, campo))
    if not ruta:
        return False
    if (usuario_es_consulta_transversal_almacen(usuario)
            and not ruta_almacen_permitida_para_consulta(ruta)):
        return False
    if etiqueta == "almacen.CompraExternaServicio":
        conciliar = usuario_tiene_permiso(usuario, "ALMACEN", "conciliar_devolucion")
        if campo == "evidencia_conciliacion":
            return conciliar
        return conciliar or (
            usuario_tiene_permiso(usuario, "ALMACEN", "preparar_material")
            and registro.preparacion.estado == "ENTREGADA"
        )
    if etiqueta == "almacen.EvidenciaDevolucionAlmacen":
        if usuario_tiene_permiso(usuario, "ALMACEN", "conciliar_devolucion"):
            return True
        # La vista de baja permite ver las fotografías de condición vinculadas
        # a su partida. No habilitar otras evidencias de la devolución.
        return bool(registro.tipo == "CONDICION" and registro.detalle_vale_id
                    and apps.get_model("almacen.BajaAlmacenDetalle").objects.filter(
                        cuarentena__detalle_devolucion__devolucion_id=registro.devolucion_id,
                        cuarentena__detalle_devolucion__detalle_vale_id=registro.detalle_vale_id,
                    ).exists())
    return True


def _referencias(modulo, nombre):
    for etiqueta, campo_nombre in CAMPOS_PERMITIDOS[modulo]:
        modelo = apps.get_model(etiqueta)
        campo = modelo._meta.get_field(campo_nombre)
        for registro in modelo.objects.filter(**{campo_nombre: nombre}).iterator():
            # MySQL/MariaDB pueden comparar nombres sin distinguir mayúsculas.
            # La ruta de almacenamiento debe coincidir literalmente.
            if getattr(registro, campo_nombre).name == nombre:
                yield etiqueta, campo_nombre, campo, registro


def abrir_archivo_referenciado(usuario, modulo, nombre):
    """No abrir almacenamiento hasta autorizar todas las referencias exactas."""
    if modulo not in CAMPOS_PERMITIDOS or not _nombre_seguro(modulo, nombre):
        return None
    if not _permiso_base(usuario, modulo):
        return None
    campo_autorizado = None
    for etiqueta, campo_nombre, campo, registro in _referencias(modulo, nombre):
        if not _registro_autorizado(usuario, modulo, etiqueta, campo_nombre, registro):
            return None
        if campo_autorizado is not None and campo.storage is not campo_autorizado.storage:
            return None
        campo_autorizado = campo
    if campo_autorizado is None:
        return None
    try:
        return campo_autorizado.storage.open(nombre, "rb")
    except (FileNotFoundError, OSError, SuspiciousFileOperation, ValueError):
        return None


def _modulo_desde_nombre(nombre):
    for modulo, prefijos in PREFIJOS_PERMITIDOS.items():
        if any(str(nombre).startswith(prefijo) for prefijo in prefijos):
            return modulo
    return None


@login_required
@require_GET
def servir_archivo_privado(request, nombre, modulo=None):
    modulo = modulo.upper() if modulo else _modulo_desde_nombre(nombre)
    if not modulo or modulo not in CAMPOS_PERMITIDOS:
        raise Http404
    if not _permiso_base(request.user, modulo):
        raise PermissionDenied

    archivo = abrir_archivo_referenciado(request.user, modulo, nombre)
    if archivo is None:
        raise Http404("El archivo no existe o dejó de estar vinculado.")

    content_type_inferido = mimetypes.guess_type(nombre)[0]
    tipos_inline = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
    inline = content_type_inferido in tipos_inline
    content_type = content_type_inferido if inline else "application/octet-stream"
    respuesta = FileResponse(
        archivo,
        content_type=content_type,
        as_attachment=not inline,
        filename=PurePosixPath(nombre).name,
    )
    respuesta["Cache-Control"] = "private, no-store"
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta
