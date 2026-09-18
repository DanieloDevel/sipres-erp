from django.db import migrations


def renombrar_area_contable(apps, schema_editor):
    Area = apps.get_model(
        'recursos_humanos',
        'Area',
    )

    RolSistema = apps.get_model(
        'sistema',
        'RolSistema',
    )

    Area.objects.filter(
        area_sistema='CONTADURIA',
    ).update(
        nombre='Área contable',
    )

    nombres_roles = {
        'JEFE_AREA': 'Área contable - Jefe de área',
        'OPERATIVO_AREA': 'Área contable - Operativo de área',
        'AUXILIAR_AREA': 'Área contable - Auxiliar de área',
    }

    for jerarquia, nombre in nombres_roles.items():
        RolSistema.objects.filter(
            area='CONTADURIA',
            jerarquia=jerarquia,
        ).update(
            nombre=nombre,
        )


def revertir_area_contable(apps, schema_editor):
    Area = apps.get_model(
        'recursos_humanos',
        'Area',
    )

    RolSistema = apps.get_model(
        'sistema',
        'RolSistema',
    )

    Area.objects.filter(
        area_sistema='CONTADURIA',
    ).update(
        nombre='Contaduría',
    )

    nombres_roles = {
        'JEFE_AREA': 'Contaduría - Jefe de área',
        'OPERATIVO_AREA': 'Contaduría - Operativo de área',
        'AUXILIAR_AREA': 'Contaduría - Auxiliar de área',
    }

    for jerarquia, nombre in nombres_roles.items():
        RolSistema.objects.filter(
            area='CONTADURIA',
            jerarquia=jerarquia,
        ).update(
            nombre=nombre,
        )


class Migration(migrations.Migration):

    dependencies = [
        (
            'recursos_humanos',
            '0051_normalizar_roles_y_mapeos_usuario',
        ),
        (
            'sistema',
            '0009_alter_rolsistema_area',
        ),
    ]

    operations = [
        migrations.RunPython(
            renombrar_area_contable,
            revertir_area_contable,
        ),
    ]