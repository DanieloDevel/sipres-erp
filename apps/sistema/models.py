from time import timezone
import uuid
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone as django_timezone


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
        COMPRAS = 'COMPRAS', 'Compras'

    class Jerarquia(models.TextChoices):
        JEFE_AREA = 'JEFE_AREA', 'Jefe de área'
        OPERATIVO_AREA = 'OPERATIVO_AREA', 'Operativo de área'
        AUXILIAR_AREA = 'AUXILIAR_AREA', 'Auxiliar de área'

    clave = models.CharField(max_length=100, unique=True)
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
        ordering = ['area', 'jerarquia', 'nombre']

    @classmethod
    def clave_institucional(cls, area, jerarquia):
        return f"INSTITUCIONAL_{area}_{jerarquia}"

    def clean(self):
        super().clean()
        self.clave = (self.clave or self.clave_institucional(self.area, self.jerarquia)).strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{2,99}", self.clave):
            raise ValidationError({"clave": "Usa una clave estable con letras, números y guiones bajos."})

    def save(self, *args, **kwargs):
        if not self.clave:
            self.clave = self.clave_institucional(self.area, self.jerarquia)
        self.clave = self.clave.strip().upper()
        super().save(*args, **kwargs)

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
    puede_registrar_entrada_manual = models.BooleanField(
        default=False,
        verbose_name='Puede registrar entradas manuales de inventario',
    )
    puede_ver_logs_operativos = models.BooleanField(
        default=False,
        verbose_name='Puede consultar logs operativos',
    )
    puede_preparar_material = models.BooleanField(default=False)
    puede_entregar_material = models.BooleanField(default=False)
    puede_conciliar_devolucion = models.BooleanField(default=False)
    puede_ajustar_inventario = models.BooleanField(default=False)
    puede_trasladar_inventario = models.BooleanField(default=False)
    puede_resolver_incidencias = models.BooleanField(default=False)
    puede_administrar_catalogos = models.BooleanField(default=False)
    puede_registrar_pago = models.BooleanField(default=False)
    puede_administrar_folios = models.BooleanField(default=False)
    puede_administrar_emisores = models.BooleanField(default=False)
    puede_administrar_configuracion_fiscal = models.BooleanField(default=False)
    puede_crear_prefactura = models.BooleanField(default=False)
    puede_editar_prefactura = models.BooleanField(default=False)
    puede_consultar_todas_prefacturas = models.BooleanField(default=False)
    puede_reasignar_prefactura = models.BooleanField(default=False)
    puede_confirmar_envio_prefactura = models.BooleanField(default=False)
    puede_registrar_aceptacion_prefactura = models.BooleanField(default=False)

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

    roles_adicionales = models.ManyToManyField(
        RolSistema,
        blank=True,
        related_name='usuarios_adicionales',
        verbose_name='Roles adicionales',
        help_text=(
            'Capacidades funcionales adicionales asignadas expresamente; '
            'no sustituyen el rol principal.'
        ),
    )

    trabajador = models.OneToOneField(
        'recursos_humanos.Trabajador',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='perfil_sistema'
    )

    empresa = models.ForeignKey(
        'direccion.Empresa', on_delete=models.PROTECT, blank=True, null=True,
        related_name='perfiles_sistema',
    )
    area = models.ForeignKey(
        'recursos_humanos.Area', on_delete=models.PROTECT, blank=True, null=True,
        related_name='perfiles_sistema',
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

    @property
    def tipo_persona(self):
        if self.trabajador_id:
            return "TRABAJADOR"
        if hasattr(self.usuario, "personal_externo"):
            return "PERSONAL_EXTERNO"
        return "USUARIO_SISTEMA"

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
            'registrar_entrada_manual': 'puede_registrar_entrada_manual',
            'ver_logs_operativos': 'puede_ver_logs_operativos',
            'preparar_material': 'puede_preparar_material',
            'entregar_material': 'puede_entregar_material',
            'conciliar_devolucion': 'puede_conciliar_devolucion',
            'ajustar_inventario': 'puede_ajustar_inventario',
            'trasladar_inventario': 'puede_trasladar_inventario',
            'resolver_incidencias': 'puede_resolver_incidencias',
            'administrar_catalogos': 'puede_administrar_catalogos',
            'registrar_pago': 'puede_registrar_pago',
            'administrar_folios': 'puede_administrar_folios',
            'administrar_emisores': 'puede_administrar_emisores',
            'administrar_configuracion_fiscal': 'puede_administrar_configuracion_fiscal',
            'crear_prefactura': 'puede_crear_prefactura',
            'editar_prefactura': 'puede_editar_prefactura',
            'consultar_todas_prefacturas': 'puede_consultar_todas_prefacturas',
            'reasignar_prefactura': 'puede_reasignar_prefactura',
            'confirmar_envio_prefactura': 'puede_confirmar_envio_prefactura',
            'registrar_aceptacion_prefactura': 'puede_registrar_aceptacion_prefactura',
        }.get(permiso)

        if not campo_permiso:
            return False

        permiso_usuario = PermisoUsuarioModulo.objects.filter(
            perfil=self,
            modulo__clave=modulo_clave,
        ).first()

        if permiso_usuario and getattr(permiso_usuario, campo_permiso, False):
            return True

        roles_ids = list(
            self.roles_adicionales.filter(activo=True).values_list('pk', flat=True)
        )
        if self.rol_id and self.rol.activo:
            roles_ids.append(self.rol_id)

        if roles_ids:
            permiso_rol = PermisoRolModulo.objects.filter(
                rol_id__in=roles_ids,
                modulo__clave=modulo_clave,
                **{campo_permiso: True},
            ).order_by('pk').first()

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
    puede_preparar_material = models.BooleanField(default=False)
    puede_entregar_material = models.BooleanField(default=False)
    puede_conciliar_devolucion = models.BooleanField(default=False)
    puede_ajustar_inventario = models.BooleanField(default=False)
    puede_trasladar_inventario = models.BooleanField(default=False)
    puede_resolver_incidencias = models.BooleanField(default=False)
    puede_administrar_catalogos = models.BooleanField(default=False)
    puede_registrar_pago = models.BooleanField(default=False)
    puede_administrar_folios = models.BooleanField(default=False)
    puede_administrar_emisores = models.BooleanField(default=False)
    puede_administrar_configuracion_fiscal = models.BooleanField(default=False)
    puede_crear_prefactura = models.BooleanField(default=False)
    puede_editar_prefactura = models.BooleanField(default=False)
    puede_consultar_todas_prefacturas = models.BooleanField(default=False)
    puede_reasignar_prefactura = models.BooleanField(default=False)
    puede_confirmar_envio_prefactura = models.BooleanField(default=False)
    puede_registrar_aceptacion_prefactura = models.BooleanField(default=False)
    puede_registrar_entrada_manual = models.BooleanField(
        default=False,
        verbose_name='Puede registrar entradas manuales de inventario',
    )
    puede_ver_logs_operativos = models.BooleanField(
        default=False,
        verbose_name='Puede consultar logs operativos',
    )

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
        """Compatibilidad para avisos dirigidos a una sola persona."""
        if not self.leida:
            from django.utils import timezone as django_timezone

            self.leida = True
            self.fecha_leida = django_timezone.now()
            self.save(update_fields=[
                'leida',
                'fecha_leida',
                'actualizado_en',
            ])

    def marcar_como_leida_por(self, usuario):
        """Registra lectura individual sin cerrar un aviso compartido."""
        if self.usuario_destino_id:
            if self.usuario_destino_id != getattr(usuario, "pk", None):
                raise ValidationError("La notificación pertenece a otro usuario.")
            self.marcar_como_leida()
            return None
        lectura, _ = LecturaNotificacionSistema.objects.get_or_create(
            notificacion=self,
            usuario=usuario,
        )
        return lectura


