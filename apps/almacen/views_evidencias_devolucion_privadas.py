"""Consulta privada de evidencias de devolución; /media/ permanece cerrado."""
from pathlib import PurePosixPath

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from apps.sistema.decorators import permiso_modulo_required
from apps.core.media_protegida import abrir_archivo_referenciado
from .models import EvidenciaDevolucionAlmacen

TIPOS_IMAGEN = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


@login_required
@permiso_modulo_required("ALMACEN", "conciliar_devolucion")
@require_GET
def ver_evidencia_devolucion(request, evidencia_id):
    """Sirve solo archivos vinculados a evidencias de devolución existentes.

    No recibe nombres ni rutas del usuario; requiere el mismo permiso que
    la pantalla de conciliación y no hace público MEDIA_ROOT.
    """
    evidencia = get_object_or_404(EvidenciaDevolucionAlmacen, pk=evidencia_id)
    nombre = evidencia.archivo.name
    if not nombre:
        raise Http404("Evidencia sin archivo")

    tipo = TIPOS_IMAGEN.get(PurePosixPath(nombre).suffix.lower())
    if tipo is None:
        raise Http404("Formato no permitido")

    archivo = abrir_archivo_referenciado(request.user, "ALMACEN", nombre)
    if archivo is None:
        raise Http404("Archivo no disponible")

    respuesta = FileResponse(
        archivo,
        as_attachment=False,
        filename=PurePosixPath(nombre).name,
        content_type=tipo,
    )
    respuesta["Cache-Control"] = "private, no-store"
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta
