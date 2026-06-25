from django.conf import settings
from django.db import models


class RolSistema(models.Model):
    class AreaSistema(models.TextChoices):
        ALMACENISTA = 'ALMACENISTA', 'Almacenista'
        VENTAS = 'VENTAS', 'Ventas'
        PROYECTOS = 'PROYECTOS', 'Proyectos'
        CONTADURIA = 'CONTADURIA', 'Contaduría'
        MESA_AYUDA = 'MESA_AYUDA', 'Mesa de ayuda'
        DIRECCION = 'DIRECCION', 'Dirección'
        LICITACIONES = 'LICITACIONES', 'Licitaciones'
        TECNICOS = 'TECNICOS', 'Técnicos'
        CHOFERES = 'CHOFERES', 'Choferes'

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

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Perfil de usuario del sistema'
        verbose_name_plural = 'Perfiles de usuario del sistema'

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

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Permiso individual por usuario y módulo'
        verbose_name_plural = 'Permisos individuales por usuario y módulo'
        unique_together = ('perfil', 'modulo')
        ordering = ['modulo__orden', 'modulo__nombre']

    def __str__(self):
        return f'{self.perfil.usuario.username} → {self.modulo.nombre}'