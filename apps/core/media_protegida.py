"""Acceso autenticado a archivos privados que siguen referenciados por SiPREs."""

import mimetypes
from pathlib import PurePosixPath

from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.http import FileResponse, Http404
from django.views.decorators.http import require_GET

from apps.sistema.services.permisos_service import usuario_tiene_permiso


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
    if not nombre or ruta.is_absolute() or ".." in ruta.parts or "\\" in str(nombre):
        return False
    return any(str(nombre).startswith(prefijo) for prefijo in PREFIJOS_PERMITIDOS[modulo])


def abrir_archivo_referenciado(modulo, nombre):
    """Abre un archivo solo si un campo expresamente permitido aún lo referencia."""
    if modulo not in CAMPOS_PERMITIDOS or not _nombre_seguro(modulo, nombre):
        return None

    for etiqueta_modelo, campo_nombre in CAMPOS_PERMITIDOS[modulo]:
        modelo = apps.get_model(etiqueta_modelo)
        if not modelo.objects.filter(**{campo_nombre: nombre}).exists():
            continue
        campo = modelo._meta.get_field(campo_nombre)
        try:
            return campo.storage.open(nombre, "rb")
        except (FileNotFoundError, OSError, SuspiciousFileOperation):
            return None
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
    if not usuario_tiene_permiso(request.user, modulo, "ver"):
        raise PermissionDenied

    archivo = abrir_archivo_referenciado(modulo, nombre)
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
    return respuesta
