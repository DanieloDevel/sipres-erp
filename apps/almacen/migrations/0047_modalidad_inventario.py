from django.db import migrations, models
from django.db.models import Q


def clasificar_historial(apps, schema_editor):
    db = schema_editor.connection.alias
    producto = apps.get_model("almacen", "ProductoAlmacen")
    plan = apps.get_model("almacen", "PlanInventarioLongitudinal")
    captura = apps.get_model("almacen", "RegularizacionLongitudinalAlmacen")
    unidad = apps.get_model("almacen", "UnidadLongitudinalAlmacen")
    # Evidencia explícita existente; no inferir por nombre, categoría o unidad de medida.
    producto.objects.using(db).filter(
        Q(pk__in=plan.objects.using(db).values("producto_id"))
        | Q(pk__in=captura.objects.using(db).values("producto_id"))
        | Q(pk__in=unidad.objects.using(db).filter(existencia__isnull=False).values("existencia__producto_id"))
    ).update(modalidad_inventario="LONGITUDINAL")


class Migration(migrations.Migration):
    dependencies = [("almacen", "0046_catalogo_longitudinal_directo")]
    operations = [
        migrations.AddField(model_name="productoalmacen", name="modalidad_inventario", field=models.CharField(max_length=15, choices=[("CONVENCIONAL", "Convencional"), ("LONGITUDINAL", "Longitudinal")], default="CONVENCIONAL", help_text="Longitudinal: catálogo de bobinas, rollos y pedacería por metraje.")),
        migrations.RunPython(clasificar_historial, migrations.RunPython.noop),
        migrations.AddConstraint(model_name="productoalmacen", constraint=models.CheckConstraint(condition=Q(modalidad_inventario__in=["CONVENCIONAL", "LONGITUDINAL"]), name="alm_modalidad_inventario_valida")),
    ]
