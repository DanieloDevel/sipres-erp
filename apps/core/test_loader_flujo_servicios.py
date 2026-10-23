from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class LoaderFlujoServiciosTests(SimpleTestCase):
    def leer(self, ruta):
        return (Path(settings.BASE_DIR) / ruta).read_text(encoding="utf-8")

    def test_controlador_retrasa_valida_y_previene_doble_envio(self):
        codigo = self.leer("static/js/base/loader.js")
        self.assertIn("const RETRASO_PREDETERMINADO = 250", codigo)
        self.assertIn("evento.defaultPrevented", codigo)
        self.assertIn("formulario.checkValidity()", codigo)
        self.assertIn('sipresSubmitting === "true"', codigo)
        self.assertIn('window.addEventListener("pageshow", resetLoader)', codigo)
        self.assertNotIn('document.querySelectorAll("form[data-loader=', codigo)

    def test_confirmacion_controla_el_submit_antes_del_loader(self):
        codigo = self.leer("static/js/base/sipres-modal.js")
        bloque_submit = codigo[codigo.index('document.addEventListener("submit"'):]
        self.assertIn("}, true);", bloque_submit)
        self.assertIn("formulario.requestSubmit", bloque_submit)
        self.assertNotIn("SiPREsLoader?.show", bloque_submit)

    def test_ajax_alta_producto_siempre_libera_loader(self):
        codigo = self.leer(
            "static/js/modules/almacen/alta_producto_requisicion.js"
        )
        self.assertIn("const loaderToken = window.SiPREsLoader?.show", codigo)
        self.assertIn(".finally(function ()", codigo)
        self.assertIn("window.SiPREsLoader?.hide(loaderToken)", codigo)

    def test_bases_normal_y_worktab_contienen_overlay_accesible(self):
        for ruta in ("templates/base/base.html", "templates/base/base_embed.html"):
            plantilla = self.leer(ruta)
            self.assertIn('id="sipresGlobalLoader"', plantilla)
            self.assertIn('role="status"', plantilla)
            self.assertIn('aria-live="polite"', plantilla)
            self.assertIn("js/base/loader.js", plantilla)

    def test_operaciones_representativas_tienen_mensajes_contextuales(self):
        esperados = {
            "templates/ventas/cotizaciones/form.html": "Guardando cotización",
            "templates/ventas/cotizaciones/detalle_form.html": "Guardando partida",
            "templates/proyectos/visitas/programar.html": "Guardando programación",
            "templates/proyectos/visitas/conclusion.html": "Registrando resultado",
            "templates/almacen/productos/form.html": "Guardando producto",
            "templates/almacen/existencias/entrada_manual.html": "Registrando existencias",
            "templates/almacen/requisiciones/validar_requisicion.html": "Enviando resultado",
            "templates/almacen/preparaciones/detalle.html": "Generando vale",
            "templates/almacen/preparaciones/partials/evidencias_entrega.html": "Confirmando entrega",
            "templates/almacen/devoluciones/registrar.html": "Registrando devolución",
        }
        for ruta, mensaje in esperados.items():
            with self.subTest(ruta=ruta):
                self.assertIn(mensaje, self.leer(ruta))

    def test_reduced_motion_no_reproduce_gif(self):
        estilos = self.leer("static/css/base/loader.css")
        self.assertIn("@media (prefers-reduced-motion: reduce)", estilos)
        self.assertIn(".sipres-loader-gif", estilos)
        self.assertIn("display: none", estilos)
