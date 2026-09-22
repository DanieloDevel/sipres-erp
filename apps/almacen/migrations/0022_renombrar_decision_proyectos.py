from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0021_correccion_devolucion"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.RenameField("validacionrequisicionalmacen", "decision_ventas", "decision_proyectos"),
        migrations.RenameField("validacionrequisicionalmacen", "decision_ventas_por", "decision_proyectos_por"),
        migrations.RenameField("validacionrequisicionalmacen", "fecha_decision_ventas", "fecha_decision_proyectos"),
        migrations.RenameField("validacionrequisicionalmacen", "observaciones_ventas", "observaciones_proyectos"),
        migrations.RenameField("validacionrequisicionalmacen", "requiere_decision_ventas", "requiere_decision_proyectos"),
        migrations.AlterField(
            model_name="validacionrequisicionalmacen",
            name="decision_proyectos_por",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="decisiones_validacion_almacen_proyectos", to=settings.AUTH_USER_MODEL),
        ),
    ]
