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

    def test_paq_rc1_contexto_solo_lectura_y_post_sin_selectores(self):
        from apps.almacen.models import UbicacionAlmacen
        orden, _ = self.crear_pedido_esperado()
        ubicacion = UbicacionAlmacen.objects.create(
            almacen=self.almacen_receptor, nombre='Rack PAQ RC1',
        )
        producto = orden.partidas.get().producto
        producto.ubicacion_predeterminada = ubicacion
        producto.save(update_fields=['ubicacion_predeterminada'])
        self.client.force_login(self.almacenista)
        url = reverse('almacen:paqueteria_registrar') + f'?orden_compra={orden.pk}&embed=1'
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Rack PAQ RC1')
        for campo in ('orden_compra_esperada', 'clasificacion', 'ubicacion_resguardo', 'trabajador_destinatario', 'descripcion_contenido'):
            self.assertNotContains(respuesta, f'name="{campo}"')
        self.assertContains(respuesta, 'data-paq-camera aria-label', count=3)
        datos = self.datos(orden)
        for campo in ('orden_compra_esperada', 'clasificacion', 'ubicacion_resguardo', 'trabajador_destinatario', 'descripcion_contenido'):
            datos.pop(campo)
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 302)
        paquete = PaqueteAlmacen.objects.get(orden_compra_esperada=orden)
        self.assertEqual(paquete.clasificacion, 'REABASTECIMIENTO')
        self.assertIsNone(paquete.trabajador_destinatario_id)
        self.assertIsNone(paquete.ubicacion_resguardo_id)
        self.assertEqual(paquete.evidencias.count(), 3)
        for evidencia in paquete.evidencias.all():
            self.assertTrue(evidencia.archivo.name.endswith('.png'))
            with evidencia.archivo.open('rb') as archivo:
                self.assertEqual(archivo.read(8), b'\x89PNG\r\n\x1a\n')
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        self.assertFalse(RecepcionCompra.objects.filter(paquete=paquete).exists())

    def test_paq_rc1_no_permite_cambiar_orden_contextual(self):
        orden, _ = self.crear_pedido_esperado()
        self.client.force_login(self.almacenista)
        url = reverse('almacen:paqueteria_registrar') + f'?orden_compra={orden.pk}'
        datos = self.datos(orden)
        datos['orden_compra_esperada'] = str(orden.pk + 999)
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'La orden enviada no coincide')
        self.assertFalse(PaqueteAlmacen.objects.exists())

    def test_paq_rc1_destino_automatico_en_contenido_stock(self):
        from apps.almacen.forms_paqueteria import ContenidoReabastecimientoForm
        from apps.almacen.models import UbicacionAlmacen
        orden, _ = self.crear_pedido_esperado()
        producto = orden.partidas.get().producto
        habitual = UbicacionAlmacen.objects.create(almacen=self.almacen_receptor, nombre='Habitual RC1')
        alternativa = UbicacionAlmacen.objects.create(almacen=self.almacen_receptor, nombre='Alternativa RC1')
        producto.ubicacion_predeterminada = habitual
        producto.save(update_fields=['ubicacion_predeterminada'])
        paquete = PaqueteAlmacen.objects.create(
            clasificacion='REABASTECIMIENTO', almacen_receptor=self.almacen_receptor,
            recibido_por=self.almacenista, orden_compra_esperada=orden,
        )
        form = ContenidoReabastecimientoForm({'producto': producto.pk, 'cantidad': '1', 'ubicacion_destino': alternativa.pk}, paquete=paquete)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['ubicacion_destino'].pk, habitual.pk)
        form = ContenidoReabastecimientoForm({'producto': producto.pk, 'cantidad': '1'}, paquete=paquete)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['ubicacion_destino'].pk, habitual.pk)

    def test_paq_rc1_servicio_cotizador_y_continuidad_recepcion(self):
        from apps.compras.test_incremento5c2 import ComprasIncrementoCincoC2Tests
        from apps.recursos_humanos.models import Area, Puesto, Trabajador
        from apps.compras.services.recepciones import registrar_recepcion_compra
        requisicion, detalle, _, _ = ComprasIncrementoCincoC2Tests._configurar_origen_servicio(self)
        # El cotizador es una identidad distinta del comprador y del almacenista.
        cotizador = get_user_model().objects.create_user('cotizador-paq-rc1', password='test')
        requisicion.expediente.cotizador_responsable = cotizador
        requisicion.expediente.save(update_fields=['cotizador_responsable'])
        trabajador = Trabajador.objects.create(
            nombre='Ana', apellido_paterno='Cotizadora', sexo='FEMENINO',
            curp='COAA900101MVZTRN01', rfc='COAA900101AA1',
            area=Area.objects.create(nombre='Ventas RC1'),
            puesto=Puesto.objects.create(nombre='Cotizadora RC1'),
            salario_real_diario=Decimal('500'), usuario=cotizador,
        )
        orden, envio = self.crear_pedido_esperado()
        partida = orden.partidas.get()
        partida.destino_snapshot = [{'tipo': 'SERVICIO', 'detalle_requisicion_id': detalle.pk,
                                     'almacen_id': None, 'cantidad': str(partida.cantidad)}]
        partida.save(update_fields=['destino_snapshot'])
        self.client.force_login(self.almacenista)
        url = reverse('almacen:paqueteria_registrar') + f'?orden_compra={orden.pk}'
        respuesta = self.client.get(url)
        self.assertContains(respuesta, trabajador.nombre_completo)
        self.assertNotContains(respuesta, 'name="trabajador_destinatario"')
        datos = self.datos(orden)
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 302)
        paquete = PaqueteAlmacen.objects.get(orden_compra_esperada=orden)
        self.assertEqual(paquete.clasificacion, 'SERVICIO')
        self.assertEqual(paquete.trabajador_destinatario_id, trabajador.pk)
        detalle_paquete = self.client.get(reverse('almacen:paqueteria_detalle', args=[paquete.pk]))
        self.assertContains(detalle_paquete, 'Recepción y vinculación con Compras')
        recepcion = registrar_recepcion_compra(
            envio_id=envio.pk, paquete_id=paquete.pk, partidas={envio.partidas.get().pk: ('1','1','0')}, usuario=self.almacenista,
        )
        self.assertEqual(recepcion.paquete_id, paquete.pk)
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def _paquete_rc2a(self, orden):
        return PaqueteAlmacen.objects.create(
            orden_compra_esperada=orden, clasificacion='REABASTECIMIENTO',
            almacen_receptor=self.almacen_receptor, recibido_por=self.almacenista,
            estado=PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO,
        )

    def test_paq_rc2a_sin_envio_aplicable_no_bloquea_llegada_ni_ofrece_selector_vacio(self):
        orden, envio = self.crear_pedido_esperado()
        envio.estado = EnvioOrdenCompra.Estado.PREPARACION
        envio.save(update_fields=['estado'])
        self.client.force_login(self.almacenista)
        respuesta = self.client.post(reverse('almacen:paqueteria_registrar') + f'?orden_compra={orden.pk}', self.datos(orden))
        self.assertEqual(respuesta.status_code, 302)
        paquete = PaqueteAlmacen.objects.get(orden_compra_esperada=orden)
        detalle = self.client.get(reverse('almacen:paqueteria_detalle', args=[paquete.pk]))
        self.assertContains(detalle, 'No hay un envío aplicable con saldo pendiente')
        self.assertNotContains(detalle, 'name="envio_compra"')
        self.assertFalse(RecepcionCompra.objects.filter(paquete=paquete).exists())
        aviso = NotificacionSistema.objects.get(referencia_modelo=clave_evento_flujo('PAQUETE_ESPERADO_RECIBIDO_ALMACEN'), referencia_id=paquete.pk)
        self.assertIn('Compras debe revisar', aviso.mensaje)
        envio.estado = EnvioOrdenCompra.Estado.ENVIADO
        envio.save(update_fields=['estado'])
        detalle = self.client.get(reverse('almacen:paqueteria_detalle', args=[paquete.pk]))
        self.assertEqual(detalle.context['envio_compra_seleccionado'].pk, envio.pk)
        self.assertTrue(detalle.context['envio_unico'])

    def test_paq_rc2a_saldo_fisico_parcial_y_envio_agotado(self):
        from apps.compras.services.recepciones import registrar_recepcion_compra, envios_aplicables
        orden, envio = self.crear_pedido_esperado()
        partida = envio.partidas.get()
        registrar_recepcion_compra(envio_id=envio.pk, paquete_id=self._paquete_rc2a(orden).pk,
                                  usuario=self.almacenista, partidas={partida.pk: ('0.50','0.50','0')})
        aplicable = envios_aplicables(orden.pk).get()
        self.assertEqual(aplicable.partidas_pendientes[0].pendiente, Decimal('0.50'))
        registrar_recepcion_compra(envio_id=envio.pk, paquete_id=self._paquete_rc2a(orden).pk,
                                  usuario=self.almacenista, partidas={partida.pk: ('0.50','0.50','0')})
        self.assertFalse(envios_aplicables(orden.pk).exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_paq_rc2a_rechazo_total_permanece_visible_sin_stock(self):
        from apps.compras.services.recepciones import registrar_recepcion_compra, envios_aplicables
        orden, envio = self.crear_pedido_esperado()
        partida = envio.partidas.get()
        paquete = self._paquete_rc2a(orden)
        registrar_recepcion_compra(envio_id=envio.pk, paquete_id=paquete.pk,
                                  usuario=self.almacenista, partidas={partida.pk: ('1','0','1')})
        self.client.force_login(self.almacenista)
        listado = self.client.get(reverse('almacen:paqueteria'))
        aviso = next(a for a in listado.context['proximas_entregas'] if a['orden'].pk == orden.pk)
        # La orden de la fixture puede tener más piezas que el envío de 1.
        self.assertEqual(aviso['incidencias'][0]['rechazada'], Decimal('1'))
        self.assertContains(listado, 'Rechazadas acumuladas')
        detalle = self.client.get(reverse('almacen:paqueteria_detalle', args=[paquete.pk]))
        self.assertContains(detalle, 'Material rechazado; pendiente de resolución con Compras')
        self.assertFalse(envios_aplicables(orden.pk).exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_paq_rc2a_recepcion_inconsistente_y_envio_no_despachado_rechazados(self):
        from django.core.exceptions import ValidationError
        from apps.compras.services.recepciones import registrar_recepcion_compra
        orden, envio = self.crear_pedido_esperado()
        partida = envio.partidas.get()
        paquete = self._paquete_rc2a(orden)
        for cantidades in [('1','0.50','0.25'), ('1','1','1'), ('-1','0','0'), ('NaN','0','0'), ('1e40','0','0')]:
            with self.subTest(cantidades=cantidades), self.assertRaises(ValidationError):
                registrar_recepcion_compra(envio_id=envio.pk, paquete_id=paquete.pk,
                                          usuario=self.almacenista, partidas={partida.pk: cantidades})
        envio.estado = EnvioOrdenCompra.Estado.PREPARACION
        envio.save(update_fields=['estado'])
        with self.assertRaises(ValidationError):
            registrar_recepcion_compra(envio_id=envio.pk, paquete_id=paquete.pk,
                                      usuario=self.almacenista, partidas={partida.pk: ('1','1','0')})
        self.assertFalse(RecepcionCompra.objects.filter(paquete=paquete).exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_paq_rc2a_post_no_ignora_cantidades_negativas_o_sin_recepcion(self):
        orden, envio = self.crear_pedido_esperado()
        partida = envio.partidas.get()
        paquete = self._paquete_rc2a(orden)
        self.client.force_login(self.almacenista)
        url = reverse('almacen:paqueteria_vincular_compra', args=[paquete.pk])
        for recibida, aceptada, rechazada in [('-1','0','0'), ('0','1','0'), ('NaN','0','0')]:
            self.client.post(url, {'envio_id': envio.pk, f'recibida_{partida.pk}': recibida,
                                   f'aceptada_{partida.pk}': aceptada, f'rechazada_{partida.pk}': rechazada})
            self.assertFalse(RecepcionCompra.objects.filter(paquete=paquete).exists())

    def _escenario_rc2b(self, *, ubicacion=True):
        from apps.almacen.models import UbicacionAlmacen
        from apps.compras.models import DestinoSolicitudCompra
        self.solicitud.almacen_solicitante = self.almacen_receptor
        self.solicitud.save(update_fields=['almacen_solicitante'])
        orden, envio = self.crear_pedido_esperado()
        partida = orden.partidas.get()
        DestinoSolicitudCompra.objects.create(partida=partida.partida_solicitud,
            tipo='STOCK', almacen_destino=self.almacen_receptor, cantidad_asignada=partida.cantidad)
        partida.destino_snapshot = [{'tipo':'STOCK', 'almacen_id':self.almacen_receptor.pk,
            'detalle_requisicion_id':None, 'cantidad':str(partida.cantidad)}]
        partida.save(update_fields=['destino_snapshot'])
        if ubicacion:
            habitual = UbicacionAlmacen.objects.create(almacen=self.almacen_receptor, nombre='Recepción RC2B')
            producto = partida.producto
            producto.ubicacion_predeterminada = habitual
            producto.save(update_fields=['ubicacion_predeterminada'])
        paquete = self._paquete_rc2a(orden)
        self.client.force_login(self.almacenista)
        return paquete, envio, envio.partidas.get()

    def test_rc2b_stock_guiado_y_confirmacion_separada(self):
        from apps.compras.models import AsignacionDestinoContenidoCompra
        paquete, envio, p = self._escenario_rc2b()
        detalle = reverse('almacen:paqueteria_detalle', args=[paquete.pk])
        respuesta = self.client.get(detalle)
        self.assertContains(respuesta, 'Confirmar verificación')
        self.assertNotContains(respuesta, 'Guardar identificación')
        self.assertNotContains(respuesta, 'name="producto"')
        self.assertNotContains(respuesta, 'name="aceptada_')
        self.assertNotContains(respuesta, 'Confirmar ingreso a inventario')
        url = reverse('almacen:paqueteria_verificar_guiada', args=[paquete.pk])
        datos = {'accion':'verificar', 'envio_id':envio.pk, f'recibida_{p.pk}':'1', f'rechazada_{p.pk}':'0'}
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(paquete.contenidos_reabastecimiento.count(), 1)
        self.assertEqual(AsignacionDestinoContenidoCompra.objects.get().cantidad_asignada, Decimal('1'))
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        self.assertTrue(self.client.get(detalle).context['lista_ingreso'])
        self.client.post(url, datos)
        self.assertEqual(RecepcionCompra.objects.filter(paquete=paquete).count(), 1)
        self.assertEqual(paquete.contenidos_reabastecimiento.count(), 1)
        permiso = PermisoUsuarioModulo.objects.get(perfil__usuario=self.almacenista, modulo__clave='ALMACEN')
        permiso.puede_ajustar_inventario = True
        permiso.save(update_fields=['puede_ajustar_inventario'])
        self.assertContains(self.client.get(detalle), 'Confirmar ingreso a inventario')
        ingreso = reverse('almacen:paqueteria_ingresar_inventario', args=[paquete.pk])
        self.client.post(ingreso)
        self.assertEqual(ExistenciaAlmacen.objects.get().cantidad_total, Decimal('1'))
        self.client.post(ingreso)
        self.assertEqual(ExistenciaAlmacen.objects.get().cantidad_total, Decimal('1'))

    def test_rc2b_recepcion_completa_desde_datos_html_en_espanol(self):
        from html.parser import HTMLParser
        from django.utils import translation

        class Campos(HTMLParser):
            def __init__(self):
                super().__init__()
                self.pendientes = []
                self.inputs = {}
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if 'data-paq-fila' in attrs:
                    self.pendientes.append(attrs['data-pendiente'])
                if tag == 'input' and attrs.get('name'):
                    self.inputs[attrs['name']] = attrs

        paquete, envio, partida = self._escenario_rc2b()
        with translation.override('es-mx'):
            respuesta = self.client.get(reverse('almacen:paqueteria_detalle', args=[paquete.pk]))
            self.assertContains(respuesta, 'Todo llegó correctamente')
            parser = Campos()
            parser.feed(respuesta.content.decode(respuesta.charset))
            esperada = format(partida.cantidad_enviada, '.2f')
            self.assertEqual(parser.pendientes, [esperada])
            recibida = parser.inputs[f'recibida_{partida.pk}']
            self.assertEqual(recibida['max'], esperada)
            # Equivale al valor que asigna el botón de recepción completa.
            datos = {'accion': 'verificar', 'envio_id': envio.pk,
                     f'recibida_{partida.pk}': parser.pendientes[0],
                     f'rechazada_{partida.pk}': '0'}
            url = reverse('almacen:paqueteria_verificar_guiada', args=[paquete.pk])
            self.assertEqual(self.client.post(url, datos).status_code, 302)
            fisica = RecepcionCompra.objects.get(paquete=paquete).partidas.get()
            self.assertEqual(fisica.cantidad_aceptada, partida.cantidad_enviada)
            self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_rc2b_recepcion_parcial_y_rechazo_se_calculan_en_servidor(self):
        paquete, envio, p = self._escenario_rc2b()
        url = reverse('almacen:paqueteria_verificar_guiada', args=[paquete.pk])
        datos = {'accion':'verificar', 'envio_id':envio.pk, f'recibida_{p.pk}':'0.75',
            f'rechazada_{p.pk}':'0.25', f'aceptada_{p.pk}':'99', 'observaciones':'Daño en material'}
        self.client.post(url, datos)
        recepcion = RecepcionCompra.objects.get(paquete=paquete).partidas.get()
        self.assertEqual(recepcion.cantidad_aceptada, Decimal('0.50'))
        self.assertEqual(paquete.contenidos_reabastecimiento.get().cantidad, Decimal('0.50'))
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_rc2b_sin_ubicacion_conserva_recepcion_y_reintenta(self):
        from apps.almacen.models import UbicacionAlmacen
        paquete, envio, p = self._escenario_rc2b(ubicacion=False)
        url = reverse('almacen:paqueteria_verificar_guiada', args=[paquete.pk])
        self.client.post(url, {'accion':'verificar', 'envio_id':envio.pk, f'recibida_{p.pk}':'1', f'rechazada_{p.pk}':'0'})
        self.assertTrue(RecepcionCompra.objects.filter(paquete=paquete).exists())
        self.assertFalse(paquete.contenidos_reabastecimiento.exists())
        detalle = reverse('almacen:paqueteria_detalle', args=[paquete.pk])
        self.assertContains(self.client.get(detalle), 'falta una ubicación operativa inequívoca')
        producto = p.partida_orden.producto
        producto.ubicacion_predeterminada = UbicacionAlmacen.objects.create(almacen=self.almacen_receptor, nombre='Ubicación resuelta')
        producto.save(update_fields=['ubicacion_predeterminada'])
        self.client.post(url, {'accion':'preparar'})
        self.assertTrue(self.client.get(detalle).context['lista_ingreso'])
        self.assertEqual(RecepcionCompra.objects.filter(paquete=paquete).count(), 1)
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_rc2b_rechazo_sin_motivo_y_partida_ajena_no_registran(self):
        paquete, envio, p = self._escenario_rc2b()
        url = reverse('almacen:paqueteria_verificar_guiada', args=[paquete.pk])
        for datos in [{f'recibida_{p.pk}':'1', f'rechazada_{p.pk}':'1'},
                      {f'recibida_{p.pk+999999}':'1', f'rechazada_{p.pk+999999}':'0'}]:
            self.client.post(url, dict(datos, accion='verificar', envio_id=envio.pk))
            self.assertFalse(RecepcionCompra.objects.filter(paquete=paquete).exists())
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.post(url, {'accion':'preparar'}).status_code, 403)

    def test_rc2b_fallo_en_destino_revierte_preparacion_no_recepcion(self):
        from unittest.mock import patch
        from django.core.exceptions import ValidationError
        from apps.compras.models import ConciliacionContenidoCompra, AsignacionDestinoContenidoCompra
        paquete, envio, p = self._escenario_rc2b()
        url = reverse('almacen:paqueteria_verificar_guiada', args=[paquete.pk])
        with patch('apps.almacen.services.recepcion_guiada.asignar_contenido_a_destino', side_effect=ValidationError('Destino bloqueado')):
            self.client.post(url, {'accion':'verificar', 'envio_id':envio.pk, f'recibida_{p.pk}':'1', f'rechazada_{p.pk}':'0'})
        self.assertTrue(RecepcionCompra.objects.filter(paquete=paquete).exists())
        self.assertFalse(paquete.contenidos_reabastecimiento.exists())
        self.assertFalse(ConciliacionContenidoCompra.objects.exists())
        self.assertFalse(AsignacionDestinoContenidoCompra.objects.exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        self.client.post(url, {'accion':'preparar'})
        self.assertEqual(paquete.contenidos_reabastecimiento.count(), 1)

    def test_rc2b_rechazo_total_no_habilita_ingreso(self):
        paquete, envio, p = self._escenario_rc2b()
        url = reverse('almacen:paqueteria_verificar_guiada', args=[paquete.pk])
        self.client.post(url, {'accion':'verificar', 'envio_id':envio.pk, f'recibida_{p.pk}':'1', f'rechazada_{p.pk}':'1', 'observaciones':'Material dañado'})
        detalle = self.client.get(reverse('almacen:paqueteria_detalle', args=[paquete.pk]))
        self.assertContains(detalle, 'Material rechazado; pendiente de resolución con Compras')
        self.assertFalse(detalle.context['lista_ingreso'])
        self.assertFalse(paquete.contenidos_reabastecimiento.exists())
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_rc2b1_continuar_llegada_sin_ocultar_entregas_parciales(self):
        from apps.compras.services.recepciones import registrar_recepcion_compra
        orden, envio = self.crear_pedido_esperado()
        paquete = self._paquete_rc2a(orden)
        self.client.force_login(self.almacenista)
        url = reverse('almacen:paqueteria')
        listado = self.client.get(url)
        aviso = next(a for a in listado.context['proximas_entregas'] if a['orden'].pk == orden.pk)
        self.assertEqual(aviso['paquete_activo'].pk, paquete.pk)
        self.assertContains(listado, 'Continuar recepción')
        self.assertNotContains(listado, f'orden_compra={orden.pk}&amp;embed=1')
        partida = envio.partidas.get()
        registrar_recepcion_compra(envio_id=envio.pk, paquete_id=paquete.pk,
                                  usuario=self.almacenista, partidas={partida.pk: ('0.50','0.50','0')})
        listado = self.client.get(url)
        aviso = next(a for a in listado.context['proximas_entregas'] if a['orden'].pk == orden.pk)
        self.assertIsNone(aviso['paquete_activo'])
        self.assertContains(listado, f'orden_compra={orden.pk}&amp;embed=1')
