"""Regresiones de navegación para parámetros `origen` no confiables.

No consulta MariaDB ni requiere fixtures.
"""
from django.test import SimpleTestCase

from apps.core.navigation import build_navigation_context, safe_navigation_url


class OrigenSeguroNavigationTests(SimpleTestCase):
    def test_origen_url_externa_desaparece_de_canonical(self):
        url = "/proyectos/requisiciones/1/?embed=1&origen=https%3A%2F%2Fexterno.invalid%2Frobo"
        resultado = build_navigation_context(
            module="proyectos", section="requisiciones", title="RMV-1",
            canonical_url=url,
        )
        self.assertEqual(resultado["canonicalUrl"], "/proyectos/requisiciones/1/?embed=1")
        self.assertNotIn("externo.invalid", str(resultado))

    def test_valores_peligrosos_no_persisten(self):
        invalidos = (
            "https://externo.invalid/robo", "//externo.invalid", "javascript:alert(1)",
            "../fuera", "origen.con.dominio", "origen\\malicioso", "a" * 65,
        )
        for valor in invalidos:
            with self.subTest(valor=valor):
                from urllib.parse import urlencode
                original = "/proyectos/visitas/1/?" + urlencode({"embed": "1", "origen": valor})
                self.assertEqual(safe_navigation_url(original), "/proyectos/visitas/1/?embed=1")

    def test_origenes_internos_se_conservan(self):
        for valor in ("aceptadas", "proyectos_aprobadas", "direccion_programacion", "ajuste-cliente"):
            with self.subTest(valor=valor):
                url = "/proyectos/visitas/1/?embed=1&origen=" + valor
                self.assertEqual(safe_navigation_url(url), url)

    def test_parametros_no_relacionados_se_conservan(self):
        resultado = safe_navigation_url(
            "/ventas/?embed=1&q=cable&origen=aceptadas&token=secreto"
        )
        self.assertEqual(resultado, "/ventas/?embed=1&q=cable&origen=aceptadas")
