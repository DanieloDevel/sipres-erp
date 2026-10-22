import django.db.models.deletion
import django.utils.timezone
import uuid

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('sistema', '0011_permisos_entrada_manual_inventario'),
    ]

    operations = [
        migrations.AddField(
            model_name='permisorolmodulo',
            name='puede_ver_logs_operativos',
            field=models.BooleanField(
                default=False,
                verbose_name='Puede consultar logs operativos',
            ),
        ),
        migrations.AddField(
            model_name='permisousuariomodulo',
            name='puede_ver_logs_operativos',
            field=models.BooleanField(
                default=False,
                verbose_name='Puede consultar logs operativos',
            ),
        ),
        migrations.CreateModel(
            name='EventoOperativo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('ocurrido_en', models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ('modulo', models.CharField(db_index=True, max_length=50)),
                ('accion', models.CharField(db_index=True, max_length=100)),
                ('resultado', models.CharField(choices=[('EXITOSO', 'Exitoso'), ('RECHAZADO', 'Rechazado'), ('ERROR', 'Error'), ('REVERTIDO', 'Revertido')], db_index=True, max_length=20)),
                ('descripcion', models.CharField(max_length=500)),
                ('actor_tipo', models.CharField(choices=[('USUARIO', 'Usuario'), ('SISTEMA', 'Sistema'), ('API', 'API')], max_length=20)),
                ('actor_username_snapshot', models.CharField(max_length=150)),
                ('actor_nombre_snapshot', models.CharField(blank=True, max_length=300)),
                ('entidad_tipo', models.CharField(db_index=True, max_length=150)),
                ('entidad_id', models.CharField(blank=True, db_index=True, max_length=64)),
                ('entidad_etiqueta', models.CharField(blank=True, max_length=300)),
                ('expediente_id', models.BigIntegerField(blank=True, db_index=True, null=True)),
                ('documento_referencia', models.CharField(blank=True, db_index=True, max_length=180)),
                ('antes', models.JSONField(blank=True, default=dict)),
                ('despues', models.JSONField(blank=True, default=dict)),
                ('referencias', models.JSONField(blank=True, default=dict)),
                ('metadatos', models.JSONField(blank=True, default=dict)),
                ('correlacion_id', models.UUIDField(db_index=True, default=uuid.uuid4)),
                ('clave_deduplicacion', models.CharField(blank=True, max_length=180, null=True, unique=True)),
                ('origen', models.CharField(choices=[('WEB', 'Web'), ('API', 'API'), ('ADMIN', 'Administración'), ('PROCESO', 'Proceso automático')], max_length=20)),
                ('creado_en', models.DateTimeField(auto_now_add=True)),
                ('actor_usuario', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='eventos_operativos', to=settings.AUTH_USER_MODEL)),
                ('evento_padre', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='eventos_derivados', to='sistema.eventooperativo')),
            ],
            options={
                'verbose_name': 'Evento operativo',
                'verbose_name_plural': 'Eventos operativos',
                'ordering': ['-ocurrido_en', '-pk'],
                'indexes': [
                    models.Index(fields=['modulo', '-ocurrido_en'], name='sis_evt_mod_fecha_idx'),
                    models.Index(fields=['resultado', '-ocurrido_en'], name='sis_evt_res_fecha_idx'),
                    models.Index(fields=['actor_usuario', '-ocurrido_en'], name='sis_evt_actor_fecha_idx'),
                    models.Index(fields=['entidad_tipo', 'entidad_id'], name='sis_evt_entidad_idx'),
                    models.Index(fields=['documento_referencia'], name='sis_evt_documento_idx'),
                ],
            },
        ),
    ]
