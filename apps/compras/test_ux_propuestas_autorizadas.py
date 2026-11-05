"""UX: bandeja de alcance autorizado y formulario simplificado, sin afectar expedientes previos."""

import json
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.almacen.models import AlmacenFisico, CategoriaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen
from apps.direccion.models import Empresa
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo

from .forms import CotizacionProveedorForm
from .models import (
    CotizacionProveedor, DecisionAlcancePartidaCompra, PartidaSolicitudCompra,
    Proveedor, SolicitudCompra, ValidacionAlcanceCompra,
)


class PropuestasAutorizadasUxTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Usuario = get_user_model()
        cls.compras = Usuario.objects.create_user('compras-ux', password='pruebas')
        cls.consulta = Usuario.objects.create_user('consulta-ux', password='pruebas')
        modulo, _ = ModuloSistema.objects.get_or_create(clave='COMPRAS', defaults={'nombre': 'Compras'})
        for usuario in (cls.compras, cls.consulta):
            PerfilUsuarioSistema.objects.create(usuario=usuario, activo=True)
        PermisoUsuarioModulo.objects.create(
            perfil=cls.compras.perfil_sistema, modulo=modulo,
            puede_ver=True, puede_crear=True, puede_editar=True,
        )
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre='Pieza UX', clave='PZA-UX')
        cls.categoria = CategoriaAlmacen.objects.create(nombre='Categoría UX')
        cls.producto = ProductoAlmacen.objects.create(
            codigo='PRD-UX-0001', nombre='Cinta aislante',
            unidad=cls.unidad, categoria=cls.categoria,
            imagen='almacen/productos/cinta-ux.png',
        )
        cls.almacen = AlmacenFisico.objects.create(empresa='GDS', nombre='Bodega UX')
        cls.proveedor = Proveedor.objects.create(
            nombre='Proveedor UX', creado_por=cls.compras, actualizado_por=cls.compras,
        )
        cls.empresa = Empresa.objects.create(
            nombre_comercial='GDS UX', razon_social='Empresa de prueba',
            domicilio_fiscal='Calle Independencia 123, Xalapa', activa=True,
        )

    def setUp(self):
        self.solicitud = SolicitudCompra.objects.create(
            origen='REABASTECIMIENTO', flujo_comercial_version='ALCANCE_V1',
            estado='REVISADA', almacen_solicitante=self.almacen,
            motivo='Cotizar 10 cintas', solicitada_por=self.compras,
        )
        self.partida = PartidaSolicitudCompra.objects.create(
            solicitud=self.solicitud, producto=self.producto, unidad=self.unidad,
            descripcion_snapshot='Cinta aislante', unidad_snapshot='PZA', orden=1,
            cantidad_solicitada=Decimal('10.00'), estado_revision='PROCEDE',
        )
        self.client.force_login(self.compras)

    def autorizar(self):
        validacion = ValidacionAlcanceCompra.objects.create(
            solicitud=self.solicitud, solicitada_por=self.compras,
            clave_idempotencia=uuid.uuid4(), version=1,
            estado='AUTORIZADA', justificacion_revision='Seis suficientes',
            decidida_por=self.compras,
        )
        DecisionAlcancePartidaCompra.objects.create(
            validacion=validacion, partida=self.partida,
            resolucion='AUTORIZAR_PARCIAL',
            cantidad_solicitada_snapshot=Decimal('10.00'),
            cantidad_autorizada=Decimal('6.00'),
            cantidad_excluida=Decimal('4.00'),
            tratamiento_exclusion='NO_ADQUIRIR_EN_ESTA_SOLICITUD',
            justificacion='Seis piezas por el momento',
            decidida_por=self.compras,
        )
        return validacion

    def test_bandeja_no_incluye_requisiciones_sin_autorizacion(self):
        respuesta = self.client.get(reverse('compras:propuestas_autorizadas'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, self.solicitud.folio)

    def test_bandeja_muestra_cantidad_autorizada_imagen_y_accesos(self):
        self.autorizar()
        respuesta = self.client.get(reverse('compras:propuestas_autorizadas'))
        self.assertContains(respuesta, self.solicitud.folio)
        # La localización de Django puede usar punto o coma decimal.
        # Verificamos el mismo valor autorizado sin acoplar el test al idioma.
        self.assertRegex(respuesta.content.decode('utf-8'), r'\b6[.,]00\s+PZA\b')
        self.assertContains(respuesta, 'Cinta aislante')
        self.assertContains(respuesta, reverse('compras:cotizacion_nueva', args=[self.solicitud.pk]))
        self.assertContains(respuesta, reverse('compras:comparativo', args=[self.solicitud.pk]))
        self.assertContains(respuesta, 'cinta-ux.png')

    def test_bandeja_exige_ver_y_no_ofrece_captura_si_no_hay_permiso_crear(self):
        self.autorizar()
        permiso = PermisoUsuarioModulo.objects.get(perfil=self.compras.perfil_sistema, modulo__clave='COMPRAS')
        permiso.puede_crear = False
        permiso.save(update_fields=['puede_crear'])
        respuesta = self.client.get(reverse('compras:propuestas_autorizadas'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, reverse('compras:cotizacion_nueva', args=[self.solicitud.pk]))
        self.assertEqual(self.client.get(reverse('compras:cotizacion_nueva', args=[self.solicitud.pk])).status_code, 403)

    def test_bandeja_sin_permiso_ver_devuelve_403(self):
        respuesta = self.client.get(reverse('compras:propuestas_autorizadas'))
        self.assertEqual(respuesta.status_code, 200)
        self.client.force_login(self.consulta)
        self.assertEqual(self.client.get(reverse('compras:propuestas_autorizadas')).status_code, 403)

    def test_requisicion_autorizada_ya_no_ofrece_solicitar_otra_vez(self):
        self.autorizar()
        respuesta = self.client.get(reverse('compras:solicitud_detalle', args=[self.solicitud.pk]))
        self.assertContains(respuesta, 'Ir a Capturar propuestas')
        self.assertNotContains(respuesta, 'Solicitar validación a Dirección')
        # Incluso un POST antiguo del navegador no genera versiones por accidente.
        respuesta = self.client.post(
            reverse('compras:solicitar_validacion_alcance', args=[self.solicitud.pk]),
            {'justificacion': 'Otra autorización', 'clave_idempotencia': str(uuid.uuid4())},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.solicitud.validaciones_alcance.count(), 1)

    def test_no_permite_cotizar_directamente_sin_autorizacion(self):
        self.assertEqual(
            self.client.get(reverse('compras:cotizacion_nueva', args=[self.solicitud.pk])).status_code,
            403,
        )

    def test_formulario_simple_despliega_domicilios_y_descripciones_claras(self):
        self.autorizar()
        respuesta = self.client.get(reverse('compras:cotizacion_nueva', args=[self.solicitud.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Calle Independencia 123, Xalapa')
        self.assertContains(respuesta, 'domicilio fiscal')
        self.assertContains(respuesta, 'Descuento total (MXN)')
        self.assertContains(respuesta, 'Es una cantidad fija en pesos')
        self.assertContains(respuesta, '¿Cuánto tarda el proveedor en entregar?')
        self.assertNotContains(respuesta, '<label class="form-label" for="id_referencia">')
        self.assertNotContains(respuesta, 'Plazo particular de la partida')
        self.assertNotContains(respuesta, '<label class="form-label" for="id_condiciones_comerciales">')
        self.assertContains(respuesta, 'Envío al domicilio (incluye paquetería)')
        self.assertNotContains(respuesta, 'Envío por paquetería (registro anterior)')

    def test_formulario_fija_mxn_tasa_16_y_no_confunde_descuento_con_porcentaje(self):
        self.autorizar()
        datos = {
            'proveedor': str(self.proveedor.pk), 'modalidad': 'EN_LINEA',
            'referencia': 'valor inyectado', 'moneda': 'USD', 'tasa_iva': '0',
            'condiciones_comerciales': 'valor inyectado',
            'fecha_cotizacion': str(timezone.localdate()),
            'vigencia_hasta': '', 'tratamiento_iva': 'ADICIONAL',
            'descuento': '50', 'costo_envio': '0', 'otros_costos': '0',
            'tratamiento_iva_envio': 'NO_ESPECIFICADO',
            'tratamiento_iva_otros': 'NO_ESPECIFICADO',
            'costos_adicionales_confirmados': 'on',
            'tiempo_entrega': '2 días hábiles',
            'modalidad_entrega': 'DOMICILIO',
            'lugar_entrega': 'Calle Independencia 123, Xalapa',
            'observaciones': 'Prueba',
            'clave_idempotencia': str(uuid.uuid4()),
            'partidas_json': json.dumps([{
                'partida_id': self.partida.pk,
                'cantidad': '6', 'precio_unitario': '30',
                'descripcion': 'Cinta aislante', 'disponible': True,
                'es_alternativa': False,
            }]),
        }
        form = CotizacionProveedorForm(datos, solicitud=self.solicitud)
        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.cleaned_data['moneda'], 'MXN')
        self.assertEqual(form.cleaned_data['tasa_iva'], Decimal('16.00'))
        self.assertEqual(form.cleaned_data['descuento'], Decimal('50'))
        self.assertEqual(form.cleaned_data['referencia'], '')
        self.assertEqual(form.cleaned_data['condiciones_comerciales'], '')
        respuesta = self.client.post(reverse('compras:cotizacion_nueva', args=[self.solicitud.pk]), datos)
        self.assertEqual(respuesta.status_code, 302)
        cotizacion = CotizacionProveedor.objects.get(solicitud=self.solicitud)
        self.assertEqual(cotizacion.descuento, Decimal('50'))
        self.assertEqual(cotizacion.moneda, 'MXN')
        self.assertEqual(cotizacion.tasa_iva, Decimal('16.00'))
        self.assertEqual(cotizacion.partidas.get().cantidad_ofertada, Decimal('6.00'))
        self.assertEqual(self.partida.cantidad_solicitada, Decimal('10.00'))

    def test_legacy_form_sigue_permitiendo_divisas_y_referencia(self):
        self.solicitud.flujo_comercial_version = None
        self.solicitud.save(update_fields=['flujo_comercial_version'])
        form = CotizacionProveedorForm(solicitud=self.solicitud)
        self.assertFalse(form.modo_simple)
        self.assertEqual(form.fields['referencia'].widget.input_type, 'text')
        self.assertEqual(form.fields['moneda'].widget.input_type, 'text')
        self.assertIn(
            ('PAQUETERIA', 'Envío por paquetería'),
            form.fields['modalidad_entrega'].choices,
        )
