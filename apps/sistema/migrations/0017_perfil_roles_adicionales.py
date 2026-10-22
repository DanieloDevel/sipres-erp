from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("sistema", "0016_permisos_granulares_y_seguridad_credencial"),
    ]

    operations = [
        migrations.AddField(
            model_name="perfilusuariosistema",
            name="roles_adicionales",
            field=models.ManyToManyField(
                blank=True,
                help_text=(
                    "Capacidades funcionales adicionales asignadas expresamente; "
                    "no sustituyen el rol principal."
                ),
                related_name="usuarios_adicionales",
                to="sistema.rolsistema",
                verbose_name="Roles adicionales",
            ),
        ),
    ]
