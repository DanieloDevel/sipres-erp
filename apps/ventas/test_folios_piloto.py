from concurrent.futures import ThreadPoolExecutor

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.ventas.forms import CotizacionForm
from apps.ventas.models import (
    Cliente, Cotizacion, ExpedienteServicio, SerieFolioCotizacion,
    SiteSurveyEntrada,
)
from apps.sistema.models import PerfilUsuarioSistema, RolSistema
from apps.ventas.services.folios_cotizacion import (
    ConfiguracionFolioCotizacionInvalida,
    asignar_folio_cotizacion,
    bloqueo_asignacion_folio,
)


class EmisionPermanenteFoliosTests(TestCase):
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

    def setUp(self):
        self.serie = SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=9841,
            ultimo_consecutivo_protegido=9840, conciliada=True,
            confirmacion_administrativa=True, activa=True,
        )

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
        cotizacion = Cotizacion(
            expediente=expediente,
            cliente=self.cliente,
            asunto="Cotizacion con folio central",
            **extra,
        )
        if (cotizacion.version or 1) > 1:
            cotizacion.save()
            return cotizacion
        return asignar_folio_cotizacion(cotizacion, usuario=self.usuario)

    def test_primera_cotizacion_recibe_siguiente_folio_conciliado(self):
        cotizacion = self.crear()
        self.assertEqual(cotizacion.consecutivo, 9841)
        self.assertEqual(cotizacion.folio, "GDS/XAL-09841")

    def test_segunda_base_recibe_el_consecutivo_siguiente(self):
        self.crear()
        segunda = self.crear(self.expediente(2))
        self.assertEqual(segunda.folio, "GDS/XAL-09842")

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
            Cotizacion.objects.create(
                expediente=self.expediente(), cliente=self.cliente,
                asunto="Manipulada", consecutivo=99999,
            )

    def test_editar_historica_no_renumera(self):
        historica = Cotizacion(
            expediente=self.expediente(), cliente=self.cliente,
            asunto="Cotizacion historica", consecutivo=9700,
        )
        historica._folio_asignado_por_servicio = True
        historica.save()
        historica.asunto = "Asunto actualizado"
        historica.save(update_fields=["asunto"])
        historica.refresh_from_db()
        self.assertEqual(historica.folio, "GDS/XAL-09700")

    def test_serie_ausente_impide_asignar_sin_generar_un_folio_inseguro(self):
        self.serie.delete()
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

    def test_flujo_adicional_asigna_un_folio_nuevo(self):
        self.client.force_login(self.usuario)
        base = self.crear()
        respuesta = self.client.post(
            reverse("ventas:cotizacion_adicional_crear", args=[base.pk])
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Cotizacion.objects.count(), 2)
        self.assertTrue(Cotizacion.objects.filter(consecutivo=9842).exists())


class LiberacionBloqueoFolioTests(TestCase):
    def test_error_no_deja_bloqueo_local_retenido(self):
        with self.assertRaises(RuntimeError):
            with bloqueo_asignacion_folio():
                raise RuntimeError("rollback simulado")
        with bloqueo_asignacion_folio():
            pass


class ConcurrenciaFolioPermanenteMariaDBTests(TransactionTestCase):
    reset_sequences = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if connection.vendor != "mysql":
            cls._skip_reason = "La concurrencia GET_LOCK requiere MariaDB/MySQL."

    def setUp(self):
        if hasattr(self, "_skip_reason"):
            self.skipTest(self._skip_reason)
        self.usuario = get_user_model().objects.create_superuser(
            username="folios-concurrente", password="prueba"
        )
        rol = RolSistema.objects.create(
            clave="VENTAS_FOLIOS_CONCURRENCIA",
            nombre="Ventas folios concurrencia",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PerfilUsuarioSistema.objects.create(usuario=self.usuario, rol=rol)
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente concurrente")
        SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=9841,
            ultimo_consecutivo_protegido=9840, conciliada=True,
            confirmacion_administrativa=True, activa=True,
        )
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
                usuario = get_user_model().objects.get(pk=self.usuario.pk)
                asignar_folio_cotizacion(Cotizacion(
                    expediente=expediente,
                    cliente=expediente.cliente,
                    asunto="Concurrente",
                ), usuario=usuario)
                return "CREADA"
        finally:
            close_old_connections()

    def test_dos_conexiones_crean_folios_distintos(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(self._crear, [e.pk for e in self.expedientes]))
        self.assertEqual(resultados, ["CREADA", "CREADA"])
        self.assertEqual(Cotizacion.objects.filter(consecutivo=9841).count(), 1)
        self.assertEqual(Cotizacion.objects.filter(consecutivo=9842).count(), 1)
