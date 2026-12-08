"""INC 5A: registro de conciliación física, sin alterar inventario."""
from decimal import Decimal, InvalidOperation
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum, F, Value, DecimalField, OuterRef, Subquery, Exists, Prefetch
from django.db.models.functions import Coalesce
from apps.almacen.models import PaqueteAlmacen
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from ..models import EnvioOrdenCompra, PartidaEnvioOrdenCompra, PartidaRecepcionCompra, RecepcionCompra, HistorialAdquisicionCompra


ESTADOS_ENVIO_RECEPCION = (
    EnvioOrdenCompra.Estado.ENVIADO,
    EnvioOrdenCompra.Estado.ENTREGA_REPORTADA,
    EnvioOrdenCompra.Estado.INCIDENCIA,
)


def partidas_envio_pendientes():
    """Saldo físico real; no confundir entrega del transportista con recepción."""
    acumulado = (PartidaRecepcionCompra.objects.filter(partida_envio_id=OuterRef("pk"))
                 .order_by().values("partida_envio_id").annotate(total=Sum("cantidad_recibida"))
                 .values("total"))
    return (PartidaEnvioOrdenCompra.objects.annotate(
        recibido=Coalesce(Subquery(acumulado), Value(Decimal("0")),
                          output_field=DecimalField(max_digits=16, decimal_places=2)),
    ).annotate(pendiente=F("cantidad_enviada") - F("recibido"))
        .filter(pendiente__gt=0).select_related("partida_orden").order_by("pk"))


def envios_aplicables(orden_id=None):
    """Solo envíos en tránsito/reportados/con incidencia y con saldo físico."""
    pendientes = partidas_envio_pendientes()
    consulta = (EnvioOrdenCompra.objects.filter(estado__in=ESTADOS_ENVIO_RECEPCION)
                .exclude(orden__estado="CANCELADA")
                .filter(Exists(pendientes.filter(envio_id=OuterRef("pk"))))
                .select_related("orden")
                .prefetch_related(Prefetch("partidas", queryset=pendientes, to_attr="partidas_pendientes"))
                .order_by("-pk"))
    if orden_id is not None:
        consulta = consulta.filter(orden_id=orden_id)
    return consulta


def _cantidad(valor):
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Indica una cantidad válida.")
    if not numero.is_finite() or numero < 0 or numero >= Decimal("10000000000"):
        raise ValidationError("La cantidad debe ser finita, no negativa y estar dentro del rango permitido.")
    try:
        if numero != numero.quantize(Decimal("0.01")):
            raise ValidationError("La cantidad no puede contener más de dos decimales.")
    except InvalidOperation:
        raise ValidationError("Indica una cantidad válida.")
    return numero


@transaction.atomic
def registrar_recepcion_compra(*, envio_id, paquete_id, partidas, usuario, observaciones=""):
    """partidas: {partida_envio_id: (recibida, aceptada, rechazada)}.

    Una recepción física se vincula una sola vez. No crea contenido ni stock.
    """
    if not usuario_tiene_permiso(usuario, "ALMACEN", "preparar_material"):
        raise PermissionDenied
    envio = EnvioOrdenCompra.objects.select_for_update().select_related("orden").get(pk=envio_id)
    paquete = PaqueteAlmacen.objects.select_for_update().get(pk=paquete_id)
    if envio.estado == EnvioOrdenCompra.Estado.CANCELADO or envio.orden.estado == envio.orden.Estado.CANCELADA:
        raise ValidationError("No se permite recibir un envío cancelado.")
    if envio.estado not in ESTADOS_ENVIO_RECEPCION:
        raise ValidationError("Compras debe confirmar el despacho del envío antes de vincularlo.")
    if not (paquete.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO
            or (paquete.orden_compra_esperada_id and paquete.clasificacion in {
                PaqueteAlmacen.Clasificacion.SERVICIO, PaqueteAlmacen.Clasificacion.MIXTO,
            })):
        raise ValidationError("El paquete debe corresponder a reabastecimiento o a material de una orden esperada de Compras.")
    if paquete.estado in {PaqueteAlmacen.Estado.CANCELADO, PaqueteAlmacen.Estado.INGRESADO_INVENTARIO, PaqueteAlmacen.Estado.ENTREGADO}:
        raise ValidationError("El paquete ya no admite vinculación de compra.")
    if paquete.orden_compra_esperada_id and paquete.orden_compra_esperada_id != envio.orden_id:
        raise ValidationError("El envío no corresponde al pedido esperado seleccionado al registrar la llegada.")
    if RecepcionCompra.objects.filter(paquete=paquete).exists():
        raise ValidationError("Este paquete ya está vinculado a una recepción de compra.")
    if not isinstance(partidas, dict) or not partidas:
        raise ValidationError("Debes indicar al menos una partida recibida.")
    envio_partidas = {x.pk: x for x in PartidaEnvioOrdenCompra.objects.select_for_update().filter(envio=envio).order_by("pk")}
    if not set(partidas).issubset(envio_partidas):
        raise ValidationError("La recepción contiene partidas ajenas al envío.")
    cantidades = []
    for pk, valores in partidas.items():
        try:
            recibida, aceptada, rechazada = (_cantidad(x) for x in valores)
        except (ValueError, TypeError):
            raise ValidationError("Cada partida requiere tres cantidades.")
        if recibida == 0 or aceptada + rechazada != recibida:
            raise ValidationError("Cantidades de recepción inconsistentes: todas las piezas recibidas deben quedar aceptadas o rechazadas.")
        partida = envio_partidas[pk]
        acumulada = PartidaRecepcionCompra.objects.filter(partida_envio=partida).aggregate(total=Sum("cantidad_recibida"))["total"] or Decimal("0")
        if acumulada + recibida > partida.cantidad_enviada:
            raise ValidationError("Las recepciones físicas acumuladas superan la cantidad enviada.")
        cantidades.append((partida, recibida, aceptada, rechazada))
    recepcion = RecepcionCompra.objects.create(envio=envio, paquete=paquete, registrada_por=usuario, observaciones=(observaciones or "").strip())
    for partida, recibida, aceptada, rechazada in cantidades:
        PartidaRecepcionCompra.objects.create(recepcion=recepcion, partida_envio=partida, cantidad_recibida=recibida, cantidad_aceptada=aceptada, cantidad_rechazada=rechazada)
    HistorialAdquisicionCompra.objects.create(orden=envio.orden, accion="RECEPCION_FISICA_VINCULADA", descripcion=f"Almacén vinculó paquete {paquete.folio} con envío {envio.pk}; sin modificar inventario.", actor=usuario, metadatos={"recepcion_id": recepcion.pk, "paquete_id": paquete.pk, "envio_id": envio.pk})
    return recepcion
