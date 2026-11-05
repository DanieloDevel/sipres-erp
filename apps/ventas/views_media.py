import mimetypes

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.views.decorators.http import require_GET

from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.ventas.services.media_cotizaciones import abrir_imagen_referenciada


PERMISOS_LECTURA_IMAGENES = (
    ("VENTAS", "ver"),
    ("PROYECTOS", "ver"),
    ("DIRECCION", "ver"),
    ("ALMACEN", "ver"),
    ("COMPRAS", "ver"),
)
TIPOS_IMAGEN_PERMITIDOS = {
    "image/gif",
    "image/jpeg",
    "image/png",
    "image/webp",
}


def _puede_ver_imagen(user):
    return any(
        usuario_tiene_permiso(user, modulo, accion)
        for modulo, accion in PERMISOS_LECTURA_IMAGENES
    )


@login_required
@require_GET
def imagen_cotizacion_protegida(request, coleccion, nombre):
    """Sirve solo imágenes comerciales referenciadas, nunca todo MEDIA_ROOT."""
    if not _puede_ver_imagen(request.user):
        raise PermissionDenied

    archivo = abrir_imagen_referenciada(coleccion=coleccion, nombre=nombre)
    if archivo is None:
        raise Http404("La imagen no existe o ya no está vinculada.")

    content_type = mimetypes.guess_type(nombre)[0]
    if content_type not in TIPOS_IMAGEN_PERMITIDOS:
        archivo.close()
        raise Http404("El tipo de archivo no está permitido.")

    respuesta = FileResponse(archivo, content_type=content_type)
    respuesta["Cache-Control"] = "private, max-age=3600"
    respuesta["Content-Disposition"] = 'inline; filename="imagen-cotizacion"'
    respuesta["X-Content-Type-Options"] = "nosniff"
    return respuesta
