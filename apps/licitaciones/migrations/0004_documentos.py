import apps.licitaciones.models.documentos
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('licitaciones', '0003_serie_folio'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name='RequisitoDocumentalLicitacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('categoria', models.CharField(choices=[('BASES','Bases y convocatoria'),('LEGAL','Legal y administrativa'),('TECNICA','Técnica'),('ECONOMICA','Económica'),('ANEXOS','Anexos y formatos'),('OTROS','Otros')], max_length=20)),
                ('nombre', models.CharField(max_length=220)),
                ('obligatorio', models.BooleanField(default=True)),
                ('observaciones', models.TextField(blank=True)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('creado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='requisitos_licitacion_creados', to=settings.AUTH_USER_MODEL)),
                ('expediente', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='requisitos_documentales', to='licitaciones.expedientelicitacion')),
            ],
            options={'ordering': ('categoria','nombre','pk'), 'constraints':[models.UniqueConstraint(fields=('expediente','categoria','nombre'),name='lic_req_nombre_unico')]},
        ),
        migrations.CreateModel(
            name='VersionDocumentoLicitacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('version', models.PositiveIntegerField()),
                ('archivo', models.FileField(max_length=255,upload_to=apps.licitaciones.models.documentos.ruta_documento)),
                ('nombre_original', models.CharField(max_length=255)),
                ('tamano', models.PositiveBigIntegerField()),
                ('sha256', models.CharField(max_length=64)),
                ('nota', models.TextField(blank=True)),
                ('cargado_en', models.DateTimeField(auto_now_add=True)),
                ('cargado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='versiones_licitacion_cargadas', to=settings.AUTH_USER_MODEL)),
                ('requisito', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='versiones', to='licitaciones.requisitodocumentallicitacion')),
            ],
            options={'ordering': ('-version',), 'constraints':[models.UniqueConstraint(fields=('requisito','version'),name='lic_doc_version_unica')]},
        ),
    ]
