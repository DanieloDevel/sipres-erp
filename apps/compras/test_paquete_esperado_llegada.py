"""Paquete anunciado por Compras: selección previa a la llegada, sin stock automático."""
from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.almacen.models import (
    AlmacenFisico, PaqueteAlmacen, ExistenciaAlmacen,
)
from apps.almacen.services.paqueteria import ErrorPaqueteria, ingresar_reabastecimiento
from apps.compras.models import EnvioOrdenCompra, RecepcionCompra
from apps.sistema.models import (
    ModuloSistema, NotificacionSistema, PerfilUsuarioSistema,
    PermisoUsuarioModulo,
)
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from .services.adquisiciones import confirmar_proveedor
from .test_aviso_paqueteria_esperada import AvisoPaqueteriaEsperadaTests
from .test_incremento3 import ComprasIncrementoTresTests
from .test_incremento4 import ComprasIncrementoCuatroTests


def foto(nombre):
    archivo = BytesIO()
    Image.new("RGB", (2, 2), color="white").save(archivo, format="JPEG")
    return SimpleUploadedFile(nombre, archivo.getvalue(), content_type="image/jpeg")


class PaqueteEsperadoLlegadaTests(TestCase):
    """Usa las fábricas de orden confirmada sin heredar suites completas."""

    @classmethod
    def setUpTestData(cls):
        ComprasIncrementoTresTests.setUpTestData.__func__(cls)

    enviar = ComprasIncrementoTresTests.enviar
    autorizacion_aprobada = ComprasIncrementoCuatroTests.autorizacion_aprobada
    crear_orden = ComprasIncrementoCuatroTests.crear_orden
    preparar_orden_pagada = AvisoPaqueteriaEsperadaTests.preparar_orden_pagada

    def setUp(self):
        ComprasIncrementoTresTests.setUp(self)
        self.temporal = TemporaryDirectory()
        self.media = override_settings(MEDIA_ROOT=self.temporal.name)
        self.media.enable()
        self.addCleanup(self.media.disable)
        self.addCleanup(self.temporal.cleanup)
        self.almacen_receptor, _ = AlmacenFisico.objects.get_or_create(
            empresa="GDS", nombre="Almacén Principal", defaults={"activo": True},
        )
        if not self.almacen_receptor.activo:
            self.almacen_receptor.activo = True
            self.almacen_receptor.save(update_fields=["activo", "actualizado_en"])
        self.otro_almacen = AlmacenFisico.objects.create(
            empresa="GDS", nombre="Almacén ajeno",
        )
        self.almacenista = get_user_model().objects.create_user(
            "almacen-llegada", password="test",
        )
        perfil = PerfilUsuarioSistema.objects.create(usuario=self.almacenista, activo=True)
        modulo, _ = ModuloSistema.objects.get_or_create(
            clave="ALMACEN", defaults={"nombre": "Almacén"},
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=modulo,
            puede_ver=True, puede_preparar_material=True,
        )

    def crear_pedido_esperado(self):
        orden = self.preparar_orden_pagada()
        partida = orden.partidas.get()
        partida.destino_snapshot = [{
            "almacen_id": self.almacen_receptor.pk,
            "cantidad": "1.00", "tipo": "ALMACEN",
        }]
        partida.save(update_fields=["destino_snapshot"])
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras,
            pago_reconocido=True, pedido_confirmado=True,
        )
        envio = EnvioOrdenCompra.objects.create(
            orden=orden, estado=EnvioOrdenCompra.Estado.ENVIADO,
            registrado_por=self.compras, guia="GUIA-ESPERADA",
        )
        envio.partidas.create(partida_orden=partida, cantidad_enviada=Decimal("1"))
        return orden, envio

    def datos(self, orden, almacen_id=None, clasificacion="REABASTECIMIENTO"):
        return {
            "orden_compra_esperada": str(orden.pk),
            "clasificacion": clasificacion,
            "ubicacion_resguardo": "",
            "trabajador_destinatario": "",
            "descripcion_contenido": "Material identificado físicamente",
            "observaciones": "Paquete llegó; pendiente de conciliación",
            "evidencia_caja": foto("caja.jpg"),
            "evidencia_etiqueta": foto("etiqueta.jpg"),
            "evidencia_contenido": foto("contenido.jpg"),
        }

    def test_registrar_llegada_desde_bandeja_precarga_reabastecimiento(self):
        orden, _ = self.crear_pedido_esperado()
        self.client.force_login(self.almacenista)
        listado = self.client.get(reverse("almacen:paqueteria"))
        self.assertEqual(listado.status_code, 200)
        self.assertContains(listado, f"orden_compra={orden.pk}")
        respuesta = self.client.get(
            reverse("almacen:paqueteria_registrar"),
            {"orden_compra": orden.pk, "embed": "1"},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, orden.folio)
        self.assertEqual(respuesta.context["form"]["clasificacion"].value(), "REABASTECIMIENTO")
        self.assertEqual(respuesta.context["almacen_receptor_fijo"].pk, self.almacen_receptor.pk)
        self.assertNotIn("almacen_receptor", respuesta.context["form"].fields)
        self.assertNotContains(respuesta, 'id="id_almacen_receptor"')

    def test_paquete_vinculado_desde_llegada_avisa_a_compras_sin_inventario(self):
        orden, envio = self.crear_pedido_esperado()
        self.client.force_login(self.almacenista)
        respuesta = self.client.post(reverse("almacen:paqueteria_registrar"), self.datos(orden))
        self.assertEqual(respuesta.status_code, 302)
        paquete = PaqueteAlmacen.objects.get(orden_compra_esperada=orden)
        self.assertEqual(paquete.clasificacion, "REABASTECIMIENTO")
        self.assertFalse(RecepcionCompra.objects.filter(paquete=paquete).exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        aviso = NotificacionSistema.objects.get(
            referencia_modelo=clave_evento_flujo("PAQUETE_ESPERADO_RECIBIDO_ALMACEN"),
            referencia_id=paquete.pk,
        )
        self.assertEqual(aviso.modulo_destino, NotificacionSistema.ModuloDestino.COMPRAS)
        self.assertIn(orden.folio, aviso.mensaje)
        detalle = self.client.get(reverse("almacen:paqueteria_detalle", args=[paquete.pk]))
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, orden.folio)
        self.assertEqual(detalle.context["envio_compra_seleccionado"].pk, envio.pk)

    def test_no_permite_recibir_pedido_esperado_como_compra_trabajador(self):
        orden, _ = self.crear_pedido_esperado()
        self.client.force_login(self.almacenista)
        respuesta = self.client.post(
            reverse("almacen:paqueteria_registrar"),
            self.datos(orden, clasificacion="TRABAJADOR"),
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "no se registra como compra para trabajador")
        self.assertFalse(PaqueteAlmacen.objects.exists())

    def test_destino_stock_ajeno_y_post_manipulado_no_alteran_receptor(self):
        orden, _ = self.crear_pedido_esperado()
        partida = orden.partidas.get()
        partida.destino_snapshot = [{
            "tipo": "STOCK", "almacen_id": self.otro_almacen.pk,
            "cantidad": "1.00", "detalle_requisicion_id": None,
        }]
        partida.save(update_fields=["destino_snapshot"])
        self.client.force_login(self.almacenista)
        datos = self.datos(orden, almacen_id=self.otro_almacen.pk)
        datos["almacen_receptor"] = str(self.otro_almacen.pk)  # POST falsificado
        respuesta = self.client.post(reverse("almacen:paqueteria_registrar"), datos)
        self.assertEqual(respuesta.status_code, 302)
        paquete = PaqueteAlmacen.objects.get(orden_compra_esperada=orden)
        self.assertEqual(paquete.almacen_receptor_id, self.almacen_receptor.pk)
        self.assertEqual(paquete.clasificacion, PaqueteAlmacen.Clasificacion.REABASTECIMIENTO)
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_destino_servicio_llega_a_gds_sin_crear_existencias(self):
        orden, _ = self.crear_pedido_esperado()
        partida = orden.partidas.get()
        partida.destino_snapshot = [{
            "tipo": "SERVICIO", "almacen_id": None,
            "detalle_requisicion_id": 1, "cantidad": "1.00",
        }]
        partida.save(update_fields=["destino_snapshot"])
        self.client.force_login(self.almacenista)
        precarga = self.client.get(
            reverse("almacen:paqueteria_registrar"), {"orden_compra": orden.pk},
        )
        self.assertEqual(precarga.status_code, 200)
        self.assertEqual(precarga.context["form"]["clasificacion"].value(), "SERVICIO")
        # Aunque el navegador mande 'REABASTECIMIENTO', el servidor clasifica
        # el paquete según el snapshot real, sin tocar la orden.
        respuesta = self.client.post(reverse("almacen:paqueteria_registrar"), self.datos(orden))
        self.assertEqual(respuesta.status_code, 302)
        paquete = PaqueteAlmacen.objects.get(orden_compra_esperada=orden)
        self.assertEqual(paquete.clasificacion, PaqueteAlmacen.Clasificacion.SERVICIO)
        self.assertEqual(paquete.almacen_receptor_id, self.almacen_receptor.pk)
        self.assertEqual(paquete.estado, PaqueteAlmacen.Estado.RECIBIDO)
        self.assertEqual(paquete.evidencias.count(), 3)
        self.assertFalse(RecepcionCompra.objects.filter(paquete=paquete).exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        partida.refresh_from_db()
        self.assertEqual(partida.destino_snapshot[0]["tipo"], "SERVICIO")
        self.assertIsNone(partida.destino_snapshot[0]["almacen_id"])
        with self.assertRaisesRegex(ErrorPaqueteria, "Vincula"):
            ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.almacenista)
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_no_admite_asociacion_a_orden_sin_pedido_confirmado(self):
        orden = self.crear_orden()
        partida = orden.partidas.get()
        partida.destino_snapshot = [{"almacen_id": self.almacen_receptor.pk}]
        partida.save(update_fields=["destino_snapshot"])
        self.client.force_login(self.almacenista)
        respuesta = self.client.post(
            reverse("almacen:paqueteria_registrar"), self.datos(orden),
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Seleccione una opción válida")
        self.assertFalse(PaqueteAlmacen.objects.exists())
