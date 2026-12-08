"""Aceptación funcional del inventario de presentaciones (no solo activación)."""
from decimal import Decimal
from io import BytesIO
import uuid

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.test import TestCase
from PIL import Image

from .models import (ProductoAlmacen, UnidadMedidaAlmacen, UnidadLongitudinalAlmacen,
                     PlanInventarioLongitudinal, ExistenciaAlmacen, ValeSalidaAlmacen,
                     DevolucionLongitudinalAlmacenDetalle, MovimientoLongitudinalAlmacen,
                     EvidenciaDevolucionAlmacen)
from .services.inventario_longitudinal_preparatorio import registrar_unidad
from .services.longitudinal_operativo import registrar_devolucion_longitudinal, ErrorOperacionLongitudinal
from .services.conciliacion_materiales import obtener_conciliacion_visita
from .services.disponibilidad import consultar_disponibilidad_producto
from .services.entradas_inventario import registrar_entrada_manual, ErrorEntradaInventario
# Import module instead of TestCase symbol to prevent discovery of inherited tests twice.
from . import test_longitudinal_operativo as escenario


class AceptacionPresentacionesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        escenario.FlujoLongitudinalOperativoTests.setUpTestData.__func__(cls)

    _reservar = escenario.FlujoLongitudinalOperativoTests._reservar
    _vale = escenario.FlujoLongitudinalOperativoTests._vale
    _vale_entregado = escenario.FlujoLongitudinalOperativoTests._vale_entregado

    def nuevo(self, nombre="Cable UTP CAT5E gris interior", modalidad="LONGITUDINAL"):
        self.client.force_login(self.e['usuario'])
        bobina, _ = UnidadMedidaAlmacen.objects.get_or_create(clave='BOB-ACEP', defaults={'nombre':'Bobina prueba aceptación'})
        datos = {'nombre': nombre, 'categoria': self.e['producto'].categoria_id,
                 'unidad': bobina.pk, 'tipo_control':'CONSUMIBLE', 'modalidad_inventario': modalidad,
                 'ubicacion_predeterminada':self.e['ubicacion'].pk, 'stock_minimo':'0',
                 'dias_alerta_caducidad':'30', 'meses_alerta_obsolescencia':'12',
                 'estado_uso':'NUEVO', 'activo':'on'}
        respuesta = self.client.post(reverse('almacen:producto_create'), datos)
        self.assertEqual(respuesta.status_code, 302, getattr(respuesta, 'context', None))
        producto = ProductoAlmacen.objects.get(nombre=nombre)
        if modalidad == 'LONGITUDINAL':
            self.assertTrue(producto.control_longitudinal)
            self.assertEqual(producto.unidad.clave, 'M')
            self.assertIn(reverse('almacen:producto_detail', args=[producto.pk]), respuesta.url)
        return producto

    def cargar_ocho(self):
        producto = self.nuevo()
        self.assertEqual(producto.stock_total, Decimal('0'))
        self.assertFalse(PlanInventarioLongitudinal.objects.filter(producto=producto).exists())
        url = reverse('almacen:alta_longitudinal_preparatoria', args=[producto.pk])
        anteriores = set(UnidadLongitudinalAlmacen.objects.values_list('pk', flat=True))
        for tipo, metraje in [('NUEVO','305'),('NUEVO','305'),('USADO','250'),
                              ('PEDACERIA','10'),('PEDACERIA','15'),('PEDACERIA','17'),
                              ('PEDACERIA','20'),('PEDACERIA','30')]:
            respuesta = self.client.post(url, {'desde_modal':'1', 'operacion-clave': str(uuid.uuid4()),
                'operacion-estado':tipo, 'operacion-metraje':metraje,
                'operacion-ubicacion':self.e['ubicacion'].pk, 'operacion-motivo':'Inventario físico'})
            self.assertEqual(respuesta.status_code,302,getattr(respuesta,'context',None))
        unidades = list(UnidadLongitudinalAlmacen.objects.filter(existencia__producto=producto).exclude(pk__in=anteriores).order_by('pk'))
        self.assertEqual(len(unidades), 8)
        self.assertEqual(producto.stock_total, Decimal('952'))
        self.assertEqual(producto.stock_disponible, Decimal('952'))
        self.assertEqual(producto.stock_reservado, Decimal('0'))
        self.assertFalse(PlanInventarioLongitudinal.objects.filter(producto=producto).exists())
        self.assertEqual(ExistenciaAlmacen.objects.filter(producto=producto).count(),1)
        self.assertEqual(sum((u.metraje_actual for u in unidades), Decimal('0')), Decimal('952'))
        return producto, unidades

    def entregar_ocho(self):
        producto, unidades = self.cargar_ocho()
        self.e['producto'] = producto
        self.e['unidades'] = unidades
        self.e['existencia'] = unidades[0].existencia
        detalle = self.e['detalle']
        detalle.producto = producto
        detalle.cantidad_objetivo = Decimal('80')
        detalle.save(update_fields=['producto','cantidad_objetivo','actualizado_en'])
        vale = self._vale_entregado()
        self.assertEqual(producto.stock_total, Decimal('647'))
        self.assertEqual(producto.stock_disponible, Decimal('647'))
        self.assertEqual(vale.detalles_longitudinales.get().metraje_requerido, Decimal('80'))
        self.assertEqual(vale.detalles_longitudinales.get().metraje_fisico, Decimal('305'))
        return producto, unidades, vale

    def foto(self):
        b = BytesIO()
        Image.new('RGB',(64,64),'gray').save(b,format='PNG')
        return SimpleUploadedFile('regreso.png',b.getvalue(),content_type='image/png')

    def test_aceptacion_alta_directa_ocho_presentaciones(self):
        producto, unidades = self.cargar_ocho()
        self.assertEqual(sum(u.estado_uso=='NUEVO' for u in unidades),2)
        self.assertEqual(sum(u.estado_uso=='USADO' for u in unidades),1)
        self.assertEqual(sum(u.estado_uso=='PEDACERIA' for u in unidades),5)
        respuesta=self.client.get(reverse('almacen:producto_detail',args=[producto.pk]))
        self.assertContains(respuesta,'952')
        self.assertNotContains(respuesta,'Regularizar saldo histórico')
        with self.assertRaises(ErrorEntradaInventario):
            registrar_entrada_manual(producto_id=producto.pk,ubicacion_id=self.e['ubicacion'].pk,
                cantidad='2',motivo='No corresponde',usuario=self.e['usuario'],clave_idempotencia=uuid.uuid4())

    def test_aceptacion_regreso_web_y_conciliacion_posterior(self):
        producto, unidades, vale = self.entregar_ocho()
        detalle=vale.detalles_longitudinales.get()
        url=reverse('almacen:registrar_devolucion',args=[vale.pk])
        respuesta=self.client.get(url)
        self.assertContains(respuesta,'Conciliación de bobinas y pedacerías')
        self.assertContains(respuesta,'tramos_recuperados_'+str(detalle.pk))
        datos={'accion':'guardar_avance','clave_idempotencia':str(uuid.uuid4()),
               'clave_idempotencia_longitudinal':str(uuid.uuid4()),'foto_general':self.foto(),
               f'procesar_longitudinal_{detalle.pk}':'1', f'metraje_recuperado_{detalle.pk}':'250',
               f'existencia_destino_{detalle.pk}':self.e['existencia'].pk,
               f'destino_diferencia_{detalle.pk}':'PENDIENTE'}
        respuesta=self.client.post(url,datos)
        self.assertEqual(respuesta.status_code,302,getattr(respuesta,'context',None))
        retorno=DevolucionLongitudinalAlmacenDetalle.objects.get(detalle_vale=detalle)
        self.assertEqual(retorno.metraje_diferencia,Decimal('55'))
        self.assertFalse(retorno.conciliada)
        self.assertEqual(producto.stock_disponible,Decimal('897'))
        self.assertTrue(EvidenciaDevolucionAlmacen.objects.filter(devolucion=retorno.devolucion).exists())
        unidades[0].refresh_from_db()
        self.assertEqual(unidades[0].estado_uso,'USADO')
        self.assertEqual(unidades[0].identificador,detalle.identificador)
        self.assertEqual(unidades[0].metraje_actual,Decimal('250'))
        self.assertEqual(len(retorno.presentaciones_recuperadas),1)
        vale.refresh_from_db(); self.assertEqual(vale.estado,ValeSalidaAlmacen.Estado.ENTREGADO)
        self.assertContains(self.client.get(url),'Justificar diferencia pendiente')
        datos={'accion':'confirmar_regreso', 'clave_idempotencia':str(uuid.uuid4()),
               'clave_idempotencia_longitudinal':str(uuid.uuid4()),f'resolver_longitudinal_{detalle.pk}':'1',
               f'resolver_destino_{detalle.pk}':'CONSUMIDO',f'resolver_observacion_{detalle.pk}':'55 m instalados'}
        respuesta=self.client.post(url,datos)
        self.assertEqual(respuesta.status_code,302,getattr(respuesta,'context',None))
        vale.refresh_from_db(); retorno.refresh_from_db(); detalle.refresh_from_db()
        self.assertEqual(vale.estado,ValeSalidaAlmacen.Estado.VISITA_TERMINADA)
        self.assertTrue(retorno.conciliada)
        self.assertEqual(producto.stock_total,Decimal('897'))
        self.assertEqual(detalle.metraje_requerido,Decimal('80'))
        self.assertEqual(detalle.metraje_fisico,Decimal('305'))
        resumen=obtener_conciliacion_visita(self.e['preparacion'])
        metros=next(x for x in resumen['totales_por_unidad'] if x['unidad']=='m')
        self.assertEqual(metros['consumido'],Decimal('55'))
        self.assertEqual(metros['devuelto_bueno'],Decimal('250'))

    def test_aceptacion_multiples_pedacerias_y_exceso_atomico(self):
        producto, unidades, vale = self.entregar_ocho()
        detalle=vale.detalles_longitudinales.get()
        datos={'metraje_recuperado':'250','tramos_recuperados':['10','15','17','20'],
               'existencia_destino_id':self.e['existencia'].pk,'destino_diferencia':'CONSUMIDO','observaciones':'Prueba'}
        with self.assertRaises(ErrorOperacionLongitudinal):
            registrar_devolucion_longitudinal(vale.pk,self.e['usuario'],uuid.uuid4(),{detalle.pk:datos})
        self.assertEqual(producto.stock_total,Decimal('647'))
        self.assertFalse(DevolucionLongitudinalAlmacenDetalle.objects.filter(detalle_vale=detalle).exists())
        datos['tramos_recuperados']=['10','15','17']
        clave=uuid.uuid4()
        registrar_devolucion_longitudinal(vale.pk,self.e['usuario'],clave,{detalle.pk:datos})
        retorno=DevolucionLongitudinalAlmacenDetalle.objects.get(detalle_vale=detalle)
        self.assertEqual(retorno.metraje_recuperado,Decimal('292'))
        self.assertEqual(retorno.metraje_diferencia,Decimal('13'))
        self.assertEqual(producto.stock_total,Decimal('939'))
        self.assertEqual(len(retorno.presentaciones_recuperadas),4)
        self.assertEqual(unidades[0].tramos_derivados.count(),3)
        self.assertEqual(set(unidades[0].tramos_derivados.values_list('metraje_actual',flat=True)),{Decimal('10'),Decimal('15'),Decimal('17')})
        self.assertTrue(registrar_devolucion_longitudinal(vale.pk,self.e['usuario'],clave,{detalle.pk:datos})[1])
        self.assertEqual(producto.stock_total,Decimal('939'))

    def test_aceptacion_historico_no_se_omite_ni_se_ofrece_como_metros(self):
        producto=ProductoAlmacen.objects.create(codigo='LEG-ACEP', nombre='Cable histórico',
            categoria=self.e['producto'].categoria,unidad=self.e['producto'].unidad,
            modalidad_inventario='LONGITUDINAL',tipo_control='CONSUMIBLE')
        saldo=ExistenciaAlmacen.objects.create(producto=producto,ubicacion=self.e['ubicacion'],cantidad_total=2)
        self.assertEqual(consultar_disponibilidad_producto(producto,1)['stock_disponible'],Decimal('0'))
        self.client.force_login(self.e['usuario'])
        r=self.client.get(reverse('almacen:producto_detail',args=[producto.pk]))
        self.assertContains(r,'Pendiente de regularización histórica')
        unidad,_=registrar_unidad(producto_id=producto.pk,usuario=self.e['usuario'],estado='NUEVO',metraje='305',ubicacion_id=self.e['ubicacion'].pk,motivo='Conteo real',clave=uuid.uuid4())
        saldo.refresh_from_db(); self.assertEqual(saldo.cantidad_total,Decimal('2'))
        self.assertIsNone(unidad.existencia_id)

    def test_aceptacion_convencional_conserva_unidad(self):
        producto=self.nuevo('Producto convencional aceptación','CONVENCIONAL')
        self.assertFalse(producto.control_longitudinal)
        self.assertEqual(producto.unidad.clave,'BOB-ACEP')
        self.assertEqual(producto.stock_total,Decimal('0'))


    def test_aceptacion_clasificar_catalogo_vacio_y_primera_alta(self):
        producto=self.nuevo('Cable vacío reclasificado','CONVENCIONAL')
        datos={'nombre':producto.nombre,'categoria':producto.categoria_id,'unidad':producto.unidad_id,
               'tipo_control':'CONSUMIBLE','modalidad_inventario':'LONGITUDINAL','stock_minimo':'0',
               'dias_alerta_caducidad':'30','meses_alerta_obsolescencia':'12','estado_uso':'NUEVO','activo':'on'}
        respuesta=self.client.post(reverse('almacen:producto_update',args=[producto.pk]),datos)
        self.assertEqual(respuesta.status_code,302,getattr(respuesta,'context',None))
        producto.refresh_from_db()
        self.assertTrue(producto.es_longitudinal)
        unidad,_=registrar_unidad(producto_id=producto.pk,usuario=self.e['usuario'],estado='NUEVO',metraje='305',ubicacion_id=self.e['ubicacion'].pk,motivo='Primera alta',clave=uuid.uuid4())
        producto.refresh_from_db()
        self.assertTrue(producto.control_longitudinal)
        self.assertEqual(producto.unidad.clave,'M')
        self.assertEqual(producto.stock_total,Decimal('305'))
        self.assertIsNotNone(unidad.existencia_id)
        self.assertFalse(PlanInventarioLongitudinal.objects.filter(producto=producto).exists())
