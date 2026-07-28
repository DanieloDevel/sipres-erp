import os
import re
import ast
import django
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from apps.almacen.models import (
    AlmacenFisico,
    CategoriaAlmacen,
    UnidadMedidaAlmacen,
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
)


BASE_DIR = Path(__file__).resolve().parent
SQL_PATH = BASE_DIR / "almacen2.sql"


def extract_insert_blocks(sql_text, table_name):
    pattern = re.compile(
        r"INSERT INTO `" + re.escape(table_name) + r"` \((.*?)\) VALUES\s*(.*?);",
        re.S
    )

    for match in pattern.finditer(sql_text):
        columns = [c.strip().strip("`") for c in match.group(1).split(",")]
        values = match.group(2).strip()
        yield columns, values


def split_sql_tuples(values_text):
    tuples = []
    start = None
    depth = 0
    in_string = False
    escape = False

    for index, char in enumerate(values_text):
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == "'":
                in_string = False
        else:
            if char == "'":
                in_string = True
            elif char == "(":
                if depth == 0:
                    start = index
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0 and start is not None:
                    tuples.append(values_text[start:index + 1])
                    start = None

    return tuples


def sql_tuple_to_python(tuple_text):
    output = []
    in_string = False
    escape = False
    index = 0

    while index < len(tuple_text):
        char = tuple_text[index]

        if in_string:
            output.append(char)

            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == "'":
                in_string = False

            index += 1
        else:
            if char == "'":
                in_string = True
                output.append(char)
                index += 1
            elif tuple_text.startswith("NULL", index):
                output.append("None")
                index += 4
            else:
                output.append(char)
                index += 1

    python_text = "".join(output)
    return ast.literal_eval(python_text)


def get_rows(sql_text, table_name):
    rows = []

    for columns, values_text in extract_insert_blocks(sql_text, table_name):
        for tuple_text in split_sql_tuples(values_text):
            values = sql_tuple_to_python(tuple_text)
            rows.append(dict(zip(columns, values)))

    return rows


def decimal_value(value, default="0.00"):
    if value is None:
        return Decimal(default)

    return Decimal(str(value)).quantize(Decimal("0.01"))


def detectar_almacen_desde_nombre(nombre):
    """
    Si la ubicación viene así:
    OSFRA - Bodega 2 Terraza - Rack R - Espacio 1

    Regresa:
    empresa = OSFRA
    almacen_nombre = Bodega 2 Terraza
    ubicacion_nombre = Rack R - Espacio 1

    Si viene así:
    Rack A - Espacio 1

    La manda por defecto a:
    GDS - Almacén Principal
    """

    if nombre.startswith("GDS - ") or nombre.startswith("OSFRA - "):
        partes = nombre.split(" - ")

        empresa = partes[0]
        almacen_nombre = partes[1] if len(partes) > 1 else "Almacén Principal"
        ubicacion_nombre = " - ".join(partes[2:]) if len(partes) > 2 else nombre

        return empresa, almacen_nombre, ubicacion_nombre

    return "GDS", "Almacén Principal", nombre


def detectar_rack(nombre):
    patrones = [
        r"(Rack\s+[A-ZÑ0-9]+)",
        r"(Bobinero\s+[A-ZÑ0-9\"“”]+)",
        r"(Perchero\s+de\s+[A-Za-zÁÉÍÓÚáéíóúÑñ\s]+)",
    ]

    for patron in patrones:
        match = re.search(patron, nombre, re.I)
        if match:
            return match.group(1).strip()

    return None


def detectar_espacio(nombre):
    match = re.search(r"Espacio\s+(\d+)", nombre, re.I)

    if match:
        return int(match.group(1))

    return None


def importar_almacenes_base():
    almacenes = [
        ("GDS", "Almacén Principal"),
        ("GDS", "Almacén Trasero"),
        ("OSFRA", "Almacén Piso 1"),
        ("OSFRA", "Bodega 1 Planta Baja"),
        ("OSFRA", "Bodega 2 Terraza"),
        ("OSFRA", "Almacén Trasero"),
    ]

    for empresa, nombre in almacenes:
        AlmacenFisico.objects.update_or_create(
            empresa=empresa,
            nombre=nombre,
            defaults={
                "descripcion": f"{empresa} - {nombre}",
                "activo": True,
            }
        )

    print("Almacenes físicos base importados.")


def importar_categorias(rows):
    categoria_map = {}

    for row in rows:
        categoria, _ = CategoriaAlmacen.objects.update_or_create(
            nombre=row["nombre"],
            defaults={
                "descripcion": row.get("descripcion"),
                "activo": bool(row.get("activo", 1)),
            }
        )

        categoria_map[row["id"]] = categoria

    print(f"Categorías importadas: {len(categoria_map)}")
    return categoria_map


