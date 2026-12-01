"""Regresión de fidelización. Base SQLite temporal únicamente."""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.almacen.models import (
    ConclusionVisitaAlmacen, ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen, ValeSalidaAlmacen,
)
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import EventoOperativo
from apps.ventas.models import (
    Cliente, Cotizacion, ControlAnticipoCotizacion, ExpedienteServicio,
    RequisicionMaterialVenta, RevisionCotizacion,
)
from apps.ventas.services.pagos import obtener_o_crear_control_anticipo
from apps.ventas.services.promocion_clientes import (
    expedientes_concluidos_para_promocion, promover_cliente_si_corresponde,
)
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


class PromocionClienteTresExpedientesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_user(username='cliente-promocion-test')
        cls.cliente = Cliente.objects.create(nombre_comercial='Cliente TEST 3 servicios')
        cls.area = Area.objects.create(nombre='Promocion TEST')
        cls.puesto = Puesto.objects.create(nombre='Tecnico promocion TEST')
        cls.trabajador = Trabajador.objects.create(
            nombre='Prueba', apellido_paterno='Tecnico',
            sexo=Trabajador.Sexo.MASCULINO,
            estado_cartilla_militar=Trabajador.EstadoCartilla.PENDIENTE,
            area=cls.area, puesto=cls.puesto,
        )

    def crear_servicio(self, *, cliente=None, aceptada=True, liberada=True,
                       terminada=True, expediente_activo=True, numero_visitas=1):
        cliente = cliente or self.cliente
        num = ExpedienteServicio.objects.count() + 1
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud=f'Servicio de prueba {num}',
            activo=expediente_activo,
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cliente, expediente=expediente, asunto=f'Servicio {num}',
            condicion_pago=Cotizacion.CondicionPago.ANTICIPO_70,
        )
        cotizacion.estado = (
            Cotizacion.EstadoCotizacion.ACEPTADA
            if aceptada else Cotizacion.EstadoCotizacion.RECHAZADA
        )
        cotizacion.save(update_fields=['estado'])
        for etapa in (RevisionCotizacion.Etapa.PROYECTOS, RevisionCotizacion.Etapa.DIRECCION):
            RevisionCotizacion.objects.create(
                cotizacion=cotizacion, usuario=self.actor, ciclo=1,
                etapa=etapa, decision=RevisionCotizacion.Decision.APROBADA,
            )
        requisicion = RequisicionMaterialVenta.objects.create(
            cliente=cliente, cotizacion=cotizacion, expediente=expediente,
        )
        for visita in range(1, numero_visitas + 1):
            preparacion = PreparacionServicioAlmacen.objects.create(
                requisicion=requisicion, numero_visita=visita,
                estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
            )
            vale = ValeSalidaAlmacen.objects.create(
                preparacion=preparacion, numero_salida=1,
                folio=f'PROM-TEST-{num:04d}-{visita}',
                estado=(
                    ValeSalidaAlmacen.Estado.VISITA_TERMINADA
                    if terminada else ValeSalidaAlmacen.Estado.ENTREGADO
                ),
            )
            ConclusionVisitaAlmacen.objects.create(
                vale=vale,
                resultado=(
                    ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA
                    if visita < numero_visitas
                    else ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO
                ),
                resumen_trabajo='Visita registrada en prueba',
                pendientes='Otra visita' if visita < numero_visitas else '',
                registrada_por=self.actor,
            )
            ParticipacionServicioAlmacen.objects.create(
                preparacion=preparacion, trabajador=self.trabajador,
                rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
                inicio_programado=timezone.now(),
                estado=(
                    ParticipacionServicioAlmacen.Estado.LIBERADA
                    if liberada else ParticipacionServicioAlmacen.Estado.ASIGNADA
                ),
                fecha_liberacion=timezone.now() if liberada else None,
                liberada_por=self.actor if liberada else None,
            )
        return expediente, cotizacion

    def test_uno_y_dos_servicios_no_promueven(self):
        self.crear_servicio()
        self.crear_servicio()
        self.assertEqual(len(expedientes_concluidos_para_promocion(self.cliente.pk)), 2)
        self.assertFalse(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor))
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.tipo_cliente, Cliente.TipoCliente.NUEVO)

    def test_tercero_promueve_una_vez_y_guarda_tres_evidencias(self):
        expedientes = [self.crear_servicio()[0] for _ in range(3)]
        evidencia = promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor)
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.tipo_cliente, Cliente.TipoCliente.FRECUENTE)
        self.assertEqual(set(evidencia), {e.pk for e in expedientes})
        eventos = EventoOperativo.objects.filter(accion='CLIENTE_PROMOVIDO_FRECUENTE')
        self.assertEqual(eventos.count(), 1)
        self.assertEqual(set(eventos.get().metadatos['expedientes_evidencia_ids']), set(evidencia))
        self.assertEqual(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor), ())
        self.assertEqual(eventos.count(), 1)

    def test_dos_visitas_en_un_expediente_cuentan_como_un_servicio(self):
        self.crear_servicio(numero_visitas=2)
        self.crear_servicio()
        self.assertEqual(len(expedientes_concluidos_para_promocion(self.cliente.pk)), 2)

    def test_faltante_liberacion_no_cuenta(self):
        self.crear_servicio()
        self.crear_servicio()
        self.crear_servicio(liberada=False)
        self.assertFalse(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor))

    def test_vale_sin_terminar_no_cuenta(self):
        self.crear_servicio()
        self.crear_servicio()
        self.crear_servicio(terminada=False)
        self.assertFalse(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor))

    def test_cotizacion_rechazada_no_cuenta(self):
        self.crear_servicio()
        self.crear_servicio()
        self.crear_servicio(aceptada=False)
        self.assertFalse(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor))

    def test_expediente_cancelado_no_cuenta(self):
        expediente, _ = self.crear_servicio()
        self.crear_servicio()
        self.crear_servicio()
        expediente.estado = ExpedienteServicio.EstadoExpediente.CANCELADO
        expediente.save(update_fields=['estado'])
        self.assertFalse(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor))

    def test_otro_cliente_no_añade_servicios_al_primero(self):
        otro = Cliente.objects.create(nombre_comercial='Otro cliente TEST')
        self.crear_servicio()
        self.crear_servicio()
        self.crear_servicio(cliente=otro)
        self.assertFalse(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor))

    def test_gobierno_no_se_reclasifica(self):
        self.cliente.tipo_cliente = Cliente.TipoCliente.GOBIERNO
        self.cliente.save(update_fields=['tipo_cliente'])
        for _ in range(3):
            self.crear_servicio()
        self.assertFalse(promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor))
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.tipo_cliente, Cliente.TipoCliente.GOBIERNO)

    def test_cotizacion_existente_no_cambia_y_nueva_condicion_no_borra_70(self):
        _, antigua = self.crear_servicio()
        self.crear_servicio()
        self.crear_servicio()
        control = obtener_o_crear_control_anticipo(antigua.pk, usuario=self.actor)
        self.assertEqual(control.porcentaje_requerido, Decimal('70.00'))
        promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor)
        antigua.refresh_from_db()
        control.refresh_from_db()
        self.assertEqual(antigua.condicion_pago, Cotizacion.CondicionPago.ANTICIPO_70)
        self.assertEqual(control.porcentaje_requerido, Decimal('70.00'))
        siguiente = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente, expediente=ExpedienteServicio.objects.create(
                cliente=self.cliente, descripcion_solicitud='Siguiente contrato'),
            asunto='Cotización futura', condicion_pago=Cotizacion.CondicionPago.CONTADO,
            condiciones_comerciales='Pago del 100% al finalizar la instalación y concluir el servicio.',
        )
        nuevo = obtener_o_crear_control_anticipo(siguiente.pk, usuario=self.actor)
        self.assertEqual(nuevo.porcentaje_requerido, Decimal('0.00'))
        self.assertEqual(nuevo.estado, ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE)

    def test_cotizacion_previo_promocion_con_pago_contado_no_pierde_anticipo(self):
        _, anterior = self.crear_servicio()
        anterior.condicion_pago = Cotizacion.CondicionPago.CONTADO
        anterior.save(update_fields=['condicion_pago'])
        self.crear_servicio()
        self.crear_servicio()
        promover_cliente_si_corresponde(self.cliente.pk, actor=self.actor)
        control = obtener_o_crear_control_anticipo(anterior.pk, usuario=self.actor)
        self.assertEqual(control.porcentaje_requerido, Decimal('70.00'))
        self.assertEqual(control.estado, ControlAnticipoCotizacion.EstadoAnticipo.SOLICITADO)
