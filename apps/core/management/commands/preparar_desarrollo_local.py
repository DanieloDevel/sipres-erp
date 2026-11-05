"""Datos mínimos, sintéticos e idempotentes para desarrollo local."""
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.almacen.models import (
    AlmacenFisico, CategoriaAlmacen, ProductoAlmacen, UbicacionAlmacen,
    UnidadMedidaAlmacen,
)
from apps.compras.models import Proveedor
from apps.direccion.models import Empresa
from apps.sistema.models import PerfilUsuarioSistema, RolSistema
from apps.ventas.models import Cliente, SerieFolioCotizacion


BASE_DESARROLLO = "sipres_desarrollo_local"
USUARIOS_FICTICIOS = {
    "ventas.dev": ("VENTAS", "OPERATIVO_AREA"),
    "compras.dev": ("COMPRAS", "JEFE_AREA"),
    "almacen.dev": ("ALMACENISTA", "JEFE_AREA"),
    "direccion.dev": ("DIRECCION", "JEFE_AREA"),
    "proyectos.dev": ("PROYECTOS", "JEFE_AREA"),
}


def _proteger_entorno():
    if (
        getattr(settings, "SIPRES_ENVIRONMENT_ID", "") != BASE_DESARROLLO
        or connection.settings_dict.get("NAME") != BASE_DESARROLLO
        or connection.settings_dict.get("HOST") != "db_desarrollo"
        or connection.vendor != "mysql"
    ):
        raise CommandError("Este inicializador solo permite sipres_desarrollo_local / db_desarrollo.")


class Command(BaseCommand):
    help = "Prepara usuarios y catálogos ficticios en la base local de desarrollo."

    @transaction.atomic
    def handle(self, *args, **options):
        _proteger_entorno()
        clave_admin = os.environ.get("SIPRES_DEV_ADMIN_PASSWORD", "")
        clave_usuarios = os.environ.get("SIPRES_DEV_USER_PASSWORD", "")
        if len(clave_admin) < 12 or len(clave_usuarios) < 12:
            raise CommandError("Las contraseñas locales deben tener al menos 12 caracteres.")

        Usuario = get_user_model()
        username_admin = os.environ.get("SIPRES_DEV_ADMIN_USERNAME", "admin.dev").strip()
        admin = Usuario.objects.filter(username=username_admin).first()
        if admin is None:
            admin = Usuario.objects.create_superuser(
                username=username_admin,
                email="admin.dev@example.com",
                password=clave_admin,
            )
        elif not admin.is_active or not admin.is_superuser:
            raise CommandError("El usuario administrador local existe con atributos incompatibles.")

        empresa, _ = Empresa.objects.get_or_create(
            nombre_comercial="Organización Desarrollo SiPREs",
            razon_social="Organización Desarrollo SiPREs",
            defaults={"domicilio_fiscal": "Domicilio sintético de desarrollo"},
        )

        for username, (area, jerarquia) in USUARIOS_FICTICIOS.items():
            rol = RolSistema.objects.filter(
                clave=RolSistema.clave_institucional(area, jerarquia), activo=True,
            ).first()
            if rol is None:
                raise CommandError(f"Falta el rol base requerido para {username}.")
            usuario = Usuario.objects.filter(username=username).first()
            creado = usuario is None
            if creado:
                usuario = Usuario.objects.create_user(
                    username=username,
                    email=f"{username}@example.com",
                    password=clave_usuarios,
                    is_active=True,
                )
            elif not usuario.email.endswith("@example.com"):
                raise CommandError(f"El usuario {username} no parece pertenecer al conjunto ficticio.")
            perfil, _ = PerfilUsuarioSistema.objects.get_or_create(
                usuario=usuario,
                defaults={"rol": rol, "empresa": empresa, "activo": True},
            )
            if creado and perfil.rol_id is None:
                perfil.rol = rol
                perfil.empresa = empresa
                perfil.activo = True
                perfil.save(update_fields=["rol", "empresa", "activo", "actualizado_en"])

        Cliente.objects.get_or_create(
            nombre_comercial="Cliente Desarrollo Local",
            defaults={
                "correo": "cliente.desarrollo@example.com",
                "observaciones": "Registro exclusivamente sintético.",
            },
        )
        categoria, _ = CategoriaAlmacen.objects.get_or_create(
            nombre="Material de desarrollo",
            defaults={"descripcion": "Categoría exclusivamente sintética."},
        )
        unidad, _ = UnidadMedidaAlmacen.objects.get_or_create(
            clave="DEV-PZA", defaults={"nombre": "Pieza de desarrollo"},
        )
        almacen, _ = AlmacenFisico.objects.get_or_create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Desarrollo Local",
            defaults={"descripcion": "Almacén sintético sin existencias iniciales."},
        )
        ubicacion, _ = UbicacionAlmacen.objects.get_or_create(
            almacen=almacen, nombre="Ubicación DEV-01",
            defaults={"codigo": "DEV-01", "tipo_ubicacion": UbicacionAlmacen.TipoUbicacion.OTRO},
        )
        ProductoAlmacen.objects.get_or_create(
            codigo="DEV-PRD-00001",
            defaults={
                "nombre": "Producto sintético de desarrollo",
                "descripcion": "Sin existencia inicial; usar para pruebas manuales.",
                "categoria": categoria, "unidad": unidad,
                "ubicacion_predeterminada": ubicacion,
                "creado_por": admin, "actualizado_por": admin,
                "tipo_control": ProductoAlmacen.TipoControl.CONSUMIBLE,
            },
        )
        Proveedor.objects.get_or_create(
            nombre="Proveedor Desarrollo Local",
            defaults={
                "contacto": "Contacto sintético",
                "correo": "proveedor.desarrollo@example.com",
                "observaciones": "Proveedor exclusivamente sintético.",
                "creado_por": admin, "actualizado_por": admin,
            },
        )

        serie, creada = SerieFolioCotizacion.objects.get_or_create(
            clave="DEV_XAL",
            defaults={
                "serie": "DEV", "sucursal": "XAL", "prefijo": "DEV/XAL-",
                "ancho_numerico": 5, "siguiente_consecutivo": 10001,
                "ultimo_consecutivo_protegido": 10000,
                "conciliada": True, "confirmacion_administrativa": True,
                "observaciones_conciliacion": "Serie ficticia de desarrollo local.",
                "conciliada_en": timezone.now(), "conciliada_por": admin,
            },
        )
        identidad = (serie.serie, serie.sucursal, serie.prefijo, serie.ancho_numerico)
        if identidad != ("DEV", "XAL", "DEV/XAL-", 5):
            raise CommandError("La serie DEV_XAL existente tiene una identidad incompatible.")

        self.stdout.write(self.style.SUCCESS(
            "Desarrollo local preparado: usuarios y catálogos son sintéticos; "
            f"serie DEV_XAL {'creada' if creada else 'conservada'}."
        ))
