"""Lectura individual y destinatarios operativos de notificaciones."""

import re

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.sistema.models import (
    LecturaNotificacionSistema,
    ModuloSistema,
    NotificacionSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.sistema.services.flujo_notificaciones_service import notificar_evento_flujo
from apps.sistema.views import obtener_notificaciones_visibles_usuario


class LecturaIndividualNotificacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.get_or_create(
            clave="ALMACEN",
            defaults={"nombre": "Almacén"},
        )[0]
        cls.rol_consulta = RolSistema.objects.create(
            clave="TEST_NOTIF_ALMACEN_CONSULTA",
            nombre="Almacén consulta",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        cls.rol_operativo = RolSistema.objects.create(
            clave="TEST_NOTIF_ALMACEN_OPERATIVO",
            nombre="Almacén operativo",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_consulta,
            modulo=cls.modulo,
            puede_ver=True,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_operativo,
            modulo=cls.modulo,
            puede_ver=True,
            puede_preparar_material=True,
        )
        User = get_user_model()
        cls.consulta = User.objects.create_user(username="almacen_consulta")
        cls.operativo_a = User.objects.create_user(username="almacen_operativo_a")
        cls.operativo_b = User.objects.create_user(username="almacen_operativo_b")
        PerfilUsuarioSistema.objects.create(usuario=cls.consulta, rol=cls.rol_consulta)
        PerfilUsuarioSistema.objects.create(usuario=cls.operativo_a, rol=cls.rol_operativo)
        PerfilUsuarioSistema.objects.create(usuario=cls.operativo_b, rol=cls.rol_operativo)

        modulo_direccion = ModuloSistema.objects.get_or_create(
            clave="DIRECCION", defaults={"nombre": "Dirección"}
        )[0]
        rol_direccion_consulta = RolSistema.objects.create(
            clave="TEST_NOTIF_DIRECCION_CONSULTA",
            nombre="Dirección consulta",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        rol_direccion_autoriza = RolSistema.objects.create(
            clave="TEST_NOTIF_DIRECCION_AUTORIZA",
            nombre="Dirección autoriza",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol_direccion_consulta,
            modulo=modulo_direccion,
            puede_ver=True,
        )
        PermisoRolModulo.objects.create(
            rol=rol_direccion_autoriza,
            modulo=modulo_direccion,
            puede_ver=True,
            puede_autorizar=True,
        )
        cls.direccion_consulta = User.objects.create_user(username="direccion_solo_ver")
        cls.direccion_autoriza = User.objects.create_user(username="direccion_autoriza")
        PerfilUsuarioSistema.objects.create(
            usuario=cls.direccion_consulta, rol=rol_direccion_consulta
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.direccion_autoriza, rol=rol_direccion_autoriza
        )

        cls.aviso, _ = notificar_evento_flujo(
            evento="DECISION_PROYECTOS_CONFIRMADA",
            referencia_id=991,
            titulo="Material confirmado",
            mensaje="Almacén puede iniciar la preparación.",
            modulo_origen="PROYECTOS",
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
            url_destino="/almacen/requisiciones/991/orden-preparacion/",
        )

    def ids_visibles(self, usuario):
        return set(
            obtener_notificaciones_visibles_usuario(usuario).values_list("pk", flat=True)
        )

    def test_aviso_operativo_requiere_preparar_material(self):
        self.assertNotIn(self.aviso.pk, self.ids_visibles(self.consulta))
        self.assertIn(self.aviso.pk, self.ids_visibles(self.operativo_a))

    def test_lectura_compartida_no_afecta_otro_destinatario(self):
        url = reverse("sistema:notificacion_marcar_vista", args=[self.aviso.pk])
        self.client.force_login(self.operativo_a)
        total_antes = self.client.get(
            reverse("sistema:notificaciones_sistema")
        ).json()["total_pendientes"]
        self.assertEqual(self.client.post(url).status_code, 200)

        self.assertNotIn(self.aviso.pk, self.ids_visibles(self.operativo_a))
        self.assertIn(self.aviso.pk, self.ids_visibles(self.operativo_b))
        self.aviso.refresh_from_db()
        self.assertFalse(self.aviso.leida)
        self.assertTrue(
            LecturaNotificacionSistema.objects.filter(
                notificacion=self.aviso,
                usuario=self.operativo_a,
            ).exists()
        )

        respuesta_api = self.client.get(reverse("sistema:notificaciones_sistema"))
        self.assertEqual(
            respuesta_api.json()["total_pendientes"], total_antes - 1
        )
        self.assertNotIn(
            self.aviso.pk,
            {item["id"] for item in respuesta_api.json()["notificaciones"]},
        )

    def test_post_repetido_no_duplica_lectura(self):
        self.aviso.marcar_como_leida_por(self.operativo_a)
        self.aviso.marcar_como_leida_por(self.operativo_a)
        self.assertEqual(
            LecturaNotificacionSistema.objects.filter(
                notificacion=self.aviso,
                usuario=self.operativo_a,
            ).count(),
            1,
        )

    def test_aviso_sin_destino_navegable_puede_marcarse_leido(self):
        aviso, _ = notificar_evento_flujo(
            evento="DECISION_PROYECTOS_CONFIRMADA",
            referencia_id=992,
            titulo="Aviso sin enlace",
            mensaje="Debe poder cerrarse desde la campana.",
            modulo_origen="PROYECTOS",
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
            url_destino="",
        )
        self.client.force_login(self.operativo_a)
        respuesta = self.client.post(
            reverse("sistema:notificacion_marcar_vista", args=[aviso.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn(aviso.pk, self.ids_visibles(self.operativo_a))

    @override_settings(CSRF_COOKIE_NAME="sipres_prueba_csrftoken")
    def test_topbar_entrega_token_valido_con_cookie_csrf_personalizada(self):
        admin = get_user_model().objects.create_superuser(
            username="admin_csrf_notificaciones", password="test"
        )
        aviso = NotificacionSistema.objects.create(
            titulo="Aviso CSRF",
            mensaje="Aviso personal",
            modulo_destino=NotificacionSistema.ModuloDestino.GENERAL,
            usuario_destino=admin,
            referencia_modelo="test.AvisoCsrf",
            referencia_id=993,
        )
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(admin)
        # El dashboard de Sistema es contenido embebido y, correctamente, no
        # duplica la topbar. El shell normal de Mi Espacio es quien entrega el
        # token utilizado por la campana y por las pestañas WorkTabs.
        pagina = cliente.get(reverse("mi_espacio:index"))
        self.assertEqual(pagina.status_code, 200)
        coincidencia = re.search(
            rb'data-csrf-token="([A-Za-z0-9]+)"', pagina.content
        )
        self.assertIsNotNone(coincidencia)
        self.assertIn("sipres_prueba_csrftoken", cliente.cookies)
        respuesta = cliente.post(
            reverse("sistema:notificacion_marcar_vista", args=[aviso.pk]),
            HTTP_X_CSRFTOKEN=coincidencia.group(1).decode("ascii"),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(respuesta.status_code, 200)
        aviso.refresh_from_db()
        self.assertTrue(aviso.leida)

    def test_notificacion_explicita_conserva_compatibilidad(self):
        aviso = NotificacionSistema.objects.create(
            titulo="Aviso personal",
            mensaje="Solo para una persona",
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
            usuario_destino=self.operativo_a,
            referencia_modelo="test.AvisoPersonal",
            referencia_id=1,
        )
        aviso.marcar_como_leida_por(self.operativo_a)
        aviso.refresh_from_db()
        self.assertTrue(aviso.leida)
        self.assertIsNotNone(aviso.fecha_leida)
        self.assertFalse(
            LecturaNotificacionSistema.objects.filter(notificacion=aviso).exists()
        )

    def test_lectura_no_resuelve_la_tarea_operativa(self):
        self.aviso.marcar_como_leida_por(self.operativo_a)
        self.aviso.refresh_from_db()
        self.assertTrue(self.aviso.activo)

    def test_aviso_historico_leido_globalmente_no_reaparece(self):
        self.aviso.leida = True
        self.aviso.save(update_fields=["leida"])
        self.assertNotIn(self.aviso.pk, self.ids_visibles(self.operativo_a))
        self.assertNotIn(self.aviso.pk, self.ids_visibles(self.operativo_b))

    def test_reactivacion_de_ciclo_limpia_lecturas_individuales(self):
        self.aviso.marcar_como_leida_por(self.operativo_a)
        self.aviso.activo = False
        self.aviso.save(update_fields=["activo"])
        notificar_evento_flujo(
            evento="DECISION_PROYECTOS_CONFIRMADA",
            referencia_id=991,
            titulo="Material confirmado de nuevo",
            mensaje="La tarea volvió legítimamente a Almacén.",
            modulo_origen="PROYECTOS",
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
            url_destino="/almacen/requisiciones/991/orden-preparacion/",
            reactivar_si_resuelta=True,
        )
        self.assertFalse(
            LecturaNotificacionSistema.objects.filter(
                notificacion=self.aviso,
                usuario=self.operativo_a,
            ).exists()
        )
        self.assertIn(self.aviso.pk, self.ids_visibles(self.operativo_a))

    def test_usuario_ajeno_no_puede_marcar_aviso_operativo(self):
        url = reverse("sistema:notificacion_marcar_vista", args=[self.aviso.pk])
        self.client.force_login(self.consulta)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertFalse(
            LecturaNotificacionSistema.objects.filter(
                notificacion=self.aviso,
                usuario=self.consulta,
            ).exists()
        )

    def test_autorizacion_economica_solo_notifica_a_quien_puede_autorizar(self):
        aviso = NotificacionSistema.objects.create(
            titulo="Autorización de compra pendiente",
            mensaje="Se requiere decisión económica.",
            modulo_origen="COMPRAS",
            modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
            referencia_modelo="compras.SolicitudAutorizacionCompra",
            referencia_id=77,
        )
        self.assertNotIn(aviso.pk, self.ids_visibles(self.direccion_consulta))
        self.assertIn(aviso.pk, self.ids_visibles(self.direccion_autoriza))

    def test_superusuario_sin_perfil_registra_lectura_sin_consumir_aviso_ajeno(self):
        admin = get_user_model().objects.create_superuser(
            username="auditor_sin_perfil",
            email="auditor-sin-perfil@example.test",
            password="test",
        )
        self.assertIn(self.aviso.pk, self.ids_visibles(admin))
        self.client.force_login(admin)
        respuesta = self.client.post(
            reverse("sistema:notificacion_marcar_vista", args=[self.aviso.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(
            LecturaNotificacionSistema.objects.filter(
                notificacion=self.aviso,
                usuario=admin,
            ).exists()
        )
        self.assertNotIn(self.aviso.pk, self.ids_visibles(admin))
        self.assertIn(self.aviso.pk, self.ids_visibles(self.operativo_a))

        respuesta_api = self.client.get(reverse("sistema:notificaciones_sistema"))
        self.assertNotIn(
            self.aviso.pk,
            {item["id"] for item in respuesta_api.json()["notificaciones"]},
        )

    def test_superusuario_con_perfil_tambien_registra_lectura_individual(self):
        admin = get_user_model().objects.create_superuser(
            username="auditor_con_perfil",
            email="auditor-con-perfil@example.test",
            password="test",
        )
        PerfilUsuarioSistema.objects.create(usuario=admin, rol=self.rol_operativo)
        self.assertIn(self.aviso.pk, self.ids_visibles(admin))
        self.client.force_login(admin)
        respuesta = self.client.post(
            reverse("sistema:notificacion_marcar_vista", args=[self.aviso.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(
            LecturaNotificacionSistema.objects.filter(
                notificacion=self.aviso, usuario=admin
            ).exists()
        )
        self.assertIn(self.aviso.pk, self.ids_visibles(self.operativo_a))

    def test_superusuario_puede_leer_aviso_personal_propio(self):
        admin = get_user_model().objects.create_superuser(
            username="admin_destinatario",
            email="admin-destinatario@example.test",
            password="test",
        )
        aviso = NotificacionSistema.objects.create(
            titulo="Aviso administrativo personal",
            mensaje="Dirigido al administrador.",
            modulo_destino=NotificacionSistema.ModuloDestino.GENERAL,
            usuario_destino=admin,
            referencia_modelo="test.AvisoAdmin",
            referencia_id=91,
        )
        self.client.force_login(admin)
        respuesta = self.client.post(
            reverse("sistema:notificacion_marcar_vista", args=[aviso.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        aviso.refresh_from_db()
        self.assertTrue(aviso.leida)
