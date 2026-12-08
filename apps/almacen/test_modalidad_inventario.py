from decimal import Decimal
import uuid
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from .models import (ProductoAlmacen, CategoriaAlmacen, UnidadMedidaAlmacen, AlmacenFisico,
                     UbicacionAlmacen, ExistenciaAlmacen, PlanInventarioLongitudinal,
                     UnidadLongitudinalAlmacen, RegularizacionLongitudinalAlmacen)
from .forms import ProductoAlmacenForm
from .services.inventario_longitudinal_preparatorio import registrar_unidad
from .services.captura_longitudinal import guardar_medicion


class ModalidadInventarioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_superuser(username="modalidad-admin", password="solo-pruebas")
        cls.cat = CategoriaAlmacen.objects.create(nombre="Categoría mixta")
        cls.um = UnidadMedidaAlmacen.objects.get_or_create(clave="M", defaults={"nombre":"Metro"})[0]
        cls.almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Trasero")
        cls.ubicacion = UbicacionAlmacen.objects.create(almacen=cls.almacen, nombre="Espacio pruebas")
        cls.conv = ProductoAlmacen.objects.create(codigo="MOD-001", nombre="Aceitera", categoria=cls.cat, unidad=cls.um, tipo_control="CONSUMIBLE")
        cls.long = ProductoAlmacen.objects.create(codigo="MOD-002", nombre="Cable", categoria=cls.cat, unidad=cls.um, modalidad_inventario="LONGITUDINAL", tipo_control="CONSUMIBLE")
        cls.saldo = ExistenciaAlmacen.objects.create(producto=cls.long, ubicacion=cls.ubicacion, cantidad_total=Decimal("2"))

    def alta(self, producto):
        return registrar_unidad(producto_id=producto.pk, usuario=self.actor, estado="PEDACERIA", metraje="10", ubicacion_id=self.ubicacion.pk, motivo="Prueba", clave=uuid.uuid4())

    def test_convencional_por_defecto_aun_con_unidad_metro(self):
        self.assertFalse(self.conv.es_longitudinal)
        self.client.force_login(self.actor)
        r = self.client.get(reverse("almacen:producto_detail", args=[self.conv.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'id="altaLongitudinalModal"')
        self.assertNotContains(r, 'id="unidadesLongTitulo"')
        self.assertNotContains(r, 'data-alta-longitudinal')

    def test_longitudinal_visible_sin_medicion(self):
        self.client.force_login(self.actor)
        r = self.client.get(reverse("almacen:producto_detail", args=[self.long.pk]))
        self.assertContains(r, 'id="altaLongitudinalModal"')
        self.assertContains(r, 'id="unidadesLongTitulo"')
        self.assertFalse(self.long.control_longitudinal)

    def test_acceso_directo_convencional_bloqueado(self):
        self.client.force_login(self.actor)
        for nombre in ("alta_longitudinal_preparatoria", "medicion_longitudinal", "preparar_inventario_longitudinal", "unidades_longitudinales"):
            url = reverse("almacen:"+nombre, args=[self.conv.pk])
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(reverse("almacen:alta_longitudinal_preparatoria",args=[self.conv.pk]),{}).status_code,404)
        with self.assertRaises(ValidationError): self.alta(self.conv)
        with self.assertRaises(ValidationError):
            guardar_medicion(producto_id=self.conv.pk, usuario=self.actor, clave=uuid.uuid4(), justificacion="Prueba", filas=[{"estado":"PEDACERIA", "metraje":"10", "ubicacion_id":self.ubicacion.pk}])
        self.assertFalse(PlanInventarioLongitudinal.objects.exists())
        self.assertFalse(RegularizacionLongitudinalAlmacen.objects.exists())

    def test_formulario_clasifica_y_preserva_si_omitido(self):
        datos = {"nombre":self.conv.nombre,"categoria":self.cat.pk,"unidad":self.um.pk,"tipo_control":"CONSUMIBLE","stock_minimo":"0","dias_alerta_caducidad":"30","meses_alerta_obsolescencia":"12","estado_uso":"NUEVO","activo":"on","modalidad_inventario":"LONGITUDINAL"}
        form = ProductoAlmacenForm(datos, instance=self.conv)
        self.assertTrue(form.is_valid(), form.errors)
        form.save(); self.conv.refresh_from_db(); self.assertTrue(self.conv.es_longitudinal)
        datos.pop("modalidad_inventario")
        form=ProductoAlmacenForm(datos, instance=self.conv)
        self.assertTrue(form.is_valid(), form.errors); form.save()
        self.conv.refresh_from_db(); self.assertTrue(self.conv.es_longitudinal)

    def test_protege_historial_y_saldo(self):
        u,_ = self.alta(self.long)
        self.long.modalidad_inventario = "CONVENCIONAL"
        with self.assertRaises(ValidationError): self.long.save()
        self.long.refresh_from_db(); self.assertTrue(self.long.es_longitudinal)
        self.saldo.refresh_from_db(); self.assertEqual(self.saldo.cantidad_total,Decimal("2"))
        self.assertEqual(u.metraje_actual,Decimal("10"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductoAlmacen.objects.filter(pk=self.long.pk).update(modalidad_inventario="INVALIDO")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductoAlmacen.objects.filter(pk=self.long.pk).update(control_longitudinal=True)
