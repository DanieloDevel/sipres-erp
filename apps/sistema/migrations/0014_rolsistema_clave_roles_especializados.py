from django.db import migrations, models


def asignar_claves_estables(apps, schema_editor):
    RolSistema = apps.get_model("sistema", "RolSistema")
    for rol in RolSistema.objects.all().iterator():
        rol.clave = f"INSTITUCIONAL_{rol.area}_{rol.jerarquia}"
        rol.save(update_fields=["clave"])


class Migration(migrations.Migration):

    dependencies = [
        ("sistema", "0013_perfilusuariosistema_area_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="rolsistema",
            name="clave",
            field=models.CharField(blank=True, max_length=100, null=True, unique=True),
        ),
        migrations.RunPython(asignar_claves_estables, migrations.RunPython.noop),
        migrations.AlterUniqueTogether(
            name="rolsistema",
            unique_together=set(),
        ),
        migrations.AlterField(
            model_name="rolsistema",
            name="clave",
            field=models.CharField(max_length=100, unique=True),
        ),
        migrations.AlterModelOptions(
            name="rolsistema",
            options={
                "ordering": ["area", "jerarquia", "nombre"],
                "verbose_name": "Rol del sistema",
                "verbose_name_plural": "Roles del sistema",
            },
        ),
    ]
