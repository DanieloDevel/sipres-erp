from time import timezone

from django.conf import settings
from django.db import models


class RolSistema(models.Model):
    class AreaSistema(models.TextChoices):
        ALMACENISTA = 'ALMACENISTA', 'Almacenista'
        VENTAS = 'VENTAS', 'Ventas'
        PROYECTOS = 'PROYECTOS', 'Proyectos'
        CONTADURIA = 'CONTADURIA', 'Área contable'
        MESA_AYUDA = 'MESA_AYUDA', 'Mesa de ayuda'
        DIRECCION = 'DIRECCION', 'Dirección'
        LICITACIONES = 'LICITACIONES', 'Licitaciones'
        RRHH = 'RRHH', 'Recursos Humanos'
        TECNICOS = 'TECNICOS', 'Técnicos'
        CHOFERES = 'CHOFERES', 'Choferes'
        COCINA = 'COCINA', 'Cocina'
        SOPORTE_TECNICO = 'SOPORTE_TECNICO', 'Soporte técnico'

    class Jerarquia(models.TextChoices):
        JEFE_AREA = 'JEFE_AREA', 'Jefe de área'
        OPERATIVO_AREA = 'OPERATIVO_AREA', 'Operativo de área'
        AUXILIAR_AREA = 'AUXILIAR_AREA', 'Auxiliar de área'

    nombre = models.CharField(max_length=150)
    area = models.CharField(max_length=40, choices=AreaSistema.choices)
    jerarquia = models.CharField(max_length=40, choices=Jerarquia.choices)
    descripcion = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Rol del sistema'
        verbose_name_plural = 'Roles del sistema'
        unique_together = ('area', 'jerarquia')
        ordering = ['area', 'jerarquia']

    def __str__(self):
        return self.nombre


class ModuloSistema(models.Model):
    clave = models.CharField(max_length=80, unique=True)
    nombre = models.CharField(max_length=120)
    icono = models.CharField(max_length=80, default='bi bi-circle')
    url_name = models.CharField(max_length=160, blank=True, null=True)
    orden = models.PositiveIntegerField(default=0)
    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Módulo del sistema'
        verbose_name_plural = 'Módulos del sistema'
        ordering = ['orden', 'nombre']

    def __str__(self):
        return self.nombre


class PermisoRolModulo(models.Model):
    rol = models.ForeignKey(
        RolSistema,
        on_delete=models.CASCADE,
        related_name='permisos_modulo'
    )

    modulo = models.ForeignKey(
        ModuloSistema,
        on_delete=models.CASCADE,
        related_name='permisos_roles'
    )

    puede_ver = models.BooleanField(default=False)
    puede_crear = models.BooleanField(default=False)
    puede_editar = models.BooleanField(default=False)
    puede_eliminar = models.BooleanField(default=False)
    puede_autorizar = models.BooleanField(default=False)
    puede_enviar = models.BooleanField(default=False)

    class Meta:
        verbose_name = 'Permiso por rol y módulo'
        verbose_name_plural = 'Permisos por rol y módulo'
        unique_together = ('rol', 'modulo')
        ordering = ['rol__area', 'rol__jerarquia', 'modulo__orden']

    def __str__(self):
        return f'{self.rol} → {self.modulo}'


