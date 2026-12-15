from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.db import models
from .documentos import RequisitoDocumentalLicitacion


def ruta_empresarial(instance, filename):
    return f'licitaciones/empresas/{instance.documento.empresa_id}/{uuid4().hex}{Path(filename).suffix.lower()}'


class DocumentoEmpresaLicitacion(models.Model):
    empresa = models.ForeignKey('direccion.Empresa', on_delete=models.PROTECT, related_name='documentos_licitacion')
    categoria = models.CharField(max_length=20, choices=RequisitoDocumentalLicitacion.Categoria.choices)
    nombre = models.CharField(max_length=220)
    activo = models.BooleanField(default=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='documentos_empresa_licitacion_creados')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('nombre', 'pk')
        constraints = [models.UniqueConstraint(fields=('empresa','categoria','nombre'), name='lic_repo_nombre_unico')]

    def __str__(self):
        return self.nombre


class VersionDocumentoEmpresaLicitacion(models.Model):
    documento = models.ForeignKey(DocumentoEmpresaLicitacion, on_delete=models.PROTECT, related_name='versiones')
    version = models.PositiveIntegerField()
    archivo = models.FileField(upload_to=ruta_empresarial, max_length=255)
    nombre_original = models.CharField(max_length=255)
    tamano = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    vigencia_hasta = models.DateField(null=True, blank=True)
    nota = models.TextField(blank=True)
    cargado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='versiones_empresa_licitacion_cargadas')
    cargado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-version',)
        constraints = [models.UniqueConstraint(fields=('documento','version'), name='lic_repo_version_unica')]
