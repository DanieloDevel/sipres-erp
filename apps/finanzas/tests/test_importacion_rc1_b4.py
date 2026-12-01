import io
import zipfile
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from tempfile import TemporaryDirectory
from pathlib import Path
from openpyxl import Workbook

from apps.finanzas.models import LoteCatalogoSAT, RegistroCatalogoSATStaging
from apps.finanzas.services import catalogos_sat as sat
from apps.ventas.models import ClaveSAT


class ImportacionRC1B4Tests(TestCase):
    def setUp(self):
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.actor = get_user_model().objects.create_superuser('sat-b4', password='test')

    def cargar(self, contenido, nombre='catalogo.csv'):
        return sat.cargar_lote(actor=self.actor, tipo=LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV,
            archivo=SimpleUploadedFile(nombre, contenido), origen_url='https://www.sat.gob.mx/catalogo',
            version_fuente='TEST', fecha_publicacion='2026-01-01')

    def comprobar_rechazo(self, contenido, nombre='catalogo.csv'):
        with self.assertRaises(ValidationError):
            self.cargar(contenido, nombre)
        self.assertFalse(LoteCatalogoSAT.objects.exists())
        self.assertFalse(RegistroCatalogoSATStaging.objects.exists())
        self.assertFalse(ClaveSAT.objects.exists())
        self.assertFalse(any(p.is_file() for p in Path(self.media.name).rglob('*')))

    def test_limite_archivo(self):
        with patch.object(sat, 'MAX_ARCHIVO', 16):
            self.comprobar_rechazo(b'clave,descripcion\n43231500,Uno\n')

    def test_limite_filas_revierte_lotes_parciales(self):
        with patch.object(sat, 'MAX_FILAS', 3), patch.object(sat, 'TAM_LOTE', 1):
            self.comprobar_rechazo(b'clave,descripcion\n43231500,Uno\n43231501,Dos\n43231502,Tres\n')

    def test_limite_columnas(self):
        with patch.object(sat, 'MAX_COLUMNAS', 2):
            self.comprobar_rechazo(b'clave,descripcion\n43231500,Uno,Extra\n')

    def test_excel_danado(self):
        self.comprobar_rechazo(b'no es un excel', 'catalogo.xlsx')

    def test_limite_expansion(self):
        contenido = io.BytesIO()
        with zipfile.ZipFile(contenido, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('contenido.xml', b'x' * 4096)
        with patch.object(sat, 'MAX_DESCOMPRIMIDO', 1024):
            self.comprobar_rechazo(contenido.getvalue(), 'catalogo.xlsx')

    def test_csv_codificacion_invalida(self):
        self.comprobar_rechazo(b'clave,descripcion\n43231500,\xff\n')

    def test_duplicados_entre_lotes_de_insercion(self):
        with patch.object(sat, 'TAM_LOTE', 1):
            lote = self.cargar(b'clave,descripcion\n43231500,Uno\n43231501,Dos\n43231500,Tres\n')
        self.assertEqual(lote.registros.count(), 3)
        self.assertEqual(lote.registros.filter(valido=False).count(), 2)
        self.assertFalse(ClaveSAT.objects.exists())

    def test_excel_valido_y_hash(self):
        libro = Workbook()
        libro.active.append(['clave', 'descripcion'])
        libro.active.append(['43231500', 'Software'])
        contenido = io.BytesIO()
        libro.save(contenido)
        libro.close()
        lote = self.cargar(contenido.getvalue(), 'catalogo.xlsx')
        import hashlib
        self.assertEqual(lote.sha256, hashlib.sha256(contenido.getvalue()).hexdigest())
        self.assertEqual(lote.registros.get().numero_fila, 2)
        self.assertFalse(ClaveSAT.objects.exists())

    def test_lector_cierra_antes_del_archivo_en_error(self):
        contenido = io.BytesIO(b'clave,descripcion\n43231500,Uno,Extra\n')
        with patch.object(sat, 'MAX_COLUMNAS', 2), patch.object(sat, '_filas_csv', wraps=sat._filas_csv) as lector:
            # Conservar una referencia al lector permite comprobar su cierre determinista.
            real = lector._mock_wraps
            lectores = []
            def capturar(flujo):
                generador = real(flujo)
                lectores.append(generador)
                return generador
            lector.side_effect = capturar
            with self.assertRaises(ValidationError):
                list(sat._extraer_registros(contenido, 'catalogo.csv', LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV))
            self.assertEqual(len(lectores), 1)
            self.assertIsNone(lectores[0].gi_frame)
            self.assertFalse(contenido.closed)
