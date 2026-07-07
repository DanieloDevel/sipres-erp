from apps.sistema.models import RolSistema


ROLES_SOPORTE_TECNICO = [
    {
        "nombre": "Soporte técnico - Jefe de área",
        "area": "Soporte técnico",
        "jerarquia": "Jefe de área",
        "descripcion": "Rol para responsable del área de soporte técnico.",
    },
    {
        "nombre": "Soporte técnico - Operativo de área",
        "area": "Soporte técnico",
        "jerarquia": "Operativo de área",
        "descripcion": "Rol para personal operativo del área de soporte técnico.",
    },
    {
        "nombre": "Soporte técnico - Auxiliar de área",
        "area": "Soporte técnico",
        "jerarquia": "Auxiliar de área",
        "descripcion": "Rol para personal auxiliar del área de soporte técnico.",
    },
]


def modelo_tiene_campo(modelo, campo):
    try:
        modelo._meta.get_field(campo)
        return True
    except Exception:
        return False


print("Creando roles de Soporte técnico...\n")

for data in ROLES_SOPORTE_TECNICO:
    defaults = {}

    if modelo_tiene_campo(RolSistema, "descripcion"):
        defaults["descripcion"] = data["descripcion"]

    if modelo_tiene_campo(RolSistema, "activo"):
        defaults["activo"] = True

    rol, creado = RolSistema.objects.get_or_create(
        area=data["area"],
        jerarquia=data["jerarquia"],
        defaults={
            "nombre": data["nombre"],
            **defaults,
        }
    )

    cambios = []

    if rol.nombre != data["nombre"]:
        rol.nombre = data["nombre"]
        cambios.append("nombre")

    if modelo_tiene_campo(RolSistema, "descripcion") and not rol.descripcion:
        rol.descripcion = data["descripcion"]
        cambios.append("descripcion")

    if modelo_tiene_campo(RolSistema, "activo") and not rol.activo:
        rol.activo = True
        cambios.append("activo")

    if cambios:
        rol.save(update_fields=cambios)

    print(
        f"ID {rol.id} | {rol.nombre} | "
        f"Área: {rol.area} | Jerarquía: {rol.jerarquia} | Creado: {creado}"
    )

print("\nProceso terminado.")