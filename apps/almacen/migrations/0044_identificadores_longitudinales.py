from django.db import migrations, models
from django.db.models import Q


def asignar_identificadores(apps, schema_editor):
    Unidad = apps.get_model("almacen", "UnidadLongitudinalAlmacen")
    Secuencia = apps.get_model("almacen", "ConsecutivoLongitudinalAlmacen")
    alias = schema_editor.connection.alias
    for presentacion, prefijo in (("BOBINA", "BOB"), ("TRAMO", "PED")):
        ultimo = 0
        for unidad in Unidad.objects.using(alias).filter(presentacion=presentacion).order_by("pk").iterator():
            ultimo += 1
            Unidad.objects.using(alias).filter(pk=unidad.pk).update(identificador=f"{prefijo}-{ultimo:05d}")
        Secuencia.objects.using(alias).create(prefijo=prefijo, ultimo=ultimo)


class Migration(migrations.Migration):
    dependencies = [("almacen", "0043_clave_captura_longitudinal")]
    operations = [
        migrations.CreateModel(name="ConsecutivoLongitudinalAlmacen", fields=[
            ("prefijo", models.CharField(max_length=3, primary_key=True, serialize=False, choices=[("BOB", "Bobina"), ("PED", "Pedacería")])),
            ("ultimo", models.PositiveBigIntegerField(default=0)),
        ], options={"constraints": [models.CheckConstraint(condition=Q(prefijo__in=["BOB", "PED"]), name="alm_long_consecutivo_prefijo")]}),
        migrations.AddField(model_name="unidadlongitudinalalmacen", name="identificador", field=models.CharField(max_length=24, unique=True, editable=False, null=True)),
        migrations.RunPython(asignar_identificadores, migrations.RunPython.noop),
        migrations.AlterField(model_name="unidadlongitudinalalmacen", name="identificador", field=models.CharField(max_length=24, unique=True, editable=False)),
        migrations.AddConstraint(model_name="unidadlongitudinalalmacen", constraint=models.CheckConstraint(condition=Q(presentacion="BOBINA", identificador__startswith="BOB-") | Q(presentacion="TRAMO", identificador__startswith="PED-"), name="alm_long_identificador_prefijo")),
    ]
