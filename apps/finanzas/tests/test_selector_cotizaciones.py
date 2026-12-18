"""Consulta y segundo modal de cotizaciones; no habilitan persistencia vinculada."""
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba

from django.test import TestCase
from django.urls import reverse

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
)
from apps.finanzas.models import Prefactura, PreparacionPrefacturaVinculada
from apps.finanzas.services.cotizaciones_facturables import (
    EstadoEvaluacionCotizacion,
    cotizaciones_para_seleccion_prefactura,
)
from apps.finanzas.tests.test_prefacturas import BasePrefacturaIndependiente
from apps.ventas.models import (
    Cotizacion,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    RevisionCotizacion,
)


class SelectorCotizacionesTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio para prefacturación vinculada",
            cotizador_responsable=self.actor,
            responsable_ventas=self.actor,
            creado_por=self.actor,
        )

    def crear_cotizacion(self, *, version=1, estado=None, responsable=None,
                         base=None, activo=True):
        expediente = self.expediente
        if responsable is not None and responsable != expediente.cotizador_responsable:
            expediente = ExpedienteServicio.objects.create(
                cliente=self.cliente,
                descripcion_solicitud="Servicio de otro responsable",
                cotizador_responsable=responsable,
                responsable_ventas=responsable,
                creado_por=self.actor,
            )
        estado = estado or Cotizacion.EstadoCotizacion.ACEPTADA
        campos = dict(
            expediente=expediente,
            cliente=self.cliente,
            asunto=f"Servicio institucional versión {version}",
            estado=estado,
            creada_por=self.actor,
            activo=activo,
        )

        if version == 1:
            assert base is None
            cotizacion = crear_cotizacion_con_folio_prueba(**campos)
        else:
            assert base is not None
            assert base.version == 1
            assert base.expediente_id == expediente.pk
            assert base.cliente_id == self.cliente.pk

            cotizacion = Cotizacion.objects.create(
                consecutivo=base.consecutivo,
                version=version,
                **campos,
            )
        if estado == Cotizacion.EstadoCotizacion.ACEPTADA:
            for etapa in (
                RevisionCotizacion.Etapa.PROYECTOS,
                RevisionCotizacion.Etapa.DIRECCION,
            ):
                RevisionCotizacion.objects.create(
                    cotizacion=cotizacion,
                    etapa=etapa,
                    decision=RevisionCotizacion.Decision.APROBADA,
                    ciclo=1,
                    usuario=self.actor,
                )
        return cotizacion

    def test_bandeja_unica_muestra_ambos_origenes_sin_borradores_ajenos(self):
        propia = self.crear_cotizacion()
        ajena = self.crear_cotizacion(responsable=self.otro)
        for cotizacion, actor in ((propia, self.actor), (ajena, self.otro)):
            PreparacionPrefacturaVinculada.objects.create(
                cotizacion=cotizacion, cotizacion_consecutivo=cotizacion.consecutivo,
                configuracion_emisor=self.configuracion, responsable=actor,
            )
        independiente = self.crear()
        self.client.force_login(self.actor)
        response = self.client.get(reverse("finanzas:index"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_borradores"], 2)
        self.assertContains(response, independiente.identificador_corto)
        self.assertContains(response, propia.folio_presentacion)
        self.assertNotContains(response, ajena.folio_presentacion)
        self.assertContains(response, "Preparación fiscal")
        self.assertNotContains(response, "Consultar prefacturas")

    def test_solo_muestra_cadenas_del_responsable_actual(self):
        propia = self.crear_cotizacion()
        self.crear_cotizacion(
            responsable=self.otro,
        )

        evaluaciones = cotizaciones_para_seleccion_prefactura(self.actor)

        self.assertEqual([item.cotizacion.pk for item in evaluaciones], [propia.pk])

    def test_elige_ultima_version_y_no_resucita_aceptada_reemplazada(self):
        base = self.crear_cotizacion(
            version=1,
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
        )
        ultima = self.crear_cotizacion(
            version=2,
            base=base,
            estado=Cotizacion.EstadoCotizacion.RECHAZADA,
        )
        self.assertEqual(ultima.consecutivo, base.consecutivo)

        evaluaciones = cotizaciones_para_seleccion_prefactura(self.actor)

        self.assertEqual(len(evaluaciones), 1)
        self.assertEqual(evaluaciones[0].cotizacion.pk, ultima.pk)
        self.assertEqual(evaluaciones[0].estado, EstadoEvaluacionCotizacion.NO_FACTURABLE)
        self.assertFalse(evaluaciones[0].puede_seleccionarse)

    def test_aceptada_sin_ejecucion_explica_bloqueo_operativo(self):
        self.crear_cotizacion()

        evaluacion = cotizaciones_para_seleccion_prefactura(self.actor)[0]

        self.assertEqual(evaluacion.estado, EstadoEvaluacionCotizacion.PENDIENTE_OPERACION)
        self.assertIn("requisición operativa", evaluacion.motivo)
        self.assertFalse(evaluacion.puede_iniciar_vinculacion)

    def test_aceptada_sin_trazabilidad_de_aprobaciones_no_avanza(self):
        cotizacion = self.crear_cotizacion()
        cotizacion.revisiones_autorizacion.all().delete()

        evaluacion = cotizaciones_para_seleccion_prefactura(self.actor)[0]

        self.assertEqual(evaluacion.estado, EstadoEvaluacionCotizacion.PENDIENTE_COMERCIAL)
        self.assertIn("evidencia suficiente", evaluacion.motivo)
        self.assertFalse(evaluacion.puede_seleccionarse)

    def test_trabajo_concluido_sigue_bloqueado_por_autorizacion_final(self):
        cotizacion = self.crear_cotizacion()
        requisicion = RequisicionMaterialVenta.objects.create(
            folio="RMV-TEST-12001",
            cotizacion=cotizacion,
            expediente=self.expediente,
            cliente=self.cliente,
            generada_por=self.actor,
        )
        preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=1,
            solicitada_por=self.actor,
        )
        vale = ValeSalidaAlmacen.objects.create(
            preparacion=preparacion,
            numero_salida=1,
            folio="VS-TEST-12001",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
            generado_por=self.actor,
        )
        ConclusionVisitaAlmacen.objects.create(
            vale=vale,
            resultado=ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            resumen_trabajo="Servicio concluido para diagnóstico",
            registrada_por=self.actor,
        )
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=("estado", "actualizado_en"))

        evaluacion = cotizaciones_para_seleccion_prefactura(self.actor)[0]

        self.assertEqual(
            evaluacion.estado,
            EstadoEvaluacionCotizacion.PENDIENTE_AUTORIZACION_FINAL,
        )
        self.assertFalse(evaluacion.puede_seleccionarse)
        self.assertFalse(evaluacion.puede_iniciar_vinculacion)
        self.assertIn("Dirección", evaluacion.motivo)

    def test_modal_conserva_emisor_y_no_crea_documentos(self):
        cotizacion = self.crear_cotizacion()
        self.client.force_login(self.actor)

        response = self.client.get(reverse("finanzas:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="finanzasModalSeleccionarCotizacion"')
        self.assertContains(response, "Seleccionar cotización")
        self.assertContains(response, cotizacion.folio_presentacion)
        self.assertContains(response, self.cliente.nombre_comercial)
        self.assertContains(response, "Continuar sin cotización")
        self.assertContains(response, "Preparar prefactura vinculada")
        self.assertContains(response, "Preparar prefactura vinculada")
        self.assertFalse(Prefactura.objects.exists())

    def test_usuario_sin_permiso_no_recibe_ninguno_de_los_modales(self):
        self.crear_cotizacion()
        self.client.force_login(self.sin_permiso)

        response = self.client.get(reverse("finanzas:index"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="finanzasModalNuevoEmisor"')
        self.assertNotContains(response, 'id="finanzasModalSeleccionarCotizacion"')
