from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("ventas", "0023_cotizacion_envio_proyectos"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.RenameField("requisicionmaterialventa", "ventas_reviso_resultado_almacen", "proyectos_reviso_resultado_almacen"),
        migrations.RenameField("requisicionmaterialventa", "fecha_revision_resultado_ventas", "fecha_revision_resultado_proyectos"),
        migrations.RenameField("requisicionmaterialventa", "resultado_ventas_revisado_por", "resultado_proyectos_revisado_por"),
        migrations.AlterField(
            model_name="requisicionmaterialventa",
            name="resultado_proyectos_revisado_por",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="resultados_almacen_revisados_proyectos", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name="requisicionmaterialventa",
            name="resultado_almacen_enviado_por",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="resultados_almacen_enviados_proyectos", to=settings.AUTH_USER_MODEL),
        ),
    ]
