from concurrent.futures import ThreadPoolExecutor

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.ventas.forms import CotizacionForm
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio, SiteSurveyEntrada
from apps.sistema.models import PerfilUsuarioSistema, RolSistema
from apps.ventas.services.folios_cotizacion import (
    ConfiguracionFolioCotizacionInvalida,
    FolioCotizacionNoDisponible,
    bloqueo_asignacion_folio,
)


PILOTO = {
    "COTIZACION_FOLIO_MODO": "PILOTO_UNICO",
    "COTIZACION_FOLIO_PILOTO_RESERVADO": "09841",
}


@override_settings(**PILOTO)
class FolioUnicoPilotoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="folios-piloto", password="prueba", email="folios@test.local"
        )
        cls.rol_ventas = RolSistema.objects.create(
            nombre="Ventas piloto",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=cls.rol_ventas)
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente folios")

    def expediente(self, numero=1):
        return ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud=f"Servicio {numero}",
            requiere_site_survey=False,
            site_survey_externo_id=f"SS-FOLIO-{numero}",
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            cotizador_responsable=self.usuario,
        )

    def crear(self, expediente=None, **extra):
        expediente = expediente or self.expediente()
        return Cotizacion.objects.create(
            expediente=expediente,
            cliente=self.cliente,
            asunto="Cotizacion del piloto",
            **extra,
        )

    def test_primera_cotizacion_recibe_unico_folio_reservado(self):
        cotizacion = self.crear()
        self.assertEqual(cotizacion.consecutivo, 9841)
        self.assertEqual(cotizacion.folio, "GDS/XAL-09841")

    def test_segunda_base_se_rechaza_y_nunca_genera_09842(self):
        self.crear()
        with self.assertRaises(FolioCotizacionNoDisponible):
            self.crear(self.expediente(2))
        self.assertFalse(Cotizacion.objects.filter(consecutivo=9842).exists())

    def test_versiones_conservan_el_consecutivo_reservado(self):
        base = self.crear(estado=Cotizacion.EstadoCotizacion.RECHAZADA)
        version = self.crear(
            expediente=base.expediente,
            consecutivo=base.consecutivo,
            version=2,
        )
        self.assertEqual(version.folio, "GDS/XAL-09841-V2")

    def test_no_permite_consecutivo_manipulado(self):
        with self.assertRaises(ConfiguracionFolioCotizacionInvalida):
            self.crear(consecutivo=9842)

    def test_editar_historica_no_renumera(self):
        with override_settings(
            COTIZACION_FOLIO_MODO="PRUEBAS_AUTOMATICO",
            COTIZACION_FOLIO_PERMITIR_MODO_PRUEBAS=True,
        ):
            historica = self.crear(consecutivo=9700)
        historica.asunto = "Asunto actualizado"
        historica.save(update_fields=["asunto"])
        historica.refresh_from_db()
        self.assertEqual(historica.folio, "GDS/XAL-09700")

    def test_configuracion_ausente_cierra_la_emision(self):
        with override_settings(
            COTIZACION_FOLIO_MODO="DESHABILITADO",
            COTIZACION_FOLIO_PILOTO_RESERVADO="",
        ):
            with self.assertRaises(ConfiguracionFolioCotizacionInvalida):
                self.crear()

    def test_formulario_invalido_no_consume_el_folio(self):
        expediente = self.expediente()
        formulario = CotizacionForm({})
        self.assertFalse(formulario.is_valid())
        self.assertFalse(Cotizacion.objects.exists())
        cotizacion = self.crear(expediente)
        self.assertEqual(cotizacion.folio, "GDS/XAL-09841")

    def test_flujo_normal_asigna_el_folio_desde_backend(self):
        self.client.force_login(self.usuario)
        expediente = self.expediente()
        respuesta = self.client.post(
            reverse("ventas:cotizacion_create", args=[expediente.pk]),
            {
                "membrete": Cotizacion.Membrete.GDS,
                "tipo_formato": Cotizacion.TipoFormato.PUBLICO_GENERAL,
                "condicion_pago": Cotizacion.CondicionPago.ANTICIPO_70,
                "asunto": "Servicio real del piloto",
                "fecha": "2026-10-26",
                "porcentaje_ganancia": "35.00",
                "tiempo_entrega": "Programado",
                "observaciones_internas": "",
                "consecutivo": "99999",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Cotizacion.objects.get().folio, "GDS/XAL-09841")

    def test_flujo_site_survey_respeta_el_unico_folio(self):
        self.client.force_login(self.usuario)
        expediente = self.expediente()
        site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="prueba-folios",
            folio_externo="SS-PILOTO-UNO",
            titulo_proyecto="Servicio piloto",
            cliente_nombre=self.cliente.nombre_comercial,
            cliente_direccion="Direccion sintetica",
            cliente_vinculado=self.cliente,
            expediente=expediente,
            fecha_revision=timezone.now(),
            estado=SiteSurveyEntrada.Estado.EXPEDIENTE_CREADO,
        )
        respuesta = self.client.post(
            reverse("ventas:site_survey_crear_cotizacion", args=[site_survey.pk]),
            {
                "membrete": Cotizacion.Membrete.GDS,
                "tipo_formato": Cotizacion.TipoFormato.PUBLICO_GENERAL,
                "condicion_pago": Cotizacion.CondicionPago.ANTICIPO_70,
                "asunto": "Servicio desde Site Survey",
                "fecha": "2026-10-26",
                "porcentaje_ganancia": "35.00",
                "tiempo_entrega": "Programado",
                "observaciones_internas": "",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Cotizacion.objects.get().folio, "GDS/XAL-09841")

    def test_flujo_adicional_informa_que_no_hay_otro_folio(self):
        self.client.force_login(self.usuario)
        base = self.crear()
        respuesta = self.client.post(
            reverse("ventas:cotizacion_adicional_crear", args=[base.pk])
        )
        self.assertRedirects(
            respuesta, reverse("ventas:cotizaciones"), fetch_redirect_response=False
        )
        self.assertEqual(Cotizacion.objects.count(), 1)
        mensajes = [str(item) for item in respuesta.wsgi_request._messages]
        self.assertTrue(any("no hay mas folios" in item.lower() for item in mensajes))


class LiberacionBloqueoFolioTests(TestCase):
    def test_error_no_deja_bloqueo_local_retenido(self):
        with self.assertRaises(RuntimeError):
            with bloqueo_asignacion_folio():
                raise RuntimeError("rollback simulado")
        with bloqueo_asignacion_folio():
            pass


@override_settings(**PILOTO)
class ConcurrenciaFolioPilotoMariaDBTests(TransactionTestCase):
    reset_sequences = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if connection.vendor != "mysql":
            cls._skip_reason = "La concurrencia GET_LOCK requiere MariaDB/MySQL."

    def setUp(self):
        if hasattr(self, "_skip_reason"):
            self.skipTest(self._skip_reason)
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente concurrente")
        self.expedientes = [
            ExpedienteServicio.objects.create(
                cliente=self.cliente,
                descripcion_solicitud=f"Servicio concurrente {numero}",
                requiere_site_survey=False,
                estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            )
            for numero in (1, 2)
        ]

    def _crear(self, expediente_id):
        close_old_connections()
        try:
            with bloqueo_asignacion_folio():
                expediente = ExpedienteServicio.objects.get(pk=expediente_id)
                Cotizacion.objects.create(
                    expediente=expediente,
                    cliente=expediente.cliente,
                    asunto="Concurrente",
                )
                return "CREADA"
        except FolioCotizacionNoDisponible:
            return "RECHAZADA"
        finally:
            close_old_connections()

    def test_dos_conexiones_solo_crean_una_cotizacion(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(self._crear, [e.pk for e in self.expedientes]))
        self.assertCountEqual(resultados, ["CREADA", "RECHAZADA"])
        self.assertEqual(Cotizacion.objects.filter(consecutivo=9841).count(), 1)
