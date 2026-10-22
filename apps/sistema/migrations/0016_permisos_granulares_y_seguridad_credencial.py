from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


GRANULARES = (
    "puede_preparar_material", "puede_entregar_material",
    "puede_conciliar_devolucion", "puede_ajustar_inventario",
    "puede_trasladar_inventario", "puede_resolver_incidencias",
    "puede_administrar_catalogos",
)


def depurar_catalogo_y_preparar_slots(apps, schema_editor):
    Modulo = apps.get_model("sistema", "ModuloSistema")
    PermisoRol = apps.get_model("sistema", "PermisoRolModulo")
    Entrega = apps.get_model("sistema", "EntregaCredencialInicial")

    Modulo.objects.filter(clave="DASHBOARD").delete()
    rrhh = Modulo.objects.filter(clave="RRHH").first()
    if rrhh:
        PermisoRol.objects.filter(
            modulo=rrhh, rol__clave__startswith="INSTITUCIONAL_CONTADURIA_"
        ).update(puede_ver=False, puede_crear=False, puede_editar=False,
                 puede_eliminar=False, puede_autorizar=False, puede_enviar=False)
        PermisoRol.objects.filter(
            modulo=rrhh, rol__clave="INSTITUCIONAL_DIRECCION_AUXILIAR_AREA"
        ).update(puede_ver=False, puede_crear=False, puede_editar=False,
                 puede_eliminar=False, puede_autorizar=False, puede_enviar=False)

    vistos = set()
    for entrega in Entrega.objects.filter(estado="PENDIENTE").order_by("pk"):
        if entrega.usuario_id in vistos:
            raise RuntimeError(
                "Existen varias fichas pendientes para un usuario; anule las "
                "duplicadas antes de aplicar esta migración."
            )
        vistos.add(entrega.usuario_id)
        entrega.pendiente_usuario_id = entrega.usuario_id
        entrega.save(update_fields=["pendiente_usuario"])


class Migration(migrations.Migration):
    dependencies = [
        ("recursos_humanos", "0070_trabajador_puede_realizar_instalaciones"),
        ("sistema", "0015_entregacredencialinicial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        *[
            migrations.AddField(
                model_name=modelo,
                name=campo,
                field=models.BooleanField(default=False),
            )
            for modelo in ("permisorolmodulo", "permisousuariomodulo")
            for campo in GRANULARES
        ],
        migrations.AddField(
            model_name="entregacredencialinicial",
            name="pendiente_usuario",
            field=models.OneToOneField(
                blank=True, editable=False, null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="entrega_credencial_pendiente",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.RunPython(depurar_catalogo_y_preparar_slots, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="entregacredencialinicial",
            name="sis_credencial_pendiente_usuario_uniq",
        ),
    ]
