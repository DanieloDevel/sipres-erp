"""Importa el inventario inicial autorizado para la preparación de Nephos.

El Excel nunca se copia al repositorio. La operación exige su SHA-256, valida
las 716 fichas contra el catálogo restaurado y registra cada saldo mediante el
servicio auditable e idempotente de entradas manuales.
"""
from __future__ import annotations

import hashlib
import os
import unicodedata
import uuid
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from openpyxl import load_workbook

from apps.almacen.models import (
    AlmacenFisico, ExistenciaAlmacen, MovimientoInventarioAlmacen,
    ProductoAlmacen, UbicacionAlmacen,
)
from apps.almacen.services.entradas_inventario import registrar_entrada_manual


CONFIRMACION = "IMPORTAR_INVENTARIO_INICIAL_NEPHOS_716"
PENDIENTE = "se da de alta existencias aparte"
COLUMNAS = {
    "Código intero", "Codigo de barras", "Nombre corto", "Descripcion",
    "Marca", "Modelo", "No. De Serie", "Categoría", "Unidad", "Ubicacion",
    "Rack", "Espacio", "Tipo control", "Cantidad actual",
}


def _normalizar(valor):
    texto = "".join(
        c for c in unicodedata.normalize("NFKD", str(valor or ""))
        if not unicodedata.combining(c)
    )
    return " ".join(texto.casefold().split())


def _marcador(valor):
    texto = str(valor or "").strip()
    return "" if _normalizar(texto) in {"s/m", "s/n", "s/c", "n/a"} else texto