def importar_unidades(rows):
    unidad_map = {}

    for row in rows:
        unidad, _ = UnidadMedidaAlmacen.objects.update_or_create(
            clave=row["clave"],
            defaults={
                "nombre": row["nombre"],
                "descripcion": row.get("descripcion"),
                "activo": bool(row.get("activo", 1)),
            }
        )

        unidad_map[row["id"]] = unidad

    print(f"Unidades importadas: {len(unidad_map)}")
    return unidad_map


def importar_ubicaciones(rows):
    ubicacion_map = {}

    for row in rows:
        nombre_original = row["nombre"]
        empresa, almacen_nombre, ubicacion_nombre = detectar_almacen_desde_nombre(nombre_original)

        almacen, _ = AlmacenFisico.objects.update_or_create(
            empresa=empresa,
            nombre=almacen_nombre,
            defaults={
                "descripcion": f"{empresa} - {almacen_nombre}",
                "activo": True,
            }
        )

        tipo = row.get("tipo_ubicacion") or "OTRO"

        ubicacion, _ = UbicacionAlmacen.objects.update_or_create(
            almacen=almacen,
            nombre=ubicacion_nombre,
            defaults={
                "codigo": nombre_original,
                "descripcion": row.get("descripcion"),
                "tipo_ubicacion": tipo if tipo in dict(UbicacionAlmacen.TipoUbicacion.choices) else "OTRO",
                "rack": detectar_rack(ubicacion_nombre),
                "espacio": detectar_espacio(ubicacion_nombre),
                "nivel": None,
                "activo": bool(row.get("activo", 1)),
            }
        )

        ubicacion_map[row["id"]] = ubicacion

    print(f"Ubicaciones importadas: {len(ubicacion_map)}")
    return ubicacion_map


def importar_productos(rows, categoria_map, unidad_map, ubicacion_map):
    productos_importados = 0
    existencias_importadas = 0

    categoria_default = CategoriaAlmacen.objects.filter(activo=True).first()
    unidad_default = UnidadMedidaAlmacen.objects.filter(activo=True).first()

    for row in rows:
        categoria = categoria_map.get(row.get("categoria_id")) or categoria_default
        unidad = unidad_map.get(row.get("unidad_id")) or unidad_default
        ubicacion = ubicacion_map.get(row.get("ubicacion_id"))

        if not categoria or not unidad:
            print(f"Producto omitido por falta de categoría/unidad: {row.get('nombre')}")
            continue

        codigo = row.get("codigo") or f"ALM-{int(row['id']):05d}"

        producto, _ = ProductoAlmacen.objects.update_or_create(
            codigo=codigo,
            defaults={
                "sku": row.get("sku"),
                "codigo_barras": row.get("codigo_barras"),
                "nombre": row.get("nombre") or codigo,
                "descripcion": row.get("descripcion"),
                "marca": row.get("marca"),
                "modelo": row.get("modelo"),
                "numero_parte": row.get("numero_parte"),
                "categoria": categoria,
                "unidad": unidad,
                "ubicacion_predeterminada": ubicacion,
                "stock_minimo": decimal_value(row.get("stock_minimo")),
                "maneja_caducidad": bool(row.get("maneja_caducidad", 0)),
                "maneja_obsolescencia": bool(row.get("maneja_obsolescencia", 0)),
                "dias_alerta_caducidad": row.get("dias_alerta_caducidad") or 30,
                "meses_alerta_obsolescencia": row.get("meses_alerta_obsolescencia") or 12,
                "estado_uso": ProductoAlmacen.EstadoUso.NUEVO,
                "activo": bool(row.get("activo", 1)),
            }
        )

        productos_importados += 1

        stock_actual = decimal_value(row.get("stock_actual"))

        if ubicacion:
            ExistenciaAlmacen.objects.update_or_create(
                producto=producto,
                ubicacion=ubicacion,
                defaults={
                    "cantidad_total": stock_actual,
                    "cantidad_reservada": Decimal("0.00"),
                    "observaciones": "Existencia inicial importada desde almacén legacy.",
                    "activo": True,
                }
            )

            existencias_importadas += 1

    print(f"Productos importados: {productos_importados}")
    print(f"Existencias iniciales importadas: {existencias_importadas}")


def main():
    if not SQL_PATH.exists():
        print(f"No se encontró el archivo SQL: {SQL_PATH}")
        return

    sql_text = SQL_PATH.read_text(encoding="utf-8", errors="replace")

    importar_almacenes_base()

    categorias_rows = get_rows(sql_text, "categorias")
    unidades_rows = get_rows(sql_text, "unidades_medida")
    ubicaciones_rows = get_rows(sql_text, "ubicaciones")
    productos_rows = get_rows(sql_text, "productos")

    categoria_map = importar_categorias(categorias_rows)
    unidad_map = importar_unidades(unidades_rows)
    ubicacion_map = importar_ubicaciones(ubicaciones_rows)

    importar_productos(
        productos_rows,
        categoria_map,
        unidad_map,
        ubicacion_map
    )

    print("Importación terminada correctamente.")


if __name__ == "__main__":
    main()