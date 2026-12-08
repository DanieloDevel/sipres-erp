"""Aceptación del alta contextual y selección de cable; no cambia tests previos."""
from decimal import Decimal
import uuid

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import ValidationError

from . import test_entradas_contextuales as escenario
from .models import (ProductoAlmacen, UnidadMedidaAlmacen, UnidadLongitudinalAlmacen,
    MovimientoLongitudinalAlmacen, MovimientoInventarioAlmacen, ReservaLongitudinalAlmacen,
    ReservaMaterialAlmacen, ExistenciaAlmacen, PlanInventarioLongitudinal)
from .services.inventario_longitudinal_preparatorio import registrar_unidad
from .services.requisiciones_longitudinales import (
    unidades_disponibles_producto, recomendar_presentaciones, registrar_presentaciones_contextuales)


class RequisicionesLongitudinalesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        escenario.EntradasContextualesAlmacenTests.setUpTestData.__func__(cls)
        metro, _ = UnidadMedidaAlmacen.objects.get_or_create(clave='M', defaults={'nombre':'Metro'})
        cable = ProductoAlmacen(codigo='CTX-LON', nombre='Cable UTP Cat6 prueba contextual',
            categoria=cls.producto.categoria, unidad=metro, tipo_control='CONSUMIBLE',
            modalidad_inventario='LONGITUDINAL', control_longitudinal=True,
            activacion_longitudinal_en=timezone.now(), ubicacion_predeterminada=cls.ubicacion)
        cable._alta_longitudinal_directa = True
        cable.save()
        cls.cable = cable
        detalle = cls.validacion.detalle_requisicion
        detalle.descripcion = cable.nombre
        detalle.cantidad_requerida = Decimal('120')
        detalle.unidad = 'MTS'
        detalle.save()
        cls.validacion.producto_exacto = cable
        cls.validacion.cantidad_requerida = Decimal('120')
        cls.validacion.estado = 'NO_DISPONIBLE'
        cls.validacion.validado_por = cls.usuario
        cls.validacion.prevalidado_automaticamente = False
        cls.validacion.save()

    def setUp(self):
        self.client.force_login(self.usuario)
        self.url = reverse('almacen:requisicion_agregar_existencias', args=[self.requisicion.pk, self.validacion.pk, self.cable.pk])
        self.lista = reverse('almacen:requisicion_presentaciones', args=[self.requisicion.pk, self.validacion.pk, self.cable.pk])

    def datos(self, filas=None, clave=None):
        filas = filas or [('NUEVO','305',2),('USADO','150',1),('PEDACERIA','120',1)]
        datos = {'clave': str(clave or uuid.uuid4()), 'ubicacion_id':str(self.ubicacion.pk), 'motivo':'Entrada de cable comprobada',
                 'presentaciones-TOTAL_FORMS':str(len(filas)), 'presentaciones-INITIAL_FORMS':'0',
                 'presentaciones-MIN_NUM_FORMS':'1','presentaciones-MAX_NUM_FORMS':'100'}
        for i,(estado,metraje,cantidad) in enumerate(filas):
            datos.update({f'presentaciones-{i}-estado':estado,
                f'presentaciones-{i}-metraje':metraje, f'presentaciones-{i}-cantidad':str(cantidad)})
        return datos

    def registrar(self, estado, m, ubicacion=None):
        return registrar_unidad(producto_id=self.cable.pk, usuario=self.usuario, estado=estado,
            metraje=str(m), ubicacion_id=(ubicacion or self.ubicacion).pk,
            motivo='Prueba recomendación', clave=uuid.uuid4())[0]

    def test_formulario_contextual_y_entrada_multiple(self):
        r = self.client.get(self.url)
        self.assertTemplateUsed(r, 'almacen/productos/entrada_longitudinal_contextual.html')
        self.assertContains(r, 'Registrar presentaciones')
        self.assertNotContains(r, 'name="cantidad"')
        r = self.client.post(self.url, self.datos())
        self.assertRedirects(r, reverse('almacen:validar_requisicion', args=[self.requisicion.pk])+'?embed=1', fetch_redirect_response=False)
        self.assertEqual(self.cable.stock_total, Decimal('880'))
        self.assertEqual(UnidadLongitudinalAlmacen.objects.filter(existencia__producto=self.cable).count(), 4)
        self.assertEqual(MovimientoLongitudinalAlmacen.objects.filter(unidad__existencia__producto=self.cable).count(), 4)
        self.assertFalse(MovimientoInventarioAlmacen.objects.filter(existencia__producto=self.cable).exists())
        self.assertFalse(ReservaMaterialAlmacen.objects.exists())
        self.assertFalse(ReservaLongitudinalAlmacen.objects.exists())
        self.assertContains(self.client.get(r.url), 'Ver presentaciones disponibles')
        self.validacion.refresh_from_db()
        self.assertEqual(self.validacion.cantidad_requerida, Decimal('120'))
        self.assertEqual(self.validacion.cantidad_cubierta, Decimal('120'))
        self.assertEqual(self.validacion.cantidad_a_comprar, Decimal('0'))

    def test_reintento_identico_y_cambio_de_lote(self):
        datos = self.datos()
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        self.assertEqual(self.client.post(self.url, datos).status_code, 302)
        alterados = dict(datos, **{'presentaciones-2-metraje':'121'})
        r = self.client.post(self.url, alterados)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Clave de operación ya utilizada')
        self.assertEqual(self.cable.stock_total, Decimal('880'))
        self.assertEqual(UnidadLongitudinalAlmacen.objects.filter(existencia__producto=self.cable).count(), 4)

    def test_datos_invalidos_no_registran_parcialmente(self):
        for filas in [[('NUEVO','305',1),('USADO','0',1)], [('NUEVO','305',100),('PEDACERIA','10',1)], [('NUEVO','305',1),('USADO','2.0001',1)]]:
            with self.subTest(filas=filas):
                self.assertEqual(self.client.post(self.url, self.datos(filas)).status_code, 200)
                self.assertEqual(self.cable.stock_total, Decimal('0'))
                self.assertFalse(UnidadLongitudinalAlmacen.objects.filter(existencia__producto=self.cable).exists())

    def test_ideal_exacto_y_recomendada_margen(self):
        nueva = self.registrar('NUEVO', 305)
        alternativa = self.registrar('USADO', 150)
        self.registrar('USADO', 120)
        exacta = self.registrar('PEDACERIA', 120)
        r = self.client.get(self.lista)
        self.assertEqual(r.status_code, 200)
        rec = r.context['recomendacion']
        self.assertEqual(rec['ideal'], exacta)
        self.assertEqual(rec['superior'], alternativa)
        self.assertTrue(rec['exacta'])
        self.assertContains(r, 'no deja margen')
        self.assertContains(r, 'Recomendada')
        self.assertContains(r, nueva.identificador)
        self.assertFalse(ReservaLongitudinalAlmacen.objects.exists())
        self.validacion.refresh_from_db()
        self.assertEqual(self.validacion.cantidad_requerida, Decimal('120'))

    def test_sin_exacta_elige_menor_superior(self):
        self.registrar('PEDACERIA', 80)
        menor = self.registrar('USADO', 130)
        self.registrar('NUEVO', 305)
        rec = recomendar_presentaciones(unidades_disponibles_producto(self.cable), 120)
        self.assertEqual(rec['ideal'], menor)
        self.assertFalse(rec['exacta'])
        self.assertEqual(rec['total'], Decimal('515'))

    def test_fragmentos_no_se_recomiendan_como_tramo_continuo(self):
        for m in [50,60,40]: self.registrar('PEDACERIA', m)
        r = self.client.get(self.lista)
        self.assertContains(r, 'no equivale a un tramo continuo')
        self.assertIsNone(r.context['recomendacion']['ideal'])
        self.assertEqual(r.context['recomendacion']['total'], Decimal('150'))

    def test_excluye_reservadas_entregadas_y_cuarentena(self):
        # Cambios de estado de fixture; la prueba valida la consulta, no simula una entrega real.
        for estado in ['RESERVADO','ENTREGADO','CUARENTENA']:
            u = self.registrar('USADO',120)
            UnidadLongitudinalAlmacen.objects.filter(pk=u.pk).update(estado_operativo=estado)
        elegible = self.registrar('USADO',150)
        rec = recomendar_presentaciones(unidades_disponibles_producto(self.cable), 120)
        self.assertEqual(rec['ideal'], elegible)
        self.assertEqual(rec['cantidad'], 1)

    def test_lista_bloquea_usuario_y_producto_ajeno(self):
        otra = reverse('almacen:requisicion_presentaciones', args=[self.requisicion.pk,self.validacion.pk,self.otro_producto.pk])
        self.assertEqual(self.client.get(otra).status_code,403)
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(self.lista).status_code,403)
        self.assertEqual(self.client.post(self.url,self.datos()).status_code,403)

    def test_convencional_sigue_con_formulario_original(self):
        self.validacion.producto_exacto = self.producto
        self.validacion.save()
        url = reverse('almacen:requisicion_agregar_existencias', args=[self.requisicion.pk,self.validacion.pk,self.producto.pk])
        self.assertTemplateUsed(self.client.get(url),'almacen/productos/entrada_existencias.html')

    def test_historico_no_se_activa_ni_duplica(self):
        historico = ProductoAlmacen.objects.create(codigo='CTX-HIS',nombre='Cable histórico',
            categoria=self.cable.categoria,unidad=self.cable.unidad, modalidad_inventario='LONGITUDINAL',
            ubicacion_predeterminada=self.ubicacion)
        ExistenciaAlmacen.objects.create(producto=historico,ubicacion=self.ubicacion,cantidad_total=Decimal('2'))
        with self.assertRaises(ValidationError):
            registrar_presentaciones_contextuales(producto_id=historico.pk,ubicacion_id=self.ubicacion.pk,
                usuario=self.usuario,motivo='Prueba histórica',clave=uuid.uuid4(),origen={'requisicion_id':self.requisicion.pk},
                filas=[{'estado':'NUEVO','metraje':'305','cantidad':1}])
        historico.refresh_from_db()
        self.assertFalse(historico.control_longitudinal)
        self.assertEqual(historico.stock_total,Decimal('2'))
        self.assertFalse(PlanInventarioLongitudinal.objects.filter(producto=historico).exists())

    def test_catalogo_vacio_clasificado_explicitamente_inicia_control(self):
        # Un cable existente sin movimientos puede cambiar de modalidad sin
        # convertir ni eliminar existencias históricas.
        cable = ProductoAlmacen.objects.create(codigo='CTX-VAC', nombre='Cable existente vacío',
            categoria=self.cable.categoria, unidad=self.cable.unidad, tipo_control='CONSUMIBLE',
            ubicacion_predeterminada=self.ubicacion)
        cable.modalidad_inventario = 'LONGITUDINAL'
        cable.save(update_fields=['modalidad_inventario'])
        self.validacion.producto_exacto = cable
        self.validacion.save()
        url = reverse('almacen:requisicion_agregar_existencias', args=[self.requisicion.pk,self.validacion.pk,cable.pk])
        r = self.client.post(url,self.datos([('NUEVO','305',1)]))
        self.assertEqual(r.status_code,302,getattr(r,'context',None))
        cable.refresh_from_db()
        self.assertTrue(cable.control_longitudinal)
        self.assertEqual(cable.stock_total,Decimal('305'))
        self.assertFalse(PlanInventarioLongitudinal.objects.filter(producto=cable).exists())

    def test_ubicacion_cambiada_no_registra_en_otro_lugar(self):
        datos = self.datos()
        datos['ubicacion_id'] = str(self.ubicacion.pk + 10000)
        r = self.client.post(self.url, datos)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'La ubicación predeterminada cambió')
        self.assertEqual(self.cable.stock_total, Decimal('0'))
