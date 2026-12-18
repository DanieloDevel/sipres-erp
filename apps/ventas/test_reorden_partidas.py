from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.ventas.models import Cliente, Cotizacion, CotizacionDetalle, ExpedienteServicio
from apps.ventas.services.orden_partidas import (
    normalizar_unidad_agrupacion,
    reordenar_cotizacion_por_unidad,
)


class ReordenPartidasCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor = get_user_model().objects.create_superuser(
            username="editor-orden-partidas", password="prueba"
        )
        cls.sin_permiso = get_user_model().objects.create_user(
            username="sin-permiso-orden", password="prueba"
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente orden estable")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba de orden de partidas",
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cliente,
            expediente=expediente,
            asunto="Orden por unidades",
            creada_por=cls.editor,
        )

    def crear_partidas(self, unidades, tipos=None):
        tipos = tipos or [CotizacionDetalle.TipoConcepto.MATERIAL] * len(unidades)
        detalles = []
        for numero, (unidad, tipo) in enumerate(zip(unidades, tipos), start=1):
            detalles.append(
                CotizacionDetalle.objects.create(
                    cotizacion=self.cotizacion,
                    partida=numero,
                    tipo=tipo,
                    descripcion=f"Concepto {numero}",
                    unidad=unidad,
                    cantidad=Decimal(f"{numero}.00"),
                    costo_unitario=Decimal("10.00"),
                    precio_unitario=Decimal("15.00"),
                    importe=Decimal(f"{numero * 15}.00"),
                )
            )
        return detalles

    def orden_descripciones(self):
        return list(
            self.cotizacion.detalles.filter(activo=True)
            .order_by("partida", "pk")
            .values_list("descripcion", flat=True)
        )

    def test_agrupa_equivalencias_establemente_y_deja_servicios_al_final(self):
        unidades = ["SERV", "Pieza", "MTS", "Metro", "PZA", "KG", "SERVICIO", "kg"]
        tipos = [
            CotizacionDetalle.TipoConcepto.SERVICIO,
            CotizacionDetalle.TipoConcepto.MATERIAL,
            CotizacionDetalle.TipoConcepto.MATERIAL,
            CotizacionDetalle.TipoConcepto.MATERIAL,
            CotizacionDetalle.TipoConcepto.MATERIAL,
            CotizacionDetalle.TipoConcepto.MATERIAL,
            CotizacionDetalle.TipoConcepto.OTRO,
            CotizacionDetalle.TipoConcepto.MATERIAL,
        ]
        self.crear_partidas(unidades, tipos)

        resultado = reordenar_cotizacion_por_unidad(self.cotizacion.pk)

        self.assertTrue(resultado.modificado)
        self.assertEqual(
            self.orden_descripciones(),
            ["Concepto 2", "Concepto 5", "Concepto 3", "Concepto 4", "Concepto 6", "Concepto 8", "Concepto 1", "Concepto 7"],
        )
        self.assertEqual(
            list(self.cotizacion.detalles.order_by("partida").values_list("partida", flat=True)),
            list(range(1, 9)),
        )

    def test_no_altera_importes_y_segundo_reorden_es_idempotente(self):
        detalles = self.crear_partidas(["MTS", "PZA", "Metro", "SERV"])
        valores_antes = {
            detalle.pk: (detalle.cantidad, detalle.costo_unitario, detalle.precio_unitario, detalle.importe)
            for detalle in detalles
        }

        primero = reordenar_cotizacion_por_unidad(self.cotizacion.pk)
        segundo = reordenar_cotizacion_por_unidad(self.cotizacion.pk)

        self.assertTrue(primero.modificado)
        self.assertFalse(segundo.modificado)
        for detalle in self.cotizacion.detalles.all():
            self.assertEqual(
                (detalle.cantidad, detalle.costo_unitario, detalle.precio_unitario, detalle.importe),
                valores_antes[detalle.pk],
            )

    def test_normaliza_solo_equivalencias_conocidas(self):
        self.assertEqual(normalizar_unidad_agrupacion("Piezas"), "PZA")
        self.assertEqual(normalizar_unidad_agrupacion("metros"), "MTS")
        self.assertEqual(normalizar_unidad_agrupacion("Servicio"), "SERV")
        self.assertEqual(normalizar_unidad_agrupacion("Caja"), "CAJA")

    def test_endpoint_persiste_orden_y_rechaza_usuario_sin_permiso(self):
        self.crear_partidas(["SERV", "PZA", "MTS", "Pieza"])
        url = reverse("ventas:cotizacion_reordenar_detalles", args=[self.cotizacion.pk])
        self.client.force_login(self.editor)
        respuesta = self.client.post(
            url,
            data=json.dumps({"modo": "agrupar_unidades"}),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()["modificado"])
        self.assertEqual(self.orden_descripciones(), ["Concepto 2", "Concepto 4", "Concepto 3", "Concepto 1"])

        self.client.force_login(self.sin_permiso)
        self.assertEqual(
            self.client.post(url, data=json.dumps({"modo": "agrupar_unidades"}), content_type="application/json").status_code,
            403,
        )

    def test_cotizacion_bloqueada_no_se_reordena(self):
        self.crear_partidas(["SERV", "PZA"])
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.APROBADA
        self.cotizacion.save(update_fields=["estado", "actualizado_en"])
        self.client.force_login(self.editor)
        respuesta = self.client.post(
            reverse("ventas:cotizacion_reordenar_detalles", args=[self.cotizacion.pk]),
            data=json.dumps({"modo": "agrupar_unidades"}),
            content_type="application/json",
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.orden_descripciones(), ["Concepto 1", "Concepto 2"])

    def test_pdf_consume_el_orden_persistido_por_partida(self):
        self.crear_partidas(["SERV", "PZA", "MTS", "Pieza"])
        reordenar_cotizacion_por_unidad(self.cotizacion.pk)
        detalles_pdf = list(
            self.cotizacion.detalles.filter(activo=True).order_by("partida", "id")
        )
        self.assertEqual(
            [detalle.descripcion for detalle in detalles_pdf],
            ["Concepto 2", "Concepto 4", "Concepto 3", "Concepto 1"],
        )
