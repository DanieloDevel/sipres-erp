from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio


class RevisionPdfPermisosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo_ventas = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas PDF")
        cls.modulo_proyectos = ModuloSistema.objects.create(clave="PROYECTOS", nombre="Proyectos PDF")
        cls.modulo_direccion = ModuloSistema.objects.create(clave="DIRECCION", nombre="Dirección PDF")
        cls.ventas = cls._usuario_con_permiso("usuario-ventas-pdf", "VENTAS", cls.modulo_ventas)
        cls.proyectos = cls._usuario_con_permiso("usuario-proyectos-pdf", "PROYECTOS", cls.modulo_proyectos)
        cls.direccion = cls._usuario_con_permiso(
            "usuario-direccion-pdf", "DIRECCION", cls.modulo_direccion, autorizar=True
        )
        cls.sin_permiso = get_user_model().objects.create_user(username="usuario-sin-pdf", password="prueba")
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente PDF interno")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente, descripcion_solicitud="Servicio para PDF interno",
            cotizador_responsable=cls.ventas,
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente,
            expediente=cls.expediente,
            asunto="Revisión interna",
            estado=Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
        )

    @classmethod
    def _usuario_con_permiso(cls, username, area, modulo, autorizar=False):
        usuario = get_user_model().objects.create_user(username=username, password="prueba")
        rol = RolSistema.objects.create(
            nombre=f"{area} PDF {username}", area=area, jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA
        )
        PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
        PermisoRolModulo.objects.create(
            rol=rol,
            modulo=modulo,
            puede_ver=True,
            puede_autorizar=autorizar,
        )
        return usuario

    def obtener_pdf(self, usuario):
        self.client.force_login(usuario)
        with patch("apps.ventas.views.HTML.write_pdf", return_value=b"%PDF-prueba"):
            return self.client.get(
                reverse("ventas:cotizacion_revision_pdf", args=[self.cotizacion.pk])
            )

    def test_ventas_y_proyectos_pueden_consultar_pdf(self):
        for usuario in (self.ventas, self.proyectos):
            with self.subTest(usuario=usuario.username):
                respuesta = self.obtener_pdf(usuario)
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(respuesta["Content-Type"], "application/pdf")

    def test_direccion_autorizadora_puede_consultar_pdf_interno(self):
        self.assertEqual(self.obtener_pdf(self.direccion).status_code, 200)

    def test_las_tres_etapas_pueden_consultar_pdf_cliente(self):
        for usuario in (self.ventas, self.proyectos, self.direccion):
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                with patch("apps.ventas.views.HTML.write_pdf", return_value=b"%PDF-prueba"):
                    respuesta = self.client.get(
                        reverse("ventas:cotizacion_pdf", args=[self.cotizacion.pk])
                    )
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(respuesta["Content-Type"], "application/pdf")

    def test_usuario_sin_ambos_permisos_recibe_403(self):
        self.assertEqual(self.obtener_pdf(self.sin_permiso).status_code, 403)

    def test_estados_internos_permitidos(self):
        estados = (
            Cotizacion.EstadoCotizacion.BORRADOR,
            Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS,
            Cotizacion.EstadoCotizacion.EN_REVISION_PROYECTOS,
            Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION,
            Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA,
            Cotizacion.EstadoCotizacion.APROBADA,
        )
        for estado in estados:
            with self.subTest(estado=estado):
                self.cotizacion.estado = estado
                self.cotizacion.save(update_fields=["estado"])
                self.assertEqual(self.obtener_pdf(self.ventas).status_code, 200)
                self.assertEqual(self.obtener_pdf(self.proyectos).status_code, 200)

    def test_estado_operativo_posterior_permanece_bloqueado(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.ACEPTADA
        self.cotizacion.save(update_fields=["estado"])
        self.assertEqual(self.obtener_pdf(self.ventas).status_code, 302)

    def test_menu_ventas_conserva_ambas_acciones_internas(self):
        self.client.force_login(self.ventas)
        respuesta = self.client.get(reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk]))
        self.assertContains(respuesta, "Ver costos y ganancias")
        self.assertContains(respuesta, "Descargar revisión interna")
