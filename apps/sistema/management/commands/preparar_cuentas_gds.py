import json
import os
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.module_loading import import_string

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area
from apps.recursos_humanos.models import PersonalExterno, Trabajador
from apps.recursos_humanos.services.cuentas_trabajador_service import generar_password_temporal
from apps.sistema.models import EventoOperativo, PerfilUsuarioSistema, RolSistema
from apps.sistema.services.auditoria_administrativa import snapshot_usuario
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo


class Command(BaseCommand):
    help = "Valida, simula o crea cuentas desde un manifiesto sin contraseñas."

    def add_arguments(self, parser):
        parser.add_argument("manifiesto", type=Path)
        parser.add_argument("--actor", help="Usuario técnico responsable; obligatorio al aplicar.")
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--validar", action="store_true")
        grupo.add_argument("--dry-run", action="store_true")
        grupo.add_argument("--aplicar", action="store_true")

    def _cargar(self, ruta):
        if not ruta.is_file():
            raise CommandError("No se encontró el manifiesto.")
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if not isinstance(datos, list):
            raise CommandError("El manifiesto debe ser una lista JSON.")
        usernames = [str(item.get("username", "")).strip() for item in datos]
        if not all(usernames) or len(usernames) != len(set(usernames)):
            raise CommandError("Hay usuarios vacíos o duplicados en el manifiesto.")
        return datos

    def _resolver(self, item):
        tipo = item.get("tipo")
        persona = None
        if tipo == "TRABAJADOR":
            persona = Trabajador.objects.filter(pk=item.get("persona_id")).first()
        elif tipo == "PERSONAL_EXTERNO":
            persona = PersonalExterno.objects.filter(pk=item.get("persona_id")).first()
        elif tipo != "USUARIO_SISTEMA":
            raise CommandError("Tipo de persona no reconocido.")
        if tipo != "USUARIO_SISTEMA" and not persona:
            raise CommandError("La persona indicada no existe; no se intentó adivinar su identidad.")
        clave_rol = str(item.get("rol_clave", "")).strip().upper()
        if not clave_rol:
            raise CommandError("Cada cuenta requiere rol_clave; el nombre visible no identifica un rol.")
        roles = RolSistema.objects.filter(clave=clave_rol, activo=True)
        if roles.count() != 1:
            raise CommandError("El rol explícito no existe, está inactivo o es ambiguo.")
        rol = roles.get()
        if isinstance(persona, Trabajador):
            ya_vinculada = bool(persona.usuario_id) or PerfilUsuarioSistema.objects.filter(trabajador=persona).exists()
        elif isinstance(persona, PersonalExterno):
            ya_vinculada = bool(persona.usuario_id)
        else:
            ya_vinculada = False
        if persona:
            empresa, area = persona.empresa, persona.area
        else:
            empresa = Empresa.objects.filter(
                nombre_comercial__iexact=str(item.get("empresa", "")).strip(), activa=True,
            ).first()
            area = Area.objects.filter(nombre__iexact=str(item.get("area", "")).strip(), activa=True).first()
            if not empresa or not area:
                raise CommandError("El usuario de sistema requiere empresa y área existentes.")
        return persona, empresa, area, rol, ya_vinculada

    def handle(self, *args, **options):
        nombre_db = str(settings.DATABASES["default"]["NAME"])
        es_test = (
            "settings_test" in (getattr(settings, "SETTINGS_MODULE", "") or "")
            or "settings_test" in os.environ.get("DJANGO_SETTINGS_MODULE", "")
            or nombre_db == ":memory:"
        )
        if options["aplicar"] and not (es_test or nombre_db == "sipres_gds_limpio"):
            raise CommandError("La aplicación solo se permite en sipres_gds_limpio o pruebas.")
        registros = self._cargar(options["manifiesto"])
        User = get_user_model()
        resueltos = []
        for item in registros:
            persona, empresa, area, rol, ya_vinculada = self._resolver(item)
            existente = User.objects.filter(username=item["username"]).first()
            if existente:
                perfil = getattr(existente, "perfil_sistema", None)
                externo = getattr(existente, "personal_externo", None)
                coincide = bool(
                    perfil and perfil.rol_id == rol.pk and perfil.empresa_id == empresa.pk
                    and perfil.area_id == area.pk
                    and (
                        (isinstance(persona, Trabajador) and perfil.trabajador_id == persona.pk and persona.usuario_id == existente.pk)
                        or (isinstance(persona, PersonalExterno) and perfil.trabajador_id is None and externo == persona)
                        or (persona is None and perfil.trabajador_id is None and externo is None)
                    )
                )
                if not coincide:
                    raise CommandError("Una identidad existente no coincide y requiere revisión manual.")
            elif ya_vinculada:
                raise CommandError("La persona ya tiene otra cuenta o perfil vinculado.")
            resueltos.append((item, persona, empresa, area, rol, existente))
        if not options["aplicar"]:
            self.stdout.write(self.style.SUCCESS(
                f"Manifiesto válido: {len(resueltos)} cuentas; no se realizaron escrituras."
            ))
            return
        backend_path = getattr(settings, "SIPRES_CREDENTIAL_DELIVERY_BACKEND", "")
        if not backend_path:
            raise CommandError("No hay un canal seguro de entrega de credenciales configurado; no se creó ninguna cuenta.")
        entregar = import_string(backend_path)
        if not options.get("actor"):
            raise CommandError("--actor es obligatorio para identificar al responsable de la aplicación.")
        actor = User.objects.filter(username=options["actor"], is_active=True, is_superuser=True).first()
        if not actor:
            raise CommandError("El actor debe ser una cuenta técnica activa y autorizada.")
        creados = 0
        with transaction.atomic():
            for item, persona, empresa, area, rol, existente in resueltos:
                if existente:
                    continue
                password = generar_password_temporal()
                user = User(username=item["username"], email=item.get("email", ""), is_active=True, is_staff=False, is_superuser=False)
                user.set_password(password)
                user.save()
                trabajador = persona if isinstance(persona, Trabajador) else None
                externo = persona if isinstance(persona, PersonalExterno) else None
                perfil = PerfilUsuarioSistema.objects.create(usuario=user, rol=rol, trabajador=trabajador, empresa=empresa, area=area, activo=True, debe_cambiar_password=True)
                if trabajador:
                    trabajador.usuario = user
                    trabajador.save(update_fields=["usuario", "actualizado_en"])
                if externo:
                    externo.usuario = user
                    externo.save(update_fields=["usuario", "actualizado_en"])
                registrar_evento_operativo(
                    modulo="SISTEMA", accion="USUARIO_CREADO",
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion="Cuenta creada mediante el procedimiento controlado de alta.",
                    entidad_tipo="Usuario", entidad_id=user.pk,
                    entidad_etiqueta=user.username, actor=actor,
                    despues={"estado": snapshot_usuario(user)},
                    referencias={"usuario_id": user.pk, "rol_id": rol.pk},
                    metadatos={"campos_modificados": ["cuenta", "perfil", "vinculo"]},
                    clave_deduplicacion=f"alta-controlada-usuario-{user.pk}",
                )
                entregar(usuario=user, password_temporal=password, perfil=perfil)
                creados += 1
        self.stdout.write(self.style.SUCCESS(f"Se crearon {creados} cuentas; las credenciales se entregaron por el canal configurado."))
