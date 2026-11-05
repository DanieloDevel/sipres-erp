from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from apps.almacen.services.imagenes_productos import (
    asignar_referencias_visuales,
    resolver_referencia_visual_material,
)
from apps.ventas.views_media import _puede_ver_imagen


def _producto(url=""):
    return SimpleNamespace(
        imagen=SimpleNamespace(name="imagen.png") if url else None,
        imagen_url_protegida=url,
    )


def _detalle(url=""):
    cotizacion_detalle = SimpleNamespace(imagen_cotizacion_url_protegida=url)
    return SimpleNamespace(cotizacion_detalle=cotizacion_detalle)


class ReferenciasVisualesMaterialTests(TestCase):
    def test_producto_exacto_tiene_prioridad_sobre_cotizacion(self):
        validacion = SimpleNamespace(
            detalle_requisicion=_detalle("/cotizacion.png"),
            producto_exacto=_producto("/almacen.png"),
            producto_alternativo=None,
        )
        referencia = resolver_referencia_visual_material(validacion)
        self.assertEqual(referencia.imagen_principal_url, "/almacen.png")
        self.assertEqual(referencia.imagen_cotizacion_url, "/cotizacion.png")
        self.assertEqual(referencia.imagen_principal_fuente, "Producto de Almacén")

    def test_producto_sin_imagen_usa_partida_exacta_de_cotizacion(self):
        validacion = SimpleNamespace(
            detalle_requisicion=_detalle("/manual.png"),
            producto_exacto=_producto(),
            producto_alternativo=None,
        )
        referencia = resolver_referencia_visual_material(validacion)
        self.assertEqual(referencia.imagen_principal_url, "/manual.png")
        self.assertEqual(referencia.imagen_principal_fuente, "Partida de cotización")

    def test_partida_descriptiva_conserva_imagen_original(self):
        partida = SimpleNamespace(
            validacion_origen=SimpleNamespace(
                detalle_requisicion=_detalle("/concepto-manual.png"),
                producto_exacto=None,
                producto_alternativo=None,
            ),
            producto=None,
        )
        self.assertEqual(
            resolver_referencia_visual_material(partida).imagen_principal_url,
            "/concepto-manual.png",
        )

    def test_alternativa_permanece_separada_de_material_solicitado(self):
        validacion = SimpleNamespace(
            detalle_requisicion=_detalle("/solicitado.png"),
            producto_exacto=None,
            producto_alternativo=_producto("/alternativa.png"),
        )
        referencia = resolver_referencia_visual_material(validacion)
        self.assertEqual(referencia.imagen_principal_url, "/solicitado.png")
        self.assertEqual(referencia.imagen_alternativa_url, "/alternativa.png")

    def test_alternativa_rechazada_no_sustituye_imagen_solicitada(self):
        validacion = SimpleNamespace(
            detalle_requisicion=_detalle("/original.png"),
            producto_exacto=None,
            producto_alternativo=_producto("/rechazada.png"),
            decision_proyectos="COMPRAR_SOLICITADO",
        )
        referencia = resolver_referencia_visual_material(validacion)
        self.assertEqual(referencia.imagen_principal_url, "/original.png")
        self.assertEqual(referencia.imagen_alternativa_url, "/rechazada.png")

    def test_usa_version_exacta_vinculada_y_no_otra_del_expediente(self):
        partida_v1 = SimpleNamespace(
            validacion_origen=SimpleNamespace(
                detalle_requisicion=_detalle("/version-1.png"),
                producto_exacto=None,
                producto_alternativo=None,
            ),
            producto=None,
        )
        partida_v2 = SimpleNamespace(
            validacion_origen=SimpleNamespace(
                detalle_requisicion=_detalle("/version-2.png"),
                producto_exacto=None,
                producto_alternativo=None,
            ),
            producto=None,
        )
        self.assertEqual(
            resolver_referencia_visual_material(partida_v2).imagen_principal_url,
            "/version-2.png",
        )
        self.assertNotEqual(
            resolver_referencia_visual_material(partida_v1).imagen_principal_url,
            resolver_referencia_visual_material(partida_v2).imagen_principal_url,
        )

    def test_reabastecimiento_no_busca_cotizaciones_anteriores(self):
        partida = SimpleNamespace(
            validacion_origen=None,
            producto=_producto("/catalogo-almacen.png"),
        )
        referencia = resolver_referencia_visual_material(partida)
        self.assertEqual(referencia.imagen_principal_url, "/catalogo-almacen.png")
        self.assertEqual(referencia.imagen_cotizacion_url, "")

    def test_sin_fuentes_devuelve_placeholder_logico(self):
        partida = SimpleNamespace(validacion_origen=None, producto=None)
        referencia = resolver_referencia_visual_material(partida)
        self.assertFalse(referencia.tiene_imagen)
        self.assertEqual(referencia.imagen_principal_url, "")

    def test_resolucion_agrupada_no_realiza_consultas_ni_escrituras(self):
        objetos = [SimpleNamespace(validacion_origen=None, producto=None) for _ in range(16)]
        with self.assertNumQueries(0):
            asignar_referencias_visuales(objetos)
        self.assertTrue(all(hasattr(item, "referencia_visual") for item in objetos))

    def test_tres_partidas_con_fuentes_distintas_conservan_datos_operativos(self):
        objetos = [
            SimpleNamespace(
                validacion_origen=None, producto=_producto("/almacen.png"),
                cantidad_solicitada=4, destino="SERVICIO",
            ),
            SimpleNamespace(
                validacion_origen=SimpleNamespace(
                    detalle_requisicion=_detalle("/cotizacion.png"),
                    producto_exacto=_producto(), producto_alternativo=None,
                ),
                producto=None, cantidad_solicitada=24, destino="SERVICIO",
            ),
            SimpleNamespace(
                validacion_origen=SimpleNamespace(
                    detalle_requisicion=_detalle("/manual.png"),
                    producto_exacto=None, producto_alternativo=None,
                ),
                producto=None, cantidad_solicitada=40, destino="SERVICIO",
            ),
        ]
        originales = [(item.cantidad_solicitada, item.destino) for item in objetos]
        asignar_referencias_visuales(objetos)
        self.assertEqual(
            [item.referencia_visual.imagen_principal_url for item in objetos],
            ["/almacen.png", "/cotizacion.png", "/manual.png"],
        )
        self.assertEqual(
            [(item.cantidad_solicitada, item.destino) for item in objetos],
            originales,
        )

    @patch("apps.ventas.views_media.usuario_tiene_permiso")
    def test_usuario_exclusivo_compras_puede_leer_imagen(self, permiso):
        permiso.side_effect = lambda user, modulo, accion: (
            modulo == "COMPRAS" and accion == "ver"
        )
        self.assertTrue(_puede_ver_imagen(SimpleNamespace(is_authenticated=True)))

    @patch("apps.ventas.views_media.usuario_tiene_permiso", return_value=False)
    def test_usuario_sin_autorizacion_no_puede_leer_imagen(self, _permiso):
        self.assertFalse(_puede_ver_imagen(SimpleNamespace(is_authenticated=True)))
