"""Pruebas de las pantallas de control de folios, con BD aislada de Django."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch

from apps.ventas.models import RegistroFolioCotizacion, SerieFolioCotizacion

User = get_user_model()


class PantallasFoliosTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="folios_admin_ui", email="folios-admin@example.test", password="prueba-folios-ui"
        )
        self.sin_permiso = User.objects.create_user(
            username="folios_sin_permiso_ui", password="prueba-sin-permisos"
        )

        # Estas pruebas cubren la UI; las reglas reales de elegibilidad
        # de cotizadores se prueban en responsables.py por separado.
        for ruta in (
            "apps.ventas.forms_folios.obtener_cotizadores_ventas",
            "apps.ventas.services.responsables.obtener_cotizadores_ventas",
            "apps.ventas.views_folios.obtener_cotizadores_ventas",
        ):
            parche = patch(ruta, side_effect=lambda: User.objects.filter(pk=self.admin.pk))
            parche.start()
            self.addCleanup(parche.stop)

    def test_sin_permisos_denegado_en_bandeja(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.get(reverse("ventas:folios_index"))
        self.assertEqual(respuesta.status_code, 403)

    def test_sin_permisos_denegado_en_reserva_post(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.post(reverse("ventas:folios_reservar_excel"), {
            "descripcion": "Prueba externa", "cotizador": self.sin_permiso.pk,
        })
        self.assertEqual(respuesta.status_code, 403)

    def test_bandeja_visible_y_reserva_cerrada_sin_conciliacion(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("ventas:folios_index"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Serie pendiente de configuración")
        self.assertContains(
            respuesta, "No existe una serie activa, conciliada y confirmada."
        )
        self.assertNotContains(respuesta, "Emisión de folios deshabilitada")
        respuesta = self.client.post(reverse("ventas:folios_reservar_excel"), {
            "descripcion": "Prueba", "cotizador": self.admin.pk,
        }, follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(RegistroFolioCotizacion.objects.exists())

    def test_reserva_excel_confirmacion_y_cancelacion_sin_reutilizar(self):
        SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=10001,
            ultimo_consecutivo_protegido=10000,
            conciliada=True, confirmacion_administrativa=True, activa=True,
        )
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("ventas:folios_reservar_excel"), {
            "descripcion": "Cotizacion elaborada en Excel",
            "cotizador": self.admin.pk,
            "observaciones": "Control fisico",
        })
        self.assertEqual(respuesta.status_code, 302)
        registro = RegistroFolioCotizacion.objects.get()
        self.assertEqual(registro.folio, "GDS/XAL-10001")
        self.assertEqual(registro.estado, RegistroFolioCotizacion.Estado.RESERVADO)
        self.assertEqual(registro.historial.count(), 1)
        respuesta = self.client.get(reverse("ventas:folio_detalle", args=[registro.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "GDS/XAL-10001")
        respuesta = self.client.post(reverse("ventas:folio_cancelar", args=[registro.pk]), {
            "motivo": "Cliente cancelo solicitud",
        })
        self.assertEqual(respuesta.status_code, 302)
        registro.refresh_from_db()
        self.assertEqual(registro.estado, RegistroFolioCotizacion.Estado.CANCELADO)
        self.assertEqual(registro.historial.count(), 2)
        self.assertEqual(SerieFolioCotizacion.objects.get().siguiente_consecutivo, 10002)

    def test_reserva_utilizada_no_se_puede_cancelar(self):
        SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=10001,
            ultimo_consecutivo_protegido=10000,
            conciliada=True, confirmacion_administrativa=True, activa=True,
        )
        self.client.force_login(self.admin)
        self.client.post(reverse("ventas:folios_reservar_excel"), {
            "descripcion": "Excel", "cotizador": self.admin.pk,
        })
        registro = RegistroFolioCotizacion.objects.get()
        respuesta = self.client.post(reverse("ventas:folio_marcar_utilizado", args=[registro.pk]))
        self.assertEqual(respuesta.status_code, 302)
        registro.refresh_from_db()
        self.assertEqual(registro.estado, RegistroFolioCotizacion.Estado.UTILIZADO)
        respuesta = self.client.post(reverse("ventas:folio_cancelar", args=[registro.pk]), {
            "motivo": "No permitido",
        })
        self.assertEqual(respuesta.status_code, 302)
        registro.refresh_from_db()
        self.assertEqual(registro.estado, RegistroFolioCotizacion.Estado.UTILIZADO)

    def test_corregir_datos_no_renumera_y_registra_historial(self):
        SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=10001,
            ultimo_consecutivo_protegido=10000,
            conciliada=True, confirmacion_administrativa=True, activa=True,
        )
        self.client.force_login(self.admin)
        self.client.post(reverse("ventas:folios_reservar_excel"), {
            "descripcion": "Inicial", "cotizador": self.admin.pk,
        })
        registro = RegistroFolioCotizacion.objects.get()
        respuesta = self.client.post(reverse("ventas:folio_corregir", args=[registro.pk]), {
            "descripcion": "Nueva descripcion", "cotizador": self.admin.pk,
            "observaciones": "Error de captura corregido",
        })
        self.assertEqual(respuesta.status_code, 302)
        from django.contrib.messages import get_messages
        avisos = [str(m) for m in get_messages(respuesta.wsgi_request)]
        self.assertIn(
            "Datos corregidos y registrados en el historial.",
            avisos,
            f"La vista no confirmó la corrección. Avisos: {avisos}",
        )
        registro.refresh_from_db()
        self.assertEqual(registro.descripcion, "Nueva descripcion")
        self.assertEqual(registro.folio, "GDS/XAL-10001")
        self.assertEqual(registro.historial.count(), 2)

    def test_kpi_muestra_solo_los_dos_ultimos_folios_utilizados(self):
        SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=10001,
            ultimo_consecutivo_protegido=10000,
            conciliada=True, confirmacion_administrativa=True, activa=True,
        )
        self.client.force_login(self.admin)
        utilizados = []
        for descripcion in ("Primero utilizado", "Segundo utilizado"):
            self.client.post(reverse("ventas:folios_reservar_excel"), {
                "descripcion": descripcion, "cotizador": self.admin.pk,
            })
            registro = RegistroFolioCotizacion.objects.order_by("-pk").first()
            self.client.post(reverse("ventas:folio_marcar_utilizado", args=[registro.pk]))
            utilizados.append(registro.pk)
        self.client.post(reverse("ventas:folios_reservar_excel"), {
            "descripcion": "Reserva pendiente", "cotizador": self.admin.pk,
        })

        respuesta = self.client.get(reverse("ventas:folios_index"))

        resumen = respuesta.context["ultimos_folios_utilizados"]
        self.assertEqual([item["registro"].pk for item in resumen], list(reversed(utilizados)))
        self.assertTrue(all(
            item["registro"].estado == RegistroFolioCotizacion.Estado.UTILIZADO
            for item in resumen
        ))

    def test_modal_conserva_filtros_y_muestra_cantidad_activa(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("ventas:folios_index"), {
            "q": "GDS/XAL",
            "estado": RegistroFolioCotizacion.Estado.RESERVADO,
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["cantidad_filtros_activos"], 2)
        self.assertContains(respuesta, 'id="modalFiltrosFolios"')
        self.assertContains(respuesta, 'value="GDS/XAL"')
        self.assertContains(respuesta, 'value="RESERVADO" selected')

    def test_acciones_de_escritura_rechazan_get(self):
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("ventas:folio_cancelar", args=[123])).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse("ventas:folio_marcar_utilizado", args=[123])).status_code,
            405,
        )
        self.assertEqual(
            self.client.get(reverse("ventas:folio_corregir", args=[123])).status_code,
            405,
        )

    def test_conciliacion_requiere_permiso_especifico(self):
        self.client.force_login(self.sin_permiso)
        self.assertEqual(
            self.client.get(reverse("ventas:folios_conciliar")).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("ventas:folios_conciliar"), {}).status_code,
            403,
        )

    def test_diagnostico_no_crea_serie(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("ventas:folios_conciliar"), {
            "clave": "DEMO_XAL",
            "serie_codigo": "DEMO",
            "sucursal": "XAL",
            "prefijo": "DEMO/XAL-",
            "ancho_numerico": 5,
            "ultimo_consecutivo_protegido": 120,
            "observaciones": "Libreta ficticia revisada",
            "accion": "diagnosticar",
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "DEMO/XAL-00121")
        self.assertFalse(SerieFolioCotizacion.objects.exists())

    def test_confirmacion_explicita_crea_serie_con_corte(self):
        self.client.force_login(self.admin)
        datos = {
            "clave": "DEMO_XAL",
            "serie_codigo": "DEMO",
            "sucursal": "XAL",
            "prefijo": "DEMO/XAL-",
            "ancho_numerico": 5,
            "ultimo_consecutivo_protegido": 120,
            "observaciones": "Libreta ficticia revisada por administración",
            "accion": "confirmar",
        }
        respuesta = self.client.post(reverse("ventas:folios_conciliar"), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(SerieFolioCotizacion.objects.exists())

        datos["confirmacion"] = "on"
        respuesta = self.client.post(reverse("ventas:folios_conciliar"), datos)
        self.assertEqual(respuesta.status_code, 302)
        serie = SerieFolioCotizacion.objects.get(clave="DEMO_XAL")
        self.assertEqual(serie.ultimo_consecutivo_protegido, 120)
        self.assertEqual(serie.siguiente_consecutivo, 121)
        self.assertTrue(serie.confirmacion_administrativa)
        self.assertTrue(serie.conciliada)
