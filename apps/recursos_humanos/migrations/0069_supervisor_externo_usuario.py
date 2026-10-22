import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def migrar_supervisores_con_cuenta(apps, schema_editor):
    PersonalExterno = apps.get_model("recursos_humanos", "PersonalExterno")
    for persona in PersonalExterno.objects.exclude(
        supervisor_trabajador_legacy__usuario_id__isnull=True
    ).select_related("supervisor_trabajador_legacy").iterator():
        persona.supervisor_interno_id = persona.supervisor_trabajador_legacy.usuario_id
        persona.supervisor_trabajador_legacy_id = None
        persona.save(update_fields=["supervisor_interno", "supervisor_trabajador_legacy"])


class Migration(migrations.Migration):

    dependencies = [
        ("recursos_humanos", "0068_personalexterno_estado_expediente_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameField(
            model_name="personalexterno",
            old_name="supervisor_interno",
            new_name="supervisor_trabajador_legacy",
        ),
        migrations.AlterField(
            model_name="personalexterno",
            name="supervisor_trabajador_legacy",
            field=models.ForeignKey(
                blank=True, editable=False, null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="externos_supervisados_legacy",
                to="recursos_humanos.trabajador",
            ),
        ),
        migrations.AddField(
            model_name="personalexterno",
            name="supervisor_interno",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="personal_externo_supervisado",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(migrar_supervisores_con_cuenta, migrations.RunPython.noop),
    ]
