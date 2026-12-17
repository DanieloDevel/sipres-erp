"""SEC07B-002: el alcance de cotizaciones también protege las importaciones."""
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.almacen.models import PreparacionServicioAlmacen
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.ventas.models import (Cliente, Cotizacion, ExpedienteServicio, RequisicionMaterialVenta,
    ConceptoAdicionalServicio, ImportacionAdicionalCotizacion)
from apps.ventas.services.adicionales import saldo_concepto
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


class SeguridadAdicionalesSEC07B02Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.modulo = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        for nombre, jerarquia, editar in (("propio", "OPERATIVO_AREA", True),
                ("ajeno", "OPERATIVO_AREA", True), ("jefa", "JEFE_AREA", True),
                ("lector", "AUXILIAR_AREA", False), ("historico", "OPERATIVO_AREA", True)):
            rol = RolSistema.objects.create(clave="SEC07B02_"+nombre.upper(), nombre=nombre,
                area="VENTAS", jerarquia=jerarquia)
            PermisoRolModulo.objects.create(rol=rol, modulo=cls.modulo, puede_ver=True, puede_editar=editar)
            usuario = get_user_model().objects.create_user(username="sec07b02-"+nombre, password="prueba")
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            setattr(cls, nombre, usuario)
        cliente = Cliente.objects.create(nombre_comercial="Cliente ficticio SEC07B02")
        cls.exp = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Prueba",
            cotizador_responsable=cls.propio)
        original = crear_cotizacion_con_folio_prueba(cliente=cliente, expediente=cls.exp,
            asunto="Original", creada_por=cls.propio, estado=Cotizacion.EstadoCotizacion.ACEPTADA)
        cls.cot = crear_cotizacion_con_folio_prueba(cliente=cliente, expediente=cls.exp,
            asunto="Adicional", creada_por=cls.historico, tipo_cotizacion=Cotizacion.TipoCotizacion.ADICIONAL,
            cotizacion_original=original)
        req = RequisicionMaterialVenta.objects.create(cotizacion=original, expediente=cls.exp, cliente=cliente)
        prep = PreparacionServicioAlmacen.objects.create(requisicion=req, numero_visita=1)
        cls.concepto = ConceptoAdicionalServicio.objects.create(expediente=cls.exp,
            cotizacion_original=original, preparacion=prep, tipo=ConceptoAdicionalServicio.Tipo.SERVICIO,
            descripcion="Servicio ficticio", cantidad=Decimal("5"), unidad="SERV",
            estado_proyectos=ConceptoAdicionalServicio.EstadoProyecto.ENVIAR_VENTAS)
        cls.simple = reverse("ventas:cotizacion_adicional_importar", args=[cls.cot.pk, cls.concepto.pk])
        cls.varios = reverse("ventas:cotizacion_adicional_importar_varios", args=[cls.cot.pk])

    def sin_cambios(self):
        self.assertEqual(self.cot.detalles.count(), 0)
        self.assertFalse(ImportacionAdicionalCotizacion.objects.filter(cotizacion=self.cot).exists())
        self.assertEqual(saldo_concepto(self.concepto), Decimal("5"))

    def rechazar_todas(self, codigo=403):
        for url, datos in ((self.simple, {"cantidad":"1"}),
            (self.varios, {"accion":"seleccionados", "conceptos":[self.concepto.pk]}),
            (self.varios, {"accion":"todos"})):
            with self.subTest(url=url, datos=datos):
                self.assertEqual(self.client.post(url, datos).status_code, codigo)
                self.sin_cambios()

    def test_editor_ajeno_no_importa_individual_ni_masivo(self):
        self.client.force_login(self.ajeno)
        self.rechazar_todas()

    def test_responsable_importa_individual(self):
        self.client.force_login(self.propio)
        self.assertEqual(self.client.post(self.simple, {"cantidad":"1"}).status_code, 302)
        self.assertEqual(saldo_concepto(self.concepto), Decimal("4"))
        self.assertEqual(self.cot.detalles.count(), 1)

    def test_responsable_importa_seleccionados(self):
        self.client.force_login(self.propio)
        self.assertEqual(self.client.post(self.varios, {"accion":"seleccionados", "conceptos":[self.concepto.pk]}).status_code, 302)
        self.assertEqual(saldo_concepto(self.concepto), Decimal("0"))
        self.assertEqual(self.cot.detalles.count(), 1)

    def test_jefatura_importa_todos(self):
        self.client.force_login(self.jefa)
        self.assertEqual(self.client.post(self.varios, {"accion":"todos"}).status_code, 302)
        self.assertEqual(saldo_concepto(self.concepto), Decimal("0"))
        self.assertEqual(self.cot.detalles.count(), 1)

    def test_creador_historico_conserva_acceso(self):
        self.client.force_login(self.historico)
        self.assertEqual(self.client.post(self.simple, {"cantidad":"1"}).status_code, 302)
        self.assertEqual(saldo_concepto(self.concepto), Decimal("4"))

    def test_lector_asignado_no_importa(self):
        self.exp.cotizador_responsable = self.lector
        self.exp.save(update_fields=["cotizador_responsable"])
        self.client.force_login(self.lector)
        self.rechazar_todas()

    def test_modulo_inactivo_no_importa(self):
        self.client.force_login(self.propio)
        ModuloSistema.objects.filter(pk=self.modulo.pk).update(activo=False)
        self.rechazar_todas()

    def test_anonimo_no_importa(self):
        self.rechazar_todas(302)
