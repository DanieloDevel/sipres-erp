from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.finanzas.models import (
    ConfiguracionFiscalEmisor, EmisorFiscal, HistorialConfiguracionFiscalEmisor,
)
from apps.finanzas.services.emisores import (
    activar_configuracion, crear_configuracion, desactivar_emisor, editar_configuracion,
    emisores_activos_para_seleccion, guardar_emisor, puede_administrar_emisores,
)
from apps.direccion.models import Empresa
from apps.sistema.models import (
    EventoOperativo, ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo,
    RolSistema,
)
from threading import Barrier, Thread
from unittest import skipUnless


class EmisoresFiscalesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuarios = get_user_model()
        cls.modulo = ModuloSistema.objects.create(clave="FINANZAS", nombre="Finanzas", activo=True)
        cls.rol_representante = RolSistema.objects.create(
            clave="DIRECCION_REPRESENTANTE_LEGAL", nombre="Representante Legal",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.rol_direccion = RolSistema.objects.create(
            clave="DIRECCION_GERENCIA", nombre="Gerencia",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.admin = usuarios.objects.create_user(username="representante", password="segura")
        cls.consulta = usuarios.objects.create_user(username="contabilidad", password="segura")
        cls.direccion = usuarios.objects.create_user(username="direccion", password="segura")
        for usuario, rol in ((cls.admin, cls.rol_representante), (cls.consulta, None), (cls.direccion, cls.rol_direccion)):
            perfil = PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol, activo=True)
            PermisoUsuarioModulo.objects.create(
                perfil=perfil, modulo=cls.modulo, puede_ver=True,
                puede_administrar_emisores=usuario in (cls.admin, cls.direccion),
                puede_administrar_configuracion_fiscal=usuario in (cls.admin, cls.direccion),
            )

    def datos_emisor(self, rfc="GDS010101AA1"):
        return {"rfc": rfc, "alias": "GDS", "tipo_persona": EmisorFiscal.TipoPersona.MORAL,
                "empresa": None, "orden": 1}

    def datos_config(self, razon="GDS DEMOSTRACION"):
        return {"razon_social": razon, "regimen_fiscal": "601",
                "codigo_postal_expedicion": "91000", "observaciones": "Validado documentalmente"}

    def crear_emisor(self):
        return guardar_emisor(actor=self.admin, datos=self.datos_emisor())

    def test_administracion_exige_rol_exacto_y_permiso_explicito(self):
        self.assertTrue(puede_administrar_emisores(self.admin))
        self.assertFalse(puede_administrar_emisores(self.consulta))
        self.assertFalse(puede_administrar_emisores(self.direccion))
        with self.assertRaises(PermissionDenied):
            guardar_emisor(actor=self.direccion, datos=self.datos_emisor())

    def test_rol_adicional_legitimo_conserva_facultad(self):
        self.consulta.perfil_sistema.roles_adicionales.add(self.rol_representante)
        permiso = self.consulta.perfil_sistema.permisos_modulo_usuario.get(modulo=self.modulo)
        permiso.puede_administrar_emisores = True
        permiso.save(update_fields=("puede_administrar_emisores",))
        self.assertTrue(puede_administrar_emisores(self.consulta))

    def test_alta_normaliza_rfc_y_audita(self):
        datos = self.datos_emisor(" gds010101aa1 ")
        emisor = guardar_emisor(actor=self.admin, datos=datos)
        self.assertEqual(emisor.rfc, "GDS010101AA1")
        self.assertTrue(EventoOperativo.objects.filter(accion="EMISOR_FISCAL_CREADO", entidad_id=str(emisor.pk)).exists())

    def test_rfc_es_unico_y_coherente_con_tipo_persona(self):
        self.crear_emisor()
        with self.assertRaises(ValidationError):
            guardar_emisor(actor=self.admin, datos=self.datos_emisor())
        with self.assertRaises(ValidationError):
            guardar_emisor(actor=self.admin, datos=self.datos_emisor("ABCD010101AA1"))

    def test_una_empresa_puede_agrupar_varios_emisores(self):
        empresa = Empresa.objects.create(nombre_comercial="Organización GDS", razon_social="Organización GDS")
        primero = self.datos_emisor(); primero["empresa"] = empresa
        segundo = self.datos_emisor("OSF010101AA1"); segundo.update({"empresa": empresa, "alias": "OSFRA"})
        guardar_emisor(actor=self.admin, datos=primero)
        guardar_emisor(actor=self.admin, datos=segundo)
        self.assertEqual(empresa.emisores_fiscales.count(), 2)

    def test_versionado_activacion_e_inmutabilidad(self):
        emisor = self.crear_emisor()
        primera = crear_configuracion(actor=self.admin, emisor_id=emisor.pk, datos=self.datos_config())
        self.assertEqual(primera.version, 1)
        primera = activar_configuracion(actor=self.admin, configuracion_id=primera.pk)
        self.assertEqual(primera.estado, primera.Estado.VIGENTE)
        with self.assertRaises(ValidationError):
            editar_configuracion(actor=self.admin, configuracion_id=primera.pk, datos=self.datos_config("CAMBIO"))
        segunda = crear_configuracion(actor=self.admin, emisor_id=emisor.pk, datos=self.datos_config("GDS NUEVA"))
        self.assertEqual(segunda.version, 2)
        activar_configuracion(actor=self.admin, configuracion_id=segunda.pk)
        primera.refresh_from_db(); segunda.refresh_from_db()
        self.assertEqual(primera.estado, primera.Estado.RETIRADA)
        self.assertEqual(segunda.estado, segunda.Estado.VIGENTE)
        self.assertEqual(emisor.configuraciones.filter(estado=segunda.Estado.VIGENTE).count(), 1)
        self.assertEqual(HistorialConfiguracionFiscalEmisor.objects.filter(configuracion=primera).count(), 3)

    def test_constraint_impide_dos_slots_vigentes(self):
        emisor = self.crear_emisor()
        uno = crear_configuracion(actor=self.admin, emisor_id=emisor.pk, datos=self.datos_config())
        dos = crear_configuracion(actor=self.admin, emisor_id=emisor.pk, datos=self.datos_config("OTRA"))
        uno.estado = uno.Estado.VIGENTE; uno.vigencia_slot = uno.SLOT_VIGENTE
        uno._permitir_activacion_controlada = True; uno.save()
        dos.estado = dos.Estado.VIGENTE; dos.vigencia_slot = dos.SLOT_VIGENTE
        dos._permitir_activacion_controlada = True
        with self.assertRaises((ValidationError, IntegrityError)):
            with transaction.atomic():
                dos.save()

    def test_consulta_autorizada_no_muestra_acciones_administrativas(self):
        self.crear_emisor()
        self.client.force_login(self.consulta)
        respuesta = self.client.get(reverse("finanzas:emisores"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "GDS")
        self.assertNotContains(respuesta, "Registrar emisor")

    def test_facturador_consulta_libremente_emisores_activos_configurados(self):
        emisor = self.crear_emisor()
        config = crear_configuracion(actor=self.admin, emisor_id=emisor.pk, datos=self.datos_config())
        activar_configuracion(actor=self.admin, configuracion_id=config.pk)
        self.assertQuerySetEqual(emisores_activos_para_seleccion(self.consulta), [emisor])
        desactivar_emisor(actor=self.admin, emisor_id=emisor.pk)
        self.assertFalse(emisores_activos_para_seleccion(self.consulta).exists())
        self.assertTrue(EventoOperativo.objects.filter(accion="EMISOR_FISCAL_DESACTIVADO").exists())

    def test_representante_registra_emisor_desde_interfaz(self):
        self.client.force_login(self.admin)
        datos = self.datos_emisor(); datos["empresa"] = ""
        respuesta = self.client.post(reverse("finanzas:emisor_nuevo"), datos)
        emisor = EmisorFiscal.objects.get()
        self.assertRedirects(respuesta, reverse("finanzas:emisor_detalle", args=(emisor.pk,)))

    def test_post_no_autorizado_devuelve_403_y_no_crea(self):
        self.client.force_login(self.direccion)
        datos = self.datos_emisor(); datos["empresa"] = ""
        respuesta = self.client.post(reverse("finanzas:emisor_nuevo"), datos)
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(EmisorFiscal.objects.exists())

    def test_formulario_y_worktabs_para_representante(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("finanzas:emisores") + "?embed=1")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, '"tabId": "finanzas-emisores"')
        self.assertContains(respuesta, "Registrar emisor")

    def test_detalle_muestra_version_e_historial_a_usuario_de_consulta(self):
        emisor = self.crear_emisor()
        config = crear_configuracion(actor=self.admin, emisor_id=emisor.pk, datos=self.datos_config())
        self.client.force_login(self.consulta)
        respuesta = self.client.get(reverse("finanzas:emisor_detalle", args=(emisor.pk,)))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Historial de configuración")
        self.assertContains(respuesta, "v1")
        self.assertNotContains(respuesta, ">Activar</button>")


@skipUnless(connection.vendor == "mysql", "La concurrencia se valida exclusivamente en MariaDB.")
class ActivacionConcurrenteMariaDBTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        modulo = ModuloSistema.objects.create(clave="FINANZAS", nombre="Finanzas", activo=True)
        rol = RolSistema.objects.create(
            clave="DIRECCION_REPRESENTANTE_LEGAL", nombre="Representante Legal",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        self.usuario = get_user_model().objects.create_user(username="concurrencia")
        perfil = PerfilUsuarioSistema.objects.create(usuario=self.usuario, rol=rol, activo=True)
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=modulo, puede_ver=True,
            puede_administrar_emisores=True, puede_administrar_configuracion_fiscal=True,
        )
        self.emisor = guardar_emisor(actor=self.usuario, datos={
            "rfc": "GDS010101AA1", "alias": "GDS", "tipo_persona": "MORAL",
            "empresa": None, "orden": 1,
        })
        datos = {"razon_social": "GDS", "regimen_fiscal": "601",
                 "codigo_postal_expedicion": "91000", "observaciones": ""}
        self.configs = [crear_configuracion(actor=self.usuario, emisor_id=self.emisor.pk, datos=datos)
                        for _ in range(2)]

    def test_dos_activaciones_no_dejan_dos_vigentes(self):
        barrera = Barrier(2); resultados = []

        def ejecutar(config_id):
            close_old_connections()
            try:
                usuario = get_user_model().objects.get(pk=self.usuario.pk)
                barrera.wait()
                activar_configuracion(actor=usuario, configuracion_id=config_id)
                resultados.append("ok")
            except Exception as exc:  # el motor puede resolver un interbloqueo abortando una transacción
                resultados.append(type(exc).__name__)
            finally:
                close_old_connections()

        hilos = [Thread(target=ejecutar, args=(item.pk,)) for item in self.configs]
        for hilo in hilos: hilo.start()
        for hilo in hilos: hilo.join(20)
        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(len(resultados), 2)
        self.assertEqual(
            ConfiguracionFiscalEmisor.objects.filter(
                emisor=self.emisor, estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
            ).count(),
            1,
        )
