from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [migrations.CreateModel(
        name="LimiteAutenticacion",
        fields=[
            ("clave", models.CharField(max_length=64, primary_key=True, serialize=False)),
            ("intentos", models.PositiveIntegerField(default=0)),
            ("vence", models.DateTimeField(db_index=True)),
        ],
    )]
