"""Destinatarios de alertas de revisión (base de pruebas Django aislada)."""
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


class DestinatariosRevisionesCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulos = {
            area: ModuloSistema.objects.get_or_create(
                clave=area, defaults={"nombre": area}
            )[0]
            for area in ("VENTAS", "PROYECTOS", "DIRECCION")
        }
        cls.roles = {}
        for area in cls.modulos:
            for jerarquia in (
                RolSistema.Jerarquia.JEFE_AREA,
                RolSistema.Jerarquia.OPERATIVO_AREA,
                RolSistema.Jerarquia.AUXILIAR_AREA,
            ):
                rol = RolSistema.objects.create(
                    clave=f"TEST_NOTIF_{area}_{jerarquia}",
                    nombre=f"{area} {jerarquia}", area=area, jerarquia=jerarquia,
                )
                cls.roles[(area, jerarquia)] = rol
                PermisoRolModulo.objects.create(
                    rol=rol,
                    modulo=cls.modulos[area],
                    puede_ver=True,
                    puede_autorizar=jerarquia == RolSistema.Jerarquia.JEFE_AREA,
                )

        User = get_user_model()
        cls.usuarios = {}
        for nombre, area, jerarquia in (
            ("mariel", "VENTAS", RolSistema.Jerarquia.JEFE_AREA),
            ("jonathan", "VENTAS", RolSistema.Jerarquia.OPERATIVO_AREA),
            ("auxiliar", "VENTAS", RolSistema.Jerarquia.AUXILIAR_AREA),
            ("jefe_proyectos", "PROYECTOS", RolSistema.Jerarquia.JEFE_AREA),
            ("operativo_proyectos", "PROYECTOS", RolSistema.Jerarquia.OPERATIVO_AREA),
            ("jefe_direccion", "DIRECCION", RolSistema.Jerarquia.JEFE_AREA),
            ("operativo_direccion", "DIRECCION", RolSistema.Jerarquia.OPERATIVO_AREA),
        ):
            usuario = User.objects.create_user(username=nombre)
            PerfilUsuarioSistema.objects.create(
                usuario=usuario, rol=cls.roles[(area, jerarquia)],
            )
            cls.usuarios[nombre] = usuario

        cls.avisos = {}
        for area in cls.modulos:
            notificacion, _ = notificar_evento_flujo(
                evento=f"COTIZACION_REVISION_{area}",
                referencia_id=101,
                titulo=f"Revisar en {area}",
                mensaje="Cotización de prueba",
                modulo_origen="VENTAS",
                modulo_destino=area,
                url_destino=f"/{area.lower()}/revision/101/",
            )
            cls.avisos[area] = notificacion
        cls.aviso_general_ventas, _ = notificar_evento_flujo(
            evento="AVISO_GENERAL_VENTAS",
            referencia_id=202,
            titulo="Aviso general",
            mensaje="Comunicado del área",
            modulo_origen="SISTEMA",
            modulo_destino="VENTAS",
        )

    def visibles(self, nombre):
        return set(
            obtener_notificaciones_visibles_usuario(
                self.usuarios[nombre]
            ).values_list("pk", flat=True)
        )

    def test_jefatura_ventas_recibe_revision_y_operativo_no(self):
        self.assertIn(self.avisos["VENTAS"].pk, self.visibles("mariel"))
        for nombre in ("jonathan", "auxiliar"):
            self.assertNotIn(self.avisos["VENTAS"].pk, self.visibles(nombre))
            self.assertIn(self.aviso_general_ventas.pk, self.visibles(nombre))

    def test_permisos_individuales_de_autorizar_no_convierten_en_jefe(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.usuarios["jonathan"].perfil_sistema,
            modulo=self.modulos["VENTAS"],
            puede_autorizar=True,
        )
        self.assertNotIn(self.avisos["VENTAS"].pk, self.visibles("jonathan"))

    def test_jefatura_ventas_con_rol_adicional_recibe_revision(self):
        usuario = self.usuarios["operativo_proyectos"]
        usuario.perfil_sistema.roles_adicionales.add(
            self.roles[("VENTAS", RolSistema.Jerarquia.JEFE_AREA)]
        )
        self.assertIn(
            self.avisos["VENTAS"].pk,
            set(obtener_notificaciones_visibles_usuario(usuario).values_list("pk", flat=True)),
        )

    def test_proyectos_solo_destinatarios_autorizados(self):
        self.assertIn(self.avisos["PROYECTOS"].pk, self.visibles("jefe_proyectos"))
        self.assertNotIn(self.avisos["PROYECTOS"].pk, self.visibles("operativo_proyectos"))
        self.assertNotIn(self.avisos["PROYECTOS"].pk, self.visibles("mariel"))

    def test_direccion_solo_destinatarios_autorizados(self):
        self.assertIn(self.avisos["DIRECCION"].pk, self.visibles("jefe_direccion"))
        self.assertNotIn(self.avisos["DIRECCION"].pk, self.visibles("operativo_direccion"))
        self.assertNotIn(self.avisos["DIRECCION"].pk, self.visibles("mariel"))

    def test_permiso_individual_autorizar_proyectos_permite_aviso(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.usuarios["operativo_proyectos"].perfil_sistema,
            modulo=self.modulos["PROYECTOS"],
            puede_autorizar=True,
        )
        self.assertIn(self.avisos["PROYECTOS"].pk, self.visibles("operativo_proyectos"))

    def test_destinatario_explicitamente_incorrecto_tampoco_recibe_revision(self):
        aviso, _ = notificar_evento_flujo(
            evento="COTIZACION_REVISION_VENTAS", referencia_id=303,
            titulo="Revisión dirigida", mensaje="De prueba",
            modulo_origen="VENTAS", modulo_destino="VENTAS",
            usuario_destino=self.usuarios["jonathan"],
        )
        self.assertNotIn(aviso.pk, self.visibles("jonathan"))

    def test_no_permite_marcar_como_leida_revision_ajena(self):
        aviso = self.avisos["VENTAS"]
        url = reverse("sistema:notificacion_marcar_vista", args=[aviso.pk])
        self.client.force_login(self.usuarios["jonathan"])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.usuarios["mariel"])
        self.assertEqual(self.client.post(url).status_code, 200)

    def test_api_no_entrega_la_revision_a_operativo(self):
        self.client.force_login(self.usuarios["jonathan"])
        respuesta = self.client.get(reverse("sistema:notificaciones_sistema"))
        self.assertEqual(respuesta.status_code, 200)
        ids = {dato["id"] for dato in respuesta.json()["notificaciones"]}
        self.assertNotIn(self.avisos["VENTAS"].pk, ids)
        self.assertIn(self.aviso_general_ventas.pk, ids)

    def test_superusuario_puede_auditar_las_tres_etapas(self):
        usuario = get_user_model().objects.create_superuser(
            username="auditor", password="x", email="auditor@example.test",
        )
        ids = set(
            obtener_notificaciones_visibles_usuario(usuario).values_list("pk", flat=True)
        )
        self.assertTrue({aviso.pk for aviso in self.avisos.values()} <= ids)

    def test_aviso_resuelto_no_se_muestra(self):
        aviso = self.avisos["VENTAS"]
        aviso.activo = False
        aviso.save(update_fields=["activo"])
        self.assertNotIn(aviso.pk, self.visibles("mariel"))
