import json
import hashlib
import os
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.files.storage import default_storage
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone


VERSION = 2
BASES_PROTEGIDAS = {"db_sipres", "sipres_piloto"}

# Cada registro se identifica por claves naturales. Los ids nunca viajan al destino.
ESPECIFICACIONES = {
    "empresas": ("direccion.Empresa", ("nombre_comercial",), (
        "nombre_comercial", "razon_social", "rfc", "domicilio_fiscal",
        "representante_legal", "lugar_firma", "activa", "organigrama_pdf",
    )),
    "areas": ("recursos_humanos.Area", ("nombre",), (
        "nombre", "descripcion", "activa", "area_sistema",
    )),
    "puestos": ("recursos_humanos.Puesto", ("nombre",), (
        "nombre", "descripcion", "activo", "jerarquia_sistema",
    )),
    "horarios": ("recursos_humanos.HorarioLaboral", ("nombre",), (
        "nombre", "descripcion", "activo",
    )),
    "modulos": ("sistema.ModuloSistema", ("clave",), (
        "clave", "nombre", "icono", "url_name", "orden", "activo",
    )),
    "roles": ("sistema.RolSistema", ("clave",), (
        "clave", "area", "jerarquia", "nombre", "descripcion", "activo",
    )),
    "categorias": ("almacen.CategoriaAlmacen", ("nombre",), (
        "nombre", "descripcion", "activo",
    )),
    "unidades": ("almacen.UnidadMedidaAlmacen", ("clave",), (
        "clave", "nombre", "descripcion", "activo",
    )),
    "almacenes": ("almacen.AlmacenFisico", ("empresa", "nombre"), (
        "empresa", "nombre", "descripcion", "activo",
    )),
    "configuraciones_envio": ("ventas.ConfiguracionEnvioCotizaciones", ("nombre",), (
        "nombre", "activo", "modo_correo", "nombre_remitente", "correo_remitente",
        "correo_respuesta", "asunto_correo", "mensaje_correo", "adjuntar_pdf_cliente",
        "codigo_pais_whatsapp", "mensaje_whatsapp", "observaciones",
    )),
    "salarios_contractuales": (
        "direccion.ConfiguracionSalarioContractual", ("nombre", "vigencia_inicio"), (
            "nombre", "monto_diario", "vigencia_inicio", "vigencia_fin",
            "fundamento_observaciones", "activa",
        ),
    ),
    "salarios_minimos": ("direccion.SalarioMinimoGeneral", ("anio",), (
        "anio", "monto_diario", "vigencia_inicio", "vigencia_fin",
        "fuente_referencia", "observaciones", "activo",
    )),
}

GRUPOS = {
    "empresas": {"empresas"},
    "rrhh": {"areas", "puestos", "horarios", "detalles_horario"},
    "sistema": {"modulos", "roles", "permisos_roles"},
    "almacen": {"categorias", "unidades", "almacenes", "ubicaciones"},
    "institucional": {
        "configuraciones_envio", "plantillas_rrhh", "salarios_contractuales",
        "salarios_minimos",
    },
}

ESQUEMAS_RELACIONES = {
    "detalles_horario": {
        "horario__nombre", "dia_semana", "labora", "hora_entrada", "hora_salida",
    },
    "permisos_roles": {
        "rol__clave", "modulo__clave", "puede_ver",
        "puede_crear", "puede_editar", "puede_eliminar", "puede_autorizar",
        "puede_enviar", "puede_registrar_entrada_manual", "puede_ver_logs_operativos",
    },
    "ubicaciones": {
        "almacen__empresa", "almacen__nombre", "nombre", "codigo", "descripcion",
        "tipo_ubicacion", "rack", "espacio", "nivel", "cara", "activo",
    },
    "plantillas_rrhh": {
        "empresa__nombre_comercial", "nombre", "tipo_documento", "archivo",
        "descripcion", "activa", "es_predeterminada", "variables_detectadas",
    },
}


def huella_datos(datos):
    serializado = json.dumps(
        datos, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serializado).hexdigest()


def nombre_base():
    return str(settings.DATABASES["default"]["NAME"]).strip()


