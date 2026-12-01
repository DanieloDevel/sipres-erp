import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.finanzas.models import LoteCatalogoSAT
from apps.finanzas.services.catalogos_sat import (
    aprobar_lote,
    cargar_lote,
    promover_lote_sin_activar,
    validar_lote,
)
from apps.ventas.models import ClaveSAT


class CatalogosSATVersionadosTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp(prefix="sipres-sat-test-")
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.actor = get_user_model().objects.create_superuser(
            "admin-sat-test", email="admin@example.invalid", password="test"
        )

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def archivo(self, contenido):
        return SimpleUploadedFile(
            "c_ClaveProdServ.csv", contenido.encode("utf-8"), content_type="text/csv"
        )

    def cargar(self, contenido):
        return cargar_lote(
            actor=self.actor,
            tipo=LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV,
            archivo=self.archivo(contenido),
            origen_url="https://www.sat.gob.mx/consultas/catalogos",
            version_fuente="SAT-TEST-2026",
            fecha_publicacion="2026-11-01",
        )

    def test_staging_valida_aprueba_y_promueve_sin_activar(self):
        lote = self.cargar(
            "c_ClaveProdServ,Descripción,Fecha inicio de vigencia\n"
            "43231500,Software funcional,2026-01-01\n"
        )
        self.assertEqual(lote.estado, LoteCatalogoSAT.Estado.CARGADO)
        self.assertEqual(lote.registros.count(), 1)
        validar_lote(actor=self.actor, lote_id=lote.pk)
        aprobar_lote(actor=self.actor, lote_id=lote.pk)
        promover_lote_sin_activar(actor=self.actor, lote_id=lote.pk)
        clave = ClaveSAT.objects.get(clave="43231500")
        self.assertFalse(clave.activo)
        lote.refresh_from_db()
        self.assertEqual(lote.estado, LoteCatalogoSAT.Estado.PROMOVIDO)
        self.assertEqual(lote.reporte["promocion"]["activadas"], 0)

    def test_no_reemplaza_clave_operativa_existente(self):
        actual = ClaveSAT.objects.create(
            clave="43231500", descripcion="Descripción aprobada vigente", activo=True
        )
        lote = self.cargar(
            "c_ClaveProdServ,Descripción\n43231500,Descripción distinta de staging\n"
        )
        validar_lote(actor=self.actor, lote_id=lote.pk)
        aprobar_lote(actor=self.actor, lote_id=lote.pk)
        promover_lote_sin_activar(actor=self.actor, lote_id=lote.pk)
        actual.refresh_from_db()
        self.assertTrue(actual.activo)
        self.assertEqual(actual.descripcion, "Descripción aprobada vigente")

    def test_detecta_duplicados_y_bloquea_aprobacion(self):
        lote = self.cargar(
            "c_ClaveProdServ,Descripción\n43231500,Uno\n43231500,Dos\n"
        )
        validar_lote(actor=self.actor, lote_id=lote.pk)
        self.assertEqual(lote.registros.filter(valido=False).count(), 2)
        with self.assertRaises(ValidationError):
            aprobar_lote(actor=self.actor, lote_id=lote.pk)

    def test_rechaza_procedencia_no_oficial(self):
        with self.assertRaises(ValidationError):
            cargar_lote(
                actor=self.actor,
                tipo=LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV,
                archivo=self.archivo("c_ClaveProdServ,Descripción\n43231500,Uno\n"),
                origen_url="https://example.com/catalogo.xlsx",
                version_fuente="NO-OFICIAL",
                fecha_publicacion="2026-11-01",
            )
