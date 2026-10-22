from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.recursos_humanos.services.cuentas_trabajador_service import generar_password_temporal
from apps.sistema.models import EntregaCredencialInicial
from apps.sistema.services.credenciales_iniciales import directorio_fichas_privado, generar_ficha_pdf, nuevo_folio


class Command(BaseCommand):
    help = "Confirma o anula administrativamente una ficha; nunca maneja su contraseña."

    def add_arguments(self, parser):
        parser.add_argument("folio")
        parser.add_argument("--actor", required=True)
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--confirmar-entrega", action="store_true")
        modo.add_argument("--anular", action="store_true")
        modo.add_argument("--restablecer", action="store_true")
        parser.add_argument("--motivo")
        parser.add_argument("--directorio-fichas")
        parser.add_argument("--acceso-url")
        parser.add_argument("--eliminar-archivo", action="store_true")

    def handle(self, *args, **opts):
        db = str(settings.DATABASES["default"]["NAME"])
        es_test = db == ":memory:" or "settings_test" in (getattr(settings, "SETTINGS_MODULE", "") or "")
        if not (es_test or db == "sipres_gds_limpio"):
            raise CommandError("Esta operación está prohibida fuera de sipres_gds_limpio o pruebas.")
        User = get_user_model()
        actor = User.objects.filter(username=opts["actor"], is_active=True, is_superuser=True).first()
        if not actor:
            raise CommandError("El actor técnico no está autorizado.")
        archivo_resuelto = None
        with transaction.atomic():
            entrega = EntregaCredencialInicial.objects.select_for_update().filter(folio=opts["folio"]).first()
            if not entrega or entrega.estado != EntregaCredencialInicial.Estado.PENDIENTE:
                raise CommandError("La ficha no existe o ya fue resuelta.")
            if opts["confirmar_entrega"]:
                entrega.estado = EntregaCredencialInicial.Estado.ENTREGADA
                entrega.entregada_por = actor
                entrega.entregada_en = timezone.now()
                campos = ["estado", "entregada_por", "entregada_en"]
            elif opts["anular"]:
                motivo = (opts.get("motivo") or "").strip()
                if not motivo:
                    raise CommandError("La anulación requiere un motivo.")
                entrega.estado = EntregaCredencialInicial.Estado.ANULADA
                entrega.anulada_por = actor
                entrega.anulada_en = timezone.now()
                entrega.motivo_anulacion = motivo[:300]
                entrega.usuario.set_unusable_password()
                entrega.usuario.is_active = False
                entrega.usuario.save(update_fields=["password", "is_active"])
                campos = ["estado", "anulada_por", "anulada_en", "motivo_anulacion"]
                entrega.save(update_fields=campos)
            else:
                motivo = (opts.get("motivo") or "").strip()
                if not motivo:
                    raise CommandError("El restablecimiento requiere un motivo.")
                directorio = directorio_fichas_privado(opts.get("directorio_fichas"))
                acceso_url = opts.get("acceso_url") or getattr(settings, "SIPRES_OFFICIAL_ACCESS_URL", "")
                password = generar_password_temporal()
                folio = nuevo_folio()
                nueva_ruta = directorio / f"{folio}.pdf"
                generar_ficha_pdf(
                    trabajador=entrega.trabajador, username=entrega.usuario.username,
                    password_temporal=password, folio=folio,
                    acceso_url=acceso_url, destino=nueva_ruta,
                )
                entrega.estado = EntregaCredencialInicial.Estado.ANULADA
                entrega.anulada_por = actor
                entrega.anulada_en = timezone.now()
                entrega.motivo_anulacion = motivo[:300]
                entrega.save(update_fields=["estado", "anulada_por", "anulada_en", "motivo_anulacion"])
                entrega.usuario.set_password(password)
                entrega.usuario.is_active = True
                entrega.usuario.perfil_sistema.debe_cambiar_password = True
                entrega.usuario.save(update_fields=["password", "is_active"])
                entrega.usuario.perfil_sistema.save(update_fields=["debe_cambiar_password", "actualizado_en"])
                EntregaCredencialInicial.objects.create(
                    usuario=entrega.usuario, trabajador=entrega.trabajador,
                    folio=folio, ficha_nombre=nueva_ruta.name, creada_por=actor,
                )
                self.stdout.write(self.style.SUCCESS("La contraseña anterior quedó invalidada y se creó una nueva ficha pendiente."))
                return
            entrega.save(update_fields=campos)
            if opts.get("eliminar_archivo"):
                if not opts.get("directorio_fichas"):
                    raise CommandError("Para eliminar la ficha indica --directorio-fichas.")
                directorio = directorio_fichas_privado(opts["directorio_fichas"])
                nombre = Path(entrega.ficha_nombre)
                if nombre.name != entrega.ficha_nombre:
                    raise CommandError("El nombre almacenado de la ficha no es seguro.")
                archivo_resuelto = directorio / nombre.name
        if archivo_resuelto:
            archivo_resuelto.unlink(missing_ok=True)
        self.stdout.write(self.style.SUCCESS("Estado administrativo actualizado sin registrar secretos."))
