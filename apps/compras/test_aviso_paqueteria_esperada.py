"""Aviso preventivo al Almacén sin fabricar recepciones ni existencias."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import PaqueteAlmacen, MovimientoInventarioAlmacen
from apps.almacen.services.acceso_submodulos import (
    usuario_es_consulta_transversal_almacen,
    usuario_tiene_funcion_operativa_almacen,
)
from apps.sistema.models import ModuloSistema, NotificacionSistema, PerfilUsuarioSistema, PermisoUsuarioModulo
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from apps.sistema.views import obtener_notificaciones_visibles_usuario

from .models import PagoExternoCompra, ConfirmacionProveedorCompra, EnvioOrdenCompra, OrdenCompra
from .services.adquisiciones import (
    AVISO_PEDIDO_ESPERADO_ALMACEN, confirmar_proveedor, confirmar_compra_y_despacho, registrar_pago_externo,
    solicitar_pago,
)
from .test_incremento4 import ComprasIncrementoCuatroTests


class AvisoPaqueteriaEsperadaTests(ComprasIncrementoCuatroTests):
    """Reutiliza el montaje de OC reales con autorización económica."""

    def preparar_orden_pagada(self):
        orden = self.crear_orden()
        solicitud, _ = solicitar_pago(
            orden_id=orden.pk, usuario=self.compras, importe=Decimal("100"),
            beneficiario="Proveedor prueba", clave_idempotencia=uuid.uuid4(),
        )
        permiso = self.direccion.perfil_sistema.permisos_modulo_usuario.get(modulo__clave="DIRECCION")
        permiso.puede_registrar_pago = True
        permiso.save(update_fields=["puede_registrar_pago"])
        registrar_pago_externo(
            solicitud_id=solicitud.pk, usuario=self.direccion,
            estado=PagoExternoCompra.Estado.REPORTADO, importe=Decimal("100"),
            fecha_pago=timezone.now(), referencia="TEST-ALMACEN",
            comprobante=SimpleUploadedFile("comprobante.pdf", b"%PDF-1.4\n%%EOF"),
            clave_idempotencia=uuid.uuid4(),
        )
        return orden

    def aviso_para(self, orden):
        return NotificacionSistema.objects.filter(
            referencia_modelo=clave_evento_flujo(AVISO_PEDIDO_ESPERADO_ALMACEN),
            referencia_id=orden.pk,
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        )

    def test_confirmacion_despacho_unificados_habilitan_paqueteria(self):
        from .services.recepciones import envios_aplicables
        orden = self.preparar_orden_pagada()
        partida = orden.partidas.get()
        antes = MovimientoInventarioAlmacen.objects.count()
        self.client.force_login(self.compras)
        url = reverse('compras:orden_detalle', args=[orden.pk])
        self.assertContains(self.client.get(url), 'Confirmar pago, pedido y envío')
        datos = {'accion': 'confirmar_despacho', 'numero_pedido': 'DEMO-UNIFICADO',
                 f'enviada_{partida.pk}': str(partida.cantidad), f'saldo_{partida.pk}': str(partida.cantidad)}
        respuesta = self.client.post(reverse('compras:confirmar_proveedor', args=[orden.pk]), datos)
        self.assertEqual(respuesta.status_code, 302)
        orden.refresh_from_db()
        self.assertEqual(orden.estado, OrdenCompra.Estado.EN_SEGUIMIENTO)
        self.assertTrue(orden.confirmacion_proveedor.pago_reconocido)
        self.assertTrue(orden.confirmacion_proveedor.pedido_confirmado)
        envio = envios_aplicables(orden.pk).get()
        self.assertEqual(envio.partidas.get().cantidad_enviada, partida.cantidad)
        self.assertEqual(envio.partidas.get().cantidad_entrega_reportada, 0)
        self.assertEqual(self.aviso_para(orden).count(), 1)
        self.assertIn('Envíos reportados: 1', self.aviso_para(orden).get().mensaje)
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), antes)
        self.assertFalse(PaqueteAlmacen.objects.filter(orden_compra_esperada=orden).exists())
        self.client.post(reverse('compras:confirmar_proveedor', args=[orden.pk]), datos)
        self.assertEqual(EnvioOrdenCompra.objects.filter(orden=orden).count(), 1)

    def test_despacho_desde_valores_renderizados_en_espanol(self):
        from html.parser import HTMLParser
        from django.utils import translation

        class Campos(HTMLParser):
            def __init__(self):
                super().__init__()
                self.inputs = {}
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'input' and attrs.get('name'):
                    self.inputs[attrs['name']] = attrs

        orden = self.preparar_orden_pagada()
        partida = orden.partidas.get()
        confirmar_proveedor(orden_id=orden.pk, usuario=self.compras,
                            pago_reconocido=True, pedido_confirmado=True)
        self.client.force_login(self.compras)
        with translation.override('es-mx'):
            respuesta = self.client.get(reverse('compras:orden_detalle', args=[orden.pk]))
            self.assertContains(respuesta, 'Confirmar despacho')
            parser = Campos()
            parser.feed(respuesta.content.decode(respuesta.charset))
            esperada = format(partida.cantidad, '.2f')
            saldo = parser.inputs[f'saldo_{partida.pk}']['value']
            enviada = parser.inputs[f'enviada_{partida.pk}']
            self.assertEqual(saldo, esperada)
            self.assertEqual(enviada['value'], esperada)
            self.assertEqual(enviada['max'], esperada)
            datos = {'accion': 'confirmar_despacho', f'saldo_{partida.pk}': saldo,
                     f'enviada_{partida.pk}': enviada['value']}
            url = reverse('compras:confirmar_proveedor', args=[orden.pk])
            self.assertEqual(self.client.post(url, datos).status_code, 302)
            self.assertEqual(orden.envios.count(), 1)
            self.assertEqual(orden.envios.get().partidas.get().cantidad_enviada, partida.cantidad)
            self.client.post(url, datos)
            self.assertEqual(orden.envios.count(), 1)

    def test_confirmar_sin_despacho_no_inventa_envio(self):
        orden = self.preparar_orden_pagada()
        confirmacion, envio = confirmar_compra_y_despacho(orden_id=orden.pk,
            usuario=self.compras, despachado=False, numero_pedido='AUN-NO-ENVIADO')
        self.assertTrue(confirmacion.pedido_confirmado)
        self.assertIsNone(envio)
        self.assertFalse(orden.envios.exists())
        self.assertEqual(self.aviso_para(orden).count(), 1)

    def test_despacho_parcial_rechaza_repeticion_y_permite_saldo_nuevo(self):
        orden = self.preparar_orden_pagada()
        partida = orden.partidas.get()
        cantidad = partida.cantidad / Decimal('2')
        kwargs = dict(orden_id=orden.pk, usuario=self.compras, despachado=True)
        confirmar_compra_y_despacho(**kwargs, cantidades={partida.pk: cantidad}, saldos_vistos={partida.pk: partida.cantidad})
        with self.assertRaises(ValidationError):
            confirmar_compra_y_despacho(**kwargs, cantidades={partida.pk: cantidad}, saldos_vistos={partida.pk: partida.cantidad})
        self.assertEqual(orden.envios.count(), 1)
        confirmar_compra_y_despacho(**kwargs, cantidades={partida.pk: cantidad}, saldos_vistos={partida.pk: cantidad})
        self.assertEqual(orden.envios.count(), 2)

    def test_confirmacion_unificada_no_puede_inventar_pago(self):
        orden = self.crear_orden()
        with self.assertRaises(ValidationError):
            confirmar_compra_y_despacho(orden_id=orden.pk, usuario=self.compras, despachado=False)
        self.assertFalse(ConfirmacionProveedorCompra.objects.filter(orden=orden).exists())

    def test_confirmacion_unificada_rechaza_excedente_sin_confirmar_pedido(self):
        orden = self.preparar_orden_pagada()
        partida = orden.partidas.get()
        with self.assertRaises(ValidationError):
            confirmar_compra_y_despacho(orden_id=orden.pk, usuario=self.compras,
                despachado=True, cantidades={partida.pk: partida.cantidad + 1},
                saldos_vistos={partida.pk: partida.cantidad})
        self.assertFalse(ConfirmacionProveedorCompra.objects.filter(orden=orden).exists())
        self.assertFalse(orden.envios.exists())

    def test_confirmar_emite_un_solo_preaviso_con_fecha_y_cantidad(self):
        orden = self.preparar_orden_pagada()
        fecha = timezone.localdate() + timedelta(days=6)
        paquete_antes = PaqueteAlmacen.objects.count()
        inventario_antes = MovimientoInventarioAlmacen.objects.count()
        confirmar_proveedor(
            orden_id=orden.pk, usuario=self.compras, pago_reconocido=True,
            pedido_confirmado=True, numero_pedido="TRUPER-DEMO", entrega_estimada=fecha,
        )
        self.assertEqual(self.aviso_para(orden).count(), 1)
        aviso = self.aviso_para(orden).get()
        self.assertIn(orden.folio, aviso.titulo)
        self.assertIn(fecha.strftime('%d/%m/%Y'), aviso.mensaje)
        self.assertIn('TRUPER-DEMO', aviso.mensaje)
        self.assertIn('Próximas', aviso.tab_title)
        self.assertEqual(aviso.url_destino, reverse('almacen:paqueteria') + '?embed=1#proximas-entregas')
        confirmar_proveedor(orden_id=orden.pk, usuario=self.compras, pedido_confirmado=True)
        self.assertEqual(self.aviso_para(orden).count(), 1)
        self.assertEqual(PaqueteAlmacen.objects.count(), paquete_antes)
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), inventario_antes)

    def test_confirmacion_desde_formulario_fecha_iso_notifica_sin_error(self):
        orden = self.preparar_orden_pagada()
        fecha = timezone.localdate() + timedelta(days=8)
        self.client.force_login(self.compras)
        respuesta = self.client.post(
            reverse('compras:confirmar_proveedor', args=[orden.pk]),
            {'pago_reconocido': 'on', 'pedido_confirmado': 'on',
             'numero_pedido': 'PRUEBA-WEB', 'entrega_estimada': fecha.isoformat()},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(fecha.strftime('%d/%m/%Y'), self.aviso_para(orden).get().mensaje)

    def test_no_avisa_si_no_confirma_y_rollback_no_deja_alarma(self):
        orden = self.preparar_orden_pagada()
        confirmar_proveedor(orden_id=orden.pk, usuario=self.compras, pago_reconocido=True, pedido_confirmado=False)
        self.assertFalse(self.aviso_para(orden).exists())
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                confirmar_proveedor(orden_id=orden.pk, usuario=self.compras, pedido_confirmado=True)
                raise RuntimeError('Simular reversión de transacción')
        self.assertFalse(self.aviso_para(orden).exists())
        self.assertFalse(ConfirmacionProveedorCompra.objects.get(orden=orden).pedido_confirmado)

    def test_almacen_ve_aviso_y_pedido_sin_entrar_a_compras(self):
        orden = self.preparar_orden_pagada()
        confirmar_proveedor(orden_id=orden.pk, usuario=self.compras, pago_reconocido=True, pedido_confirmado=True)
        Usuario = get_user_model()
        almacenista = Usuario.objects.create_user('almacen-alerta', password='test')
        perfil = PerfilUsuarioSistema.objects.create(usuario=almacenista, activo=True)
        modulo, _ = ModuloSistema.objects.get_or_create(clave='ALMACEN', defaults={'nombre':'Almacén'})
        # El middleware de Almacén restringe Paquetería a personal operativo.
        # ALMACEN/ver sin funciones operativas es consulta transversal: 403.
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=modulo,
            puede_ver=True, puede_preparar_material=True,
        )
        self.assertTrue(usuario_tiene_funcion_operativa_almacen(almacenista))
        visibles = obtener_notificaciones_visibles_usuario(almacenista)
        self.assertIn(self.aviso_para(orden).get().pk, visibles.values_list('pk', flat=True))
        self.client.force_login(almacenista)
        respuesta = self.client.get(reverse('almacen:paqueteria'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Próximas entregas')
        self.assertContains(respuesta, orden.folio)
        self.assertContains(respuesta, 'Pedido confirmado')
        self.assertNotContains(respuesta, 'Paquete recibido de prueba')
        self.assertFalse(PaqueteAlmacen.objects.exists())

    def test_consulta_transversal_no_escala_privilegios_a_paqueteria(self):
        """Un lector ALMACEN/ver sin función operativa no abre Paquetería."""
        Usuario = get_user_model()
        lector = Usuario.objects.create_user('almacen-consulta', password='test')
        perfil = PerfilUsuarioSistema.objects.create(usuario=lector, activo=True)
        modulo, _ = ModuloSistema.objects.get_or_create(
            clave='ALMACEN', defaults={'nombre': 'Almacén'},
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=modulo, puede_ver=True,
        )
        self.assertTrue(usuario_es_consulta_transversal_almacen(lector))
        self.client.force_login(lector)
        self.assertEqual(
            self.client.get(reverse('almacen:paqueteria')).status_code,
            403,
        )

    def test_comando_sandbox_no_duplica_notificacion(self):
        orden = self.preparar_orden_pagada()
        # Representa una confirmación antigua, sin integración de prealerta.
        ConfirmacionProveedorCompra.objects.create(orden=orden, registrado_por=self.compras, pago_reconocido=True, pedido_confirmado=True)
        call_command('avisar_pedido_almacen', folio=orden.folio, dry_run=True)
        self.assertEqual(self.aviso_para(orden).count(), 0)
        call_command('avisar_pedido_almacen', folio=orden.folio)
        call_command('avisar_pedido_almacen', folio=orden.folio)
        self.assertEqual(self.aviso_para(orden).count(), 1)
