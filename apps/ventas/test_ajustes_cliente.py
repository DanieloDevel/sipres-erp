from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
"""Regresión para rechazo comercial y solicitud personal de nueva versión."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import ModuloSistema, NotificacionSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio
from apps.ventas.services.ajustes_cliente import EVENTO_AJUSTE_CLIENTE


class AjusteClienteCotizadorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.jefa = User.objects.create_user(username="jefa-ajuste-test", password="prueba")
        cls.operativo = User.objects.create_user(username="cotizador-ajuste-test", password="prueba")
        cls.otro = User.objects.create_user(username="otro-ajuste-test", password="prueba")
        modulo, _ = ModuloSistema.objects.get_or_create(clave="VENTAS", defaults={"nombre": "Ventas"})
        for user, jerarquia in (
            (cls.jefa, RolSistema.Jerarquia.JEFE_AREA),
            (cls.operativo, RolSistema.Jerarquia.OPERATIVO_AREA),
            (cls.otro, RolSistema.Jerarquia.OPERATIVO_AREA),
        ):
            rol, _ = RolSistema.objects.get_or_create(
                area=RolSistema.AreaSistema.VENTAS, jerarquia=jerarquia,
                defaults={"nombre": f"Ventas {jerarquia}"},
            )
            PerfilUsuarioSistema.objects.create(usuario=user, rol=rol)
            permiso, _ = PermisoRolModulo.objects.get_or_create(rol=rol, modulo=modulo)
            permiso.puede_ver = True
            permiso.puede_crear = True
            permiso.puede_editar = True
            permiso.puede_enviar = jerarquia == RolSistema.Jerarquia.JEFE_AREA
            permiso.save()
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente ficticio ajuste")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente, descripcion_solicitud="Cotización con ajuste de precio",
            cotizador_responsable=cls.operativo, requiere_site_survey=False,
        )
        cls.v1 = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente, expediente=cls.expediente,
            version=1,
            estado=Cotizacion.EstadoCotizacion.RECHAZADA,
            asunto="Red y cámaras de prueba",
            observaciones_internas="Rechazo del cliente: solicita mejor precio",
            creada_por=cls.operativo,
        )

    def ruta_aviso(self):
        return reverse("ventas:cotizacion_solicitar_ajuste_cliente", args=[self.v1.pk])

    def ruta_version(self):
        return reverse("ventas:cotizacion_copiar_nueva_version", args=[self.v1.pk])

    def avisar(self, texto="Reducir costo de cámaras, sin modificar cantidades"):
        self.client.force_login(self.jefa)
        return self.client.post(self.ruta_aviso(), {"indicaciones_ajuste": texto})

    def notificacion(self):
        return NotificacionSistema.objects.get(
            referencia_modelo=clave_evento_flujo(EVENTO_AJUSTE_CLIENTE),
            referencia_id=self.v1.pk,
        )

    def test_aviso_solo_al_cotizador_asignado(self):
        respuesta = self.avisar()
        self.assertEqual(respuesta.status_code, 302)
        aviso = self.notificacion()
        self.assertEqual(aviso.usuario_destino_id, self.operativo.pk)
        self.assertIn("Reducir costo", aviso.mensaje)
        self.assertTrue(aviso.activo)
        self.assertFalse(aviso.leida)

    def test_jefatura_no_puede_generar_version_pero_si_avisar(self):
        self.avisar()
        self.client.force_login(self.jefa)
        self.assertEqual(self.client.post(self.ruta_version()).status_code, 403)
        self.assertFalse(Cotizacion.objects.filter(consecutivo=self.v1.consecutivo, version=2).exists())

    def test_operativo_no_crea_version_sin_aviso(self):
        self.client.force_login(self.operativo)
        self.assertEqual(self.client.post(self.ruta_version()).status_code, 403)
        self.assertEqual(self.client.post(self.ruta_aviso(), {"indicaciones_ajuste": "x"}).status_code, 403)

    def test_otro_cotizador_no_crea_version_aunque_exista_aviso(self):
        self.avisar()
        self.client.force_login(self.otro)
        self.assertEqual(self.client.post(self.ruta_version()).status_code, 403)

    def test_operativo_aviso_crea_v2_y_resuelve_el_aviso(self):
        self.avisar()
        self.client.force_login(self.operativo)
        respuesta = self.client.post(self.ruta_version())
        self.assertEqual(respuesta.status_code, 302)
        v2 = Cotizacion.objects.get(consecutivo=self.v1.consecutivo, version=2)
        self.assertEqual(v2.estado, Cotizacion.EstadoCotizacion.BORRADOR)
        self.assertEqual(v2.creada_por_id, self.operativo.pk)
        self.assertIn("Reducir costo de cámaras", v2.observaciones_internas)
        self.v1.refresh_from_db()
        self.assertEqual(self.v1.estado, Cotizacion.EstadoCotizacion.RECHAZADA)
        self.assertFalse(self.notificacion().activo)
        self.assertEqual(self.client.post(self.ruta_version()).status_code, 403)
        self.assertEqual(Cotizacion.objects.filter(consecutivo=self.v1.consecutivo, version=2).count(), 1)

    def test_reenvio_no_duplica_notificacion_y_la_reactiva(self):
        self.avisar()
        original = self.notificacion()
        original.marcar_como_leida()
        self.avisar("Nuevo ajuste solicitado")
        aviso = self.notificacion()
        self.assertEqual(original.pk, aviso.pk)
        self.assertFalse(aviso.leida)
        self.assertEqual(aviso.mensaje, "Nuevo ajuste solicitado")

    def test_reasignacion_impide_version_al_anterior_y_permite_reenviar(self):
        self.avisar()
        self.expediente.cotizador_responsable = self.otro
        self.expediente.save(update_fields=["cotizador_responsable"])
        self.client.force_login(self.operativo)
        self.assertEqual(self.client.post(self.ruta_version()).status_code, 403)
        self.avisar("Cambiar precio según cliente")
        self.assertEqual(self.notificacion().usuario_destino_id, self.otro.pk)

    def test_solicitud_sin_indicaciones_no_genera_notificacion(self):
        respuesta = self.avisar("")
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(NotificacionSistema.objects.filter(
            referencia_modelo=clave_evento_flujo(EVENTO_AJUSTE_CLIENTE),
            referencia_id=self.v1.pk,
        ).exists())

    def test_botones_diferentes_segun_usuario(self):
        self.client.force_login(self.jefa)
        respuesta = self.client.get(reverse("ventas:cotizacion_detail", args=[self.v1.pk]))
        self.assertContains(respuesta, "Avisar al cotizador")
        self.avisar()
        self.client.force_login(self.operativo)
        respuesta = self.client.get(reverse("ventas:cotizacion_detail", args=[self.v1.pk]))
        self.assertContains(respuesta, "Crear nueva versión")
        self.assertNotContains(respuesta, 'id="modalSolicitarAjusteCliente"')
