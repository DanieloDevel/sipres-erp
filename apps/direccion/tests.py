from datetime import date
from decimal import Decimal
import tempfile
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.recursos_humanos.models import ContratoTrabajador, Trabajador
from apps.sistema.models import NotificacionSistema
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo

from .models import ConfiguracionSalarioContractual, Empresa, SalarioMinimoGeneral

from .services.alertas_salario_minimo_service import (
    EVENTO_SALARIO_MINIMO_PENDIENTE,
    sincronizar_alerta_salario_minimo_siguiente_anio,
)
from .services.salarios_service import (
    asignar_salario_contractual,
    obtener_configuracion_salarial_vigente,
    obtener_salario_minimo_general_vigente,
)


class ConfiguracionSalarioContractualTests(TestCase):
    def crear_configuracion(self, **kwargs):
        datos = {
            'nombre': 'Valor de prueba 2026',
            'monto_diario': Decimal('315.04'),
            'vigencia_inicio': date(2026, 1, 1),
            'vigencia_fin': date(2026, 12, 31),
            'activa': True,
        }
        datos.update(kwargs)
        return ConfiguracionSalarioContractual.objects.create(**datos)

    def test_rechaza_vigencias_activas_traslapadas(self):
        self.crear_configuracion()
        with self.assertRaises(ValidationError):
            self.crear_configuracion(
                nombre='Valor alterno',
                vigencia_inicio=date(2026, 6, 1),
                vigencia_fin=None,
            )

    def test_selecciona_configuracion_segun_fecha_del_contrato(self):
        configuracion = self.crear_configuracion()
        encontrada = obtener_configuracion_salarial_vigente(date(2026, 8, 1))
        self.assertEqual(encontrada, configuracion)

    def test_falla_si_no_hay_configuracion_para_la_fecha(self):
        with self.assertRaisesMessage(ValidationError, 'No existe una configuración'):
            obtener_configuracion_salarial_vigente(date(2026, 8, 1))

    def test_asignacion_congela_monto_en_contrato(self):
        configuracion = self.crear_configuracion()
        contrato = ContratoTrabajador(fecha_inicio=date(2026, 8, 1))

        asignar_salario_contractual(contrato)

        self.assertEqual(contrato.configuracion_salarial, configuracion)
        self.assertEqual(contrato.salario_contractual_diario, Decimal('315.04'))


class SalarioMinimoGeneralTests(TestCase):
    def crear_salario_minimo(self, **kwargs):
        datos = {
            'anio': 2026,
            'monto_diario': Decimal('315.04'),
            'vigencia_inicio': date(2026, 1, 1),
            'vigencia_fin': date(2026, 12, 31),
            'fuente_referencia': 'Resolución 2026',
            'activo': True,
        }
        datos.update(kwargs)
        return SalarioMinimoGeneral.objects.create(**datos)

    def test_selecciona_salario_minimo_segun_fecha(self):
        salario = self.crear_salario_minimo()
        self.assertEqual(
            obtener_salario_minimo_general_vigente(date(2026, 7, 1)),
            salario,
        )

    def test_rechaza_vigencias_activas_traslapadas(self):
        self.crear_salario_minimo()
        with self.assertRaises(ValidationError):
            self.crear_salario_minimo(
                anio=2027,
                vigencia_inicio=date(2026, 12, 1),
                vigencia_fin=date(2027, 12, 31),
            )

    def test_falla_si_no_hay_salario_minimo_para_fecha(self):
        with self.assertRaisesMessage(
            ValidationError,
            'No existe un salario mínimo general',
        ):
            obtener_salario_minimo_general_vigente(date(2026, 7, 1))


