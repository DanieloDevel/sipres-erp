from django.test import SimpleTestCase

from apps.core.navigation import build_navigation_context, embedded_navigation_url, safe_navigation_url


class NavigationContextTests(SimpleTestCase):
    def test_descarta_urls_externas_y_esquemas_peligrosos(self):
        self.assertEqual(safe_navigation_url("https://example.invalid/compras/"), "")
        self.assertEqual(safe_navigation_url("javascript:alert(1)"), "")
        self.assertEqual(safe_navigation_url("//example.invalid/compras/"), "")
        self.assertEqual(safe_navigation_url("/\\example.invalid/compras/"), "")

    def test_conserva_ruta_local_y_elimina_parametros_sensibles(self):
        self.assertEqual(
            safe_navigation_url("/ventas/expedientes/1/?embed=1&token=secreto&q=folio"),
            "/ventas/expedientes/1/?embed=1&q=folio",
        )

    def test_construye_jerarquia_funcional(self):
        result = build_navigation_context(
            module="compras", section="ordenes", title="OC-123",
            canonical_url="/compras/ordenes/3/?embed=1", tab_id="compras-ordenes",
            module_label="Compras", module_url="/compras/?embed=1",
            section_label="Órdenes", section_url="/compras/ordenes/?embed=1",
        )
        self.assertEqual(result["breadcrumbs"][1]["label"], "Órdenes")
        self.assertEqual(result["breadcrumbs"][0]["url"], "/compras/?embed=1")
        self.assertTrue(result["breadcrumbs"][-1]["current"])
        self.assertEqual(result["canonicalUrl"], "/compras/ordenes/3/?embed=1")

    def test_edicion_anidada_conserva_registro_padre(self):
        context = build_navigation_context(
            module="recursos_humanos", section="trabajadores", title="Editar",
            canonical_url="/recursos-humanos/trabajadores/42/editar/?embed=1",
            module_label="Recursos Humanos", module_url="/recursos-humanos/dashboard/",
            section_label="Trabajadores", section_url="/recursos-humanos/trabajadores/",
            parent_label="Ejemplo Trabajador", parent_url="/recursos-humanos/trabajadores/42/",
        )
        self.assertEqual(
            [item["label"] for item in context["breadcrumbs"]],
            ["Recursos Humanos", "Trabajadores", "Ejemplo Trabajador", "Editar"],
        )
        self.assertEqual(
            context["breadcrumbs"][2]["url"], "/recursos-humanos/trabajadores/42/?embed=1"
        )
        self.assertTrue(context["breadcrumbs"][-1]["current"])

    def test_url_ancestro_conserva_embed_sin_duplicarlo(self):
        self.assertEqual(embedded_navigation_url("/almacen/productos/"), "/almacen/productos/?embed=1")
        self.assertEqual(embedded_navigation_url("/almacen/productos/?embed=1"), "/almacen/productos/?embed=1")
