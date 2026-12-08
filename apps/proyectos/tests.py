from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import resolve, reverse
from datetime import time, timedelta
from decimal import Decimal
from unittest.mock import patch
from django.utils import timezone

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    SolicitudReprogramacionAlmacen,
    ValidacionRequisicionAlmacen,
    ValeSalidaAlmacen,
)
from apps.almacen.services import preparacion_enviada_almacen
from apps.almacen.services.disponibilidad_personal import (
    estado_disponibilidad_trabajador,
)
from apps.direccion.models import Empresa
from apps.recursos_humanos.models import (
    Area, PersonalExterno, PersonaOperativa, Puesto, Trabajador,
)
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
)

from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from apps.proyectos import views as proyectos_views
from apps.sistema.models import (
    ModuloSistema,
    NotificacionSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from apps.sistema.services.permisos_service import usuario_tiene_permiso


class ProyectosIndexTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.create(
            clave="PROYECTOS",
            nombre="Proyectos",
        )
        cls.rol = RolSistema.objects.create(
            nombre="Proyectos prueba",
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.usuario_autorizado = get_user_model().objects.create_user(
            username="proyectos-autorizado",
            password="prueba",
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_autorizado,
            rol=cls.rol,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol,
            modulo=cls.modulo,
            puede_ver=True,
        )
        cls.usuario_sin_permiso = get_user_model().objects.create_user(
            username="proyectos-sin-permiso",
            password="prueba",
        )

    def test_url_principal_existe_y_resuelve_namespace(self):
        url = reverse("proyectos:index")

        self.assertEqual(url, "/proyectos/")
        self.assertEqual(resolve(url).view_name, "proyectos:index")

    def test_usuario_con_permiso_puede_acceder(self):
        self.client.force_login(self.usuario_autorizado)

        response = self.client.get(reverse("proyectos:index"))

        self.assertEqual(response.status_code, 200)

    def test_usuario_inactivo_no_conserva_permiso_de_proyectos(self):
        self.usuario_autorizado.is_active = False
        self.usuario_autorizado.save(update_fields=["is_active"])
        self.assertFalse(usuario_tiene_permiso(self.usuario_autorizado, "PROYECTOS", "ver"))

    def test_usuario_sin_permiso_recibe_acceso_denegado(self):
        self.client.force_login(self.usuario_sin_permiso)

        response = self.client.get(reverse("proyectos:index"))

        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "sistema/acceso_denegado.html")

    def test_vista_utiliza_template_de_proyectos(self):
        self.client.force_login(self.usuario_autorizado)

        response = self.client.get(reverse("proyectos:index"))

        self.assertTemplateUsed(response, "proyectos/index.html")

    def test_proyectos_no_ofrece_autorizacion_postoperativa(self):
        self.client.force_login(self.usuario_autorizado)
        response = self.client.get(reverse("proyectos:index"))
        self.assertNotContains(response, "Revisión postoperativa")

        permiso = PermisoRolModulo.objects.get(rol=self.rol, modulo=self.modulo)
        permiso.puede_autorizar = True
        permiso.save(update_fields=("puede_autorizar",))
        response = self.client.get(reverse("proyectos:index"))
        self.assertNotContains(response, "Revisión postoperativa")
        self.assertNotContains(response, reverse("proyectos:cierres_postoperativos") + "?embed=1")

    def test_app_solo_declara_modelo_postoperativo_autorizado(self):
        # La migración 0001 de Proyectos incorpora este registro institucional.
        # Conservar el contrato estricto: no se admiten otros modelos propios.
        modelos = {modelo._meta.label for modelo in apps.get_app_config("proyectos").get_models()}
        self.assertEqual(modelos, {"proyectos.AutorizacionFacturacionPostoperativa"})

    def test_urls_operativas_utilizan_namespace_proyectos(self):
        casos = (
            ("proyectos:cotizaciones_aprobadas", (), proyectos_views.proyectos_cotizaciones_aprobadas),
            ("proyectos:generar_requisicion", (1,), proyectos_views.cotizacion_generar_requisicion_material),
            ("proyectos:requisicion_detail", (1,), proyectos_views.requisicion_material_detail),
            ("proyectos:enviar_requisicion_almacen", (1,), proyectos_views.proyectos_enviar_requisicion_almacen),
            ("proyectos:resultado_almacen", (1,), proyectos_views.proyectos_resultado_almacen),
            ("proyectos:decidir_validacion", (1, 2), proyectos_views.requisicion_material_decidir_validacion_proyectos),
            ("proyectos:confirmar_decisiones", (1,), proyectos_views.requisicion_material_confirmar_decisiones_proyectos),
            ("proyectos:programar_visita", (1, 2), proyectos_views.proyectos_programar_visita),
            ("proyectos:consultar_programacion", (1, 2), proyectos_views.proyectos_consultar_programacion),
            ("proyectos:servicios_programados", (), proyectos_views.servicios_programados_index),
            ("proyectos:resultados_almacen", (), proyectos_views.proyectos_resultados_almacen_index),
            ("proyectos:conciliacion_visita", (1,), proyectos_views.proyectos_conciliacion_visita),
            ("proyectos:conciliacion_servicio", (1,), proyectos_views.proyectos_conciliacion_servicio),
            ("proyectos:conclusion_visita", (1,), proyectos_views.conclusion_visita),
            ("proyectos:preparar_siguiente_visita", (1,), proyectos_views.preparar_siguiente_visita),
            ("proyectos:enviar_siguiente_visita_almacen", (1,), proyectos_views.enviar_siguiente_visita_almacen),
            ("proyectos:cerrar_servicio", (1,), proyectos_views.cerrar_servicio),
        )

        for nombre, args, vista in casos:
            with self.subTest(nombre=nombre):
                self.assertIs(resolve(reverse(nombre, args=args)).func, vista)


class PersonalProgramadoRequisicionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="PROYECTOS", nombre="Proyectos")
        modulo_direccion = ModuloSistema.objects.create(
            clave="DIRECCION", nombre="Dirección"
        )
        rol = RolSistema.objects.create(
            nombre="Consulta programación", area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.usuario = get_user_model().objects.create_user(username="proyectos-programacion")
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        cls.permiso_proyectos = PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo, puede_ver=True
        )
        cls.sin_permiso = get_user_model().objects.create_user(username="sin-proyectos-programacion")
        rol_direccion = RolSistema.objects.create(
            nombre="Dirección programación",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.usuario_direccion = get_user_model().objects.create_user(
            username="direccion-programacion"
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_direccion, rol=rol_direccion
        )
        PermisoRolModulo.objects.create(
            rol=rol_direccion,
            modulo=modulo_direccion,
            puede_ver=True,
            puede_editar=True,
        )
        area = Area.objects.create(nombre="Técnicos")
        puesto = Puesto.objects.create(nombre="Operativo de área")

        def trabajador(numero, nombre):
            return Trabajador.objects.create(
                nombre=nombre, apellido_paterno="Prueba", sexo=Trabajador.Sexo.OTRO,
                curp=f"PROG{numero:014d}"[:18], rfc=f"PROG{numero:09d}"[:13],
                area=area, puesto=puesto, salario_real_diario="500.00",
                estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
                puede_realizar_instalaciones=True,
            )

        cls.responsable_anterior = trabajador(1, "Responsable anterior")
        cls.responsable_vigente = trabajador(2, "Responsable vigente")
        cls.participante = trabajador(3, "Participante adicional")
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
        for indice, responsable in enumerate(
            (cls.responsable_anterior, cls.responsable_vigente), start=1
        ):
            cuenta = get_user_model().objects.create_user(
                username=f"responsable-programacion-{indice}"
            )
            responsable.usuario = cuenta
            responsable.save(update_fields=["usuario", "actualizado_en"])
            PerfilUsuarioSistema.objects.create(
                usuario=cuenta,
                trabajador=responsable,
                rol=rol_tecnico,
                activo=True,
            )
        cliente = Cliente.objects.create(nombre_comercial="Cliente programación")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Servicio con visitas"
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=cls.expediente, cliente=cliente, asunto="Programación",
            fecha_envio_proyectos=timezone.now(),
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=cls.expediente, cliente=cliente
        )
        cls.programada = PreparacionServicioAlmacen.objects.create(
            requisicion=cls.requisicion, numero_visita=1,
            fecha_programada=timezone.localdate() + timedelta(days=1),
            hora_programada=time(9, 30),
        )
        cls.programada.instaladores_programados.add(cls.responsable_vigente)
        cls.programada.participantes_adicionales.add(cls.participante)
        cls.pendiente = PreparacionServicioAlmacen.objects.create(
            requisicion=cls.requisicion, numero_visita=2
        )

    def test_fixture_cotizacion_usa_registro_folio_central(self):
        from apps.ventas.models import RegistroFolioCotizacion

        registro = self.programada.requisicion.cotizacion.registro_folio
        self.assertEqual(registro.estado, RegistroFolioCotizacion.Estado.UTILIZADO)
        self.assertEqual(registro.origen, RegistroFolioCotizacion.Origen.SIPRES)
        self.assertEqual(registro.cotizacion.consecutivo, registro.consecutivo)

    def test_bandeja_servicios_programados_solo_lista_visitas_con_fecha(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse("proyectos:servicios_programados"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, "proyectos/servicios/programados.html")
        self.assertEqual(
            [item.pk for item in respuesta.context["pagina"].object_list],
            [self.programada.pk],
        )
        self.assertContains(
            respuesta,
            reverse("proyectos:consultar_programacion", args=[self.requisicion.pk, self.programada.pk]),
        )

    def test_bandeja_notificacion_filtra_visita_individual_y_no_exige_editar(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse("proyectos:servicios_programados"), {"visita": str(self.programada.pk)}
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["pagina"].object_list), 1)
        respuesta = self.client.get(
            reverse("proyectos:servicios_programados"), {"visita": str(self.pendiente.pk)}
        )
        self.assertEqual(len(respuesta.context["pagina"].object_list), 0)
        self.assertEqual(self.client.post(reverse("proyectos:servicios_programados")).status_code, 405)

    def test_almacen_sin_proyectos_no_puede_acceder_a_resultado_tecnico(self):
        modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        rol = RolSistema.objects.create(
            nombre="Almacén sin Proyectos",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        usuario = get_user_model().objects.create_user(username="almacen-solo-test")
        PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
        PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo, puede_ver=True,
            puede_crear=True, puede_editar=True,
        )
        self.client.force_login(usuario)
        self.assertEqual(
            self.client.get(reverse("proyectos:servicios_programados")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("proyectos:resultados_almacen")).status_code, 403
        )
        self.assertEqual(
            self.client.post(reverse("proyectos:conclusion_visita", args=[99999]),
                             {"resultado": "TRABAJO_CONCLUIDO"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("proyectos:cerrar_servicio", args=[99999])).status_code,
            403,
        )
        # Las rutas legacy bajo /almacen/ también deben denegar esta acción.
        self.assertEqual(
            self.client.post(reverse("almacen:conclusion_visita", args=[99999]),
                             {"resultado": "TRABAJO_CONCLUIDO"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse("almacen:cerrar_servicio", args=[99999])).status_code,
            403,
        )

    def test_direccion_sin_permiso_proyectos_no_ve_bandeja(self):
        self.client.force_login(self.usuario_direccion)
        self.assertEqual(
            self.client.get(reverse("proyectos:servicios_programados")).status_code, 403
        )

    def test_renderiza_personal_vigente_por_visita_y_pendiente(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse("proyectos:requisicion_detail", args=[self.requisicion.pk]) + "?embed=1&origen=proyectos_aprobadas"
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Personal asignado por Dirección")
        self.assertContains(respuesta, self.responsable_vigente.nombre_completo)
        self.assertContains(respuesta, self.participante.nombre_completo)
        self.assertContains(respuesta, "Pendiente de programación por Dirección")
        self.assertNotContains(respuesta, "Reprogramar servicio")

    def test_programa_externo_tecnico_y_acompanante_con_identidad_canonica(self):
        empresa = Empresa.objects.create(
            nombre_comercial="GDS externa pruebas",
            razon_social="GDS externa pruebas",
        )
        externo_tecnico = PersonalExterno.objects.create(
            nombre="Técnico", apellido_paterno="Externo",
            empresa=empresa, area=self.responsable_vigente.area,
            puesto=self.responsable_vigente.puesto,
            modalidad="Residencia profesional",
            fecha_inicio=timezone.localdate() - timedelta(days=30),
        )
        usuario_tecnico = get_user_model().objects.create_user("tecnico-externo-programacion")
        externo_tecnico.usuario = usuario_tecnico
        externo_tecnico.save(update_fields=["usuario", "actualizado_en"])
        rol_tecnico = RolSistema.objects.get(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.TECNICOS,
                RolSistema.Jerarquia.OPERATIVO_AREA,
            )
        )
        PerfilUsuarioSistema.objects.create(usuario=usuario_tecnico, rol=rol_tecnico)
        persona_tecnica = PersonaOperativa.objects.create(
            personal_externo=externo_tecnico, usuario=usuario_tecnico
        )
        externo_acompanante = PersonalExterno.objects.create(
            nombre="Acompañante", apellido_paterno="Externo",
            empresa=empresa, area=self.responsable_vigente.area,
            puesto=self.responsable_vigente.puesto,
            modalidad="Servicio social",
            fecha_inicio=timezone.localdate() - timedelta(days=10),
        )
        persona_acompanante = PersonaOperativa.objects.create(
            personal_externo=externo_acompanante
        )
        self.client.force_login(self.usuario_direccion)
        respuesta = self.client.post(
            reverse(
                "direccion:programar_servicio",
                args=[self.requisicion.pk, self.pendiente.pk],
            ),
            {
                "fecha_programada": (timezone.localdate() + timedelta(days=3)).isoformat(),
                "hora_programada": "10:00",
                "instaladores": [f"persona:{persona_tecnica.pk}"],
                "participantes_adicionales": [f"persona:{persona_acompanante.pk}"],
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(list(self.pendiente.instaladores_operativos.all()), [persona_tecnica])
        self.assertEqual(list(self.pendiente.participantes_operativos.all()), [persona_acompanante])
        participaciones = self.pendiente.participaciones_personal.filter(
            estado=ParticipacionServicioAlmacen.Estado.ASIGNADA
        )
        self.assertEqual(
            set(participaciones.values_list("persona_operativa_id", flat=True)),
            {persona_tecnica.pk, persona_acompanante.pk},
        )

    def test_externo_sin_rol_tecnico_no_puede_ser_instalador(self):
        empresa = Empresa.objects.create(
            nombre_comercial="Empresa externo sin rol",
            razon_social="Empresa externo sin rol",
        )
        externo = PersonalExterno.objects.create(
            nombre="Sin", apellido_paterno="Rol técnico", empresa=empresa,
            area=self.responsable_vigente.area, puesto=self.responsable_vigente.puesto,
            modalidad="Pasantía", fecha_inicio=timezone.localdate(),
        )
        persona = PersonaOperativa.objects.create(personal_externo=externo)
        self.client.force_login(self.usuario_direccion)
        respuesta = self.client.post(
            reverse(
                "direccion:programar_servicio",
                args=[self.requisicion.pk, self.pendiente.pk],
            ),
            {
                "fecha_programada": (timezone.localdate() + timedelta(days=3)).isoformat(),
                "instaladores": [f"persona:{persona.pk}"],
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "rol técnico autorizado")
        self.assertFalse(self.pendiente.instaladores_operativos.exists())

    def test_reasignacion_muestra_solo_relacion_vigente(self):
        self.programada.instaladores_programados.set([self.responsable_anterior])
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse("proyectos:requisicion_detail", args=[self.requisicion.pk]))
        self.assertContains(respuesta, self.responsable_anterior.nombre_completo)
        self.assertNotContains(respuesta, self.responsable_vigente.nombre_completo)

    def test_requiere_permiso_proyectos_ver(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.get(reverse("proyectos:requisicion_detail", args=[self.requisicion.pk]))
        self.assertEqual(respuesta.status_code, 403)

    def test_origen_ventas_inaccesible_usa_regresos_seguros_de_proyectos(self):
        self.client.force_login(self.usuario)
        detalle = self.client.get(
            reverse("proyectos:requisicion_detail", args=[self.requisicion.pk]),
            {"embed": 1, "origen": "aceptadas"},
        )
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(
            detalle, f'{reverse("proyectos:cotizaciones_aprobadas")}?embed=1'
        )
        self.assertNotContains(
            detalle, f'{reverse("ventas:cotizaciones_aceptadas")}?embed=1'
        )

        resultado = self.client.get(
            reverse("proyectos:resultado_almacen", args=[self.requisicion.pk]),
            {"embed": 1, "origen": "aceptadas"},
        )
        self.assertEqual(resultado.status_code, 200)
        self.assertContains(
            resultado, f'{reverse("proyectos:resultados_almacen")}?embed=1'
        )
        self.assertNotContains(
            resultado, f'{reverse("ventas:cotizaciones_aceptadas")}?embed=1'
        )

    def test_origen_desconocido_no_se_convierte_en_url_de_retorno(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse("proyectos:requisicion_detail", args=[self.requisicion.pk]),
            {"origen": "https://externo.invalid/robo"},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta, f'{reverse("proyectos:cotizaciones_aprobadas")}?embed=1'
        )
        self.assertNotContains(respuesta, "externo.invalid")

    def test_resultado_cerrado_muestra_historico_y_no_reprogramacion(self):
        self.pendiente.delete()
        self.requisicion.proyectos_reviso_resultado_almacen = True
        self.requisicion.save(update_fields=["proyectos_reviso_resultado_almacen", "actualizado_en"])
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado", "actualizado_en"])
        vale = ValeSalidaAlmacen.objects.create(
            preparacion=self.programada,
            folio="VS-PROY-CERRADO",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        ConclusionVisitaAlmacen.objects.create(
            vale=vale,
            resultado=ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            resumen_trabajo="Servicio concluido en sitio.",
            registrada_por=self.usuario,
        )
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse("proyectos:resultado_almacen", args=[self.requisicion.pk]))
        self.assertContains(respuesta, "Servicio cerrado")
        self.assertContains(respuesta, "Trabajo concluido")
        self.assertContains(respuesta, "Ver programación")
        self.assertNotContains(respuesta, "Reprogramar servicio")
        self.assertNotContains(respuesta, "Confirmar y enviar instrucción a Almacén")

    def test_reprogramacion_distingue_participacion_cancelada_y_vigente(self):
        inicio = timezone.now() + timedelta(days=1)
        cancelada = ParticipacionServicioAlmacen.objects.create(
            preparacion=self.programada,
            trabajador=self.responsable_vigente,
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=inicio,
            estado=ParticipacionServicioAlmacen.Estado.CANCELADA,
            fecha_cancelacion=timezone.now(),
            motivo_cancelacion="Reserva sustituida por reprogramación.",
        )
        vigente = ParticipacionServicioAlmacen.objects.create(
            preparacion=self.programada,
            trabajador=self.responsable_vigente,
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=inicio,
        )
        ParticipacionServicioAlmacen.objects.create(
            preparacion=self.programada,
            trabajador=self.responsable_anterior,
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=inicio,
            estado=ParticipacionServicioAlmacen.Estado.CANCELADA,
            fecha_cancelacion=timezone.now(),
        )
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado", "actualizado_en"])

        self.client.force_login(self.usuario_direccion)
        respuesta = self.client.get(
            reverse(
                "direccion:programar_servicio",
                args=[self.requisicion.pk, self.programada.pk],
            )
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Participación vigente")
        self.assertContains(respuesta, "Historial cerrado")
        self.assertContains(respuesta, f"Registro #{cancelada.pk}")
        self.assertContains(respuesta, f"Registro #{vigente.pk}")
        self.assertContains(respuesta, "Reserva sustituida por reprogramación")

        estado_cancelado = estado_disponibilidad_trabajador(
            self.responsable_anterior
        )
        estado_vigente = estado_disponibilidad_trabajador(self.responsable_vigente)
        self.assertFalse(estado_cancelado.bloquea)
        self.assertTrue(estado_vigente.bloquea)

    def test_direccion_consulta_resultado_sin_acciones_de_proyectos(self):
        detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=self.requisicion,
            partida=1,
            tipo="MATERIAL",
            descripcion="Material de consulta Dirección",
            cantidad_requerida=Decimal("1.00"),
            unidad="PZA",
        )
        validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=self.requisicion,
            detalle_requisicion=detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            requiere_decision_proyectos=True,
        )
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.save(
            update_fields=["resultado_almacen_enviado", "actualizado_en"]
        )
        self.client.force_login(self.usuario_direccion)
        url = reverse("proyectos:resultado_almacen", args=[self.requisicion.pk])

        respuesta = self.client.get(
            url, {"embed": 1, "origen": "direccion_programacion"}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Consulta de solo lectura")
        self.assertContains(
            respuesta, f'{reverse("direccion:programacion_servicios")}?embed=1'
        )
        self.assertNotContains(
            respuesta,
            reverse(
                "proyectos:decidir_validacion",
                args=[self.requisicion.pk, validacion.pk],
            ),
        )
        self.assertEqual(self.client.post(url).status_code, 405)
        self.assertEqual(
            self.client.post(
                reverse(
                    "proyectos:decidir_validacion",
                    args=[self.requisicion.pk, validacion.pk],
                )
            ).status_code,
            403,
        )

    def test_direccion_no_accede_a_resultado_aun_no_emitido_por_almacen(self):
        self.requisicion.resultado_almacen_enviado = False
        self.requisicion.save(
            update_fields=["resultado_almacen_enviado", "actualizado_en"]
        )
        self.client.force_login(self.usuario_direccion)

        respuesta = self.client.get(
            reverse("proyectos:resultado_almacen", args=[self.requisicion.pk])
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_envio_requisicion_solo_visible_con_permiso_crear(self):
        self.client.force_login(self.usuario)
        url_detalle = reverse(
            "proyectos:requisicion_detail", args=[self.requisicion.pk]
        )
        url_envio = reverse(
            "proyectos:enviar_requisicion_almacen", args=[self.requisicion.pk]
        )

        consulta = self.client.get(url_detalle)
        self.assertEqual(consulta.status_code, 200)
        self.assertNotContains(consulta, url_envio)
        self.assertEqual(self.client.post(url_envio).status_code, 403)

        self.permiso_proyectos.puede_crear = True
        self.permiso_proyectos.save(update_fields=["puede_crear"])
        consulta = self.client.get(url_detalle)
        self.assertContains(consulta, url_envio)

    def test_decidir_y_confirmar_solo_visibles_con_permiso_editar(self):
        detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=self.requisicion,
            partida=1,
            tipo="MATERIAL",
            descripcion="Material sujeto a decisión",
            cantidad_requerida=Decimal("2.00"),
            unidad="PZA",
        )
        validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=self.requisicion,
            detalle_requisicion=detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            requiere_decision_proyectos=True,
        )
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.save(
            update_fields=["resultado_almacen_enviado", "actualizado_en"]
        )
        self.client.force_login(self.usuario)
        url_resultado = reverse(
            "proyectos:resultado_almacen", args=[self.requisicion.pk]
        )
        url_decidir = reverse(
            "proyectos:decidir_validacion",
            args=[self.requisicion.pk, validacion.pk],
        )
        url_confirmar = reverse(
            "proyectos:confirmar_decisiones", args=[self.requisicion.pk]
        )

        consulta = self.client.get(url_resultado)
        self.assertEqual(consulta.status_code, 200)
        self.assertContains(consulta, "Consulta de solo lectura")
        self.assertNotContains(consulta, url_decidir)
        self.assertNotContains(consulta, url_confirmar)
        self.assertEqual(self.client.post(url_decidir).status_code, 403)
        self.assertEqual(self.client.post(url_confirmar).status_code, 403)

        self.permiso_proyectos.puede_editar = True
        self.permiso_proyectos.save(update_fields=["puede_editar"])
        consulta = self.client.get(url_resultado)
        self.assertContains(consulta, url_decidir)

        validacion.decision_proyectos = (
            ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_TODO
        )
        validacion.requiere_decision_proyectos = False
        validacion.save(
            update_fields=["decision_proyectos", "requiere_decision_proyectos"]
        )
        consulta = self.client.get(url_resultado)
        self.assertContains(consulta, url_confirmar)

    def test_resultados_alinea_acciones_con_editar_y_crear(self):
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.save(
            update_fields=["resultado_almacen_enviado", "actualizado_en"]
        )
        vale = ValeSalidaAlmacen.objects.create(
            preparacion=self.pendiente,
            folio="VS-PERMISOS-ACCIONES",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        url_resultados = reverse("proyectos:resultados_almacen")
        url_definir = reverse("proyectos:conclusion_visita", args=[vale.pk])
        url_preparar = reverse(
            "proyectos:preparar_siguiente_visita", args=[self.requisicion.pk]
        )
        self.client.force_login(self.usuario)

        consulta = self.client.get(url_resultados)
        self.assertNotContains(consulta, url_definir)
        self.assertEqual(self.client.get(url_definir).status_code, 403)

        self.permiso_proyectos.puede_editar = True
        self.permiso_proyectos.save(update_fields=["puede_editar"])
        consulta = self.client.get(url_resultados)
        self.assertContains(consulta, url_definir)

        ConclusionVisitaAlmacen.objects.create(
            vale=vale,
            resultado=ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,
            resumen_trabajo="Se requiere continuidad.",
            registrada_por=self.usuario,
        )
        self.permiso_proyectos.puede_editar = False
        self.permiso_proyectos.save(update_fields=["puede_editar"])
        consulta = self.client.get(url_resultados)
        self.assertNotContains(consulta, url_preparar)
        self.assertEqual(self.client.get(url_preparar).status_code, 403)

        self.permiso_proyectos.puede_crear = True
        self.permiso_proyectos.save(update_fields=["puede_crear"])
        consulta = self.client.get(url_resultados)
        self.assertContains(consulta, url_preparar)

    def test_direccion_programa_visita_adicional_sin_enviarla_y_notifica_proyectos(self):
        fecha = timezone.localdate() + timedelta(days=4)
        url_programar = reverse(
            "direccion:programar_servicio",
            args=[self.requisicion.pk, self.pendiente.pk],
        )
        url_envio = reverse(
            "proyectos:enviar_siguiente_visita_almacen", args=[self.pendiente.pk]
        )
        self.client.force_login(self.usuario_direccion)

        respuesta = self.client.post(
            url_programar,
            {
                "fecha_programada": fecha.isoformat(),
                "hora_programada": "11:30",
                "instaladores": [str(self.responsable_vigente.pk)],
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.pendiente.refresh_from_db()
        self.assertEqual(self.pendiente.fecha_programada, fecha)
        self.assertEqual(
            self.pendiente.estado, PreparacionServicioAlmacen.Estado.PENDIENTE
        )
        self.assertIsNone(self.pendiente.fecha_solicitud)
        self.assertFalse(preparacion_enviada_almacen(self.pendiente))

        notificacion = NotificacionSistema.objects.get(
            referencia_modelo=clave_evento_flujo("VISITA_PROGRAMADA_DIRECCION"),
            referencia_id=self.pendiente.pk,
        )
        self.assertEqual(
            notificacion.modulo_destino,
            NotificacionSistema.ModuloDestino.PROYECTOS,
        )
        self.assertEqual(
            notificacion.url_destino,
            f"{reverse('proyectos:servicios_programados')}?embed=1&visita={self.pendiente.pk}",
        )

        consulta = self.client.get(url_programar)
        self.assertContains(consulta, "Programación guardada")
        self.assertContains(consulta, "Pendiente de confirmación por Proyectos")
        self.assertNotContains(consulta, url_envio)
        self.assertEqual(self.client.post(url_envio).status_code, 403)

    def test_programacion_nueva_muestra_acompanantes_colapsados(self):
        self.client.force_login(self.usuario_direccion)
        respuesta = self.client.get(
            reverse(
                "direccion:programar_servicio",
                args=[self.requisicion.pk, self.pendiente.pk],
            )
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta, "Personal adicional que asistirá al servicio (opcional)"
        )
        self.assertContains(respuesta, 'aria-expanded="false"')
        self.assertContains(
            respuesta, 'id="personalAdicionalServicio"\n                 class="collapse"'
        )
        self.assertContains(respuesta, 'class="js-participantes-count">0</span>')
        self.assertContains(respuesta, "Responsables técnicos del servicio *")

    def test_programacion_existente_expande_acompanantes_y_muestra_contador(self):
        self.client.force_login(self.usuario_direccion)
        respuesta = self.client.get(
            reverse(
                "direccion:programar_servicio",
                args=[self.requisicion.pk, self.programada.pk],
            )
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'aria-expanded="true"')
        self.assertContains(respuesta, 'class="collapse show"')
        self.assertContains(respuesta, 'class="js-participantes-count">1</span>')
        self.assertContains(
            respuesta,
            f'name="participantes_adicionales"\n                               value="{self.participante.pk}"',
        )

    def test_error_conserva_acompanante_y_expande_seccion(self):
        self.client.force_login(self.usuario_direccion)
        respuesta = self.client.post(
            reverse(
                "direccion:programar_servicio",
                args=[self.requisicion.pk, self.pendiente.pk],
            ),
            {
                "fecha_programada": "",
                "hora_programada": "09:00",
                "instaladores": [str(self.responsable_vigente.pk)],
                "participantes_adicionales": [str(self.participante.pk)],
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'aria-expanded="true"')
        self.assertContains(respuesta, 'class="collapse show"')
        self.assertContains(respuesta, 'class="js-participantes-count">1</span>')
        self.assertContains(
            respuesta,
            f'value="{self.participante.pk}"\n                               \n                               checked',
        )

    def test_direccion_iniciar_ahora_resuelve_solicitud_y_notifica_areas(self):
        creada_en = timezone.now() - timedelta(minutes=20)
        horario_original = timezone.now() + timedelta(days=1)
        solicitud = SolicitudReprogramacionAlmacen.objects.create(
            preparacion=self.programada,
            clave_programacion=f"inicio-ahora-vista:{self.programada.pk}",
            horario_vigente=horario_original,
            horario_solicitado=creada_en,
            horario_minimo=creada_en + timedelta(minutes=5),
            motivo="Almacén requiere entregar en este momento.",
            solicitada_por=self.usuario,
            creada_en=creada_en,
        )
        url = reverse(
            "direccion:programar_servicio",
            args=[self.requisicion.pk, self.programada.pk],
        )
        self.client.force_login(self.usuario_direccion)
        consulta = self.client.get(url)
        self.assertContains(consulta, "Iniciar ahora")
        confirmacion = timezone.now()
        from unittest.mock import patch
        with patch(
            "apps.almacen.services.visitas.timezone.now",
            return_value=confirmacion,
        ):
            respuesta = self.client.post(
                url,
                {
                    "iniciar_ahora": "1",
                    "instaladores": [str(self.responsable_vigente.pk)],
                    "observaciones_programacion": "Inicio confirmado por Dirección.",
                },
            )

        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db()
        self.programada.refresh_from_db()
        self.assertEqual(
            solicitud.estado, SolicitudReprogramacionAlmacen.Estado.ATENDIDA
        )
        self.assertEqual(solicitud.horario_aplicado, confirmacion)
        self.assertEqual(self.programada.fecha_programada, timezone.localtime(confirmacion).date())
        for destino in (
            NotificacionSistema.ModuloDestino.ALMACEN,
            NotificacionSistema.ModuloDestino.PROYECTOS,
        ):
            self.assertTrue(
                NotificacionSistema.objects.filter(
                    referencia_modelo=clave_evento_flujo(
                        "SERVICIO_REPROGRAMADO_POR_DIRECCION"
                    ),
                    referencia_id=solicitud.pk,
                    modulo_destino=destino,
                ).exists()
            )

    def test_proyectos_envia_visita_programada_una_sola_vez(self):
        self.pendiente.fecha_programada = timezone.localdate() + timedelta(days=4)
        self.pendiente.hora_programada = time(11, 30)
        self.pendiente.save(
            update_fields=["fecha_programada", "hora_programada", "actualizado_en"]
        )
        self.pendiente.instaladores_programados.add(self.responsable_vigente)
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.save(
            update_fields=["resultado_almacen_enviado", "actualizado_en"]
        )
        url_resultados = reverse("proyectos:resultados_almacen")
        url_envio = reverse(
            "proyectos:enviar_siguiente_visita_almacen", args=[self.pendiente.pk]
        )
        self.client.force_login(self.usuario)

        consulta = self.client.get(url_resultados)
        self.assertContains(consulta, "Lista para enviar a Almacén")
        self.assertNotContains(consulta, f'action="{url_envio}"')
        self.assertEqual(self.client.post(url_envio).status_code, 403)
        self.assertFalse(preparacion_enviada_almacen(self.pendiente))

        self.permiso_proyectos.puede_crear = True
        self.permiso_proyectos.save(update_fields=["puede_crear"])
        consulta = self.client.get(url_resultados)
        self.assertContains(consulta, f'action="{url_envio}"')

        self.assertEqual(self.client.post(url_envio).status_code, 302)
        self.pendiente.refresh_from_db()
        self.assertEqual(
            self.pendiente.estado,
            PreparacionServicioAlmacen.Estado.EN_PREPARACION,
        )
        self.assertIsNotNone(self.pendiente.fecha_solicitud)
        self.assertTrue(preparacion_enviada_almacen(self.pendiente))
        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo=clave_evento_flujo("VISITA_ADICIONAL_SOLICITADA"),
                referencia_id=self.pendiente.pk,
            ).count(),
            1,
        )

        self.assertEqual(self.client.post(url_envio).status_code, 302)
        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo=clave_evento_flujo("VISITA_ADICIONAL_SOLICITADA"),
                referencia_id=self.pendiente.pk,
            ).count(),
            1,
        )
        consulta = self.client.get(url_resultados)
        self.assertContains(consulta, "Enviada a Almacén")
        self.assertNotContains(consulta, f'action="{url_envio}"')

    def test_envio_sucesivo_conserva_bloqueos_operativos_y_excluye_visita_inicial(self):
        self.permiso_proyectos.puede_crear = True
        self.permiso_proyectos.save(update_fields=["puede_crear"])
        self.client.force_login(self.usuario)

        url_pendiente = reverse(
            "proyectos:enviar_siguiente_visita_almacen", args=[self.pendiente.pk]
        )
        self.assertEqual(self.client.post(url_pendiente).status_code, 302)
        self.pendiente.refresh_from_db()
        self.assertIsNone(self.pendiente.fecha_solicitud)

        url_inicial = reverse(
            "proyectos:enviar_siguiente_visita_almacen", args=[self.programada.pk]
        )
        self.assertEqual(self.client.post(url_inicial).status_code, 302)
        self.programada.refresh_from_db()
        self.assertIsNone(self.programada.fecha_solicitud)

        self.pendiente.fecha_programada = timezone.localdate() + timedelta(days=4)
        self.pendiente.save(update_fields=["fecha_programada", "actualizado_en"])
        self.pendiente.instaladores_programados.add(self.responsable_vigente)
        self.expediente.estado = ExpedienteServicio.EstadoExpediente.CERRADO
        self.expediente.save(update_fields=["estado", "actualizado_en"])
        self.assertEqual(self.client.post(url_pendiente).status_code, 302)
        self.pendiente.refresh_from_db()
        self.assertIsNone(self.pendiente.fecha_solicitud)

    def test_proyectos_consulta_programacion_sin_permiso_de_edicion_direccion(self):
        self.client.force_login(self.usuario)
        url = reverse(
            "proyectos:consultar_programacion",
            args=[self.requisicion.pk, self.programada.pk],
        )
        respuesta = self.client.get(url, {"embed": "1"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Programación de solo lectura")
        self.assertNotContains(respuesta, 'name="fecha_programada"')
        self.assertNotContains(respuesta, "Guardar reprogramación")
        self.assertEqual(self.client.post(url, {}).status_code, 405)
        url_retorno = f"{reverse('proyectos:servicios_programados')}?embed=1"
        self.assertEqual(respuesta.context["url_volver_programacion"], url_retorno)
        self.assertContains(respuesta, f'href="{url_retorno}"')
        self.assertEqual(self.client.get(url_retorno).status_code, 200)

    def test_direccion_regresa_a_su_propia_bandeja_de_programacion(self):
        self.client.force_login(self.usuario_direccion)
        url = reverse(
            "direccion:programar_servicio",
            args=[self.requisicion.pk, self.programada.pk],
        )
        respuesta = self.client.get(url, {"embed": "1"})
        self.assertEqual(respuesta.status_code, 200)
        url_retorno = f"{reverse('direccion:programacion_servicios')}?embed=1"
        self.assertEqual(respuesta.context["url_volver_programacion"], url_retorno)
        self.assertContains(respuesta, f'href="{url_retorno}"')

    def test_usuario_proyectos_no_puede_invocar_programacion_direccion(self):
        self.client.force_login(self.usuario)
        url = reverse(
            "direccion:programar_servicio",
            args=[self.requisicion.pk, self.programada.pk],
        )
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"fecha_programada": "2030-01-01"}).status_code, 403)

    def test_nueva_visita_pendiente_identifica_responsabilidad_de_direccion(self):
        self.requisicion.proyectos_reviso_resultado_almacen = True
        self.requisicion.save(update_fields=["proyectos_reviso_resultado_almacen", "actualizado_en"])
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse("proyectos:resultado_almacen", args=[self.requisicion.pk]))
        self.assertContains(respuesta, "Pendiente de programación por Dirección")
        self.assertContains(respuesta, "Consultar visita")
        self.assertNotContains(respuesta, "Programar servicio")

    def test_resultados_distingue_decision_materiales_y_resultado_visita(self):
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.proyectos_reviso_resultado_almacen = True
        self.requisicion.save(update_fields=[
            "resultado_almacen_enviado", "proyectos_reviso_resultado_almacen", "actualizado_en"
        ])
        vale = ValeSalidaAlmacen.objects.create(
            preparacion=self.pendiente,
            folio="VS-RESULTADO-NAVEGACION",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        ConclusionVisitaAlmacen.objects.create(
            vale=vale,
            resultado=ConclusionVisitaAlmacen.Resultado.REQUIERE_OTRA_VISITA,
            resumen_trabajo="Resultado disponible para consulta.",
            registrada_por=self.usuario,
        )
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse("proyectos:resultados_almacen"))
        self.assertContains(respuesta, "Ver decisión de materiales")
        self.assertContains(respuesta, "Ver resultado de la visita")
        self.assertContains(
            respuesta,
            reverse("proyectos:resultado_almacen", args=[self.requisicion.pk]),
        )
        self.assertContains(
            respuesta,
            reverse(
                "proyectos:consultar_programacion",
                args=[self.requisicion.pk, self.pendiente.pk],
            ),
        )
        self.assertNotContains(respuesta, "Consultar decisión")

    def test_resultados_almacen_conserva_permiso_proyectos_ver(self):
        self.client.force_login(self.sin_permiso)
        self.assertEqual(
            self.client.get(reverse("proyectos:resultados_almacen")).status_code,
            403,
        )

    def test_urls_legacy_de_ventas_apuntan_a_vistas_de_proyectos(self):
        casos = (
            ("ventas:proyectos_cotizaciones_aprobadas", (), proyectos_views.proyectos_cotizaciones_aprobadas),
            ("ventas:cotizacion_generar_requisicion_material", (1,), proyectos_views.cotizacion_generar_requisicion_material),
            ("ventas:proyectos_enviar_requisicion_almacen", (1,), proyectos_views.proyectos_enviar_requisicion_almacen),
            ("ventas:proyectos_resultado_almacen", (1,), proyectos_views.proyectos_resultado_almacen),
            ("ventas:requisicion_material_decidir_validacion_proyectos", (1, 2), proyectos_views.requisicion_material_decidir_validacion_proyectos),
            ("ventas:requisicion_material_confirmar_decisiones_proyectos", (1,), proyectos_views.requisicion_material_confirmar_decisiones_proyectos),
            ("ventas:proyectos_programar_visita", (1, 2), proyectos_views.proyectos_programar_visita),
            ("ventas:proyectos_resultados_almacen", (), proyectos_views.proyectos_resultados_almacen_index),
            ("ventas:proyectos_conciliacion_visita", (1,), proyectos_views.proyectos_conciliacion_visita),
            ("ventas:proyectos_conciliacion_servicio", (1,), proyectos_views.proyectos_conciliacion_servicio),
        )

        for nombre, args, vista in casos:
            with self.subTest(nombre=nombre):
                self.assertIs(resolve(reverse(nombre, args=args)).func, vista)

    def test_urls_legacy_de_almacen_apuntan_a_vistas_de_proyectos(self):
        casos = (
            ("almacen:conclusion_visita", (1,), proyectos_views.conclusion_visita),
            ("almacen:preparar_siguiente_visita", (1,), proyectos_views.preparar_siguiente_visita),
            ("almacen:enviar_siguiente_visita_almacen", (1,), proyectos_views.enviar_siguiente_visita_almacen),
            ("almacen:cerrar_servicio", (1,), proyectos_views.cerrar_servicio),
        )

        for nombre, args, vista in casos:
            with self.subTest(nombre=nombre):
                self.assertIs(resolve(reverse(nombre, args=args)).func, vista)


@override_settings(
    COTIZACION_FOLIO_MODO="PRUEBAS_AUTOMATICO",
    COTIZACION_FOLIO_PERMITIR_MODO_PRUEBAS=True,
)
class ConclusionTecnicaSeparadaPagoTests(TestCase):
    """Pruebas de integración HTTP con el cierre simulado en la frontera.

    Validan la semántica transaccional de la vista. Los controles reales de
    inventario y saldo conservan sus pruebas de servicio independientes.
    """

    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(
            clave="PROYECTOS", nombre="Proyectos cierre técnico"
        )
        rol = RolSistema.objects.create(
            nombre="Proyectos cierre técnico",
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.usuario = get_user_model().objects.create_user(
            username="proyectos-cierre-tecnico", password="solo-test"
        )
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        PermisoRolModulo.objects.create(
            rol=rol, modulo=modulo, puede_ver=True, puede_editar=True
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente cierre técnico")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Prueba de conclusión"
        )
        # Esta prueba examina el cierre técnico, no la asignación de folios.
        # La excepción de folios se limita a crear la fixture aislada de SQLite.
        with patch("apps.ventas.services.folios_cotizacion.validar_cotizacion_nueva"):
            cotizacion = Cotizacion.objects.create(
                expediente=cls.expediente, cliente=cliente,
                asunto="Prueba de separación técnica", consecutivo=93001,
            )
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=cls.expediente, cliente=cliente
        )
        preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=requisicion, numero_visita=1,
        )
        cls.vale = ValeSalidaAlmacen.objects.create(
            preparacion=preparacion, folio="VS-CIERRE-TECNICO-TEST",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def _registrar_conclusion_controlada(self, vale_id, usuario, resultado,
                                        resumen, pendientes, evidencia):
        conclusion, _ = ConclusionVisitaAlmacen.objects.get_or_create(
            vale_id=vale_id,
            defaults={
                "resultado": resultado,
                "resumen_trabajo": resumen or "Conclusión registrada",
                "pendientes": pendientes,
                "registrada_por": usuario,
            },
        )
        return conclusion

    def test_saldo_pendiente_conserva_conclusion_sin_cerrar_ni_notificar(self):
        from unittest.mock import patch
        from apps.almacen.services.visitas import ErrorPagoPendienteServicio

        with (
            patch("apps.proyectos.views.registrar_conclusion_visita",
                  side_effect=self._registrar_conclusion_controlada),
            patch("apps.proyectos.views.cerrar_servicio_desde_visita",
                  side_effect=ErrorPagoPendienteServicio("Saldo pendiente")),
            patch("apps.proyectos.views.resolver_evento_flujo"),
            patch("apps.proyectos.views.notificar_evento_flujo") as notificar,
            patch("apps.proyectos.views.registrar_rechazo_servicio") as auditoria,
        ):
            respuesta = self.client.post(
                reverse("proyectos:conclusion_visita", args=[self.vale.pk]),
                {"resultado": "TRABAJO_CONCLUIDO", "observaciones": "Terminado"},
            )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(ConclusionVisitaAlmacen.objects.filter(vale=self.vale).count(), 1)
        self.expediente.refresh_from_db()
        self.assertNotEqual(
            self.expediente.estado, ExpedienteServicio.EstadoExpediente.CERRADO
        )
        notificar.assert_not_called()
        auditoria.assert_called_once()

    def test_otros_errores_siguen_revirtiendo_conclusion(self):
        from unittest.mock import patch
        from apps.almacen.services.visitas import ErrorConclusionVisita

        with (
            patch("apps.proyectos.views.registrar_conclusion_visita",
                  side_effect=self._registrar_conclusion_controlada),
            patch("apps.proyectos.views.cerrar_servicio_desde_visita",
                  side_effect=ErrorConclusionVisita("Material sin conciliar")),
            patch("apps.proyectos.views.resolver_evento_flujo"),
            patch("apps.proyectos.views.notificar_evento_flujo") as notificar,
            patch("apps.proyectos.views.registrar_rechazo_servicio"),
        ):
            respuesta = self.client.post(
                reverse("proyectos:conclusion_visita", args=[self.vale.pk]),
                {"resultado": "TRABAJO_CONCLUIDO", "observaciones": "Terminado"},
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(ConclusionVisitaAlmacen.objects.filter(vale=self.vale).exists())
        notificar.assert_not_called()

    def test_cierre_exitoso_conserva_notificacion_existente(self):
        from unittest.mock import patch

        with (
            patch("apps.proyectos.views.registrar_conclusion_visita",
                  side_effect=self._registrar_conclusion_controlada),
            patch("apps.proyectos.views.cerrar_servicio_desde_visita",
                  return_value=self.expediente) as cierre,
            patch("apps.proyectos.views.resolver_evento_flujo"),
            patch("apps.proyectos.views.notificar_evento_flujo") as notificar,
        ):
            respuesta = self.client.post(
                reverse("proyectos:conclusion_visita", args=[self.vale.pk]),
                {"resultado": "TRABAJO_CONCLUIDO", "observaciones": "Terminado"},
            )
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(ConclusionVisitaAlmacen.objects.filter(vale=self.vale).exists())
        cierre.assert_called_once()
        self.assertEqual(notificar.call_args.kwargs["evento"], "SERVICIO_CONCLUIDO")

    def test_resultado_otra_visita_no_intenta_cierre(self):
        from unittest.mock import patch

        with (
            patch("apps.proyectos.views.registrar_conclusion_visita",
                  side_effect=self._registrar_conclusion_controlada),
            patch("apps.proyectos.views.cerrar_servicio_desde_visita") as cierre,
            patch("apps.proyectos.views.resolver_evento_flujo"),
        ):
            respuesta = self.client.post(
                reverse("proyectos:conclusion_visita", args=[self.vale.pk]),
                {"resultado": "REQUIERE_OTRA_VISITA", "pendientes": "Nueva visita"},
            )
        self.assertEqual(respuesta.status_code, 302)
        cierre.assert_not_called()


@override_settings(
    COTIZACION_FOLIO_MODO="PRUEBAS_AUTOMATICO",
    COTIZACION_FOLIO_PERMITIR_MODO_PRUEBAS=True,
)
class EvaluadorPreparacionSoloLecturaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cliente = Cliente.objects.create(nombre_comercial="Cliente evaluador")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Evaluación postoperativa"
        )
        # Un folio ficticio es suficiente para probar el evaluador de lectura.
        with patch("apps.ventas.services.folios_cotizacion.validar_cotizacion_nueva"):
            cls.cotizacion = Cotizacion.objects.create(
                cliente=cliente, expediente=cls.expediente,
                asunto="Evaluación", consecutivo=93002,
                estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            )

    def test_sin_requisicion_bloquea_sin_crear_registros(self):
        from apps.proyectos.services.evaluacion_facturacion import (
            evaluar_preparacion_autorizacion,
        )
        cantidad_antes = RequisicionMaterialVenta.objects.count()
        resultado = evaluar_preparacion_autorizacion(self.cotizacion.pk)
        self.assertFalse(resultado.preparada_para_revision)
        self.assertFalse(resultado.autorizada_para_facturar)
        self.assertIn("requisición", " ".join(resultado.bloqueos))
        self.assertEqual(RequisicionMaterialVenta.objects.count(), cantidad_antes)

    def test_una_version_antigua_no_se_recupera(self):
        from apps.proyectos.services.evaluacion_facturacion import (
            evaluar_preparacion_autorizacion,
        )
        with patch("apps.ventas.services.folios_cotizacion.validar_cotizacion_nueva"):
            Cotizacion.objects.create(
                cliente=self.cotizacion.cliente, expediente=self.expediente,
                asunto="Nueva versión rechazada", consecutivo=93002,
                version=2, estado=Cotizacion.EstadoCotizacion.RECHAZADA,
            )
        resultado = evaluar_preparacion_autorizacion(self.cotizacion.pk)
        self.assertFalse(resultado.preparada_para_revision)
        self.assertTrue(any("versión comercial posterior" in b for b in resultado.bloqueos))
