from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone
from pathlib import Path

def organigrama_empresa_upload_to(instance, filename):
    extension = Path(filename).suffix.lower()

    marca_tiempo = timezone.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    return (
        f"direccion/organigramas/"
        f"empresa_{instance.pk}/"
        f"organigrama_{marca_tiempo}{extension}"
    )

class Empresa(models.Model):
    nombre_comercial = models.CharField(
        max_length=120,
        verbose_name='Nombre comercial'
    )

    razon_social = models.CharField(
        max_length=255,
        verbose_name='Razón social'
    )

    rfc = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name='RFC'
    )

    domicilio_fiscal = models.TextField(
        blank=True,
        null=True,
        verbose_name='Domicilio fiscal'
    )

    representante_legal = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name='Representante legal'
    )

    lugar_firma = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name='Lugar de firma'
    )

    activa = models.BooleanField(
        default=True,
        verbose_name='Activa'
    )

    organigrama_pdf = models.FileField(
        upload_to=organigrama_empresa_upload_to,
        blank=True,
        null=True,
        verbose_name='Organigrama',
    )

    organigrama_actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='organigramas_empresa_actualizados',
        verbose_name='Organigrama actualizado por',
    )

    organigrama_actualizado_en = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Organigrama actualizado en',
    )

    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Empresa'
        verbose_name_plural = 'Empresas'
        ordering = ['nombre_comercial']

    def __str__(self):
        return self.nombre_comercial


class ConfiguracionSalarioContractual(models.Model):
    nombre = models.CharField(max_length=160, verbose_name='Nombre o referencia')
    monto_diario = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Monto diario contractual',
    )
    vigencia_inicio = models.DateField(verbose_name='Inicio de vigencia')
    vigencia_fin = models.DateField(blank=True, null=True, verbose_name='Fin de vigencia')
    fundamento_observaciones = models.TextField(
        blank=True,
        null=True,
        verbose_name='Fundamento u observaciones',
    )
    activa = models.BooleanField(default=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='configuraciones_salario_contractual_creadas',
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuración de salario contractual'
        verbose_name_plural = 'Configuraciones de salario contractual'
        ordering = ['-vigencia_inicio', '-id']

    def __str__(self):
        return f'{self.nombre}: ${self.monto_diario} diarios'

    @property
    def vigente_hoy(self):
        hoy = timezone.localdate()
        return self.activa and self.vigencia_inicio <= hoy and (
            self.vigencia_fin is None or self.vigencia_fin >= hoy
        )

    def clean(self):
        errores = {}
        if self.monto_diario is not None and self.monto_diario <= 0:
            errores['monto_diario'] = 'El monto diario debe ser mayor que cero.'
        if self.vigencia_fin and self.vigencia_fin < self.vigencia_inicio:
            errores['vigencia_fin'] = 'El fin de vigencia no puede ser anterior al inicio.'
        if self.activa and self.vigencia_inicio:
            traslapadas = ConfiguracionSalarioContractual.objects.filter(
                activa=True,
            ).exclude(pk=self.pk).filter(
                Q(vigencia_fin__isnull=True) | Q(vigencia_fin__gte=self.vigencia_inicio)
            )
            if self.vigencia_fin:
                traslapadas = traslapadas.filter(vigencia_inicio__lte=self.vigencia_fin)
            if traslapadas.exists():
                errores['vigencia_inicio'] = (
                    'La vigencia se traslapa con otra configuración activa.'
                )
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class SalarioMinimoGeneral(models.Model):
    anio = models.PositiveSmallIntegerField(
        unique=True,
        verbose_name='Año',
    )
    monto_diario = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name='Monto diario',
    )
    vigencia_inicio = models.DateField(verbose_name='Inicio de vigencia')
    vigencia_fin = models.DateField(verbose_name='Fin de vigencia')
    fuente_referencia = models.CharField(
        max_length=255,
        verbose_name='Fuente o referencia de la resolución',
    )
    observaciones = models.TextField(blank=True, null=True)
    activo = models.BooleanField(default=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='salarios_minimos_generales_creados',
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Salario mínimo general'
        verbose_name_plural = 'Salarios mínimos generales'
        ordering = ['-vigencia_inicio', '-id']
        constraints = [
            models.CheckConstraint(
                condition=Q(monto_diario__gt=0),
                name='direccion_smg_monto_positivo',
            ),
            models.CheckConstraint(
                condition=Q(vigencia_fin__gte=models.F('vigencia_inicio')),
                name='direccion_smg_vigencia_valida',
            ),
        ]

    def __str__(self):
        return f'{self.anio}: ${self.monto_diario} diarios'

    @property
    def vigente_hoy(self):
        hoy = timezone.localdate()
        return (
            self.activo
            and self.vigencia_inicio <= hoy <= self.vigencia_fin
        )

    def clean(self):
        errores = {}
        if self.monto_diario is not None and self.monto_diario <= 0:
            errores['monto_diario'] = 'El monto diario debe ser mayor que cero.'
        if (
            self.vigencia_inicio
            and self.vigencia_fin
            and self.vigencia_fin < self.vigencia_inicio
        ):
            errores['vigencia_fin'] = (
                'El fin de vigencia no puede ser anterior al inicio.'
            )
        if self.activo and self.vigencia_inicio and self.vigencia_fin:
            traslapados = type(self).objects.filter(activo=True).exclude(pk=self.pk)
            traslapados = traslapados.filter(
                vigencia_inicio__lte=self.vigencia_fin,
                vigencia_fin__gte=self.vigencia_inicio,
            )
            if traslapados.exists():
                errores['vigencia_inicio'] = (
                    'La vigencia se traslapa con otro salario mínimo general activo.'
                )
        if self.pk and self.contratos_validados.exists():
            original = type(self).objects.get(pk=self.pk)
            for field_name in (
                'anio',
                'monto_diario',
                'vigencia_inicio',
                'vigencia_fin',
            ):
                if getattr(self, field_name) != getattr(original, field_name):
                    errores[field_name] = (
                        'Este valor ya fue utilizado para validar contratos y no '
                        'puede modificarse.'
                    )
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