class PerfilUsuarioSistema(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='perfil_sistema'
    )

    rol = models.ForeignKey(
        RolSistema,
        on_delete=models.PROTECT,
        related_name='usuarios',
        blank=True,
        null=True
    )

    trabajador = models.OneToOneField(
        'recursos_humanos.Trabajador',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='perfil_sistema'
    )

    activo = models.BooleanField(default=True)

    debe_cambiar_password = models.BooleanField(
        default=False,
        verbose_name='Debe cambiar contraseña',
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Perfil de usuario del sistema'
        verbose_name_plural = 'Perfiles de usuario del sistema'

    def tiene_permiso(self, modulo_clave, permiso='ver'):
        if not self.activo:
            return False

        if not modulo_clave:
            return False

        campo_permiso = {
            'ver': 'puede_ver',
            'crear': 'puede_crear',
            'editar': 'puede_editar',
            'eliminar': 'puede_eliminar',
            'autorizar': 'puede_autorizar',
            'enviar': 'puede_enviar',
        }.get(permiso)

        if not campo_permiso:
            return False

        permiso_usuario = PermisoUsuarioModulo.objects.filter(
            perfil=self,
            modulo__clave=modulo_clave,
        ).first()

        if permiso_usuario and getattr(permiso_usuario, campo_permiso, False):
            return True

        if self.rol:
            permiso_rol = PermisoRolModulo.objects.filter(
                rol=self.rol,
                modulo__clave=modulo_clave,
            ).first()

            if permiso_rol and getattr(permiso_rol, campo_permiso, False):
                return True

        return False

    def __str__(self):
        return self.usuario.username


class PermisoUsuarioModulo(models.Model):
    perfil = models.ForeignKey(
        PerfilUsuarioSistema,
        on_delete=models.CASCADE,
        related_name='permisos_modulo_usuario'
    )

    modulo = models.ForeignKey(
        ModuloSistema,
        on_delete=models.CASCADE,
        related_name='permisos_usuarios'
    )

    puede_ver = models.BooleanField(default=False)
    puede_crear = models.BooleanField(default=False)
    puede_editar = models.BooleanField(default=False)
    puede_eliminar = models.BooleanField(default=False)
    puede_autorizar = models.BooleanField(default=False)
    puede_enviar = models.BooleanField(default=False)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Permiso individual por usuario y módulo'
        verbose_name_plural = 'Permisos individuales por usuario y módulo'
        unique_together = ('perfil', 'modulo')
        ordering = ['modulo__orden', 'modulo__nombre']

    def __str__(self):
        return f'{self.perfil.usuario.username} → {self.modulo.nombre}'


class NotificacionSistema(models.Model):

    class TipoNotificacion(models.TextChoices):
        INFO = 'INFO', 'Información'
        ALERTA = 'ALERTA', 'Alerta'
        ADVERTENCIA = 'ADVERTENCIA', 'Advertencia'
        EXITO = 'EXITO', 'Éxito'

    class ModuloDestino(models.TextChoices):
        DIRECCION = 'DIRECCION', 'Dirección'
        RRHH = 'RRHH', 'Recursos Humanos'
        VENTAS = 'VENTAS', 'Ventas'
        ALMACEN = 'ALMACEN', 'Almacén'
        COMPRAS = 'COMPRAS', 'Compras'
        PROYECTOS = 'PROYECTOS', 'Proyectos'
        FINANZAS = 'FINANZAS', 'Finanzas'
        GENERAL = 'GENERAL', 'General'

    titulo = models.CharField(
        max_length=180,
        verbose_name='Título'
    )

    mensaje = models.TextField(
        verbose_name='Mensaje'
    )

    tipo = models.CharField(
        max_length=20,
        choices=TipoNotificacion.choices,
        default=TipoNotificacion.INFO,
        verbose_name='Tipo'
    )

    modulo_origen = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        verbose_name='Módulo origen'
    )

    modulo_destino = models.CharField(
        max_length=80,
        choices=ModuloDestino.choices,
        default=ModuloDestino.GENERAL,
        verbose_name='Módulo destino'
    )

    usuario_destino = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name='notificaciones_sistema',
        verbose_name='Usuario destino'
    )

    url_destino = models.CharField(
        max_length=300,
        blank=True,
        null=True,
        verbose_name='URL destino'
    )

    tab_id = models.CharField(
        max_length=120,
        blank=True,
        null=True,
        verbose_name='ID de pestaña'
    )

    tab_title = models.CharField(
        max_length=160,
        blank=True,
        null=True,
        verbose_name='Título de pestaña'
    )

    tab_icon = models.CharField(
        max_length=80,
        blank=True,
        null=True,
        verbose_name='Icono de pestaña'
    )

    referencia_modelo = models.CharField(
        max_length=120,
        blank=True,
        null=True,
        verbose_name='Modelo de referencia'
    )

    referencia_id = models.PositiveIntegerField(
        blank=True,
        null=True,
        verbose_name='ID de referencia'
    )

    leida = models.BooleanField(
        default=False,
        verbose_name='Leída'
    )

    fecha_leida = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Fecha de lectura'
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Notificación del sistema'
        verbose_name_plural = 'Notificaciones del sistema'
        ordering = ['-creado_en', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['modulo_destino', 'referencia_modelo', 'referencia_id'],
                name='sistema_notificacion_referencia_unica',
            ),
        ]

    def __str__(self):
        return f'{self.titulo} - {self.get_modulo_destino_display()}'

    def marcar_como_leida(self):
        if not self.leida:
            from django.utils import timezone as django_timezone

            self.leida = True
            self.fecha_leida = django_timezone.now()
            self.save(update_fields=[
                'leida',
                'fecha_leida',
                'actualizado_en',
            ])
