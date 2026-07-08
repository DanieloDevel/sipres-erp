from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.recursos_humanos.models import Trabajador, DocumentoTrabajador


class ChecklistInduccion(models.Model):

    class EstadoChecklist(models.TextChoices):
        EN_PROCESO = 'EN_PROCESO', 'En proceso'
        LISTO_PARA_FIRMA = 'LISTO_PARA_FIRMA', 'Listo para firma física'
        FIRMADO_FISICO = 'FIRMADO_FISICO', 'Firmado físico'
        CANCELADO = 'CANCELADO', 'Cancelado'

    trabajador = models.ForeignKey(
        Trabajador,
        on_delete=models.SET_NULL,
        related_name='checklists_induccion',
        blank=True,
        null=True,
        verbose_name='Trabajador vinculado'
    )

    nombre_persona = models.CharField(
        max_length=220,
        blank=True,
        default='',
        verbose_name='Nombre completo de la persona'
    )

    empresa_texto = models.CharField(
        max_length=180,
        default='Grupo Desarrollador de Sistemas',
        verbose_name='Empresa'
    )

    area_texto = models.CharField(
        max_length=180,
        blank=True,
        null=True,
        verbose_name='Área'
    )

    puesto_texto = models.CharField(
        max_length=180,
        blank=True,
        null=True,
        verbose_name='Puesto'
    )

    fecha_induccion = models.DateField(
        default=timezone.now,
        verbose_name='Fecha de inducción'
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoChecklist.choices,
        default=EstadoChecklist.EN_PROCESO,
        verbose_name='Estado'
    )

    documento_generado = models.FileField(
        upload_to='reglamento/checklists_induccion/generados/',
        blank=True,
        null=True,
        verbose_name='Documento generado para firma física'
    )

    fecha_generacion_documento = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Fecha y hora de generación del documento'
    )

    documento_firmado = models.FileField(
        upload_to='reglamento/checklists_induccion/firmados/',
        blank=True,
        null=True,
        verbose_name='Documento firmado físicamente'
    )

    fecha_subida_firmado = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Fecha y hora de subida del documento firmado'
    )

    documento_expediente = models.ForeignKey(
        DocumentoTrabajador,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='checklists_induccion',
        verbose_name='Documento en expediente'
    )

    observaciones = models.TextField(
        blank=True,
        null=True,
        verbose_name='Observaciones'
    )

    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='checklists_induccion_registrados',
        verbose_name='Registrado por'
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Checklist de inducción'
        verbose_name_plural = 'Checklists de inducción'
        ordering = ['-fecha_induccion', '-id']
        indexes = [
            models.Index(fields=['fecha_induccion']),
            models.Index(fields=['estado']),
            models.Index(fields=['activo']),
            models.Index(fields=['nombre_persona']),
        ]

    def __str__(self):
        return f'Checklist de inducción - {self.nombre_mostrado}'

    @property
    def nombre_mostrado(self):
        if self.trabajador:
            return self.trabajador.nombre_completo

        return self.nombre_persona

    @property
    def empresa_mostrada(self):
        if self.trabajador and self.trabajador.empresa:
            return self.trabajador.empresa.nombre_comercial

        return self.empresa_texto or 'Sin empresa'

    @property
    def area_mostrada(self):
        if self.trabajador and self.trabajador.area:
            return self.trabajador.area.nombre

        return self.area_texto or 'Sin área'

    @property
    def puesto_mostrado(self):
        if self.trabajador and self.trabajador.puesto:
            return self.trabajador.puesto.nombre

        return self.puesto_texto or 'Sin puesto'

    @property
    def total_items(self):
        return self.detalles.count()

    @property
    def total_marcados(self):
        return self.detalles.filter(marcado=True).count()

    @property
    def esta_completo(self):
        total = self.total_items
        return total > 0 and self.total_marcados == total

    @property
    def porcentaje_avance(self):
        total = self.total_items

        if total == 0:
            return 0

        return round((self.total_marcados / total) * 100)

    @property
    def esta_firmado(self):
        return self.estado == self.EstadoChecklist.FIRMADO_FISICO

    @property
    def puede_generar_documento(self):
        return self.esta_completo and self.estado == self.EstadoChecklist.EN_PROCESO

    @property
    def puede_subir_firmado(self):
        return self.estado == self.EstadoChecklist.LISTO_PARA_FIRMA and bool(self.documento_generado)

    def clean(self):
        errores = {}

        if not self.nombre_persona and not self.trabajador:
            errores['nombre_persona'] = 'Debes escribir el nombre completo de la persona.'

        if self.estado == self.EstadoChecklist.FIRMADO_FISICO:
            if not self.documento_firmado:
                errores['documento_firmado'] = 'Debes subir el documento firmado físicamente.'

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ChecklistInduccionDetalle(models.Model):

    checklist = models.ForeignKey(
        ChecklistInduccion,
        on_delete=models.CASCADE,
        related_name='detalles',
        verbose_name='Checklist'
    )

    seccion = models.CharField(
        max_length=160,
        verbose_name='Sección'
    )

    clave = models.CharField(
        max_length=80,
        verbose_name='Clave'
    )

    descripcion = models.TextField(
        verbose_name='Descripción'
    )

    orden = models.PositiveSmallIntegerField(
        default=1,
        verbose_name='Orden'
    )

    marcado = models.BooleanField(
        default=False,
        verbose_name='Marcado'
    )

    marcado_en = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Fecha de marcado'
    )

    class Meta:
        verbose_name = 'Detalle de checklist de inducción'
        verbose_name_plural = 'Detalles de checklist de inducción'
        ordering = ['orden', 'id']
        unique_together = ('checklist', 'clave')

    def __str__(self):
        return f'{self.checklist} - {self.descripcion[:60]}'

    def save(self, *args, **kwargs):
        if self.marcado and not self.marcado_en:
            self.marcado_en = timezone.now()

        if not self.marcado:
            self.marcado_en = None

        super().save(*args, **kwargs)
        
