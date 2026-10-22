"""Transferencia selectiva y reproducible hacia ``sipres_docker_curado``.

La fuente y el destino nunca se conectan entre si. La fuente exporta un
manifiesto privado (0600) y el destino, ya migrado, lo valida o simula antes
de una futura aplicacion autorizada.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, models, transaction
from django.db.models import Max

from apps.almacen.management.commands.limpiar_cctv_docker_limpio import CONTEOS_APROBADOS
from apps.core.management.commands.inventariar_clon_docker import construir_inventario


VERSION = 1
TIPO = "sipres_transferencia_institucional_curada"
BASE_ORIGEN = "sipres_docker"
BASE_DESTINO = "sipres_docker_curado"
SETTINGS_ORIGEN = "config.settings_docker"
SETTINGS_DESTINO = "config.settings_docker_curado"
CONFIRMACION = "IMPORTAR_INSTITUCIONAL_SIPRES_DOCKER_CURADO"
MANIFIESTO_PRODUCTOS = Path("datos_importacion/almacen_principal_716.json")

# Identidades institucionales estables. Se expresan con ``attname`` para que
# las claves foráneas ya estén remapeadas al consultar el destino. Las claves
# alternativas se evalúan todas: si identifican objetos distintos, la carga se
# bloquea como ambigua en vez de escoger uno silenciosamente.
CLAVES_NATURALES = {
    "contenttypes.contenttype": (("app_label", "model"),),
    "auth.permission": (("content_type_id", "codename"),),
    "auth.group": (("name",),),
    "auth.user": (("username",),),
    "direccion.empresa": (("rfc",), ("nombre_comercial", "razon_social")),
    "recursos_humanos.area": (("nombre",),),
    "recursos_humanos.puesto": (("nombre",),),
    "recursos_humanos.horariolaboral": (("nombre",),),
    "recursos_humanos.detallehorariolaboral": (("horario_id", "dia_semana"),),
    "recursos_humanos.trabajador": (
        ("clave_importacion",), ("usuario_id",), ("curp",), ("rfc",),
        ("id_biometrico",),
    ),
    "recursos_humanos.personalexterno": (
        ("usuario_id",), ("curp",),
        ("empresa_id", "area_id", "nombre", "apellido_paterno", "apellido_materno", "fecha_inicio"),
    ),
    "recursos_humanos.personaoperativa": (("clave",), ("usuario_id",),),
    "sistema.modulosistema": (("clave",),),
    "sistema.rolsistema": (("clave",),),
    "sistema.permisorolmodulo": (("rol_id", "modulo_id"),),
    "sistema.perfilusuariosistema": (("usuario_id",), ("trabajador_id",)),
    "sistema.permisousuariomodulo": (("perfil_id", "modulo_id"),),
    "almacen.categoriaalmacen": (("nombre",),),
    "almacen.unidadmedidaalmacen": (("clave",),),
    "almacen.almacenfisico": (("empresa", "nombre"),),
    "almacen.ubicacionalmacen": (("almacen_id", "nombre"),),
    "almacen.productoalmacen": (("codigo",),),
}

# Orden declarativo. Las dependencias concretas se vuelven a ordenar desde los
# metadatos antes de insertar.
MODELOS_INSTITUCIONALES = (
    "contenttypes.ContentType", "auth.Permission", "auth.Group", "auth.User",
    "direccion.Empresa",
    "recursos_humanos.Area", "recursos_humanos.Puesto", "recursos_humanos.HorarioLaboral",
    "recursos_humanos.DetalleHorarioLaboral", "recursos_humanos.Trabajador",
    "recursos_humanos.PersonalExterno", "recursos_humanos.PersonaOperativa",
    "sistema.ModuloSistema", "sistema.RolSistema", "sistema.PermisoRolModulo",
    "sistema.PerfilUsuarioSistema", "sistema.PermisoUsuarioModulo",
    "almacen.CategoriaAlmacen", "almacen.UnidadMedidaAlmacen", "almacen.AlmacenFisico",
    "almacen.UbicacionAlmacen", "almacen.ProductoAlmacen",
)

SECCIONES_BASELINE = {
    "usuarios", "perfiles", "roles", "permisos_roles", "trabajadores",
    "personal_externo", "personas_operativas", "almacenes", "ubicaciones",
    "productos_manifiesto",
}

# Estos modelos pueden contener datos autenticos, pero no son catálogos ni
# identidades inequívocas. Se reportan y quedan fuera hasta revisión humana.
MODELOS_PENDIENTES = (
    "recursos_humanos.ContratoTrabajador", "recursos_humanos.DocumentoTrabajador",
    "recursos_humanos.ResguardoTrabajador", "recursos_humanos.ResguardoColectivo",
    "recursos_humanos.SolicitudVacaciones", "recursos_humanos.IncapacidadTrabajador",
    "recursos_humanos.AsistenciaDiaria", "sistema.NotificacionSistema",
    "sistema.EntregaCredencialInicial", "sistema.EventoOperativo",
    "ventas.Cliente", "ventas.ExpedienteServicio", "ventas.Cotizacion",
    "ventas.ProductoCotizable", "ventas.PrecioProductoCotizable",
    "ventas.ClaveSAT", "ventas.CatalogoClaveSAT", "ventas.UnidadSAT",
    "ventas.ConfiguracionEnvioCotizaciones",
    "almacen.PreparacionServicioAlmacen", "almacen.ValeSalidaAlmacen",
    "almacen.DevolucionAlmacen", "almacen.PrestamoHerramientaAlmacen",
    "almacen.ExistenciaAlmacen", "almacen.MovimientoInventarioAlmacen",
)


def _es_test():
    return settings.SETTINGS_MODULE == "config.settings_test" and connection.vendor == "sqlite"


def _proteger_origen():
    if _es_test():
        return
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != SETTINGS_ORIGEN
        or str(connection.settings_dict.get("NAME")) != BASE_ORIGEN
        or str(connection.settings_dict.get("HOST")) != "db"
        or connection.vendor != "mysql"
    ):
        raise CommandError("La exportacion solo permite config.settings_docker / db / sipres_docker.")


def _proteger_destino():
    if _es_test():
        return
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != SETTINGS_DESTINO
        or str(connection.settings_dict.get("NAME")) != BASE_DESTINO
        or str(connection.settings_dict.get("HOST")) != "db_limpio"
        or connection.vendor != "mysql"
    ):
        raise CommandError("La carga solo permite config.settings_docker_curado / db_limpio / sipres_docker_curado.")


def _sha(datos):
    return hashlib.sha256(json.dumps(
        datos, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")).hexdigest()


def _escribir_privado(ruta, datos):
    if ruta.exists() or not ruta.parent.is_dir():
        raise CommandError("La salida ya existe o su directorio no existe.")
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
        archivo.write("\n")


def _leer_json(ruta, descripcion):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CommandError(f"No se pudo leer {descripcion}.") from exc


def _codigos_716():
    datos = _leer_json(Path(settings.BASE_DIR) / MANIFIESTO_PRODUCTOS, "el manifiesto de 716 productos")
    codigos = [str(x.get("codigo_interno") or "").strip() for x in datos.get("productos", [])]
    if len(codigos) != 716 or len(set(codigos)) != 716 or any(not x for x in codigos):
        raise CommandError("El manifiesto no contiene exactamente 716 codigos autenticos unicos.")
    return set(codigos)


def _claves_cctv(reporte):
    if reporte.get("auditoria") != "limpieza_cctv_docker" or reporte.get("conteos_por_modelo") != CONTEOS_APROBADOS:
        raise CommandError("La auditoria CCTV no coincide con los 160 candidatos aprobados.")
    filas = list(reporte.get("plan_limpieza_solo_diagnostico", {}).get("objetos", []))
    filas += [
        {"modelo": "almacen.ProductoAlmacen", "id": x.get("id")}
        for x in reporte.get("productos_ids_1_a_10", [])
    ]
    claves = {(x.get("modelo"), x.get("id")) for x in filas}
    if len(claves) != 160 or any(None in clave for clave in claves):
        raise CommandError("La auditoria CCTV no contiene 160 claves explicitas.")
    return claves


def _queryset_institucional(etiqueta, codigos):
    modelo = apps.get_model(etiqueta)
    if etiqueta == "almacen.ProductoAlmacen":
        return modelo._base_manager.filter(codigo__in=codigos)
    return modelo._base_manager.all()


def _valor_campo(objeto, campo):
    valor = getattr(objeto, campo.attname if campo.is_relation else campo.name)
    if isinstance(campo, models.FileField):
        return str(valor.name if valor else "")
    return valor


def _serializar_objeto(objeto):
    campos = {}
    archivos = []
    for campo in objeto._meta.concrete_fields:
        if campo.primary_key or getattr(campo, "generated", False):
            continue
        clave = campo.attname if campo.is_relation else campo.name
        valor = _valor_campo(objeto, campo)
        campos[clave] = valor
        if isinstance(campo, models.FileField) and valor:
            archivos.append({"modelo": objeto._meta.label, "id": objeto.pk, "campo": campo.name, "ruta": valor})
    m2m = {
        campo.name: list(getattr(objeto, campo.name).order_by("pk").values_list("pk", flat=True))
        for campo in objeto._meta.local_many_to_many
    }
    return {"modelo": objeto._meta.label, "pk": objeto.pk, "campos": campos, "m2m": m2m}, archivos


def _validar_manifiesto(datos):
    if (
        datos.get("version") != VERSION or datos.get("tipo") != TIPO
        or datos.get("origen") != BASE_ORIGEN or datos.get("destino_permitido") != BASE_DESTINO
        or not isinstance(datos.get("registros"), list)
    ):
        raise CommandError("El manifiesto no corresponde a la transferencia curada.")
    if datos.get("sha256_registros") != _sha(datos["registros"]):
        raise CommandError("La huella del manifiesto curado no coincide.")
    claves = [(x.get("modelo"), x.get("pk")) for x in datos["registros"]]
    if len(claves) != len(set(claves)) or any(None in x for x in claves):
        raise CommandError("El manifiesto contiene claves ausentes o duplicadas.")
    if {x.get("modelo") for x in datos["registros"]} - set(MODELOS_INSTITUCIONALES):
        raise CommandError("El manifiesto contiene modelos no autorizados.")
    if datos.get("conteos") != dict(Counter(x["modelo"] for x in datos["registros"])):
        raise CommandError("Los conteos del manifiesto no coinciden.")
    if datos.get("productos_autenticos") != 716:
        raise CommandError("El manifiesto no acredita 716 productos autenticos.")
    productos = [x for x in datos["registros"] if x["modelo"] == "almacen.ProductoAlmacen"]
    if len(productos) != 716 or {x.get("campos", {}).get("codigo") for x in productos} != _codigos_716():
        raise CommandError("Las fichas del manifiesto no coinciden con los 716 codigos autenticos.")
    excluidos = [(x.get("modelo"), x.get("id")) for x in datos.get("excluidos_cctv", [])]
    if len(excluidos) != 160 or len(set(excluidos)) != 160 or any(None in x for x in excluidos):
        raise CommandError("La lista de exclusiones CCTV no contiene 160 claves unicas.")
    if set(claves) & set(excluidos):
        raise CommandError("Un registro CCTV aparece dentro de la seleccion institucional.")


def _normalizar(valor):
    if hasattr(valor, "name"):
        valor = valor.name
    return json.loads(json.dumps(valor, cls=DjangoJSONEncoder, sort_keys=True))


def _valores_remapeados(fila, mapa_ids):
    modelo = apps.get_model(fila["modelo"])
    valores = {}
    for campo in modelo._meta.concrete_fields:
        if campo.primary_key or getattr(campo, "generated", False):
            continue
        clave = campo.attname if campo.is_relation else campo.name
        valor = fila["campos"].get(clave)
        if campo.is_relation and valor is not None:
            valor = mapa_ids.get((campo.remote_field.model._meta.label_lower, valor), valor)
        valores[clave] = campo.to_python(valor) if not campo.is_relation else valor
    return valores


def _campos_equivalencia(modelo, valores):
    """Compara datos institucionales, excluyendo marcas automáticas locales."""
    etiqueta = modelo._meta.label_lower
    if etiqueta == "contenttypes.contenttype":
        return {clave: valores[clave] for clave in ("app_label", "model")}
    if etiqueta == "auth.permission":
        return {clave: valores[clave] for clave in ("content_type_id", "codename")}
    automaticos = {
        campo.attname if campo.is_relation else campo.name
        for campo in modelo._meta.concrete_fields
        if getattr(campo, "auto_now", False) or getattr(campo, "auto_now_add", False)
    }
    return {clave: valor for clave, valor in valores.items() if clave not in automaticos}


def _lookups_naturales(modelo, valores):
    lookups = []
    for campos in CLAVES_NATURALES.get(modelo._meta.label_lower, ()):
        lookup = {campo: valores.get(campo) for campo in campos}
        if all(valor not in (None, "") for valor in lookup.values()):
            lookups.append(lookup)
    return lookups


def _resolver_natural(modelo, valores):
    """Devuelve una coincidencia única o todas las identidades ambiguas."""
    encontrados = {}
    for lookup in _lookups_naturales(modelo, valores):
        for objeto in modelo._base_manager.filter(**lookup).only("pk")[:2]:
            encontrados[objeto.pk] = objeto
    if len(encontrados) == 1:
        return next(iter(encontrados.values())), []
    if len(encontrados) > 1:
        return None, sorted(encontrados, key=str)
    return None, []


def _diferencias_semanticas(modelo, objeto, valores):
    return [
        clave for clave, esperado in _campos_equivalencia(modelo, valores).items()
        if _normalizar(getattr(objeto, clave)) != _normalizar(esperado)
    ]


def _siguiente_pk_libre(modelo, reservados, cursores):
    etiqueta = modelo._meta.label_lower
    if etiqueta not in cursores:
        maximo = modelo._base_manager.aggregate(maximo=Max("pk"))["maximo"] or 0
        cursores[etiqueta] = max([maximo, *reservados.get(etiqueta, {0})]) + 1
    while cursores[etiqueta] in reservados.setdefault(etiqueta, set()):
        cursores[etiqueta] += 1
    resultado = cursores[etiqueta]
    reservados[etiqueta].add(resultado)
    cursores[etiqueta] += 1
    return resultado


def _preparar_plan(registros):
    """Resuelve el manifiesto completo sin escribir y agrega los conflictos."""
    orden = _orden_registros(registros)
    mapa_ids, acciones, conflictos = {}, [], []
    cursores = {}
    reservados = {}
    claves_manifiesto = {
        (fila["modelo"].casefold(), fila["pk"]) for fila in registros
    }
    for fila in registros:
        etiqueta = fila["modelo"].casefold()
        reservados.setdefault(etiqueta, set()).add(fila["pk"])

    for fila in orden:
        modelo = apps.get_model(fila["modelo"])
        etiqueta = modelo._meta.label_lower
        valores = _valores_remapeados(fila, mapa_ids)
        existente, ambiguos = _resolver_natural(modelo, valores)
        if ambiguos:
            conflictos.append(
                f"{fila['modelo']} origen={fila['pk']}: claves naturales ambiguas en destino {ambiguos}"
            )
            # Se conserva un mapa provisional únicamente para poder descubrir
            # otros conflictos en el resto del manifiesto.
            mapa_ids[(etiqueta, fila["pk"])] = ambiguos[0]
            continue

        if existente is not None:
            diferencias = _diferencias_semanticas(modelo, existente, valores)
            if diferencias:
                conflictos.append(
                    f"{fila['modelo']} origen={fila['pk']} destino={existente.pk}: "
                    f"misma clave natural con datos distintos ({', '.join(diferencias)})"
                )
            mapa_ids[(etiqueta, fila["pk"])] = existente.pk
            acciones.append(("reutilizar", fila, valores, existente.pk))
            continue

        ocupado = modelo._base_manager.filter(pk=fila["pk"]).first()
        if ocupado is None:
            destino_pk = fila["pk"]
        elif not _diferencias_semanticas(modelo, ocupado, valores):
            destino_pk = ocupado.pk
            mapa_ids[(etiqueta, fila["pk"])] = destino_pk
            acciones.append(("reutilizar", fila, valores, destino_pk))
            continue
        else:
            destino_pk = _siguiente_pk_libre(modelo, reservados, cursores)
        mapa_ids[(etiqueta, fila["pk"])] = destino_pk
        acciones.append(("crear", fila, valores, destino_pk))

    # Toda FK interna debe haber quedado remapeada. Esto detecta dependencias
    # que no pudieron resolverse a causa de una ambigüedad anterior.
    for fila in registros:
        modelo = apps.get_model(fila["modelo"])
        for campo in modelo._meta.concrete_fields:
            if not isinstance(campo, (models.ForeignKey, models.OneToOneField)):
                continue
            origen_fk = fila["campos"].get(campo.attname)
            clave = (campo.remote_field.model._meta.label_lower, origen_fk)
            if origen_fk is not None and clave in claves_manifiesto and clave not in mapa_ids:
                conflictos.append(
                    f"{fila['modelo']} origen={fila['pk']}: FK {campo.name} no pudo remapearse"
                )

    return orden, mapa_ids, acciones, conflictos


def _diagnosticar_m2m(registros, mapa_ids, acciones):
    conflictos = []
    reutilizados = {
        (fila["modelo"].casefold(), fila["pk"]): destino_pk
        for accion, fila, _valores, destino_pk in acciones if accion == "reutilizar"
    }
    claves_manifiesto = {
        (fila["modelo"].casefold(), fila["pk"]) for fila in registros
    }
    for fila in registros:
        modelo = apps.get_model(fila["modelo"])
        clave_origen = (modelo._meta.label_lower, fila["pk"])
        destino_origen = mapa_ids.get(clave_origen)
        if destino_origen is None:
            continue
        for nombre, ids in fila.get("m2m", {}).items():
            campo = modelo._meta.get_field(nombre)
            destino_modelo = campo.remote_field.model
            ids_destino = set()
            for pk in ids:
                clave = (destino_modelo._meta.label_lower, pk)
                destino_pk = mapa_ids.get(clave)
                if destino_pk is None:
                    if clave in claves_manifiesto or not destino_modelo._base_manager.filter(pk=pk).exists():
                        conflictos.append(
                            f"{fila['modelo']} origen={fila['pk']}: M2M {nombre} referencia {pk} sin resolver"
                        )
                        continue
                    destino_pk = pk
                ids_destino.add(destino_pk)
            if clave_origen in reutilizados:
                existente = set(
                    getattr(modelo._base_manager.get(pk=destino_origen), nombre)
                    .values_list("pk", flat=True)
                )
                if existente and existente != ids_destino:
                    conflictos.append(
                        f"{fila['modelo']} origen={fila['pk']}: M2M {nombre} difiere "
                        f"(destino={sorted(existente)}, origen_remapeado={sorted(ids_destino)})"
                    )
    return conflictos


def _validar_equivalencia_completa(registros, mapa_ids):
    errores = []
    for fila in registros:
        modelo = apps.get_model(fila["modelo"])
        destino_pk = mapa_ids.get((modelo._meta.label_lower, fila["pk"]))
        objeto = modelo._base_manager.filter(pk=destino_pk).first()
        if objeto is None:
            errores.append(f"{fila['modelo']} origen={fila['pk']}: destino ausente")
            continue
        valores = _valores_remapeados(fila, mapa_ids)
        diferencias = _diferencias_semanticas(modelo, objeto, valores)
        if diferencias:
            errores.append(
                f"{fila['modelo']} origen={fila['pk']}: difiere ({', '.join(diferencias)})"
            )
        for nombre, ids in fila.get("m2m", {}).items():
            campo = modelo._meta.get_field(nombre)
            esperados = {
                mapa_ids.get((campo.remote_field.model._meta.label_lower, pk), pk)
                for pk in ids
            }
            actuales = set(getattr(objeto, nombre).values_list("pk", flat=True))
            if actuales != esperados:
                errores.append(f"{fila['modelo']} origen={fila['pk']}: M2M {nombre} difiere")
    if errores:
        raise CommandError(
            f"La verificacion semantica encontro {len(errores)} diferencias:\n- "
            + "\n- ".join(errores)
        )


def _orden_registros(registros):
    por_clave = {(x["modelo"].casefold(), x["pk"]): x for x in registros}
    dependencias = {clave: set() for clave in por_clave}
    for clave, fila in por_clave.items():
        modelo = apps.get_model(fila["modelo"])
        for campo in modelo._meta.concrete_fields:
            if not isinstance(campo, (models.ForeignKey, models.OneToOneField)):
                continue
            destino_id = fila["campos"].get(campo.attname)
            destino = (campo.remote_field.model._meta.label_lower, destino_id)
            if destino_id is not None and destino in por_clave and destino != clave:
                dependencias[clave].add(destino)
    orden = []
    while dependencias:
        libres = sorted((k for k, deps in dependencias.items() if not deps), key=lambda x: (x[0], str(x[1])))
        if not libres:
            raise CommandError("El manifiesto contiene un ciclo de claves foraneas que requiere revision.")
        for clave in libres:
            orden.append(por_clave[clave]); dependencias.pop(clave)
        for deps in dependencias.values():
            deps.difference_update(libres)
    return orden


class Command(BaseCommand):
    help = "Exporta/valida/simula datos institucionales para sipres_docker_curado."

    def add_arguments(self, parser):
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--exportar", metavar="ARCHIVO")
        modo.add_argument("--validar", metavar="ARCHIVO")
        modo.add_argument("--dry-run", metavar="ARCHIVO")
        modo.add_argument("--aplicar", metavar="ARCHIVO")
        parser.add_argument("--auditoria-cctv")
        parser.add_argument("--baseline-json")
        parser.add_argument("--media-root")
        parser.add_argument("--confirmar", default="")

    def handle(self, *args, **opciones):
        if opciones.get("exportar"):
            _proteger_origen()
            if not opciones.get("auditoria_cctv"):
                raise CommandError("La exportacion exige la auditoria CCTV aprobada.")
            return self.exportar(
                Path(opciones["exportar"]).expanduser().resolve(),
                _leer_json(opciones["auditoria_cctv"], "la auditoria CCTV"),
            )
        ruta = Path(opciones.get("validar") or opciones.get("dry_run") or opciones.get("aplicar")).expanduser().resolve()
        datos = _leer_json(ruta, "el manifiesto curado")
        _validar_manifiesto(datos)
        if opciones.get("validar"):
            self.stdout.write(self.style.SUCCESS(self._resumen("VALIDO", datos)))
            return
        _proteger_destino()
        aplicar = bool(opciones.get("aplicar"))
        if aplicar and opciones.get("confirmar") != CONFIRMACION:
            raise CommandError(f"Para aplicar se exige --confirmar {CONFIRMACION}.")
        if not opciones.get("baseline_json"):
            raise CommandError("La simulacion/carga exige el baseline institucional aprobado.")
        return self.cargar(datos, opciones, aplicar)

    def exportar(self, ruta, auditoria):
        claves_cctv = _claves_cctv(auditoria)
        codigos = _codigos_716()
        registros, archivos = [], []
        for etiqueta in MODELOS_INSTITUCIONALES:
            for objeto in _queryset_institucional(etiqueta, codigos).order_by("pk"):
                if (etiqueta, objeto.pk) in claves_cctv:
                    continue
                fila, media = _serializar_objeto(objeto)
                registros.append(fila); archivos.extend(media)
        productos = [x for x in registros if x["modelo"] == "almacen.ProductoAlmacen"]
        if len(productos) != 716 or {x["campos"]["codigo"] for x in productos} != codigos:
            raise CommandError("La fuente no contiene intactos los 716 productos autorizados.")
        pendientes = []
        for etiqueta in MODELOS_PENDIENTES:
            modelo = apps.get_model(etiqueta)
            ids = set(modelo._base_manager.values_list("pk", flat=True))
            ids_cctv = {pk for m, pk in claves_cctv if m == etiqueta}
            ids_pendientes = sorted(ids - ids_cctv, key=str)
            pendientes.append({
                "modelo": etiqueta, "total_origen": len(ids),
                "cctv_conocidos": len(ids & ids_cctv),
                "pendientes_revision": len(ids_pendientes),
                "ids_pendientes": ids_pendientes,
            })
        datos = {
            "version": VERSION, "tipo": TIPO, "origen": BASE_ORIGEN,
            "destino_permitido": BASE_DESTINO, "registros": registros,
            "conteos": dict(Counter(x["modelo"] for x in registros)),
            "productos_autenticos": 716,
            "excluidos_cctv": [{"modelo": m, "id": pk} for m, pk in sorted(claves_cctv)],
            "pendientes_revision": pendientes, "archivos_institucionales": archivos,
        }
        datos["sha256_registros"] = _sha(registros)
        _validar_manifiesto(datos)
        _escribir_privado(ruta, datos)
        self.stdout.write(self.style.SUCCESS(self._resumen("EXPORTADO", datos)))

    @transaction.atomic
    def cargar(self, datos, opciones, aplicar):
        media_root = Path(opciones["media_root"]).resolve() if opciones.get("media_root") else None
        faltantes_media = [
            x["ruta"] for x in datos.get("archivos_institucionales", [])
            if media_root is None or not (media_root / x["ruta"]).is_file()
        ]
        if aplicar and faltantes_media:
            raise CommandError("Faltan archivos institucionales en el almacenamiento privado curado.")
        creados, existentes = Counter(), Counter()
        orden, mapa_ids, acciones, conflictos = _preparar_plan(datos["registros"])
        conflictos.extend(_diagnosticar_m2m(datos["registros"], mapa_ids, acciones))
        if conflictos:
            raise CommandError(
                f"Transferencia bloqueada: se detectaron {len(conflictos)} conflictos en el manifiesto completo:\n- "
                + "\n- ".join(conflictos)
            )

        acciones_por_clave = {
            (fila["modelo"].casefold(), fila["pk"]): (accion, valores, destino_pk)
            for accion, fila, valores, destino_pk in acciones
        }
        remapeos_pk = 0
        for fila in orden:
            modelo = apps.get_model(fila["modelo"])
            accion, valores, destino_pk = acciones_por_clave[(modelo._meta.label_lower, fila["pk"])]
            if destino_pk != fila["pk"]:
                remapeos_pk += 1
            if accion == "reutilizar":
                existentes[fila["modelo"]] += 1
                continue
            modelo._base_manager.bulk_create([modelo(pk=destino_pk, **valores)])
            modelo._base_manager.filter(pk=destino_pk).update(**valores)
            creados[fila["modelo"]] += 1
        # Las tablas M2M se escriben directamente para evitar señales y conservar
        # exactamente las asociaciones exportadas.
        for fila in datos["registros"]:
            modelo = apps.get_model(fila["modelo"])
            origen_pk = mapa_ids[(modelo._meta.label_lower, fila["pk"])]
            origen = modelo._base_manager.get(pk=origen_pk)
            for nombre, ids in fila.get("m2m", {}).items():
                campo = modelo._meta.get_field(nombre)
                through = campo.remote_field.through
                fks = [f for f in through._meta.concrete_fields if isinstance(f, models.ForeignKey)]
                if len(fks) != 2:
                    raise CommandError(f"M2M no transferible automaticamente: {through._meta.label}.")
                origen_fk = next((f for f in fks if f.remote_field.model == modelo), None)
                destino_fk = next((f for f in fks if f is not origen_fk), None)
                if origen_fk is None or destino_fk is None:
                    raise CommandError(f"M2M sin extremos inequívocos: {through._meta.label}.")
                ids_destino = {
                    mapa_ids.get((destino_fk.remote_field.model._meta.label_lower, pk), pk)
                    for pk in ids
                }
                existente = set(getattr(origen, nombre).values_list("pk", flat=True))
                if existente and existente != ids_destino:
                    raise CommandError(f"M2M preexistente difiere: {fila['modelo']}.{nombre}.")
                nuevos = [
                    through(**{origen_fk.attname: origen.pk, destino_fk.attname: pk})
                    for pk in ids_destino if pk not in existente
                ]
                through._base_manager.bulk_create(nuevos, ignore_conflicts=False)

        _validar_equivalencia_completa(datos["registros"], mapa_ids)

        baseline = _leer_json(opciones["baseline_json"], "el baseline aprobado")
        inventario = construir_inventario()
        if not SECCIONES_BASELINE.issubset(baseline.get("secciones", {})):
            raise CommandError("El baseline no contiene todas las secciones institucionales requeridas.")
        # Las PK pueden diferir legítimamente por datos iniciales creados por
        # migraciones. La equivalencia fila/M2M ya se comprobó arriba; el
        # baseline conserva aquí su función de controlar conteos y alcance.
        diferentes = [
            n for n in sorted(SECCIONES_BASELINE)
            if inventario.get("secciones", {}).get(n, {}).get("cantidad")
            != baseline["secciones"][n].get("cantidad")
        ]
        if diferentes or not inventario.get("valido"):
            raise CommandError("La carga simulada no reproduce el baseline institucional: " + ", ".join(diferentes))
        if not aplicar:
            transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(
            f"{'APLICACION' if aplicar else 'SIMULACION'} correcta; nuevos={sum(creados.values())}; "
            f"preexistentes={sum(existentes.values())}; remapeos_pk={remapeos_pk}; "
            f"media_pendiente={len(faltantes_media)}"
        ))

    @staticmethod
    def _resumen(estado, datos):
        return (
            f"{estado}; registros={len(datos['registros'])}; modelos={len(datos['conteos'])}; "
            f"productos={datos['productos_autenticos']}; excluidos_cctv={len(datos['excluidos_cctv'])}; "
            f"pendientes={sum(x['pendientes_revision'] for x in datos['pendientes_revision'])}"
        )
