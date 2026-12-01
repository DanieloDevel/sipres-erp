"""Entrega privada de evidencias de salida, sin exponer MEDIA_ROOT en Nginx.

El acceso utiliza exactamente el permiso de lectura que protege
Almacén -> Preparación del servicio.
"""
from pathlib import PurePosixPath

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from apps.sistema.decorators import permiso_modulo_required
from .models import EvidenciaEntregaAlmacen

MIME_PERMITIDOS = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


@login_required
@permiso_modulo_required("ALMACEN", "ver")
@require_GET
def ver_evidencia_entrega(request, evidencia_id):
    """Descargar/visualizar una evidencia vinculada a un vale real.

    Nunca se acepta una ruta de archivos desde el navegador: solamente
    el ID de una evidencia existente autorizada para el módulo.
    """
    evidencia = get_object_or_404(EvidenciaEntregaAlmacen, pk=evidencia_id)
    nombre = evidencia.archivo.name
    if not nombre:
        raise Http404("La evidencia no tiene un archivo asociado")

    extension = PurePosixPath(nombre).suffix.lower()
    tipo = MIME_PERMITIDOS.get(extension)
    if not tipo:
        raise Http404("Formato de evidencia no permitido")

    try:
        # Django sí tiene montado media_lab como /app/media-curado.
        archivo = evidencia.archivo.storage.open(nombre, "rb")
    except (FileNotFoundError, OSError):
        raise Http404("El archivo de la evidencia no está disponible")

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
