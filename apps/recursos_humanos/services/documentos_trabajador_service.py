from django.db import transaction

from ..models import DocumentoTrabajador, Trabajador
from apps.recursos_humanos.services.alertas_documentos_service import (
    desactivar_alertas_documento,
)

@transaction.atomic
def guardar_documento_trabajador(*, documento, trabajador):
    """Guarda una versión y conserva como historial la versión activa anterior."""
    # Serializa reemplazos concurrentes incluso en motores sin índices únicos
    # condicionales (como MariaDB).
    Trabajador.objects.select_for_update().get(pk=trabajador.pk)
    documento.trabajador = trabajador
    documento.activo = True

    if documento.tipo_documento != DocumentoTrabajador.TipoDocumento.OTRO:
        documentos_anteriores = list(
            DocumentoTrabajador.objects.filter(
                trabajador=trabajador,
                tipo_documento=documento.tipo_documento,
                activo=True,
            )
            .exclude(pk=documento.pk)
            .values_list('id', flat=True)
        )

        DocumentoTrabajador.objects.filter(
            id__in=documentos_anteriores,
        ).update(
            activo=False,
        )

        for documento_id in documentos_anteriores:
            desactivar_alertas_documento(
                documento_id
            )

    documento.save()
    return documento
