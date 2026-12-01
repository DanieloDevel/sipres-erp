from threading import Barrier, Thread
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase

from apps.finanzas.models import VersionDatosFiscalesCliente
from apps.finanzas.services.receptores import (
    obtener_version_vigente,
    snapshot_receptor_para_prefactura,
    version_vigente_coincide_con_maestro,
    versionar_datos_fiscales_cliente,
)
from apps.sistema.models import (
    EventoOperativo,
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.ventas.models import Cliente, ClienteFiscal


class BaseReceptorFiscal:
    def crear_contexto(self):
        usuarios = get_user_model()
        self.modulo = ModuloSistema.objects.create(
            clave="FINANZAS", nombre="Finanzas", activo=True
        )
        self.rol = RolSistema.objects.create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.VENTAS,
                RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            nombre="Facturador fiscal de prueba",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        self.usuario = usuarios.objects.create_user("versionador-receptor")
        self.sin_permiso = usuarios.objects.create_user("sin-versionar-receptor")
        for usuario in (self.usuario, self.sin_permiso):
            perfil = PerfilUsuarioSistema.objects.create(
                usuario=usuario, rol=self.rol, activo=True
            )
            PermisoUsuarioModulo.objects.create(
                perfil=perfil,
                modulo=self.modulo,
                puede_ver=True,
                puede_crear_prefactura=usuario == self.usuario,
            )
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente fiscal de prueba")

    @staticmethod
    def datos(sufijo=""):
        return {
            "rfc": "XAXX010101000",
            "razon_social": f"PUBLICO EN GENERAL{sufijo}",
            "regimen_fiscal": "616",
            "codigo_postal_fiscal": "91000",
            "domicilio_fiscal": "Domicilio de prueba",
            "correo_facturacion": "fiscal@example.invalid",
        }


class VersionDatosFiscalesClienteTests(BaseReceptorFiscal, TestCase):
    def setUp(self):
        self.crear_contexto()

    def test_versiona_maestro_y_conserva_autoria_auditable(self):
        version = versionar_datos_fiscales_cliente(
            actor=self.usuario,
            cliente_id=self.cliente.pk,
            datos=self.datos(),
            motivo="Alta fiscal verificada",
        )
        maestro = ClienteFiscal.objects.get(cliente=self.cliente)
        self.assertEqual(version.version, 1)
        self.assertEqual(version.cliente_fiscal, maestro)
        self.assertEqual(version.creada_por, self.usuario)
        self.assertEqual(obtener_version_vigente(self.cliente.pk), version)
        self.assertTrue(version_vigente_coincide_con_maestro(self.cliente.pk))
        self.assertTrue(
            EventoOperativo.objects.filter(
                accion="DATOS_FISCALES_RECEPTOR_VERSIONADOS",
                entidad_id=str(version.pk),
            ).exists()
        )

    def test_nueva_version_no_sobrescribe_la_anterior(self):
        primera = versionar_datos_fiscales_cliente(
            actor=self.usuario, cliente_id=self.cliente.pk, datos=self.datos()
        )
        segunda = versionar_datos_fiscales_cliente(
            actor=self.usuario,
            cliente_id=self.cliente.pk,
            datos=self.datos(" ACTUALIZADO"),
            motivo="Corrección documental",
        )
        primera.refresh_from_db()
        self.assertEqual(primera.razon_social, "PUBLICO EN GENERAL")
        self.assertIsNone(primera.vigencia_slot)
        self.assertIsNotNone(primera.vigente_hasta)
        self.assertEqual(segunda.version, 2)
        self.assertEqual(
            segunda.vigencia_slot, VersionDatosFiscalesCliente.SLOT_VIGENTE
        )

    def test_version_historica_es_inmutable_y_no_se_puede_eliminar(self):
        version = versionar_datos_fiscales_cliente(
            actor=self.usuario, cliente_id=self.cliente.pk, datos=self.datos()
        )
        version.razon_social = "CAMBIO NO PERMITIDO"
        with self.assertRaises(ValidationError):
            version.save()
        with self.assertRaises(ValidationError):
            version.delete()
        with self.assertRaises(ValidationError):
            VersionDatosFiscalesCliente.objects.filter(pk=version.pk).update(
                razon_social="CAMBIO MASIVO NO PERMITIDO"
            )
        with self.assertRaises(ValidationError):
            VersionDatosFiscalesCliente.objects.filter(pk=version.pk).delete()

    def test_baja_del_autor_no_elimina_ni_muta_el_snapshot_fiscal(self):
        version = versionar_datos_fiscales_cliente(
            actor=self.usuario, cliente_id=self.cliente.pk, datos=self.datos()
        )
        snapshot = version.datos_snapshot()
        self.usuario.delete()
        version.refresh_from_db()
        self.assertIsNone(version.creada_por_id)
        self.assertEqual(version.datos_snapshot(), snapshot)

    def test_repetir_los_mismos_datos_no_crea_duplicado(self):
        primera = versionar_datos_fiscales_cliente(
            actor=self.usuario, cliente_id=self.cliente.pk, datos=self.datos()
        )
        repetida = versionar_datos_fiscales_cliente(
            actor=self.usuario, cliente_id=self.cliente.pk, datos=self.datos()
        )
        self.assertEqual(repetida.pk, primera.pk)
        self.assertEqual(
            VersionDatosFiscalesCliente.objects.filter(cliente=self.cliente).count(),
            1,
        )

    def test_usuario_sin_permiso_no_versiona_ni_modifica_el_maestro(self):
        with self.assertRaises(PermissionDenied):
            versionar_datos_fiscales_cliente(
                actor=self.sin_permiso,
                cliente_id=self.cliente.pk,
                datos=self.datos(),
            )
        self.assertFalse(ClienteFiscal.objects.filter(cliente=self.cliente).exists())

    def test_valida_rfc_regimen_y_codigo_postal(self):
        datos = self.datos()
        datos.update(
            {
                "rfc": "INVALIDO",
                "regimen_fiscal": "61",
                "codigo_postal_fiscal": "9100",
            }
        )
        with self.assertRaises(ValidationError):
            versionar_datos_fiscales_cliente(
                actor=self.usuario, cliente_id=self.cliente.pk, datos=datos
            )
        self.assertFalse(VersionDatosFiscalesCliente.objects.exists())

    def test_snapshot_para_prefactura_no_depende_del_maestro_mutable(self):
        version = versionar_datos_fiscales_cliente(
            actor=self.usuario, cliente_id=self.cliente.pk, datos=self.datos()
        )
        snapshot = snapshot_receptor_para_prefactura(version)
        maestro = version.cliente_fiscal
        maestro.razon_social = "CAMBIO DIRECTO FUERA DE FINANZAS"
        maestro.save(update_fields=("razon_social", "actualizado_en"))
        version.refresh_from_db()
        self.assertEqual(snapshot["razon_social"], "PUBLICO EN GENERAL")
        self.assertEqual(version.razon_social, "PUBLICO EN GENERAL")
        self.assertFalse(version_vigente_coincide_con_maestro(self.cliente.pk))


@skipUnless(connection.vendor == "mysql", "La concurrencia se valida exclusivamente en MariaDB.")
class VersionadoReceptorConcurrenteMariaDBTests(BaseReceptorFiscal, TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.crear_contexto()

    def test_dos_cambios_concurrentes_conservan_versiones_unicas(self):
        barrera = Barrier(2)
        resultados = []

        def ejecutar(sufijo):
            close_old_connections()
            try:
                actor = get_user_model().objects.get(pk=self.usuario.pk)
                barrera.wait()
                version = versionar_datos_fiscales_cliente(
                    actor=actor,
                    cliente_id=self.cliente.pk,
                    datos=self.datos(sufijo),
                )
                resultados.append(("ok", version.version))
            except Exception as exc:
                resultados.append((type(exc).__name__, None))
            finally:
                close_old_connections()

        hilos = [Thread(target=ejecutar, args=(sufijo,)) for sufijo in (" A", " B")]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(20)

        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(
            sorted(version for estado, version in resultados if estado == "ok"),
            [1, 2],
        )
        self.assertEqual(
            VersionDatosFiscalesCliente.objects.filter(
                cliente=self.cliente,
                vigencia_slot=VersionDatosFiscalesCliente.SLOT_VIGENTE,
            ).count(),
            1,
        )


class ReceptorModalTests(BaseReceptorFiscal, TestCase):
    def setUp(self):
        self.crear_contexto()
        from django.test import Client as HttpClient
        from django.urls import reverse
        self.http = HttpClient()
        self.http.force_login(self.usuario)
        self.url = reverse("finanzas:receptor_versionar") + "?modal=1"

    def test_cliente_sin_maestro_precarga_identidad_y_campos_vacios(self):
        response = self.http.get(self.url + f"&cliente={self.cliente.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["cliente"], self.cliente.pk)
        self.assertTrue(all(not valor for valor in response.json()["datos"].values()))
        self.assertFalse(VersionDatosFiscalesCliente.objects.exists())

    def test_guardado_y_recarga(self):
        response = self.http.post(self.url, {"cliente": self.cliente.pk, **self.datos()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["version"], 1)
        response = self.http.get(self.url + f"&cliente={self.cliente.pk}")
        self.assertEqual(response.json()["datos"]["rfc"], self.datos()["rfc"])

    def test_error_no_crea_version(self):
        response = self.http.post(self.url, {"cliente": self.cliente.pk})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(VersionDatosFiscalesCliente.objects.exists())

    def test_sin_permiso(self):
        self.http.force_login(self.sin_permiso)
        self.assertEqual(self.http.get(self.url + f"&cliente={self.cliente.pk}").status_code, 403)
