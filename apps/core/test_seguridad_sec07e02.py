from pathlib import Path
from django.conf import settings
from django.test import SimpleTestCase


class SeguridadXSSSEC07E02Tests(SimpleTestCase):
    def setUp(self):
        root = Path(settings.BASE_DIR)
        self.js = (root / "static/js/modules/ventas/cotizador.js").read_text(encoding="utf-8")
        self.template = (root / "templates/ventas/cotizaciones/detail.html").read_text(encoding="utf-8")

    def test_producto_arrastrado_usa_texto(self):
        bloque = self.js.split("function crearGhost(handle, event) {", 1)[1].split("function moverGhost", 1)[0]
        self.assertIn("etiqueta.textContent = nombreProducto;", bloque)
        self.assertIn("nuevoGhost.append(icono, etiqueta);", bloque)
        self.assertNotIn("innerHTML", bloque)
        self.assertNotIn("insertAdjacentHTML", bloque)

    def test_partida_arrastrada_usa_texto(self):
        bloque = self.js.split("function crearGhostFila(fila, event) {", 1)[1].split("function crearPlaceholderFila", 1)[0]
        self.assertIn("etiqueta.textContent = `Partida ${textoNumero}`;", bloque)
        self.assertIn("detalle.textContent = textoDescripcion;", bloque)
        self.assertIn("nuevoGhost.append(icono, etiqueta, detalle);", bloque)
        self.assertNotIn("innerHTML", bloque)
        self.assertNotIn("insertAdjacentHTML", bloque)

    def test_version_estatica_actualizada(self):
        self.assertIn("cotizador.js' %}?v=sec07e02-1", self.template)
        self.assertNotIn("cotizador.js' %}?v=reordenar-guardado-3", self.template)
