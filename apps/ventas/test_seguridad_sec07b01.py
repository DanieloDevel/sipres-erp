"""SEC07B-001: alcance por expediente en edición comercial."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.ventas.models import Cliente, ContactoCliente, DireccionCliente, ExpedienteServicio
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


class SeguridadExpedientesSEC07B01Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ventas = ModuloSistema.objects.create(clave="VENTAS", nombre="Ventas")
        proyectos = ModuloSistema.objects.create(clave="PROYECTOS", nombre="Proyectos")
        for nombre, jerarquia, editar in (("jefa", "JEFE_AREA", True),
                ("propio", "OPERATIVO_AREA", True), ("ajeno", "OPERATIVO_AREA", True),
                ("historico", "AUXILIAR_AREA", True), ("lector", "AUXILIAR_AREA", False)):
            rol = RolSistema.objects.create(clave="SEC07B01_"+nombre.upper(), nombre="Prueba "+nombre,
                                           area="VENTAS", jerarquia=jerarquia)
            PermisoRolModulo.objects.create(rol=rol, modulo=ventas, puede_ver=True,
                                            puede_editar=editar, puede_crear=editar)
            usuario = get_user_model().objects.create_user(username="sec07b01-"+nombre, password="prueba")
            PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
            setattr(cls, nombre, usuario)
        # Acceso transversal real: no debe otorgar edición comercial ajena.
        PermisoRolModulo.objects.create(rol=cls.ajeno.perfil_sistema.rol, modulo=proyectos, puede_ver=True)
        cliente = Cliente.objects.create(nombre_comercial="Cliente SEC07B01")
        contacto = ContactoCliente.objects.create(cliente=cliente, nombre="Contacto ficticio", principal=True)
        direccion = DireccionCliente.objects.create(cliente=cliente, direccion="Domicilio ficticio")
        cls.exp = ExpedienteServicio.objects.create(cliente=cliente, contacto=contacto,
            direccion_servicio=direccion, descripcion_solicitud="Descripción original", requiere_site_survey=False,
            cotizador_responsable=cls.propio, responsable_ventas=cls.jefa)
        cls.url = reverse("ventas:expediente_update", args=[cls.exp.pk])
        cls.detalle_url = reverse("ventas:expediente_detail", args=[cls.exp.pk])
        cls.datos = {"cliente": cliente.pk, "contacto": contacto.pk, "direccion_servicio": direccion.pk,
                     "origen_solicitud": "WHATSAPP", "descripcion_solicitud": "Descripción actualizada",
                     "cotizador_responsable": cls.propio.pk, "activo": "on"}

    def test_ajeno_con_editar_no_abre_formulario(self):
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_ajeno_con_editar_no_modifica(self):
        self.client.force_login(self.ajeno)
        anterior = ExpedienteServicio.objects.filter(pk=self.exp.pk).values().get()
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 403)
        self.assertEqual(ExpedienteServicio.objects.filter(pk=self.exp.pk).values().get(), anterior)

    def test_responsable_edita(self):
        self.client.force_login(self.propio)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url, self.datos).status_code, 302)
        self.exp.refresh_from_db()
        self.assertEqual(self.exp.descripcion_solicitud, self.datos["descripcion_solicitud"])

    def test_jefatura_conserva_acceso(self):
        self.client.force_login(self.jefa)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_creador_de_cotizacion_conserva_alcance_existente(self):
        crear_cotizacion_con_folio_prueba(cliente=self.exp.cliente, expediente=self.exp,
            asunto="Cotización histórica de prueba", creada_por=self.historico)
        self.client.force_login(self.historico)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_lector_asignado_no_puede_editar(self):
        self.exp.cotizador_responsable = self.lector
        self.exp.save(update_fields=["cotizador_responsable"])
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_consulta_transversal_no_muestra_edicion_ajena(self):
        self.client.force_login(self.ajeno)
        respuesta = self.client.get(self.detalle_url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, self.url+"?embed=1")

    def test_anonimo_no_edita(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
