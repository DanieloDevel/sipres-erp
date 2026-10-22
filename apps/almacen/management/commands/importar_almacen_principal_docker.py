"""Carga conservadora GDS Almacén Principal desde manifiesto validado.

NO importa a ninguna base salvo sipres_docker; no actualiza productos preexistentes.
Catálogo y existencias son fases separadas; las existencias usan el servicio auditable.
"""
import json
import os
import unicodedata
import uuid
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.almacen.models import (
    AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen,
    MovimientoInventarioAlmacen, ProductoAlmacen, UbicacionAlmacen,
    UnidadMedidaAlmacen,
)
from apps.almacen.services.entradas_inventario import registrar_entrada_manual
from apps.sistema.services.auditoria_inventario import registrar_evento_inventario

CONFIRMACION = "IMPORTAR_ALMACEN_PRINCIPAL_716_SIPRES_DOCKER"
ESPACIO_PENDIENTE = "ESPACIO_PENDIENTE"
VALIDOS = {"CONSUMIBLE", "RETORNABLE"}


def normalizar(texto):
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", str(texto or ""))
        if not unicodedata.combining(c)
    )
    return " ".join(sin_tildes.casefold().split())


def limpiar_marcador(texto):
    valor = str(texto or "").strip()
    return "" if normalizar(valor) in {"s/m", "s/n", "s/c", "n/a"} else valor


def decimal_exactamente_dos(valor):
    try:
        cantidad = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not cantidad.is_finite() or cantidad <= 0 or cantidad != cantidad.quantize(Decimal("0.01")):
        return None
    return cantidad


def _base_segura():
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings_docker"
        or str(connection.settings_dict["NAME"]) != "sipres_docker"
        or connection.vendor != "mysql"
    ):
        raise CommandError("Solo config.settings_docker con la base sipres_docker.")


def _indice_unico(objetos, atributo):
    diccionario = {}
    ambiguos = set()
    for obj in objetos:
        clave = normalizar(getattr(obj, atributo))
        if clave in diccionario:
            ambiguos.add(clave)
        diccionario[clave] = obj
    for clave in ambiguos:
        diccionario.pop(clave, None)
    return diccionario, ambiguos


def _leer(ruta):
    try:
        contenido = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as ex:
        raise CommandError("No se puede leer el manifiesto JSON.") from ex
    if (
        not isinstance(contenido, dict)
        or contenido.get("destino_permitido") != "sipres_docker"
        or contenido.get("solo_preparacion") is not True
        or not isinstance(contenido.get("productos"), list)
        or len(contenido["productos"]) != 716
    ):
        raise CommandError("El manifiesto no corresponde a los 716 productos del laboratorio.")
    registros = contenido["productos"]
    if not all(isinstance(x, dict) for x in registros):
        raise CommandError("El listado de productos está mal formado.")
    codigos = [x.get("codigo_interno", "") for x in registros]
    if len(set(codigos)) != 716 or any(not x for x in codigos):
        raise CommandError("Hay códigos internos ausentes o duplicados.")
    return registros


def _atributos(r):
    descripcion = str(r.get("descripcion") or "").strip()
    serie = limpiar_marcador(r.get("numero_serie"))
    if serie:
        # ProductoAlmacen NO tiene campo numero_serie. Jamás usar numero_parte
        # para falsear este dato: se preserva con etiqueta en la descripción.
        if f"Serie informada en Excel: {serie}" not in descripcion:
            descripcion = (descripcion + "\n" if descripcion else "") + f"Serie informada en Excel: {serie}"
    return {
        "codigo": str(r["codigo_interno"]).strip(),
        "nombre": str(r.get("nombre") or "").strip(),
        "descripcion": descripcion,
        "marca": limpiar_marcador(r.get("marca")) or None,
        "modelo": limpiar_marcador(r.get("modelo")) or None,
        "codigo_barras": limpiar_marcador(r.get("codigo_barras")) or None,
        "tipo_control": str(r.get("tipo_control") or "").strip().upper(),
    }


