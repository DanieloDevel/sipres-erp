"""Concede o revoca solo el permiso individual de distribucion de Site Surveys.

Por defecto es lectura; las escrituras requieren usuario, base y frase exactas.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.sistema.services.permisos_service import usuario_tiene_permiso


class Command(BaseCommand):
    help = "Consulta, concede o revoca el permiso individual de gestion de Site Surveys."

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--listar", action="store_true")
        grupo.add_argument("--usuario-id", type=int)
        parser.add_argument("--accion", choices=("consultar", "conceder", "revocar"), default="consultar")
        parser.add_argument("--base-confirmada", default="")
        parser.add_argument("--confirmar", default="")

    def handle(self, *args, **options):
        try:
            permiso = Permission.objects.get(
                content_type__app_label="ventas",
                content_type__model="sitesurveyentrada",
                codename="gestionar_site_surveys",
            )
        except Permission.DoesNotExist as exc:
            raise CommandError("Falta registrar el permiso. Revisa la migracion ventas.0037.") from exc

        usuarios = get_user_model().objects.all()
        if options["listar"]:
            if options["accion"] != "consultar":
                raise CommandError("--listar es exclusivamente de consulta.")
            for usuario in usuarios.filter(is_active=True).order_by("pk"):
                if not usuario_tiene_permiso(usuario, "VENTAS", "ver"):
                    continue
                actual = usuario.user_permissions.filter(pk=permiso.pk).exists()
                self.stdout.write(
                    f"ID={usuario.pk} | nombre={usuario.get_full_name().strip()} | "
                    f"usuario={usuario.get_username()} | permiso={'SI' if actual else 'NO'}"
                )
            return

        usuario = usuarios.filter(pk=options["usuario_id"]).first()
        if not usuario:
            raise CommandError("Usuario inexistente.")
        actual = usuario.user_permissions.filter(pk=permiso.pk).exists()
        base = str(connection.settings_dict.get("NAME") or "")
        self.stdout.write(
            f"Usuario ID={usuario.pk} ({usuario.get_username()}) | "
            f"base={base} | permiso={'SI' if actual else 'NO'}"
        )
        accion = options["accion"]
        if accion == "consultar":
            return

        if not usuario.is_active or not usuario_tiene_permiso(usuario, "VENTAS", "ver"):
            raise CommandError("El usuario debe estar activo y autorizado para VENTAS/ver.")
        if accion == "conceder" and not usuario_tiene_permiso(usuario, "VENTAS", "crear"):
            raise CommandError("Para importar tambien necesita VENTAS/crear.")
        if not base or options["base_confirmada"] != base:
            raise CommandError("Nombre de base no confirmado; usar --base-confirmada con la base indicada.")
        frase = "OTORGAR_GESTION_SITE_SURVEYS" if accion == "conceder" else "REVOCAR_GESTION_SITE_SURVEYS"
        if options["confirmar"] != frase:
            raise CommandError(f"Confirmacion insuficiente: --confirmar={frase}.")

        with transaction.atomic():
            if accion == "conceder":
                usuario.user_permissions.add(permiso)
            else:
                usuario.user_permissions.remove(permiso)
        self.stdout.write(self.style.SUCCESS(f"Permiso {accion} completado para usuario ID={usuario.pk}."))
