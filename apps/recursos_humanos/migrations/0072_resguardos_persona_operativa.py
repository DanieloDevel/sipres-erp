import django.db.models.deletion
from django.db import migrations, models


def vincular_resguardos(apps, schema_editor):
    Resguardo = apps.get_model("recursos_humanos", "ResguardoTrabajador")
    Persona = apps.get_model("recursos_humanos", "PersonaOperativa")
    mapa = dict(Persona.objects.exclude(trabajador_id=None).values_list("trabajador_id", "pk"))
    faltantes = set(
        Resguardo.objects.filter(persona_operativa_id=None)
        .exclude(trabajador_id=None)
        .values_list("trabajador_id", flat=True)
    ) - set(mapa)
    Participante = apps.get_model("recursos_humanos", "ParticipanteResguardoColectivo")
    faltantes.update(
        set(
            Participante.objects.filter(persona_operativa_id=None)
            .exclude(trabajador_id=None)
            .values_list("trabajador_id", flat=True)
        ) - set(mapa)
    )
    if faltantes:
        raise RuntimeError(
            "Existen resguardos cuyos trabajadores no tienen PersonaOperativa; "
            "ejecute y verifique el backfill antes de migrar."
        )
    for trabajador_id, persona_id in mapa.items():
        Resguardo.objects.filter(
            trabajador_id=trabajador_id, persona_operativa_id=None
        ).update(persona_operativa_id=persona_id)
    for trabajador_id, persona_id in mapa.items():
        Participante.objects.filter(
            trabajador_id=trabajador_id, persona_operativa_id=None
        ).update(persona_operativa_id=persona_id)


class Migration(migrations.Migration):
    dependencies = [("recursos_humanos", "0071_persona_operativa")]
    operations = [
        migrations.AddField(
            model_name="resguardotrabajador", name="persona_operativa",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="resguardos_individuales",
                to="recursos_humanos.personaoperativa",
            ),
        ),
        migrations.AddField(
            model_name="participanteresguardocolectivo", name="persona_operativa",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="participaciones_resguardos_colectivos", to="recursos_humanos.personaoperativa"),
        ),
        migrations.RunPython(vincular_resguardos, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="resguardotrabajador", name="trabajador",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="resguardos", to="recursos_humanos.trabajador",
            ),
        ),
        migrations.AddConstraint(
            model_name="resguardotrabajador",
            constraint=models.CheckConstraint(
                condition=models.Q(trabajador__isnull=False) | models.Q(persona_operativa__isnull=False),
                name="rrhh_resguardo_con_persona",
            ),
        ),
        migrations.RemoveConstraint(model_name="participanteresguardocolectivo", name="rrhh_res_col_participante_origen"),
        migrations.AddConstraint(
            model_name="participanteresguardocolectivo",
            constraint=models.CheckConstraint(condition=models.Q(trabajador__isnull=False) | models.Q(persona_operativa__isnull=False) | ~models.Q(nombre_externo=""), name="rrhh_res_col_participante_origen"),
        ),
        migrations.AddConstraint(
            model_name="participanteresguardocolectivo",
            constraint=models.UniqueConstraint(fields=("resguardo", "persona_operativa"), name="rrhh_res_col_persona_unica"),
        ),
    ]
