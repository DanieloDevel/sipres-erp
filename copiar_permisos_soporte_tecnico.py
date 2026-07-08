from django.db import transaction

from apps.sistema.models import RolSistema, PermisoRolModulo


DRY_RUN = False

COPIA_ROLES = [
    {
        "origen_id": 13,
        "destino_id": 25,
        "descripcion": "Jefe de área",
    },
    {
        "origen_id": 14,
        "destino_id": 26,
        "descripcion": "Operativo de área",
    },
    {
        "origen_id": 15,
        "destino_id": 27,
        "descripcion": "Auxiliar de área",
    },
]


def describir_permiso(permiso):
    modulo = getattr(permiso, "modulo", None)

    if modulo:
        nombre_modulo = getattr(modulo, "nombre", str(modulo))
    else:
        nombre_modulo = "Sin módulo"

    permisos_activos = []

    for field in PermisoRolModulo._meta.fields:
        if field.name in ["id", "rol", "modulo"]:
            continue

        if field.get_internal_type() == "BooleanField" and getattr(permiso, field.name):
            permisos_activos.append(field.name)

    permisos_texto = ", ".join(permisos_activos) if permisos_activos else "sin permisos activos"

    return f"{nombre_modulo} -> {permisos_texto}"


def construir_datos_permiso(permiso_origen, rol_destino):
    datos = {}

    for field in PermisoRolModulo._meta.fields:
        nombre_campo = field.name

        if nombre_campo == "id":
            continue

        if nombre_campo == "rol":
            datos[nombre_campo] = rol_destino
            continue

        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue

        datos[nombre_campo] = getattr(permiso_origen, nombre_campo)

    return datos


def copiar_permisos():
    print("====================================================")
    print(" COPIA DE PERMISOS: MESA DE AYUDA -> SOPORTE TÉCNICO")
    print("====================================================")

    if DRY_RUN:
        print("\nMODO ACTUAL: SIMULACIÓN")
        print("No se guardará nada.")
        print("Si todo se ve correcto, cambia DRY_RUN = False.")
    else:
        print("\nMODO ACTUAL: COPIA REAL")

    total_copiados = 0
    total_eliminados = 0

    with transaction.atomic():
        for item in COPIA_ROLES:
            print("\n----------------------------------------------------")
            print(f"Jerarquía: {item['descripcion']}")

            rol_origen = RolSistema.objects.filter(id=item["origen_id"]).first()
            rol_destino = RolSistema.objects.filter(id=item["destino_id"]).first()

            if not rol_origen:
                print(f"ERROR: No existe rol origen ID {item['origen_id']}")
                continue

            if not rol_destino:
                print(f"ERROR: No existe rol destino ID {item['destino_id']}")
                continue

            permisos_origen = PermisoRolModulo.objects.filter(
                rol=rol_origen
            ).select_related(
                "modulo"
            ).order_by(
                "modulo__nombre",
                "id"
            )

            permisos_destino = PermisoRolModulo.objects.filter(
                rol=rol_destino
            )

            print(f"Origen:  ID {rol_origen.id} | {rol_origen.nombre}")
            print(f"Destino: ID {rol_destino.id} | {rol_destino.nombre}")
            print(f"Permisos origen: {permisos_origen.count()}")
            print(f"Permisos actuales destino: {permisos_destino.count()}")

            if not permisos_origen.exists():
                print("AVISO: El rol origen no tiene permisos para copiar.")
                continue

            print("\nPermisos que se copiarán:")

            for permiso in permisos_origen:
                print("-", describir_permiso(permiso))

            if DRY_RUN:
                total_copiados += permisos_origen.count()
                continue

            eliminados, detalle_eliminados = permisos_destino.delete()
            total_eliminados += eliminados

            for permiso_origen in permisos_origen:
                datos_permiso = construir_datos_permiso(
                    permiso_origen=permiso_origen,
                    rol_destino=rol_destino
                )

                PermisoRolModulo.objects.create(**datos_permiso)
                total_copiados += 1

    print("\n====================================================")
    print("RESUMEN")
    print("====================================================")

    if DRY_RUN:
        print(f"Permisos que se copiarían: {total_copiados}")
        print("No se modificó la base de datos.")
    else:
        print(f"Permisos eliminados previamente en destino: {total_eliminados}")
        print(f"Permisos copiados al destino: {total_copiados}")

    print("\nProceso terminado.")


copiar_permisos()