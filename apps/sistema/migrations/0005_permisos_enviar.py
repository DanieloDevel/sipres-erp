from django.db import migrations, models
from django.db.models import F


def copiar_permiso_editar_ventas(apps, schema_editor):
    """Conserva el acceso operativo existente al habilitar la acción enviar."""

    ModuloSistema = apps.get_model("sistema", "ModuloSistema")
    PermisoRolModulo = apps.get_model("sistema", "PermisoRolModulo")
    PermisoUsuarioModulo = apps.get_model("sistema", "PermisoUsuarioModulo")

    modulo_ventas = ModuloSistema.objects.filter(clave="VENTAS").first()
    if not modulo_ventas:
        return

    PermisoRolModulo.objects.filter(
        modulo=modulo_ventas,
    ).update(puede_enviar=F("puede_editar"))
    PermisoUsuarioModulo.objects.filter(
        modulo=modulo_ventas,
    ).update(puede_enviar=F("puede_editar"))


def limpiar_permiso_enviar(apps, schema_editor):
    PermisoRolModulo = apps.get_model("sistema", "PermisoRolModulo")
    PermisoUsuarioModulo = apps.get_model("sistema", "PermisoUsuarioModulo")

    PermisoRolModulo.objects.update(puede_enviar=False)
    PermisoUsuarioModulo.objects.update(puede_enviar=False)


class Migration(migrations.Migration):
    dependencies = [
        ("sistema", "0004_notificacionsistema"),
    ]

    operations = [
        migrations.AddField(
            model_name="permisorolmodulo",
            name="puede_enviar",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="permisousuariomodulo",
            name="puede_enviar",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(
            copiar_permiso_editar_ventas,
            reverse_code=limpiar_permiso_enviar,
        ),
    ]
