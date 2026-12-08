from decimal import Decimal
import uuid
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from .models import (AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen, UbicacionAlmacen, UnidadLongitudinalAlmacen, MovimientoLongitudinalAlmacen, ConsecutivoLongitudinalAlmacen)


class IdentificadoresLongitudinalesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_superuser(username="c2a-admin", password="test-only")
        cls.ajeno = get_user_model().objects.create_user(username="c2a-ajeno")
        unidad = UnidadMedidaAlmacen.objects.get_or_create(clave="M", defaults={"nombre": "Metro"})[0]
        cat = CategoriaAlmacen.objects.create(nombre="C2A sintético")
        almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Trasero")
        ubicacion = UbicacionAlmacen.objects.create(almacen=almacen, nombre="Rack D - Espacio 5", rack="Rack D", espacio=5)
        cls.producto = ProductoAlmacen.objects.create(modalidad_inventario="LONGITUDINAL", codigo="C2A-01", nombre="Cable sintético", categoria=cat, unidad=unidad)
        cls.existencia = ExistenciaAlmacen.objects.create(producto=cls.producto, ubicacion=ubicacion)

    def crear(self, bobina=False, **kwargs):
        datos = dict(existencia=self.existencia, creado_por=self.actor, presentacion="BOBINA" if bobina else "TRAMO", estado_uso="NUEVO" if bobina else "PEDACERIA", metraje_inicial=Decimal("1.350"), metraje_actual=Decimal("1.350"))
        datos.update(kwargs)
        return UnidadLongitudinalAlmacen.objects.create(**datos)

    def test_secuencias_independientes(self):
        a, b, c, d = self.crear(True), self.crear(), self.crear(True), self.crear()
        self.assertEqual([a.identificador, b.identificador, c.identificador, d.identificador], ["BOB-00001", "PED-00001", "BOB-00002", "PED-00002"])
        self.assertEqual(len({a.codigo,b.codigo,c.codigo,d.codigo}),4)
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("0"))
        self.assertFalse(MovimientoLongitudinalAlmacen.objects.exists())

    def test_rollback_secuencia(self):
        with self.assertRaises(ValidationError): self.crear(metraje_actual=Decimal("99"))
        self.assertEqual(self.crear().identificador,"PED-00001")

    def test_identidad_inmutable(self):
        a = self.crear(True)
        a.estado_uso = "USADO"; a.metraje_actual = Decimal("0.005"); a.save()
        a.refresh_from_db(); self.assertEqual(a.identificador,"BOB-00001")
        a.identificador = "BOB-99999"
        with self.assertRaises(ValidationError): a.save()
        with self.assertRaises(ValidationError): self.crear(identificador="PED-12345")

    def test_restricciones_bd(self):
        a,b=self.crear(),self.crear()
        with self.assertRaises(IntegrityError), transaction.atomic(): UnidadLongitudinalAlmacen.objects.filter(pk=b.pk).update(identificador=a.identificador)
        with self.assertRaises(IntegrityError), transaction.atomic(): UnidadLongitudinalAlmacen.objects.filter(pk=b.pk).update(identificador="BOB-00001")

    def test_consulta_historial_y_permisos(self):
        a=self.crear(True)
        MovimientoLongitudinalAlmacen.objects.create(unidad=a,tipo="ENTRADA",metraje_anterior=0,metraje_posterior=a.metraje_actual,clave_idempotencia=uuid.uuid4(),registrado_por=self.actor,referencia="C2A sintética")
        lista=reverse("almacen:unidades_longitudinales",args=[self.producto.pk]); detalle=reverse("almacen:unidad_longitudinal_detalle",args=[self.producto.pk,a.codigo])
        self.client.force_login(self.ajeno); self.assertEqual(self.client.get(lista).status_code,403); self.assertEqual(self.client.get(detalle).status_code,403)
        self.client.force_login(self.actor)
        self.assertContains(self.client.get(lista),a.identificador); self.assertContains(self.client.get(detalle),"C2A sintética")
        self.assertContains(self.client.get(reverse("almacen:producto_detail",args=[self.producto.pk])),"Unidades longitudinales")
        self.assertEqual(self.client.post(detalle,{}).status_code,405)
        self.assertEqual(self.client.get(reverse("almacen:unidad_longitudinal_detalle",args=[self.producto.pk+10000,a.codigo])).status_code,404)
        self.assertFalse(self.producto.control_longitudinal)
        self.assertEqual(UnidadLongitudinalAlmacen.objects.count(),1)


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import close_old_connections, connection
from django.test import TransactionTestCase


class ConcurrenciaIdentificadoresTests(TransactionTestCase):
    def test_asignacion_simultanea(self):
        if connection.vendor != "mysql":
            self.skipTest("Requiere MariaDB/MySQL con bloqueo de filas")
        actor=get_user_model().objects.create_user(username="c2a-concurrente")
        unidad=UnidadMedidaAlmacen.objects.get_or_create(clave="M",defaults={"nombre":"Metro"})[0]
        cat=CategoriaAlmacen.objects.create(nombre="C2A concurrencia")
        almacen=AlmacenFisico.objects.create(empresa="GDS",nombre="C2A concurrencia")
        ubicacion=UbicacionAlmacen.objects.create(almacen=almacen,nombre="C2A concurrencia")
        producto=ProductoAlmacen.objects.create(modalidad_inventario="LONGITUDINAL", codigo="C2A-CON",nombre="Cable",categoria=cat,unidad=unidad)
        existencia=ExistenciaAlmacen.objects.create(producto=producto,ubicacion=ubicacion)
        ConsecutivoLongitudinalAlmacen.objects.get_or_create(prefijo="BOB")
        barrera=Barrier(4,timeout=20)
        def tarea(_):
            close_old_connections()
            try:
                barrera.wait()
                return UnidadLongitudinalAlmacen.objects.create(existencia_id=existencia.pk,creado_por_id=actor.pk,presentacion="BOBINA",estado_uso="NUEVO",metraje_inicial=Decimal("305"),metraje_actual=Decimal("305")).identificador
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=4) as pool:
            codigos=list(pool.map(tarea,range(4)))
        self.assertEqual(sorted(codigos),[f"BOB-{n:05d}" for n in range(1,5)])
        existencia.refresh_from_db(); self.assertEqual(existencia.cantidad_total,Decimal("0"))
