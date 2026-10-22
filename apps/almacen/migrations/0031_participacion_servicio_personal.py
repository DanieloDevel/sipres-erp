from datetime import datetime, time

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone


def crear_participaciones_historicas(apps, schema_editor):
    Preparacion = apps.get_model("almacen", "PreparacionServicioAlmacen")
    Participacion = apps.get_model("almacen", "ParticipacionServicioAlmacen")

    for preparacion in Preparacion.objects.exclude(fecha_programada__isnull=True).iterator():
        inicio = datetime.combine(
            preparacion.fecha_programada,
            preparacion.hora_programada or time.min,
        )
        if timezone.is_naive(inicio):
            inicio = timezone.make_aware(inicio, timezone.get_current_timezone())
        expediente_cerrado = (
            getattr(preparacion.requisicion, "expediente_id", None)
            and preparacion.requisicion.expediente.estado == "CERRADO"
        )
        vales = list(preparacion.vales_salida.all())
        visita_logisticamente_cerrada = bool(vales) and all(
            vale.estado in {"VISITA_TERMINADA", "CANCELADO"}
            for vale in vales
        )
        cancelada = preparacion.estado == "CANCELADA"
        cerrada = expediente_cerrado or visita_logisticamente_cerrada
        estado = "CANCELADA" if cancelada else ("LIBERADA" if cerrada else "ASIGNADA")
        cierre = preparacion.actualizado_en if cerrada else None
        cancelacion = preparacion.actualizado_en if cancelada else None

        objetos = []
        for trabajador in preparacion.instaladores_programados.all():
            objetos.append(Participacion(
                preparacion=preparacion,
                trabajador=trabajador,
                rol="RESPONSABLE_TECNICO",
                inicio_programado=inicio,
                asignada_por_id=preparacion.programada_por_id,
                fecha_asignacion=preparacion.fecha_programacion or preparacion.creado_en,
                estado=estado,
                fecha_liberacion=cierre,
                motivo_liberacion="Servicio histórico cerrado." if cierre else None,
                fecha_cancelacion=cancelacion,
                motivo_cancelacion="Visita histórica cancelada." if cancelacion else None,
            ))
        for trabajador in preparacion.participantes_adicionales.all():
            objetos.append(Participacion(
                preparacion=preparacion,
                trabajador=trabajador,
                rol="PARTICIPANTE_ADICIONAL",
                inicio_programado=inicio,
                asignada_por_id=preparacion.programada_por_id,
                fecha_asignacion=preparacion.fecha_programacion or preparacion.creado_en,
                estado=estado,
                fecha_liberacion=cierre,
                motivo_liberacion="Servicio histórico cerrado." if cierre else None,
                fecha_cancelacion=cancelacion,
                motivo_cancelacion="Visita histórica cancelada." if cancelacion else None,
            ))
        Participacion.objects.bulk_create(objetos)


class Migration(migrations.Migration):

    dependencies = [
        ("almacen", "0030_participantes_adicionales_servicio"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ParticipacionServicioAlmacen",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("rol", models.CharField(choices=[("RESPONSABLE_TECNICO", "Responsable técnico"), ("PARTICIPANTE_ADICIONAL", "Participante adicional")], max_length=30)),
                ("inicio_programado", models.DateTimeField()),
                ("fecha_asignacion", models.DateTimeField(default=timezone.now)),
                ("estado", models.CharField(choices=[("ASIGNADA", "Asignada"), ("LIBERADA", "Liberada"), ("CANCELADA", "Cancelada")], default="ASIGNADA", max_length=20)),
                ("fecha_liberacion", models.DateTimeField(blank=True, null=True)),
                ("motivo_liberacion", models.TextField(blank=True, null=True)),
                ("fecha_cancelacion", models.DateTimeField(blank=True, null=True)),
                ("motivo_cancelacion", models.TextField(blank=True, null=True)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("asignada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="participaciones_servicio_asignadas", to=settings.AUTH_USER_MODEL)),
                ("liberada_por", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="participaciones_servicio_liberadas", to=settings.AUTH_USER_MODEL)),
                ("preparacion", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="participaciones_personal", to="almacen.preparacionservicioalmacen")),
                ("trabajador", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="participaciones_servicio_almacen", to="recursos_humanos.trabajador")),
            ],
            options={
                "verbose_name": "Participación en servicio",
                "verbose_name_plural": "Participaciones en servicios",
                "ordering": ["inicio_programado", "pk"],
            },
        ),
        migrations.AddIndex(
            model_name="participacionservicioalmacen",
            index=models.Index(fields=["trabajador", "estado", "inicio_programado"], name="almacen_par_trabaja_b9001c_idx"),
        ),
        migrations.AddIndex(
            model_name="participacionservicioalmacen",
            index=models.Index(fields=["preparacion", "estado"], name="almacen_par_prepara_dbbecd_idx"),
        ),
        migrations.RunPython(crear_participaciones_historicas, migrations.RunPython.noop),
    ]
