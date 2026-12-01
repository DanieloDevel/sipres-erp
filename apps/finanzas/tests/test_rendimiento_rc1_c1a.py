"""Medición exclusivamente sobre fixtures del runner de pruebas."""
from collections import Counter
from decimal import Decimal
from statistics import median
from time import perf_counter
import re

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from apps.finanzas.tests import test_prefacturacion_vinculada as fixture
from apps.finanzas.models import Prefactura, ExpedienteFacturacion, PreparacionPrefacturaVinculada
from apps.finanzas.services.cotizaciones_facturables import (
    cotizaciones_para_seleccion_prefactura, EstadoEvaluacionCotizacion as Estado,
)
from apps.ventas.models import Cotizacion, CotizacionDetalle, ExpedienteServicio, RequisicionMaterialVenta, RevisionCotizacion
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from apps.almacen.models import PreparacionServicioAlmacen, ValeSalidaAlmacen, ConclusionVisitaAlmacen, ParticipacionServicioAlmacen


def medir(etiqueta, funcion):
    cantidades, tiempos = [], []
    for _ in range(3):
        inicio = perf_counter()
        with CaptureQueriesContext(connection) as captura:
            resultado = funcion()
        tiempos.append((perf_counter() - inicio) * 1000)
        cantidades.append(len(captura))
    tablas = Counter()
    escrituras = 0
    for q in captura.captured_queries:
        sql = q['sql'].lstrip()
        if re.match(r'^(INSERT|UPDATE|DELETE|REPLACE)\b', sql, re.I):
            escrituras += 1
        match = re.search(r'\bFROM\s+["`]?([a-zA-Z0-9_]+)', sql, re.I)
        if match:
            tablas[match.group(1)] += 1
    print(f'\nMEDICION {etiqueta}: consultas={cantidades}; mediana_ms={median(tiempos):.2f}; escrituras={escrituras}', flush=True)
    print('TABLAS ' + ', '.join(f'{tabla}:{n}' for tabla,n in tablas.most_common(12)), flush=True)
    if "partidas=" in etiqueta and "autorizadas=1" in etiqueta:
        if max(cantidades) > 45:
            raise AssertionError(f"Presupuesto SQL SAT superado: {cantidades}")
    if "cadenas=20; autorizadas=0" in etiqueta and max(cantidades) > 20:
        raise AssertionError(f"Presupuesto SQL C.1.b superado: {cantidades}")
    if "cadenas=5; autorizadas=5" in etiqueta and max(cantidades) > 120:
        raise AssertionError(f"Presupuesto SQL C.1.c superado: {cantidades}")
    if escrituras:
        raise AssertionError('La consulta medida realizó escrituras')
    return resultado


