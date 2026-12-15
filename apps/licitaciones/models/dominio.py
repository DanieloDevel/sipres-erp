"""Fundamentos persistentes de Licitaciones (LIC-RC1-B)."""
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class EstadoExpediente(models.TextChoices):
    BORRADOR = "BORRADOR", "Borrador"
    PENDIENTE_AUTORIZACION = "PENDIENTE_AUTORIZACION", "Pendiente de autorización"
    EN_PREPARACION = "EN_PREPARACION", "En preparación"
    EN_REVISION = "EN_REVISION", "En revisión"
    LISTA_PARA_PRESENTAR = "LISTA_PARA_PRESENTAR", "Lista para presentar"
    EN_ESPERA_FALLO = "EN_ESPERA_FALLO", "En espera de fallo"
    EN_CUMPLIMIENTO = "EN_CUMPLIMIENTO", "En cumplimiento"
    CERRADA = "CERRADA", "Cerrada"
    NO_PARTICIPA = "NO_PARTICIPA", "No participa"
    CANCELADA = "CANCELADA", "Cancelada"


class EstadoAutorizacion(models.TextChoices):
    PENDIENTE = "PENDIENTE", "Pendiente"
    AUTORIZADA = "AUTORIZADA", "Autorizada"
    RECHAZADA = "RECHAZADA", "Rechazada"
    CANCELADA = "CANCELADA", "Cancelada"


class ConfiguracionEmpresaLicitacion(models.Model):
    empresa = models.OneToOneField(
        "direccion.Empresa", on_delete=models.PROTECT,
        related_name="configuracion_licitaciones",
    )
    habilitada = models.BooleanField(default=False)
    predeterminada = models.BooleanField(default=False)
    observaciones = models.TextField(blank=True)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="configuraciones_licitacion_actualizadas",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["empresa_id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(predeterminada=False) | Q(habilitada=True),
                name="lic_pred_requiere_hab",
            ),
        ]

    def __str__(self):
        return str(self.empresa)

    def clean(self):
        super().clean()
        errores = {}
        if self.habilitada and self.empresa_id:
            if not self.empresa.activa:
                errores["habilitada"] = "La empresa institucional está inactiva."
        if self.predeterminada:
            if not self.habilitada:
                errores["predeterminada"] = "La empresa predeterminada debe estar habilitada."
            elif type(self).objects.filter(predeterminada=True).exclude(pk=self.pk).exists():
                errores["predeterminada"] = "Ya existe una empresa predeterminada."
        if errores:
            raise ValidationError(errores)