class AlertaSalarioMinimoSiguienteAnioTests(TestCase):
    def crear_salario_2027(self):
        return SalarioMinimoGeneral.objects.create(
            anio=2027,
            monto_diario=Decimal('350.00'),
            vigencia_inicio=date(2027, 1, 1),
            vigencia_fin=date(2027, 12, 31),
            fuente_referencia='Resolución 2027',
            activo=True,
        )

    def notificaciones_alerta(self):
        return NotificacionSistema.objects.filter(
            modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
            referencia_modelo=clave_evento_flujo(
                EVENTO_SALARIO_MINIMO_PENDIENTE
            ),
            referencia_id=2027,
        )

    def test_crea_notificacion_si_falta_salario_del_siguiente_anio(self):
        resultado = sincronizar_alerta_salario_minimo_siguiente_anio(
            hoy=date(2026, 12, 26),
        )

        self.assertTrue(resultado['creada'])
        notificacion = self.notificaciones_alerta().get()
        self.assertEqual(notificacion.titulo, 'Actualización de salario mínimo')
        self.assertIn('próximo ejercicio', notificacion.mensaje)

    def test_no_crea_notificacion_si_salario_siguiente_anio_ya_existe(self):
        self.crear_salario_2027()

        resultado = sincronizar_alerta_salario_minimo_siguiente_anio(
            hoy=date(2026, 12, 26),
        )

        self.assertFalse(resultado['creada'])
        self.assertTrue(resultado['salario_registrado'])
        self.assertFalse(self.notificaciones_alerta().exists())

    def test_revision_repetida_no_duplica_notificacion(self):
        sincronizar_alerta_salario_minimo_siguiente_anio(
            hoy=date(2026, 12, 26),
        )
        sincronizar_alerta_salario_minimo_siguiente_anio(
            hoy=date(2026, 12, 27),
        )

        self.assertEqual(self.notificaciones_alerta().count(), 1)

    def test_notificacion_dirige_al_listado_de_salario_minimo(self):
        sincronizar_alerta_salario_minimo_siguiente_anio(
            hoy=date(2026, 12, 26),
        )

        self.assertEqual(
            self.notificaciones_alerta().get().url_destino,
            reverse('direccion:salarios_contractuales'),
        )

    def test_fuera_de_ventana_no_crea_notificacion(self):
        resultado = sincronizar_alerta_salario_minimo_siguiente_anio(
            hoy=date(2026, 12, 25),
        )

        self.assertFalse(resultado['revisado'])
        self.assertFalse(self.notificaciones_alerta().exists())

    def test_revision_no_modifica_trabajadores_contratos_ni_documentos(self):
        trabajadores_antes = list(
            Trabajador.objects.values_list('pk', 'salario_real_diario')
        )
        contratos_antes = list(
            ContratoTrabajador.objects.values_list(
                'pk',
                'salario_contractual_diario',
                'archivo_generado',
                'archivo_firmado',
            )
        )

        sincronizar_alerta_salario_minimo_siguiente_anio(
            hoy=date(2026, 12, 26),
        )

        self.assertEqual(
            trabajadores_antes,
            list(Trabajador.objects.values_list('pk', 'salario_real_diario')),
        )
        self.assertEqual(
            contratos_antes,
            list(
                ContratoTrabajador.objects.values_list(
                    'pk',
                    'salario_contractual_diario',
                    'archivo_generado',
                    'archivo_firmado',
                )
            ),
        )

    @patch(
        'apps.direccion.services.alertas_salario_minimo_service.'
        'notificar_evento_flujo',
        side_effect=RuntimeError('Error controlado de notificación'),
    )
    def test_error_de_notificacion_no_modifica_datos_salariales(self, _notificar):
        salario = SalarioMinimoGeneral.objects.create(
            anio=2026,
            monto_diario=Decimal('315.04'),
            vigencia_inicio=date(2026, 1, 1),
            vigencia_fin=date(2026, 12, 31),
            fuente_referencia='Resolución 2026',
            activo=True,
        )
        valores_antes = (
            salario.monto_diario,
            salario.vigencia_inicio,
            salario.vigencia_fin,
            salario.activo,
        )

        with self.assertRaisesMessage(RuntimeError, 'Error controlado'):
            sincronizar_alerta_salario_minimo_siguiente_anio(
                hoy=date(2026, 12, 26),
            )

        salario.refresh_from_db()
        self.assertEqual(
            valores_antes,
            (
                salario.monto_diario,
                salario.vigencia_inicio,
                salario.vigencia_fin,
                salario.activo,
            ),
        )

    def test_comando_respeta_ventana_e_idempotencia(self):
        call_command('sincronizar_alerta_salario_minimo', fecha='2026-12-26')
        call_command('sincronizar_alerta_salario_minimo', fecha='2026-12-27')

        self.assertEqual(self.notificaciones_alerta().count(), 1)

class OrganigramaEmpresaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username='admin-organigrama',
            password='prueba',
            email='admin@organigrama.test',
        )

        cls.empresa = Empresa.objects.create(
            nombre_comercial='EMPRESA ORGANIGRAMA',
            razon_social='EMPRESA ORGANIGRAMA, S.A. DE C.V.',
        )

    def setUp(self):
        self.media_root = tempfile.TemporaryDirectory()
        self.media_override = override_settings(
            MEDIA_ROOT=self.media_root.name
        )
        self.media_override.enable()

        self.addCleanup(
            self.media_override.disable
        )
        self.addCleanup(
            self.media_root.cleanup
        )

        self.client.force_login(
            self.usuario
        )

    def test_direccion_puede_subir_organigrama_pdf(self):
        archivo = SimpleUploadedFile(
            'organigrama.pdf',
            b'%PDF-1.4\nORGANIGRAMA DE PRUEBA\n%%EOF',
            content_type='application/pdf',
        )

        respuesta = self.client.post(
            reverse(
                'direccion:empresa_organigrama_update',
                args=[self.empresa.pk],
            ),
            {
                'organigrama_pdf': archivo,
            },
        )

        self.assertEqual(
            respuesta.status_code,
            302,
        )

        self.empresa.refresh_from_db()

        self.assertTrue(
            self.empresa.organigrama_pdf
        )

        self.assertEqual(
            self.empresa.organigrama_actualizado_por_id,
            self.usuario.pk,
        )

        self.assertIsNotNone(
            self.empresa.organigrama_actualizado_en
        )

        self.assertTrue(
            self.empresa.organigrama_pdf.storage.exists(
                self.empresa.organigrama_pdf.name
            )
        )

    def test_rechaza_archivo_falso_renombrado_como_pdf(self):
        archivo = SimpleUploadedFile(
            'organigrama.pdf',
            b'ESTO NO ES UN PDF',
            content_type='application/pdf',
        )

        respuesta = self.client.post(
            reverse(
                'direccion:empresa_organigrama_update',
                args=[self.empresa.pk],
            ),
            {
                'organigrama_pdf': archivo,
            },
        )

        self.assertEqual(
            respuesta.status_code,
            200,
        )

        self.assertContains(
            respuesta,
            'no contiene una estructura PDF válida',
        )

        self.empresa.refresh_from_db()

        self.assertFalse(
            bool(self.empresa.organigrama_pdf)
        )

    def test_reemplazar_organigrama_elimina_archivo_anterior(self):
        primer_archivo = SimpleUploadedFile(
            'organigrama_primero.pdf',
            b'%PDF-1.4\nPRIMER ORGANIGRAMA\n%%EOF',
            content_type='application/pdf',
        )

        self.client.post(
            reverse(
                'direccion:empresa_organigrama_update',
                args=[self.empresa.pk],
            ),
            {
                'organigrama_pdf': primer_archivo,
            },
        )

        self.empresa.refresh_from_db()

        nombre_anterior = (
            self.empresa.organigrama_pdf.name
        )

        almacenamiento = (
            self.empresa.organigrama_pdf.storage
        )

        self.assertTrue(
            almacenamiento.exists(
                nombre_anterior
            )
        )

        segundo_archivo = SimpleUploadedFile(
            'organigrama_segundo.pdf',
            b'%PDF-1.4\nSEGUNDO ORGANIGRAMA\n%%EOF',
            content_type='application/pdf',
        )

        respuesta = self.client.post(
            reverse(
                'direccion:empresa_organigrama_update',
                args=[self.empresa.pk],
            ),
            {
                'organigrama_pdf': segundo_archivo,
            },
        )

        self.assertEqual(
            respuesta.status_code,
            302,
        )

        self.empresa.refresh_from_db()

        nombre_nuevo = (
            self.empresa.organigrama_pdf.name
        )

        self.assertNotEqual(
            nombre_anterior,
            nombre_nuevo,
        )

        self.assertFalse(
            almacenamiento.exists(
                nombre_anterior
            )
        )

        self.assertTrue(
            almacenamiento.exists(
                nombre_nuevo
            )
        )
