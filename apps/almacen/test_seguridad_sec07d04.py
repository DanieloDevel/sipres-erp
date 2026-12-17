from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch, Mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from PIL import Image

from apps.almacen.services import compras_externas, bajas
from apps.almacen.models import CompraExternaServicio, PreparacionServicioAlmacen, BajaAlmacen
from apps.ventas.models import ExpedienteServicio
from apps.reglamento.forms import ChecklistInduccionFirmadoForm


def falso(nombre='evidencia.jpg', mime='image/jpeg'):
    return SimpleUploadedFile(nombre, b'contenido no permitido', content_type=mime)


def imagen(nombre='foto.png', mime='application/octet-stream'):
    buf = BytesIO()
    Image.new('RGB', (2, 2)).save(buf, format='PNG')
    return SimpleUploadedFile(nombre, buf.getvalue(), content_type=mime)


class SeguridadEvidenciasSEC07D04Tests(SimpleTestCase):
    def _compra(self, archivo):
        preparacion = SimpleNamespace(estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
            requisicion=SimpleNamespace(expediente=SimpleNamespace(estado=ExpedienteServicio.EstadoExpediente.CERRADO + '_prueba')))
        with patch.object(PreparacionServicioAlmacen.objects, 'select_for_update') as query, patch.object(CompraExternaServicio.objects, 'create') as crear:
            query.return_value.select_related.return_value.get.return_value = preparacion
            with self.assertRaises(compras_externas.ErrorCompraExterna):
                compras_externas.registrar_compra_externa_directa.__wrapped__(1, None, 'Material', 'PZA', '1', '10', 'Urgente', archivo)
            crear.assert_not_called()

    def test_comprobante_disfrazado_pdf(self):
        self._compra(falso('ticket.pdf', 'application/pdf'))

    def test_comprobante_extension_no_permitida(self):
        self._compra(falso('ticket.html', 'application/pdf'))

    def test_conciliacion_rechaza_imagen_falsa_antes_de_guardar(self):
        compra = Mock(estado=CompraExternaServicio.Estado.PENDIENTE_CONCILIACION, cantidad_comprada=Decimal('1'))
        with patch.object(CompraExternaServicio.objects, 'select_for_update') as query:
            query.return_value.select_related.return_value.get.return_value = compra
            with self.assertRaises(compras_externas.ErrorCompraExterna):
                compras_externas.conciliar_compra_externa.__wrapped__(1, None, '1', '0', '0', evidencia=falso())
            compra.save.assert_not_called()

    def test_conciliacion_rechaza_pdf_aunque_se_declare_imagen(self):
        compra = Mock(estado=CompraExternaServicio.Estado.PENDIENTE_CONCILIACION, cantidad_comprada=Decimal('1'))
        with patch.object(CompraExternaServicio.objects, 'select_for_update') as query:
            query.return_value.select_related.return_value.get.return_value = compra
            with self.assertRaises(compras_externas.ErrorCompraExterna):
                compras_externas.conciliar_compra_externa.__wrapped__(1, None, '1', '0', '0', evidencia=SimpleUploadedFile('foto.pdf', b'%PDF-1.4\n%%EOF', content_type='image/png'))
            compra.save.assert_not_called()

    def test_baja_rechaza_archivo_falso(self):
        baja = Mock(estado=BajaAlmacen.Estado.PENDIENTE_FIRMA)
        with patch.object(BajaAlmacen.objects, 'select_for_update') as query:
            query.return_value.get.return_value = baja
            with self.assertRaises(bajas.ErrorBajaAlmacen):
                bajas.cargar_formato_baja.__wrapped__(1, falso('firma.pdf', 'application/pdf'), None)
            baja.save.assert_not_called()

    def test_baja_acepta_imagen_real_sin_confiar_en_mime(self):
        baja = Mock(estado=BajaAlmacen.Estado.PENDIENTE_FIRMA)
        archivo = imagen()
        with patch.object(BajaAlmacen.objects, 'select_for_update') as query:
            query.return_value.get.return_value = baja
            bajas.cargar_formato_baja.__wrapped__(1, archivo, None)
        self.assertIs(baja.formato_firmado, archivo)
        self.assertEqual(baja.estado, BajaAlmacen.Estado.FIRMADA)
        baja.save.assert_called_once()

    def _form(self, archivo):
        form = ChecklistInduccionFirmadoForm()
        form.cleaned_data = {'documento_firmado': archivo}
        return form.clean_documento_firmado()

    def test_induccion_rechaza_documento_falso(self):
        with self.assertRaises(ValidationError):
            self._form(falso('firma.pdf', 'application/pdf'))

    def test_induccion_acepta_png_real(self):
        archivo = imagen()
        self.assertIs(self._form(archivo), archivo)
        self.assertEqual(archivo.tell(), 0)

    def test_induccion_conserva_limite_y_formatos(self):
        for archivo in (falso('firma.webp'), SimpleUploadedFile('firma.pdf', b'X' * (10 * 1024 * 1024 + 1))):
            with self.subTest(nombre=archivo.name), self.assertRaises(ValidationError):
                self._form(archivo)

    def test_importes_no_finitos(self):
        for valor in ('NaN', 'sNaN', 'Infinity', '-Infinity'):
            with self.subTest(valor=valor), self.assertRaises(compras_externas.ErrorCompraExterna):
                compras_externas._decimal(valor, 'Importe')
        self.assertEqual(compras_externas._decimal('1.25', 'Importe'), Decimal('1.25'))
