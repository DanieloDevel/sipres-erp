"""Selección fiscal independiente, sin promover claves a Ventas."""
import re
from django.db.models import Q
from django.utils import timezone
from apps.ventas.models import CatalogoClaveSAT, ClaveSAT


from ..models import LoteCatalogoSAT
from .respaldo_catalogos_sat import registros_elegibles


def catalogo_vigente(*, vinculado=False):
    hoy = timezone.localdate()
    registros = registros_elegibles(LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV, hoy)
    if registros is not None:
        return registros
    # Compatibilidad preliminar sin lote; la procedencia queda pendiente.
    catalogo = CatalogoClaveSAT.objects.all() if vinculado else CatalogoClaveSAT.objects.filter(activo=True)
    return catalogo.filter(
        Q(fecha_inicio_vigencia__isnull=True) | Q(fecha_inicio_vigencia__lte=hoy),
        Q(fecha_fin_vigencia__isnull=True) | Q(fecha_fin_vigencia__gte=hoy),
    )


def clave_vigente(codigo):
    codigo = str(codigo or "")
    if not re.fullmatch(r"[0-9]{8}", codigo):
        return None
    return catalogo_vigente().filter(clave=codigo).first()


def referencia_independiente(*, codigo=None, pk=None):
    # Se llama exclusivamente desde el servicio transaccional de guardado.
    if pk is not None and codigo is not None:
        return None
    if pk is not None:
        valor = str(pk)
        if not re.fullmatch(r"[0-9]{1,19}", valor):
            return None
        previa = ClaveSAT.objects.filter(pk=pk).first()
        codigo = previa.clave if previa else None
    catalogada = clave_vigente(codigo)
    if catalogada is None:
        return None
    referencia, _ = ClaveSAT.objects.get_or_create(
        clave=catalogada.clave,
        defaults={"descripcion": catalogada.descripcion, "activo": False},
    )
    return referencia
