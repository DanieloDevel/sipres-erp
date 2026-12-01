"""Cobertura adicional del evaluador de preparación postoperativa.

Pruebas exclusivas de SQLite temporal. No crean autorizaciones fiscales,
no timbran CFDI y no ejecutan cambios en una base institucional.
"""
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
)
from apps.proyectos.services.evaluacion_facturacion import (
    evaluar_preparacion_autorizacion,
)
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.ventas.models import (
    Cliente,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    RevisionCotizacion,
)
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


class EvaluadorPreparacionOperativaIntegralTests(TestCase):
    """Prueba caminos completos con entidades reales, sin simular conciliación."""

    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_user(
            username="proyectos-evaluador-postoperativo-test",
            password="contraseña-exclusiva-test",
        )
        cls.area = Area.objects.create(nombre="Área evaluador postoperativo TEST")
        cls.puesto = Puesto.objects.create(nombre="Puesto evaluador postoperativo TEST")
        cls.trabajador = Trabajador.objects.create(
            nombre="Técnico", apellido_paterno="Prueba", sexo=Trabajador.Sexo.MASCULINO,
            estado_cartilla_militar=Trabajador.EstadoCartilla.PENDIENTE,
            area=cls.area, puesto=cls.puesto,
        )
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente postoperativo TEST")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Caso de pruebas operativas integrales",
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente,
            expediente=cls.expediente,
            asunto="Servicio concluido para evaluar",
        )
        cls.cotizacion.estado = cls.cotizacion.EstadoCotizacion.ACEPTADA
        cls.cotizacion.save(update_fields=["estado"])
        for etapa in (
            RevisionCotizacion.Etapa.PROYECTOS,
            RevisionCotizacion.Etapa.DIRECCION,
        ):
            RevisionCotizacion.objects.create(
                cotizacion=cls.cotizacion, usuario=cls.actor, ciclo=1,
                etapa=etapa, decision=RevisionCotizacion.Decision.APROBADA,
            )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cliente=cls.cliente,
            cotizacion=cls.cotizacion,
            expediente=cls.expediente,
        )
        cls.preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=cls.requisicion,
            numero_visita=1,
            estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
        )
        cls.vale = ValeSalidaAlmacen.objects.create(
            preparacion=cls.preparacion,
            numero_salida=1,
            folio="V-POST-OPERATIVO-01",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        cls.conclusion = ConclusionVisitaAlmacen.objects.create(
            vale=cls.vale,
            resultado=ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            resumen_trabajo="Trabajo concluido sin pendientes",
            registrada_por=cls.actor,
        )
        cls.participacion = ParticipacionServicioAlmacen.objects.create(
            preparacion=cls.preparacion,
            trabajador=cls.trabajador,
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=timezone.now(),
            estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            fecha_liberacion=timezone.now(),
            liberada_por=cls.actor,
        )

    def _evaluar(self):
        return evaluar_preparacion_autorizacion(self.cotizacion.pk)

    def _agregar_segunda_visita(self, *, resultado=ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO):
        preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=self.requisicion,
            numero_visita=2,
            estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
        )
        vale = ValeSalidaAlmacen.objects.create(
            preparacion=preparacion, numero_salida=1,
            folio="V-POST-OPERATIVO-02",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        conclusion = ConclusionVisitaAlmacen.objects.create(
            vale=vale, resultado=resultado,
            resumen_trabajo="Segunda visita registrada",
            registrada_por=self.actor,
        )
        ParticipacionServicioAlmacen.objects.create(
            preparacion=preparacion,
            trabajador=self.trabajador,
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=timezone.now(),
            estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            fecha_liberacion=timezone.now(),
            liberada_por=self.actor,
        )
        return preparacion, vale, conclusion

    def test_caso_completo_puede_ir_a_revision_sin_autorizar_facturacion(self):
        resultado = self._evaluar()
        self.assertTrue(resultado.preparada_para_revision, resultado.bloqueos)
        self.assertFalse(resultado.autorizada_para_facturar)
        self.assertEqual(resultado.bloqueos, ())
        self.assertEqual(resultado.evidencias["preparaciones_ids"], [self.preparacion.pk])
        self.assertEqual(resultado.evidencias["vales_ids"], [self.vale.pk])
        self.assertEqual(resultado.evidencias["conclusiones_ids"], [self.conclusion.pk])
        self.assertEqual(resultado.evidencias["participaciones_liberadas"], 1)
        self.assertTrue(resultado.evidencias["conciliacion_completa"])

    def test_variaciones_no_escriben_en_base_de_datos(self):
        with CaptureQueriesContext(connection) as queries:
            resultado = self._evaluar()
        self.assertTrue(resultado.preparada_para_revision, resultado.bloqueos)
        escrituras = [
            q["sql"] for q in queries.captured_queries
            if q["sql"].lstrip().upper().startswith((
                "INSERT ", "UPDATE ", "DELETE ", "REPLACE ", "ALTER ",
            ))
        ]
        self.assertEqual(escrituras, [])

    def test_dos_visitas_primera_requiere_otra_y_ultima_concluida(self):
        self.conclusion.resultado = ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA
        self.conclusion.pendientes = "Volver a concluir ajustes"
        self.conclusion.save(update_fields=["resultado", "pendientes"])
        preparacion_2, vale_2, conclusion_2 = self._agregar_segunda_visita()
        resultado = self._evaluar()
        self.assertTrue(resultado.preparada_para_revision, resultado.bloqueos)
        self.assertFalse(resultado.autorizada_para_facturar)
        self.assertEqual(
            resultado.evidencias["preparaciones_ids"],
            [self.preparacion.pk, preparacion_2.pk],
        )
        self.assertEqual(resultado.evidencias["vales_ids"], [self.vale.pk, vale_2.pk])
        self.assertEqual(
            resultado.evidencias["conclusiones_ids"],
            [self.conclusion.pk, conclusion_2.pk],
        )

    def test_ultima_visita_sin_conclusion_bloquea(self):
        _, _, conclusion_2 = self._agregar_segunda_visita()
        conclusion_2.delete()
        resultado = self._evaluar()
        self.assertFalse(resultado.preparada_para_revision)
        self.assertTrue(any("sin conclusión" in b for b in resultado.bloqueos))

    def test_ultima_visita_con_pendientes_bloquea(self):
        self.conclusion.pendientes = "Falta verificar instalación"
        self.conclusion.save(update_fields=["pendientes"])
        resultado = self._evaluar()
        self.assertFalse(resultado.preparada_para_revision)
        self.assertTrue(any("última visita" in b for b in resultado.bloqueos))

    def test_instalador_asignado_sin_liberacion_bloquea(self):
        self.participacion.estado = ParticipacionServicioAlmacen.Estado.ASIGNADA
        self.participacion.fecha_liberacion = None
        self.participacion.save(update_fields=["estado", "fecha_liberacion"])
        resultado = self._evaluar()
        self.assertFalse(resultado.preparada_para_revision)
        self.assertTrue(any("sin liberar" in b for b in resultado.bloqueos))
        self.assertEqual(resultado.evidencias["participaciones_liberadas"], 0)

    def test_liberacion_parcial_bloquea_por_participacion_activa(self):
        otra_persona = Trabajador.objects.create(
            nombre="Segundo", apellido_paterno="Técnico", sexo=Trabajador.Sexo.MASCULINO,
            estado_cartilla_militar=Trabajador.EstadoCartilla.PENDIENTE,
            area=self.area, puesto=self.puesto,
        )
        ParticipacionServicioAlmacen.objects.create(
            preparacion=self.preparacion,
            trabajador=otra_persona,
            rol=ParticipacionServicioAlmacen.Rol.PARTICIPANTE_ADICIONAL,
            inicio_programado=timezone.now(),
            estado=ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )
        resultado = self._evaluar()
        self.assertFalse(resultado.preparada_para_revision)
        self.assertTrue(any("sin liberar" in b for b in resultado.bloqueos))
        self.assertEqual(resultado.evidencias["participaciones_liberadas"], 1)

    def test_vale_no_terminado_impide_conciliacion(self):
        self.vale.estado = ValeSalidaAlmacen.Estado.ENTREGADO
        self.vale.save(update_fields=["estado"])
        resultado = self._evaluar()
        self.assertFalse(resultado.preparada_para_revision)
        self.assertFalse(resultado.evidencias["conciliacion_completa"])
        self.assertTrue(any("conciliación" in b for b in resultado.bloqueos))

    def test_aprobacion_comercial_incompleta_bloquea(self):
        RevisionCotizacion.objects.filter(
            cotizacion=self.cotizacion,
            etapa=RevisionCotizacion.Etapa.DIRECCION,
        ).delete()
        resultado = self._evaluar()
        self.assertFalse(resultado.preparada_para_revision)
        self.assertTrue(any("aprobaciones comerciales" in b for b in resultado.bloqueos))
        self.assertFalse(resultado.autorizada_para_facturar)

    def test_conclusiones_contradictorias_en_misma_visita_bloquean(self):
        segundo_vale = ValeSalidaAlmacen.objects.create(
            preparacion=self.preparacion,
            numero_salida=2,
            folio="V-POST-OPERATIVO-01B",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        ConclusionVisitaAlmacen.objects.create(
            vale=segundo_vale,
            resultado=ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,
            resumen_trabajo="Se solicita seguimiento",
            registrada_por=self.actor,
        )
        resultado = self._evaluar()
        self.assertFalse(resultado.preparada_para_revision)
        self.assertTrue(any("contradictorias" in b for b in resultado.bloqueos))
