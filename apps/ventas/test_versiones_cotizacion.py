from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse

from apps.ventas.models import (
    Cliente,
    CorreccionCotizacion,
    Cotizacion,
    ExpedienteServicio,
    RevisionCotizacion,
)
from apps.ventas.services.autorizaciones import aprobar_revision


class VersionesCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="versiones-admin",
            password="prueba",
            email="versiones@test.local",
        )
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente versiones")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Servicio con versiones",
            requiere_site_survey=False,
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def crear_version(self, version, estado, consecutivo=12001):
        return Cotizacion.objects.create(
            folio=f"GDS/XAL-{consecutivo:05d}-V{version}",
            consecutivo=consecutivo,
            version=version,
            expediente=self.expediente,
            cliente=self.cliente,
            asunto=f"Cotización V{version}",
            total=Decimal("100.00"),
            estado=estado,
        )

    def copiar(self, cotizacion):
        return self.client.post(
            reverse("ventas:cotizacion_copiar_nueva_version", args=[cotizacion.pk])
        )

    def test_v1_rechazada_crea_v2_borrador_sin_heredar_historial(self):
        v1 = self.crear_version(1, Cotizacion.EstadoCotizacion.RECHAZADA)
        RevisionCotizacion.objects.create(
            cotizacion=v1,
            etapa=RevisionCotizacion.Etapa.VENTAS,
            decision=RevisionCotizacion.Decision.APROBADA,
            usuario=self.usuario,
        )
        CorreccionCotizacion.objects.create(
            cotizacion=v1,
            numero=1,
            etapa_origen=RevisionCotizacion.Etapa.VENTAS,
            solicitada_por=self.usuario,
            motivo="Historial de V1",
            snapshot_antes={"version": 1},
        )

        respuesta = self.copiar(v1)

        self.assertEqual(respuesta.status_code, 302)
        v2 = Cotizacion.objects.get(consecutivo=v1.consecutivo, version=2)
        self.assertEqual(v2.estado, Cotizacion.EstadoCotizacion.BORRADOR)
        self.assertEqual(v2.estado_envio, Cotizacion.EstadoEnvio.PENDIENTE)
        self.assertEqual(v2.medio_envio, Cotizacion.MedioEnvio.SIN_MEDIO)
        self.assertFalse(v2.validada)
        self.assertIsNone(v2.aprobada_por)
        self.assertIsNone(v2.fecha_aprobacion)
        self.assertFalse(v2.revisiones_autorizacion.exists())
        self.assertFalse(v2.correcciones.exists())
        self.assertEqual(v1.revisiones_autorizacion.count(), 1)
        self.assertEqual(v1.correcciones.count(), 1)

    def test_v1_no_puede_crear_otra_version_despues_de_v2(self):
        v1 = self.crear_version(1, Cotizacion.EstadoCotizacion.RECHAZADA)
        self.copiar(v1)

        self.copiar(v1)

        self.assertEqual(
            list(
                Cotizacion.objects.filter(consecutivo=v1.consecutivo)
                .order_by("version")
                .values_list("version", flat=True)
            ),
            [1, 2],
        )

    def test_v2_rechazada_crea_v3_borrador(self):
        v1 = self.crear_version(1, Cotizacion.EstadoCotizacion.RECHAZADA)
        self.copiar(v1)
        v2 = Cotizacion.objects.get(consecutivo=v1.consecutivo, version=2)
        v2.estado = Cotizacion.EstadoCotizacion.RECHAZADA
        v2.save(update_fields=["estado"])

        self.copiar(v2)

        v3 = Cotizacion.objects.get(consecutivo=v1.consecutivo, version=3)
        self.assertEqual(v3.estado, Cotizacion.EstadoCotizacion.BORRADOR)

    def test_v2_inicia_y_completa_su_propio_ciclo_de_autorizacion(self):
        v1 = self.crear_version(1, Cotizacion.EstadoCotizacion.RECHAZADA)
        self.copiar(v1)
        v2 = Cotizacion.objects.get(consecutivo=v1.consecutivo, version=2)
        v2.estado = Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS
        v2.save(update_fields=["estado"])

        aprobar_revision(v2.pk, RevisionCotizacion.Etapa.VENTAS, self.usuario)
        aprobar_revision(v2.pk, RevisionCotizacion.Etapa.PROYECTOS, self.usuario)
        aprobar_revision(v2.pk, RevisionCotizacion.Etapa.DIRECCION, self.usuario)

        v1.refresh_from_db()
        v2.refresh_from_db()
        self.assertEqual(v1.estado, Cotizacion.EstadoCotizacion.RECHAZADA)
        self.assertFalse(v1.revisiones_autorizacion.exists())
        self.assertEqual(v2.estado, Cotizacion.EstadoCotizacion.APROBADA)
        self.assertEqual(v2.revisiones_autorizacion.count(), 3)

    def test_versiones_anteriores_no_pueden_crear_despues_de_v3(self):
        v1 = self.crear_version(1, Cotizacion.EstadoCotizacion.RECHAZADA)
        self.copiar(v1)
        v2 = Cotizacion.objects.get(consecutivo=v1.consecutivo, version=2)
        v2.estado = Cotizacion.EstadoCotizacion.RECHAZADA
        v2.save(update_fields=["estado"])
        self.copiar(v2)

        self.copiar(v1)
        self.copiar(v2)

        self.assertEqual(
            list(
                Cotizacion.objects.filter(consecutivo=v1.consecutivo)
                .order_by("version")
                .values_list("version", flat=True)
            ),
            [1, 2, 3],
        )


class ConcurrenciaVersionesCotizacionTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="versiones-concurrencia",
            password="prueba",
            email="versiones-concurrencia@test.local",
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente concurrencia")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Servicio concurrente",
            requiere_site_survey=False,
        )
        self.v1 = Cotizacion.objects.create(
            folio="GDS/XAL-13001-V1",
            consecutivo=13001,
            version=1,
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización concurrente",
            estado=Cotizacion.EstadoCotizacion.RECHAZADA,
        )

    def _copiar_en_conexion_independiente(self):
        close_old_connections()
        cliente = Client()
        cliente.force_login(self.usuario)
        try:
            return cliente.post(
                reverse("ventas:cotizacion_copiar_nueva_version", args=[self.v1.pk])
            ).status_code
        finally:
            close_old_connections()

    @skipUnlessDBFeature("has_select_for_update")
    def test_dos_solicitudes_simultaneas_crean_una_sola_v2(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(
                executor.map(lambda _: self._copiar_en_conexion_independiente(), range(2))
            )

        self.assertEqual(resultados, [302, 302])
        self.assertEqual(
            list(
                Cotizacion.objects.filter(consecutivo=self.v1.consecutivo)
                .order_by("version")
                .values_list("version", flat=True)
            ),
            [1, 2],
        )
