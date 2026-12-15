from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [('licitaciones','0018_recepcion_sin_ubicacion'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(model_name='contratolicitacion', name='obligaciones_revisadas_en', field=models.DateTimeField(null=True,blank=True)),
        migrations.AddField(model_name='contratolicitacion', name='obligaciones_revisadas_por', field=models.ForeignKey(null=True,blank=True,on_delete=django.db.models.deletion.PROTECT,related_name='+',to=settings.AUTH_USER_MODEL)),
    ]
