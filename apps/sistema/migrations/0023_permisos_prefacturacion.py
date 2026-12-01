from django.db import migrations, models


NUEVOS_PERMISOS = (
    "puede_crear_prefactura",
    "puede_editar_prefactura",
    "puede_consultar_todas_prefacturas",
    "puede_reasignar_prefactura",
    "puede_confirmar_envio_prefactura",
    "puede_registrar_aceptacion_prefactura",
)


class Migration(migrations.Migration):
    dependencies = [("sistema", "0022_permisos_administracion_fiscal")]

    operations = [
        migrations.AddField(
            model_name=modelo,
            name=campo,
            field=models.BooleanField(default=False),
        )
        for modelo in ("permisorolmodulo", "permisousuariomodulo")
        for campo in NUEVOS_PERMISOS
    ]