class Command(BaseCommand):
    help = "Valida/importa fichas y saldos iniciales GDS, solo en sipres_docker y con control de idempotencia."

    def add_arguments(self, parser):
        parser.add_argument("--archivo", required=True)
        parser.add_argument("--fase", choices=("catalogo", "existencias"), required=True)
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument("--validar", action="store_true")
        modo.add_argument("--dry-run", action="store_true")
        modo.add_argument("--aplicar", action="store_true")
        parser.add_argument("--actor", default="")
        parser.add_argument("--confirmar", default="")
        parser.add_argument("--crear-categorias", action="store_true",
                            help="Autoriza crear categorías inexistentes con nombre exacto del Excel; nunca unidades.")
        parser.add_argument("--permitir-parciales", action="store_true",
                            help="En existencias, omite únicamente filas sin cantidad o sin ubicación inequívoca.")

    def handle(self, *args, **options):
        _base_segura()
        registros = _leer(options["archivo"])
        fase = options["fase"]
        aplicar = options["aplicar"]
        if aplicar and options["confirmar"] != CONFIRMACION:
            raise CommandError(f"Para escribir debe confirmar: {CONFIRMACION}")
        usuario = None
        if aplicar:
            usuario = get_user_model().objects.filter(username=options["actor"], is_active=True).first()
            if not usuario or not usuario.is_superuser:
                raise CommandError("El actor debe ser un superusuario activo del laboratorio.")

        with transaction.atomic():
            categorias, cat_amb = _indice_unico(CategoriaAlmacen.objects.filter(activo=True), "nombre")
            categorias_todas, _ = _indice_unico(CategoriaAlmacen.objects.all(), "nombre")
            unidades, uni_amb = _indice_unico(UnidadMedidaAlmacen.objects.filter(activo=True), "nombre")
            almacenes = list(AlmacenFisico.objects.filter(empresa="GDS", nombre__iexact="Almacén Principal", activo=True))
            if len(almacenes) != 1:
                raise CommandError("No se identificó exactamente un GDS / Almacén Principal activo.")
            almacen = almacenes[0]
            ubicaciones = list(UbicacionAlmacen.objects.filter(almacen=almacen, activo=True))
            ubic_por_rack = {}
            for ub in ubicaciones:
                if ub.rack and ub.espacio is not None:
                    llave = (normalizar(ub.rack), str(ub.espacio))
                    ubic_por_rack.setdefault(llave, []).append(ub)

            problemas = []
            omitidas = Counter()
            planes = []
            bar_codes = Counter(str(r.get("codigo_barras") or "") for r in registros)
            existentes = {p.codigo: p for p in ProductoAlmacen.objects.filter(codigo__in=[r["codigo_interno"] for r in registros])}
            nuevos_catalogo = 0
            movimientos_nuevos = 0
            existentes_coinciden = 0
            categories_pending = set()

            for r in registros:
                codigo = str(r["codigo_interno"])
                fila = r.get("fila_origen", "?")
                etiqueta = f"fila {fila} {codigo}"
                attrs = _atributos(r)
                if not attrs["nombre"] or len(attrs["nombre"]) > 180 or attrs["tipo_control"] not in VALIDOS:
                    problemas.append(f"{etiqueta}: ficha incompleta, nombre extenso o control no permitido.")
                    continue
                categoria_norm = normalizar(r.get("categoria"))
                unidad_norm = normalizar(r.get("unidad"))
                alias_unidades ={
                    "kilogramos": "kilogramo",
                }
                unidad_norm = alias_unidades.get(unidad_norm, unidad_norm)
                if categoria_norm in cat_amb or unidad_norm in uni_amb:
                    problemas.append(f"{etiqueta}: categoría o unidad con nombre ambiguo en la base.")
                    continue
                categoria = categorias.get(categoria_norm)
                unidad = unidades.get(unidad_norm)
                if categoria is None and fase == "catalogo" and options["crear_categorias"]:
                    if categoria_norm in categorias_todas:
                        problemas.append(f"{etiqueta}: categoría existente inactiva; no se reactiva automáticamente.")
                        continue
                    categories_pending.add(str(r["categoria"]).strip())
                elif categoria is None:
                    problemas.append(f"{etiqueta}: categoría ausente: {r.get('categoria')}.")
                    continue
                if unidad is None:
                    problemas.append(f"{etiqueta}: unidad ausente: {r.get('unidad')}; revisar catálogo/clave.")
                    continue
                if categoria is None and fase == "existencias":
                    problemas.append(f"{etiqueta}: categoría no creada.")
                    continue

                rack = str(r.get("rack") or "").strip().upper()
                espacio = str(r.get("espacio") or "").strip()
                candidatas = ubic_por_rack.get((normalizar("Rack " + rack), espacio), []) if rack and espacio else []
                ubicacion = candidatas[0] if len(candidatas) == 1 else None
                if len(candidatas) != 1:
                    omitidas["ubicacion_pendiente_o_ambigua"] += 1
                existente = existentes.get(codigo)

                if fase == "catalogo":
                    if existente:
                        diferencias = [k for k, valor in attrs.items() if getattr(existente, k) != valor]
                        if categoria and existente.categoria_id != categoria.pk:
                            diferencias.append("categoria")
                        if unidad and existente.unidad_id != unidad.pk:
                            diferencias.append("unidad")
                        if diferencias:
                            problemas.append(f"{etiqueta}: código existente con datos diferentes: {', '.join(diferencias)}.")
                            continue
                        existentes_coinciden += 1
                    else:
                        nuevos_catalogo += 1
                    planes.append((r, attrs, categoria, unidad, ubicacion, existente, None))
                    continue

                # Fase existencias
                if existente is None:
                    problemas.append(f"{etiqueta}: ficha del catálogo todavía no importada.")
                    continue
                if r.get("cantidad_inicial") is None:
                    omitidas["cantidad_pendiente"] += 1
                    continue
                cantidad = decimal_exactamente_dos(r.get("cantidad_inicial"))
                if cantidad is None:
                    # Importante: 0.163 kg NO debe redondearse a 0.16 kg.
                    problemas.append(f"{etiqueta}: cantidad inválida o más de 2 decimales: {r.get('cantidad_inicial')} {r.get('unidad')}.")
                    continue
                if ubicacion is None:
                    continue
                llave = uuid.uuid5(uuid.NAMESPACE_URL, f"sipres_docker:GDS:ALMACEN_PRINCIPAL:INICIAL:v1:{codigo}")
                anterior = MovimientoInventarioAlmacen.objects.filter(clave_idempotencia=llave).select_related("existencia").first()
                if anterior:
                    if (anterior.existencia.producto_id != existente.pk or anterior.existencia.ubicacion_id != ubicacion.pk
                            or anterior.cantidad != cantidad or anterior.tipo != MovimientoInventarioAlmacen.Tipo.ENTRADA_MANUAL):
                        problemas.append(f"{etiqueta}: clave idempotente de carga inicial ya utilizada con datos diferentes.")
                        continue
                    existentes_coinciden += 1
                    continue
                if existente.existencias.exists() or MovimientoInventarioAlmacen.objects.filter(existencia__producto=existente).exists():
                    problemas.append(f"{etiqueta}: producto tiene posiciones o movimientos previos; no mezclar con carga inicial.")
                    continue
                movimientos_nuevos += 1
                planes.append((r, attrs, categoria, unidad, ubicacion, existente, llave))

            self.stdout.write(f"BASE: {connection.settings_dict['NAME']} | FASE: {fase} | FILAS: {len(registros)}")
            self.stdout.write(f"Categorías por crear (si se autorizó): {len(categories_pending)}")
            self.stdout.write(f"Fichas nuevas: {nuevos_catalogo} | Movimientos nuevos: {movimientos_nuevos} | Ya importados: {existentes_coinciden}")
            self.stdout.write(f"Omisiones: {dict(omitidas)} | Errores bloqueantes: {len(problemas)}")
            self.stdout.write(f"Grupos de códigos de barras repetidos en Excel: {sum(n>1 and x not in ('','S/C') for x,n in bar_codes.items())}")
            for mensaje in problemas[:25]:
                self.stderr.write(self.style.WARNING("BLOQUEO: " + mensaje))
            if len(problemas) > 25:
                self.stderr.write(self.style.WARNING(f"... y {len(problemas)-25} bloqueos adicionales."))
            if problemas:
                raise CommandError("Existen conflictos. No se escribió ningún registro.")
            if fase == "existencias" and omitidas and aplicar and not options["permitir_parciales"]:
                raise CommandError("Existen registros pendientes de cantidad/ubicación. Use --permitir-parciales solamente tras revisarlos.")

            if aplicar:
                if fase == "catalogo":
                    for nombre in sorted(categories_pending):
                        nueva = CategoriaAlmacen.objects.create(nombre=nombre, activo=True)
                        categorias[normalizar(nombre)] = nueva
                    for r, attrs, categoria, unidad, ub, existente, _ in planes:
                        if existente is not None:
                            continue
                        categoria = categoria or categorias[normalizar(r["categoria"])]
                        obj = ProductoAlmacen.objects.create(
                            **attrs, categoria=categoria, unidad=unidad,
                            ubicacion_predeterminada=ub,
                            creado_por=usuario, actualizado_por=usuario,
                        )
                        registrar_evento_inventario(
                            accion="PRODUCTO_ALMACEN_CREADO", descripcion="Ficha importada desde Excel de Almacén Principal.",
                            entidad_tipo="ProductoAlmacen", entidad_id=obj.pk,
                            entidad_etiqueta=str(obj), actor=usuario,
                            despues={"atributos":{"codigo":obj.codigo,"nombre":obj.nombre,"activo":obj.activo,
                                                 "ubicacion_predeterminada_id":obj.ubicacion_predeterminada_id}},
                            referencias={"producto_id":obj.pk,"ubicacion_id":obj.ubicacion_predeterminada_id},
                            clave_deduplicacion=f"almacen:producto:creado:{obj.pk}",
                        )
                else:
                    for r, attrs, categoria, unidad, ub, producto, clave in planes:
                        registrar_entrada_manual(
                            producto_id=producto.pk, ubicacion_id=ub.pk,
                            cantidad=str(decimal_exactamente_dos(r["cantidad_inicial"])),
                            motivo="Inventario inicial GDS Almacén Principal; importación auditada de Excel 716",
                            usuario=usuario, clave_idempotencia=clave,
                        )
                self.stdout.write(self.style.SUCCESS(f"Aplicación completada: {len(planes)} registros planificados; omisiones: {dict(omitidas)}"))
            else:
                modo = "Validación" if options["validar"] else "Simulación"
                self.stdout.write(self.style.SUCCESS(f"{modo} sin escrituras. Modo fase={fase}."))
