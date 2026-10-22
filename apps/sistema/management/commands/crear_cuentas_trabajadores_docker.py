"""Alta idempotente de cuentas laborales para el laboratorio Docker."""

import os
import unicodedata
from collections import Counter
from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from apps.recursos_humanos.models import Trabajador
from apps.recursos_humanos.services.cuentas_trabajador_service import (
    _normalizar_fragmento_username,
    obtener_rol_trabajador,
)
from apps.sistema.models import EventoOperativo, PerfilUsuarioSistema
from apps.sistema.services.auditoria_administrativa import snapshot_usuario
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo


CONFIRMACION_APLICAR = "CREAR_CUENTAS_TRABAJADORES_SIPRES_DOCKER"
BASES_PROTEGIDAS = {"db_sipres", "sipres_piloto", "sipres_gds_limpio"}
EMPRESAS_ESPERADAS = {"GDS": 17, "OSFRA": 2}


@dataclass(frozen=True)
class RevisionCuenta:
    trabajador_id: int
    username: str
    estado: str
    rol_id: int | None = None
    detalle: str = ""


def _primer_fragmento(valor):
    partes = str(valor or "").strip().split()
    return partes[0] if partes else ""


def username_laboratorio(trabajador):
    nombre = _normalizar_fragmento_username(_primer_fragmento(trabajador.nombre))
    apellido = _normalizar_fragmento_username(
        _primer_fragmento(trabajador.apellido_paterno)
    )
    if not nombre or not apellido:
        raise ValidationError("El expediente no tiene nombre y apellido utilizables.")
    return f"{nombre}.{apellido}"


def password_temporal_laboratorio(trabajador):
    """Devuelve la clave local sin registrarla ni imprimirla."""
    if not trabajador.fecha_nacimiento:
        raise ValidationError("Falta la fecha de nacimiento confirmada.")
    nombre = _normalizar_fragmento_username(_primer_fragmento(trabajador.nombre))
    apellido = _normalizar_fragmento_username(
        _primer_fragmento(trabajador.apellido_paterno)
    )
    if len(nombre) < 2 or len(apellido) < 2:
        raise ValidationError("El nombre no permite formar la clave de laboratorio.")
    return f"{trabajador.fecha_nacimiento:%d%m%Y}{nombre[:2]}{apellido[:2]}"


def _clave_empresa(valor):
    texto = unicodedata.normalize("NFKD", str(valor or "").strip().upper())
    return "".join(caracter for caracter in texto if not unicodedata.combining(caracter))


