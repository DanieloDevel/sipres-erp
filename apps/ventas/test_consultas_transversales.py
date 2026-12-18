from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from unittest.mock import patch
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    RequisicionMaterialVentaDetalle,
    SiteSurveyEntrada,
)


class ConsultasTransversalesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulos = {
            clave: ModuloSistema.objects.create(clave=clave, nombre=f"{clave} transversal")
            for clave in ("VENTAS", "PROYECTOS", "DIRECCION", "ALMACEN")
        }
        cls.ventas = cls._usuario("lector-ventas", "VENTAS", "VENTAS")
        cls.proyectos = cls._usuario("lector-proyectos", "PROYECTOS", "PROYECTOS")
        cls.direccion = cls._usuario("lector-direccion", "DIRECCION", "DIRECCION")
        cls.almacen = cls._usuario("lector-almacen", "ALMACENISTA", "ALMACEN")
        cls.sin_permiso = get_user_model().objects.create_user(
            username="lector-sin-permiso", password="prueba"
        )

        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente transversal")
        cls.expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Servicio transversal",
            cotizador_responsable=cls.ventas,
            requiere_site_survey=True,
        )
        cls.otro_expediente = ExpedienteServicio.objects.create(
            cliente=cls.cliente,
            descripcion_solicitud="Otro servicio",
            requiere_site_survey=False,
        )
        cls.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=cls.cliente,
            expediente=cls.expediente,
            asunto="Cotización transversal",
            observaciones_internas="SECRETO-COMERCIAL-INTERNO",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            fecha_envio_proyectos=timezone.now(),
            enviada_proyectos_por=cls.ventas,
        )
        CotizacionDetalle.objects.create(
            cotizacion=cls.cotizacion,
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.MATERIAL,
            descripcion="Cable para instalación",
            cantidad=Decimal("10.00"),
            unidad="MTS",
            costo_unitario=Decimal("15.00"),
            precio_unitario=Decimal("20.00"),
            importe=Decimal("200.00"),
        )
        cls.site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="prueba-transversal",
            folio_externo="SS-TRANSVERSAL-1",
            titulo_proyecto="Levantamiento técnico",
            cliente_nombre="Cliente confidencial",
            cliente_direccion="DIRECCION-PRIVADA-123",
            cliente_telefono="TELEFONO-PRIVADO-456",
            cliente_contacto="CONTACTO-PRIVADO-789",
            descripcion="Descripción técnica permitida",
            materiales_sugeridos="Cable UTP",
            servicios_propuestos="Instalación",
            expediente=cls.expediente,
            cotizacion=cls.cotizacion,
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cls.cotizacion,
            expediente=cls.expediente,
            cliente=cls.cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.ENVIADA_ALMACEN,
            fecha_envio_almacen=timezone.now(),
        )
        RequisicionMaterialVentaDetalle.objects.create(
            requisicion=cls.requisicion,
            partida=1,
            tipo="MATERIAL",
            descripcion="Cable para requisición",
            cantidad_requerida=Decimal("10.00"),
            unidad="MTS",
        )

    @classmethod
    def _usuario(cls, username, area, modulo):
        usuario = get_user_model().objects.create_user(username=username, password="prueba")
        rol = RolSistema.objects.create(
            nombre=f"Rol {username}",
            area=area,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
        PermisoRolModulo.objects.create(
            rol=rol,
            modulo=cls.modulos[modulo],
            puede_ver=True,
        )
        return usuario

    def _get(self, usuario, nombre, objeto, expediente=None):
        self.client.force_login(usuario)
        return self.client.get(
            reverse(nombre, args=[objeto.pk]),
            {"embed": 1, "expediente_id": (expediente or self.expediente).pk},
        )

    def test_cotizacion_transversal_permite_lectores_operativos_y_limita_contenido(self):
        for usuario in (self.ventas, self.proyectos, self.direccion):
            with self.subTest(usuario=usuario.username):
                respuesta = self._get(
                    usuario, "ventas:cotizacion_consulta_transversal", self.cotizacion
                )
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, "Consulta transversal de solo lectura")
                self.assertNotContains(respuesta, "SECRETO-COMERCIAL-INTERNO")
                self.assertNotContains(respuesta, "Agregar concepto manual")

        for usuario in (self.almacen, self.sin_permiso):
            with self.subTest(usuario=usuario.username):
                self.assertEqual(
                    self._get(
                        usuario, "ventas:cotizacion_consulta_transversal", self.cotizacion
                    ).status_code,
                    403,
                )

    def test_consultas_transversales_rechazan_contexto_de_otro_expediente(self):
        for nombre, objeto in (
            ("ventas:cotizacion_consulta_transversal", self.cotizacion),
            ("ventas:site_survey_consulta_transversal", self.site_survey),
        ):
            with self.subTest(vista=nombre):
                respuesta = self._get(self.proyectos, nombre, objeto, self.otro_expediente)
                self.assertEqual(respuesta.status_code, 404)

    def test_site_survey_transversal_omite_datos_privados_y_acciones(self):
        for usuario in (self.ventas, self.proyectos, self.direccion):
            with self.subTest(usuario=usuario.username):
                respuesta = self._get(
                    usuario, "ventas:site_survey_consulta_transversal", self.site_survey
                )
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, "Descripción técnica permitida")
                self.assertNotContains(respuesta, "DIRECCION-PRIVADA-123")
                self.assertNotContains(respuesta, "TELEFONO-PRIVADO-456")
                self.assertNotContains(respuesta, "CONTACTO-PRIVADO-789")
                self.assertNotContains(respuesta, "Marcar como revisado")
                self.assertNotContains(respuesta, "Vincular existente")

        self.assertEqual(
            self._get(
                self.almacen, "ventas:site_survey_consulta_transversal", self.site_survey
            ).status_code,
            403,
        )

    def test_consultas_transversales_no_admiten_post_y_mutaciones_siguen_protegidas(self):
        self.client.force_login(self.proyectos)
        consulta = reverse(
            "ventas:cotizacion_consulta_transversal", args=[self.cotizacion.pk]
        )
        self.assertEqual(
            self.client.post(consulta, {"expediente_id": self.expediente.pk}).status_code,
            405,
        )
        self.assertEqual(
            self.client.put(
                f"{consulta}?expediente_id={self.expediente.pk}",
                data="{}",
                content_type="application/json",
            ).status_code,
            405,
        )
        self.assertEqual(
            self.client.post(
                reverse("ventas:site_survey_marcar_revisado", args=[self.site_survey.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("ventas:cotizacion_agregar_manual", args=[self.cotizacion.pk]),
                {"descripcion": "No permitido"},
            ).status_code,
            403,
        )

    def test_expediente_dirige_lectores_no_ventas_a_consultas_limitadas(self):
        self.client.force_login(self.proyectos)
        respuesta = self.client.get(
            reverse("ventas:expediente_detail", args=[self.expediente.pk]), {"embed": 1}
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            reverse("ventas:cotizacion_consulta_transversal", args=[self.cotizacion.pk]),
        )
        self.assertContains(
            respuesta,
            reverse("ventas:site_survey_consulta_transversal", args=[self.site_survey.pk]),
        )

    def test_cotizaciones_aprobadas_de_proyectos_usa_consulta_limitada(self):
        self.client.force_login(self.proyectos)
        respuesta = self.client.get(reverse("proyectos:cotizaciones_aprobadas"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            reverse("ventas:cotizacion_consulta_transversal", args=[self.cotizacion.pk]),
        )
        self.assertNotContains(
            respuesta,
            f'{reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])}?embed=1',
        )

    def test_pdf_requisicion_admite_lectores_necesarios_y_rechaza_los_demas(self):
        url = reverse("ventas:requisicion_material_pdf", args=[self.requisicion.pk])
        with patch("apps.ventas.views.HTML.write_pdf", return_value=b"%PDF-prueba"):
            for usuario in (self.ventas, self.proyectos, self.almacen):
                with self.subTest(usuario=usuario.username):
                    self.client.force_login(usuario)
                    self.assertEqual(self.client.get(url).status_code, 200)
            for usuario in (self.direccion, self.sin_permiso):
                with self.subTest(usuario=usuario.username):
                    self.client.force_login(usuario)
                    self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.almacen)
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_recorrido_proyectos_cotizacion_aprobada_y_regreso_autorizado(self):
        self.client.force_login(self.proyectos)
        listado = self.client.get(reverse("proyectos:cotizaciones_aprobadas"))
        consulta_url = reverse(
            "ventas:cotizacion_consulta_transversal", args=[self.cotizacion.pk]
        )
        consulta_href = (
            f"{consulta_url}?embed=1&amp;expediente_id={self.expediente.pk}"
        )
        self.assertEqual(listado.status_code, 200)
        self.assertContains(listado, consulta_href)

        consulta = self.client.get(
            consulta_url, {"embed": 1, "expediente_id": self.expediente.pk}
        )
        self.assertEqual(consulta.status_code, 200)
        self.assertNotContains(consulta, "SECRETO-COMERCIAL-INTERNO")
        self.assertNotContains(consulta, "Registrar pago")
        self.assertNotContains(consulta, "Agregar concepto")

        regreso_url = reverse("ventas:expediente_detail", args=[self.expediente.pk])
        self.assertContains(consulta, f'{regreso_url}?embed=1')
        self.assertEqual(self.client.get(regreso_url, {"embed": 1}).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
            ).status_code,
            403,
        )

    def test_recorrido_proyectos_expediente_site_survey_y_regreso(self):
        self.client.force_login(self.proyectos)
        expediente_url = reverse("ventas:expediente_detail", args=[self.expediente.pk])
        expediente = self.client.get(expediente_url, {"embed": 1})
        consulta_url = reverse(
            "ventas:site_survey_consulta_transversal", args=[self.site_survey.pk]
        )
        self.assertEqual(expediente.status_code, 200)
        self.assertContains(expediente, consulta_url)

        consulta = self.client.get(
            consulta_url, {"embed": 1, "expediente_id": self.expediente.pk}
        )
        self.assertEqual(consulta.status_code, 200)
        self.assertContains(consulta, "Descripción técnica permitida")
        self.assertContains(consulta, f'{expediente_url}?embed=1')
        self.assertEqual(self.client.get(expediente_url, {"embed": 1}).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("ventas:site_survey_detail", args=[self.site_survey.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                consulta_url, {"expediente_id": self.expediente.pk}
            ).status_code,
            405,
        )

    def test_recorrido_direccion_expediente_consultas_y_regresos(self):
        self.client.force_login(self.direccion)
        expediente_url = reverse("ventas:expediente_detail", args=[self.expediente.pk])
        expediente = self.client.get(expediente_url, {"embed": 1})
        self.assertEqual(expediente.status_code, 200)

        for nombre, objeto in (
            ("ventas:cotizacion_consulta_transversal", self.cotizacion),
            ("ventas:site_survey_consulta_transversal", self.site_survey),
        ):
            with self.subTest(vista=nombre):
                consulta = self._get(self.direccion, nombre, objeto)
                self.assertEqual(consulta.status_code, 200)
                self.assertContains(consulta, f'{expediente_url}?embed=1')
                self.assertNotContains(consulta, "Registrar pago")
                self.assertNotContains(consulta, "Autorizar")
                self.assertNotContains(consulta, "Marcar como revisado")
                self.assertEqual(
                    self.client.get(expediente_url, {"embed": 1}).status_code, 200
                )

        self.assertEqual(
            self.client.get(
                reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
            ).status_code,
            403,
        )

    def test_expediente_usa_regreso_seguro_segun_modulo_del_lector(self):
        casos = (
            (
                self.proyectos,
                "proyectos:cotizaciones_aprobadas",
                "Volver a Proyectos",
            ),
            (
                self.direccion,
                "direccion:programacion_servicios",
                "Volver a programación",
            ),
            (self.ventas, "ventas:expedientes", "Volver a expedientes"),
        )
        for usuario, destino, etiqueta in casos:
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                respuesta = self.client.get(
                    reverse("ventas:expediente_detail", args=[self.expediente.pk]),
                    {"embed": 1},
                )
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, f'{reverse(destino)}?embed=1')
                self.assertContains(respuesta, etiqueta)
                self.assertEqual(
                    self.client.get(reverse(destino), {"embed": 1}).status_code,
                    200,
                )

    def test_expediente_valida_objetos_del_contexto_de_retorno(self):
        cotizacion_ajena = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente,
            expediente=self.otro_expediente,
            asunto="Cotización de otro expediente",
        )
        site_survey_ajeno = SiteSurveyEntrada.objects.create(
            sistema_origen="prueba-transversal-ajena",
            folio_externo="SS-TRANSVERSAL-AJENO",
            titulo_proyecto="Levantamiento ajeno",
            cliente_nombre="Cliente",
            expediente=self.otro_expediente,
        )
        self.client.force_login(self.proyectos)
        expediente_url = reverse(
            "ventas:expediente_detail", args=[self.expediente.pk]
        )
        destino_seguro = (
            f'{reverse("proyectos:cotizaciones_aprobadas")}?embed=1'
        )

        for parametros, destino_prohibido in (
            (
                {"origen": "cotizacion", "cotizacion_id": cotizacion_ajena.pk},
                reverse(
                    "ventas:cotizacion_consulta_transversal",
                    args=[cotizacion_ajena.pk],
                ),
            ),
            (
                {"origen": "site_survey", "site_survey_id": site_survey_ajeno.pk},
                reverse(
                    "ventas:site_survey_consulta_transversal",
                    args=[site_survey_ajeno.pk],
                ),
            ),
            (
                {"origen": "https://externo.invalid/retorno"},
                "externo.invalid",
            ),
        ):
            with self.subTest(parametros=parametros):
                respuesta = self.client.get(expediente_url, parametros)
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, destino_seguro)
                self.assertNotContains(respuesta, destino_prohibido)

    def test_expediente_con_origen_valido_regresa_a_consulta_limitada(self):
        self.client.force_login(self.proyectos)
        respuesta = self.client.get(
            reverse("ventas:expediente_detail", args=[self.expediente.pk]),
            {
                "embed": 1,
                "origen": "cotizacion",
                "cotizacion_id": self.cotizacion.pk,
            },
        )
        destino = reverse(
            "ventas:cotizacion_consulta_transversal", args=[self.cotizacion.pk]
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            f"{destino}?embed=1&amp;expediente_id={self.expediente.pk}",
        )
        self.assertNotContains(
            respuesta,
            f'{reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])}?embed=1',
        )

    def test_recorrido_almacen_requisicion_consulta_pdf_y_regreso(self):
        self.client.force_login(self.almacen)
        listado = self.client.get(reverse("almacen:requisiciones_pendientes"), {"embed": 1})
        self.assertEqual(listado.status_code, 200)
        pdf_url = reverse("ventas:requisicion_material_pdf", args=[self.requisicion.pk])
        solicitud_url = reverse(
            "almacen:requisicion_consulta", args=[self.requisicion.pk]
        )
        self.assertContains(listado, pdf_url)
        self.assertContains(listado, solicitud_url)

        solicitud = self.client.get(solicitud_url, {"embed": 1})
        self.assertEqual(solicitud.status_code, 200)
        self.assertContains(solicitud, self.requisicion.folio)
        self.assertContains(solicitud, "Cable para requisición")
        self.assertContains(solicitud, "10.00")
        self.assertContains(solicitud, "MTS")
        self.assertNotContains(solicitud, "SECRETO-COMERCIAL-INTERNO")
        self.assertNotContains(solicitud, "Registrar pago")
        self.assertNotContains(solicitud, "Editar")
        regreso_url = reverse("almacen:requisiciones_pendientes")
        self.assertContains(solicitud, f'{regreso_url}?embed=1')
        self.assertEqual(self.client.get(regreso_url, {"embed": 1}).status_code, 200)

        with patch("apps.ventas.views.HTML.write_pdf", return_value=b"%PDF-prueba"):
            for parametros, disposicion in (
                ({"modo": "inline"}, "inline"),
                ({}, "attachment"),
            ):
                with self.subTest(modo=disposicion):
                    respuesta = self.client.get(pdf_url, parametros)
                    self.assertEqual(respuesta.status_code, 200)
                    self.assertEqual(respuesta["Content-Type"], "application/pdf")
                    self.assertIn(disposicion, respuesta["Content-Disposition"])
                    self.assertIn(self.requisicion.folio, respuesta["Content-Disposition"])

        self.assertEqual(
            self.client.get(
                reverse("ventas:cotizacion_detail", args=[self.cotizacion.pk])
            ).status_code,
            403,
        )

    def test_consulta_requisicion_almacen_es_solo_get_y_respeta_permisos(self):
        url = reverse("almacen:requisicion_consulta", args=[self.requisicion.pk])
        self.client.force_login(self.almacen)
        # El middleware transversal rechaza metodos de
        # escritura antes de ejecutar el decorador require_GET.
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(
            self.client.put(url, data="{}", content_type="application/json").status_code,
            403,
        )

        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_consulta_requisicion_almacen_restringe_ids_y_estados_no_operativos(self):
        self.client.force_login(self.almacen)
        self.assertEqual(
            self.client.get(
                reverse("almacen:requisicion_consulta", args=[999999999])
            ).status_code,
            404,
        )

        self.requisicion.estado = RequisicionMaterialVenta.EstadoRequisicion.GENERADA
        self.requisicion.save(update_fields=["estado"])
        self.assertEqual(
            self.client.get(
                reverse("almacen:requisicion_consulta", args=[self.requisicion.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("ventas:expediente_detail", args=[self.expediente.pk])
            ).status_code,
            403,
        )

    def test_ids_inexistentes_y_matriz_negativa_de_modulos(self):
        inexistente = 999999999
        for usuario in (self.ventas, self.proyectos, self.direccion):
            for nombre in (
                "ventas:cotizacion_consulta_transversal",
                "ventas:site_survey_consulta_transversal",
            ):
                with self.subTest(usuario=usuario.username, vista=nombre):
                    self.client.force_login(usuario)
                    respuesta = self.client.get(
                        reverse(nombre, args=[inexistente]),
                        {"expediente_id": self.expediente.pk},
                    )
                    self.assertEqual(respuesta.status_code, 404)

        casos_403 = (
            (self.sin_permiso, "ventas:expediente_detail", self.expediente.pk),
            (self.ventas, "proyectos:cotizaciones_aprobadas", None),
            (self.proyectos, "almacen:requisiciones_pendientes", None),
            (self.direccion, "almacen:requisiciones_pendientes", None),
            (self.almacen, "proyectos:cotizaciones_aprobadas", None),
        )
        for usuario, nombre, pk in casos_403:
            with self.subTest(usuario=usuario.username, vista=nombre):
                self.client.force_login(usuario)
                url = reverse(nombre, args=[pk] if pk is not None else None)
                self.assertEqual(self.client.get(url).status_code, 403)
