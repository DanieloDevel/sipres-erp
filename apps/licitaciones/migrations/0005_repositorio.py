import apps.licitaciones.models.repositorio
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('licitaciones', '0004_documentos'), ('direccion','0004_salariominimogeneral'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='DocumentoEmpresaLicitacion', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('categoria', models.CharField(max_length=20, choices=[('BASES','Bases y convocatoria'),('LEGAL','Legal y administrativa'),('TECNICA','Técnica'),('ECONOMICA','Económica'),('ANEXOS','Anexos y formatos'),('OTROS','Otros')])),
            ('nombre', models.CharField(max_length=220)),
            ('activo', models.BooleanField(default=True)),
            ('creado_en', models.DateTimeField(auto_now_add=True)),
            ('creado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='documentos_empresa_licitacion_creados', to=settings.AUTH_USER_MODEL)),
            ('empresa', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='documentos_licitacion', to='direccion.empresa')),
        ], options={'ordering':('nombre','pk'), 'constraints':[models.UniqueConstraint(fields=('empresa','categoria','nombre'),name='lic_repo_nombre_unico')]}),
        migrations.CreateModel(name='VersionDocumentoEmpresaLicitacion', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('version', models.PositiveIntegerField()),
            ('archivo', models.FileField(max_length=255, upload_to=apps.licitaciones.models.repositorio.ruta_empresarial)),
            ('nombre_original', models.CharField(max_length=255)),
            ('tamano', models.PositiveBigIntegerField()),
            ('sha256', models.CharField(max_length=64)),
            ('vigencia_hasta', models.DateField(blank=True, null=True)),
            ('nota', models.TextField(blank=True)),
            ('cargado_en', models.DateTimeField(auto_now_add=True)),
            ('cargado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='versiones_empresa_licitacion_cargadas', to=settings.AUTH_USER_MODEL)),
            ('documento', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='versiones', to='licitaciones.documentoempresalicitacion')),
        ], options={'ordering':('-version',), 'constraints':[models.UniqueConstraint(fields=('documento','version'),name='lic_repo_version_unica')]}),
        migrations.AddField(model_name='versiondocumentolicitacion', name='origen_empresarial', field=models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name='usos_en_expedientes',to='licitaciones.versiondocumentoempresalicitacion')),
    ]
