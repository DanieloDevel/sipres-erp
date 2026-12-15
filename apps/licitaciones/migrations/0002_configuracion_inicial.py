"""Configuración inicial sin alterar roles, permisos ni registros históricos."""
from django.db import migrations
from django.db.models import Q
from django.utils import timezone


def configurar(apps, schema_editor):
    alias = schema_editor.connection.alias
    Empresa = apps.get_model("direccion", "Empresa")
    Configuracion = apps.get_model("licitaciones", "ConfiguracionEmpresaLicitacion")
    Modulo = apps.get_model("sistema", "ModuloSistema")

    gds = list(Empresa.objects.using(alias).filter(nombre_comercial__iexact="GDS")[:2])
    if len(gds) > 1:
        raise RuntimeError("Existen varias empresas GDS: revisar antes de configurar Licitaciones.")
    if gds and gds[0].activa:
        configuraciones = Configuracion.objects.using(alias)
        configuraciones.get_or_create(
            empresa_id=gds[0].pk,
            defaults={"habilitada": True,
                      "predeterminada": not configuraciones.filter(predeterminada=True).exists()},
        )

    # No crear módulos ni reactivar permisos. Solo completar la ruta vacía.
    Modulo.objects.using(alias).filter(clave="LICITACIONES").filter(
        Q(url_name="") | Q(url_name__isnull=True)
    ).update(url_name="licitaciones:index", actualizado_en=timezone.now())


class Migration(migrations.Migration):
    dependencies = [
        ("licitaciones", "0001_initial"),
        ("sistema", "0023_permisos_prefacturacion"),
    ]
    # No revertir configuraciones o rutas que puedan haber sido utilizadas posteriormente.
    operations = [migrations.RunPython(configurar, migrations.RunPython.noop)]
