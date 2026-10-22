from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ventas", "0025_pagocotizacion"),
    ]

    operations = [
        migrations.AlterField(
            model_name="expedienteservicio",
            name="origen_solicitud",
            field=models.CharField(
                choices=[
                    ("CORREO", "Correo"),
                    ("WHATSAPP", "WhatsApp"),
                    ("LLAMADA", "Llamada"),
                    ("DOCUMENTO_FORMAL", "Documento formal"),
                    (
                        "VISITA_CLIENTE_GDS",
                        "Cliente visitó las oficinas de GDS",
                    ),
                    (
                        "VISITA_GDS_CLIENTE",
                        "Personal de GDS visitó el sitio del cliente",
                    ),
                    ("VISITA", "Visita (registro histórico sin especificar)"),
                    ("OTRO", "Otro"),
                ],
                default="WHATSAPP",
                max_length=30,
            ),
        ),
    ]
