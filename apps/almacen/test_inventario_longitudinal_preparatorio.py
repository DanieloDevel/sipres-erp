from decimal import Decimal
import uuid
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from .models import (AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen, ProductoAlmacen,
    UnidadMedidaAlmacen, UbicacionAlmacen, UnidadLongitudinalAlmacen, MovimientoLongitudinalAlmacen,
    PlanInventarioLongitudinal, RegularizacionLongitudinalAlmacen)
from .services.captura_longitudinal import guardar_medicion
from .services.inventario_longitudinal_preparatorio import preparar_captura, registrar_unidad, modificar_unidad
from .services.longitudinal_operativo import activar_control_longitudinal


class InventarioLongitudinalPreparatorioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_superuser(username='e1-admin', password='solo-pruebas')
        cls.ajeno = get_user_model().objects.create_user(username='e1-ajeno')
        unidad = UnidadMedidaAlmacen.objects.create(clave='BOB-E1', nombre='Bobina E1')
        cat = CategoriaAlmacen.objects.create(nombre='E1 sintético')
        almacen = AlmacenFisico.objects.create(empresa='GDS', nombre='Almacén Trasero')
        cls.u1 = UbicacionAlmacen.objects.create(almacen=almacen, nombre='Rack D - Espacio 5', rack='Rack D', espacio=5)
        cls.u2 = UbicacionAlmacen.objects.create(almacen=almacen, nombre='Rack E - Espacio 3', rack='Rack E', espacio=3)
        cls.producto = ProductoAlmacen.objects.create(modalidad_inventario="LONGITUDINAL", codigo='E1-001', nombre='Cable E1', categoria=cat, unidad=unidad)
        cls.saldo = ExistenciaAlmacen.objects.create(producto=cls.producto, ubicacion=cls.u1, cantidad_total=Decimal('2'))
        cls.captura, _ = guardar_medicion(producto_id=cls.producto.pk, usuario=cls.actor, clave=uuid.uuid4(), justificacion='Medición completa', filas=[
            {'estado':'NUEVO', 'metraje':'305', 'ubicacion_id':cls.u1.pk}, {'estado':'USADO', 'metraje':'150', 'ubicacion_id':cls.u2.pk}])

    def preparar(self, **kwargs):
        datos = dict(producto_id=self.producto.pk, captura_id=self.captura.pk, usuario=self.actor, motivo='Verificación física completa')
        datos.update(kwargs)
        return preparar_captura(**datos)

    def alta(self, **kwargs):
        datos = dict(producto_id=self.producto.pk, usuario=self.actor, estado='PEDACERIA', metraje='0.005', ubicacion_id=self.u2.pk, motivo='Tramo adicional identificado', clave=uuid.uuid4())
        datos.update(kwargs)
        return registrar_unidad(**datos)

    def cambio(self, u, **kwargs):
        datos = dict(producto_id=self.producto.pk, codigo=u.codigo, usuario=self.actor, tipo='AJUSTE', metraje='218.500', motivo='Remedición', clave=uuid.uuid4(), version=u.movimientos.order_by('-pk').first().pk)
        datos.update(kwargs)
        return modificar_unidad(**datos)

    def stock_intacto(self):
        self.saldo.refresh_from_db(); self.producto.refresh_from_db()
        self.assertEqual(self.saldo.cantidad_total, Decimal('2'))
        self.assertEqual(self.saldo.cantidad_reservada, Decimal('0'))
        self.assertEqual(self.saldo.cantidad_disponible, Decimal('2'))
        self.assertEqual(self.producto.unidad.clave, 'BOB-E1')
        self.assertFalse(self.producto.control_longitudinal)
        self.assertEqual(ExistenciaAlmacen.objects.filter(producto=self.producto).count(), 1)

    def test_prepara_dos_bobinas_sin_duplicar_stock(self):
        plan, nuevo = self.preparar(); self.assertTrue(nuevo)
        unidades = list(plan.unidades.order_by('identificador'))
        self.assertEqual([u.identificador for u in unidades], ['BOB-00001','BOB-00002'])
        self.assertEqual(sum(u.metraje_actual for u in unidades), Decimal('455'))
        self.assertEqual([u.ubicacion_fisica.pk for u in unidades], [self.u1.pk, self.u2.pk])
        self.assertTrue(all(u.existencia_id is None for u in unidades))
        self.assertEqual(MovimientoLongitudinalAlmacen.objects.count(), 2)
        self.assertEqual(self.preparar(), (plan, False))
        self.assertEqual(RegularizacionLongitudinalAlmacen.objects.count(), 1)
        self.stock_intacto()

    def test_activacion_dos_bobinas_reemplaza_saldo_por_455_metros(self):
        plan, _ = self.preparar()
        metro, _ = UnidadMedidaAlmacen.objects.get_or_create(
            clave='M', defaults={'nombre': 'Metro'}
        )
        # El plan se capturó con dos bobinas. Solo la activación puede
        # cambiar la unidad y reemplazar el saldo convencional.
        self.stock_intacto()
        fotografia = plan.fotografia
        self.assertEqual(fotografia['unidad_id'], self.producto.unidad_id)
        self.assertNotEqual(self.producto.unidad_id, metro.pk)

        producto, nueva = activar_control_longitudinal(self.producto.pk, self.actor)
        self.assertTrue(nueva)
        producto.refresh_from_db()
        self.assertTrue(producto.control_longitudinal)
        self.assertEqual(producto.unidad_id, metro.pk)
        self.assertEqual(producto.stock_total, Decimal('455.000'))
        self.assertEqual(producto.stock_disponible, Decimal('455.000'))
        plan.refresh_from_db()
        self.assertEqual(plan.fotografia, fotografia)
        self.saldo.refresh_from_db()
        self.assertEqual(self.saldo.cantidad_total, Decimal('305.000'))
        self.assertEqual(ExistenciaAlmacen.objects.get(producto=producto, ubicacion=self.u2).cantidad_total, Decimal('150.000'))
        unidades = list(plan.unidades.order_by('identificador'))
        self.assertEqual(len(unidades), 0)
        operativas = list(
            UnidadLongitudinalAlmacen.objects.filter(
                existencia__producto=self.producto
            ).order_by('identificador')
        )
        self.assertEqual([u.identificador for u in operativas], ['BOB-00001', 'BOB-00002'])
        self.assertEqual(sum(u.metraje_actual for u in operativas), Decimal('455.000'))
        self.assertEqual(
            sum(
                ExistenciaAlmacen.objects.filter(producto=self.producto)
                .values_list('cantidad_total', flat=True),
                Decimal('0.000'),
            ),
            Decimal('455.000'),
        )
        self.assertEqual(activar_control_longitudinal(self.producto.pk, self.actor), (producto, False))

    def test_captura_ajena_y_cambio_saldo_rechazados(self):
        with self.assertRaises(ValidationError): self.preparar(captura_id=self.captura.pk+10000)
        self.saldo.cantidad_total = Decimal('3'); self.saldo.save()
        with self.assertRaises(ValidationError): self.preparar()
        self.assertFalse(PlanInventarioLongitudinal.objects.exists())

    def test_ubicacion_inactiva_revierte_toda_la_captura(self):
        UbicacionAlmacen.objects.filter(pk=self.u2.pk).update(activo=False)
        with self.assertRaises(ValidationError): self.preparar()
        self.assertFalse(PlanInventarioLongitudinal.objects.exists())
        self.assertFalse(UnidadLongitudinalAlmacen.objects.exists())
        self.assertFalse(MovimientoLongitudinalAlmacen.objects.exists())
        UbicacionAlmacen.objects.filter(pk=self.u2.pk).update(activo=True)
        plan, _ = self.preparar()
        self.assertEqual(plan.unidades.order_by('identificador').first().identificador, 'BOB-00001')
        self.stock_intacto()

    def test_alta_tramo_y_reintento(self):
        plan, _ = self.preparar()
        clave = uuid.uuid4(); u, nuevo = self.alta(clave=clave)
        self.assertTrue(nuevo); self.assertEqual(u.identificador, 'PED-00001')
        self.assertEqual(u.metraje_actual, Decimal('0.005'))
        self.assertEqual(self.alta(clave=clave), (u, False))
        with self.assertRaises(ValidationError): self.alta(clave=clave, metraje='0.170')
        self.assertEqual(plan.unidades.count(), 3)
        self.stock_intacto()

    def test_ajuste_historial_version_y_reintento(self):
        plan, _ = self.preparar(); u = plan.unidades.get(estado_uso='NUEVO')
        version = u.movimientos.first().pk; clave = uuid.uuid4()
        modificado, nuevo = self.cambio(u, clave=clave, version=version)
        self.assertTrue(nuevo); self.assertEqual(modificado.metraje_actual, Decimal('218.500'))
        self.assertEqual(modificado.estado_uso, 'USADO'); self.assertEqual(modificado.identificador, u.identificador)
        self.assertEqual(self.cambio(u, clave=clave, version=version), (u, False))
        with self.assertRaises(ValidationError): self.cambio(u, version=version, metraje='100')
        with self.assertRaises(ValidationError): self.cambio(u, metraje='305.001')
        m = u.movimientos.get(tipo='AJUSTE'); self.assertEqual(m.metraje_anterior, Decimal('305')); self.assertEqual(m.metraje_posterior, Decimal('218.500'))
        self.stock_intacto()

    def test_traslado_y_fotografia_historica(self):
        plan, _ = self.preparar(); u = plan.unidades.get(estado_uso='NUEVO')
        self.cambio(u, tipo='TRASLADO', ubicacion_id=self.u2.pk)
        u.refresh_from_db(); self.assertEqual(u.ubicacion_fisica.pk, self.u2.pk)
        m = u.movimientos.get(tipo='TRASLADO'); self.assertEqual(m.detalle_preparatorio['origen_id'], self.u1.pk)
        self.assertEqual(m.detalle_preparatorio['destino_id'], self.u2.pk)
        self.assertEqual(m.metraje_anterior, m.metraje_posterior)
        self.stock_intacto()

    def test_permisos_y_barrera_bd(self):
        with self.assertRaises(PermissionDenied): self.preparar(usuario=self.ajeno)
        plan, _ = self.preparar(); u = plan.unidades.first()
        with self.assertRaises(PermissionDenied): self.alta(usuario=self.ajeno)
        with self.assertRaises(PermissionDenied): self.cambio(u, usuario=self.ajeno)
        with self.assertRaises(IntegrityError), transaction.atomic():
            UnidadLongitudinalAlmacen.objects.filter(pk=u.pk).update(estado_operativo='RESERVADO')
        with self.assertRaises(IntegrityError), transaction.atomic():
            UnidadLongitudinalAlmacen.objects.filter(pk=u.pk).update(existencia=self.saldo)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductoAlmacen.objects.filter(pk=self.producto.pk).update(control_longitudinal=True)
        self.stock_intacto()

    def test_flujo_web(self):
        preparar = reverse('almacen:preparar_inventario_longitudinal', args=[self.producto.pk])
        self.client.force_login(self.ajeno); self.assertEqual(self.client.get(preparar).status_code,403)
        self.client.force_login(self.actor)
        self.assertContains(self.client.get(preparar), 'Preparar inventario longitudinal')
        self.assertFalse(PlanInventarioLongitudinal.objects.exists())
        self.assertEqual(self.client.post(preparar, {'captura':self.captura.pk,'motivo':'Medición completa','confirmar':'on'}).status_code,302)
        lista = reverse('almacen:unidades_longitudinales',args=[self.producto.pk]); self.assertContains(self.client.get(lista),'BOB-00001')
        self.assertContains(self.client.get(reverse('almacen:producto_detail',args=[self.producto.pk])),'Consultar unidades (2)')
        alta = reverse('almacen:alta_longitudinal_preparatoria',args=[self.producto.pk]); self.assertContains(self.client.get(alta),'id="mapaRackModal"',count=1)
        datos = {'operacion-clave':str(uuid.uuid4()),'operacion-estado':'PEDACERIA','operacion-metraje':'0.170','operacion-ubicacion':self.u2.pk,'operacion-motivo':'Alta física de tramo'}
        self.assertEqual(self.client.post(alta,datos).status_code,302)
        u = UnidadLongitudinalAlmacen.objects.get(identificador='PED-00001')
        detalle = reverse('almacen:unidad_longitudinal_detalle',args=[self.producto.pk,u.codigo]); self.assertContains(self.client.get(detalle),'Ajustar metraje')
        ajuste = reverse('almacen:ajuste_longitudinal_preparatorio',args=[self.producto.pk,u.codigo])
        version = u.movimientos.first().pk
        self.assertEqual(self.client.post(ajuste, {'operacion-clave':str(uuid.uuid4()),'operacion-version':version,'operacion-metraje':'0.005','operacion-motivo':'Remedición'}).status_code,302)
        traslado = reverse('almacen:traslado_longitudinal_preparatorio',args=[self.producto.pk,u.codigo])
        self.assertContains(self.client.get(traslado),'id="mapaRackModal"',count=1)
        self.assertEqual(self.client.post(traslado, {'operacion-clave':str(uuid.uuid4()),'operacion-version':u.movimientos.order_by('-pk').first().pk,'operacion-ubicacion':self.u1.pk,'operacion-motivo':'Reubicación'}).status_code,302)
        u.refresh_from_db(); self.assertEqual(u.ubicacion_fisica.pk,self.u1.pk); self.assertEqual(u.metraje_actual,Decimal('0.005'))
        self.stock_intacto()


    def test_catalogo_directo_ocho_unidades(self):
        datos = [('NUEVO','305'),('NUEVO','305'),('USADO','120'),('USADO','240'),('PEDACERIA','0.120'),('PEDACERIA','50'),('PEDACERIA','200'),('PEDACERIA','10')]
        unidades = [self.alta(estado=e,metraje=m,motivo='')[0] for e,m in datos]
        plan = PlanInventarioLongitudinal.objects.get(producto=self.producto)
        self.assertIsNone(plan.captura_id)
        self.assertEqual(plan.unidades.count(),8)
        self.assertEqual(sum(u.metraje_actual for u in unidades),Decimal('1230.120'))
        self.assertEqual(unidades[-1].identificador,'PED-00004')
        self.cambio(unidades[-1],metraje='5')
        unidades[-1].refresh_from_db()
        self.assertEqual(unidades[-1].metraje_actual,Decimal('5'))
        self.assertEqual(unidades[-1].identificador,'PED-00004')
        self.assertEqual(unidades[-1].movimientos.get(tipo='AJUSTE').metraje_anterior,Decimal('10'))
        with self.assertRaises(ValidationError): self.preparar()
        self.assertTrue(RegularizacionLongitudinalAlmacen.objects.filter(pk=self.captura.pk).exists())
        self.stock_intacto()

    def test_catalogo_directo_web_sin_medicion(self):
        self.captura.delete() # solo dato sintético de esta prueba
        self.client.force_login(self.actor)
        detalle = reverse('almacen:producto_detail',args=[self.producto.pk])
        alta = reverse('almacen:alta_longitudinal_preparatoria',args=[self.producto.pk])
        self.assertContains(self.client.get(detalle),'Agregar unidad')
        self.assertNotContains(self.client.get(detalle),'Preparar medición longitudinal')
        self.assertContains(self.client.get(alta),'Agregar unidad física')
        self.assertFalse(PlanInventarioLongitudinal.objects.exists())
        datos = {'operacion-clave':str(uuid.uuid4()),'operacion-estado':'PEDACERIA','operacion-metraje':'0.120','operacion-ubicacion':self.u2.pk,'operacion-motivo':''}
        self.assertEqual(self.client.post(alta,datos).status_code,302)
        self.assertEqual(self.client.post(alta,datos).status_code,302)
        r=self.client.get(detalle)
        self.assertContains(r,'PED-00001'); self.assertContains(r,'Agregar unidad'); self.assertContains(r,'Editar')
        self.assertNotContains(r,'Preparar inventario desde medición')
        self.assertEqual(UnidadLongitudinalAlmacen.objects.count(),1)
        self.stock_intacto()

    def test_modal_alta_contexto_y_validacion(self):
        self.client.force_login(self.actor)
        detalle = reverse('almacen:producto_detail', args=[self.producto.pk])
        alta = reverse('almacen:alta_longitudinal_preparatoria', args=[self.producto.pk])
        r = self.client.get(detalle)
        self.assertContains(r, 'id="altaLongitudinalModal"')
        self.assertContains(r, 'data-alta-longitudinal')
        self.assertContains(r, 'id="mapaRackModal"', count=1)
        self.assertContains(r, 'data-reabrir="0"')
        datos = {'desde_modal':'1','operacion-clave':str(uuid.uuid4()),'operacion-estado':'PEDACERIA','operacion-metraje':'-1','operacion-ubicacion':self.u2.pk,'operacion-motivo':'prueba'}
        r = self.client.post(alta, datos)
        self.assertContains(r, 'data-reabrir="1"')
        self.assertContains(r, 'value="-1"')
        self.assertFalse(UnidadLongitudinalAlmacen.objects.exists())
        datos['operacion-metraje'] = '0.120'
        self.assertEqual(self.client.post(alta, datos).status_code,302)
        self.assertEqual(UnidadLongitudinalAlmacen.objects.count(),1)
        self.stock_intacto()