class LecturaNotificacionSistema(models.Model):
    """Lectura independiente de una notificación compartida por área."""

    notificacion = models.ForeignKey(
        NotificacionSistema,
        on_delete=models.CASCADE,
        related_name="lecturas",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lecturas_notificaciones_sistema",
    )
    leida_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Lectura de notificación del sistema"
        verbose_name_plural = "Lecturas de notificaciones del sistema"
        constraints = [
            models.UniqueConstraint(
                fields=["notificacion", "usuario"],
                name="sistema_lectura_notificacion_usuario_unica",
            ),
        ]
        indexes = [
            models.Index(
                fields=["usuario", "notificacion"],
                name="sistema_lec_usuario_notif_idx",
            ),
        ]


class EntregaCredencialInicial(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de entrega"
        ENTREGADA = "ENTREGADA", "Entregada"
        ANULADA = "ANULADA", "Anulada"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="entregas_credencial_inicial",
    )
    # MySQL/MariaDB ignoran restricciones únicas condicionales. Este “slot”
    # nullable aplica una unicidad portable únicamente mientras la entrega está
    # pendiente; los estados terminales liberan el slot.
    pendiente_usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="entrega_credencial_pendiente", null=True, blank=True,
        editable=False,
    )
    trabajador = models.ForeignKey(
        "recursos_humanos.Trabajador", on_delete=models.PROTECT,
        related_name="entregas_credencial_inicial",
    )
    folio = models.CharField(max_length=40, unique=True)
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.PENDIENTE,
    )
    ficha_nombre = models.CharField(max_length=180)
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="credenciales_iniciales_creadas",
    )
    creada_en = models.DateTimeField(auto_now_add=True)
    entregada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="credenciales_iniciales_entregadas",
    )
    entregada_en = models.DateTimeField(null=True, blank=True)
    anulada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="credenciales_iniciales_anuladas",
    )
    anulada_en = models.DateTimeField(null=True, blank=True)
    motivo_anulacion = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ("-creada_en", "-pk")

    def save(self, *args, **kwargs):
        self.pendiente_usuario_id = (
            self.usuario_id if self.estado == self.Estado.PENDIENTE else None
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"pendiente_usuario"}
        return super().save(*args, **kwargs)


