import django.db.models.deletion
from django.db import migrations, models


def vincular_operacion_historica(apps, schema_editor):
    Persona = apps.get_model("recursos_humanos", "PersonaOperativa")
    Participacion = apps.get_model("almacen", "ParticipacionServicioAlmacen")
    InstaladorVale = apps.get_model("almacen", "ValeSalidaAlmacenInstalador")
    Preparacion = apps.get_model("almacen", "PreparacionServicioAlmacen")
    mapa = dict(Persona.objects.exclude(trabajador_id=None).values_list("trabajador_id", "pk"))
    usados = set(Participacion.objects.values_list("trabajador_id", flat=True))
    usados.update(InstaladorVale.objects.values_list("trabajador_id", flat=True))
    for preparacion in Preparacion.objects.all().iterator():
        usados.update(preparacion.instaladores_programados.values_list("pk", flat=True))
        usados.update(preparacion.participantes_adicionales.values_list("pk", flat=True))
    usados.discard(None)
    if usados - set(mapa):
        raise RuntimeError(
            "Hay participantes históricos sin PersonaOperativa; verifique el backfill antes de migrar."
        )
    for trabajador_id, persona_id in mapa.items():
        Participacion.objects.filter(
            trabajador_id=trabajador_id, persona_operativa_id=None
        ).update(persona_operativa_id=persona_id)
        InstaladorVale.objects.filter(
            trabajador_id=trabajador_id, persona_operativa_id=None
        ).update(persona_operativa_id=persona_id)
    for preparacion in Preparacion.objects.all().iterator():
        responsables = [mapa[item] for item in preparacion.instaladores_programados.values_list("pk", flat=True) if item in mapa]
        acompanantes = [mapa[item] for item in preparacion.participantes_adicionales.values_list("pk", flat=True) if item in mapa]
        preparacion.instaladores_operativos.add(*responsables)
        preparacion.participantes_operativos.add(*acompanantes)


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0037_solicitud_reprogramacion_almacen"),
        ("recursos_humanos", "0072_resguardos_persona_operativa"),
    ]
    operations = [
        migrations.AddField(
            model_name="participacionservicioalmacen", name="persona_operativa",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="participaciones_servicio_almacen", to="recursos_humanos.personaoperativa"),
        ),
        migrations.AddField(model_name="preparacionservicioalmacen", name="instaladores_operativos", field=models.ManyToManyField(blank=True, related_name="visitas_servicio_responsable", to="recursos_humanos.personaoperativa")),
        migrations.AddField(model_name="preparacionservicioalmacen", name="participantes_operativos", field=models.ManyToManyField(blank=True, related_name="visitas_servicio_acompanante", to="recursos_humanos.personaoperativa")),
        migrations.AddField(
            model_name="valesalidaalmaceninstalador", name="persona_operativa",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="vales_salida_almacen", to="recursos_humanos.personaoperativa"),
        ),
        migrations.AddField(
            model_name="valesalidaalmacen", name="receptor_persona",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="vales_material_recibidos", to="recursos_humanos.personaoperativa"),
        ),
        migrations.AddField(model_name="valesalidaalmaceninstalador", name="es_custodio", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="valesalidaalmaceninstalador", name="fecha_asignacion_custodia", field=models.DateTimeField(blank=True, null=True)),
        migrations.RunPython(vincular_operacion_historica, migrations.RunPython.noop),
        migrations.AlterField(model_name="participacionservicioalmacen", name="trabajador", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="participaciones_servicio_almacen", to="recursos_humanos.trabajador")),
        migrations.AlterField(model_name="valesalidaalmaceninstalador", name="trabajador", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="vales_salida_almacen", to="recursos_humanos.trabajador")),
        migrations.AddIndex(model_name="participacionservicioalmacen", index=models.Index(fields=["persona_operativa", "estado", "inicio_programado"], name="almacen_par_persona_6f6c99_idx")),
        migrations.AddConstraint(model_name="participacionservicioalmacen", constraint=models.CheckConstraint(condition=models.Q(trabajador__isnull=False) | models.Q(persona_operativa__isnull=False), name="almacen_participacion_con_persona")),
        migrations.AddConstraint(model_name="valesalidaalmaceninstalador", constraint=models.UniqueConstraint(fields=("vale", "persona_operativa"), name="almacen_vale_persona_unica")),
        migrations.AddConstraint(model_name="valesalidaalmaceninstalador", constraint=models.CheckConstraint(condition=models.Q(trabajador__isnull=False) | models.Q(persona_operativa__isnull=False), name="almacen_vale_instalador_con_persona")),
    ]
