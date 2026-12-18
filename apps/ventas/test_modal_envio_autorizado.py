from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    NotificacionSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio


class ModalEnvioCotizacionAutorizadaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente de prueba")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Servicio para envío de cotización",
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente,
            expediente=cls.expediente,
            asunto="Cotización autorizada",
            subtotal=Decimal("100.00"),
            iva=Decimal("16.00"),
            total=Decimal("116.00"),
            estado=Cotizacion.EstadoCotizacion.APROBADA,
            estado_envio=Cotizacion.EstadoEnvio.PENDIENTE,
        )
        cls.usuario_envio = get_user_model().objects.create_superuser(
            username="ventas-envio",
            password="prueba",
        )

        modulo_ventas, _ = ModuloSistema.objects.get_or_create(
            clave="VENTAS",
            defaults={"nombre": "Ventas"},
        )
        rol_lector = RolSistema.objects.create(
            clave="PRUEBA_VENTAS_SOLO_LECTURA",
            nombre="Ventas solo lectura",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol_lector,
            modulo=modulo_ventas,
            puede_ver=True,
            puede_enviar=False,
        )
        cls.usuario_solo_lectura = get_user_model().objects.create_user(
            username="ventas-lector",
            password="prueba",
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_solo_lectura,
            rol=rol_lector,
        )
        cls.expediente.cotizador_responsable = cls.usuario_solo_lectura
        cls.expediente.save(update_fields=["cotizador_responsable"])

    def abrir_detalle(self, usuario, **parametros):
        self.client.force_login(usuario)
        return self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk]),
            parametros,
        )

    def test_notificacion_abre_una_sola_instancia_si_envio_esta_pendiente(self):
        respuesta = self.abrir_detalle(
            self.usuario_envio,
            embed="1",
            origen="envio",
            abrir_envio="1",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'id="modalAsistenteFlujoCotizacion"', count=1)
        self.assertContains(respuesta, 'data-auto-open="true"')
        self.assertContains(respuesta, "Enviar al cliente")

    def test_acceso_normal_no_abre_el_modal_automaticamente(self):
        respuesta = self.abrir_detalle(self.usuario_envio, embed="1")

        self.assertNotContains(respuesta, 'id="modalAsistenteFlujoCotizacion"')

    def test_cotizacion_sin_autorizacion_no_abre_desde_notificacion(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION
        self.cotizacion.save(update_fields=["estado"])

        respuesta = self.abrir_detalle(self.usuario_envio, abrir_envio="1")

        self.assertNotContains(respuesta, 'id="modalAsistenteFlujoCotizacion"')

    def test_cotizacion_ya_enviada_no_abre_desde_notificacion(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE
        self.cotizacion.estado_envio = Cotizacion.EstadoEnvio.ENVIADA_CORREO
        self.cotizacion.save(update_fields=["estado", "estado_envio"])

        respuesta = self.abrir_detalle(self.usuario_envio, abrir_envio="1")

        self.assertNotContains(respuesta, 'id="modalAsistenteFlujoCotizacion"')

    def test_usuario_sin_permiso_enviar_no_abre_modal(self):
        respuesta = self.abrir_detalle(
            self.usuario_solo_lectura,
            abrir_envio="1",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'id="modalAsistenteFlujoCotizacion"')

    def test_recargar_conserva_la_apertura_manual(self):
        respuesta = self.abrir_detalle(self.usuario_envio, actualizar="1")

        self.assertContains(respuesta, 'id="modalAsistenteFlujoCotizacion"', count=1)

    def test_autorizacion_direccion_notifica_con_disparador_de_un_solo_uso(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION
        self.cotizacion.save(update_fields=["estado"])
        self.client.force_login(self.usuario_envio)

        respuesta = self.client.post(
            reverse(
                "direccion:autorizaciones_cotizacion_aprobar",
                args=[self.cotizacion.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)
        notificacion = NotificacionSistema.objects.get(
            referencia_modelo="FlujoServicio:COTIZACION_APROBADA",
            referencia_id=self.cotizacion.pk,
        )
        self.assertIn("abrir_envio=1", notificacion.url_destino)
        self.assertEqual(notificacion.tab_id, f"ventas-cotizacion-{self.cotizacion.pk}")

