import json
import os
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
)


VERSION_FORMATO = 1


def _nombre_base():
    return str(settings.DATABASES["default"]["NAME"]).strip()


def _identidad_piloto(origen_id):
    return f"PILOTOTECN{int(origen_id):08d}", f"PILOT{int(origen_id):08d}"


def _nombre_normalizado(*partes):
    return " ".join(" ".join(str(p or "").split()).casefold() for p in partes).strip()


class Command(BaseCommand):
    help = (
        "Exporta instaladores/técnicos elegibles desde db_sipres o crea "
        "réplicas sanitizadas y disponibles únicamente en sipres_piloto."
    )

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--exportar", metavar="ARCHIVO")
        grupo.add_argument("--importar", metavar="ARCHIVO")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        if options["exportar"]:
            if options["dry_run"]:
                raise CommandError("--dry-run solo aplica a la importación.")
            return self._exportar(Path(options["exportar"]))
        return self._importar(Path(options["importar"]), options["dry_run"])

    def _exportar(self, ruta):
        if _nombre_base().casefold() != "db_sipres":
            raise CommandError("La exportación solo puede ejecutarse contra db_sipres.")
        if ruta.exists():
            raise CommandError("El archivo ya existe; no se sobrescribió.")
        if not ruta.parent.exists():
            raise CommandError("El directorio de destino no existe.")

        criterio_instalador = Q(
            area__nombre__iexact="Técnicos",
            puesto__nombre__iexact="Operativo de área",
        )
        criterio_permiso = (
            Q(
                perfil_sistema__permisos_modulo_usuario__modulo__clave="CENTRO_REPORTES",
                perfil_sistema__permisos_modulo_usuario__modulo__activo=True,
                perfil_sistema__permisos_modulo_usuario__puede_ver=True,
            )
            | Q(
                perfil_sistema__rol__permisos_modulo__modulo__clave="CENTRO_REPORTES",
                perfil_sistema__rol__permisos_modulo__modulo__activo=True,
                perfil_sistema__rol__permisos_modulo__puede_ver=True,
            )
        )
        trabajadores = list(
            Trabajador.objects.select_related("area", "puesto", "empresa")
            .filter(criterio_instalador | criterio_permiso)
            .distinct()
            .order_by("pk")
        )
        filas = []
        for trabajador in trabajadores:
            instalador_estructural = (
                trabajador.area.nombre.casefold() == "técnicos".casefold()
                and trabajador.puesto.nombre.casefold() == "operativo de área".casefold()
            )
            filas.append({
                "id_origen": trabajador.pk,
                "nombre": trabajador.nombre,
                "apellido_paterno": trabajador.apellido_paterno,
                "apellido_materno": trabajador.apellido_materno,
                "area": {
                    "nombre": trabajador.area.nombre,
                    "descripcion": trabajador.area.descripcion,
                    "area_sistema": trabajador.area.area_sistema,
                },
                "puesto": {
                    "nombre": trabajador.puesto.nombre,
                    "descripcion": trabajador.puesto.descripcion,
                    "jerarquia_sistema": trabajador.puesto.jerarquia_sistema,
                },
                "empresa": ({
                    "nombre_comercial": trabajador.empresa.nombre_comercial,
                    "razon_social": trabajador.empresa.razon_social,
                } if trabajador.empresa_id else None),
                "instalador_estructural": instalador_estructural,
                "requiere_permiso_tecnico": not instalador_estructural,
                "estaba_activo": trabajador.activo,
                "estado_laboral_origen": trabajador.estado_laboral,
            })

        datos = {
            "version": VERSION_FORMATO,
            "origen": "db_sipres",
            "sanitizado": True,
            "incluye_credenciales": False,
            "incluye_historial": False,
            "trabajadores": filas,
        }
        descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, indent=2)
            archivo.write("\n")
        inactivos = sum(1 for fila in filas if not fila["estaba_activo"])
        self.stdout.write(self.style.SUCCESS(
            f"Exportados {len(filas)} responsables técnicos; {inactivos} "
            "estaban inactivos. No se exportaron credenciales ni historiales."
        ))

    @transaction.atomic
    def _importar(self, ruta, dry_run):
        nombre_destino = _nombre_base()
        esperado = os.getenv("PILOTO_EXPECTED_DB_NAME", "sipres_piloto").strip()
        if nombre_destino != esperado or nombre_destino.casefold() == "db_sipres":
            raise CommandError("La importación solo puede ejecutarse en la base piloto esperada.")
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError("El archivo de instaladores no es JSON válido.") from exc
        if (
            datos.get("version") != VERSION_FORMATO
            or datos.get("origen") != "db_sipres"
            or datos.get("sanitizado") is not True
            or datos.get("incluye_credenciales") is not False
            or datos.get("incluye_historial") is not False
            or not isinstance(datos.get("trabajadores"), list)
        ):
            raise CommandError("El archivo no corresponde al formato piloto permitido.")

        modulo_tecnico = ModuloSistema.objects.filter(
            clave="CENTRO_REPORTES", activo=True
        ).first()
        if any(fila.get("requiere_permiso_tecnico") for fila in datos["trabajadores"]):
            if not modulo_tecnico:
                raise CommandError("Falta el módulo activo CENTRO_REPORTES en el piloto.")

        resumen = {"creados": 0, "existentes": 0, "reactivados": 0,
                   "usuarios_tecnicos": 0}
        User = get_user_model()
        for fila in datos["trabajadores"]:
            origen_id = fila.get("id_origen")
            if not isinstance(origen_id, int) or origen_id <= 0:
                raise CommandError("Un trabajador no tiene ID de origen válido.")
            for clave in ("nombre", "apellido_paterno"):
                if not str(fila.get(clave) or "").strip():
                    raise CommandError(f"Un trabajador no tiene {clave}.")
            area_data = fila.get("area") or {}
            puesto_data = fila.get("puesto") or {}
            area_nombre = " ".join(str(area_data.get("nombre") or "").split())
            puesto_nombre = " ".join(str(puesto_data.get("nombre") or "").split())
            if not area_nombre or not puesto_nombre:
                raise CommandError("Un trabajador no tiene área o puesto.")

            area, area_creada = Area.objects.get_or_create(
                nombre=area_nombre,
                defaults={
                    "descripcion": area_data.get("descripcion"),
                    "area_sistema": area_data.get("area_sistema"),
                    "activa": True,
                },
            )
            if not area_creada and (
                area.area_sistema != area_data.get("area_sistema") or not area.activa
            ):
                raise CommandError(f"El área existente {area_nombre} no es compatible.")
            puesto, puesto_creado = Puesto.objects.get_or_create(
                nombre=puesto_nombre,
                defaults={
                    "descripcion": puesto_data.get("descripcion"),
                    "jerarquia_sistema": puesto_data.get("jerarquia_sistema"),
                    "activo": True,
                },
            )
            if not puesto_creado and (
                puesto.jerarquia_sistema != puesto_data.get("jerarquia_sistema")
                or not puesto.activo
            ):
                raise CommandError(f"El puesto existente {puesto_nombre} no es compatible.")

            empresa = None
            empresa_data = fila.get("empresa")
            if empresa_data:
                nombre_empresa = str(empresa_data.get("nombre_comercial") or "").strip()
                razon_social = str(empresa_data.get("razon_social") or "").strip()
                if not nombre_empresa or not razon_social:
                    raise CommandError("Una empresa no tiene identidad válida.")
                empresa, empresa_creada = Empresa.objects.get_or_create(
                    nombre_comercial=nombre_empresa,
                    defaults={"razon_social": razon_social, "activa": True},
                )
                if not empresa_creada and (
                    empresa.razon_social != razon_social or not empresa.activa
                ):
                    raise CommandError(f"La empresa existente {nombre_empresa} no es compatible.")

            curp_piloto, rfc_piloto = _identidad_piloto(origen_id)
            trabajador = Trabajador.objects.filter(curp__iexact=curp_piloto).first()
            nombre_esperado = _nombre_normalizado(
                fila["nombre"], fila["apellido_paterno"], fila.get("apellido_materno")
            )
            conflicto_nombre = Trabajador.objects.filter(
                nombre__iexact=str(fila["nombre"]).strip(),
                apellido_paterno__iexact=str(fila["apellido_paterno"]).strip(),
            )
            if fila.get("apellido_materno"):
                conflicto_nombre = conflicto_nombre.filter(
                    apellido_materno__iexact=str(fila["apellido_materno"]).strip()
                )
            if trabajador is None and conflicto_nombre.exists():
                raise CommandError(
                    f"Ya existe en piloto un trabajador llamado {nombre_esperado}; "
                    "no se creó ni sobrescribió."
                )
            if trabajador:
                resumen["existentes"] += 1
                if (
                    _nombre_normalizado(trabajador.nombre_completo) != nombre_esperado
                    or trabajador.area_id != area.pk
                    or trabajador.puesto_id != puesto.pk
                    or not trabajador.activo
                    or trabajador.fecha_baja is not None
                    or trabajador.estado_laboral != Trabajador.EstadoLaboral.ACTIVO
                ):
                    raise CommandError(
                        f"La réplica piloto del trabajador {origen_id} fue modificada; "
                        "no se sobrescribió."
                    )
            else:
                trabajador = Trabajador.objects.create(
                    nombre=" ".join(str(fila["nombre"]).split()),
                    apellido_paterno=" ".join(str(fila["apellido_paterno"]).split()),
                    apellido_materno=(" ".join(str(fila.get("apellido_materno") or "").split()) or None),
                    sexo=Trabajador.Sexo.OTRO,
                    curp=curp_piloto,
                    rfc=rfc_piloto,
                    empresa=empresa,
                    area=area,
                    puesto=puesto,
                    fecha_ingreso=timezone.localdate(),
                    salario_real_diario=Decimal("0.01"),
                    estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
                    activo=True,
                    observaciones="Réplica técnica sanitizada para sipres_piloto.",
                )
                resumen["creados"] += 1
                if not fila.get("estaba_activo"):
                    resumen["reactivados"] += 1

            if fila.get("requiere_permiso_tecnico"):
                username = f"piloto.tecnico.{origen_id}"
                usuario = User.objects.filter(username=username).first()
                if usuario and Trabajador.objects.filter(usuario=usuario).exclude(pk=trabajador.pk).exists():
                    raise CommandError(f"El usuario piloto {username} pertenece a otro trabajador.")
                if usuario is None:
                    usuario = User(username=username, is_active=True, is_staff=False)
                    usuario.set_unusable_password()
                    usuario.save()
                elif not usuario.is_active or usuario.has_usable_password():
                    raise CommandError(f"El usuario piloto {username} no es una cuenta técnica segura.")
                if trabajador.usuario_id not in (None, usuario.pk):
                    raise CommandError("El trabajador ya está vinculado con otro usuario piloto.")
                if trabajador.usuario_id is None:
                    trabajador.usuario = usuario
                    trabajador.save(update_fields=["usuario", "actualizado_en"])
                perfil, perfil_creado = PerfilUsuarioSistema.objects.get_or_create(
                    usuario=usuario,
                    defaults={"trabajador": trabajador, "activo": True},
                )
                if not perfil_creado and (
                    perfil.trabajador_id not in (None, trabajador.pk) or not perfil.activo
                ):
                    raise CommandError("El perfil técnico piloto no es compatible.")
                if perfil.trabajador_id is None:
                    perfil.trabajador = trabajador
                    perfil.save(update_fields=["trabajador", "actualizado_en"])
                PermisoUsuarioModulo.objects.update_or_create(
                    perfil=perfil,
                    modulo=modulo_tecnico,
                    defaults={"puede_ver": True},
                )
                resumen["usuarios_tecnicos"] += 1

        if dry_run:
            transaction.set_rollback(True)
        modo = "Validación" if dry_run else "Importación"
        self.stdout.write(self.style.SUCCESS(
            f"{modo}: trabajadores creados={resumen['creados']}, existentes="
            f"{resumen['existentes']}, reactivados={resumen['reactivados']}, "
            f"perfiles técnicos={resumen['usuarios_tecnicos']}."
        ))
