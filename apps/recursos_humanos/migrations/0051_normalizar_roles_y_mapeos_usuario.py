from django.db import migrations


def normalizar_roles_y_mapeos(apps, schema_editor):
    Area = apps.get_model(
        "recursos_humanos",
        "Area",
    )
    Puesto = apps.get_model(
        "recursos_humanos",
        "Puesto",
    )
    RolSistema = apps.get_model(
        "sistema",
        "RolSistema",
    )

    # =========================================================
    # ÁREAS LABORALES -> CÓDIGOS DEL SISTEMA
    # =========================================================

    areas = {
        "Almacén": "ALMACENISTA",
        "Choferes": "CHOFERES",
        "Cocina": "COCINA",
        "Contaduría": "CONTADURIA",
        "Dirección": "DIRECCION",
        "Licitaciones": "LICITACIONES",
        "Mesa de ayuda": "MESA_AYUDA",
        "Proyectos": "PROYECTOS",
        "Recursos Humanos": "RRHH",
        "Soporte técnico": "SOPORTE_TECNICO",
        "Técnicos": "TECNICOS",
        "Ventas": "VENTAS",
    }

    for nombre, codigo in areas.items():
        Area.objects.filter(
            nombre=nombre,
        ).update(
            area_sistema=codigo,
        )

    # =========================================================
    # PUESTOS -> JERARQUÍA DEL SISTEMA
    # =========================================================

    puestos = {
        "Jefe de área": "JEFE_AREA",
        "Operativo de área": "OPERATIVO_AREA",
        "Auxiliar de área": "AUXILIAR_AREA",
    }

    for nombre, codigo in puestos.items():
        Puesto.objects.filter(
            nombre=nombre,
        ).update(
            jerarquia_sistema=codigo,
        )

    # =========================================================
    # NORMALIZAR VALORES HISTÓRICOS DE ROLSISTEMA
    # =========================================================

    # Área de Cocina creada anteriormente con la etiqueta
    # visible en vez del código interno.
    RolSistema.objects.filter(
        area="Cocina",
    ).update(
        area="COCINA",
    )

    # Área de Soporte técnico creada anteriormente con la
    # etiqueta visible en vez del código interno.
    RolSistema.objects.filter(
        area="Soporte técnico",
    ).update(
        area="SOPORTE_TECNICO",
    )

    # Algunas jerarquías históricas también fueron guardadas
    # usando la etiqueta visible.
    jerarquias = {
        "Jefe de área": "JEFE_AREA",
        "Operativo de área": "OPERATIVO_AREA",
        "Auxiliar de área": "AUXILIAR_AREA",
    }

    for valor_antiguo, valor_nuevo in jerarquias.items():
        RolSistema.objects.filter(
            jerarquia=valor_antiguo,
        ).update(
            jerarquia=valor_nuevo,
        )


class Migration(migrations.Migration):

    dependencies = [
        (
            "recursos_humanos",
            "0050_area_area_sistema_puesto_jerarquia_sistema",
        ),
        (
            "sistema",
            "0008_perfilusuariosistema_debe_cambiar_password_and_more",
        ),
    ]

    operations = [
        migrations.RunPython(
            normalizar_roles_y_mapeos,
            migrations.RunPython.noop,
        ),
    ]