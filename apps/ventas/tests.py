from unittest.mock import patch
import json
import uuid
from types import SimpleNamespace
from decimal import Decimal
from datetime import timedelta

from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.ventas.models import (
    Cliente,
    ContactoCliente,
    Cotizacion,
    CotizacionDetalle,
    ControlAnticipoCotizacion,
    PagoCotizacion,
    ExpedienteServicio,
    DireccionCliente,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
    SiteSurveyEntrada,
    SiteSurveyInstaladorAsignado,
)
from apps.recursos_humanos.models import Area, PersonalExterno, Puesto, Trabajador
from apps.direccion.models import Empresa
from apps.ventas.views import generar_requisicion_material_desde_cotizacion
from apps.ventas.forms import ClienteForm, ExpedienteServicioForm
from apps.ventas.services.responsables import (
    obtener_cotizadores_ventas,
    obtener_responsable_ventas_fijo,
    resolver_cotizador_por_nombre_detallado,
)
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.models import NotificacionSistema
from apps.almacen.models import (
    AlmacenFisico,
    CategoriaAlmacen,
    ConclusionVisitaAlmacen,
    ExistenciaAlmacen,
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    ProductoAlmacen,
    SugerenciaTomaExistenciaRequisicion,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
    ValidacionRequisicionAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services import solicitar_visita_inicial
from apps.almacen.services.disponibilidad_personal import estado_disponibilidad_trabajador
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from apps.ventas.services.flujo_expediente import (
    validar_expediente_para_cotizar,
    marcar_expediente_cotizado,
)
from apps.ventas.services.cotizacion_validator import validar_cotizacion
from apps.ventas.services.pagos import ErrorPagoCotizacion, registrar_pago_cotizacion
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


@override_settings(
    SITE_SURVEY_API_KEY="clave-prueba",
    SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=True,
)
class TransicionesFlujoVentasTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="admin-flujo", password="prueba", email="admin@example.com",
        )
        rol = RolSistema.objects.create(
            nombre="Cotizador flujo", area="VENTAS", jerarquia="OPERATIVO_AREA",
        )
        self.cotizador = get_user_model().objects.create_user(username="cotizador-flujo")
        PerfilUsuarioSistema.objects.create(usuario=self.cotizador, rol=rol)
        modulo_ventas = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo_ventas, puede_ver=True, puede_crear=True,
        )
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente flujo")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente, descripcion_solicitud="Servicio de prueba",
            requiere_site_survey=False, site_survey_externo_id="SS-FLUJO",
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            cotizador_responsable=self.cotizador,
        )
        self.site = SiteSurveyEntrada.objects.create(
            sistema_origen="pruebas", folio_externo="SS-FLUJO",
            titulo_proyecto="Proyecto", cliente_nombre="Cliente",
            cliente_direccion="Sitio", expediente=self.expediente,
            cliente_vinculado=self.cliente, fecha_revision=timezone.now(),
            estado=SiteSurveyEntrada.Estado.EXPEDIENTE_CREADO,
        )
        self.client.force_login(self.usuario)

    def rutas_creacion(self):
        return [
            reverse("ventas:cotizacion_create", args=[self.expediente.pk]),
            reverse("ventas:site_survey_crear_cotizacion", args=[self.site.pk]),
        ]

    def test_ambas_rutas_exigen_cotizador_vigente(self):
        self.cotizador.is_active = False
        self.cotizador.save(update_fields=["is_active"])
        for ruta in self.rutas_creacion():
            for metodo in (self.client.get, self.client.post):
                with self.subTest(ruta=ruta, metodo=metodo.__name__):
                    self.assertEqual(metodo(ruta).status_code, 302)
        self.assertFalse(Cotizacion.objects.exists())

    def test_ambas_rutas_bloquean_levantamiento_pendiente(self):
        self.expediente.requiere_site_survey = True
        self.expediente.save(update_fields=["requiere_site_survey"])
        for ruta in self.rutas_creacion():
            for metodo in (self.client.get, self.client.post):
                self.assertEqual(metodo(ruta).status_code, 302)
        self.assertFalse(Cotizacion.objects.exists())

    def test_ambas_rutas_permiten_expediente_validado(self):
        for ruta in self.rutas_creacion():
            self.assertEqual(self.client.get(ruta).status_code, 200)

    def test_bloquea_expedientes_terminales_y_folio_ausente(self):
        for estado in ("CERRADO", "CANCELADO"):
            self.expediente.estado = estado
            with self.assertRaises(ValidationError):
                validar_expediente_para_cotizar(self.expediente)
        self.expediente.estado = "LISTO_PARA_COTIZAR"
        self.expediente.site_survey_externo_id = ""
        with self.assertRaises(ValidationError):
            validar_expediente_para_cotizar(self.expediente)

    def test_expediente_cerrado_es_historico_y_expone_documentos(self):
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización histórica",
            estado=Cotizacion.EstadoCotizacion.APROBADA,
        )
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado"])

        respuesta = self.client.get(
            reverse("ventas:expediente_detail", args=[self.expediente.pk])
        )

        self.assertContains(respuesta, "Servicio cerrado")
        self.assertContains(respuesta, "Nueva cotización deshabilitada")
        self.assertContains(respuesta, "Ver Site Survey")
        self.assertContains(
            respuesta,
            reverse("ventas:site_survey_detail", args=[self.site.pk]),
        )
        self.assertContains(respuesta, "origen=expediente")
        self.assertContains(respuesta, f"expediente_id={self.expediente.pk}")
        self.assertContains(
            respuesta,
            reverse("ventas:cotizacion_pdf", args=[cotizacion.pk]),
        )

    def test_ruta_nueva_cotizacion_cerrada_regresa_al_expediente(self):
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado"])

        respuesta = self.client.get(
            reverse("ventas:cotizacion_create", args=[self.expediente.pk])
        )

        self.assertRedirects(
            respuesta,
            f"{reverse('ventas:expediente_detail', args=[self.expediente.pk])}?embed=1",
            fetch_redirect_response=False,
        )

    def test_site_survey_abierto_desde_expediente_vuelve_al_expediente(self):
        respuesta = self.client.get(
            reverse("ventas:site_survey_detail", args=[self.site.pk]),
            {
                "origen": "expediente",
                "expediente_id": self.expediente.pk,
            },
        )

        self.assertContains(respuesta, "Volver al expediente")
        self.assertContains(
            respuesta,
            reverse("ventas:expediente_detail", args=[self.expediente.pk]),
        )

    def test_cotizacion_adicional_no_retrocede_operacion(self):
        self.expediente.estado = "LISTO_PARA_OPERACION"
        self.expediente.save(update_fields=["estado"])
        validar_expediente_para_cotizar(self.expediente)
        marcar_expediente_cotizado(self.expediente)
        self.expediente.refresh_from_db()
        self.assertEqual(self.expediente.estado, "LISTO_PARA_OPERACION")

    def test_revisar_nuevamente_conserva_estado_y_auditoria(self):
        fecha = self.site.fecha_revision
        self.expediente.estado = "COTIZADO"
        self.expediente.save(update_fields=["estado"])
        self.client.post(reverse("ventas:site_survey_marcar_revisado", args=[self.site.pk]))
        self.site.refresh_from_db()
        self.expediente.refresh_from_db()
        self.assertEqual(self.site.estado, "EXPEDIENTE_CREADO")
        self.assertEqual(self.site.fecha_revision, fecha)
        self.assertEqual(self.expediente.estado, "COTIZADO")

    def test_primera_revision_de_otro_site_no_retrocede_operacion(self):
        self.site.fecha_revision = None
        self.site.estado = "RECIBIDO"
        self.site.save(update_fields=["fecha_revision", "estado"])
        self.expediente.estado = "LISTO_PARA_OPERACION"
        self.expediente.save(update_fields=["estado"])
        self.client.post(reverse("ventas:site_survey_marcar_revisado", args=[self.site.pk]))
        self.expediente.refresh_from_db()
        self.site.refresh_from_db()
        self.assertEqual(self.expediente.estado, "LISTO_PARA_OPERACION")
        self.assertIsNotNone(self.site.fecha_revision)

    def test_api_conserva_expediente_avanzado_y_reintento_no_duplica(self):
        self.expediente.estado = "CERRADO"
        self.expediente.save(update_fields=["estado"])
        payload = {
            "sistema_origen": "pruebas", "folio_externo": "SS-NUEVO",
            "expediente_sipres_folio": self.expediente.folio,
            "titulo_proyecto": "Otro levantamiento",
            "cliente": {"nombre": "Cliente", "direccion": "Sitio"},
            "levantamiento": {"descripcion": "Descripción", "materiales_sugeridos": "Cable"},
        }
        for esperado in (201, 200):
            respuesta = self.client.post(
                "/api/site-surveys/recibir/", data=json.dumps(payload),
                content_type="application/json", HTTP_X_SIPRES_API_KEY="clave-prueba",
            )
            self.assertEqual(respuesta.status_code, esperado)
        self.expediente.refresh_from_db()
        self.assertEqual(self.expediente.estado, "CERRADO")
        self.assertEqual(self.expediente.site_survey_externo_id, "SS-FLUJO")
        self.assertEqual(self.expediente.cotizador_responsable, self.cotizador)
        self.assertEqual(SiteSurveyEntrada.objects.filter(folio_externo="SS-NUEVO").count(), 1)

    def test_reenviar_requisicion_conserva_cierre_fechas_y_partidas(self):
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente, cliente=self.cliente,
            asunto="Cotización", estado="ACEPTADA", fecha_envio_proyectos=timezone.now(),
        )
        requisicion, _ = generar_requisicion_material_desde_cotizacion(cotizacion)
        fecha = timezone.now()
        requisicion.estado = "COMPLETA"
        requisicion.fecha_envio_almacen = fecha
        requisicion.resultado_almacen_enviado = True
        requisicion.proyectos_reviso_resultado_almacen = True
        requisicion.save()
        self.expediente.estado = "LISTO_PARA_OPERACION"
        self.expediente.save(update_fields=["estado"])
        for _ in range(2):
            respuesta = self.client.post(reverse(
                "ventas:cotizacion_generar_requisicion_material", args=[cotizacion.pk],
            ))
            self.assertEqual(respuesta.status_code, 302)
        requisicion.refresh_from_db()
        self.expediente.refresh_from_db()
        self.assertEqual(requisicion.estado, "COMPLETA")
        self.assertEqual(requisicion.fecha_envio_almacen, fecha)
        self.assertTrue(requisicion.proyectos_reviso_resultado_almacen)
        self.assertTrue(requisicion.resultado_almacen_enviado)
        self.assertEqual(self.expediente.estado, "LISTO_PARA_OPERACION")
        self.assertEqual(RequisicionMaterialVenta.objects.count(), 1)

    def test_ventas_entrega_a_proyectos_solo_con_pago_habilitado_y_sin_duplicar(self):
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente, cliente=self.cliente,
            asunto="Cotización para Proyectos", estado="ACEPTADA",
        )
        url = reverse("ventas:cotizacion_enviar_proyectos", args=[cotizacion.pk])
        self.client.post(url)
        cotizacion.refresh_from_db()
        self.assertIsNone(cotizacion.fecha_envio_proyectos)
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        )
        self.client.post(url)
        cotizacion.refresh_from_db()
        fecha = cotizacion.fecha_envio_proyectos
        self.assertIsNotNone(fecha)
        self.assertEqual(cotizacion.enviada_proyectos_por, self.usuario)
        self.client.post(url)
        cotizacion.refresh_from_db()
        self.assertEqual(cotizacion.fecha_envio_proyectos, fecha)

    def test_proyectos_no_genera_requisicion_sin_entrega_formal_de_ventas(self):
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente, cliente=self.cliente,
            asunto="Sin entrega", estado="ACEPTADA",
        )
        ControlAnticipoCotizacion.objects.create(
            cotizacion=cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        )
        self.client.post(reverse("ventas:cotizacion_generar_requisicion_material", args=[cotizacion.pk]))
        self.assertFalse(RequisicionMaterialVenta.objects.filter(cotizacion=cotizacion).exists())

    def test_detalle_cotizacion_regresa_a_bandeja_que_lo_abrio(self):
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización abierta desde Proyectos",
            estado="ACEPTADA",
        )

        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[cotizacion.pk]),
            {"embed": "1", "origen": "proyectos_aprobadas"},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            reverse("proyectos:cotizaciones_aprobadas") + "?embed=1",
        )
        self.assertContains(
            respuesta,
            "Volver a cotizaciones aprobadas de Proyectos",
        )

        respuesta_expediente = self.client.get(
            reverse("ventas:expediente_detail", args=[self.expediente.pk]),
            {
                "embed": "1",
                "origen": "cotizacion",
                "cotizacion_id": str(cotizacion.pk),
                "cotizacion_origen": "proyectos_aprobadas",
            },
        )
        self.assertContains(
            respuesta_expediente,
            reverse("ventas:cotizacion_detail", args=[cotizacion.pk])
            + "?embed=1&amp;origen=proyectos_aprobadas",
        )
        self.assertContains(respuesta_expediente, "Volver a cotización")

    def test_origen_contextual_invalido_no_rompe_detalle_expediente(self):
        respuesta = self.client.get(
            reverse("ventas:expediente_detail", args=[self.expediente.pk]),
            {
                "embed": "1",
                "origen": "cotizacion",
                "cotizacion_id": "no-es-id",
                "cotizacion_origen": "desconocido",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Volver a expedientes")


class ProgramacionPreviaAlmacenTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="proyectos-programacion",
            password="prueba",
            email="proyectos@example.test",
        )
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente programación")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio programado antes de Almacén",
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_OPERACION,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización programable",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            fecha_envio_proyectos=timezone.now(),
        )
        CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            descripcion="Cable de prueba",
            cantidad=Decimal("10.00"),
            unidad="M",
        )
        ControlAnticipoCotizacion.objects.create(
            cotizacion=self.cotizacion,
            estado=ControlAnticipoCotizacion.EstadoAnticipo.NO_REQUIERE,
        )
        area = Area.objects.create(nombre="Técnicos")
        puesto = Puesto.objects.create(nombre="Operativo de área")
        self.sugerido = Trabajador.objects.create(
            nombre="Técnico",
            apellido_paterno="Sugerido",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="PROG000101HVZRRS01",
            rfc="PROG000101AA1",
            area=area,
            puesto=puesto,
            salario_real_diario=Decimal("300.00"),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            puede_realizar_instalaciones=True,
        )
        self.no_sugerido = Trabajador.objects.create(
            nombre="Técnico",
            apellido_paterno="Disponible",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="PROG000101HVZRRS02",
            rfc="PROG000101AA2",
            area=area,
            puesto=puesto,
            salario_real_diario=Decimal("300.00"),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            puede_realizar_instalaciones=True,
        )
        rol_tecnico, _ = RolSistema.objects.get_or_create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.TECNICOS,
                RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            defaults={
                "nombre": "Técnicos - Operativo de área",
                "area": RolSistema.AreaSistema.TECNICOS,
                "jerarquia": RolSistema.Jerarquia.OPERATIVO_AREA,
            },
        )
        for indice, trabajador in enumerate((self.sugerido, self.no_sugerido), start=1):
            cuenta = get_user_model().objects.create_user(
                username=f"tecnico-programacion-{indice}"
            )
            trabajador.usuario = cuenta
            trabajador.save(update_fields=["usuario", "actualizado_en"])
            PerfilUsuarioSistema.objects.create(
                usuario=cuenta,
                trabajador=trabajador,
                rol=rol_tecnico,
                activo=True,
            )
        self.site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="pruebas-programacion",
            folio_externo="SS-PROGRAMACION-001",
            titulo_proyecto="Programación previa",
            cliente_nombre=self.cliente.nombre_comercial,
            cliente_direccion="Sitio",
            expediente=self.expediente,
            cotizacion=self.cotizacion,
        )
        SiteSurveyInstaladorAsignado.objects.create(
            site_survey=self.site_survey,
            trabajador=self.sugerido,
            nombre_snapshot=self.sugerido.nombre_completo,
        )
        self.client.force_login(self.usuario)

    def crear_borrador(self):
        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_generar_requisicion_material",
                args=[self.cotizacion.pk],
            )
        )
        self.assertEqual(respuesta.status_code, 302)
        requisicion = RequisicionMaterialVenta.objects.get(cotizacion=self.cotizacion)
        preparacion = PreparacionServicioAlmacen.objects.get(
            requisicion=requisicion,
            numero_visita=1,
        )
        return requisicion, preparacion

    def test_crear_requisicion_deja_borrador_fuera_de_almacen(self):
        requisicion, preparacion = self.crear_borrador()

        self.assertEqual(
            requisicion.estado,
            RequisicionMaterialVenta.EstadoRequisicion.GENERADA,
        )
        self.assertIsNone(requisicion.fecha_envio_almacen)
        self.assertEqual(preparacion.estado, PreparacionServicioAlmacen.Estado.PENDIENTE)
        bandeja = self.client.get(reverse("almacen:requisiciones_pendientes"))
        self.assertNotIn(requisicion, list(bandeja.context["requisiciones"]))
        self.assertEqual(
            self.client.get(
                reverse("almacen:validar_requisicion", args=[requisicion.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("almacen:preparacion_servicio", args=[preparacion.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("almacen:iniciar_preparacion_servicio", args=[requisicion.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("almacen:agregar_elemento_preparacion", args=[preparacion.pk]),
                {"producto_id": "1", "cantidad": "1"},
            ).status_code,
            403,
        )

    def test_programador_muestra_todos_y_destaca_solo_sugerido(self):
        requisicion, preparacion = self.crear_borrador()
        asignacion_antes = list(
            self.site_survey.instaladores_asignados.values_list(
                "pk", "trabajador_id", "nombre_snapshot"
            )
        )
        respuesta = self.client.get(
            reverse(
                "direccion:programar_servicio",
                args=[requisicion.pk, preparacion.pk],
            )
        )

        self.assertContains(respuesta, self.sugerido.nombre_completo)
        self.assertContains(respuesta, self.no_sugerido.nombre_completo)
        self.assertContains(respuesta, "Sugerido en Site Survey", count=1)
        self.assertContains(respuesta, "Programar servicio 1")
        self.assertNotContains(respuesta, "Programar visita")

        respuesta_embed = self.client.get(
            reverse(
                "direccion:programar_servicio",
                args=[requisicion.pk, preparacion.pk],
            ),
            {"embed": "1"},
        )
        self.assertEqual(respuesta_embed.status_code, 200)
        self.assertContains(respuesta_embed, "Programar servicio 1")

        fecha = timezone.localdate() + timedelta(days=2)
        self.client.post(
            reverse(
                "direccion:programar_servicio",
                args=[requisicion.pk, preparacion.pk],
            ),
            {
                "fecha_programada": fecha.isoformat(),
                "hora_programada": "09:30",
                "instaladores": [str(self.no_sugerido.pk)],
            },
        )
        preparacion.refresh_from_db()
        self.assertEqual(
            list(preparacion.instaladores_programados.all()),
            [self.no_sugerido],
        )
        self.assertEqual(
            asignacion_antes,
            list(
                self.site_survey.instaladores_asignados.values_list(
                    "pk", "trabajador_id", "nombre_snapshot"
                )
            ),
        )

    def _programar_y_cerrar(self):
        requisicion, preparacion = self.crear_borrador()
        fecha = timezone.localdate() + timedelta(days=2)
        respuesta = self.client.post(
            reverse("direccion:programar_servicio", args=[requisicion.pk, preparacion.pk]),
            {"fecha_programada": fecha.isoformat(), "hora_programada": "09:30", "instaladores": [str(self.sugerido.pk)]},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado", "actualizado_en"])
        preparacion.refresh_from_db()
        return requisicion, preparacion, fecha

    def test_servicio_cerrado_se_consulta_sin_controles_editables(self):
        requisicion, preparacion, _ = self._programar_y_cerrar()
        respuesta = self.client.get(
            reverse("direccion:programar_servicio", args=[requisicion.pk, preparacion.pk]),
            {"embed": "1"},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Consultar servicio 1")
        self.assertContains(respuesta, "Programación de solo lectura")
        self.assertContains(respuesta, self.sugerido.nombre_completo)
        self.assertNotContains(respuesta, 'name="fecha_programada"')
        self.assertNotContains(respuesta, "Guardar reprogramación")

    def test_post_manual_no_reprograma_expediente_cerrado(self):
        requisicion, preparacion, fecha = self._programar_y_cerrar()
        respuesta = self.client.post(
            reverse("direccion:programar_servicio", args=[requisicion.pk, preparacion.pk]),
            {"fecha_programada": (fecha + timedelta(days=4)).isoformat(), "hora_programada": "12:00", "instaladores": [str(self.no_sugerido.pk)]},
        )
        self.assertEqual(respuesta.status_code, 302)
        preparacion.refresh_from_db()
        self.assertEqual(preparacion.fecha_programada, fecha)
        self.assertEqual(list(preparacion.instaladores_programados.all()), [self.sugerido])

    def test_lista_presenta_cerrado_como_historico(self):
        self._programar_y_cerrar()
        respuesta = self.client.get(reverse("direccion:programacion_servicios"))
        self.assertContains(respuesta, "Servicio cerrado")
        self.assertContains(respuesta, "Consultar servicio")
        self.assertNotContains(respuesta, ">Reprogramar<")

    def test_participacion_liberada_no_bloquea_nueva_programacion(self):
        requisicion, preparacion = self.crear_borrador()
        self.client.post(
            reverse("direccion:programar_servicio", args=[requisicion.pk, preparacion.pk]),
            {"fecha_programada": (timezone.localdate() + timedelta(days=1)).isoformat(), "hora_programada": "09:00", "instaladores": [str(self.sugerido.pk)]},
        )
        participacion = ParticipacionServicioAlmacen.objects.get(
            preparacion=preparacion, trabajador=self.sugerido,
            estado=ParticipacionServicioAlmacen.Estado.ASIGNADA,
        )
        participacion.estado = ParticipacionServicioAlmacen.Estado.LIBERADA
        participacion.fecha_liberacion = timezone.now()
        participacion.save(update_fields=["estado", "fecha_liberacion", "actualizado_en"])
        estado = estado_disponibilidad_trabajador(self.sugerido)
        self.assertFalse(estado.bloquea)
        self.assertIn(estado.estado, {"DISPONIBLE", "JORNADA_PROLONGADA"})

    def test_envio_exige_programacion_y_es_idempotente(self):
        requisicion, preparacion = self.crear_borrador()
        url = reverse(
            "ventas:proyectos_enviar_requisicion_almacen",
            args=[requisicion.pk],
        )

        self.client.post(url)
        requisicion.refresh_from_db()
        self.assertEqual(requisicion.estado, "GENERADA")

        preparacion.fecha_programada = timezone.localdate() + timedelta(days=1)
        preparacion.save(update_fields=["fecha_programada", "actualizado_en"])
        self.client.post(url)
        requisicion.refresh_from_db()
        self.assertEqual(requisicion.estado, "GENERADA")

        preparacion.instaladores_programados.add(self.no_sugerido)
        self.client.post(url)
        requisicion.refresh_from_db()
        fecha_envio = requisicion.fecha_envio_almacen
        self.assertEqual(requisicion.estado, "ENVIADA_ALMACEN")
        self.assertIsNotNone(fecha_envio)

        self.client.post(url)
        requisicion.refresh_from_db()
        self.assertEqual(requisicion.fecha_envio_almacen, fecha_envio)
        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo=clave_evento_flujo("REQUISICION_ENVIADA_ALMACEN"),
                referencia_id=requisicion.pk,
            ).count(),
            1,
        )
        self.assertEqual(
            PreparacionServicioAlmacen.objects.filter(
                requisicion=requisicion,
                numero_visita=1,
            ).count(),
            1,
        )

    def test_solicitud_posterior_reutiliza_visita_programada(self):
        requisicion, preparacion = self.crear_borrador()
        fecha = timezone.localdate() + timedelta(days=3)
        preparacion.fecha_programada = fecha
        preparacion.save(update_fields=["fecha_programada", "actualizado_en"])
        preparacion.instaladores_programados.add(self.sugerido)
        requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.COMPLETA
        requisicion.resultado_almacen_enviado = True
        requisicion.proyectos_reviso_resultado_almacen = True
        requisicion.save()

        reutilizada, creada = solicitar_visita_inicial(requisicion.pk, self.usuario)
        reutilizada.refresh_from_db()

        self.assertFalse(creada)
        self.assertEqual(reutilizada.pk, preparacion.pk)
        self.assertEqual(reutilizada.fecha_programada, fecha)
        self.assertEqual(
            list(reutilizada.instaladores_programados.all()),
            [self.sugerido],
        )
        self.assertIsNotNone(reutilizada.fecha_solicitud)
        self.assertEqual(
            PreparacionServicioAlmacen.objects.filter(
                requisicion=requisicion,
                numero_visita=1,
            ).count(),
            1,
        )
class GeneracionRequisicionTests(TestCase):
    def setUp(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente requisición")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Prueba de requisición atómica",
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización requisición",
        )
        for partida in (1, 2):
            CotizacionDetalle.objects.create(
                cotizacion=self.cotizacion,
                partida=partida,
                tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
                descripcion=f"Material {partida}",
            )

    def test_reintento_no_duplica_requisicion_ni_partidas(self):
        requisicion, creada = generar_requisicion_material_desde_cotizacion(
            self.cotizacion,
        )
        misma_requisicion, creada_de_nuevo = (
            generar_requisicion_material_desde_cotizacion(self.cotizacion)
        )

        self.assertTrue(creada)
        self.assertFalse(creada_de_nuevo)
        self.assertEqual(requisicion.pk, misma_requisicion.pk)
        self.assertEqual(RequisicionMaterialVenta.objects.count(), 1)
        self.assertEqual(requisicion.detalles.count(), 2)

    def test_error_intermedio_revierte_requisicion_y_partidas(self):
        crear_original = RequisicionMaterialVentaDetalle.objects.create
        llamadas = 0

        def crear_con_error(**kwargs):
            nonlocal llamadas
            llamadas += 1
            if llamadas == 2:
                raise RuntimeError("Error simulado en segunda partida")
            return crear_original(**kwargs)

        with patch.object(
            RequisicionMaterialVentaDetalle.objects,
            "create",
            side_effect=crear_con_error,
        ):
            with self.assertRaises(RuntimeError):
                generar_requisicion_material_desde_cotizacion(self.cotizacion)

        self.assertFalse(
            RequisicionMaterialVenta.objects.filter(
                cotizacion=self.cotizacion,
            ).exists()
        )
        self.assertEqual(RequisicionMaterialVentaDetalle.objects.count(), 0)


@override_settings(
    SITE_SURVEY_API_KEY="clave-prueba",
    SIPRES_EXTERNAL_INTEGRATIONS_ENABLED=True,
)
class SiteSurveyInstaladoresApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        area = Area.objects.create(nombre="Técnicos")
        puesto = Puesto.objects.create(nombre="Operativo de área")
        cls.tecnico = Trabajador.objects.create(
            nombre="Osvaldo",
            apellido_paterno="Montano",
            apellido_materno="Escudero",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="TEST000101HVZRRS02",
            rfc="TEST000101AA2",
            area=area,
            puesto=puesto,
            salario_real_diario=Decimal("300.00"),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            puede_realizar_instalaciones=True,
        )
        rol_tecnico, _ = RolSistema.objects.get_or_create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.TECNICOS,
                RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            defaults={
                "nombre": "Técnicos - Operativo de área",
                "area": RolSistema.AreaSistema.TECNICOS,
                "jerarquia": RolSistema.Jerarquia.OPERATIVO_AREA,
            },
        )
        cuenta = get_user_model().objects.create_user(username="osvaldo-tecnico-api")
        cls.tecnico.usuario = cuenta
        cls.tecnico.save(update_fields=["usuario", "actualizado_en"])
        PerfilUsuarioSistema.objects.create(
            usuario=cuenta,
            trabajador=cls.tecnico,
            rol=rol_tecnico,
            activo=True,
        )

    def _payload(self, folio):
        return {
            "sistema_origen": "pruebas",
            "folio_externo": folio,
            "titulo_proyecto": "Proyecto API",
            "cliente": {"nombre": "Cliente API", "direccion": "Dirección"},
            "levantamiento": {"descripcion": "Descripción", "materiales_sugeridos": "Cable"},
        }

    def test_api_guarda_lista_y_vincula_por_id(self):
        payload = self._payload("SS-INST-001")
        payload["personal"] = {
            "instaladores": [{"trabajador_id": self.tecnico.pk, "nombre": self.tecnico.nombre_completo}]
        }
        respuesta = self.client.post(
            "/api/site-surveys/recibir/",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_SIPRES_API_KEY="clave-prueba",
        )
        self.assertEqual(respuesta.status_code, 201)
        asignacion = SiteSurveyInstaladorAsignado.objects.get()
        self.assertEqual(asignacion.trabajador, self.tecnico)

    def test_api_legacy_vincula_nombre_exacto(self):
        payload = self._payload("SS-INST-002")
        payload["personal"] = {"tecnico_nombre": self.tecnico.nombre_completo}
        respuesta = self.client.post(
            "/api/site-surveys/recibir/",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_SIPRES_API_KEY="clave-prueba",
        )
        self.assertEqual(respuesta.status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get(folio_externo="SS-INST-002")
        self.assertEqual(site_survey.instaladores_asignados.get().trabajador, self.tecnico)

    def test_api_vincula_expediente_solicitante(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente desde asistente")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Servicio que requiere levantamiento",
            requiere_site_survey=True,
            estado=ExpedienteServicio.EstadoExpediente.REQUIERE_SITE_SURVEY,
        )
        payload = self._payload("SS-VINCULADO-001")
        payload["expediente_sipres_folio"] = expediente.folio
        payload["ubicacion_gps"] = {"lat": "19.54321000", "lng": "-96.91234500"}

        respuesta = self.client.post(
            "/api/site-surveys/recibir/",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_SIPRES_API_KEY="clave-prueba",
        )

        self.assertEqual(respuesta.status_code, 201)
        site_survey = SiteSurveyEntrada.objects.get(folio_externo="SS-VINCULADO-001")
        expediente.refresh_from_db()
        self.assertEqual(site_survey.expediente, expediente)
        self.assertEqual(site_survey.cliente_vinculado, cliente)
        self.assertEqual(site_survey.lat, Decimal("19.54321000"))
        self.assertEqual(
            expediente.estado,
            ExpedienteServicio.EstadoExpediente.SITE_SURVEY_EN_PROCESO,
        )


class ExpedienteAsistenteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.rol_jefa = RolSistema.objects.create(
            nombre="Ventas - Jefa",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol_operativo = RolSistema.objects.create(
            nombre="Ventas - Operativo",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.rol_licitaciones = RolSistema.objects.create(
            nombre="Licitaciones - Operativo",
            area=RolSistema.AreaSistema.LICITACIONES,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.modulo_ventas = ModuloSistema.objects.create(
            clave="VENTAS",
            nombre="Ventas",
        )
        cls.jefa = User.objects.create_user(username="jefa.ventas")
        cls.cotizador = User.objects.create_user(username="cotizador.ventas")
        cls.licitaciones_autorizado = User.objects.create_user(
            username="licitaciones.autorizado"
        )
        cls.licitaciones_sin_permiso = User.objects.create_user(
            username="licitaciones.sin.permiso"
        )
        PerfilUsuarioSistema.objects.create(usuario=cls.jefa, rol=cls.rol_jefa)
        PerfilUsuarioSistema.objects.create(usuario=cls.cotizador, rol=cls.rol_operativo)
        perfil_autorizado = PerfilUsuarioSistema.objects.create(
            usuario=cls.licitaciones_autorizado,
            rol=cls.rol_licitaciones,
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.licitaciones_sin_permiso,
            rol=cls.rol_licitaciones,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfil_autorizado,
            modulo=cls.modulo_ventas,
            puede_ver=True,
            puede_crear=True,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_jefa, modulo=cls.modulo_ventas,
            puede_ver=True, puede_crear=True,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_operativo, modulo=cls.modulo_ventas,
            puede_ver=True, puede_crear=True,
        )

    def test_responsable_es_la_unica_jefatura(self):
        self.assertEqual(obtener_responsable_ventas_fijo(), self.jefa)

    def test_cotizadores_incluyen_equipo_ventas_y_permiso_adicional(self):
        self.assertCountEqual(
            obtener_cotizadores_ventas(),
            [self.jefa, self.cotizador, self.licitaciones_autorizado],
        )

    def test_cotizadores_excluyen_otras_areas_sin_permiso(self):
        self.assertNotIn(
            self.licitaciones_sin_permiso,
            obtener_cotizadores_ventas(),
        )

    def test_cotizador_de_otra_area_puede_autorizarse_por_rol(self):
        rol_autorizado = RolSistema.objects.create(
            nombre="Licitaciones - Auxiliar autorizado",
            area=RolSistema.AreaSistema.LICITACIONES,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        usuario = get_user_model().objects.create_user(
            username="licitaciones.rol.autorizado"
        )
        PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol_autorizado)
        PermisoRolModulo.objects.create(
            rol=rol_autorizado,
            modulo=self.modulo_ventas,
            puede_ver=True,
            puede_crear=True,
        )

        self.assertIn(usuario, obtener_cotizadores_ventas())

    def test_cotizador_autorizado_por_rol_adicional(self):
        rol_adicional = RolSistema.objects.create(
            clave="VENTAS_COTIZADOR_ADICIONAL_PRUEBA",
            nombre="Ventas - Cotizador adicional",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol_adicional, modulo=self.modulo_ventas,
            puede_ver=True, puede_crear=True,
        )
        usuario = get_user_model().objects.create_user(username="cotizador.adicional")
        perfil = PerfilUsuarioSistema.objects.create(usuario=usuario, rol=self.rol_licitaciones)
        perfil.roles_adicionales.add(rol_adicional)

        self.assertIn(usuario, obtener_cotizadores_ventas())

    def test_cotizador_excluye_usuario_y_perfil_inactivos(self):
        self.cotizador.is_active = False
        self.cotizador.save(update_fields=["is_active"])
        self.assertNotIn(self.cotizador, obtener_cotizadores_ventas())
        self.cotizador.is_active = True
        self.cotizador.save(update_fields=["is_active"])
        perfil = self.cotizador.perfil_sistema
        perfil.activo = False
        perfil.save(update_fields=["activo"])
        self.assertNotIn(self.cotizador, obtener_cotizadores_ventas())

    def test_cotizador_excluye_trabajador_no_vigente(self):
        area = Area.objects.create(nombre="Ventas vigencia cotizador")
        puesto = Puesto.objects.create(nombre="Cotizador vigencia")
        usuario = get_user_model().objects.create_user(username="cotizador.baja")
        trabajador = Trabajador.objects.create(
            nombre="Cotizador", apellido_paterno="Baja",
            sexo=Trabajador.Sexo.OTRO, area=area, puesto=puesto,
            estado_laboral=Trabajador.EstadoLaboral.BAJA,
            activo=False, fecha_baja=timezone.localdate(), usuario=usuario,
        )
        PerfilUsuarioSistema.objects.create(
            usuario=usuario, rol=self.rol_operativo, trabajador=trabajador,
        )

        self.assertNotIn(usuario, obtener_cotizadores_ventas())

    def test_personal_externo_vigente_con_permiso_es_cotizador(self):
        empresa = Empresa.objects.create(
            nombre_comercial="Empresa externa prueba",
            razon_social="Empresa externa de prueba",
        )
        area = Area.objects.create(nombre="Ventas personal externo")
        usuario = get_user_model().objects.create_user(username="cotizador.externo")
        PerfilUsuarioSistema.objects.create(usuario=usuario, rol=self.rol_operativo)
        PersonalExterno.objects.create(
            usuario=usuario, empresa=empresa, area=area,
            nombre="Cotizador", apellido_paterno="Externo",
            modalidad="Colaboración externa", fecha_inicio=timezone.localdate(),
            estado=PersonalExterno.Estado.ACTIVO,
        )

        self.assertIn(usuario, obtener_cotizadores_ventas())

    def test_json_preselecciona_solo_coincidencia_exacta(self):
        self.cotizador.first_name = "Ramiro"
        self.cotizador.last_name = "Ejemplo"
        self.cotizador.save(update_fields=["first_name", "last_name"])
        form = ExpedienteServicioForm(
            site_survey=SimpleNamespace(cotizador_nombre="Rámiro Ejemplo"),
        )
        self.assertEqual(
            form.fields["cotizador_responsable"].initial,
            self.cotizador.pk,
        )

    def test_json_ambiguo_no_preselecciona_primera_coincidencia(self):
        for indice in range(2):
            usuario = get_user_model().objects.create_user(
                username=f"nombre.duplicado.{indice}",
                first_name="Nombre", last_name="Duplicado",
            )
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=self.rol_operativo)
        resolucion = resolver_cotizador_por_nombre_detallado("Nombre Duplicado")
        form = ExpedienteServicioForm(
            site_survey=SimpleNamespace(cotizador_nombre="Nombre Duplicado"),
        )
        self.assertEqual(resolucion.estado, "AMBIGUO")
        self.assertIsNone(resolucion.usuario)
        self.assertIsNone(form.fields["cotizador_responsable"].initial)
        self.assertIn("más de una cuenta", form.fields["cotizador_responsable"].help_text)

    def test_json_no_encontrado_permite_seleccion_manual_valida(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente selección manual")
        contacto = ContactoCliente.objects.create(cliente=cliente, nombre="Contacto", principal=True)
        direccion = DireccionCliente.objects.create(
            cliente=cliente, tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Sitio", direccion="Dirección", principal=True,
        )
        form = ExpedienteServicioForm(
            data={
                "cliente": cliente.pk, "contacto": contacto.pk,
                "direccion_servicio": direccion.pk,
                "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
                "descripcion_solicitud": "Solicitud", "requiere_site_survey": True,
                "cotizador_responsable": self.cotizador.pk, "activo": True,
            },
            site_survey=SimpleNamespace(cotizador_nombre="Persona no registrada"),
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["cotizador_responsable"], self.cotizador)

    def test_post_rechaza_usuario_sin_autorizacion_para_cotizar(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente cotizador inválido")
        contacto = ContactoCliente.objects.create(cliente=cliente, nombre="Contacto", principal=True)
        direccion = DireccionCliente.objects.create(
            cliente=cliente, tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Sitio", direccion="Dirección", principal=True,
        )
        form = ExpedienteServicioForm(data={
            "cliente": cliente.pk, "contacto": contacto.pk,
            "direccion_servicio": direccion.pk,
            "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
            "descripcion_solicitud": "Solicitud", "requiere_site_survey": True,
            "cotizador_responsable": self.licitaciones_sin_permiso.pk,
            "activo": True,
        })
        self.assertFalse(form.is_valid())
        self.assertIn("cotizador_responsable", form.errors)

    def test_formulario_incluye_pregunta_de_site_survey(self):
        self.assertIn("requiere_site_survey", ExpedienteServicioForm().fields)

    def test_alta_guiada_exige_contacto_y_direccion(self):
        form = ClienteForm(
            data={
                "nombre_comercial": "Cliente incompleto",
                "tipo_cliente": Cliente.TipoCliente.NUEVO,
                "activo": True,
            },
            requerir_datos_expediente=True,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("contacto_nombre", form.errors)
        self.assertIn("direccion_servicio", form.errors)

    def test_expediente_rechaza_cliente_sin_relaciones(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente incompleto")
        form = ExpedienteServicioForm(data={
            "cliente": cliente.pk,
            "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
            "descripcion_solicitud": "Solicitud",
            "requiere_site_survey": True,
            "activo": True,
        })
        self.assertFalse(form.is_valid())
        self.assertIn("contacto activo", str(form.errors))
        self.assertIn("dirección activa de servicio", str(form.errors))

    def test_expediente_acepta_cliente_completo(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente completo")
        contacto = ContactoCliente.objects.create(
            cliente=cliente,
            nombre="Contacto",
            principal=True,
        )
        direccion = DireccionCliente.objects.create(
            cliente=cliente,
            tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Sitio",
            direccion="Dirección de prueba",
            principal=True,
        )
        form = ExpedienteServicioForm(data={
            "cliente": cliente.pk,
            "contacto": contacto.pk,
            "direccion_servicio": direccion.pk,
            "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
            "descripcion_solicitud": "Solicitud",
            "requiere_site_survey": True,
            "cotizador_responsable": self.cotizador.pk,
            "activo": True,
        })
        self.assertTrue(form.is_valid(), form.errors)

    def test_expediente_acepta_cotizador_con_permiso_adicional(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente licitaciones")
        contacto = ContactoCliente.objects.create(
            cliente=cliente,
            nombre="Contacto",
            principal=True,
        )
        direccion = DireccionCliente.objects.create(
            cliente=cliente,
            tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Sitio",
            direccion="Dirección de prueba",
            principal=True,
        )
        form = ExpedienteServicioForm(data={
            "cliente": cliente.pk,
            "contacto": contacto.pk,
            "direccion_servicio": direccion.pk,
            "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
            "descripcion_solicitud": "Solicitud",
            "requiere_site_survey": True,
            "cotizador_responsable": self.licitaciones_autorizado.pk,
            "activo": True,
        })

        self.assertTrue(form.is_valid(), form.errors)

    def test_edicion_conserva_responsable_historico_sin_permiso(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente histórico")
        contacto = ContactoCliente.objects.create(
            cliente=cliente,
            nombre="Contacto histórico",
            principal=True,
        )
        direccion = DireccionCliente.objects.create(
            cliente=cliente,
            tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Sitio histórico",
            direccion="Dirección histórica",
            principal=True,
        )
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            contacto=contacto,
            direccion_servicio=direccion,
            origen_solicitud=ExpedienteServicio.OrigenSolicitud.LLAMADA,
            descripcion_solicitud="Solicitud histórica",
            cotizador_responsable=self.licitaciones_sin_permiso,
        )

        form = ExpedienteServicioForm(
            data={
                "cliente": cliente.pk,
                "contacto": contacto.pk,
                "direccion_servicio": direccion.pk,
                "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
                "descripcion_solicitud": "Solicitud histórica actualizada",
                "requiere_site_survey": True,
                "cotizador_responsable": self.licitaciones_sin_permiso.pk,
                "activo": True,
            },
            instance=expediente,
        )

        self.assertTrue(form.is_valid(), form.errors)
        expediente_actualizado = form.save()
        self.assertEqual(
            expediente_actualizado.cotizador_responsable,
            self.licitaciones_sin_permiso,
        )


class OrigenVisitaExpedienteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        rol_jefa = RolSistema.objects.create(
            nombre="Ventas - Jefatura origen visita",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        rol_operativo = RolSistema.objects.create(
            nombre="Ventas - Cotizador origen visita",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.jefa = User.objects.create_user(username="jefa-origen-visita")
        cls.cotizador = User.objects.create_user(username="cotizador-origen-visita")
        cls.admin = User.objects.create_superuser(
            username="admin-origen-visita",
            email="admin-origen-visita@example.test",
            password="prueba",
        )
        PerfilUsuarioSistema.objects.create(usuario=cls.jefa, rol=rol_jefa)
        PerfilUsuarioSistema.objects.create(usuario=cls.cotizador, rol=rol_operativo)
        modulo_ventas = ModuloSistema.objects.create(
            clave="VENTAS", nombre="Ventas origen visita",
        )
        PermisoRolModulo.objects.create(
            rol=rol_operativo, modulo=modulo_ventas,
            puede_ver=True, puede_crear=True,
        )
        cls.cliente_obj = Cliente.objects.create(nombre_comercial="Cliente visita")
        cls.contacto = ContactoCliente.objects.create(
            cliente=cls.cliente_obj,
            nombre="Contacto visita",
            principal=True,
        )
        cls.direccion = DireccionCliente.objects.create(
            cliente=cls.cliente_obj,
            tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Sitio visita",
            direccion="Dirección de visita",
            principal=True,
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def datos_expediente(self, origen):
        return {
            "cliente": self.cliente_obj.pk,
            "contacto": self.contacto.pk,
            "direccion_servicio": self.direccion.pk,
            "origen_solicitud": origen,
            "descripcion_solicitud": "Servicio solicitado presencialmente",
            "cotizador_responsable": self.cotizador.pk,
            "activo": "on",
        }

    def crear_expediente(self, origen):
        return ExpedienteServicio.objects.create(
            cliente=self.cliente_obj,
            contacto=self.contacto,
            direccion_servicio=self.direccion,
            origen_solicitud=origen,
            descripcion_solicitud="Solicitud histórica",
            responsable_ventas=self.jefa,
            cotizador_responsable=self.cotizador,
            creado_por=self.admin,
        )

    def test_registro_distingue_los_dos_tipos_de_visita(self):
        for origen in (
            ExpedienteServicio.OrigenSolicitud.VISITA_CLIENTE_GDS,
            ExpedienteServicio.OrigenSolicitud.VISITA_GDS_CLIENTE,
        ):
            with self.subTest(origen=origen):
                response = self.client.post(
                    reverse("ventas:expediente_create"),
                    self.datos_expediente(origen),
                )
                self.assertEqual(response.status_code, 302)
                self.assertTrue(
                    ExpedienteServicio.objects.filter(
                        cliente=self.cliente_obj,
                        origen_solicitud=origen,
                    ).exists()
                )


    def test_expediente_cerrado_impide_edicion_y_oculta_boton(self):
        expediente = self.crear_expediente(
            ExpedienteServicio.OrigenSolicitud.VISITA_CLIENTE_GDS
        )
        expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        expediente.save(update_fields=["estado"])

        descripcion_original = expediente.descripcion_solicitud

        url_editar = reverse(
            "ventas:expediente_update",
            args=[expediente.pk],
        )
        url_detalle = reverse(
            "ventas:expediente_detail",
            args=[expediente.pk],
        )

        # El formulario ordinario de edición no debe estar disponible.
        respuesta_get = self.client.get(url_editar)
        self.assertEqual(respuesta_get.status_code, 302)

        # Tampoco debe aceptar modificaciones mediante POST directo.
        datos = self.datos_expediente(expediente.origen_solicitud)
        datos["descripcion_solicitud"] = "MODIFICACION NO AUTORIZADA"

        respuesta_post = self.client.post(url_editar, datos)
        self.assertEqual(respuesta_post.status_code, 403)

        expediente.refresh_from_db()
        self.assertEqual(
            expediente.estado,
            ExpedienteServicio.EstadoExpediente.CERRADO,
        )
        self.assertEqual(
            expediente.descripcion_solicitud,
            descripcion_original,
        )

        # La consulta histórica continúa disponible.
        respuesta_detalle = self.client.get(url_detalle)
        self.assertEqual(respuesta_detalle.status_code, 200)
        self.assertNotContains(
            respuesta_detalle,
            url_editar + "?embed=1",
        )

    def test_edicion_conserva_cada_tipo_explicito(self):
        for origen in (
            ExpedienteServicio.OrigenSolicitud.VISITA_CLIENTE_GDS,
            ExpedienteServicio.OrigenSolicitud.VISITA_GDS_CLIENTE,
        ):
            expediente = self.crear_expediente(origen)
            with self.subTest(origen=origen):
                response = self.client.post(
                    reverse("ventas:expediente_update", args=[expediente.pk]),
                    self.datos_expediente(origen),
                )
                self.assertEqual(response.status_code, 302)
                expediente.refresh_from_db()
                self.assertEqual(expediente.origen_solicitud, origen)

    def test_detalle_y_listado_muestran_textos_explicitos(self):
        expediente_cliente = self.crear_expediente(
            ExpedienteServicio.OrigenSolicitud.VISITA_CLIENTE_GDS
        )
        expediente_gds = self.crear_expediente(
            ExpedienteServicio.OrigenSolicitud.VISITA_GDS_CLIENTE
        )

        listado = self.client.get(reverse("ventas:expedientes"))
        self.assertContains(listado, "Cliente visitó las oficinas de GDS")
        self.assertContains(listado, "Personal de GDS visitó el sitio del cliente")

        detalle_cliente = self.client.get(
            reverse("ventas:expediente_detail", args=[expediente_cliente.pk])
        )
        detalle_gds = self.client.get(
            reverse("ventas:expediente_detail", args=[expediente_gds.pk])
        )
        self.assertContains(detalle_cliente, "Cliente visitó las oficinas de GDS")
        self.assertContains(detalle_gds, "Personal de GDS visitó el sitio del cliente")

    def test_formulario_rechaza_origen_no_permitido(self):
        form = ExpedienteServicioForm(data=self.datos_expediente("VISITA_DESCONOCIDA"))
        self.assertFalse(form.is_valid())
        self.assertIn("origen_solicitud", form.errors)

    def test_visita_historica_se_conserva_sin_inferir_significado(self):
        expediente = self.crear_expediente(ExpedienteServicio.OrigenSolicitud.VISITA)

        formulario_alta = ExpedienteServicioForm()
        valores_alta = {value for value, _label in formulario_alta.fields["origen_solicitud"].choices}
        self.assertNotIn(ExpedienteServicio.OrigenSolicitud.VISITA, valores_alta)

        formulario_edicion = ExpedienteServicioForm(instance=expediente)
        valores_edicion = {
            value for value, _label in formulario_edicion.fields["origen_solicitud"].choices
        }
        self.assertIn(ExpedienteServicio.OrigenSolicitud.VISITA, valores_edicion)
        self.assertEqual(
            expediente.get_origen_solicitud_display(),
            "Visita (registro histórico sin especificar)",
        )


class ExpedienteDesdeClienteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        rol_jefa = RolSistema.objects.create(
            nombre="Ventas - Jefatura expedientes desde cliente",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        rol_operativo = RolSistema.objects.create(
            nombre="Ventas - Cotizador expedientes desde cliente",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.jefa = User.objects.create_user(username="jefa-expediente-cliente")
        cls.cotizador = User.objects.create_user(username="cotizador-expediente-cliente")
        cls.admin = User.objects.create_superuser(
            username="admin-expediente-cliente",
            email="admin-expediente-cliente@example.test",
            password="prueba",
        )
        PerfilUsuarioSistema.objects.create(usuario=cls.jefa, rol=rol_jefa)
        PerfilUsuarioSistema.objects.create(usuario=cls.cotizador, rol=rol_operativo)
        modulo_ventas = ModuloSistema.objects.create(
            clave="VENTAS", nombre="Ventas expedientes desde cliente",
        )
        PermisoRolModulo.objects.create(
            rol=rol_operativo, modulo=modulo_ventas,
            puede_ver=True, puede_crear=True,
        )

        cls.cliente = Cliente.objects.create(
            nombre_comercial="Cliente con nuevo servicio",
            telefono="2280000000",
            correo="cliente@example.test",
        )
        cls.contacto_secundario = ContactoCliente.objects.create(
            cliente=cls.cliente,
            nombre="Contacto secundario",
            telefono="2281111111",
            correo="secundario@example.test",
        )
        cls.contacto_principal = ContactoCliente.objects.create(
            cliente=cls.cliente,
            nombre="Contacto principal",
            telefono="2282222222",
            correo="principal@example.test",
            principal=True,
        )
        cls.direccion_oficina = DireccionCliente.objects.create(
            cliente=cls.cliente,
            tipo=DireccionCliente.TipoDireccion.OFICINA,
            nombre_referencia="Oficina administrativa",
            direccion="Calle Oficina 1",
            principal=True,
        )
        cls.direccion_servicio = DireccionCliente.objects.create(
            cliente=cls.cliente,
            tipo=DireccionCliente.TipoDireccion.SERVICIO,
            nombre_referencia="Planta principal",
            direccion="Calle Servicio 2",
            principal=True,
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def url_alta(self):
        return (
            reverse("ventas:expediente_create")
            + f"?cliente={self.cliente.pk}&origen=cliente&embed=1"
        )

    def test_precarga_datos_principales_desde_cliente(self):
        response = self.client.get(self.url_alta())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["cliente"], self.cliente)
        self.assertEqual(
            response.context["form"].initial["contacto"],
            self.contacto_principal,
        )
        self.assertEqual(
            response.context["form"].initial["direccion_servicio"],
            self.direccion_servicio,
        )
        self.assertEqual(
            response.context["form"].initial["telefono_contacto"],
            self.contacto_principal.telefono,
        )
        self.assertEqual(
            response.context["form"].initial["correo_contacto"],
            self.contacto_principal.correo,
        )
        self.assertTrue(response.context["desde_cliente"])
        self.assertContains(response, "Volver al cliente")

    def test_opciones_ajax_solo_incluyen_direcciones_de_servicio(self):
        response = self.client.get(
            reverse("ventas:cliente_opciones_ajax"),
            {"cliente_id": self.cliente.pk},
        )

        self.assertEqual(response.status_code, 200)
        ids = {item["id"] for item in response.json()["direcciones"]}
        self.assertEqual(ids, {self.direccion_servicio.pk})
        self.assertNotIn(self.direccion_oficina.pk, ids)

    def test_ficha_del_cliente_ofrece_crear_expediente_contextual(self):
        response = self.client.get(
            reverse("ventas:cliente_detail", args=[self.cliente.pk]) + "?embed=1"
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Crear expediente")
        self.assertContains(
            response,
            f"cliente={self.cliente.pk}&origen=cliente&embed=1",
        )

    def test_post_crea_nuevo_expediente_sin_modificar_cliente(self):
        expedientes_antes = self.cliente.expedientes.count()
        response = self.client.post(
            reverse("ventas:expediente_create"),
            {
                "origen": "cliente",
                "cliente_origen_id": self.cliente.pk,
                "cliente": self.cliente.pk,
                "contacto": self.contacto_principal.pk,
                "direccion_servicio": self.direccion_servicio.pk,
                "telefono_contacto": self.contacto_principal.telefono,
                "correo_contacto": self.contacto_principal.correo,
                "origen_solicitud": ExpedienteServicio.OrigenSolicitud.LLAMADA,
                "descripcion_solicitud": "Instalación solicitada por el cliente",
                "requiere_site_survey": "on",
                "cotizador_responsable": self.cotizador.pk,
                "activo": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.cliente.expedientes.count(), expedientes_antes + 1)
        expediente = self.cliente.expedientes.latest("pk")
        self.assertEqual(expediente.contacto, self.contacto_principal)
        self.assertEqual(expediente.direccion_servicio, self.direccion_servicio)
        self.assertEqual(expediente.responsable_ventas, self.jefa)
        self.assertEqual(expediente.creado_por, self.admin)

class RelacionCompletaResultadoAlmacenProyectosTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="proyectos-relacion-completa",
            email="proyectos-relacion@example.test",
            password="prueba",
        )
        self.client.force_login(self.usuario)
        cliente = Cliente.objects.create(nombre_comercial="Cliente resultado completo")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Resultado completo de Almacén",
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización resultado completo",
        )
        self.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion,
            expediente=expediente,
            cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.VALIDADA_ALMACEN,
            resultado_almacen_enviado=True,
        )
        almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Almacén Proyectos completo",
        )
        self.ubicacion = UbicacionAlmacen.objects.create(
            almacen=almacen,
            nombre="Rack C resultado completo",
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Resultado Proyectos")
        unidad = UnidadMedidaAlmacen.objects.create(
            nombre="Pieza resultado",
            clave="PZA-RP",
        )
        self.validaciones = []

        estados = [
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
            ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA,
            ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL,
        ]
        for partida, estado in enumerate(estados, start=1):
            producto = ProductoAlmacen.objects.create(
                codigo=f"RP-{partida:03d}",
                nombre=f"Producto solicitado {partida}",
                categoria=categoria,
                unidad=unidad,
            )
            existencia = ExistenciaAlmacen.objects.create(
                producto=producto,
                ubicacion=self.ubicacion,
                cantidad_total=Decimal("20.00"),
            )
            detalle = RequisicionMaterialVentaDetalle.objects.create(
                requisicion=self.requisicion,
                partida=partida,
                tipo="MATERIAL",
                descripcion=f"Material solicitado {partida}",
                cantidad_requerida=Decimal("10.00"),
            )
            alternativa = None
            disponible = Decimal("20.00")
            cubierto = Decimal("10.00")
            if estado == ValidacionRequisicionAlmacen.EstadoValidacion.ALTERNATIVA_PROPUESTA:
                alternativa = ProductoAlmacen.objects.create(
                    codigo="RP-ALT",
                    nombre="Switch alternativo X",
                    categoria=categoria,
                    unidad=unidad,
                )
                disponible = Decimal("0.00")
            elif estado == ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_PARCIAL:
                disponible = Decimal("4.00")
                cubierto = Decimal("4.00")

            validacion = ValidacionRequisicionAlmacen.objects.create(
                requisicion=self.requisicion,
                detalle_requisicion=detalle,
                estado=estado,
                producto_exacto=producto,
                producto_alternativo=alternativa,
                cantidad_requerida=Decimal("10.00"),
                cantidad_disponible_exacta=disponible,
                cantidad_disponible_alternativa=(
                    Decimal("10.00") if alternativa else Decimal("0.00")
                ),
                cantidad_cubierta=cubierto,
                observaciones_almacen=f"Resultado físico partida {partida}",
                requiere_decision_proyectos=estado
                != ValidacionRequisicionAlmacen.EstadoValidacion.DISPONIBLE_EXACTO,
            )
            SugerenciaTomaExistenciaRequisicion.objects.create(
                validacion=validacion,
                existencia=existencia,
                cantidad_disponible_antes=Decimal("20.00"),
                cantidad_sugerida_tomar=cubierto,
                cantidad_disponible_despues=Decimal("20.00") - cubierto,
            )
            self.validaciones.append(validacion)

        self.url_resultado = reverse(
            "ventas:proyectos_resultado_almacen",
            args=[self.requisicion.pk],
        )
        self.url_confirmar = reverse(
            "ventas:requisicion_material_confirmar_decisiones_proyectos",
            args=[self.requisicion.pk],
        )

    def _decidir(self, validacion, decision):
        return self.client.post(
            reverse(
                "ventas:requisicion_material_decidir_validacion_proyectos",
                args=[self.requisicion.pk, validacion.pk],
            ),
            {"decision_proyectos": decision},
        )

    def test_proyectos_ve_cinco_partidas_en_una_relacion_incluidas_completas(self):
        respuesta = self.client.get(self.url_resultado)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["validaciones"]), 5)
        for partida in range(1, 6):
            self.assertContains(respuesta, f"Material solicitado {partida}")
        self.assertContains(respuesta, "estado-disponible", count=3)
        self.assertContains(respuesta, "Ninguna decisión necesaria", count=3)
        self.assertContains(respuesta, self.ubicacion.nombre)
        self.assertContains(respuesta, "Resultado físico partida 1")
        self.assertNotContains(
            respuesta,
            "Cambiar la acción",
        )

    def test_alternativa_y_parcial_permanecen_pendientes_de_decision(self):
        respuesta = self.client.get(self.url_resultado)

        self.assertEqual(respuesta.context["resumen"]["pendientes"], 2)
        self.assertContains(respuesta, "Alternativa propuesta")
        self.assertContains(respuesta, "Disponible parcialmente")
        self.assertContains(respuesta, "¿Qué quieres hacer con este material?", count=2)

    def test_guardar_decision_no_confirma_y_confirmar_bloquea_otra_pendiente(self):
        alternativa = self.validaciones[3]
        self._decidir(alternativa, "ACEPTAR_ALTERNATIVA")

        self.requisicion.refresh_from_db()
        self.assertFalse(self.requisicion.proyectos_reviso_resultado_almacen)

        self.client.post(self.url_confirmar)
        self.requisicion.refresh_from_db()
        self.assertFalse(self.requisicion.proyectos_reviso_resultado_almacen)

    def test_confirmar_normaliza_completas_y_funciona_al_resolver_incidencias(self):
        self._decidir(self.validaciones[3], "ACEPTAR_ALTERNATIVA")
        self._decidir(self.validaciones[4], "CONTINUAR_CON_DISPONIBLE")

        self.client.post(self.url_confirmar)

        self.requisicion.refresh_from_db()
        self.assertTrue(self.requisicion.proyectos_reviso_resultado_almacen)
        for validacion in self.validaciones[:3]:
            validacion.refresh_from_db()
            self.assertEqual(validacion.decision_proyectos, "USAR_EXISTENCIA")

    def test_resultado_final_muestra_producto_y_cantidad_que_se_prepararan(self):
        self._decidir(self.validaciones[3], "ACEPTAR_ALTERNATIVA")
        self._decidir(self.validaciones[4], "CONTINUAR_CON_DISPONIBLE")

        respuesta = self.client.get(self.url_resultado)

        self.assertContains(respuesta, "Switch alternativo X")
        self.assertContains(respuesta, "4.00")
        self.assertContains(respuesta, "Resultado para preparación")

    def test_correccion_de_almacen_actualiza_vista_e_invalida_decision(self):
        validacion = self.validaciones[0]
        validacion.refresh_from_db()
        self.assertEqual(validacion.decision_proyectos, "SIN_ACCION")

        self.client.post(
            reverse(
                "almacen:reabrir_validacion_requisicion",
                args=[self.requisicion.pk, validacion.pk],
            ),
            {"motivo": "La existencia completa no coincide con el conteo"},
        )
        detalle = validacion.detalle_requisicion
        self.client.post(
            reverse(
                "almacen:validar_requisicion_detalle",
                args=[self.requisicion.pk, validacion.pk],
            ),
            {
                "modo_revision": "diferencia_fisica",
                "accion_validacion": "ajustar",
                f"estado_{detalle.pk}": "DISPONIBLE_PARCIAL",
                f"producto_exacto_{detalle.pk}": validacion.producto_exacto_id,
                f"producto_alternativo_{detalle.pk}": "",
                f"cantidad_disponible_exacta_{detalle.pk}": "3",
                f"cantidad_disponible_alternativa_{detalle.pk}": "0",
                f"cantidad_cubierta_{detalle.pk}": "3",
                f"observaciones_almacen_{detalle.pk}": "Conteo corregido: solo tres piezas",
            },
        )

        validacion.refresh_from_db()
        respuesta = self.client.get(self.url_resultado)
        self.assertEqual(validacion.decision_proyectos, "PENDIENTE")
        self.assertEqual(validacion.estado, "DISPONIBLE_PARCIAL")
        self.assertContains(respuesta, "Conteo corregido: solo tres piezas")
        self.assertContains(respuesta, "Disponible parcialmente")


class CotizacionDescripcionManualDireccionTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="admin-descripcion-manual",
            password="prueba",
            email="descripcion@example.com",
        )
        self.client.force_login(self.usuario)
        self.cliente = Cliente.objects.create(
            nombre_comercial="Cliente descripción manual",
        )
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio para probar conceptos manuales",
            requiere_site_survey=False,
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            creado_por=self.usuario,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización con concepto manual",
            creada_por=self.usuario,
        )

    def test_descripcion_manual_aparece_en_direccion_desde_primer_guardado(self):
        descripcion = (
            "Suministro e instalación especial.\n"
            "Incluye fijación, configuración y pruebas finales."
        )
        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_agregar_manual",
                args=[self.cotizacion.pk],
            ),
            {
                "tipo": CotizacionDetalle.TipoConcepto.SERVICIO,
                "cantidad": "1.00",
                "descripcion": descripcion,
                "unidad": "SERV",
                "clave_sat": "81112100",
                "unidad_sat": "E48",
                "costo_unitario": "1500.00",
                "porcentaje_ganancia": "30.00",
            },
        )
        self.assertEqual(respuesta.status_code, 302)

        detalle = self.cotizacion.detalles.get()
        self.assertEqual(detalle.descripcion, descripcion)

        direccion = self.client.get(
            reverse(
                "direccion:autorizaciones_cotizacion_detail",
                args=[self.cotizacion.pk],
            )
        )
        self.assertEqual(direccion.status_code, 200)
        self.assertContains(direccion, "Suministro e instalación especial.")
        self.assertContains(
            direccion,
            "Incluye fijación, configuración y pruebas finales.",
        )

    def test_guardado_global_persiste_descripcion_antes_de_direccion(self):
        detalle = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            cantidad=Decimal("1.00"),
            nombre_concepto="Servicio manual",
            descripcion="Descripción anterior",
            unidad="SERV",
            costo_unitario=Decimal("1000.00"),
            porcentaje_ganancia=Decimal("25.00"),
        )
        descripcion_nueva = "Descripción definitiva visible para Dirección"
        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_detalles_guardar_cambios_ajax",
                args=[self.cotizacion.pk],
            ),
            data=json.dumps(
                {
                    "detalles": [
                        {
                            "id": detalle.pk,
                            "cantidad": "1.00",
                            "clave_sat": "81112100",
                            "costo_unitario": "1000.00",
                            "porcentaje_ganancia": "25.00",
                            "nombre_concepto": "Servicio manual",
                            "descripcion": descripcion_nueva,
                        }
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()["ok"])

        detalle.refresh_from_db()
        self.assertEqual(detalle.descripcion, descripcion_nueva)

        direccion = self.client.get(
            reverse(
                "direccion:autorizaciones_cotizacion_detail",
                args=[self.cotizacion.pk],
            )
        )
        self.assertContains(direccion, descripcion_nueva)

    def test_cotizador_publica_scripts_actualizados_de_guardado_y_envio(self):
        respuesta = self.client.get(
            reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
        )
        self.assertContains(respuesta, "guardar_cambios.js?v=")
        self.assertContains(respuesta, "enviar_direccion.js?v=2")


class CotizacionValidacionImagenesTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="admin-validacion-imagen",
            password="prueba",
            email="imagen@example.com",
        )
        self.client.force_login(self.usuario)
        self.cliente = Cliente.objects.create(
            nombre_comercial="Cliente validación imagen",
        )
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio para validar imágenes",
            requiere_site_survey=False,
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            creado_por=self.usuario,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización con validación de imágenes",
            creada_por=self.usuario,
        )

    def crear_detalle(self, *, tipo, partida=1, imagen=False):
        detalle = CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=partida,
            tipo=tipo,
            cantidad=Decimal("1.00"),
            nombre_concepto=f"Concepto partida {partida}",
            descripcion=f"Descripción completa de partida {partida}",
            unidad="PZA",
            clave_sat="31162800",
            unidad_sat="H87",
            costo_unitario=Decimal("100.00"),
            porcentaje_ganancia=Decimal("25.00"),
        )
        if imagen:
            CotizacionDetalle.objects.filter(pk=detalle.pk).update(
                imagen_manual=f"ventas/cotizaciones/conceptos/prueba-{detalle.pk}.png"
            )
            detalle.refresh_from_db()
        return detalle

    def test_producto_sin_imagen_identifica_partida_y_bloquea(self):
        detalle = self.crear_detalle(
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            partida=3,
        )

        resultado = validar_cotizacion(self.cotizacion)
        errores_imagen = [
            error
            for error in resultado["errores"]
            if error["codigo"] == "IMAGEN_PRODUCTO_FALTANTE"
        ]

        self.assertFalse(resultado["puede_validar"])
        self.assertEqual(len(errores_imagen), 1)
        self.assertEqual(errores_imagen[0]["detalle_id"], detalle.pk)
        self.assertEqual(errores_imagen[0]["partida"], 3)
        self.assertIn("partida 3", errores_imagen[0]["mensaje"])
        self.assertIn("Concepto partida 3", errores_imagen[0]["mensaje"])

    def test_servicio_y_mano_de_obra_no_requieren_imagen(self):
        self.crear_detalle(
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            partida=1,
        )
        self.crear_detalle(
            tipo=CotizacionDetalle.TipoConcepto.MANO_OBRA,
            partida=2,
        )

        resultado = validar_cotizacion(self.cotizacion)

        self.assertFalse(
            any(
                error["codigo"] == "IMAGEN_PRODUCTO_FALTANTE"
                for error in resultado["errores"]
            )
        )

    def test_producto_manual_con_imagen_cumple_validacion_de_foto(self):
        self.crear_detalle(
            tipo=CotizacionDetalle.TipoConcepto.EQUIPO,
            imagen=True,
        )

        resultado = validar_cotizacion(self.cotizacion)

        self.assertFalse(
            any(
                error["codigo"] == "IMAGEN_PRODUCTO_FALTANTE"
                for error in resultado["errores"]
            )
        )

    def test_envio_a_direccion_revalida_y_bloquea_imagen_faltante(self):
        self.crear_detalle(
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
        )
        self.cotizacion.validada = True
        self.cotizacion.validada_en = timezone.now()
        self.cotizacion.validada_por = self.usuario
        self.cotizacion.recalcular_totales()
        self.cotizacion.save(
            update_fields=["validada", "validada_en", "validada_por"]
        )

        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_enviar_revision",
                args=[self.cotizacion.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 302)
        self.cotizacion.refresh_from_db()
        self.assertEqual(
            self.cotizacion.estado,
            Cotizacion.EstadoCotizacion.BORRADOR,
        )
        self.assertFalse(self.cotizacion.validada)
        self.assertTrue(
            any(
                error["codigo"] == "IMAGEN_PRODUCTO_FALTANTE"
                for error in self.cotizacion.resultado_validacion["errores"]
            )
        )


class CotizacionesAceptadasSaldoTotalTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="admin-saldo-total",
            password="prueba",
            email="saldo@example.com",
        )
        self.client.force_login(self.usuario)
        self.cliente = Cliente.objects.create(
            nombre_comercial="Cliente saldo total",
        )
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud="Servicio con anticipo",
            requiere_site_survey=False,
            creado_por=self.usuario,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Cotización aceptada con saldo",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            total=Decimal("10000.00"),
            creada_por=self.usuario,
        )

    def test_anticipo_cubierto_aun_muestra_resto_del_total(self):
        control = ControlAnticipoCotizacion.objects.create(
            cotizacion=self.cotizacion,
            porcentaje_requerido=Decimal("70.00"),
            monto_requerido=Decimal("7000.00"),
            monto_recibido=Decimal("7000.00"),
            estado=ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO,
        )

        self.assertEqual(control.saldo_pendiente, Decimal("0.00"))
        self.assertEqual(control.saldo_total_pendiente, Decimal("3000.00"))

        respuesta = self.client.get(
            reverse("ventas:cotizaciones_aceptadas")
        )
        control_renderizado = respuesta.context["cotizaciones"][0].control_anticipo_obj
        self.assertEqual(
            control_renderizado.saldo_total_pendiente,
            Decimal("3000.00"),
        )
        self.assertContains(respuesta, "Saldo total pendiente")
        self.assertContains(respuesta, "Total menos pagos registrados")

    def test_saldo_total_resta_todos_los_pagos_y_no_baja_de_cero(self):
        control = ControlAnticipoCotizacion.objects.create(
            cotizacion=self.cotizacion,
            monto_requerido=Decimal("7000.00"),
            monto_recibido=Decimal("4000.00"),
        )
        self.assertEqual(control.saldo_total_pendiente, Decimal("6000.00"))

        control.monto_recibido = Decimal("11000.00")
        self.assertEqual(control.saldo_total_pendiente, Decimal("0.00"))

    def test_sin_control_muestra_total_completo_como_pendiente(self):
        respuesta = self.client.get(
            reverse("ventas:cotizaciones_aceptadas")
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Sin pagos registrados")


class PagosMultiplesCotizacionTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser(
            username="pagos-multiples",
            password="prueba",
            email="pagos-multiples@example.test",
        )
        self.client.force_login(self.usuario)
        cliente = Cliente.objects.create(nombre_comercial="Cliente pagos múltiples")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente,
            descripcion_solicitud="Servicio con pagos múltiples",
            requiere_site_survey=False,
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente,
            cliente=cliente,
            asunto="Cotización pagos múltiples",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            total=Decimal("1000.00"),
        )

    def _pagar(self, monto, **kwargs):
        return registrar_pago_cotizacion(
            self.cotizacion.pk,
            self.usuario,
            Decimal(monto),
            timezone.localdate(),
            kwargs.get("forma_pago", "Transferencia"),
            kwargs.get("referencia", "REF-PAGO"),
            kwargs.get("observaciones", "Pago de prueba"),
            kwargs.get("porcentaje", Decimal("70.00")),
        )

    def _requisicion(self, **extra):
        defaults = {
            "cotizacion": self.cotizacion,
            "expediente": self.cotizacion.expediente,
            "cliente": self.cotizacion.cliente,
        }
        defaults.update(extra)
        return RequisicionMaterialVenta.objects.create(**defaults)

    def test_pago_historico_mas_nuevo_abono_no_duplica_historico(self):
        control = ControlAnticipoCotizacion.objects.create(
            cotizacion=self.cotizacion,
            monto_requerido=Decimal("700.00"),
            monto_recibido=Decimal("300.00"),
            estado=ControlAnticipoCotizacion.EstadoAnticipo.PARCIAL,
        )

        pago, control = self._pagar("200.00")

        self.assertEqual(pago.monto, Decimal("200.00"))
        self.assertEqual(control.monto_recibido, Decimal("500.00"))
        self.assertEqual(PagoCotizacion.objects.count(), 1)

    def test_efectivo_no_exige_referencia(self):
        pago, _ = self._pagar(
            "100.00",
            forma_pago="Efectivo",
            referencia="",
        )
        self.assertIsNone(pago.referencia_pago)

    def test_efectivo_descarta_referencia_residual_manipulada(self):
        pago, _ = self._pagar(
            "100.00",
            forma_pago="Efectivo",
            referencia="REFERENCIA-ANTERIOR",
        )
        self.assertIsNone(pago.referencia_pago)

    def test_transferencia_exige_referencia_verificable(self):
        with self.assertRaisesRegex(ErrorPagoCotizacion, "referencia verificable"):
            self._pagar(
                "100.00",
                forma_pago="Transferencia",
                referencia="",
            )
        self.assertFalse(PagoCotizacion.objects.exists())

    def test_formulario_deja_referencia_bajo_control_dinamico(self):
        respuesta = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        self.assertContains(respuesta, "js-anticipo-referencia-grupo")
        self.assertContains(respuesta, "js-anticipo-referencia")
        self.assertNotContains(
            respuesta,
            'class="form-control js-anticipo-referencia" required',
        )

    def test_reenvio_con_misma_clave_es_idempotente(self):
        clave = uuid.uuid4()
        primero, control = registrar_pago_cotizacion(
            self.cotizacion.pk,
            self.usuario,
            Decimal("100.00"),
            timezone.localdate(),
            "Efectivo",
            "",
            "Pago idempotente",
            Decimal("70.00"),
            clave,
        )
        repetido, control_repetido = registrar_pago_cotizacion(
            self.cotizacion.pk,
            self.usuario,
            Decimal("100.00"),
            timezone.localdate(),
            "Efectivo",
            "",
            "Pago idempotente",
            Decimal("70.00"),
            clave,
        )
        self.assertEqual(repetido.pk, primero.pk)
        self.assertEqual(control_repetido.pk, control.pk)
        self.assertEqual(PagoCotizacion.objects.count(), 1)
        self.assertEqual(control_repetido.monto_recibido, Decimal("100.00"))

        with self.assertRaisesRegex(ErrorPagoCotizacion, "datos diferentes"):
            registrar_pago_cotizacion(
                self.cotizacion.pk,
                self.usuario,
                Decimal("101.00"),
                timezone.localdate(),
                "Efectivo",
                "",
                "Pago idempotente",
                Decimal("70.00"),
                clave,
            )
        self.assertEqual(PagoCotizacion.objects.count(), 1)

    def test_expediente_cerrado_rechaza_nuevos_pagos(self):
        expediente = self.cotizacion.expediente
        expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        expediente.save(update_fields=["estado", "actualizado_en"])
        with self.assertRaisesRegex(ErrorPagoCotizacion, "expediente cerrado"):
            self._pagar("100.00", forma_pago="Efectivo", referencia="")
        self.assertFalse(PagoCotizacion.objects.exists())

    def test_endpoint_cerrado_no_crea_control_ni_pago(self):
        expediente = self.cotizacion.expediente
        expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        expediente.save(update_fields=["estado", "actualizado_en"])
        respuesta = self.client.post(
            reverse(
                "ventas:cotizacion_registrar_anticipo",
                args=[self.cotizacion.pk],
            ),
            {
                "porcentaje_requerido": "70.00",
                "monto_pago": "100.00",
                "forma_pago": "Efectivo",
                "fecha_pago": timezone.localdate().isoformat(),
                "clave_idempotencia": str(uuid.uuid4()),
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(PagoCotizacion.objects.exists())
        self.assertFalse(
            ControlAnticipoCotizacion.objects.filter(
                cotizacion=self.cotizacion
            ).exists()
        )

    def test_expediente_cerrado_permite_consultar_historial_solo_lectura(self):
        self._pagar(
            "1000.00",
            forma_pago="Transferencia",
            referencia="LIQUIDACION-CERRADA",
        )
        expediente = self.cotizacion.expediente
        expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        expediente.save(update_fields=["estado", "actualizado_en"])

        respuesta = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        self.assertContains(respuesta, "Consultar pagos")
        self.assertContains(respuesta, "Historial de pagos")
        self.assertContains(respuesta, "LIQUIDACION-CERRADA")
        self.assertContains(respuesta, "Transferencia")
        self.assertContains(respuesta, self.usuario.username)
        self.assertNotContains(respuesta, "Pagos cerrados")
        self.assertNotContains(respuesta, "Guardar seguimiento")
        self.assertNotContains(respuesta, 'name="monto_pago"')

    def test_cerrado_prevalece_sobre_revision_intermedia_sin_ocultar_finanzas(self):
        self._pagar("1000.00")
        requisicion = RequisicionMaterialVenta.objects.get(cotizacion=self.cotizacion)
        requisicion.resultado_almacen_enviado = True
        requisicion.save(update_fields=["resultado_almacen_enviado", "actualizado_en"])
        expediente = self.cotizacion.expediente
        expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        expediente.save(update_fields=["estado", "actualizado_en"])

        respuesta = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        self.assertContains(respuesta, "Liquidada")
        self.assertContains(respuesta, "Servicio cerrado")
        self.assertNotContains(respuesta, "En revisi\u00f3n de Proyectos")

    def test_abierto_con_anticipo_cubierto_conserva_saldo_y_revision(self):
        self._pagar("700.00")
        requisicion = RequisicionMaterialVenta.objects.get(cotizacion=self.cotizacion)
        requisicion.resultado_almacen_enviado = True
        requisicion.save(update_fields=["resultado_almacen_enviado", "actualizado_en"])

        respuesta = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        self.assertContains(respuesta, "Anticipo cubierto \u00b7 saldo pendiente")
        self.assertContains(respuesta, "En revisi\u00f3n de Proyectos")
        self.assertContains(respuesta, "$300.00")

    def test_visita_sucesiva_pendiente_no_se_muestra_como_servicio_concluido(self):
        requisicion = self._requisicion(
            resultado_almacen_enviado=True,
            proyectos_reviso_resultado_almacen=True,
        )
        primera = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=1,
            estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
        )
        vale = ValeSalidaAlmacen.objects.create(
            preparacion=primera,
            folio="VS-ESTADOS-0001",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        ConclusionVisitaAlmacen.objects.create(
            vale=vale,
            resultado=ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,
            resumen_trabajo="Primera visita terminada.",
            pendientes="Continuar en otra visita.",
            registrada_por=self.usuario,
        )
        PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion,
            numero_visita=2,
            estado=PreparacionServicioAlmacen.Estado.PENDIENTE,
        )

        respuesta = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        self.assertContains(respuesta, "Visita sucesiva pendiente")
        self.assertNotContains(respuesta, "Trabajo concluido \u00b7 cierre pendiente")

    def test_cotizacion_adicional_no_reactiva_logistica_del_expediente(self):
        expediente = self.cotizacion.expediente
        expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        expediente.save(update_fields=["estado", "actualizado_en"])
        crear_cotizacion_con_folio_prueba(
            expediente=expediente,
            cliente=self.cotizacion.cliente,
            asunto="Adicional posterior",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            tipo_cotizacion=Cotizacion.TipoCotizacion.ADICIONAL,
            cotizacion_original=self.cotizacion,
            total=Decimal("50.00"),
        )

        respuesta = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        expediente.refresh_from_db()
        self.assertEqual(expediente.estado, ExpedienteServicio.EstadoExpediente.CERRADO)
        self.assertContains(respuesta, "Servicio cerrado", count=2)

    def test_liquidada_con_expediente_abierto_es_solo_consulta(self):
        self._pagar(
            "1000.00",
            forma_pago="Efectivo",
            referencia="",
        )
        self.cotizacion.expediente.refresh_from_db()
        self.assertNotEqual(
            self.cotizacion.expediente.estado,
            ExpedienteServicio.EstadoExpediente.CERRADO,
        )

        respuesta = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        self.assertContains(respuesta, "Consultar pagos")
        self.assertContains(respuesta, "Liquidada")
        self.assertContains(respuesta, "Sin referencia bancaria")
        self.assertNotContains(respuesta, "Guardar seguimiento")

    def test_anticipo_y_segundo_pago_se_acumulan(self):
        self._pagar("700.00")
        _, control = self._pagar("100.00")

        self.assertEqual(control.monto_recibido, Decimal("800.00"))
        self.assertEqual(control.estado, ControlAnticipoCotizacion.EstadoAnticipo.RECIBIDO)
        self.assertEqual(PagoCotizacion.objects.count(), 2)

    def test_varios_pagos_parciales_conservan_movimientos(self):
        for monto in ("100.00", "150.00", "250.00"):
            self._pagar(monto)

        control = ControlAnticipoCotizacion.objects.get(cotizacion=self.cotizacion)
        self.assertEqual(control.monto_recibido, Decimal("500.00"))
        self.assertEqual(
            list(PagoCotizacion.objects.values_list("monto", flat=True)),
            [Decimal("250.00"), Decimal("150.00"), Decimal("100.00")],
        )

    def test_restante_completo_liquida_exactamente(self):
        self._pagar("325.00")
        _, control = self._pagar("675.00")

        self.assertEqual(control.monto_recibido, Decimal("1000.00"))
        self.assertEqual(control.saldo_total_pendiente, Decimal("0.00"))

    def test_no_permite_exceder_saldo(self):
        self._pagar("900.00")
        with self.assertRaisesRegex(ErrorPagoCotizacion, "saldo pendiente"):
            self._pagar("101.00")
        self.assertEqual(PagoCotizacion.objects.count(), 1)

    def test_no_permite_pago_cero_o_negativo(self):
        for monto in ("0.00", "-1.00"):
            with self.subTest(monto=monto):
                with self.assertRaisesRegex(ErrorPagoCotizacion, "mayor a cero"):
                    self._pagar(monto)
        self.assertFalse(PagoCotizacion.objects.exists())

    def test_no_permite_pago_despues_de_liquidar(self):
        self._pagar("1000.00")
        with self.assertRaisesRegex(ErrorPagoCotizacion, "totalmente liquidada"):
            self._pagar("1.00")
        self.assertEqual(PagoCotizacion.objects.count(), 1)

    def test_pago_completo_desde_inicio(self):
        pago, control = self._pagar("1000.00")
        self.assertEqual(pago.monto, self.cotizacion.total)
        self.assertEqual(control.saldo_total_pendiente, Decimal("0.00"))

    def test_segundo_registro_usa_acumulado_actual_bajo_bloqueo(self):
        self._pagar("600.00")
        self._pagar("400.00")
        with self.assertRaises(ErrorPagoCotizacion):
            self._pagar("1.00")
        control = ControlAnticipoCotizacion.objects.get(cotizacion=self.cotizacion)
        self.assertEqual(control.monto_recibido, Decimal("1000.00"))
        self.assertEqual(PagoCotizacion.objects.count(), 2)

    def test_endpoint_agrega_abonos_y_muestra_historial(self):
        url = reverse("ventas:cotizacion_registrar_anticipo", args=[self.cotizacion.pk])
        for monto, referencia in (("300.00", "ABONO-1"), ("200.00", "ABONO-2")):
            respuesta = self.client.post(
                url,
                {
                    "porcentaje_requerido": "70.00",
                    "monto_pago": monto,
                    "forma_pago": "Transferencia",
                    "referencia_pago": referencia,
                    "fecha_pago": timezone.localdate().isoformat(),
                },
            )
            self.assertEqual(respuesta.status_code, 302)

        control = ControlAnticipoCotizacion.objects.get(cotizacion=self.cotizacion)
        self.assertEqual(control.monto_recibido, Decimal("500.00"))
        self.assertEqual(PagoCotizacion.objects.count(), 2)
        listado = self.client.get(reverse("ventas:cotizaciones_aceptadas"))
        self.assertContains(listado, "ABONO-1")
        self.assertContains(listado, "ABONO-2")
        self.assertContains(listado, "Cubrir saldo restante")