class DependenciaLicitacion(models.Model):
    nombre = models.CharField(max_length=255)
    siglas = models.CharField(max_length=60, blank=True)
    tipo = models.CharField(max_length=80, blank=True)
    rfc = models.CharField(max_length=20, blank=True)
    entidad_federativa = models.CharField(max_length=100, blank=True)
    municipio = models.CharField(max_length=120, blank=True)
    sitio_web = models.URLField(max_length=500, blank=True)
    correo_contacto = models.EmailField(blank=True)
    telefono = models.CharField(max_length=50, blank=True)
    observaciones = models.TextField(blank=True)
    activa = models.BooleanField(default=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="dependencias_licitacion_creadas",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre", "pk"]

    def __str__(self):
        return self.nombre


class ExpedienteLicitacion(models.Model):
    Estado = EstadoExpediente
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # El servicio de folios se incorporará en el siguiente incremento.
    folio = models.CharField(max_length=80, unique=True)
    empresa = models.ForeignKey(
        "direccion.Empresa", on_delete=models.PROTECT, related_name="expedientes_licitacion",
    )
    dependencia = models.ForeignKey(
        DependenciaLicitacion, on_delete=models.PROTECT, related_name="expedientes",
    )
    numero_procedimiento = models.CharField(max_length=160, blank=True)
    objeto = models.TextField()
    origen = models.CharField(max_length=80, blank=True)
    tipo_procedimiento = models.CharField(max_length=80, blank=True)
    url_convocatoria = models.URLField(max_length=1000, blank=True)
    fecha_publicacion = models.DateField(null=True, blank=True)
    fecha_limite = models.DateTimeField(null=True, blank=True)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="expedientes_licitacion_responsable",
    )
    estado = models.CharField(max_length=30, choices=EstadoExpediente.choices,
                              default=EstadoExpediente.BORRADOR)
    observaciones = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="expedientes_licitacion_creados",
    )
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="expedientes_licitacion_actualizados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]
        indexes = [
            models.Index(fields=["empresa", "estado"], name="lic_exp_empresa_estado"),
            models.Index(fields=["fecha_limite"], name="lic_exp_fecha_limite"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(version__gte=1), name="lic_exp_version_positiva"),
            models.CheckConstraint(condition=~Q(folio=""), name="lic_exp_folio_no_vacio"),
            models.CheckConstraint(condition=Q(estado__in=EstadoExpediente.values),
                                   name="lic_exp_estado_valido"),
        ]

    def __str__(self):
        return self.folio

    def clean(self):
        super().clean()
        errores = {}
        if not (self.folio or "").strip():
            errores["folio"] = "El folio interno es obligatorio."
        if not (self.objeto or "").strip():
            errores["objeto"] = "El objeto de la licitación es obligatorio."
        # Los expedientes históricos no se invalidan por desactivar un catálogo.
        if self._state.adding:
            if self.empresa_id and not ConfiguracionEmpresaLicitacion.objects.filter(
                empresa_id=self.empresa_id, empresa__activa=True, habilitada=True
            ).exists():
                errores["empresa"] = "La empresa no está habilitada para licitaciones."
            if self.dependencia_id and not self.dependencia.activa:
                errores["dependencia"] = "La dependencia está inactiva."
            if self.estado != EstadoExpediente.BORRADOR:
                errores["estado"] = "El expediente nuevo debe iniciar en borrador."
        if self.fecha_publicacion and self.fecha_limite:
            limite = self.fecha_limite
            if timezone.is_aware(limite):
                limite = timezone.localtime(limite)
            if limite.date() < self.fecha_publicacion:
                errores["fecha_limite"] = "La fecha límite no puede preceder a la publicación."
        if errores:
            raise ValidationError(errores)


class AutorizacionParticipacionLicitacion(models.Model):
    Estado = EstadoAutorizacion
    expediente = models.ForeignKey(
        ExpedienteLicitacion, on_delete=models.PROTECT, related_name="autorizaciones",
    )
    version = models.PositiveIntegerField(default=1)
    estado = models.CharField(max_length=16, choices=EstadoAutorizacion.choices,
                              default=EstadoAutorizacion.PENDIENTE)
    justificacion = models.TextField()
    snapshot = models.JSONField(default=dict, blank=True)
    solicitado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="solicitudes_participacion_licitacion",
    )
    solicitado_en = models.DateTimeField(default=timezone.now, editable=False)
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="resoluciones_participacion_licitacion",
    )
    resuelto_en = models.DateTimeField(null=True, blank=True)
    motivo_resolucion = models.TextField(blank=True)

    class Meta:
        ordering = ["expediente_id", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["expediente", "version"], name="lic_aut_exp_version_unica"),
            models.CheckConstraint(condition=Q(version__gte=1), name="lic_aut_version_positiva"),
            models.CheckConstraint(condition=Q(estado__in=EstadoAutorizacion.values),
                                   name="lic_aut_estado_valido"),
            models.CheckConstraint(
                condition=(Q(estado="PENDIENTE", resuelto_por__isnull=True,
                             resuelto_en__isnull=True, motivo_resolucion="") |
                           (Q(estado__in=["AUTORIZADA", "RECHAZADA", "CANCELADA"],
                              resuelto_por__isnull=False, resuelto_en__isnull=False)
                            & ~Q(motivo_resolucion=""))),
                name="lic_aut_resolucion_coherente",
            ),
        ]

    def __str__(self):
        return f"{self.expediente} / v{self.version}"

    def clean(self):
        super().clean()
        errores = {}
        if not (self.justificacion or "").strip():
            errores["justificacion"] = "La justificación es obligatoria."
        if not isinstance(self.snapshot, dict):
            errores["snapshot"] = "El snapshot debe ser un objeto JSON."
        if self.estado != EstadoAutorizacion.PENDIENTE and not (self.motivo_resolucion or "").strip():
            errores["motivo_resolucion"] = "La resolución debe tener un motivo."
        if self.resuelto_en and self.solicitado_en and self.resuelto_en < self.solicitado_en:
            errores["resuelto_en"] = "La resolución no puede preceder a la solicitud."
        if errores:
            raise ValidationError(errores)
