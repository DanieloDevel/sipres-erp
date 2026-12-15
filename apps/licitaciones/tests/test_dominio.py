from datetime import date, datetime, timezone as utc
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from apps.direccion.models import Empresa
from apps.sistema.models import ModuloSistema
from apps.licitaciones.models import (
    AutorizacionParticipacionLicitacion, ConfiguracionEmpresaLicitacion,
    DependenciaLicitacion, ExpedienteLicitacion,
)


class DominioLicitacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(username="lic_rc1b_operativo")
        cls.empresa = Empresa.objects.create(nombre_comercial="LIC TEST", razon_social="Empresa de prueba")
        cls.config = ConfiguracionEmpresaLicitacion.objects.create(empresa=cls.empresa, habilitada=True)
        cls.dependencia = DependenciaLicitacion.objects.create(nombre="Organismo de prueba")

    def expediente(self, **cambios):
        datos = dict(folio="LIC-TEST-0001", empresa=self.empresa, dependencia=self.dependencia,
                     objeto="Objeto de prueba", creado_por=self.usuario)
        datos.update(cambios)
        return ExpedienteLicitacion(**datos)

    def guardar_expediente(self):
        expediente = self.expediente()
        expediente.full_clean()
        expediente.save()
        return expediente

    def test_expediente_valido(self):
        expediente = self.guardar_expediente()
        self.assertEqual(expediente.estado, ExpedienteLicitacion.Estado.BORRADOR)
        self.assertEqual(expediente.version, 1)
        self.assertIsNotNone(expediente.uuid)

    def test_empresa_no_habilitada(self):
        self.config.habilitada = False
        self.config.save(update_fields=["habilitada"])
        with self.assertRaises(ValidationError) as error:
            self.expediente().full_clean()
        self.assertIn("empresa", error.exception.message_dict)

    def test_empresa_inactiva(self):
        self.empresa.activa = False
        self.empresa.save(update_fields=["activa"])
        with self.assertRaises(ValidationError) as error:
            self.expediente().full_clean()
        self.assertIn("empresa", error.exception.message_dict)

    def test_dependencia_inactiva(self):
        self.dependencia.activa = False
        self.dependencia.save(update_fields=["activa"])
        with self.assertRaises(ValidationError) as error:
            self.expediente().full_clean()
        self.assertIn("dependencia", error.exception.message_dict)

    def test_conservar_expediente_historico(self):
        expediente = self.guardar_expediente()
        self.config.habilitada = False
        self.config.save(update_fields=["habilitada"])
        expediente.refresh_from_db()
        expediente.full_clean()
        self.assertEqual(expediente.empresa_id, self.empresa.pk)

    def test_folio_unico_bd(self):
        self.guardar_expediente()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.expediente().save()

    def test_fecha_limite(self):
        expediente = self.expediente(fecha_publicacion=date(2026, 12, 15),
                                      fecha_limite=datetime(2026, 12, 10, 12, tzinfo=utc.utc))
        with self.assertRaises(ValidationError) as error:
            expediente.full_clean()
        self.assertIn("fecha_limite", error.exception.message_dict)

    def test_estado_inicial(self):
        with self.assertRaises(ValidationError) as error:
            self.expediente(estado=ExpedienteLicitacion.Estado.EN_PREPARACION).full_clean()
        self.assertIn("estado", error.exception.message_dict)

    def test_predeterminada_requiere_habilitacion_bd(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConfiguracionEmpresaLicitacion.objects.filter(pk=self.config.pk).update(
                habilitada=False, predeterminada=True)

    def test_proteger_catalogos_con_expedientes(self):
        self.guardar_expediente()
        with self.assertRaises(ProtectedError):
            self.dependencia.delete()
        with self.assertRaises(ProtectedError):
            self.empresa.delete()

    def test_autorizacion_versionada(self):
        expediente = self.guardar_expediente()
        primera = AutorizacionParticipacionLicitacion.objects.create(
            expediente=expediente, version=1, justificacion="Solicitud inicial",
            solicitado_por=self.usuario, snapshot={"folio": expediente.folio},
        )
        primera.estado = primera.Estado.RECHAZADA
        primera.resuelto_por = self.usuario
        primera.resuelto_en = timezone.now()
        primera.motivo_resolucion = "Revisar alcance"
        primera.full_clean()
        primera.save()
        AutorizacionParticipacionLicitacion.objects.create(
            expediente=expediente, version=2, justificacion="Nueva revisión",
            solicitado_por=self.usuario,
        )
        self.assertEqual(expediente.autorizaciones.count(), 2)
        primera.refresh_from_db()
        self.assertEqual(primera.estado, primera.Estado.RECHAZADA)
        self.assertEqual(primera.snapshot["folio"], expediente.folio)

    def test_version_autorizacion_unica_bd(self):
        expediente = self.guardar_expediente()
        datos = dict(expediente=expediente, version=1, justificacion="Solicitud", solicitado_por=self.usuario)
        AutorizacionParticipacionLicitacion.objects.create(**datos)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AutorizacionParticipacionLicitacion.objects.create(**datos)

    def test_resolucion_incompleta_bd(self):
        expediente = self.guardar_expediente()
        with self.assertRaises(IntegrityError), transaction.atomic():
            AutorizacionParticipacionLicitacion.objects.create(
                expediente=expediente, justificacion="Solicitud", solicitado_por=self.usuario,
                estado=AutorizacionParticipacionLicitacion.Estado.AUTORIZADA,
            )

    def test_migracion_inicial_idempotente(self):
        migracion = import_module("apps.licitaciones.migrations.0002_configuracion_inicial")
        gds, _ = Empresa.objects.get_or_create(nombre_comercial="GDS", defaults={"razon_social": "GDS"})
        osfra, _ = Empresa.objects.get_or_create(nombre_comercial="OSFRA", defaults={"razon_social": "OSFRA"})
        Empresa.objects.filter(pk=gds.pk).update(activa=True)
        ModuloSistema.objects.update_or_create(clave="LICITACIONES", defaults={"nombre": "Licitaciones", "url_name": ""})
        ConfiguracionEmpresaLicitacion.objects.filter(empresa=gds).delete()
        ConfiguracionEmpresaLicitacion.objects.filter(empresa=osfra).delete()
        esquema = SimpleNamespace(connection=connection)
        migracion.configurar(apps, esquema)
        migracion.configurar(apps, esquema)
        self.assertTrue(ConfiguracionEmpresaLicitacion.objects.get(empresa=gds).habilitada)
        self.assertFalse(ConfiguracionEmpresaLicitacion.objects.filter(empresa=osfra).exists())
        self.assertEqual(ModuloSistema.objects.get(clave="LICITACIONES").url_name, "licitaciones:index")
        ConfiguracionEmpresaLicitacion.objects.filter(empresa=gds).update(habilitada=False, predeterminada=False)
        migracion.configurar(apps, esquema)
        self.assertFalse(ConfiguracionEmpresaLicitacion.objects.get(empresa=gds).habilitada)
