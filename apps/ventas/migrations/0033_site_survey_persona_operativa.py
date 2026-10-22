import django.db.models.deletion
from django.db import migrations, models


def vincular_asignaciones(apps, schema_editor):
    Persona = apps.get_model("recursos_humanos", "PersonaOperativa")
    Asignacion = apps.get_model("ventas", "SiteSurveyInstaladorAsignado")
    mapa = dict(Persona.objects.exclude(trabajador_id=None).values_list("trabajador_id", "pk"))
    usados = set(
        Asignacion.objects.filter(persona_operativa_id=None)
        .exclude(trabajador_id=None)
        .values_list("trabajador_id", flat=True)
    )
    if usados - set(mapa):
        raise RuntimeError(
            "Hay asignaciones de Site Survey sin PersonaOperativa; verifique el backfill antes de migrar."
        )
    for trabajador_id, persona_id in mapa.items():
        Asignacion.objects.filter(
            trabajador_id=trabajador_id, persona_operativa_id=None
        ).update(persona_operativa_id=persona_id)


class Migration(migrations.Migration):
    dependencies = [
        ("recursos_humanos", "0072_resguardos_persona_operativa"),
        ("ventas", "0032_adicionales_servicio"),
    ]
    operations = [
        migrations.AddField(
            model_name="sitesurveyinstaladorasignado", name="persona_operativa",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="asignaciones_site_survey", to="recursos_humanos.personaoperativa"),
        ),
        migrations.RunPython(vincular_asignaciones, migrations.RunPython.noop),
    ]
