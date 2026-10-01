from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("recursos_humanos", "0058_contrato_borrador_campos_legacy_opcionales"),
    ]

    operations = [
        migrations.AlterField(
            model_name="plantilladocumento",
            name="tipo_documento",
            field=models.CharField(
                choices=[
                    ("CONTRATO_PRUEBA_30_DIAS", "Contrato prueba 30 días"),
                    ("CONTRATO_1_ANIO", "Contrato 1 año"),
                    ("TIEMPO_INDETERMINADO", "Contrato por tiempo indeterminado"),
                    ("TIEMPO_DETERMINADO", "Contrato por tiempo determinado"),
                    ("OBRA_DETERMINADA", "Contrato por obra determinada"),
                    ("TEMPORADA", "Contrato por temporada"),
                    ("RESGUARDO", "Resguardo"),
                    ("RESGUARDO_COLECTIVO", "Resguardo colectivo"),
                    (
                        "RESGUARDO_COLECTIVO_COMPARTIDO",
                        "Resguardo colectivo de uso compartido",
                    ),
                    (
                        "RESGUARDO_COLECTIVO_INDIVIDUAL",
                        "Resguardo colectivo de asignación individual",
                    ),
                    ("FINIQUITO", "Finiquito"),
                    ("CARTA_VACACIONES", "Carta de vacaciones"),
                    ("CONSTANCIA_LABORAL", "Constancia laboral"),
                    ("ACTA_ADMINISTRATIVA", "Acta administrativa"),
                    ("MEMORANDUM", "Memorándum"),
                    ("CARTA_RECOMENDACION", "Carta de recomendación"),
                    ("RENUNCIA_VOLUNTARIA", "Renuncia voluntaria"),
                    ("OTRO", "Otro"),
                ],
                max_length=40,
            ),
        ),
    ]