class Command(BaseCommand):
    help = (
        "Valida, simula o crea las cuentas faltantes de los 19 trabajadores "
        "en el laboratorio sipres_docker."
    )

    def add_arguments(self, parser):
        parser.add_argument("--actor", help="Superusuario técnico responsable al aplicar.")
        parser.add_argument("--confirmar")
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--validar", action="store_true")
        grupo.add_argument("--dry-run", action="store_true")
        grupo.add_argument("--aplicar", action="store_true")

    def _es_entorno_test(self):
        modulo = (
            getattr(settings, "SETTINGS_MODULE", "")
            or os.environ.get("DJANGO_SETTINGS_MODULE", "")
        )
        return modulo == "config.settings_test"

    def _validar_entorno(self, *, aplicar):
        nombre = str(settings.DATABASES["default"]["NAME"])
        modulo = (
            getattr(settings, "SETTINGS_MODULE", "")
            or os.environ.get("DJANGO_SETTINGS_MODULE", "")
        )
        if nombre in BASES_PROTEGIDAS:
            raise CommandError("La base configurada está protegida; operación rechazada.")
        if self._es_entorno_test():
            return
        if modulo != "config.settings_docker" or nombre != "sipres_docker":
            raise CommandError(
                "Este comando exige config.settings_docker y la base sipres_docker."
            )
        if aplicar and nombre != "sipres_docker":
            raise CommandError("No se permite aplicar fuera de sipres_docker.")

    def _trabajadores(self, *, bloquear=False):
        consulta = Trabajador.objects.select_related(
            "empresa", "area", "puesto", "usuario"
        ).order_by("pk")
        return list(consulta.select_for_update() if bloquear else consulta)

    def _revisar(self, trabajadores):
        User = get_user_model()
        revisiones = []
        usernames_propuestos = []
        empresas = Counter()

        if len(trabajadores) != 19:
            raise CommandError(
                f"Se esperaban 19 expedientes laborales y se encontraron {len(trabajadores)}."
            )

        for trabajador in trabajadores:
            empresa = _clave_empresa(
                getattr(trabajador.empresa, "nombre_comercial", "")
            )
            empresas[empresa] += 1
            errores = []
            if not trabajador.activo or trabajador.fecha_baja:
                errores.append("el expediente laboral no está activo")
            if trabajador.estado_laboral != Trabajador.EstadoLaboral.ACTIVO:
                errores.append("el estado laboral no es ACTIVO")
            if not trabajador.empresa_id or not trabajador.area_id or not trabajador.puesto_id:
                errores.append("faltan empresa, área o puesto")
            try:
                username = username_laboratorio(trabajador)
                password_temporal_laboratorio(trabajador)
            except ValidationError as exc:
                username = ""
                errores.extend(exc.messages)

            try:
                rol = obtener_rol_trabajador(trabajador)
            except ValidationError as exc:
                rol = None
                errores.extend(exc.messages)

            if username:
                usernames_propuestos.append(username.casefold())

            perfil_trabajador = (
                PerfilUsuarioSistema.objects.select_related("usuario", "rol")
                .filter(trabajador=trabajador)
                .first()
            )
            usuario_vinculado = trabajador.usuario
            usuario_username = (
                User.objects.filter(username__iexact=username).first()
                if username
                else None
            )

            if errores:
                revisiones.append(
                    RevisionCuenta(
                        trabajador.pk, username, "ERROR", getattr(rol, "pk", None),
                        "; ".join(errores),
                    )
                )
                continue

            if usuario_vinculado or perfil_trabajador:
                coincide = bool(
                    usuario_vinculado
                    and perfil_trabajador
                    and perfil_trabajador.usuario_id == usuario_vinculado.pk
                    and perfil_trabajador.trabajador_id == trabajador.pk
                )
                colision_ajena = bool(
                    usuario_username and usuario_username.pk != usuario_vinculado.pk
                ) if usuario_vinculado else bool(usuario_username)
                if coincide and not colision_ajena:
                    revisiones.append(
                        RevisionCuenta(
                            trabajador.pk,
                            usuario_vinculado.username,
                            "EXISTENTE",
                            getattr(perfil_trabajador, "rol_id", None),
                        )
                    )
                else:
                    revisiones.append(
                        RevisionCuenta(
                            trabajador.pk, username, "CONFLICTO", rol.pk,
                            "La cuenta, el perfil y el expediente no tienen una vinculación unívoca.",
                        )
                    )
                continue

            if usuario_username:
                revisiones.append(
                    RevisionCuenta(
                        trabajador.pk, username, "CONFLICTO", rol.pk,
                        "El nombre de usuario ya pertenece a otra identidad.",
                    )
                )
                continue

            revisiones.append(
                RevisionCuenta(trabajador.pk, username, "NUEVO", rol.pk)
            )

        duplicados = {
            username for username, cantidad in Counter(usernames_propuestos).items()
            if cantidad > 1
        }
        if duplicados:
            revisiones = [
                RevisionCuenta(
                    item.trabajador_id,
                    item.username,
                    "CONFLICTO" if item.username.casefold() in duplicados else item.estado,
                    item.rol_id,
                    (
                        "El username propuesto coincide con otro expediente."
                        if item.username.casefold() in duplicados
                        else item.detalle
                    ),
                )
                for item in revisiones
            ]

        if empresas != Counter(EMPRESAS_ESPERADAS):
            raise CommandError(
                "La distribución de empresas no coincide con 17 GDS y 2 OSFRA."
            )
        return revisiones

    def _imprimir_reporte(self, revisiones, *, detallado):
        conteos = Counter(item.estado for item in revisiones)
        if detallado:
            for item in revisiones:
                self.stdout.write(f"{item.estado} | {item.username or 'sin-username'}")
        self.stdout.write(f"Total revisados: {len(revisiones)}")
        self.stdout.write(f"Usuarios existentes: {conteos['EXISTENTE']}")
        self.stdout.write(f"Usuarios nuevos por crear: {conteos['NUEVO']}")
        self.stdout.write(f"Usuarios omitidos: {conteos['EXISTENTE']}")
        self.stdout.write(f"Conflictos: {conteos['CONFLICTO']}")
        self.stdout.write(f"Errores: {conteos['ERROR']}")

    def handle(self, *args, **options):
        self._validar_entorno(aplicar=options["aplicar"])
        revisiones = self._revisar(self._trabajadores())
        self._imprimir_reporte(revisiones, detallado=options["dry_run"])

        bloqueos = [
            item for item in revisiones if item.estado in {"CONFLICTO", "ERROR"}
        ]
        if bloqueos:
            raise CommandError(
                "Hay conflictos o errores; no se creó ni modificó ninguna cuenta."
            )
        if not options["aplicar"]:
            self.stdout.write(
                self.style.SUCCESS("Validación terminada sin escrituras ni contraseñas.")
            )
            return
        if options.get("confirmar") != CONFIRMACION_APLICAR:
            raise CommandError(f"Se exige --confirmar {CONFIRMACION_APLICAR}.")

        User = get_user_model()
        actor = User.objects.filter(
            username=options.get("actor"), is_active=True, is_superuser=True
        ).first()
        if not actor:
            raise CommandError("--actor debe identificar al superusuario técnico activo.")

        try:
            with transaction.atomic():
                trabajadores = self._trabajadores(bloquear=True)
                revisiones = self._revisar(trabajadores)
                if any(item.estado in {"CONFLICTO", "ERROR"} for item in revisiones):
                    raise CommandError("La validación cambió durante la operación.")
                por_id = {trabajador.pk: trabajador for trabajador in trabajadores}
                creados = 0
                for revision in revisiones:
                    if revision.estado != "NUEVO":
                        continue
                    trabajador = por_id[revision.trabajador_id]
                    rol = obtener_rol_trabajador(trabajador)
                    user = User(
                        username=revision.username,
                        email=trabajador.correo or "",
                        first_name=trabajador.nombre,
                        last_name=" ".join(
                            valor for valor in (
                                trabajador.apellido_paterno,
                                trabajador.apellido_materno,
                            ) if valor
                        ),
                        is_active=True,
                        is_staff=False,
                        is_superuser=False,
                    )
                    user.set_password(password_temporal_laboratorio(trabajador))
                    user.save()
                    PerfilUsuarioSistema.objects.create(
                        usuario=user,
                        rol=rol,
                        trabajador=trabajador,
                        empresa=trabajador.empresa,
                        area=trabajador.area,
                        activo=True,
                        debe_cambiar_password=True,
                    )
                    trabajador.usuario = user
                    trabajador.save(update_fields=["usuario", "actualizado_en"])
                    registrar_evento_operativo(
                        modulo="SISTEMA",
                        accion="USUARIO_CREADO",
                        resultado=EventoOperativo.Resultado.EXITOSO,
                        descripcion="Cuenta laboral creada para el laboratorio Docker.",
                        entidad_tipo="auth.User",
                        entidad_id=user.pk,
                        entidad_etiqueta=user.username,
                        actor=actor,
                        despues={"estado": snapshot_usuario(user)},
                        referencias={"usuario_id": user.pk, "rol_id": rol.pk},
                        metadatos={"campos_modificados": ["cuenta", "perfil", "vinculo"]},
                        clave_deduplicacion=f"alta-docker-trabajador-{trabajador.pk}",
                    )
                    creados += 1
        except IntegrityError as exc:
            raise CommandError(
                "Una creación concurrente produjo un conflicto; se revirtió el lote."
            ) from exc

        self.stdout.write(
            self.style.SUCCESS(f"Usuarios nuevos creados: {creados}.")
        )