class RendimientoRC1C1(TestCase):
    setUp = fixture.PrefacturacionVinculadaTests.setUp
    autorizar = fixture.PrefacturacionVinculadaTests.autorizar
    clasificar = fixture.PrefacturacionVinculadaTests.clasificar

    def agregar_partidas(self, cantidad):
        for i in range(3, cantidad + 1):
            CotizacionDetalle.objects.create(
                cotizacion=self.cotizacion, partida=i,
                tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
                descripcion=f'Servicio sintético {i}', cantidad=Decimal('1'),
                precio_unitario=Decimal('10'), clave_sat=self.clave_sat.clave,
                unidad_sat=self.unidad_sat.clave,
            )

    def agregar_cadena(self, n, autorizada):
        original = self.cotizacion
        expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente, cotizador_responsable=self.facturador,
            descripcion_solicitud=f'Diagnóstico sintético {n}',
        )
        c = crear_cotizacion_con_folio_prueba(cliente=self.cliente, expediente=expediente, asunto=f'Diagnóstico {n}')
        for i in (1, 2):
            CotizacionDetalle.objects.create(cotizacion=c, partida=i,
                tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
                descripcion=f'Servicio sintético {i}', cantidad=Decimal('1'),
                precio_unitario=Decimal('10'), clave_sat=self.clave_sat.clave,
                unidad_sat=self.unidad_sat.clave)
        c.refresh_from_db()
        c.estado = Cotizacion.EstadoCotizacion.ACEPTADA
        c.activo = True
        c.save(update_fields=('estado','activo','actualizado_en'))
        for etapa in (RevisionCotizacion.Etapa.PROYECTOS, RevisionCotizacion.Etapa.DIRECCION):
            RevisionCotizacion.objects.create(cotizacion=c, usuario=self.direccion, ciclo=1, etapa=etapa, decision=RevisionCotizacion.Decision.APROBADA)
        if autorizada:
            r = RequisicionMaterialVenta.objects.create(cliente=self.cliente, cotizacion=c, expediente=expediente)
            prep = PreparacionServicioAlmacen.objects.create(requisicion=r, numero_visita=1, estado=PreparacionServicioAlmacen.Estado.ENTREGADA)
            vale = ValeSalidaAlmacen.objects.create(preparacion=prep, numero_salida=1, folio=f'VS-C1-DIAG-{n}', estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA)
            ConclusionVisitaAlmacen.objects.create(vale=vale, resultado=ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO, resumen_trabajo='Trabajo concluido sin pendientes', registrada_por=self.proyectos)
            trabajador = self.preparacion.participaciones_personal.first().trabajador
            ParticipacionServicioAlmacen.objects.create(preparacion=prep, trabajador=trabajador, rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO, inicio_programado=timezone.now(), estado=ParticipacionServicioAlmacen.Estado.LIBERADA, fecha_liberacion=vale.actualizado_en, liberada_por=self.proyectos)
            try:
                self.cotizacion = c
                self.autorizar()
                self.clasificar()
            finally:
                self.cotizacion = original
        return c

    def seleccionar(self):
        # Usuario fresco para evitar cache de relaciones entre repeticiones.
        usuario = type(self.facturador).objects.get(pk=self.facturador.pk)
        resultados = cotizaciones_para_seleccion_prefactura(usuario)
        # Fuerza también las propiedades usadas por el modal (folio y búsqueda).
        for item in resultados:
            _ = item.clave_busqueda, item.cotizacion.folio_presentacion
        return resultados

    def verificar_sin_documentos(self):
        self.assertFalse(Prefactura.objects.exists())
        self.assertFalse(ExpedienteFacturacion.objects.exists())
        self.assertFalse(PreparacionPrefacturaVinculada.objects.exists())

    def test_escalamiento_cadenas_sin_ejecucion(self):
        # La fixture original tiene operación concluida pero aún no autorizada.
        for i in range(20):
            if i == 0:
                r = medir('cadenas=1; autorizadas=0', self.seleccionar)
                self.assertEqual(len(r), 1)
            else:
                self.agregar_cadena(i, False)
                if i in (4, 19):
                    r = medir(f'cadenas={i+1}; autorizadas=0', self.seleccionar)
                    self.assertEqual(len(r), i+1)
                    self.assertFalse(any(x.puede_seleccionarse for x in r))
        self.verificar_sin_documentos()

    def test_escalamiento_cadenas_autorizadas(self):
        self.autorizar(); self.clasificar()
        for i in range(5):
            if i:
                self.agregar_cadena(i, True)
            if i in (0, 2, 4):
                r = medir(f'cadenas={i+1}; autorizadas={i+1}; partidas_por_cadena=2', self.seleccionar)
                self.assertEqual(len(r), i+1)
                self.assertTrue(all(x.estado == Estado.AUTORIZADA for x in r))
        self.verificar_sin_documentos()

    def medir_partidas(self, cantidad):
        self.agregar_partidas(cantidad)
        self.autorizar(); self.clasificar()
        r = medir(f'cadenas=1; autorizadas=1; partidas={cantidad}', self.seleccionar)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0].estado, Estado.AUTORIZADA)
        self.verificar_sin_documentos()

    def test_partidas_2(self): self.medir_partidas(2)
    def test_partidas_10(self): self.medir_partidas(10)
    def test_partidas_30(self): self.medir_partidas(30)

    def test_equivalencia_vigencia_y_revalidacion(self):
        from datetime import timedelta
        from django.core.exceptions import ValidationError
        from apps.finanzas.services.clasificacion_fiscal import (
            asignaciones_vigentes_para_selector, verificar_vigencia_asignacion,
        )
        self.autorizar()
        clasificacion = self.clasificar()
        def comprobar():
            asignaciones = list(clasificacion.asignaciones.select_related('clave_sat', 'unidad_sat'))
            esperadas = set()
            for a in asignaciones:
                try:
                    verificar_vigencia_asignacion(a)
                except ValidationError:
                    continue
                esperadas.add(a.pk)
            with self.assertNumQueries(2):
                actual = asignaciones_vigentes_para_selector(asignaciones)
            self.assertEqual(actual, esperadas)
            return actual
        self.assertEqual(len(comprobar()), 2)
        self.lote_unidad.registros.update(fecha_fin_vigencia=timezone.localdate()-timedelta(days=1))
        self.assertEqual(comprobar(), set())
        self.assertEqual(self.seleccionar()[0].estado, Estado.PENDIENTE_DATOS_FISCALES)
        self.lote_unidad.registros.update(fecha_fin_vigencia=None)
        self.assertEqual(len(comprobar()), 2)

    def test_precarga_folios_y_equivalencia_selector(self):
        from apps.finanzas.services.cotizaciones_facturables import evaluar_cotizacion_para_prefactura
        self.autorizar(); self.clasificar()
        self.agregar_cadena(1, True)
        resultados = self.seleccionar()
        self.assertEqual(len(resultados), 2)
        for item in resultados:
            fresca = Cotizacion.objects.get(pk=item.cotizacion.pk)
            individual = evaluar_cotizacion_para_prefactura(fresca)
            self.assertEqual((item.estado, item.motivo, item.etiqueta_estado),
                             (individual.estado, individual.motivo, individual.etiqueta_estado))
            self.assertEqual(item.cotizacion.folio_presentacion, fresca.folio_presentacion)
            with self.assertNumQueries(0):
                _ = item.cotizacion.folio_presentacion

    def test_receptor_se_reconsulta_en_cada_selector(self):
        from apps.ventas.models import ClienteFiscal
        self.autorizar(); self.clasificar()
        self.agregar_cadena(1, True)
        self.assertTrue(all(x.estado == Estado.AUTORIZADA for x in self.seleccionar()))
        ClienteFiscal.objects.filter(cliente=self.cliente).update(razon_social="RECEPTOR MODIFICADO")
        resultados = self.seleccionar()
        self.assertEqual(len(resultados), 2)
        self.assertTrue(all(x.estado == Estado.PENDIENTE_RECEPTOR_FISCAL for x in resultados))

    def test_postoperativa_precargada_equivalente(self):
        from apps.proyectos.services.evaluacion_facturacion import (
            evaluar_preparacion_autorizacion, evaluar_preparacion_autorizacion_selector,
        )
        from apps.finanzas.services.cotizaciones_facturables import _ultima_version_por_cadena
        self.autorizar(); self.clasificar()
        def comparar():
            c = _ultima_version_por_cadena(self.facturador).get(pk=self.cotizacion.pk)
            directa = evaluar_preparacion_autorizacion(c.pk)
            agrupada = evaluar_preparacion_autorizacion_selector(c)
            self.assertEqual(directa, agrupada)
            return agrupada
        self.assertTrue(comparar().preparada_para_revision)
        self.preparacion.participaciones_personal.update(estado=ParticipacionServicioAlmacen.Estado.ASIGNADA)
        self.assertFalse(comparar().preparada_para_revision)

    def test_postoperativa_vale_cancelado_equivalente(self):
        from apps.proyectos.services.evaluacion_facturacion import (
            evaluar_preparacion_autorizacion, evaluar_preparacion_autorizacion_selector,
        )
        from apps.finanzas.services.cotizaciones_facturables import _ultima_version_por_cadena
        self.autorizar(); self.clasificar()
        self.preparacion.vales_salida.update(estado=ValeSalidaAlmacen.Estado.CANCELADO)
        c = _ultima_version_por_cadena(self.facturador).get(pk=self.cotizacion.pk)
        directa = evaluar_preparacion_autorizacion(c.pk)
        agrupada = evaluar_preparacion_autorizacion_selector(c)
        self.assertEqual(directa, agrupada)
        self.assertFalse(agrupada.preparada_para_revision)
