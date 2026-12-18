from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
import uuid

from datetime import timedelta

from unittest.mock import patch



from django.contrib.auth import get_user_model

from django.test import TestCase

from django.urls import reverse

from django.utils import timezone



from apps.almacen.models import (

    ConclusionVisitaAlmacen,

    DevolucionAlmacen,

    PreparacionServicioAlmacen,

    ValeSalidaAlmacen,

)

from apps.sistema.models import (
    EventoOperativo,
    ModuloSistema,
    NotificacionSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)

from apps.ventas.models import (

    Cliente,

    ControlAnticipoCotizacion,

    CorreccionCotizacion,

    Cotizacion,

    ExpedienteServicio,

    RevisionCotizacion,

    RequisicionMaterialVenta,

    SiteSurveyEntrada,

)

from apps.ventas.services import obtener_trazabilidad_servicio





class SeguimientoServiciosServiceTests(TestCase):

    def setUp(self):

        instaladores = patch(

            "apps.ventas.services.seguimiento_servicios_service._visita_tiene_instaladores",

            return_value=True,

        )

        instaladores.start()

        self.addCleanup(instaladores.stop)

        self.usuario = get_user_model().objects.create_user(username="seguimiento")

        self.cliente = Cliente.objects.create(nombre_comercial="Cliente seguimiento")

        self.expediente = ExpedienteServicio.objects.create(

            cliente=self.cliente,

            descripcion_solicitud="Servicio bajo seguimiento",

            requiere_site_survey=False,

            creado_por=self.usuario,

            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,

        )



    def cotizacion(self, estado=Cotizacion.EstadoCotizacion.BORRADOR, **kwargs):

        defaults = {

            "expediente": self.expediente,

            "cliente": self.cliente,

            "asunto": "Servicio de prueba",

            "estado": estado,

            "creada_por": self.usuario,

        }

        defaults.update(kwargs)

        return crear_cotizacion_con_folio_prueba(**defaults)



    def requisicion(self, cotizacion=None, **kwargs):

        defaults = {

            "cotizacion": cotizacion or self.cotizacion(Cotizacion.EstadoCotizacion.ACEPTADA),

            "expediente": self.expediente,

            "cliente": self.cliente,

            "generada_por": self.usuario,

        }

        defaults.update(kwargs)

        return RequisicionMaterialVenta.objects.create(**defaults)



    def visita(self, requisicion=None, numero=1, programada=False, enviada=False, **kwargs):

        defaults = {

            "requisicion": requisicion or self.requisicion(),

            "numero_visita": numero,

            "estado": PreparacionServicioAlmacen.Estado.PENDIENTE,

        }

        if programada:

            defaults.update(

                fecha_programada=timezone.localdate(),

                fecha_programacion=timezone.now(),

                programada_por=self.usuario,

            )

        if enviada:

            defaults.update(

                fecha_solicitud=timezone.now(),

                solicitada_por=self.usuario,

                estado=PreparacionServicioAlmacen.Estado.EN_PREPARACION,

            )

        defaults.update(kwargs)

        preparacion = PreparacionServicioAlmacen.objects.create(**defaults)

        if programada:

            # Para estas pruebas basta un usuario relacionado como trabajador no disponible;

            # el M2M real se cubre en las suites de programación. Simulamos la existencia

            # mediante el manager solamente en las pruebas de resolución.

            pass

        return preparacion



    def codigo(self):

        return obtener_trazabilidad_servicio(self.expediente)["etapa_actual"]["codigo"]

    def evento_operativo(self, accion, entidad, *, ocurrido_en=None):
        return EventoOperativo.objects.create(
            ocurrido_en=ocurrido_en or timezone.now(),
            modulo="VENTAS",
            accion=accion,
            resultado=EventoOperativo.Resultado.EXITOSO,
            descripcion=f"Evento de prueba {accion}",
            actor_tipo=EventoOperativo.ActorTipo.USUARIO,
            actor_usuario=self.usuario,
            actor_username_snapshot=self.usuario.username,
            entidad_tipo=entidad._meta.label,
            entidad_id=str(entidad.pk),
            entidad_etiqueta=str(entidad),
            expediente_id=self.expediente.pk,
            correlacion_id=uuid.uuid4(),
            origen=EventoOperativo.Origen.WEB,
        )



    def test_expediente_sin_cotizacion(self):

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertEqual(resultado["etapa_actual"]["codigo"], "COTIZACION_ELABORACION")

        self.assertIsNone(resultado["cotizacion_vigente"])

        self.assertIsNone(resultado["requisicion"])



    def test_cotizacion_borrador_y_validada(self):

        cotizacion = self.cotizacion()

        self.assertEqual(self.codigo(), "VALIDACION_COMERCIAL")

        cotizacion.validada = True

        cotizacion.validada_en = timezone.now()

        cotizacion.validada_por = self.usuario

        cotizacion.save(update_fields=["validada", "validada_en", "validada_por"])

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertEqual(resultado["etapa_actual"]["codigo"], "VALIDACION_COMERCIAL")

        self.assertEqual(resultado["siguiente_accion"]["codigo"], "ENVIAR_DIRECCION")



    def test_estados_direccion_y_cliente(self):

        cotizacion = self.cotizacion(Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION)

        self.assertEqual(self.codigo(), "AUTORIZACION_DIRECCION")

        cotizacion.estado = Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA

        cotizacion.save(update_fields=["estado"])

        self.assertEqual(self.codigo(), "CORRECCION_COTIZACION")

        cotizacion.estado = Cotizacion.EstadoCotizacion.APROBADA

        cotizacion.fecha_aprobacion = timezone.now()

        cotizacion.save(update_fields=["estado", "fecha_aprobacion"])

        self.assertEqual(self.codigo(), "ENVIO_CLIENTE")

        cotizacion.estado = Cotizacion.EstadoCotizacion.ENVIADA_CLIENTE

        cotizacion.fecha_envio = timezone.now()

        cotizacion.save(update_fields=["estado", "fecha_envio"])

        self.assertEqual(self.codigo(), "RESPUESTA_CLIENTE")



    def test_aceptada_condicion_y_traspaso(self):

        cotizacion = self.cotizacion(Cotizacion.EstadoCotizacion.ACEPTADA)

        self.assertEqual(self.codigo(), "CONDICION_COMERCIAL")

        ControlAnticipoCotizacion.objects.create(

            cotizacion=cotizacion,

            estado=ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,

            registrado_por=self.usuario,

        )

        self.assertEqual(self.codigo(), "TRASPASO_PROYECTOS")

        cotizacion.fecha_envio_proyectos = timezone.now()

        cotizacion.enviada_proyectos_por = self.usuario

        cotizacion.save(update_fields=["fecha_envio_proyectos", "enviada_proyectos_por"])

        self.assertEqual(self.codigo(), "REQUISICION_PROYECTOS")



    def test_varias_cotizaciones_omite_cancelada_y_rechazada(self):

        self.cotizacion(Cotizacion.EstadoCotizacion.CANCELADA)

        vigente = self.cotizacion(Cotizacion.EstadoCotizacion.APROBADA)

        self.cotizacion(Cotizacion.EstadoCotizacion.RECHAZADA)

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertEqual(len(resultado["cotizaciones"]), 3)

        self.assertEqual(resultado["cotizacion_vigente"].pk, vigente.pk)

        self.assertEqual(resultado["etapa_actual"]["codigo"], "ENVIO_CLIENTE")



    def test_rechazada_es_fallback_si_no_hay_cotizacion_activa(self):

        self.cotizacion(Cotizacion.EstadoCotizacion.CANCELADA)

        rechazada = self.cotizacion(Cotizacion.EstadoCotizacion.RECHAZADA)

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertEqual(resultado["cotizacion_vigente"].pk, rechazada.pk)

        self.assertEqual(resultado["estado_general"], "REQUIERE_ATENCION")



    def test_requisicion_generada_sin_visita_pide_programacion(self):

        requisicion = self.requisicion()

        self.assertEqual(self.codigo(), "PROGRAMACION_VISITA")

        self.assertEqual(obtener_trazabilidad_servicio(self.expediente)["requisicion"].pk, requisicion.pk)



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_visita_borrador_y_programada_sin_envio(self, conciliacion):

        conciliacion.return_value = self.conciliacion_vacia()

        visita = self.visita()

        self.assertEqual(self.codigo(), "PROGRAMACION_VISITA")

        visita.fecha_programada = timezone.localdate()

        visita.fecha_programacion = timezone.now()

        visita.save(update_fields=["fecha_programada", "fecha_programacion"])

        self.assertEqual(self.codigo(), "ENVIO_ALMACEN")



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_validacion_y_decision_tecnica(self, conciliacion):

        conciliacion.return_value = self.conciliacion_vacia()

        requisicion = self.requisicion(

            estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,

            fecha_envio_almacen=timezone.now(),

        )

        visita = self.visita(requisicion, programada=True, enviada=True)

        self.assertEqual(self.codigo(), "VALIDACION_ALMACEN")

        requisicion.resultado_almacen_enviado = True

        requisicion.fecha_resultado_almacen_enviado = timezone.now()

        requisicion.save(update_fields=["resultado_almacen_enviado", "fecha_resultado_almacen_enviado"])

        self.assertEqual(self.codigo(), "DECISION_TECNICA")



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_preparacion_vale_y_trabajo_en_sitio(self, conciliacion):

        conciliacion.return_value = self.conciliacion_vacia()

        requisicion, visita = self.flujo_confirmado()

        self.assertEqual(self.codigo(), "PREPARACION_MATERIALES")

        visita.estado = PreparacionServicioAlmacen.Estado.LISTA_ENTREGA

        visita.fecha_lista_entrega = timezone.now()

        visita.save(update_fields=["estado", "fecha_lista_entrega"])

        self.assertEqual(self.codigo(), "GENERACION_VALE")

        vale = self.crear_vale(visita, ValeSalidaAlmacen.Estado.IMPRESO)

        self.assertEqual(self.codigo(), "ENTREGA_MATERIAL")

        vale.estado = ValeSalidaAlmacen.Estado.ENTREGADO

        vale.fecha_entrega = timezone.now()

        vale.save(update_fields=["estado", "fecha_entrega"])

        self.assertEqual(self.codigo(), "TRABAJO_EN_SITIO")



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_devolucion_activa_conciliacion(self, conciliacion):

        conciliacion.return_value = self.conciliacion_vacia(conciliada=False)

        _, visita = self.flujo_confirmado()

        vale = self.crear_vale(visita, ValeSalidaAlmacen.Estado.ENTREGADO)

        DevolucionAlmacen.objects.create(

            vale=vale,

            clave_idempotencia=uuid.uuid4(),

            recibida_por=self.usuario,

        )

        self.assertEqual(self.codigo(), "CONCILIACION")



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_incidencia_o_cuarentena_tiene_prioridad(self, conciliacion):

        datos = self.conciliacion_vacia(conciliada=False)

        datos["cuarentenas_pendientes"] = [object()]

        conciliacion.return_value = datos

        _, visita = self.flujo_confirmado()

        self.crear_vale(visita, ValeSalidaAlmacen.Estado.ENTREGADO)

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertEqual(resultado["etapa_actual"]["codigo"], "RESOLUCION_INCIDENCIAS")

        self.assertEqual(resultado["estado_general"], "REQUIERE_ATENCION")



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_visita_conciliada_pide_resultado(self, conciliacion):

        conciliacion.return_value = self.conciliacion_vacia(conciliada=True, con_vale=True)

        _, visita = self.flujo_confirmado()

        self.crear_vale(visita, ValeSalidaAlmacen.Estado.VISITA_TERMINADA)

        self.assertEqual(self.codigo(), "RESULTADO_VISITA")



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_requiere_otra_visita(self, conciliacion):

        conciliacion.return_value = self.conciliacion_vacia(conciliada=True, con_vale=True)

        _, visita = self.flujo_confirmado()

        vale = self.crear_vale(visita, ValeSalidaAlmacen.Estado.VISITA_TERMINADA)

        ConclusionVisitaAlmacen.objects.create(

            vale=vale,

            resultado=ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,

            resumen_trabajo="Quedó pendiente",

            pendientes="Regresar",

            registrada_por=self.usuario,

        )

        self.assertEqual(self.codigo(), "SIGUIENTE_VISITA")



    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")

    def test_varias_visitas_selecciona_ultima_no_cancelada(self, conciliacion):

        conciliacion.return_value = self.conciliacion_vacia()

        requisicion, primera = self.flujo_confirmado()

        primera.estado = PreparacionServicioAlmacen.Estado.ENTREGADA

        primera.save(update_fields=["estado"])

        segunda = self.visita(requisicion, numero=2)

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertEqual(resultado["visita_actual"].pk, segunda.pk)

        self.assertFalse(resultado["visitas"][0]["operativa"])

        self.assertTrue(resultado["visitas"][1]["operativa"])



    def test_estados_terminales_no_inventan_fecha(self):

        for estado, codigo in (

            (ExpedienteServicio.EstadoExpediente.CERRADO, "SERVICIO_CONCLUIDO"),

            (ExpedienteServicio.EstadoExpediente.CANCELADO, "SERVICIO_CANCELADO"),

        ):

            with self.subTest(estado=estado):

                self.expediente.estado = estado

                self.expediente.save(update_fields=["estado"])

                resultado = obtener_trazabilidad_servicio(self.expediente)

                self.assertEqual(resultado["etapa_actual"]["codigo"], codigo)

                self.assertEqual(resultado["estado_general"], "TERMINADO")

                self.assertIsNone(resultado["etapa_actual"]["fecha_inicio"])

    def test_cierre_usa_fecha_exacta_del_evento_operativo(self):
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado"])
        fecha_cierre = timezone.now() - timedelta(hours=3)
        self.evento_operativo(
            "SERVICIO_CERRADO",
            self.expediente,
            ocurrido_en=fecha_cierre,
        )

        resultado = obtener_trazabilidad_servicio(self.expediente)
        hito = next(
            item
            for item in resultado["hitos"]
            if item["codigo"] == "SERVICIO_CONCLUIDO"
        )

        self.assertEqual(hito["fecha"], fecha_cierre)
        self.assertEqual(hito["usuario"], self.usuario)
        self.assertEqual(hito["confiabilidad"], "ALTA")
        self.assertEqual(resultado["etapa_actual"]["fecha_inicio"], fecha_cierre)



    def test_consulta_no_modifica_datos_inventario_ni_notificaciones(self):

        self.cotizacion()

        antes_expediente = ExpedienteServicio.objects.values("estado", "actualizado_en").get(pk=self.expediente.pk)

        antes_notificaciones = NotificacionSistema.objects.count()

        obtener_trazabilidad_servicio(self.expediente)

        despues_expediente = ExpedienteServicio.objects.values("estado", "actualizado_en").get(pk=self.expediente.pk)

        self.assertEqual(antes_expediente, despues_expediente)

        self.assertEqual(NotificacionSistema.objects.count(), antes_notificaciones)




    def test_hitos_comerciales_no_inventan_fecha_de_respuesta_cliente(self):
        cotizacion = self.cotizacion(Cotizacion.EstadoCotizacion.ACEPTADA)

        resultado = obtener_trazabilidad_servicio(self.expediente)
        por_codigo = {item["codigo"]: item for item in resultado["hitos"]}

        self.assertIn("EXPEDIENTE_CREADO", por_codigo)
        self.assertIsNotNone(por_codigo["EXPEDIENTE_CREADO"]["fecha"])
        self.assertIn("CLIENTE_ACEPTO", por_codigo)
        self.assertIsNone(por_codigo["CLIENTE_ACEPTO"]["fecha"])
        self.assertEqual(por_codigo["CLIENTE_ACEPTO"]["confiabilidad"], "BAJA")
        self.assertEqual(
            por_codigo["CLIENTE_ACEPTO"]["referencia"].pk,
            cotizacion.pk,
        )

    def test_respuesta_cliente_usa_fecha_del_evento_operativo_exacto(self):
        cotizacion = self.cotizacion(Cotizacion.EstadoCotizacion.ACEPTADA)
        fecha_respuesta = timezone.now() - timedelta(days=2)
        self.evento_operativo(
            "COTIZACION_RESPUESTA_CLIENTE",
            cotizacion,
            ocurrido_en=fecha_respuesta,
        )

        resultado = obtener_trazabilidad_servicio(self.expediente)
        hito = next(
            item for item in resultado["hitos"] if item["codigo"] == "CLIENTE_ACEPTO"
        )

        self.assertEqual(hito["fecha"], fecha_respuesta)
        self.assertEqual(hito["usuario"], self.usuario)
        self.assertEqual(hito["confiabilidad"], "ALTA")

    def test_revision_y_correccion_direccion_usan_sus_fechas_propias(self):
        cotizacion = self.cotizacion(Cotizacion.EstadoCotizacion.CORRECCION_SOLICITADA)
        revision = RevisionCotizacion.objects.create(
            cotizacion=cotizacion,
            etapa=RevisionCotizacion.Etapa.PROYECTOS,
            decision=RevisionCotizacion.Decision.APROBADA,
            usuario=self.usuario,
        )
        correccion = CorreccionCotizacion.objects.create(
            cotizacion=cotizacion,
            numero=1,
            etapa_origen=RevisionCotizacion.Etapa.DIRECCION,
            solicitada_por=self.usuario,
            motivo="Ajuste verificable",
            snapshot_antes={},
        )

        resultado = obtener_trazabilidad_servicio(self.expediente)
        por_codigo = {item["codigo"]: item for item in resultado["hitos"]}

        self.assertEqual(
            por_codigo["COTIZACION_ENVIADA_DIRECCION"]["fecha"],
            revision.creado_en,
        )
        self.assertEqual(
            por_codigo["CORRECCION_DIRECCION"]["fecha"],
            correccion.solicitada_en,
        )
        self.assertEqual(
            por_codigo["CORRECCION_DIRECCION"]["usuario"], self.usuario
        )

    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")
    def test_multiples_devoluciones_muestran_identidad_y_orden_cronologico(self, conciliacion):
        conciliacion.return_value = self.conciliacion_vacia()
        _, visita = self.flujo_confirmado()
        vale = self.crear_vale(visita, ValeSalidaAlmacen.Estado.ENTREGADO)
        primera_fecha = timezone.now() + timedelta(minutes=1)
        segunda_fecha = primera_fecha + timedelta(minutes=1)
        primera = DevolucionAlmacen.objects.create(
            vale=vale,
            clave_idempotencia=uuid.uuid4(),
            recibida_por=self.usuario,
            fecha_recepcion=primera_fecha,
        )
        segunda = DevolucionAlmacen.objects.create(
            vale=vale,
            clave_idempotencia=uuid.uuid4(),
            recibida_por=self.usuario,
            fecha_recepcion=segunda_fecha,
        )

        resultado = obtener_trazabilidad_servicio(self.expediente)
        devoluciones = [
            item
            for item in resultado["visitas"][0]["hitos"]
            if item["codigo"] == "DEVOLUCION_RECIBIDA"
        ]

        self.assertEqual(len(devoluciones), 2)
        self.assertEqual(
            {item["referencia"].pk for item in devoluciones},
            {primera.pk, segunda.pk},
        )
        self.assertEqual(
            {item["nombre"] for item in devoluciones},
            {
                f"Devolución #{primera.pk} recibida · Vale {vale.folio}",
                f"Devolución #{segunda.pk} recibida · Vale {vale.folio}",
            },
        )
        self.assertEqual(resultado["ultimo_movimiento"]["fecha"], segunda_fecha)

    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")
    def test_visita_expone_hitos_vales_y_conciliacion(self, conciliacion):
        conciliacion.return_value = self.conciliacion_vacia(
            conciliada=True,
            con_vale=True,
        )
        _, visita = self.flujo_confirmado()
        visita.estado = PreparacionServicioAlmacen.Estado.LISTA_ENTREGA
        visita.fecha_lista_entrega = timezone.now()
        visita.lista_entrega_por = self.usuario
        visita.save(
            update_fields=[
                "estado",
                "fecha_lista_entrega",
                "lista_entrega_por",
            ]
        )

        vale = self.crear_vale(visita, ValeSalidaAlmacen.Estado.ENTREGADO)
        vale.fecha_entrega = timezone.now()
        vale.entregado_por = self.usuario
        vale.save(update_fields=["fecha_entrega", "entregado_por"])

        resultado = obtener_trazabilidad_servicio(self.expediente)
        item_visita = resultado["visitas"][0]
        codigos = {item["codigo"] for item in item_visita["hitos"]}

        self.assertTrue(item_visita["operativa"])
        self.assertTrue(item_visita["conciliada"])
        self.assertEqual(len(item_visita["vales"]), 1)
        self.assertIn("VISITA_PROGRAMADA", codigos)
        self.assertIn("VISITA_ENVIADA_ALMACEN", codigos)
        self.assertIn("PREPARACION_LISTA", codigos)
        self.assertIn("VALE_GENERADO", codigos)
        self.assertIn("MATERIAL_ENTREGADO", codigos)
        self.assertIn("VISITA_CONCILIADA", codigos)

    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")
    def test_visita_cancelada_se_conserva_sin_ser_operativa(self, conciliacion):
        conciliacion.return_value = self.conciliacion_vacia()
        requisicion = self.requisicion()
        cancelada = self.visita(
            requisicion,
            numero=1,
            estado=PreparacionServicioAlmacen.Estado.CANCELADA,
        )
        vigente = self.visita(requisicion, numero=2)

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertEqual(len(resultado["visitas"]), 2)
        primera, segunda = resultado["visitas"]
        self.assertEqual(primera["preparacion"].pk, cancelada.pk)
        self.assertTrue(primera["cancelada"])
        self.assertFalse(primera["operativa"])
        self.assertIsNone(primera["conciliacion"])
        self.assertEqual(
            [item["codigo"] for item in primera["hitos"]],
            ["VISITA_CANCELADA"],
        )
        self.assertEqual(segunda["preparacion"].pk, vigente.pk)
        self.assertFalse(segunda["cancelada"])
        self.assertTrue(segunda["operativa"])

    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")
    def test_ultimo_movimiento_sale_de_hitos_con_fecha_confiable(self, conciliacion):
        conciliacion.return_value = self.conciliacion_vacia()
        requisicion = self.requisicion()
        visita = self.visita(requisicion, programada=True)
        visita.fecha_programacion = timezone.now()
        visita.programada_por = self.usuario
        visita.save(update_fields=["fecha_programacion", "programada_por"])

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertIsNotNone(resultado["ultimo_movimiento"])
        self.assertEqual(
            resultado["ultimo_movimiento"]["codigo"],
            "VISITA_PROGRAMADA",
        )
        self.assertEqual(
            resultado["ultimo_movimiento"]["referencia"].pk,
            visita.pk,
        )

    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_servicio")
    def test_conciliacion_servicio_se_expone_sin_duplicarla(self, conciliacion_servicio):
        esperado = {
            "conciliado": False,
            "visitas": [],
            "totales_servicio": {},
        }
        conciliacion_servicio.return_value = esperado
        self.requisicion()

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertIs(resultado["conciliacion_servicio"], esperado)
        conciliacion_servicio.assert_called_once()

    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")
    def test_vale_cancelado_no_genera_hitos_operativos(self, conciliacion):
        conciliacion.return_value = self.conciliacion_vacia()
        _, visita = self.flujo_confirmado()
        vale = self.crear_vale(visita, ValeSalidaAlmacen.Estado.CANCELADO)

        resultado = obtener_trazabilidad_servicio(self.expediente)
        item_visita = resultado["visitas"][0]

        self.assertEqual(len(item_visita["vales"]), 1)
        self.assertTrue(item_visita["vales"][0]["cancelado"])
        self.assertEqual(item_visita["vales"][0]["vale"].pk, vale.pk)
        self.assertNotIn(
            "VALE_GENERADO",
            {item["codigo"] for item in item_visita["hitos"]},
        )

    def test_ultimo_movimiento_acepta_fechas_date_y_datetime(self):
        cotizacion = self.cotizacion(Cotizacion.EstadoCotizacion.ACEPTADA)
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
            fecha_pago=timezone.localdate(),
            registrado_por=self.usuario,
        )

        resultado = obtener_trazabilidad_servicio(self.expediente)

        self.assertIsNotNone(resultado["ultimo_movimiento"])
        self.assertIn(
            "CONDICION_COMERCIAL_LIBERADA",
            {item["codigo"] for item in resultado["hitos"]},
        )

    def flujo_confirmado(self):

        requisicion = self.requisicion(

            estado=RequisicionMaterialVenta.EstadoRequisicion.COMPLETA,

            fecha_envio_almacen=timezone.now(),

            resultado_almacen_enviado=True,

            fecha_resultado_almacen_enviado=timezone.now(),

            proyectos_reviso_resultado_almacen=True,

            fecha_revision_resultado_proyectos=timezone.now(),

        )

        visita = self.visita(requisicion, programada=True, enviada=True)

        # El servicio solo requiere saber si existe selección. Se parchea en los

        # tests llamantes cuando la resolución llega a esa rama.

        return requisicion, visita



    def crear_vale(self, visita, estado):

        return ValeSalidaAlmacen.objects.create(

            preparacion=visita,

            numero_salida=1,

            folio=f"VS-{visita.pk}-{estado}",

            estado=estado,

            generado_por=self.usuario,

            fecha_generacion=timezone.now(),

        )



    @staticmethod

    def conciliacion_vacia(conciliada=False, con_vale=False):

        return {

            "visita": None,

            "vales": [{}] if con_vale else [],

            "compras_externas": [],

            "incidencias": [],

            "cuarentenas_pendientes": [],

            "motivos_pendientes": [],

            "totales_visita": {},

            "conciliada": conciliada,

        }


class SeguimientoServiciosInterfazTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulos = {}
        for clave in ("VENTAS", "PROYECTOS", "DIRECCION", "RRHH"):
            cls.modulos[clave] = ModuloSistema.objects.create(
                clave=clave,
                nombre=clave.title(),
            )

        cls.usuarios = {}
        areas = {
            "VENTAS": RolSistema.AreaSistema.VENTAS,
            "PROYECTOS": RolSistema.AreaSistema.PROYECTOS,
            "DIRECCION": RolSistema.AreaSistema.DIRECCION,
            "RRHH": RolSistema.AreaSistema.RRHH,
        }
        for clave, area in areas.items():
            usuario = get_user_model().objects.create_user(
                username=f"consulta-{clave.lower()}",
                password="prueba",
            )
            rol = RolSistema.objects.create(
                nombre=f"Consulta {clave}",
                area=area,
                jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
            )
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            PermisoRolModulo.objects.create(
                rol=rol,
                modulo=cls.modulos[clave],
                puede_ver=True,
            )
            cls.usuarios[clave] = usuario

        cls.cliente = Cliente.objects.create(
            nombre_comercial="Cliente interfaz seguimiento",
        )
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Servicio para comprobar trazabilidad",
            cotizador_responsable=cls.usuarios["VENTAS"],
            requiere_site_survey=False,
            creado_por=cls.usuarios["VENTAS"],
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
        )

    def abrir_como(self, modulo, nombre_url, *, args=None, query=""):
        self.client.force_login(self.usuarios[modulo])
        return self.client.get(reverse(nombre_url, args=args) + query)

    def test_ventas_proyectos_y_direccion_consultan_bandeja_y_expediente(self):
        for modulo in ("VENTAS", "PROYECTOS", "DIRECCION"):
            with self.subTest(modulo=modulo):
                bandeja = self.abrir_como(
                    modulo,
                    "ventas:seguimiento_servicios",
                    query="?embed=1",
                )
                self.assertEqual(bandeja.status_code, 200)
                enlace = (
                    reverse("ventas:expediente_detail", args=[self.expediente.pk])
                    + "?embed=1&amp;origen=seguimiento"
                )
                self.assertContains(bandeja, enlace)

                detalle = self.abrir_como(
                    modulo,
                    "ventas:expediente_detail",
                    args=[self.expediente.pk],
                    query="?embed=1&origen=seguimiento",
                )
                self.assertEqual(detalle.status_code, 200)
                self.assertEqual(detalle.context["origen"], "seguimiento")
                self.assertIn("trazabilidad", detalle.context)
                self.assertContains(detalle, "Trazabilidad del servicio")
                self.assertContains(detalle, "Volver a seguimiento")

    def test_modulo_no_autorizado_recibe_403(self):
        for nombre_url, args in (
            ("ventas:seguimiento_servicios", None),
            ("ventas:expediente_detail", [self.expediente.pk]),
        ):
            with self.subTest(nombre_url=nombre_url):
                respuesta = self.abrir_como("RRHH", nombre_url, args=args)
                self.assertEqual(respuesta.status_code, 403)

    def test_solo_lectura_no_ve_acciones_de_edicion_de_ventas(self):
        respuesta = self.abrir_como(
            "PROYECTOS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
            query="?embed=1&origen=seguimiento",
        )
        self.assertNotContains(
            respuesta,
            reverse("ventas:expediente_update", args=[self.expediente.pk]),
        )
        self.assertNotContains(
            respuesta,
            reverse("ventas:cotizacion_create", args=[self.expediente.pk]),
        )

    def test_kpi_site_survey_sin_registro_mantiene_requisito_independiente(self):
        self.expediente.requiere_site_survey = True
        self.expediente.save(update_fields=["requiere_site_survey"])

        respuesta = self.abrir_como(
            "VENTAS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
        )

        self.assertIsNone(respuesta.context["site_survey"])
        self.assertContains(respuesta, "Site Survey registrado")
        self.assertContains(respuesta, "Requiere Site Survey:")
        self.assertContains(respuesta, "Requiere Site Survey: Sí", html=True)
        self.assertNotContains(respuesta, "Requerido inicialmente")

    def test_kpi_site_survey_registrado_no_altera_requisito(self):
        self.expediente.requiere_site_survey = False
        self.expediente.save(update_fields=["requiere_site_survey"])
        site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="seguimiento-kpi",
            folio_externo="SS-KPI-1",
            titulo_proyecto="Levantamiento registrado",
            cliente_nombre=self.cliente.nombre_comercial,
            cliente_direccion="Dirección de prueba",
            expediente=self.expediente,
        )

        respuesta = self.abrir_como(
            "VENTAS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
        )

        self.assertEqual(respuesta.context["site_survey"].pk, site_survey.pk)
        self.assertContains(respuesta, "Site Survey registrado")
        self.assertContains(respuesta, "Requiere Site Survey: No", html=True)
        self.assertNotContains(respuesta, "Requerido inicialmente")

    def test_resumen_servicio_concluido_no_muestra_responsable_pendiente(self):
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado"])

        respuesta = self.abrir_como(
            "VENTAS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
        )

        self.assertContains(respuesta, "Servicio concluido")
        self.assertContains(respuesta, "Sin responsable pendiente")
        self.assertContains(respuesta, "No requiere acciones")
        self.assertNotContains(respuesta, "Área responsable del siguiente avance")
        self.assertNotContains(respuesta, "Responsable: Terminado")

    def test_resumen_servicio_cancelado_conserva_su_etiqueta_terminal(self):
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CANCELADO
        self.expediente.save(update_fields=["estado"])

        respuesta = self.abrir_como(
            "VENTAS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
        )

        self.assertContains(respuesta, "Servicio cancelado")
        self.assertContains(respuesta, "Sin responsable pendiente")
        self.assertContains(respuesta, "No requiere acciones")
        self.assertContains(respuesta, "Expediente cancelado disponible para consulta")
        self.assertNotContains(respuesta, "Expediente concluido disponible para consulta")

    def test_resumen_servicio_activo_conserva_responsable_y_accion(self):
        respuesta = self.abrir_como(
            "VENTAS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
        )

        self.assertContains(respuesta, "Responsable actual")
        self.assertContains(respuesta, "Ventas")
        self.assertContains(respuesta, "Crear cotización")
        self.assertContains(respuesta, "Área responsable del siguiente avance")
        self.assertNotContains(respuesta, "Sin responsable pendiente")

    def test_navegacion_previa_de_cotizacion_y_site_survey_se_conserva(self):
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización con retorno",
            creada_por=self.usuarios["VENTAS"],
        )
        site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="seguimiento-test",
            folio_externo="SS-RETORNO-1",
            titulo_proyecto="Levantamiento retorno",
            cliente_nombre=self.cliente.nombre_comercial,
            cliente_direccion="Dirección de prueba",
            expediente=self.expediente,
        )

        desde_cotizacion = self.abrir_como(
            "VENTAS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
            query=f"?embed=1&origen=cotizacion&cotizacion_id={cotizacion.pk}",
        )
        self.assertContains(desde_cotizacion, "Volver a cotización")
        self.assertContains(
            desde_cotizacion,
            reverse("ventas:cotizacion_detail", args=[cotizacion.pk]),
        )

        desde_site_survey = self.abrir_como(
            "VENTAS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
            query=f"?embed=1&origen=site_survey&site_survey_id={site_survey.pk}",
        )
        self.assertContains(desde_site_survey, "Volver al Site Survey")
        self.assertContains(
            desde_site_survey,
            reverse("ventas:site_survey_detail", args=[site_survey.pk]),
        )

    @patch("apps.ventas.services.seguimiento_servicios_service.obtener_conciliacion_visita")
    def test_visitas_se_renderizan_separadas_y_no_cierran_servicio(self, conciliacion):
        conciliacion.return_value = SeguimientoServiciosServiceTests.conciliacion_vacia(
            conciliada=True,
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Servicio de dos visitas",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            creada_por=self.usuarios["VENTAS"],
        )
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=self.expediente,
            cliente=self.cliente,
            generada_por=self.usuarios["PROYECTOS"],
        )
        PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=1,
        )
        PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=2,
        )

        respuesta = self.abrir_como(
            "PROYECTOS",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
            query="?embed=1&origen=seguimiento",
        )
        self.assertContains(respuesta, "Visita 1")
        self.assertContains(respuesta, "Visita 2")
        self.assertContains(respuesta, "Visita actual", count=1)
        self.assertNotContains(respuesta, "Servicio cerrado")

    def test_consulta_del_detalle_no_modifica_el_expediente(self):
        antes = ExpedienteServicio.objects.values("estado", "actualizado_en").get(
            pk=self.expediente.pk,
        )
        respuesta = self.abrir_como(
            "DIRECCION",
            "ventas:expediente_detail",
            args=[self.expediente.pk],
            query="?embed=1&origen=seguimiento",
        )
        despues = ExpedienteServicio.objects.values("estado", "actualizado_en").get(
            pk=self.expediente.pk,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(antes, despues)