class ReglamentoInterno(models.Model):

    class EstadoReglamento(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        VIGENTE = 'VIGENTE', 'Vigente'
        INACTIVO = 'INACTIVO', 'Inactivo'

    titulo = models.CharField(
        max_length=180,
        default='Reglamento Interno de Trabajo',
        verbose_name='Título'
    )

    version = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name='Versión'
    )

    descripcion = models.TextField(
        blank=True,
        null=True,
        verbose_name='Descripción'
    )

    archivo = models.FileField(
        upload_to='reglamento/reglamento_interno/',
        verbose_name='Archivo del reglamento'
    )

    estado = models.CharField(
        max_length=20,
        choices=EstadoReglamento.choices,
        default=EstadoReglamento.VIGENTE,
        verbose_name='Estado'
    )

    fecha_vigencia = models.DateField(
        blank=True,
        null=True,
        verbose_name='Fecha de vigencia'
    )

    publicado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='reglamentos_internos_publicados',
        verbose_name='Publicado por'
    )

    activo = models.BooleanField(default=True)

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Reglamento interno'
        verbose_name_plural = 'Reglamentos internos'
        ordering = ['-fecha_vigencia', '-id']
        indexes = [
            models.Index(fields=['estado']),
            models.Index(fields=['activo']),
            models.Index(fields=['fecha_vigencia']),
        ]

    def __str__(self):
        version = f' - {self.version}' if self.version else ''
        return f'{self.titulo}{version}'

    @property
    def es_vigente(self):
        return self.activo and self.estado == self.EstadoReglamento.VIGENTE

    @property
    def extension_archivo(self):
        if not self.archivo:
            return ''

        nombre = str(self.archivo.name or '').lower()

        if '.' not in nombre:
            return ''

        return nombre.split('.')[-1]

    @property
    def es_pdf(self):
        return self.extension_archivo == 'pdf'

    def clean(self):
        errores = {}

        if self.archivo:
            extension = self.extension_archivo

            extensiones_permitidas = ['pdf', 'doc', 'docx']

            if extension not in extensiones_permitidas:
                errores['archivo'] = 'Solo se permiten archivos PDF, DOC o DOCX.'

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()

        if self.estado == self.EstadoReglamento.VIGENTE and self.activo:
            ReglamentoInterno.objects.filter(
                activo=True,
                estado=self.EstadoReglamento.VIGENTE
            ).exclude(
                pk=self.pk
            ).update(
                estado=self.EstadoReglamento.INACTIVO
            )

        super().save(*args, **kwargs)