def _cantidad(valor):
    try:
        numero = Decimal(str(valor))
        cuantizado = numero.quantize(Decimal("0.001"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise CommandError(f"Cantidad inválida: {valor!r}.") from exc
    if not numero.is_finite() or numero <= 0 or numero != cuantizado:
        raise CommandError(f"Cantidad no positiva o con más de tres decimales: {valor!r}.")
    if numero >= Decimal("10000000000"):
        raise CommandError(f"Cantidad fuera del rango de inventario: {valor!r}.")
    return cuantizado


def _base_segura(escritura):
    if connection.vendor != "mysql":
        raise CommandError("La preparación definitiva exige MariaDB.")
    if not escritura:
        return
    nombre = str(connection.settings_dict.get("NAME"))
    host = str(connection.settings_dict.get("HOST"))
    laboratorio_efimero = (
        os.environ.get("SIPRES_ALLOW_EPHEMERAL_MIGRATION_TEST") == "YES"
        and nombre.startswith("sipres_release_audit")
        and host.startswith("/tmp/sipres-nephos-audit-")
        and host.endswith("/maria.sock")
    )
    if laboratorio_efimero:
        return
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings_docker_servidor"
        or nombre != "sipres_docker_curado"
        or host != "db_limpio"
        or os.environ.get("SIPRES_ENVIRONMENT_ID", "sipres_servidor_curado")
        != "sipres_servidor_curado"
    ):
        raise CommandError(
            "La escritura solo se permite con settings de servidor sobre "
            "db_limpio/sipres_docker_curado."
        )


def _leer_excel(ruta, sha_esperado):
    ruta = Path(ruta).expanduser().resolve()
    if not ruta.is_file():
        raise CommandError("No existe el Excel indicado.")
    sha = hashlib.sha256(ruta.read_bytes()).hexdigest()
    if sha != sha_esperado.casefold():
        raise CommandError("El SHA-256 del Excel no coincide con el autorizado.")
    try:
        hoja = load_workbook(ruta, read_only=True, data_only=True).active
        filas = hoja.iter_rows(values_only=True)
        cabeceras = [str(x or "").strip() for x in next(filas)]
    except Exception as exc:
        raise CommandError("No se pudo leer el libro autorizado.") from exc
    if set(cabeceras) != COLUMNAS:
        raise CommandError("Las columnas del Excel no corresponden al formato auditado.")
    registros = []
    for numero, valores in enumerate(filas, start=2):
        if not any(x is not None and str(x).strip() for x in valores):
            continue
        registros.append((numero, dict(zip(cabeceras, valores))))
    codigos = [str(x[1]["Código intero"] or "").strip() for x in registros]
    esperados = [f"PRD-{n:05d}" for n in range(1, 717)]
    if len(registros) != 716 or codigos != esperados or len(set(codigos)) != 716:
        raise CommandError("El Excel no contiene la secuencia única PRD-00001 a PRD-00716.")
    return registros, sha


def _atributos(registro):
    descripcion = str(registro.get("Descripcion") or "").strip()
    serie = _marcador(registro.get("No. De Serie"))
    if serie:
        descripcion = (descripcion + "\n" if descripcion else "") + f"Serie informada en Excel: {serie}"
    unidad = _normalizar(registro.get("Unidad"))
    if unidad == "kilogramos":
        unidad = "kilogramo"
    return {
        "nombre": str(registro.get("Nombre corto") or "").strip(),
        "descripcion": descripcion,
        "marca": _marcador(registro.get("Marca")) or None,
        "modelo": _marcador(registro.get("Modelo")) or None,
        "codigo_barras": _marcador(registro.get("Codigo de barras")) or None,
        "tipo_control": str(registro.get("Tipo control") or "").strip().upper(),
        "categoria": _normalizar(registro.get("Categoría")),
        "unidad": unidad,
    }


class Command(BaseCommand):
    help = "Valida o carga los 716 saldos iniciales para la base definitiva de Nephos."

    def add_arguments(self, parser):
        parser.add_argument("--archivo", required=True)
        parser.add_argument("--sha256", required=True)
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--validar", action="store_true")
        modo.add_argument("--aplicar", action="store_true")
        parser.add_argument("--actor", default="")
        parser.add_argument("--confirmar", default="")

    @transaction.atomic
    def handle(self, *args, **opciones):
        aplicar = opciones["aplicar"]
        _base_segura(aplicar)
        if aplicar and opciones["confirmar"] != CONFIRMACION:
            raise CommandError(f"Confirma literalmente: {CONFIRMACION}")
        actor = None
        if aplicar:
            actor = get_user_model().objects.filter(
                username=opciones["actor"], is_active=True, is_superuser=True
            ).first()
            if actor is None:
                raise CommandError("El actor debe ser un superusuario activo ya existente.")

        registros, sha = _leer_excel(opciones["archivo"], opciones["sha256"])
        almacen = AlmacenFisico.objects.filter(
            empresa="GDS", nombre__iexact="Almacén Principal", activo=True
        ).first()
        if not almacen or AlmacenFisico.objects.filter(
            empresa="GDS", nombre__iexact="Almacén Principal", activo=True
        ).count() != 1:
            raise CommandError("No existe un único GDS / Almacén Principal activo.")

        productos = {
            p.codigo: p for p in ProductoAlmacen.objects.select_related(
                "categoria", "unidad", "ubicacion_predeterminada"
            ).filter(codigo__in=[str(r[1]["Código intero"]).strip() for r in registros])
        }
        if len(productos) != 716:
            raise CommandError("El catálogo restaurado no contiene exactamente los 716 productos.")

        ubicaciones = list(UbicacionAlmacen.objects.filter(almacen=almacen, activo=True))
        pendientes, planes, errores = [], [], []
        ubicaciones_nuevas = {}

        for fila, registro in registros:
            codigo = str(registro["Código intero"]).strip()
            producto = productos[codigo]
            esperado = _atributos(registro)
            actual = {
                "nombre": producto.nombre, "descripcion": producto.descripcion,
                "marca": producto.marca, "modelo": producto.modelo,
                "codigo_barras": producto.codigo_barras,
                "tipo_control": producto.tipo_control,
                "categoria": _normalizar(producto.categoria.nombre),
                "unidad": _normalizar(producto.unidad.nombre),
            }
            diferencias = [k for k in esperado if esperado[k] != actual[k]]
            if diferencias:
                errores.append(f"fila {fila} {codigo}: ficha distinta ({', '.join(diferencias)}).")
                continue

            rack_letra = str(registro.get("Rack") or "").strip().upper()
            rack = f"Rack {rack_letra}" if rack_letra else ""
            espacio_texto = str(registro.get("Espacio") or "").strip()
            espacio = int(espacio_texto) if espacio_texto.isdigit() else None
            candidatos = [
                u for u in ubicaciones
                if _normalizar(u.rack) == _normalizar(rack) and u.espacio == espacio
            ]
            if len(candidatos) > 1 and rack_letra in {"E", "F", "G"}:
                candidatos = [u for u in candidatos if u.cara == UbicacionAlmacen.Cara.FRENTE]
            ubicacion = candidatos[0] if len(candidatos) == 1 else None
            if ubicacion is None:
                clave = (rack, espacio)
                ubicacion = ubicaciones_nuevas.get(clave)
                if ubicacion is None:
                    if espacio is None:
                        nombre = f"{rack} · Sin espacio especificado"
                        codigo_ubicacion = f"GDS-PRINCIPAL-RACK-{rack_letra}-SIN-ESPACIO"
                    else:
                        nombre = f"{rack} · Espacio {espacio}"
                        codigo_ubicacion = f"GDS-PRINCIPAL-RACK-{rack_letra}-E{espacio:02d}"
                    if aplicar:
                        ubicacion = UbicacionAlmacen.objects.create(
                            almacen=almacen, nombre=nombre, codigo=codigo_ubicacion,
                            descripcion="Ubicación declarada en el inventario inicial autorizado.",
                            tipo_ubicacion=UbicacionAlmacen.TipoUbicacion.RACK,
                            rack=rack, espacio=espacio, activo=True,
                        )
                    else:
                        ubicacion = (nombre, codigo_ubicacion, rack, espacio)
                    ubicaciones_nuevas[clave] = ubicacion

            valor = registro.get("Cantidad actual")
            if _normalizar(valor) == PENDIENTE:
                pendientes.append(codigo)
                planes.append((producto, ubicacion, None))
                continue
            try:
                cantidad = _cantidad(valor)
            except CommandError as exc:
                errores.append(f"fila {fila} {codigo}: {exc}")
                continue
            planes.append((producto, ubicacion, cantidad))

        if errores:
            for error in errores[:25]:
                self.stderr.write(self.style.WARNING(error))
            raise CommandError(f"Se detectaron {len(errores)} conflictos; no se escribió nada.")
        if len(pendientes) != 7 or len(planes) != 716:
            raise CommandError("La clasificación de 709 saldos y siete pendientes no coincide.")

        movimientos_nuevos = repetidos = 0
        if aplicar:
            for producto, ubicacion, cantidad in planes:
                if producto.ubicacion_predeterminada_id != ubicacion.pk:
                    producto.ubicacion_predeterminada = ubicacion
                    producto.actualizado_por = actor
                    producto.save(update_fields=["ubicacion_predeterminada", "actualizado_por", "actualizado_en"])
                if cantidad is None:
                    continue
                clave = uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"sipres-nephos:GDS:ALMACEN-PRINCIPAL:INICIAL:v1:{producto.codigo}",
                )
                anterior = MovimientoInventarioAlmacen.objects.filter(
                    clave_idempotencia=clave
                ).select_related("existencia").first()
                if anterior:
                    if (
                        anterior.existencia.producto_id != producto.pk
                        or anterior.existencia.ubicacion_id != ubicacion.pk
                        or anterior.cantidad != cantidad
                    ):
                        raise CommandError(f"Colisión idempotente para {producto.codigo}.")
                    repetidos += 1
                    continue
                if (
                    ExistenciaAlmacen.objects.filter(producto=producto).exists()
                    or MovimientoInventarioAlmacen.objects.filter(existencia__producto=producto).exists()
                ):
                    raise CommandError(
                        f"{producto.codigo} ya tiene inventario ajeno a esta carga inicial."
                    )
                registrar_entrada_manual(
                    producto_id=producto.pk, ubicacion_id=ubicacion.pk,
                    cantidad=str(cantidad),
                    motivo="Saldo inicial autorizado para la instalación definitiva de SiPREs",
                    referencia_origen="Excel inventario inicial 716 productos",
                    usuario=actor, clave_idempotencia=clave,
                )
                movimientos_nuevos += 1

        self.stdout.write(
            f"Excel SHA-256={sha}; fichas=716; saldos=709; pendientes=7; "
            f"ubicaciones faltantes={len(ubicaciones_nuevas)}; nuevos={movimientos_nuevos}; repetidos={repetidos}."
        )
        self.stdout.write("Pendientes de cantidad: " + ", ".join(pendientes))
        self.stdout.write(self.style.SUCCESS("Validación completa sin discrepancias."))
