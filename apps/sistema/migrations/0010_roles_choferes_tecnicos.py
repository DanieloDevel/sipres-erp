from django.db import migrations


def crear_roles(apps, schema_editor):
    Rol = apps.get_model("sistema", "RolSistema")
    Modulo = apps.get_model("sistema", "ModuloSistema")
    Permiso = apps.get_model("sistema", "PermisoRolModulo")
    alias = schema_editor.connection.alias
    for area, etiqueta, modulo in (
        ("CHOFERES", "Choferes", "PARQUE_VEHICULAR"),
        ("TECNICOS", "Técnicos", "CENTRO_REPORTES"),
    ):
        for jerarquia, nombre in (
            ("JEFE_AREA", "Jefe de área"),
            ("AUXILIAR_AREA", "Auxiliar de área"),
        ):
            rol, creado = Rol.objects.using(alias).get_or_create(
                area=area, jerarquia=jerarquia,
                defaults={"nombre": f"{etiqueta} - {nombre}", "activo": True},
            )
            # No sobrescribir configuraciones de roles previamente existentes.
            if creado:
                destino = Modulo.objects.using(alias).filter(clave=modulo).first()
                if destino:
                    Permiso.objects.using(alias).get_or_create(
                        rol=rol, modulo=destino, defaults={"puede_ver": True},
                    )


class Migration(migrations.Migration):
    dependencies = [("sistema", "0009_alter_rolsistema_area")]
    operations = [migrations.RunPython(crear_roles, migrations.RunPython.noop)]
