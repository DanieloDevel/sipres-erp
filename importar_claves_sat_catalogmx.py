import os
import django
from itertools import islice

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.db import transaction
from catalogmx.catalogs.sat.cfdi_4 import ClaveProdServCatalog
from apps.ventas.models import ClaveSAT


def normalizar_nombre_campo(nombre):
    return (
        str(nombre or "")
        .strip()
        .lower()
        .replace("á", "a")
        .replace("é", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ú", "u")
        .replace("ü", "u")
        .replace("ñ", "n")
        .replace("_", "")
        .replace("-", "")
        .replace(" ", "")
    )


def convertir_registro_a_dict(registro):
    if isinstance(registro, dict):
        return registro

    if hasattr(registro, "_asdict"):
        return registro._asdict()

    if hasattr(registro, "__dict__"):
        return {
            key: value
            for key, value in registro.__dict__.items()
            if not key.startswith("_")
        }

    return {}


def detectar_campo_clave(registro):
    campos = {
        normalizar_nombre_campo(campo): campo
        for campo in registro.keys()
    }

    candidatos_exactos = [
        "cclaveprodserv",
        "claveprodserv",
        "clave",
        "code",
        "id",
    ]

    for candidato in candidatos_exactos:
        if candidato in campos:
            return campos[candidato]

    for campo_normalizado, campo_original in campos.items():
        if "claveprodserv" in campo_normalizado:
            return campo_original

    for campo_normalizado, campo_original in campos.items():
        if "clave" in campo_normalizado:
            return campo_original

    return None


def detectar_campo_descripcion(registro):
    campos = {
        normalizar_nombre_campo(campo): campo
        for campo in registro.keys()
    }

    candidatos_exactos = [
        "descripcion",
        "description",
        "nombre",
        "name",
        "texto",
    ]

    for candidato in candidatos_exactos:
        if candidato in campos:
            return campos[candidato]

    for campo_normalizado, campo_original in campos.items():
        if "descripcion" in campo_normalizado:
            return campo_original

    for campo_normalizado, campo_original in campos.items():
        if "description" in campo_normalizado:
            return campo_original

    return None


def limpiar_clave(valor):
    clave = str(valor or "").strip()

    if clave.endswith(".0"):
        clave = clave[:-2]

    if clave.isdigit():
        clave = clave.zfill(8)

    return clave


def limpiar_descripcion(valor):
    return str(valor or "").strip()


def chunks(iterable, size):
    iterator = iter(iterable)

    while True:
        batch = list(islice(iterator, size))

        if not batch:
            break

        yield batch


@transaction.atomic
def importar_claves_sat_catalogmx():
    print("")
    print("Importando claves SAT desde catalogmx")
    print("------------------------------------")

    registros_originales = ClaveProdServCatalog.get_all()
    registros = [
        convertir_registro_a_dict(registro)
        for registro in registros_originales
    ]

    registros = [
        registro
        for registro in registros
        if registro
    ]

    if not registros:
        raise ValueError("catalogmx no regresó registros para c_ClaveProdServ.")

    muestra = registros[0]

    campo_clave = detectar_campo_clave(muestra)
    campo_descripcion = detectar_campo_descripcion(muestra)

    if not campo_clave or not campo_descripcion:
        print("")
        print("No pude detectar los campos automáticamente.")
        print("Registro de muestra:")
        print(muestra)
        print("")
        raise ValueError("No se detectó campo de clave o descripción.")

    print(f"Registros detectados: {len(registros)}")
    print(f"Campo clave: {campo_clave}")
    print(f"Campo descripción: {campo_descripcion}")

    existentes = {
        clave.clave: clave
        for clave in ClaveSAT.objects.all()
    }

    nuevos = []
    actualizar = []
    omitidos = 0

    for registro in registros:
        clave = limpiar_clave(registro.get(campo_clave))
        descripcion = limpiar_descripcion(registro.get(campo_descripcion))

        if not clave or not descripcion or clave.lower() == "nan":
            omitidos += 1
            continue

        if clave in existentes:
            obj = existentes[clave]
            cambio = False

            if obj.descripcion != descripcion:
                obj.descripcion = descripcion
                cambio = True

            if not obj.activo:
                obj.activo = True
                cambio = True

            if cambio:
                actualizar.append(obj)

        else:
            nuevos.append(
                ClaveSAT(
                    clave=clave,
                    descripcion=descripcion,
                    activo=True,
                )
            )

    creadas = 0
    actualizadas = 0

    for batch in chunks(nuevos, 1000):
        ClaveSAT.objects.bulk_create(batch, batch_size=1000)
        creadas += len(batch)

    for batch in chunks(actualizar, 1000):
        ClaveSAT.objects.bulk_update(
            batch,
            ["descripcion", "activo"],
            batch_size=1000,
        )
        actualizadas += len(batch)

    print("")
    print("Importación terminada.")
    print("----------------------")
    print(f"Claves creadas: {creadas}")
    print(f"Claves actualizadas: {actualizadas}")
    print(f"Filas omitidas: {omitidos}")
    print(f"Total en SiPREs: {ClaveSAT.objects.count()}")
    print("")


if __name__ == "__main__":
    importar_claves_sat_catalogmx()