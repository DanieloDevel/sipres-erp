"""Aviso preventivo al Almacén sin fabricar recepciones ni existencias."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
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

from .models import PagoExternoCompra, ConfirmacionProveedorCompra
from .services.adquisiciones import (
    AVISO_PEDIDO_ESPERADO_ALMACEN, confirmar_proveedor, registrar_pago_externo,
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
