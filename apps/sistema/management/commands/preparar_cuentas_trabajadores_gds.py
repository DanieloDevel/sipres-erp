"""Alta controlada de cuentas laborales con fichas privadas individuales."""
import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from apps.recursos_humanos.models import Trabajador
from apps.recursos_humanos.services.cuentas_trabajador_service import generar_password_temporal
from apps.sistema.models import EntregaCredencialInicial, EventoOperativo, PerfilUsuarioSistema, RolSistema
from apps.sistema.services.auditoria_administrativa import snapshot_usuario
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.sistema.services.credenciales_iniciales import directorio_fichas_privado, generar_ficha_pdf, nuevo_folio


class Command(BaseCommand):
    help = "Valida, simula o crea cuentas laborales y fichas privadas."

    def add_arguments(self, parser):
        parser.add_argument("manifiesto", type=Path)
        parser.add_argument("--actor")
        parser.add_argument("--confirmar")
        parser.add_argument("--directorio-fichas", type=Path)
        parser.add_argument("--acceso-url")
        parser.add_argument("--esperados", type=int, default=19)
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--validar", action="store_true")
        modo.add_argument("--dry-run", action="store_true")
        modo.add_argument("--aplicar", action="store_true")

    def _leer(self, ruta):
        if not ruta.is_file():
            raise CommandError("No se encontró el manifiesto privado.")
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if not isinstance(datos, list):
            raise CommandError("El manifiesto debe ser una lista JSON.")
        return datos

    def _resolver(self, datos, esperados):
        User = get_user_model()
        if len(datos) != esperados:
            raise CommandError("El manifiesto no contiene la cantidad autorizada.")
        usernames = [
            str(x.get("username", "")).strip().casefold()
            for x in datos
        ]

        if not all(usernames) or len(usernames) != len(set(usernames)):
            raise CommandError("Hay usernames vacíos o duplicados.")

        ids_trabajadores = [
            item.get("trabajador_id")
            for item in datos
        ]

        if (
            any(
                type(trabajador_id) is not int or trabajador_id <= 0
                for trabajador_id in ids_trabajadores
            )
            or len(ids_trabajadores) != len(set(ids_trabajadores))
        ):
            raise CommandError(
                "Hay IDs de trabajadores inválidos o duplicados."
            )
        salida = []
        for item in datos:
            trabajador = Trabajador.objects.filter(pk=item.get("trabajador_id")).select_related("empresa", "area").first()
            if not trabajador:
                raise CommandError("Un trabajador no existe en la base destino.")
            roles = RolSistema.objects.filter(clave=str(item.get("rol_clave", "")).strip().upper(), activo=True)
            if roles.count() != 1:
                raise CommandError("Un rol explícito no existe, está inactivo o es ambiguo.")
            rol = roles.get()
            if trabajador.area.area_sistema and rol.area != trabajador.area.area_sistema:
                raise CommandError("Un rol no corresponde al área institucional del trabajador.")
            if rol.permisos_modulo.filter(modulo__clave="SISTEMA").filter(
                Q(puede_ver=True) | Q(puede_crear=True) | Q(puede_editar=True)
                | Q(puede_eliminar=True) | Q(puede_autorizar=True) | Q(puede_enviar=True)
                | Q(puede_ver_logs_operativos=True)
            ).exists():
                raise CommandError("Un rol concede administración técnica y requiere revisión.")
            existente = User.objects.filter(username__iexact=item["username"]).first()
            if existente:
                perfil = getattr(existente, "perfil_sistema", None)
                if not (perfil and perfil.trabajador_id == trabajador.pk and trabajador.usuario_id == existente.pk and perfil.rol_id == rol.pk):
                    raise CommandError("Una cuenta existente no coincide con la identidad y rol manifestados.")
            elif trabajador.usuario_id or PerfilUsuarioSistema.objects.filter(trabajador=trabajador).exists():
                raise CommandError("Un trabajador ya está vinculado con otra cuenta.")
            salida.append((item, trabajador, rol, existente))
        return salida

    def handle(self, *args, **opts):
        db = str(settings.DATABASES["default"]["NAME"])
        es_test = db == ":memory:" or "settings_test" in (getattr(settings, "SETTINGS_MODULE", "") or "")
        if opts["aplicar"] and not (es_test or db == "sipres_gds_limpio"):
            raise CommandError("Se prohíbe aplicar fuera de sipres_gds_limpio o pruebas.")
        resueltos = self._resolver(self._leer(opts["manifiesto"]), opts["esperados"])
        if not opts["aplicar"]:
            matriz = {}
            for _, trabajador, rol, _ in resueltos:
                matriz[(rol.clave, trabajador.area.nombre)] = matriz.get((rol.clave, trabajador.area.nombre), 0) + 1
            for (clave, area), cantidad in sorted(matriz.items()):
                self.stdout.write(f"ROL {clave} | ÁREA {area} | CUENTAS {cantidad}")
            self.stdout.write(self.style.SUCCESS(
                f"Validación correcta: {len(resueltos)} cuentas; sin contraseñas, PDFs, eventos ni escrituras."
            ))
            return
        if opts.get("confirmar") != "CREAR_19_CUENTAS_GDS":
            raise CommandError("Se exige --confirmar CREAR_19_CUENTAS_GDS.")
        User = get_user_model()
        actor = User.objects.filter(username=opts.get("actor"), is_active=True, is_superuser=True).first()
        if not actor:
            raise CommandError("El actor debe ser el superusuario técnico activo autorizado.")
        directorio = directorio_fichas_privado(opts.get("directorio_fichas"))
        acceso_url = opts.get("acceso_url") or getattr(settings, "SIPRES_OFFICIAL_ACCESS_URL", "")
        archivos = []
        creados = 0
        try:
            with transaction.atomic():
                for item, trabajador, rol, existente in resueltos:
                    if existente:
                        continue
                    password = generar_password_temporal()
                    user = User(username=item["username"], email=item.get("email", ""), is_active=False, is_staff=False, is_superuser=False)
                    user.set_password(password)
                    user.save()
                    PerfilUsuarioSistema.objects.create(usuario=user, rol=rol, trabajador=trabajador, empresa=trabajador.empresa, area=trabajador.area, activo=True, debe_cambiar_password=True)
                    trabajador.usuario = user
                    trabajador.save(update_fields=["usuario", "actualizado_en"])
                    folio = nuevo_folio()
                    archivo = directorio / f"{folio}.pdf"
                    generar_ficha_pdf(trabajador=trabajador, username=user.username, password_temporal=password, folio=folio, acceso_url=acceso_url, destino=archivo)
                    archivos.append(archivo)
                    EntregaCredencialInicial.objects.create(usuario=user, trabajador=trabajador, folio=folio, ficha_nombre=archivo.name, creada_por=actor)
                    user.is_active = True
                    user.save(update_fields=["is_active"])
                    registrar_evento_operativo(
                        modulo="SISTEMA", accion="USUARIO_CREADO",
                        resultado=EventoOperativo.Resultado.EXITOSO,
                        descripcion="Cuenta laboral creada; ficha privada pendiente de entrega.",
                        entidad_tipo="auth.User", entidad_id=user.pk,
                        entidad_etiqueta=user.username, actor=actor,
                        despues={"estado": snapshot_usuario(user)},
                        referencias={"usuario_id": user.pk, "rol_id": rol.pk},
                        metadatos={"campos_modificados": ["cuenta", "perfil", "vinculo", "ficha_pendiente"]},
                        clave_deduplicacion=f"alta-controlada-usuario-{user.pk}",
                    )
                    creados += 1
        except Exception:
            for archivo in archivos:
                archivo.unlink(missing_ok=True)
            raise
        self.stdout.write(self.style.SUCCESS(f"Creadas {creados} cuentas con fichas privadas pendientes de entrega."))
