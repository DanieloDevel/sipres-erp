from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.ventas.models import (
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    ProductoCotizable,
    RevisionPropuestaSiteSurvey,
    SiteSurveyEntrada,
)
from apps.ventas.services.propuestas_site_survey import presentar_propuestas
from apps.ventas.views import (
    construir_sugerencias_desde_site_survey,
    detectar_cantidad_unidad_texto,
)


class PropuestasSiteSurveyCotizacionTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="admin-propuestas-site-survey",
            email="admin-propuestas@example.com",
            password="prueba",
        )
        self.sin_permiso = get_user_model().objects.create_user(
            username="sin-permiso-propuestas", password="prueba"
        )
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente propuestas")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio con propuestas",
            requiere_site_survey=False,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente,
            expediente=self.expediente,
            creada_por=self.usuario,
            estado=Cotizacion.EstadoCotizacion.BORRADOR,
        )
        self.site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="pruebas-propuestas",
            folio_externo="SS-PROP-001",
            titulo_proyecto="Proyecto de propuestas",
            cliente_nombre="Cliente propuestas",
            cliente_direccion="Sitio de prueba",
            cliente_vinculado=self.cliente,
            expediente=self.expediente,
            cotizacion=self.cotizacion,
            materiales_sugeridos="2 PZA Switch Hikvision DS-3E1505P-EI/M\n10 M Cable UTP Cat6",
            estado=SiteSurveyEntrada.Estado.COTIZACION_GENERADA,
        )
        self.client.force_login(self.usuario)

    def _propuestas(self, cotizacion=None):
        cotizacion = cotizacion or self.cotizacion
        return presentar_propuestas(
            site_survey=self.site_survey,
            cotizacion=cotizacion,
            sugerencias=construir_sugerencias_desde_site_survey(self.site_survey),
        )

    def _post_individual(self, propuesta, cotizacion=None):
        cotizacion = cotizacion or self.cotizacion
        return self.client.post(
            reverse(
                "ventas:site_survey_agregar_sugerencia_cotizacion",
                args=[self.site_survey.pk],
            ),
            {"clave": propuesta["clave"], "cotizacion_id": cotizacion.pk},
        )

    def test_incorporacion_individual_es_idempotente_y_conserva_datos(self):
        propuesta = self._propuestas()[0]
        self.assertEqual(self._post_individual(propuesta).status_code, 302)
        self.assertEqual(self._post_individual(propuesta).status_code, 302)

        detalles = self.cotizacion.detalles.filter(
            descripcion_original_site_survey=propuesta["texto_original"]
        )
        self.assertEqual(detalles.count(), 1)
        detalle = detalles.get()
        self.assertEqual(detalle.cantidad, propuesta["cantidad"])
        self.assertEqual(detalle.unidad, propuesta["unidad"])
        self.assertEqual(
            RevisionPropuestaSiteSurvey.objects.get(clave=propuesta["clave"]).estado,
            RevisionPropuestaSiteSurvey.Estado.INCORPORADA,
        )

    def test_eliminar_partida_libera_propuesta_y_permite_reincorporarla(self):
        propuesta = self._propuestas()[0]
        self._post_individual(propuesta)
        revision = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=self.cotizacion,
            clave=propuesta["clave"],
        )
        detalle_anterior_id = revision.detalle_id

        respuesta = self.client.post(
            reverse("ventas:cotizacion_detalle_delete", args=[detalle_anterior_id])
        )
        self.assertEqual(respuesta.status_code, 302)
        revision.refresh_from_db()
        self.assertEqual(revision.estado, RevisionPropuestaSiteSurvey.Estado.PENDIENTE)
        self.assertIsNone(revision.detalle_id)
        self.assertTrue(self._propuestas()[0]["pendiente"])

        self._post_individual(self._propuestas()[0])
        revision.refresh_from_db()
        self.assertEqual(revision.estado, RevisionPropuestaSiteSurvey.Estado.INCORPORADA)
        self.assertNotEqual(revision.detalle_id, detalle_anterior_id)
        self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 1)

    def test_ciclo_incorporar_eliminar_es_repetible_sin_duplicados_activos(self):
        propuesta = self._propuestas()[0]
        for _ in range(3):
            self._post_individual(self._propuestas()[0])
            revision = RevisionPropuestaSiteSurvey.objects.get(
                cotizacion=self.cotizacion,
                clave=propuesta["clave"],
            )
            self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 1)
            self.client.post(
                reverse("ventas:cotizacion_detalle_delete", args=[revision.detalle_id])
            )
            revision.refresh_from_db()
            self.assertEqual(revision.estado, RevisionPropuestaSiteSurvey.Estado.PENDIENTE)
            self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 0)

    def test_incorporacion_masiva_reincorpora_partida_eliminada(self):
        primera = self._propuestas()[0]
        self._post_individual(primera)
        revision = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=self.cotizacion,
            clave=primera["clave"],
        )
        self.client.post(
            reverse("ventas:cotizacion_detalle_delete", args=[revision.detalle_id])
        )
        self.client.post(
            reverse(
                "ventas:site_survey_agregar_sugerencias_masivas",
                args=[self.site_survey.pk],
            ),
            {
                "accion": "seleccionadas",
                "claves": [primera["clave"]],
                "cotizacion_id": self.cotizacion.pk,
            },
        )
        revision.refresh_from_db()
        self.assertEqual(revision.estado, RevisionPropuestaSiteSurvey.Estado.INCORPORADA)
        self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 1)

    def test_eliminar_varias_partidas_libera_solo_sus_propuestas(self):
        primera, segunda = self._propuestas()
        self._post_individual(primera)
        self._post_individual(segunda)
        revisiones = list(
            RevisionPropuestaSiteSurvey.objects.filter(cotizacion=self.cotizacion)
        )
        for revision in revisiones:
            self.client.post(
                reverse("ventas:cotizacion_detalle_delete", args=[revision.detalle_id])
            )
        self.assertEqual(
            RevisionPropuestaSiteSurvey.objects.filter(
                cotizacion=self.cotizacion,
                estado=RevisionPropuestaSiteSurvey.Estado.PENDIENTE,
            ).count(),
            2,
        )
        self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 0)

    def test_eliminar_incorporada_no_recupera_propuesta_descartada(self):
        primera, segunda = self._propuestas()
        self._post_individual(primera)
        self.client.post(
            reverse(
                "ventas:site_survey_completar_revision_propuestas",
                args=[self.site_survey.pk],
            ),
            {"cotizacion_id": self.cotizacion.pk, "confirmar_descarte": "1"},
        )
        incorporada = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=self.cotizacion,
            clave=primera["clave"],
        )
        descartada = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=self.cotizacion,
            clave=segunda["clave"],
        )
        self.client.post(
            reverse("ventas:cotizacion_detalle_delete", args=[incorporada.detalle_id])
        )
        descartada.refresh_from_db()
        self.assertEqual(descartada.estado, RevisionPropuestaSiteSurvey.Estado.DESCARTADA)

    def test_revision_incorporada_con_detalle_inactivo_se_presenta_pendiente(self):
        propuesta = self._propuestas()[0]
        self._post_individual(propuesta)
        revision = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=self.cotizacion,
            clave=propuesta["clave"],
        )
        revision.detalle.__class__.objects.filter(pk=revision.detalle_id).update(activo=False)
        presentada = self._propuestas()[0]
        self.assertTrue(presentada["pendiente"])
        self.assertFalse(presentada["agregada"])

    def test_misma_descripcion_con_cantidades_distintas_no_se_confunde(self):
        CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            cantidad=1,
            unidad="PZA",
            descripcion="Conector de red",
            descripcion_original_site_survey="Conector de red",
        )
        sugerencias = [
            {
                "texto_original": "Conector de red",
                "texto": "Conector de red",
                "cantidad": 1,
                "unidad": "PZA",
                "tipo_detectado": "MATERIAL",
            },
            {
                "texto_original": "Conector de red",
                "texto": "Conector de red",
                "cantidad": 2,
                "unidad": "PZA",
                "tipo_detectado": "MATERIAL",
            },
        ]
        presentadas = presentar_propuestas(
            site_survey=self.site_survey,
            cotizacion=self.cotizacion,
            sugerencias=sugerencias,
        )
        self.assertTrue(presentadas[0]["agregada"])
        self.assertTrue(presentadas[1]["pendiente"])

    def test_cotizacion_bloqueada_no_permite_eliminar_partida_incorporada(self):
        propuesta = self._propuestas()[0]
        self._post_individual(propuesta)
        revision = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=self.cotizacion,
            clave=propuesta["clave"],
        )
        detalle_id = revision.detalle_id
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS
        self.cotizacion.save(update_fields=["estado"])
        self.client.post(reverse("ventas:cotizacion_detalle_delete", args=[detalle_id]))
        revision.refresh_from_db()
        self.assertEqual(revision.estado, RevisionPropuestaSiteSurvey.Estado.INCORPORADA)
        self.assertTrue(self.cotizacion.detalles.filter(pk=detalle_id).exists())

    def test_agregar_seleccionadas_y_todas_solo_incorpora_pendientes(self):
        primera, segunda = self._propuestas()
        url = reverse(
            "ventas:site_survey_agregar_sugerencias_masivas",
            args=[self.site_survey.pk],
        )
        self.client.post(
            url,
            {
                "accion": "seleccionadas",
                "claves": [primera["clave"]],
                "cotizacion_id": self.cotizacion.pk,
            },
        )
        self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 1)
        self.client.post(
            url, {"accion": "todas", "cotizacion_id": self.cotizacion.pk}
        )
        self.client.post(
            url, {"accion": "todas", "cotizacion_id": self.cotizacion.pk}
        )
        self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 2)
        self.assertEqual(
            RevisionPropuestaSiteSurvey.objects.filter(
                cotizacion=self.cotizacion,
                estado=RevisionPropuestaSiteSurvey.Estado.INCORPORADA,
            ).count(),
            2,
        )

    def test_descarte_confirmado_persiste_y_recarga_no_reabre_modal(self):
        respuesta = self.client.post(
            reverse(
                "ventas:site_survey_completar_revision_propuestas",
                args=[self.site_survey.pk],
            ),
            {"cotizacion_id": self.cotizacion.pk, "confirmar_descarte": "1"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            RevisionPropuestaSiteSurvey.objects.filter(
                cotizacion=self.cotizacion,
                estado=RevisionPropuestaSiteSurvey.Estado.DESCARTADA,
            ).count(),
            2,
        )
        detalle = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk]),
            {"embed": "1", "abrir_sugerencias": "1"},
        )
        self.assertFalse(detalle.context["abrir_modal_sugerencias"])
        self.assertEqual(detalle.context["total_pendientes_site_survey"], 0)

    def test_nueva_propuesta_reabre_solamente_por_nuevo_pendiente(self):
        self.client.post(
            reverse(
                "ventas:site_survey_completar_revision_propuestas",
                args=[self.site_survey.pk],
            ),
            {"cotizacion_id": self.cotizacion.pk, "confirmar_descarte": "1"},
        )
        self.site_survey.materiales_sugeridos += "\n1 PZA Access point Wi-Fi 6"
        self.site_survey.save(update_fields=["materiales_sugeridos", "actualizado_en"])
        detalle = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk]),
            {"embed": "1", "abrir_sugerencias": "1"},
        )
        self.assertTrue(detalle.context["abrir_modal_sugerencias"])
        pendientes = [
            item for item in detalle.context["sugerencias_site_survey"] if item["pendiente"]
        ]
        self.assertEqual(len(pendientes), 1)
        self.assertIn("Wi-Fi 6", pendientes[0]["texto"])

    def test_descartada_se_puede_recuperar_y_reabre_modal(self):
        self.client.post(
            reverse(
                "ventas:site_survey_completar_revision_propuestas",
                args=[self.site_survey.pk],
            ),
            {"cotizacion_id": self.cotizacion.pk, "confirmar_descarte": "1"},
        )
        revision = RevisionPropuestaSiteSurvey.objects.filter(
            cotizacion=self.cotizacion,
            estado=RevisionPropuestaSiteSurvey.Estado.DESCARTADA,
        ).first()
        respuesta = self.client.post(
            reverse(
                "ventas:site_survey_recuperar_propuesta",
                args=[self.site_survey.pk, revision.pk],
            ),
            {"cotizacion_id": self.cotizacion.pk},
        )
        revision.refresh_from_db()
        self.assertEqual(revision.estado, RevisionPropuestaSiteSurvey.Estado.PENDIENTE)
        self.assertIn("abrir_sugerencias=1", respuesta.url)
        detalle = self.client.get(respuesta.url)
        self.assertTrue(detalle.context["abrir_modal_sugerencias"])

    def test_estado_de_revision_es_independiente_por_version(self):
        version_dos = Cotizacion.objects.create(
            cliente=self.cliente,
            expediente=self.expediente,
            creada_por=self.usuario,
            consecutivo=self.cotizacion.consecutivo,
            version=2,
            estado=Cotizacion.EstadoCotizacion.BORRADOR,
        )
        propuesta = self._propuestas(version_dos)[0]
        self._post_individual(propuesta, version_dos)
        self.assertEqual(version_dos.detalles.filter(activo=True).count(), 1)
        self.assertEqual(self.cotizacion.detalles.filter(activo=True).count(), 0)
        self.assertTrue(
            RevisionPropuestaSiteSurvey.objects.filter(
                cotizacion=version_dos, clave=propuesta["clave"]
            ).exists()
        )

    def test_eliminar_en_una_version_no_libera_la_propuesta_de_otra(self):
        version_dos = Cotizacion.objects.create(
            cliente=self.cliente,
            expediente=self.expediente,
            creada_por=self.usuario,
            consecutivo=self.cotizacion.consecutivo,
            version=2,
            estado=Cotizacion.EstadoCotizacion.BORRADOR,
        )
        propuesta_original = self._propuestas()[0]
        propuesta_version = self._propuestas(version_dos)[0]
        self._post_individual(propuesta_original)
        self._post_individual(propuesta_version, version_dos)
        revision_original = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=self.cotizacion,
            clave=propuesta_original["clave"],
        )
        revision_version = RevisionPropuestaSiteSurvey.objects.get(
            cotizacion=version_dos,
            clave=propuesta_version["clave"],
        )

        self.client.post(
            reverse(
                "ventas:cotizacion_detalle_delete",
                args=[revision_original.detalle_id],
            )
        )
        revision_original.refresh_from_db()
        revision_version.refresh_from_db()
        self.assertEqual(revision_original.estado, RevisionPropuestaSiteSurvey.Estado.PENDIENTE)
        self.assertEqual(revision_version.estado, RevisionPropuestaSiteSurvey.Estado.INCORPORADA)
        self.assertTrue(version_dos.detalles.filter(pk=revision_version.detalle_id).exists())

    def test_usuario_sin_permiso_no_puede_modificar_propuestas(self):
        self.client.force_login(self.sin_permiso)
        propuesta = self._propuestas()[0]
        respuesta = self._post_individual(propuesta)
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(self.cotizacion.detalles.exists())
        self.assertFalse(RevisionPropuestaSiteSurvey.objects.exists())

    def test_cotizacion_bloqueada_no_incorpora(self):
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.EN_REVISION_VENTAS
        self.cotizacion.save(update_fields=["estado"])
        propuesta = self._propuestas()[0]
        self._post_individual(propuesta)
        self.assertFalse(self.cotizacion.detalles.exists())

    def test_descartar_pendientes_exige_confirmacion_explicita(self):
        respuesta = self.client.post(
            reverse("ventas:site_survey_completar_revision_propuestas", args=[self.site_survey.pk]),
            {"cotizacion_id": self.cotizacion.pk},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(RevisionPropuestaSiteSurvey.objects.exists())
        self.assertEqual(len([item for item in self._propuestas() if item["pendiente"]]), 2)

    def test_cerrar_modal_no_descarta_ninguna_sugerencia(self):
        detalle = self.client.get(reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk]))
        contenido = detalle.content.decode("utf-8")
        self.assertIn("Cerrar sin descartar", contenido)
        self.assertIn('data-bs-dismiss="modal"', contenido)
        self.assertFalse(RevisionPropuestaSiteSurvey.objects.exists())

    def test_detecta_cantidades_en_frases_operativas_sin_confundir_modelos(self):
        casos = [
            ("4 piezas de Cámara IP", 4, "PZA", "Cámara IP"),
            ("Se requieren 4 piezas de Cámara IP", 4, "PZA", "Cámara IP"),
            ("Cámara IP: 4 piezas", 4, "PZA", "Cámara IP"),
            ("10 metros de cable UTP", 10, "MTS", "cable UTP"),
            ("Instalar 3 cámaras IP", 3, "PZA", "cámaras IP"),
            ("2 cajas de conectores", 2, "CAJA", "conectores"),
            ("2,5 metros de cable UTP", 2.5, "MTS", "cable UTP"),
            ("2.5 metros de cable UTP", 2.5, "MTS", "cable UTP"),
            ("Se requieren 4 unidades de cámara IP", 4, "PZA", "cámara IP"),
        ]
        for texto, cantidad, unidad, concepto in casos:
            with self.subTest(texto=texto):
                datos = detectar_cantidad_unidad_texto(texto)
                self.assertEqual(datos["cantidad"], cantidad)
                self.assertEqual(datos["unidad"], unidad)
                self.assertEqual(datos["texto"], concepto)
                self.assertFalse(datos["requiere_confirmacion"])

        for texto in ("Switch CAT6 48V", "Cámara 4K 2.4 GHz", "Switch DS-2CD 10/100/1000"):
            with self.subTest(texto=texto):
                datos = detectar_cantidad_unidad_texto(texto)
                self.assertEqual(datos["cantidad"], 1)
                self.assertEqual(datos["texto"], texto)

    def test_propuesta_fraseada_se_incorpora_con_cantidad_reconocida(self):
        self.site_survey.materiales_sugeridos = "Se requieren 4 piezas de Cámara IP"
        self.site_survey.servicios_propuestos = ""
        self.site_survey.save(update_fields=["materiales_sugeridos", "servicios_propuestos", "actualizado_en"])
        propuesta = self._propuestas()[0]
        self.assertEqual(propuesta["cantidad"], 4)
        self._post_individual(propuesta)
        detalle = self.cotizacion.detalles.get(activo=True)
        self.assertEqual(detalle.cantidad, 4)
        self.assertEqual(detalle.unidad, "PZA")

    def test_extrae_cantidad_final_inequivoca_sin_confundir_cat6(self):
        datos = detectar_cantidad_unidad_texto(
            "Cable UTP Cat6 interior gris: 100 metros"
        )
        self.assertEqual(datos["texto"], "Cable UTP Cat6 interior gris")
        self.assertEqual(datos["cantidad"], 100)
        self.assertEqual(datos["unidad"], "MTS")
        self.assertFalse(datos["requiere_confirmacion"])
        prefijo = detectar_cantidad_unidad_texto("100 mts Cable UTP Cat6")
        self.assertEqual(prefijo["cantidad"], 100)
        self.assertEqual(prefijo["unidad"], "MTS")
        self.assertEqual(prefijo["texto"], "Cable UTP Cat6")

    def test_cantidad_estructurada_tiene_prioridad(self):
        self.site_survey.materiales_sugeridos = ""
        self.site_survey.propuestas_json = [
            {
                "nombre": "Propuesta cableado",
                "materiales": [
                    {
                        "descripcion": "Cable UTP Cat6 interior gris",
                        "cantidad": "100",
                        "unidad": "metros",
                    }
                ],
            }
        ]
        self.site_survey.save(
            update_fields=["materiales_sugeridos", "propuestas_json", "actualizado_en"]
        )
        propuesta = self._propuestas()[0]
        self.assertEqual(propuesta["cantidad"], 100)
        self.assertEqual(propuesta["unidad"], "MTS")
        self.assertEqual(propuesta["origen_cantidad"], "ESTRUCTURADO")

    def test_cantidad_sin_unidad_es_ambigua_y_agregar_todas_no_la_convierte(self):
        self.site_survey.materiales_sugeridos = "Cable UTP Cat6 interior gris: 100"
        self.site_survey.save(update_fields=["materiales_sugeridos", "actualizado_en"])
        propuesta = self._propuestas()[0]
        self.assertEqual(propuesta["cantidad"], 1)
        self.assertEqual(propuesta["unidad"], "PZA")
        self.assertTrue(propuesta["requiere_confirmacion"])
        self.client.post(
            reverse(
                "ventas:site_survey_agregar_sugerencias_masivas",
                args=[self.site_survey.pk],
            ),
            {"accion": "todas", "cotizacion_id": self.cotizacion.pk},
        )
        self.assertFalse(self.cotizacion.detalles.exists())

    def test_no_convierte_cien_metros_en_cien_bobinas_al_elegir_catalogo(self):
        self.site_survey.materiales_sugeridos = "Cable UTP Cat6 interior gris: 100 metros"
        self.site_survey.save(update_fields=["materiales_sugeridos", "actualizado_en"])
        producto = ProductoCotizable.objects.create(
            codigo_interno="CABLE-BOBINA",
            nombre="Cable UTP Cat6 interior gris",
            descripcion_cotizacion="Cable UTP Cat6 interior gris",
            unidad_cotizacion="BOBINA",
        )
        propuesta = self._propuestas()[0]
        self.client.post(
            reverse(
                "ventas:site_survey_agregar_sugerencia_cotizacion",
                args=[self.site_survey.pk],
            ),
            {
                "clave": propuesta["clave"],
                "cotizacion_id": self.cotizacion.pk,
                "producto_id": producto.pk,
                "cantidad": "100",
                "unidad": "MTS",
            },
        )
        detalle = self.cotizacion.detalles.get()
        self.assertEqual(detalle.producto_cotizable, producto)
        self.assertEqual(detalle.cantidad, 100)
        self.assertEqual(detalle.unidad, "MTS")

    def test_modal_muestra_acordeones_con_coincidencias_contraidas(self):
        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk]),
            {"embed": "1", "abrir_sugerencias": "1"},
        )
        self.assertContains(respuesta, 'data-bs-toggle="collapse"')
        self.assertContains(respuesta, "Coincidencias (")
        self.assertNotContains(respuesta, 'class="collapse show"')

    def test_partida_ya_incorporada_no_se_modifica_automaticamente(self):
        texto_original = "Cable UTP Cat6 interior gris: 100 metros"
        self.site_survey.materiales_sugeridos = texto_original
        self.site_survey.save(update_fields=["materiales_sugeridos", "actualizado_en"])
        detalle = self.cotizacion.detalles.create(
            partida=1,
            tipo="MATERIAL",
            cantidad=1,
            unidad="PZA",
            nombre_concepto="Cable UTP Cat6 interior gris",
            descripcion="Cable UTP Cat6 interior gris",
            costo_unitario=0,
            porcentaje_ganancia=35,
            descripcion_original_site_survey=texto_original,
        )
        propuesta = self._propuestas()[0]
        detalle.refresh_from_db()
        self.assertTrue(propuesta["agregada"])
        self.assertTrue(propuesta["requiere_correccion_incorporada"])
        self.assertEqual(detalle.cantidad, 1)
        self.assertEqual(detalle.unidad, "PZA")
