from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("almacen", "0010_alter_preparacionserviciodetalle_options_and_more"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="existenciaalmacen",
            constraint=models.CheckConstraint(
                condition=models.Q(("cantidad_total__gte", 0)),
                name="almacen_exist_total_gte_0",
            ),
        ),
        migrations.AddConstraint(
            model_name="existenciaalmacen",
            constraint=models.CheckConstraint(
                condition=models.Q(("cantidad_reservada__gte", 0)),
                name="almacen_exist_res_gte_0",
            ),
        ),
        migrations.AddConstraint(
            model_name="existenciaalmacen",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("cantidad_reservada__lte", models.F("cantidad_total"))
                ),
                name="almacen_exist_res_lte_total",
            ),
        ),
        migrations.AddConstraint(
            model_name="existenciaalmacen",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "cantidad_disponible",
                        models.F("cantidad_total") - models.F("cantidad_reservada"),
                    )
                ),
                name="almacen_exist_disp_eq_calc",
            ),
        ),
        migrations.AddConstraint(
            model_name="reservamaterialalmacen",
            constraint=models.CheckConstraint(
                condition=models.Q(("cantidad__gt", 0)),
                name="almacen_reserva_cantidad_gt_0",
            ),
        ),
    ]
