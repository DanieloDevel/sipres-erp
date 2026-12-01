from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.finanzas.models import LoteCatalogoSAT, RegistroCatalogoSATStaging, Prefactura
from apps.finanzas.services.unidades_prefactura import unidades_para_prefactura
from apps.finanzas.services.preparacion_vinculada import (
    normalizar_captura, guardar_preparacion, finalizar_preparacion,
)
from apps.finanzas.services.prefacturas import actualizar_prefactura_vinculada
from apps.finanzas.tests.test_condiciones_pago import PPD
from apps.finanzas.tests import test_prefacturacion_vinculada as fixture
from apps.ventas.models import UnidadSAT, CatalogoClaveSAT


class UnidadesRC1B1Tests(TestCase):
    setUp = fixture.PrefacturacionVinculadaTests.setUp
    autorizar = fixture.PrefacturacionVinculadaTests.autorizar
    clasificar = fixture.PrefacturacionVinculadaTests.clasificar

    def preparar_datos(self):
        self.autorizar()
        CatalogoClaveSAT.objects.get_or_create(clave=self.clave_sat.clave,
                                              defaults={"descripcion": "Prueba"})
        self.detalles = list(self.cotizacion.detalles.filter(activo=True))
        self.selecciones = {str(d.pk): {"clave_sat": self.clave_sat.clave,
                                        "unidad_sat": self.unidad_sat.clave}
                            for d in self.detalles}
        return dict(actor=self.facturador, cotizacion_id=self.cotizacion.pk,
                    configuracion_id=self.configuracion.pk, selecciones=self.selecciones,
                    observaciones="", version_esperada=0, condiciones_pago=PPD)

    def test_busqueda_y_captura_comparten_elegibilidad(self):
        hoy = timezone.localdate()
        self.unidad_sat.activo = False
        self.unidad_sat.save(update_fields=["activo"])
        for n, (codigo, fechas) in enumerate((
            ("MTR", {"fecha_fin_vigencia": hoy - timedelta(days=1)}),
            ("H87", {"fecha_inicio_vigencia": hoy + timedelta(days=1)}),
            ("KGM", {"valido": False}),
        ), 10):
            UnidadSAT.objects.create(clave=codigo, descripcion=codigo, activo=True)
            RegistroCatalogoSATStaging.objects.create(lote=self.lote_unidad,
                numero_fila=n, clave=codigo, descripcion=codigo, **fechas)
        UnidadSAT.objects.create(clave="LTR", descripcion="Litro", activo=True)
        self.client.force_login(self.facturador)
        url = reverse("finanzas:buscar_unidades_editor")
        self.assertEqual(set(unidades_para_prefactura().values_list("clave", flat=True)), {"E48"})
        self.assertEqual(self.client.get(url, {"q": "Serv"}).json()["sugerencia"]["habilitada"], True)
        self.assertEqual(self.client.get(url, {"q": "Mts"}).json()["sugerencia"]["habilitada"], False)
        detalles = list(self.cotizacion.detalles.filter(activo=True))
        for codigo in ("MTR", "H87", "KGM", "LTR", "ZZZ"):
            self.assertEqual(self.client.get(url, {"q": codigo}).json()["results"], [])
            with self.assertRaises(ValidationError):
                normalizar_captura(detalles, {f"unidad_{detalles[0].pk}": codigo})
        self.assertEqual(normalizar_captura(detalles, {})[str(detalles[0].pk)]["unidad_sat"], "")
        self.unidad_sat.refresh_from_db()
        self.assertFalse(self.unidad_sat.activo)

    def test_servicio_directo_y_finalizacion_revalidan(self):
        datos = self.preparar_datos()
        primero = next(iter(self.selecciones))
        self.selecciones[primero]["unidad_sat"] = "ZZZ"
        with self.assertRaises(ValidationError):
            guardar_preparacion(**datos)
        self.selecciones[primero]["unidad_sat"] = self.unidad_sat.clave
        prep = guardar_preparacion(**datos)
        self.lote_unidad.registros.update(fecha_fin_vigencia=timezone.localdate()-timedelta(days=1))
        with self.assertRaises(ValidationError):
            finalizar_preparacion(actor=self.facturador, preparacion_id=prep.pk)
        self.assertFalse(Prefactura.objects.exists())
        prep.refresh_from_db()
        self.assertIsNone(prep.prefactura_final_id)

    def test_edicion_rechaza_unidad_fuera_de_vigencia(self):
        datos = self.preparar_datos()
        prep = guardar_preparacion(**datos)
        pf = finalizar_preparacion(actor=self.facturador, preparacion_id=prep.pk)
        self.lote_unidad.registros.update(fecha_fin_vigencia=timezone.localdate()-timedelta(days=1))
        with self.assertRaises(ValidationError):
            actualizar_prefactura_vinculada(actor=self.facturador, prefactura_id=pf.pk,
                version_esperada=pf.version_contenido, configuracion_id=pf.configuracion_emisor_id,
                selecciones_fiscales=self.selecciones, observaciones="", condiciones_pago=PPD)
        original = pf.version_contenido
        pf.refresh_from_db()
        self.assertEqual(pf.version_contenido, original)
        self.assertEqual(Prefactura.objects.count(), 1)

    def test_lote_futuro_no_desplaza_vigente(self):
        futuro = LoteCatalogoSAT.objects.create(tipo=LoteCatalogoSAT.Tipo.CLAVE_UNIDAD,
            estado=LoteCatalogoSAT.Estado.PROMOVIDO, archivo="test/futuro.csv",
            nombre_archivo="futuro.csv", sha256="f"*64, origen_url="https://example.invalid/",
            version_fuente="TEST", fecha_publicacion=timezone.localdate()+timedelta(days=1),
            cargado_por=self.facturador)
        self.assertTrue(unidades_para_prefactura().filter(pk=self.unidad_sat.pk).exists())
        self.lote_unidad.estado = LoteCatalogoSAT.Estado.RECHAZADO
        self.lote_unidad.save(update_fields=["estado"])
        self.assertFalse(unidades_para_prefactura().exists())

    def test_lote_nuevo_no_reutiliza_registros_anteriores(self):
        nuevo = LoteCatalogoSAT.objects.create(tipo=LoteCatalogoSAT.Tipo.CLAVE_UNIDAD,
            estado=LoteCatalogoSAT.Estado.PROMOVIDO, archivo="test/nuevo.csv",
            nombre_archivo="nuevo.csv", sha256="e"*64, origen_url="https://example.invalid/",
            version_fuente="TEST", fecha_publicacion=timezone.localdate(),
            cargado_por=self.facturador)
        self.assertFalse(unidades_para_prefactura().filter(pk=self.unidad_sat.pk).exists())
        RegistroCatalogoSATStaging.objects.create(lote=nuevo, numero_fila=1,
            clave=self.unidad_sat.clave, descripcion="Unidad de servicio")
        self.assertTrue(unidades_para_prefactura().filter(pk=self.unidad_sat.pk).exists())
