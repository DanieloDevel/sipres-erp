"""Preaviso explícito para una orden ya confirmada antes de esta mejora.

Usar --folio para limitar la operación a una orden, en el sandbox autorizado.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.compras.models import ConfirmacionProveedorCompra, OrdenCompra
from apps.compras.services.adquisiciones import avisar_pedido_confirmado_almacen


class Command(BaseCommand):
    help = "Emite idempotentemente la prealerta de Almacén para una orden confirmada, sin crear paquetes ni inventario."

    def add_arguments(self, parser):
        parser.add_argument("--folio", required=True, help="Folio exacto de la orden confirmada")
        parser.add_argument("--dry-run", action="store_true", help="Comprobar sin escribir nada")

    @transaction.atomic
    def handle(self, *args, **options):
        folio = options["folio"].strip()
        try:
            orden = OrdenCompra.objects.select_for_update().select_related("proveedor").get(folio=folio)
            confirmacion = ConfirmacionProveedorCompra.objects.get(orden=orden, pedido_confirmado=True)
        except (OrdenCompra.DoesNotExist, ConfirmacionProveedorCompra.DoesNotExist) as exc:
            raise CommandError("No existe una orden con ese folio y pedido confirmado.") from exc
        if orden.estado == OrdenCompra.Estado.CANCELADA:
            raise CommandError("La orden está cancelada.")
        if options["dry_run"]:
            self.stdout.write(f"VÁLIDO: {orden.folio} · {orden.proveedor.nombre}. Sin cambios.")
            return
        _, creada = avisar_pedido_confirmado_almacen(orden=orden, confirmacion=confirmacion)
        self.stdout.write(self.style.SUCCESS(
            f"Prealerta {'creada' if creada else 'ya existente/actualizada'}: {orden.folio}."
        ))