def base_temporal():
    db = settings.DATABASES["default"]
    return db["ENGINE"].endswith("sqlite3") and (
        "settings_test" in settings.SETTINGS_MODULE
        or db["NAME"] == ":memory:"
        or str(db["NAME"]).startswith(("/tmp/", "file:memorydb_"))
    )


def escribir_exclusivo(ruta, datos):
    if ruta.exists():
        raise CommandError("El archivo ya existe; no se sobrescribió.")
    if not ruta.parent.is_dir():
        raise CommandError("El directorio de destino no existe.")
    descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
        archivo.write("\n")


class Command(BaseCommand):
    help = "Transfiere solo catálogos autorizados hacia una instalación GDS limpia."

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--exportar", metavar="ARCHIVO")
        grupo.add_argument("--validar", metavar="ARCHIVO")
        grupo.add_argument("--dry-run", metavar="ARCHIVO")
        grupo.add_argument("--aplicar", metavar="ARCHIVO")
        parser.add_argument("--secciones", default=",".join(sorted(GRUPOS)))

    def handle(self, *args, **opciones):
        if opciones["exportar"]:
            grupos = {x.strip() for x in opciones["secciones"].split(",") if x.strip()}
            if not grupos or grupos - set(GRUPOS):
                raise CommandError("--secciones contiene valores no permitidos.")
            return self.exportar(Path(opciones["exportar"]).expanduser().resolve(), grupos)
        ruta = Path(
            opciones["validar"] or opciones["dry_run"] or opciones["aplicar"]
        ).expanduser().resolve()
        datos = self.leer(ruta)
        self.validar(datos)
        if opciones["validar"]:
            return self.mostrar_resumen("Validación", datos)
        self.proteger_destino()
        return self.cargar(datos, simulacion=bool(opciones["dry_run"]))

    def proteger_destino(self):
        actual = nombre_base().casefold()
        if actual in BASES_PROTEGIDAS:
            raise CommandError(f"Se rechazó la escritura sobre la base protegida {nombre_base()}.")
        if actual != "sipres_gds_limpio" and not base_temporal():
            raise CommandError("El destino no es sipres_gds_limpio ni una base temporal de tests.")

    def exportar(self, ruta, grupos):
        origen = "settings_test" if base_temporal() else nombre_base()
        if origen.casefold() not in BASES_PROTEGIDAS and not base_temporal():
            raise CommandError("La fuente no es una base SiPREs autorizada para lectura.")
        nombres = set().union(*(GRUPOS[grupo] for grupo in grupos))
        contenido = {}
        for nombre in sorted(nombres & set(ESPECIFICACIONES)):
            etiqueta, _, campos = ESPECIFICACIONES[nombre]
            contenido[nombre] = list(apps.get_model(etiqueta).objects.order_by(*ESPECIFICACIONES[nombre][1]).values(*campos))
        if "detalles_horario" in nombres:
            Detalle = apps.get_model("recursos_humanos.DetalleHorarioLaboral")
            contenido["detalles_horario"] = list(Detalle.objects.order_by("horario__nombre", "dia_semana").values(
                "horario__nombre", "dia_semana", "labora", "hora_entrada", "hora_salida"
            ))
        if "permisos_roles" in nombres:
            Permiso = apps.get_model("sistema.PermisoRolModulo")
            contenido["permisos_roles"] = list(Permiso.objects.order_by("rol__clave", "modulo__clave").values(
                "rol__clave", "modulo__clave", "puede_ver", "puede_crear",
                "puede_editar", "puede_eliminar", "puede_autorizar", "puede_enviar",
                "puede_registrar_entrada_manual", "puede_ver_logs_operativos",
            ))
        if "ubicaciones" in nombres:
            Ubicacion = apps.get_model("almacen.UbicacionAlmacen")
            contenido["ubicaciones"] = list(Ubicacion.objects.order_by("almacen__empresa", "almacen__nombre", "nombre").values(
                "almacen__empresa", "almacen__nombre", "nombre", "codigo", "descripcion",
                "tipo_ubicacion", "rack", "espacio", "nivel", "cara", "activo",
            ))
        if "plantillas_rrhh" in nombres:
            Plantilla = apps.get_model("recursos_humanos.PlantillaDocumento")
            contenido["plantillas_rrhh"] = list(Plantilla.objects.order_by("empresa__nombre_comercial", "tipo_documento", "nombre").values(
                "empresa__nombre_comercial", "nombre", "tipo_documento", "archivo", "descripcion",
                "activa", "es_predeterminada", "variables_detectadas",
            ))
        manifiesto = {
            "version": VERSION,
            "tipo": "catalogos_instalacion_gds",
            "origen": origen,
            "generado_en": timezone.now(),
            "incluye_operaciones": False,
            "secciones": sorted(grupos),
            "datos": contenido,
            "conteos": {clave: len(filas) for clave, filas in contenido.items()},
            "sha256_datos": huella_datos(contenido),
        }
        escribir_exclusivo(ruta, manifiesto)
        self.mostrar_resumen("Exportación", manifiesto)

    @staticmethod
    def leer(ruta):
        if not ruta.is_file():
            raise CommandError("No se encontró el manifiesto.")
        try:
            return json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError("El manifiesto no es JSON válido.") from exc

    @staticmethod
    def validar(datos):
        if (
            datos.get("version") != VERSION
            or datos.get("tipo") != "catalogos_instalacion_gds"
            or datos.get("incluye_operaciones") is not False
            or not isinstance(datos.get("datos"), dict)
        ):
            raise CommandError("El manifiesto no corresponde al formato autorizado.")
        origen = str(datos.get("origen", "")).casefold()
        if origen not in BASES_PROTEGIDAS | {"settings_test"}:
            raise CommandError("El origen del manifiesto no está autorizado.")
        grupos = datos.get("secciones")
        if not isinstance(grupos, list) or not grupos or set(grupos) - set(GRUPOS):
            raise CommandError("Las secciones del manifiesto no están autorizadas.")
        esperadas = set().union(*(GRUPOS[grupo] for grupo in grupos))
        if set(datos["datos"]) != esperadas:
            raise CommandError("El contenido no coincide con las secciones declaradas.")
        esquemas = {
            nombre: set(campos)
            for nombre, (_, _, campos) in ESPECIFICACIONES.items()
        } | ESQUEMAS_RELACIONES
        for nombre, filas in datos["datos"].items():
            if not isinstance(filas, list):
                raise CommandError(f"{nombre}: el contenido debe ser una lista.")
            if any(not isinstance(fila, dict) or set(fila) != esquemas[nombre] for fila in filas):
                raise CommandError(f"{nombre}: campos no autorizados o incompletos.")
        calculados = {clave: len(filas) for clave, filas in datos["datos"].items()}
        if datos.get("conteos") != calculados:
            raise CommandError("Los conteos del manifiesto no coinciden con su contenido.")
        if datos.get("sha256_datos") != huella_datos(datos["datos"]):
            raise CommandError("La huella del manifiesto no coincide con su contenido.")

    @transaction.atomic
    def cargar(self, datos, simulacion):
        d = datos["datos"]
        self.validar_archivos_institucionales(d)
        for nombre in (
            "empresas", "areas", "puestos", "horarios", "modulos", "roles",
            "categorias", "unidades", "almacenes", "configuraciones_envio",
            "salarios_contractuales", "salarios_minimos",
        ):
            for fila in d.get(nombre, []):
                self.cargar_simple(nombre, fila)
        self.cargar_relaciones(d)
        if simulacion:
            transaction.set_rollback(True)
        self.mostrar_resumen("Simulación" if simulacion else "Carga", datos)

    @staticmethod
    def cargar_simple(nombre, fila):
        etiqueta, claves, campos = ESPECIFICACIONES[nombre]
        Modelo = apps.get_model(etiqueta)
        lookup = {campo: fila.get(campo) for campo in claves}
        if any(valor in (None, "") for valor in lookup.values()):
            raise CommandError(f"{nombre}: falta una clave natural.")
        valores = {campo: fila.get(campo) for campo in campos if campo not in claves}
        encontrados = Modelo.objects.filter(**lookup)
        if encontrados.count() > 1:
            raise CommandError(f"{etiqueta}: la clave natural no es unívoca en el destino.")
        objeto = encontrados.first()
        if objeto:
            diferencias = [
                campo for campo, valor in valores.items()
                if Command.normalizar(getattr(objeto, campo)) != Command.normalizar(valor)
            ]
            if diferencias:
                raise CommandError(f"{etiqueta} existente difiere en {', '.join(diferencias)}.")
            return objeto
        return Modelo.objects.create(**lookup, **valores)

    def cargar_relaciones(self, d):
        Horario = apps.get_model("recursos_humanos.HorarioLaboral")
        Detalle = apps.get_model("recursos_humanos.DetalleHorarioLaboral")
        for fila in d.get("detalles_horario", []):
            horario = Horario.objects.get(nombre=fila["horario__nombre"])
            self.asegurar(Detalle, {"horario": horario, "dia_semana": fila["dia_semana"]}, {
                k: fila.get(k) for k in ("labora", "hora_entrada", "hora_salida")
            })
        Rol = apps.get_model("sistema.RolSistema")
        Modulo = apps.get_model("sistema.ModuloSistema")
        Permiso = apps.get_model("sistema.PermisoRolModulo")
        for fila in d.get("permisos_roles", []):
            rol = Rol.objects.get(clave=fila["rol__clave"])
            modulo = Modulo.objects.get(clave=fila["modulo__clave"])
            campos = [k for k in fila if k.startswith("puede_")]
            self.asegurar(Permiso, {"rol": rol, "modulo": modulo}, {k: bool(fila[k]) for k in campos})
        Almacen = apps.get_model("almacen.AlmacenFisico")
        Ubicacion = apps.get_model("almacen.UbicacionAlmacen")
        for fila in d.get("ubicaciones", []):
            almacen = Almacen.objects.get(empresa=fila["almacen__empresa"], nombre=fila["almacen__nombre"])
            valores = {k: fila.get(k) for k in ("codigo", "descripcion", "tipo_ubicacion", "rack", "espacio", "nivel", "cara", "activo")}
            self.asegurar(Ubicacion, {"almacen": almacen, "nombre": fila["nombre"]}, valores)
        Empresa = apps.get_model("direccion.Empresa")
        Plantilla = apps.get_model("recursos_humanos.PlantillaDocumento")
        for fila in d.get("plantillas_rrhh", []):
            empresa = Empresa.objects.get(nombre_comercial=fila["empresa__nombre_comercial"])
            lookup = {"empresa": empresa, "tipo_documento": fila["tipo_documento"], "nombre": fila["nombre"]}
            valores = {k: fila.get(k) for k in ("archivo", "descripcion", "activa", "es_predeterminada", "variables_detectadas")}
            self.asegurar(Plantilla, lookup, valores)

    @staticmethod
    def asegurar(Modelo, lookup, valores):
        encontrados = Modelo.objects.filter(**lookup)
        if encontrados.count() > 1:
            raise CommandError(f"{Modelo._meta.label}: la clave natural no es unívoca.")
        objeto = encontrados.first()
        if objeto:
            diferencias = [
                k for k, v in valores.items()
                if Command.normalizar(getattr(objeto, k)) != Command.normalizar(v)
            ]
            if diferencias:
                raise CommandError(f"{Modelo._meta.label} existente difiere en {', '.join(diferencias)}.")
            return objeto
        return Modelo.objects.create(**lookup, **valores)

    @staticmethod
    def normalizar(valor):
        # FieldFile se compara por su nombre relativo, nunca abriendo el archivo.
        if hasattr(valor, "name"):
            return str(valor)
        return json.loads(json.dumps(valor, cls=DjangoJSONEncoder))

    @staticmethod
    def validar_archivos_institucionales(datos):
        rutas = [
            fila.get("organigrama_pdf") for fila in datos.get("empresas", [])
        ] + [
            fila.get("archivo") for fila in datos.get("plantillas_rrhh", [])
        ]
        faltantes = [ruta for ruta in rutas if ruta and not default_storage.exists(ruta)]
        if faltantes:
            raise CommandError(
                "Faltan archivos institucionales en el almacenamiento privado del destino; "
                "no se cargaron referencias rotas."
            )

    def mostrar_resumen(self, titulo, datos):
        detalle = ", ".join(f"{k}={v}" for k, v in sorted(datos["conteos"].items()))
        self.stdout.write(self.style.SUCCESS(f"{titulo} correcta; origen={datos['origen']}; {detalle}"))
