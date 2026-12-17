"""SEC07B-004: el detalle fiscal no amplía el alcance de la bandeja."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo, RolSistema
from apps.ventas.models import Cliente, Cotizacion, ExpedienteServicio
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba
from apps.finanzas.models import ClasificacionFiscalCotizacion


class AlcanceClasificacionSEC07B04Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="FINANZAS", nombre="Finanzas")
        rol = RolSistema.objects.create(clave="SEC07B04_FISCAL", nombre="Fiscal prueba", area="VENTAS", jerarquia="OPERATIVO_AREA")
        for nombre, editar in (("editor", True), ("lector", False)):
            usuario = get_user_model().objects.create_user(username="sec07b04-"+nombre)
            perfil = PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            PermisoUsuarioModulo.objects.create(perfil=perfil, modulo=modulo, puede_ver=True, puede_editar_prefactura=editar)
            setattr(cls, nombre, usuario)
        cliente = Cliente.objects.create(nombre_comercial="Cliente fiscal ficticio")
        exp = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Prueba fiscal", cotizador_responsable=cls.editor)
        def crear(estado, activo=True):
            return crear_cotizacion_con_folio_prueba(cliente=cliente, expediente=exp, asunto="Prueba", creada_por=cls.editor, estado=estado, activo=activo)
        cls.vigente = crear(Cotizacion.EstadoCotizacion.ACEPTADA)
        cls.borrador = crear(Cotizacion.EstadoCotizacion.BORRADOR)
        cls.inactiva = crear(Cotizacion.EstadoCotizacion.ACEPTADA, False)
        cls.anterior = crear(Cotizacion.EstadoCotizacion.ACEPTADA)
        cls.nueva = Cotizacion.objects.create(cliente=cliente, expediente=exp, asunto="Nueva version", creada_por=cls.editor,
            consecutivo=cls.anterior.consecutivo, version=2, estado=Cotizacion.EstadoCotizacion.BORRADOR)

    def url(self, cot):
        return reverse("finanzas:clasificacion_fiscal_detalle", args=[cot.pk])

    def test_ultima_aceptada_visible(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(self.url(self.vigente)).status_code, 200)
        self.assertFalse(ClasificacionFiscalCotizacion.objects.exists())

    def test_borrador_no_visible(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(self.url(self.borrador)).status_code, 404)

    def test_inactiva_no_visible(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(self.url(self.inactiva)).status_code, 404)

    def test_version_anterior_no_visible(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(self.url(self.anterior)).status_code, 404)

    def test_post_fuera_de_bandeja_no_crea_clasificacion(self):
        self.client.force_login(self.editor)
        for cot in (self.borrador, self.inactiva, self.anterior):
            self.assertEqual(self.client.post(self.url(cot), {"accion":"aprobar"}).status_code, 404)
        self.assertFalse(ClasificacionFiscalCotizacion.objects.exists())

    def test_lector_no_gana_acceso(self):
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(self.url(self.vigente)).status_code, 403)
