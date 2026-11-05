"""Aviso de cotización autorizada: solo Jefatura de Ventas con enviar."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    NotificacionSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.flujo_notificaciones_service import (
    clave_evento_flujo,
    notificar_evento_flujo,
)
from apps.sistema.views import obtener_notificaciones_visibles_usuario


class DestinatariosEnvioCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.get_or_create(
            clave="VENTAS", defaults={"nombre": "Ventas"},
        )[0]
        cls.roles = {}
        for jerarquia, enviar in (
            (RolSistema.Jerarquia.JEFE_AREA, True),
            (RolSistema.Jerarquia.OPERATIVO_AREA, False),
            (RolSistema.Jerarquia.AUXILIAR_AREA, False),
        ):
            rol = RolSistema.objects.create(
                clave=f"TEST_ENVIO_COT_{jerarquia}",
                nombre=f"Ventas {jerarquia}",
                area=RolSistema.AreaSistema.VENTAS,
                jerarquia=jerarquia,
            )
            cls.roles[jerarquia] = rol
            PermisoRolModulo.objects.create(
                rol=rol, modulo=cls.modulo,
                puede_ver=True, puede_enviar=enviar,
                puede_autorizar=jerarquia == RolSistema.Jerarquia.JEFE_AREA,
            )

        cls.usuarios = {}
        User = get_user_model()
        for nombre, jerarquia in (
            ("mariel", RolSistema.Jerarquia.JEFE_AREA),
            ("jonathan", RolSistema.Jerarquia.OPERATIVO_AREA),
            ("auxiliar", RolSistema.Jerarquia.AUXILIAR_AREA),
        ):
            usuario = User.objects.create_user(username=f"prueba_{nombre}")
            PerfilUsuarioSistema.objects.create(
                usuario=usuario, rol=cls.roles[jerarquia],
            )
            cls.usuarios[nombre] = usuario

        cls.aviso, _ = notificar_evento_flujo(
            evento="COTIZACION_APROBADA",
            referencia_id=10002,
            titulo="Cotización autorizada por Dirección",
            mensaje="Ya puede enviarse al cliente",
            modulo_origen="DIRECCION",
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
            url_destino="/ventas/cotizaciones/10002/?abrir_envio=1",
        )
        cls.aviso_general, _ = notificar_evento_flujo(
            evento="AVISO_GENERAL_VENTAS", referencia_id=10002,
            titulo="Aviso general", mensaje="Comunicado",
            modulo_origen="SISTEMA",
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        )

    def visibles(self, usuario):
        return set(
            obtener_notificaciones_visibles_usuario(usuario).values_list("pk", flat=True)
        )

    def test_solo_jefatura_ventas_ve_cotizacion_lista_para_enviar(self):
        self.assertIn(self.aviso.pk, self.visibles(self.usuarios["mariel"]))
        for nombre in ("jonathan", "auxiliar"):
            self.assertNotIn(self.aviso.pk, self.visibles(self.usuarios[nombre]))
            self.assertIn(self.aviso_general.pk, self.visibles(self.usuarios[nombre]))

    def test_permiso_individual_enviar_no_convierte_a_operativo_en_jefe(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.usuarios["jonathan"].perfil_sistema,
            modulo=self.modulo, puede_enviar=True,
        )
        self.assertNotIn(self.aviso.pk, self.visibles(self.usuarios["jonathan"]))

    def test_jefe_sin_permiso_enviar_no_recibe_aviso(self):
        permiso = PermisoRolModulo.objects.get(
            rol=self.roles[RolSistema.Jerarquia.JEFE_AREA], modulo=self.modulo,
        )
        permiso.puede_enviar = False
        permiso.save(update_fields=["puede_enviar"])
        self.assertNotIn(self.aviso.pk, self.visibles(self.usuarios["mariel"]))

    def test_permiso_individual_enviar_habilita_a_jefatura(self):
        permiso = PermisoRolModulo.objects.get(
            rol=self.roles[RolSistema.Jerarquia.JEFE_AREA], modulo=self.modulo,
        )
        permiso.puede_enviar = False
        permiso.save(update_fields=["puede_enviar"])
        PermisoUsuarioModulo.objects.create(
            perfil=self.usuarios["mariel"].perfil_sistema,
            modulo=self.modulo, puede_enviar=True,
        )
        self.assertIn(self.aviso.pk, self.visibles(self.usuarios["mariel"]))

    def test_jefe_ventas_con_rol_adicional_ve_aviso(self):
        usuario = self.usuarios["jonathan"]
        usuario.perfil_sistema.roles_adicionales.add(
            self.roles[RolSistema.Jerarquia.JEFE_AREA]
        )
        self.assertIn(self.aviso.pk, self.visibles(usuario))

    def test_aviso_explicitamente_dirigido_a_operativo_tampoco_se_expone(self):
        aviso, _ = notificar_evento_flujo(
            evento="COTIZACION_APROBADA", referencia_id=20002,
            titulo="Otra cotización", mensaje="Prueba",
            modulo_origen="DIRECCION",
            modulo_destino="VENTAS",
            usuario_destino=self.usuarios["jonathan"],
        )
        self.assertNotIn(aviso.pk, self.visibles(self.usuarios["jonathan"]))

    def test_api_no_muestra_el_aviso_al_operativo(self):
        self.client.force_login(self.usuarios["jonathan"])
        respuesta = self.client.get(reverse("sistema:notificaciones_sistema"))
        self.assertEqual(respuesta.status_code, 200)
        ids = {aviso["id"] for aviso in respuesta.json()["notificaciones"]}
        self.assertNotIn(self.aviso.pk, ids)
        self.assertIn(self.aviso_general.pk, ids)

    def test_operativo_no_puede_marcar_la_notificacion_como_leida(self):
        url = reverse("sistema:notificacion_marcar_vista", args=[self.aviso.pk])
        self.client.force_login(self.usuarios["jonathan"])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.aviso.refresh_from_db()
        self.assertFalse(self.aviso.leida)
        self.client.force_login(self.usuarios["mariel"])
        self.assertEqual(self.client.post(url).status_code, 200)

    def test_superusuario_conserva_visibilidad_administrativa(self):
        admin = get_user_model().objects.create_superuser(
            username="prueba_supervisor", password="test", email="admin@example.test",
        )
        self.assertIn(self.aviso.pk, self.visibles(admin))

    def test_notificaciones_de_revision_y_avisos_generales_no_cambian(self):
        revision, _ = notificar_evento_flujo(
            evento="COTIZACION_REVISION_VENTAS", referencia_id=10003,
            titulo="Revisión", mensaje="Revisar",
            modulo_origen="VENTAS", modulo_destino="VENTAS",
        )
        self.assertEqual(
            self.aviso.referencia_modelo,
            clave_evento_flujo("COTIZACION_APROBADA"),
        )
        self.assertIn(revision.pk, self.visibles(self.usuarios["mariel"]))
        self.assertNotIn(revision.pk, self.visibles(self.usuarios["jonathan"]))
        self.assertIn(self.aviso_general.pk, self.visibles(self.usuarios["jonathan"]))

    def test_aviso_resuelto_no_aparece_a_jefatura(self):
        self.aviso.activo = False
        self.aviso.save(update_fields=["activo"])
        self.assertNotIn(self.aviso.pk, self.visibles(self.usuarios["mariel"]))
