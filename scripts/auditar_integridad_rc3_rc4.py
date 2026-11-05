#!/usr/bin/env python3
"""Compara el clon RC3 inmutable con el ensayo RC4 sin escribir en MariaDB.

El programa no recibe contraseñas por argumentos, no imprime valores de filas y
abre ambas sesiones con una transacción consistente READ ONLY. El informe solo
contiene conteos, nombres técnicos, huellas SHA-256 e identificadores de
discrepancia también anonimizados.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import decimal
import hashlib
import json
import math
import os
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path


ORIGEN_CONTENEDOR = "sipres-prueba-restauracion-20261023"
DESTINO_CONTENEDOR = "sipres-rc4-ensayo-migraciones"
BASE_DATOS = "sipres_docker_curado"
DESTINO_PUERTO = "13308"
CONFIRMACION = "AUDITAR_RC3_RC4_SOLO_LECTURA"

MIGRACIONES_ESPERADAS = {
    *(f"compras.{numero:04d}" for numero in range(1, 12)),
    "sistema.0018", "sistema.0019", "sistema.0020",
    "ventas.0034", "ventas.0035",
}
TABLAS_NUEVAS_ESPERADAS = {
    "compras_asignaciondestinocontenidocompra", "compras_comparativocompra",
    "compras_conciliacioncontenidocompra", "compras_confirmacionproveedorcompra",
    "compras_cotizacionproveedor", "compras_delegacionautorizacioncompra",
    "compras_destinosolicitudcompra", "compras_documentocotizacionproveedor",
    "compras_envioordencompra", "compras_evidenciaautorizacioncompra",
    "compras_historialadquisicioncompra", "compras_historialautorizacioncompra",
    "compras_historialcotizacionproveedor", "compras_historialseleccioncompra",
    "compras_ingresoprotegidodestinocompra", "compras_ordencompra",
    "compras_pagoexternocompra", "compras_partidacotizacionproveedor",
    "compras_partidaenvioordencompra", "compras_partidaordencompra",
    "compras_partidarecepcioncompra", "compras_partidasolicitudcompra",
    "compras_proveedor", "compras_recepcioncompra",
    "compras_seleccionpropuestacompra", "compras_solicitudautorizacioncompra",
    "compras_solicitudcompra", "compras_solicitudpagocompra",
    "ventas_historialfoliocotizacion", "ventas_registrofoliocotizacion",
    "ventas_seriefoliocotizacion",
}
ROLES_COMPRAS = {
    "INSTITUCIONAL_COMPRAS_JEFE_AREA": {
        "puede_ver": True, "puede_crear": True, "puede_editar": True,
        "puede_eliminar": False, "puede_autorizar": True, "puede_enviar": True,
    },
    "INSTITUCIONAL_COMPRAS_OPERATIVO_AREA": {
        "puede_ver": True, "puede_crear": True, "puede_editar": True,
        "puede_eliminar": False, "puede_autorizar": False, "puede_enviar": False,
    },
    "INSTITUCIONAL_COMPRAS_AUXILIAR_AREA": {
        "puede_ver": True, "puede_crear": True, "puede_editar": False,
        "puede_eliminar": False, "puede_autorizar": False, "puede_enviar": False,
    },
}
JERARQUIAS_COMPRAS = {
    "INSTITUCIONAL_COMPRAS_JEFE_AREA": "JEFE_AREA",
    "INSTITUCIONAL_COMPRAS_OPERATIVO_AREA": "OPERATIVO_AREA",
    "INSTITUCIONAL_COMPRAS_AUXILIAR_AREA": "AUXILIAR_AREA",
}
NOMBRES_ROLES_COMPRAS = {
    "INSTITUCIONAL_COMPRAS_JEFE_AREA": "Compras - Jefe de área",
    "INSTITUCIONAL_COMPRAS_OPERATIVO_AREA": "Compras - Operativo de área",
    "INSTITUCIONAL_COMPRAS_AUXILIAR_AREA": "Compras - Auxiliar de área",
}
CONTEOS_INSERCIONES_ESPERADAS = {
    "sistema_rolsistema": 3,
    "sistema_permisorolmodulo": 3,
    "django_content_type": 31,
    "auth_permission": 124,
    "django_migrations": 16,
}
TABLAS_CRITICAS = {
    "auth_user", "recursos_humanos_trabajador", "ventas_cliente",
    "almacen_productoalmacen", "almacen_existenciaalmacen",
    "ventas_expedienteservicio", "ventas_cotizacion",
    "sistema_rolsistema", "sistema_permisorolmodulo",
}


class AuditoriaError(RuntimeError):
    pass


@dataclass(frozen=True)
class Columna:
    nombre: str
    tipo: str
    tipo_completo: str
    es_json: bool = False


@dataclass
class Fila:
    clave: str
    clave_sha256: str
    valores: dict
    sha256: str


def _sha(valor) -> str:
    datos = json.dumps(
        valor, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(datos).hexdigest()


def _normalizar_decimal(valor: decimal.Decimal) -> str:
    if not valor.is_finite():
        raise AuditoriaError("MariaDB devolvió un decimal no finito.")
    texto = format(valor, "f")
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto or "0"


def normalizar(valor, columna: Columna | None = None):
    if valor is None:
        return None
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, int):
        return valor
    if isinstance(valor, decimal.Decimal):
        return {"decimal": _normalizar_decimal(valor)}
    if isinstance(valor, float):
        if not math.isfinite(valor):
            raise AuditoriaError("MariaDB devolvió un flotante no finito.")
        return {"float": format(valor, ".17g")}
    if isinstance(valor, dt.datetime):
        return {"datetime": valor.isoformat(timespec="microseconds")}
    if isinstance(valor, dt.date):
        return {"date": valor.isoformat()}
    if isinstance(valor, dt.time):
        return {"time": valor.isoformat(timespec="microseconds")}
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return {"base64": base64.b64encode(bytes(valor)).decode("ascii")}
    if isinstance(valor, str):
        texto = unicodedata.normalize("NFC", valor)
        if columna and columna.es_json and texto:
            try:
                contenido = json.loads(texto, parse_float=decimal.Decimal)
                return {"json": _normalizar_json(contenido)}
            except (json.JSONDecodeError, decimal.InvalidOperation) as exc:
                raise AuditoriaError(
                    f"JSON inválido en una columna declarada como JSON: {columna.nombre}."
                ) from exc
        return texto
    raise AuditoriaError(f"Tipo de dato no normalizable: {type(valor).__name__}.")


def _normalizar_json(valor):
    if isinstance(valor, dict):
        return {str(clave): _normalizar_json(contenido) for clave, contenido in valor.items()}
    if isinstance(valor, list):
        return [_normalizar_json(contenido) for contenido in valor]
    if isinstance(valor, decimal.Decimal):
        return {"decimal": _normalizar_decimal(valor)}
    return valor


def _docker_inspect(nombre: str) -> dict:
    # Si el usuario no pertenece al grupo Docker, permitir únicamente una
    # inspección por sudo no interactivo, previa validación local con sudo -v.
    # Nunca elevar el proceso Python ni solicitar contraseñas por parámetros.
    try:
        proceso = subprocess.run(
            ["docker", "inspect", nombre], capture_output=True, text=True, check=False,
        )
    except FileNotFoundError as exc:
        raise AuditoriaError("El ejecutable docker no está disponible.") from exc
    if proceso.returncode and "permission denied" in proceso.stderr.lower():
        try:
            proceso = subprocess.run(
                ["sudo", "-n", "docker", "inspect", nombre],
                capture_output=True, text=True, check=False,
            )
        except FileNotFoundError as exc:
            raise AuditoriaError("Docker requiere sudo, pero sudo no está disponible.") from exc
        if proceso.returncode:
            raise AuditoriaError(
                "No fue posible inspeccionar Docker sin interacción. "
                "Ejecuta 'sudo -v' en tu terminal Ubuntu y vuelve a intentar."
            )
    if proceso.returncode:
        raise AuditoriaError(f"No se pudo inspeccionar el contenedor requerido: {nombre}.")
    try:
        datos = json.loads(proceso.stdout)
    except json.JSONDecodeError as exc:
        raise AuditoriaError("Docker devolvió metadatos inválidos.") from exc
    if len(datos) != 1 or datos[0].get("Name", "").lstrip("/") != nombre:
        raise AuditoriaError(f"La identidad Docker no coincide para {nombre}.")
    return datos[0]


def _puertos(inspeccion: dict) -> list[dict]:
    resultado = []
    for puerto, enlaces in (inspeccion.get("NetworkSettings", {}).get("Ports") or {}).items():
        for enlace in enlaces or []:
            resultado.append({
                "contenedor": puerto,
                "host": enlace.get("HostIp"),
                "puerto": str(enlace.get("HostPort")),
            })
    return resultado


def validar_infraestructura(origen: dict, destino: dict, volumen_origen: str, volumen_destino: str):
    for nombre, inspeccion, volumen in (
        (ORIGEN_CONTENEDOR, origen, volumen_origen),
        (DESTINO_CONTENEDOR, destino, volumen_destino),
    ):
        if not inspeccion.get("State", {}).get("Running"):
            raise AuditoriaError(f"El contenedor requerido no está activo: {nombre}.")
        if inspeccion.get("Config", {}).get("Image") != "mariadb:11.4":
            raise AuditoriaError(f"La imagen Docker no corresponde a MariaDB 11.4: {nombre}.")
        if nombre == DESTINO_CONTENEDOR and (
            inspeccion.get("Config", {}).get("Labels") or {}
        ).get("sipres.proposito") != "ensayo-rc4-aislado":
            raise AuditoriaError("El destino no tiene la etiqueta del ensayo aislado RC4.")
        montajes = [
            m for m in inspeccion.get("Mounts", [])
            if m.get("Destination") == "/var/lib/mysql"
        ]
        if len(montajes) != 1 or montajes[0].get("Type") != "volume":
            raise AuditoriaError(f"{nombre} no tiene un único volumen MariaDB verificable.")
        if montajes[0].get("Name") != volumen:
            raise AuditoriaError(f"El volumen MariaDB no coincide para {nombre}.")
    if volumen_origen == volumen_destino:
        raise AuditoriaError("Origen y destino comparten el mismo volumen MariaDB.")

    puertos_destino = _puertos(destino)
    esperado = {
        "contenedor": "3306/tcp", "host": "127.0.0.1", "puerto": DESTINO_PUERTO,
    }
    if puertos_destino != [esperado]:
        raise AuditoriaError("El destino no publica MariaDB exclusivamente en 127.0.0.1:13308.")
    if any(p["puerto"] == DESTINO_PUERTO for p in _puertos(origen)):
        raise AuditoriaError("El origen utiliza el puerto reservado para el destino RC4.")

    return {
        "origen": {
            "contenedor": ORIGEN_CONTENEDOR,
            "id_sha256": _sha(origen.get("Id", "")),
            "volumen_sha256": _sha(volumen_origen),
            "puertos": _puertos(origen),
        },
        "destino": {
            "contenedor": DESTINO_CONTENEDOR,
            "id_sha256": _sha(destino.get("Id", "")),
            "volumen_sha256": _sha(volumen_destino),
            "puertos": puertos_destino,
        },
    }


def _entorno(inspeccion: dict) -> dict:
    return dict(
        elemento.split("=", 1) for elemento in inspeccion.get("Config", {}).get("Env", [])
        if "=" in elemento
    )


def _credenciales(inspeccion: dict, sufijo: str):
    entorno = _entorno(inspeccion)
    usuario = os.environ.get(f"SIPRES_RC4_AUDIT_USER_{sufijo}")
    password = os.environ.get(f"SIPRES_RC4_AUDIT_PASSWORD_{sufijo}")
    if not usuario:
        usuario = entorno.get("MARIADB_USER") or entorno.get("MYSQL_USER") or "root"
    if password is None:
        if usuario == "root":
            password = entorno.get("MARIADB_ROOT_PASSWORD") or entorno.get("MYSQL_ROOT_PASSWORD")
        else:
            password = entorno.get("MARIADB_PASSWORD") or entorno.get("MYSQL_PASSWORD")
    if not password:
        raise AuditoriaError(
            f"No hay credenciales locales disponibles para {sufijo}; defínalas en variables de entorno privadas."
        )
    return usuario, password


def _direcciones(inspeccion: dict) -> list[str]:
    return sorted({
        red.get("IPAddress") for red in inspeccion.get("NetworkSettings", {}).get("Networks", {}).values()
        if red.get("IPAddress")
    })


def conectar_solo_lectura(inspeccion: dict, sufijo: str):
    try:
        import MySQLdb
    except ImportError as exc:
        raise AuditoriaError("Falta mysqlclient/MySQLdb en el entorno Python local.") from exc
    usuario, password = _credenciales(inspeccion, sufijo)
    errores = []
    for host in _direcciones(inspeccion):
        try:
            conexion = MySQLdb.connect(
                host=host, port=3306, user=usuario, passwd=password,
                db=BASE_DATOS, charset="utf8mb4", use_unicode=True,
                connect_timeout=5,
            )
            cursor = conexion.cursor()
            cursor.execute("SET SESSION time_zone = '+00:00'")
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
            cursor.execute("SELECT DATABASE(), @@hostname")
            base, servidor = cursor.fetchone()
            if base != BASE_DATOS:
                conexion.close()
                raise AuditoriaError(f"La conexión {sufijo} abrió una base no autorizada.")
            identificadores = {
                inspeccion.get("Config", {}).get("Hostname", ""),
                inspeccion.get("Id", "")[:12],
            }
            if servidor not in identificadores:
                conexion.close()
                raise AuditoriaError(f"La conexión SQL {sufijo} no pertenece al contenedor inspeccionado.")
            return conexion
        except AuditoriaError:
            raise
        except Exception as exc:  # El detalle puede contener datos de conexión.
            errores.append(type(exc).__name__)
    raise AuditoriaError(
        f"No fue posible abrir la sesión READ ONLY de {sufijo} ({', '.join(errores)})."
    )


def _tablas(conexion) -> list[str]:
    cursor = conexion.cursor()
    cursor.execute(
        "SELECT TABLE_NAME FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='BASE TABLE' ORDER BY TABLE_NAME",
        [BASE_DATOS],
    )
    return [fila[0] for fila in cursor.fetchall()]


def _columnas(conexion, tabla: str) -> list[Columna]:
    cursor = conexion.cursor()
    cursor.execute(
        "SELECT COLUMN_NAME, DATA_TYPE, COLUMN_TYPE FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s ORDER BY ORDINAL_POSITION",
        [BASE_DATOS, tabla],
    )
    columnas = [Columna(*fila) for fila in cursor.fetchall()]
    cursor.execute(
        "SELECT CHECK_CLAUSE FROM information_schema.CHECK_CONSTRAINTS "
        "WHERE CONSTRAINT_SCHEMA=%s AND TABLE_NAME=%s",
        [BASE_DATOS, tabla],
    )
    clausulas = " ".join(str(fila[0]).casefold() for fila in cursor.fetchall())
    resultado = []
    for columna in columnas:
        marcador = f"json_valid(`{columna.nombre.casefold()}`)"
        resultado.append(Columna(
            columna.nombre, columna.tipo, columna.tipo_completo,
            columna.tipo.casefold() == "json" or marcador in clausulas,
        ))
    return resultado


def _pk(conexion, tabla: str) -> list[str]:
    cursor = conexion.cursor()
    cursor.execute(
        "SELECT COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
        "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND CONSTRAINT_NAME='PRIMARY' "
        "ORDER BY ORDINAL_POSITION",
        [BASE_DATOS, tabla],
    )
    return [fila[0] for fila in cursor.fetchall()]


def _q(nombre: str) -> str:
    return "`" + nombre.replace("`", "``") + "`"


def leer_filas(conexion, tabla: str, columnas: list[Columna], pk: list[str]) -> dict[str, Fila]:
    if not pk:
        raise AuditoriaError(f"La tabla preexistente {tabla} no tiene clave primaria.")
    cursor = conexion.cursor()
    nombres = [columna.nombre for columna in columnas]
    cursor.execute(
        f"SELECT {', '.join(_q(n) for n in nombres)} FROM {_q(tabla)} "
        f"ORDER BY {', '.join(_q(n) for n in pk)}"
    )
    resultado = {}
    por_nombre = {columna.nombre: columna for columna in columnas}
    for datos in cursor.fetchall():
        valores = {
            nombre: normalizar(valor, por_nombre[nombre])
            for nombre, valor in zip(nombres, datos)
        }
        clave_valor = [valores[nombre] for nombre in pk]
        clave = json.dumps(clave_valor, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if clave in resultado:
            raise AuditoriaError(f"Clave primaria duplicada al leer {tabla}.")
        resultado[clave] = Fila(clave, _sha(clave_valor), valores, _sha(valores))
    return resultado


def _es_cambio_modulo_compras(tabla: str, origen: Fila, destino: Fila, diferencias: list[str]) -> bool:
    if tabla != "sistema_modulosistema" or origen.valores.get("clave") != "COMPRAS":
        return False
    if set(diferencias) - {"url_name", "actualizado_en"}:
        return False
    return (
        origen.valores.get("url_name") in (None, "")
        and destino.valores.get("url_name") == "compras:index"
        and "url_name" in diferencias
    )


def comparar_tabla(tabla: str, origen: dict[str, Fila], destino: dict[str, Fila]) -> dict:
    faltantes, modificados, cambios_esperados = [], [], []
    for clave, fila_origen in origen.items():
        fila_destino = destino.get(clave)
        if fila_destino is None:
            faltantes.append(fila_origen.clave_sha256)
            continue
        if fila_origen.sha256 == fila_destino.sha256:
            continue
        diferencias = sorted(
            nombre for nombre in fila_origen.valores
            if fila_origen.valores[nombre] != fila_destino.valores.get(nombre)
        )
        dato = {"pk_sha256": fila_origen.clave_sha256, "columnas": diferencias}
        if _es_cambio_modulo_compras(tabla, fila_origen, fila_destino, diferencias):
            cambios_esperados.append(dato)
        else:
            modificados.append(dato)
    insertados = [destino[k] for k in destino.keys() - origen.keys()]
    return {
        "filas_origen": len(origen), "filas_destino": len(destino),
        "filas_iguales": len(origen) - len(faltantes) - len(modificados) - len(cambios_esperados),
        "faltantes": faltantes, "modificados": modificados,
        "cambios_esperados": cambios_esperados,
        "insertados": insertados,
    }


def _valor(fila: Fila, nombre: str):
    return fila.valores.get(nombre)


def clasificar_inserciones(resultados: dict, filas_destino: dict) -> tuple[list, list]:
    esperadas, inesperadas = [], []
    roles_nuevos = {}
    for fila in resultados.get("sistema_rolsistema", {}).get("insertados", []):
        clave = _valor(fila, "clave")
        coincide = (
            clave in ROLES_COMPRAS
            and _valor(fila, "area") == "COMPRAS"
            and _valor(fila, "jerarquia") == JERARQUIAS_COMPRAS.get(clave)
            and _valor(fila, "nombre") == NOMBRES_ROLES_COMPRAS.get(clave)
            and bool(_valor(fila, "activo"))
        )
        if coincide:
            roles_nuevos[_valor(fila, "id")] = clave
            esperadas.append(("sistema_rolsistema", fila))
        else:
            inesperadas.append(("sistema_rolsistema", fila))

    modulo_compras = next(
        (f for f in filas_destino.get("sistema_modulosistema", {}).values() if _valor(f, "clave") == "COMPRAS"),
        None,
    )
    modulo_id = _valor(modulo_compras, "id") if modulo_compras else None
    for fila in resultados.get("sistema_permisorolmodulo", {}).get("insertados", []):
        clave_rol = roles_nuevos.get(_valor(fila, "rol_id"))
        esperado = ROLES_COMPRAS.get(clave_rol)
        coincide = bool(esperado) and _valor(fila, "modulo_id") == modulo_id
        coincide = coincide and all(bool(_valor(fila, campo)) == valor for campo, valor in esperado.items())
        coincide = coincide and all(
            not bool(valor)
            for campo, valor in fila.valores.items()
            if campo.startswith("puede_") and campo not in esperado
        )
        (esperadas if coincide else inesperadas).append(("sistema_permisorolmodulo", fila))

    ct_nuevos = {}
    for fila in resultados.get("django_content_type", {}).get("insertados", []):
        app = _valor(fila, "app_label")
        modelo = _valor(fila, "model")
        coincide = app == "compras" or (
            app == "ventas" and modelo in {
                "seriefoliocotizacion", "registrofoliocotizacion", "historialfoliocotizacion",
            }
        )
        if coincide:
            ct_nuevos[_valor(fila, "id")] = modelo
        (esperadas if coincide else inesperadas).append(("django_content_type", fila))

    for fila in resultados.get("auth_permission", {}).get("insertados", []):
        modelo = ct_nuevos.get(_valor(fila, "content_type_id"))
        codigo = _valor(fila, "codename")
        coincide = modelo and codigo in {f"{accion}_{modelo}" for accion in ("add", "change", "delete", "view")}
        (esperadas if coincide else inesperadas).append(("auth_permission", fila))

    for fila in resultados.get("django_migrations", {}).get("insertados", []):
        etiqueta = f"{_valor(fila, 'app')}.{_valor(fila, 'name').split('_', 1)[0]}"
        coincide = etiqueta in MIGRACIONES_ESPERADAS
        (esperadas if coincide else inesperadas).append(("django_migrations", fila))

    tratadas = {"sistema_rolsistema", "sistema_permisorolmodulo", "django_content_type", "auth_permission", "django_migrations"}
    for tabla, resultado in resultados.items():
        if tabla in tratadas:
            continue
        inesperadas.extend((tabla, fila) for fila in resultado.get("insertados", []))
    return esperadas, inesperadas


def _resumir_inserciones(filas: list[tuple[str, Fila]]) -> list[dict]:
    return [{"tabla": tabla, "pk_sha256": fila.clave_sha256} for tabla, fila in filas]


def validar_foraneas(conexion) -> list[dict]:
    cursor = conexion.cursor()
    cursor.execute(
        "SELECT CONSTRAINT_NAME, TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, "
        "REFERENCED_COLUMN_NAME, ORDINAL_POSITION FROM information_schema.KEY_COLUMN_USAGE "
        "WHERE TABLE_SCHEMA=%s AND REFERENCED_TABLE_NAME IS NOT NULL "
        "ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION",
        [BASE_DATOS],
    )
    grupos = {}
    for restriccion, tabla, columna, ref_tabla, ref_columna, _orden in cursor.fetchall():
        grupos.setdefault((restriccion, tabla, ref_tabla), []).append((columna, ref_columna))
    huerfanas = []
    for (restriccion, tabla, ref_tabla), pares in grupos.items():
        union = " AND ".join(f"p.{_q(ref)} = h.{_q(col)}" for col, ref in pares)
        presentes = " AND ".join(f"h.{_q(col)} IS NOT NULL" for col, _ref in pares)
        cursor.execute(
            f"SELECT COUNT(*) FROM {_q(tabla)} h LEFT JOIN {_q(ref_tabla)} p ON {union} "
            f"WHERE {presentes} AND p.{_q(pares[0][1])} IS NULL"
        )
        cantidad = int(cursor.fetchone()[0])
        if cantidad:
            huerfanas.append({
                "tabla": tabla, "restriccion": restriccion,
                "tabla_referenciada": ref_tabla, "cantidad": cantidad,
            })
    return huerfanas


def auditar(conexion_origen, conexion_destino, infraestructura: dict) -> dict:
    tablas_origen = set(_tablas(conexion_origen))
    tablas_destino = set(_tablas(conexion_destino))
    faltantes = sorted(tablas_origen - tablas_destino)
    nuevas = sorted(tablas_destino - tablas_origen)
    esquema_inesperado = faltantes or set(nuevas) != TABLAS_NUEVAS_ESPERADAS
    resultados, filas_destino = {}, {}
    errores_esquema = []
    total_comparadas = 0

    for tabla in sorted(tablas_origen & tablas_destino):
        columnas_o = {c.nombre: c for c in _columnas(conexion_origen, tabla)}
        columnas_d = {c.nombre: c for c in _columnas(conexion_destino, tabla)}
        ausentes = sorted(columnas_o.keys() - columnas_d.keys())
        if ausentes:
            errores_esquema.append({"tabla": tabla, "columnas_origen_ausentes": ausentes})
            continue
        tipos_modificados = sorted(
            nombre for nombre in columnas_o.keys() & columnas_d.keys()
            if (
                columnas_o[nombre].tipo.casefold(), columnas_o[nombre].tipo_completo.casefold()
            ) != (
                columnas_d[nombre].tipo.casefold(), columnas_d[nombre].tipo_completo.casefold()
            )
        )
        if tipos_modificados:
            errores_esquema.append({"tabla": tabla, "tipos_modificados": tipos_modificados})
        comunes = [columnas_o[n] for n in columnas_o if n in columnas_d]
        pk = _pk(conexion_origen, tabla)
        if pk != _pk(conexion_destino, tabla):
            errores_esquema.append({"tabla": tabla, "clave_primaria_modificada": True})
            continue
        origen = leer_filas(conexion_origen, tabla, comunes, pk)
        destino = leer_filas(conexion_destino, tabla, comunes, pk)
        filas_destino[tabla] = destino
        resultado = comparar_tabla(tabla, origen, destino)
        resultados[tabla] = resultado
        total_comparadas += len(origen)

    for tabla in nuevas:
        columnas = _columnas(conexion_destino, tabla)
        pk = _pk(conexion_destino, tabla)
        filas = leer_filas(conexion_destino, tabla, columnas, pk)
        if filas:
            errores_esquema.append({"tabla_nueva_con_datos": tabla, "cantidad": len(filas)})

    esperadas, inesperadas = clasificar_inserciones(resultados, filas_destino)
    conteos_esperados = {}
    for tabla, _fila in esperadas:
        conteos_esperados[tabla] = conteos_esperados.get(tabla, 0) + 1
    for tabla, cantidad in CONTEOS_INSERCIONES_ESPERADAS.items():
        if conteos_esperados.get(tabla, 0) != cantidad:
            errores_esquema.append({
                "tabla": tabla, "inserciones_esperadas": cantidad,
                "inserciones_reconocidas": conteos_esperados.get(tabla, 0),
            })
    if cambios_esperados := sum(len(r["cambios_esperados"]) for r in resultados.values()):
        if cambios_esperados != 1:
            errores_esquema.append({"cambios_modulo_compras_esperados": 1, "encontrados": cambios_esperados})
    else:
        errores_esquema.append({"cambios_modulo_compras_esperados": 1, "encontrados": 0})
    criticas_ausentes = sorted(TABLAS_CRITICAS - resultados.keys())
    if criticas_ausentes:
        errores_esquema.append({"tablas_criticas_no_comparadas": criticas_ausentes})
    huerfanas_origen = validar_foraneas(conexion_origen)
    huerfanas_destino = validar_foraneas(conexion_destino)
    diferencias = sum(
        len(r["faltantes"]) + len(r["modificados"]) for r in resultados.values()
    )
    aprobado = not any((
        esquema_inesperado, errores_esquema, diferencias, inesperadas,
        huerfanas_origen, huerfanas_destino,
    ))
    tablas_reporte = {}
    for tabla, resultado in resultados.items():
        tablas_reporte[tabla] = {
            clave: valor for clave, valor in resultado.items() if clave != "insertados"
        }
        tablas_reporte[tabla]["insertados_destino"] = len(resultado["insertados"])
    return {
        "tipo": "auditoria_integridad_rc3_rc4",
        "version": 1,
        "solo_lectura": True,
        "infraestructura": infraestructura,
        "resumen": {
            "dictamen": "APROBADO" if aprobado else "BLOQUEADO",
            "tablas_origen": len(tablas_origen), "tablas_destino": len(tablas_destino),
            "tablas_comparadas": len(resultados), "filas_preexistentes_comparadas": total_comparadas,
            "filas_modificadas_o_eliminadas": diferencias,
            "cambios_esperados": cambios_esperados,
            "inserciones_esperadas": len(esperadas),
            "inserciones_inesperadas": len(inesperadas),
            "referencias_huerfanas_origen": sum(x["cantidad"] for x in huerfanas_origen),
            "referencias_huerfanas_destino": sum(x["cantidad"] for x in huerfanas_destino),
        },
        "esquema": {
            "tablas_faltantes": faltantes, "tablas_nuevas": nuevas,
            "errores": errores_esquema,
        },
        "tablas": tablas_reporte,
        "inserciones_esperadas": _resumir_inserciones(esperadas),
        "inserciones_inesperadas": _resumir_inserciones(inesperadas),
        "referencias_huerfanas": {
            "origen": huerfanas_origen, "destino": huerfanas_destino,
        },
    }


def _escribir_privado(ruta: Path, datos: dict):
    if ruta.exists() or not ruta.parent.is_dir():
        raise AuditoriaError("La salida ya existe o su directorio no existe.")
    descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=2, sort_keys=True)
        archivo.write("\n")


def argumentos(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origen-volumen", required=True)
    parser.add_argument("--destino-volumen", required=True)
    parser.add_argument("--salida", required=True, type=Path)
    parser.add_argument("--confirmar", required=True)
    return parser.parse_args(argv)


def main(argv=None):
    opciones = argumentos(argv)
    if opciones.confirmar != CONFIRMACION:
        raise AuditoriaError(f"Se exige --confirmar {CONFIRMACION}.")
    origen_i = _docker_inspect(ORIGEN_CONTENEDOR)
    destino_i = _docker_inspect(DESTINO_CONTENEDOR)
    infraestructura = validar_infraestructura(
        origen_i, destino_i, opciones.origen_volumen, opciones.destino_volumen,
    )
    origen = destino = None
    try:
        origen = conectar_solo_lectura(origen_i, "ORIGEN")
        destino = conectar_solo_lectura(destino_i, "DESTINO")
        reporte = auditar(origen, destino, infraestructura)
        _escribir_privado(opciones.salida.expanduser().resolve(), reporte)
        print(
            f"{reporte['resumen']['dictamen']}; "
            f"tablas={reporte['resumen']['tablas_comparadas']}; "
            f"filas={reporte['resumen']['filas_preexistentes_comparadas']}; "
            f"inserciones_inesperadas={reporte['resumen']['inserciones_inesperadas']}"
        )
        return 0 if reporte["resumen"]["dictamen"] == "APROBADO" else 1
    finally:
        for conexion in (destino, origen):
            if conexion is not None:
                try:
                    conexion.rollback()
                finally:
                    conexion.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AuditoriaError as exc:
        print(f"AUDITORIA BLOQUEADA: {exc}", file=sys.stderr)
        raise SystemExit(2)