class EventoOperativo(models.Model):
    """Registro transversal, compacto e inmutable de una operación relevante.

    Los historiales especializados continúan siendo la fuente de detalle de cada
    módulo. La protección de ``save``/``delete`` cubre el ORM ordinario, no SQL
    directo ni ``QuerySet.update``; esas vías requieren permisos MySQL limitados.
    """

    class Resultado(models.TextChoices):
        EXITOSO = 'EXITOSO', 'Exitoso'
        RECHAZADO = 'RECHAZADO', 'Rechazado'
        ERROR = 'ERROR', 'Error'
        REVERTIDO = 'REVERTIDO', 'Revertido'

    class ActorTipo(models.TextChoices):
        USUARIO = 'USUARIO', 'Usuario'
        SISTEMA = 'SISTEMA', 'Sistema'
        API = 'API', 'API'

    class Origen(models.TextChoices):
        WEB = 'WEB', 'Web'
        API = 'API', 'API'
        ADMIN = 'ADMIN', 'Administración'
        PROCESO = 'PROCESO', 'Proceso automático'

    ocurrido_en = models.DateTimeField(default=django_timezone.now, db_index=True)
    modulo = models.CharField(max_length=50, db_index=True)
    accion = models.CharField(max_length=100, db_index=True)
    resultado = models.CharField(max_length=20, choices=Resultado.choices, db_index=True)
    descripcion = models.CharField(max_length=500)
    actor_tipo = models.CharField(max_length=20, choices=ActorTipo.choices)
    actor_usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eventos_operativos',
    )
    actor_username_snapshot = models.CharField(max_length=150)
    actor_nombre_snapshot = models.CharField(max_length=300, blank=True)
    entidad_tipo = models.CharField(max_length=150, db_index=True)
    entidad_id = models.CharField(max_length=64, blank=True, db_index=True)
    entidad_etiqueta = models.CharField(max_length=300, blank=True)
    expediente_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    documento_referencia = models.CharField(max_length=180, blank=True, db_index=True)
    antes = models.JSONField(default=dict, blank=True)
    despues = models.JSONField(default=dict, blank=True)
    referencias = models.JSONField(default=dict, blank=True)
    metadatos = models.JSONField(default=dict, blank=True)
    correlacion_id = models.UUIDField(default=uuid.uuid4, db_index=True)
    evento_padre = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='eventos_derivados',
    )
    clave_deduplicacion = models.CharField(
        max_length=180,
        null=True,
        blank=True,
        unique=True,
    )
    origen = models.CharField(max_length=20, choices=Origen.choices)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Evento operativo'
        verbose_name_plural = 'Eventos operativos'
        ordering = ['-ocurrido_en', '-pk']
        indexes = [
            models.Index(fields=['modulo', '-ocurrido_en'], name='sis_evt_mod_fecha_idx'),
            models.Index(fields=['resultado', '-ocurrido_en'], name='sis_evt_res_fecha_idx'),
            models.Index(fields=['actor_usuario', '-ocurrido_en'], name='sis_evt_actor_fecha_idx'),
            models.Index(fields=['entidad_tipo', 'entidad_id'], name='sis_evt_entidad_idx'),
            models.Index(fields=['documento_referencia'], name='sis_evt_documento_idx'),
        ]

    def __str__(self):
        return f'{self.ocurrido_en:%Y-%m-%d %H:%M:%S} · {self.modulo} · {self.accion}'

    def save(self, *args, **kwargs):
        if self.pk or not kwargs.get('force_insert', False):
            raise ValidationError(
                'Los eventos operativos son inmutables y solo pueden insertarse.'
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Los eventos operativos no pueden eliminarse.')
