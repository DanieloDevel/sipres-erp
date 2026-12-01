import threading
import uuid

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from apps.finanzas.models import ExpedienteFacturacion, Prefactura
from apps.finanzas.services.prefacturas import crear_prefactura_vinculada
from apps.finanzas.tests.test_prefacturacion_vinculada import PrefacturacionVinculadaTests


class PrefacturacionVinculadaConcurrenteTests(TransactionTestCase):
    """Candados reales de cadena e idempotencia; se ejecuta en MariaDB."""

    reset_sequences = True
    setUp = PrefacturacionVinculadaTests.setUp
    autorizar = PrefacturacionVinculadaTests.autorizar
    clasificar = PrefacturacionVinculadaTests.clasificar

    def _competir(self, claves):
        barrera = threading.Barrier(len(claves))
        resultados = []
        cerrojo = threading.Lock()

        def worker(clave):
            close_old_connections()
            actor = get_user_model().objects.get(pk=self.facturador.pk)
            try:
                barrera.wait(timeout=10)
                prefactura = crear_prefactura_vinculada(
                    actor=actor,
                    cotizacion_id=self.cotizacion.pk,
                    configuracion_id=self.configuracion.pk,
                    area_id=self.area_ventas.pk,
                    clave_idempotencia=clave,
                )
                resultado = ("ok", prefactura.pk)
            except Exception as exc:  # el tipo se verifica por el resultado persistido
                resultado = ("error", type(exc).__name__)
            finally:
                close_old_connections()
            with cerrojo:
                resultados.append(resultado)

        hilos = [threading.Thread(target=worker, args=(clave,)) for clave in claves]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=30)
        self.assertTrue(all(not hilo.is_alive() for hilo in hilos))
        return resultados

    def test_dos_solicitudes_misma_cadena_crean_un_solo_documento(self):
        if connection.vendor != "mysql":
            self.skipTest("La contención se valida con MariaDB/InnoDB.")
        self.autorizar()
        self.clasificar()

        resultados = self._competir([uuid.uuid4(), uuid.uuid4()])

        self.assertEqual(Prefactura.objects.count(), 1)
        self.assertEqual(ExpedienteFacturacion.objects.count(), 1)
        self.assertEqual(sum(estado == "ok" for estado, _ in resultados), 1)

    def test_reintento_con_misma_idempotencia_devuelve_el_mismo_documento(self):
        if connection.vendor != "mysql":
            self.skipTest("La contención se valida con MariaDB/InnoDB.")
        self.autorizar()
        self.clasificar()
        clave = uuid.uuid4()

        resultados = self._competir([clave, clave])

        self.assertEqual(Prefactura.objects.count(), 1)
        self.assertEqual(ExpedienteFacturacion.objects.count(), 1)
        exitos = [identificador for estado, identificador in resultados if estado == "ok"]
        self.assertEqual(len(exitos), 2)
        self.assertEqual(len(set(exitos)), 1)
