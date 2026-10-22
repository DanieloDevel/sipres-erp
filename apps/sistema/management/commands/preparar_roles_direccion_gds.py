import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.sistema.models import ModuloSistema, PermisoRolModulo, RolSistema


DEFINICIONES = {
    "GERENCIA_GENERAL": {
        "clave": "DIRECCION_GERENCIA_GENERAL",
        "nombre": "Dirección — Gerencia General",
        "jerarquia": RolSistema.Jerarquia.JEFE_AREA,
        "permisos": {
            "MI_ESPACIO": ("ver",), "DIRECCION": ("ver", "crear", "editar", "autorizar"),
            "VENTAS": ("ver",), "PROYECTOS": ("ver",), "ALMACEN": ("ver",),
            "CENTRO_REPORTES": ("ver",),
        },
    },
    "REPRESENTANTE_LEGAL": {
        "clave": "DIRECCION_REPRESENTANTE_LEGAL",
        "nombre": "Dirección — Representante Legal",
        "jerarquia": RolSistema.Jerarquia.OPERATIVO_AREA,
        "permisos": {
            "MI_ESPACIO": ("ver",), "DIRECCION": ("ver",), "VENTAS": ("ver",),
            "PROYECTOS": ("ver",), "ALMACEN": ("ver",),
            "CENTRO_REPORTES": ("ver",), "FINANZAS": ("ver",),
        },
    },
}


class Command(BaseCommand):
    help = "Valida o prepara los dos roles directivos de GDS sin crear usuarios."

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--validar", action="store_true")
        grupo.add_argument("--dry-run", action="store_true")
        grupo.add_argument("--aplicar", action="store_true")

    def handle(self, *args, **options):
        nombre_db = str(settings.DATABASES["default"]["NAME"])
        es_test = (
            "settings_test" in (getattr(settings, "SETTINGS_MODULE", "") or "")
            or "settings_test" in os.environ.get("DJANGO_SETTINGS_MODULE", "")
            or nombre_db == ":memory:"
        )
        if options["aplicar"] and not (es_test or nombre_db == "sipres_gds_limpio"):
            raise CommandError("La aplicación solo se permite en sipres_gds_limpio o una base temporal de pruebas.")

        faltantes = set()
        for definicion in DEFINICIONES.values():
            faltantes.update(definicion["permisos"])
        disponibles = set(ModuloSistema.objects.filter(clave__in=faltantes).values_list("clave", flat=True))
        no_disponibles = sorted(faltantes - disponibles)
        if no_disponibles:
            self.stdout.write(self.style.WARNING(
                "Módulos no instalados; no se concederán facultades ficticias: " + ", ".join(no_disponibles)
            ))
        for definicion in DEFINICIONES.values():
            existente = RolSistema.objects.filter(clave=definicion["clave"]).first()
            if existente and (
                existente.area != RolSistema.AreaSistema.DIRECCION
                or existente.jerarquia != definicion["jerarquia"]
            ):
                raise CommandError(
                    f'La clave {definicion["clave"]} ya identifica otro tipo de rol; '
                    "se requiere revisión manual."
                )
        if options["validar"] or options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("Definición válida: 2 roles; no se realizaron escrituras."))
            return

        with transaction.atomic():
            for definicion in DEFINICIONES.values():
                rol, _ = RolSistema.objects.update_or_create(
                    clave=definicion["clave"],
                    defaults={"nombre": definicion["nombre"], "activo": True,
                              "area": RolSistema.AreaSistema.DIRECCION,
                              "jerarquia": definicion["jerarquia"],
                              "descripcion": "Perfil directivo GDS administrado de forma controlada."},
                )
                # La definición es autoritativa: elimina facultades residuales
                # de una configuración anterior antes de conceder las previstas.
                PermisoRolModulo.objects.filter(rol=rol).update(
                    puede_ver=False, puede_crear=False, puede_editar=False,
                    puede_eliminar=False, puede_autorizar=False,
                    puede_enviar=False, puede_registrar_entrada_manual=False,
                    puede_ver_logs_operativos=False,
                    puede_preparar_material=False, puede_entregar_material=False,
                    puede_conciliar_devolucion=False, puede_ajustar_inventario=False,
                    puede_trasladar_inventario=False, puede_resolver_incidencias=False,
                    puede_administrar_catalogos=False,
                )
                for clave, acciones in definicion["permisos"].items():
                    modulo = ModuloSistema.objects.filter(clave=clave).first()
                    if not modulo:
                        continue
                    valores = {f"puede_{accion}": True for accion in acciones}
                    PermisoRolModulo.objects.update_or_create(
                        rol=rol, modulo=modulo,
                        defaults={
                            "puede_ver": False, "puede_crear": False, "puede_editar": False,
                            "puede_eliminar": False, "puede_autorizar": False,
                            "puede_enviar": False, "puede_registrar_entrada_manual": False,
                            "puede_ver_logs_operativos": False, **valores,
                            "puede_preparar_material": False,
                            "puede_entregar_material": False,
                            "puede_conciliar_devolucion": False,
                            "puede_ajustar_inventario": False,
                            "puede_trasladar_inventario": False,
                            "puede_resolver_incidencias": False,
                            "puede_administrar_catalogos": False,
                        },
                    )
        self.stdout.write(self.style.SUCCESS("Roles directivos preparados; no se crearon usuarios."))
