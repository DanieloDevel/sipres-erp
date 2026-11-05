"""Depuración cerrada de la copia institucional destinada a Nephos."""
import os

from django.apps import apps
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.recursos_humanos.models import Trabajador
from apps.sistema.models import EventoOperativo


CONFIRMACION = "DEPURAR_COPIA_INSTITUCIONAL_NEPHOS"
MAESTROS_PERMITIDOS = {
    "direccion.empresa",
    "almacen.almacenfisico", "almacen.categoriaalmacen",
    "almacen.unidadmedidaalmacen", "almacen.ubicacionalmacen",
    "almacen.productoalmacen",
    "sistema.modulosistema", "sistema.rolsistema",
    "sistema.permisorolmodulo", "sistema.perfilusuariosistema",
    "sistema.permisousuariomodulo",
}
RH_PERMITIDOS = {
    "recursos_humanos.area", "recursos_humanos.puesto",
    "recursos_humanos.horariolaboral", "recursos_humanos.detallehorariolaboral",
    "recursos_humanos.trabajador", "recursos_humanos.personalexterno",
    "recursos_humanos.personaoperativa", "recursos_humanos.asistenciadiaria",
    "recursos_humanos.plantilladocumento", "recursos_humanos.documentotrabajador",
    "recursos_humanos.contratotrabajador", "recursos_humanos.resguardotrabajador",
    "recursos_humanos.resguardocolectivo",
}


def _base_segura(escritura):
    if connection.vendor != "mysql":
        raise CommandError("La depuración exige MariaDB.")
    if not escritura:
        return
    nombre = str(connection.settings_dict.get("NAME"))
    host = str(connection.settings_dict.get("HOST"))
    efimera = (
        os.environ.get("SIPRES_ALLOW_EPHEMERAL_MIGRATION_TEST") == "YES"
        and nombre.startswith("sipres_release_audit")
        and host.startswith("/tmp/sipres-nephos-audit-")
        and host.endswith("/maria.sock")
    )
    servidor = (
        os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings_docker_servidor"
        and nombre == "sipres_docker_curado" and host == "db_limpio"
    )
    if not (efimera or servidor):
        raise CommandError("El destino no es la copia cerrada de preparación autorizada.")


def _operativos_con_datos():
    conflictos = []
    for modelo in apps.get_models():
        etiqueta = modelo._meta.label_lower
        app = modelo._meta.app_label
        if app in {"auth", "contenttypes", "admin", "sessions"}:
            continue
        if etiqueta in MAESTROS_PERMITIDOS or etiqueta in RH_PERMITIDOS:
            continue
        if etiqueta == "sistema.eventooperativo":
            continue
        if app == "reglamento":
            # Es contenido normativo, no una operación del piloto.
            continue
        cantidad = modelo._base_manager.count()
        if cantidad:
            conflictos.append((etiqueta, cantidad))
    return conflictos


class Command(BaseCommand):
    help = "Elimina sesiones/evidencia operativa previa y bloquea si quedan operaciones históricas."

    def add_arguments(self, parser):
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--validar", action="store_true")
        modo.add_argument("--aplicar", action="store_true")
        parser.add_argument("--confirmar", default="")

    @transaction.atomic
    def handle(self, *args, **opciones):
        aplicar = opciones["aplicar"]
        _base_segura(aplicar)
        if aplicar and opciones["confirmar"] != CONFIRMACION:
            raise CommandError(f"Confirma literalmente: {CONFIRMACION}")

        hilarios = list(
            Trabajador.objects.filter(nombre__iexact="Hilario").values_list("pk", flat=True)
        )
        if hilarios:
            raise CommandError(
                "Se localizó un trabajador llamado Hilario. Su eliminación exige revisar "
                "sus relaciones exactas; no se borrará en cascada automáticamente."
            )
        conflictos = _operativos_con_datos()
        if conflictos:
            detalle = ", ".join(f"{x}={n}" for x, n in conflictos[:25])
            raise CommandError(f"Persisten registros operativos no autorizados: {detalle}")

        sesiones = Session.objects.count()
        eventos = EventoOperativo.objects.count()
        if aplicar:
            Session.objects.all().delete()
            EventoOperativo.objects.all().delete()
        self.stdout.write(
            f"Trabajador Hilario=0; operaciones no autorizadas=0; "
            f"sesiones a retirar={sesiones}; eventos previos a retirar={eventos}."
        )
        self.stdout.write(self.style.SUCCESS(
            "Depuración aplicada." if aplicar else "Validación de depuración satisfactoria."
        ))
