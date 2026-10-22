from django.db import migrations
from django.db.migrations.exceptions import IrreversibleError


FRENTES = {
    **{pk: ("E", pk - 25) for pk in range(26, 31)},
    **{pk: ("F", pk - 35) for pk in range(36, 42)},
    **{pk: ("G", pk - 47) for pk in range(48, 53)},
}
TRASEROS = {
    **{pk: ("E", pk - 30) for pk in range(31, 36)},
    **{pk: ("F", pk - 41) for pk in range(42, 48)},
    **{pk: ("G", pk - 52) for pk in range(53, 58)},
}
LATERALES = {pk: ("G", pk - 57) for pk in range(58, 63)}
TODAS = {**{pk: (*datos, "FRENTE") for pk, datos in FRENTES.items()},
         **{pk: (*datos, "TRASERO") for pk, datos in TRASEROS.items()},
         **{pk: (*datos, "LATERAL") for pk, datos in LATERALES.items()}}


def _nombre(letra, cara, espacio):
    return f"Rack {letra} · {cara.title()} · Espacio {espacio}"


def _codigo(letra, cara, espacio):
    return f"GDS-PRINCIPAL-RACK-{letra}-{cara}-E{espacio:02d}"


def normalizar(apps, schema_editor):
    Almacen = apps.get_model("almacen", "AlmacenFisico")
    Ubicacion = apps.get_model("almacen", "UbicacionAlmacen")
    Producto = apps.get_model("almacen", "ProductoAlmacen")
    Existencia = apps.get_model("almacen", "ExistenciaAlmacen")
    Reserva = apps.get_model("almacen", "ReservaMaterialAlmacen")
    Paquete = apps.get_model("almacen", "PaqueteAlmacen")
    Contenido = apps.get_model("almacen", "ContenidoReabastecimientoPaquete")

    almacenes = list(Almacen.objects.filter(empresa="GDS", nombre="Almacén Principal"))
    if not almacenes:
        return  # Instalación nueva: el catálogo se cargará después con el comando idempotente.
    if len(almacenes) != 1:
        raise RuntimeError("ETAPA 4 abortada: no existe un único GDS/Almacén Principal.")
    almacen = almacenes[0]
    filas = {u.pk: u for u in Ubicacion.objects.filter(pk__in=TODAS, almacen=almacen)}
    if not filas:
        if Ubicacion.objects.filter(almacen=almacen, rack__in=["Rack E", "Rack F", "Rack G"]).exists():
            raise RuntimeError("ETAPA 4 abortada: E/F/G existen con IDs distintos de los auditados.")
        return  # Base nueva sin el catálogo histórico auditado.
    total_efg = Ubicacion.objects.filter(
        almacen=almacen, rack__in=["Rack E", "Rack F", "Rack G"]
    ).count()
    if total_efg != 37:
        raise RuntimeError(f"ETAPA 4 abortada: se esperaban 37 filas E/F/G y existen {total_efg}.")
    if set(filas) != set(TODAS):
        faltantes = sorted(set(TODAS) - set(filas))
        raise RuntimeError(f"ETAPA 4 abortada: faltan IDs auditados: {faltantes}.")

    for pk, (letra, espacio, cara) in TODAS.items():
        u = filas[pk]
        if u.rack != f"Rack {letra}":
            raise RuntimeError(f"ETAPA 4 abortada: ubicación {pk} no pertenece a Rack {letra}.")
        if cara == "FRENTE":
            if not u.activo or u.espacio != espacio or u.nombre != f"Rack {letra} · Espacio {espacio}":
                raise RuntimeError(f"ETAPA 4 abortada: Frente {pk} difiere de la auditoría.")
        else:
            nombre_anterior = f"Rack {letra} - {cara.title()} {espacio}"
            if u.activo or u.espacio is not None or u.nombre != nombre_anterior:
                raise RuntimeError(f"ETAPA 4 abortada: posición inactiva {pk} difiere de la auditoría.")

    adicionales = list(TRASEROS) + list(LATERALES)
    conflictos = {
        "productos": Producto.objects.filter(ubicacion_predeterminada_id__in=adicionales).count(),
        "existencias": Existencia.objects.filter(ubicacion_id__in=adicionales).count(),
        "paquetes": Paquete.objects.filter(ubicacion_resguardo_id__in=adicionales).count(),
        "contenidos": Contenido.objects.filter(ubicacion_destino_id__in=adicionales).count(),
    }
    if any(conflictos.values()):
        raise RuntimeError(f"ETAPA 4 abortada: posiciones adicionales adquirieron referencias: {conflictos}.")
    if Reserva.objects.filter(existencia__ubicacion_id__in=FRENTES, estado="ACTIVA").exists():
        raise RuntimeError("ETAPA 4 abortada: existen reservas activas en E/F/G Frente.")

    nombres = [_nombre(letra, cara, espacio) for letra, espacio, cara in TODAS.values()]
    codigos = [_codigo(letra, cara, espacio) for letra, espacio, cara in TODAS.values()]
    if Ubicacion.objects.filter(almacen=almacen, nombre__in=nombres).exclude(pk__in=TODAS).exists():
        raise RuntimeError("ETAPA 4 abortada: existe un nombre normalizado ocupado por otra ubicación.")
    if Ubicacion.objects.filter(codigo__in=codigos).exclude(pk__in=TODAS).exists():
        raise RuntimeError("ETAPA 4 abortada: existe un código normalizado ocupado por otra ubicación.")

    for pk, (letra, espacio, cara) in TODAS.items():
        Ubicacion.objects.filter(pk=pk).update(
            cara=cara, espacio=espacio, activo=True,
            nombre=_nombre(letra, cara, espacio), codigo=_codigo(letra, cara, espacio),
        )


def revertir(apps, schema_editor):
    Ubicacion = apps.get_model("almacen", "UbicacionAlmacen")
    Producto = apps.get_model("almacen", "ProductoAlmacen")
    Existencia = apps.get_model("almacen", "ExistenciaAlmacen")
    Paquete = apps.get_model("almacen", "PaqueteAlmacen")
    Contenido = apps.get_model("almacen", "ContenidoReabastecimientoPaquete")
    for pk, (letra, espacio) in FRENTES.items():
        Ubicacion.objects.filter(pk=pk).update(
            cara=None, nombre=f"Rack {letra} · Espacio {espacio}",
            codigo=f"GDS-PRINCIPAL-RACK-{letra}-E{espacio:02d}", activo=True,
        )
    for pk, (letra, espacio) in {**TRASEROS, **LATERALES}.items():
        cara = "TRASERO" if pk in TRASEROS else "LATERAL"
        ubicacion = Ubicacion.objects.get(pk=pk)
        if (
            Existencia.objects.filter(ubicacion_id=pk).exists()
            or Producto.objects.filter(ubicacion_predeterminada_id=pk).exists()
            or Paquete.objects.filter(ubicacion_resguardo_id=pk).exists()
            or Contenido.objects.filter(ubicacion_destino_id=pk).exists()
        ):
            raise IrreversibleError(f"No se puede desactivar la ubicación {pk}: ya tiene referencias.")
        Ubicacion.objects.filter(pk=pk).update(
            cara=None, espacio=None, activo=False,
            nombre=f"Rack {letra} - {cara.title()} {espacio}",
            codigo=f"Rack {letra} - {cara.title()} {espacio}",
        )


class Migration(migrations.Migration):
    dependencies = [("almacen", "0034_ubicacionalmacen_cara")]
    operations = [migrations.RunPython(normalizar, revertir)]
