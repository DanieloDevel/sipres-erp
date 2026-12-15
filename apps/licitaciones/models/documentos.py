from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.db import models


def ruta_documento(instance, filename):
    return f'licitaciones/{instance.requisito.expediente.uuid}/{uuid4().hex}{Path(filename).suffix.lower()}'


class RequisitoDocumentalLicitacion(models.Model):
    class Categoria(models.TextChoices):
        BASES = 'BASES', 'Bases y convocatoria'
        LEGAL = 'LEGAL', 'Legal y administrativa'
        TECNICA = 'TECNICA', 'Técnica'
        ECONOMICA = 'ECONOMICA', 'Económica'
        ANEXOS = 'ANEXOS', 'Anexos y formatos'
        OTROS = 'OTROS', 'Otros'

    expediente = models.ForeignKey('licitaciones.ExpedienteLicitacion', on_delete=models.PROTECT, related_name='requisitos_documentales')
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    nombre = models.CharField(max_length=220)
    obligatorio = models.BooleanField(default=True)
    observaciones = models.TextField(blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='requisitos_licitacion_creados')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('categoria', 'nombre', 'pk')
        constraints = [models.UniqueConstraint(fields=('expediente','categoria','nombre'), name='lic_req_nombre_unico')]

    def __str__(self):
        return self.nombre


class VersionDocumentoLicitacion(models.Model):
    requisito = models.ForeignKey(RequisitoDocumentalLicitacion, on_delete=models.PROTECT, related_name='versiones')
    version = models.PositiveIntegerField()
    archivo = models.FileField(upload_to=ruta_documento, max_length=255)
    nombre_original = models.CharField(max_length=255)
    tamano = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    nota = models.TextField(blank=True)
    origen_empresarial = models.ForeignKey('licitaciones.VersionDocumentoEmpresaLicitacion', on_delete=models.PROTECT, null=True, blank=True, related_name='usos_en_expedientes')
    cargado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='versiones_licitacion_cargadas')
    cargado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-version',)
        constraints = [models.UniqueConstraint(fields=('requisito','version'), name='lic_doc_version_unica')]
