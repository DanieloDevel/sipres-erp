"""SEC07B-005: descarga empresarial limitada a empresas del repositorio."""
from hashlib import sha256
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from apps.direccion.models import Empresa
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema
from apps.licitaciones.models import ConfiguracionEmpresaLicitacion, DocumentoEmpresaLicitacion, VersionDocumentoEmpresaLicitacion


class AlcanceRepositorioSEC07B04Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        modulo = ModuloSistema.objects.create(clave="LICITACIONES", nombre="Licitaciones")
        rol = RolSistema.objects.create(clave="SEC07B04_LIC", nombre="Lector licitaciones", area="LICITACIONES", jerarquia="OPERATIVO_AREA")
        PermisoRolModulo.objects.create(rol=rol, modulo=modulo, puede_ver=True)
        cls.lector = get_user_model().objects.create_user(username="sec07b04-lic")
        PerfilUsuarioSistema.objects.create(usuario=cls.lector, rol=rol)
        cls.ajeno = get_user_model().objects.create_user(username="sec07b04-ajeno")
        cls.empresa = Empresa.objects.create(nombre_comercial="Empresa ficticia", razon_social="Empresa ficticia")
        cls.config = ConfiguracionEmpresaLicitacion.objects.create(empresa=cls.empresa, habilitada=True)
        cls.doc = DocumentoEmpresaLicitacion.objects.create(empresa=cls.empresa, categoria="LEGAL", nombre="Documento ficticio", creado_por=cls.lector)
        contenido = b"%PDF-1.4\nPrueba aislada"
        for n in (1,2):
            v = VersionDocumentoEmpresaLicitacion.objects.create(documento=cls.doc, version=n,
                archivo=SimpleUploadedFile("prueba.pdf", contenido), nombre_original="prueba.pdf",
                tamano=len(contenido), sha256=sha256(contenido).hexdigest(), cargado_por=cls.lector)
            setattr(cls, "v"+str(n), v)

    def url(self, v):
        return reverse("licitaciones:repositorio_descargar", args=[v.pk])

    def comprobar_descarga(self, v):
        response = self.client.get(self.url(v))
        self.assertEqual(response.status_code, 200)
        try:
            self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4\nPrueba aislada")
            self.assertEqual(response["Cache-Control"], "private, no-store")
        finally:
            # El cliente de pruebas cierra el streaming al consumirlo.
            # Evitar emitir request_finished por segunda vez.
            if not response.closed:
                response.close()

    def test_descarga_actual_e_historica_habilitada(self):
        self.client.force_login(self.lector)
        self.comprobar_descarga(self.v1)
        self.comprobar_descarga(self.v2)

    def test_documento_inactivo_conserva_historial(self):
        self.doc.activo=False
        self.doc.save(update_fields=["activo"])
        self.client.force_login(self.lector)
        self.comprobar_descarga(self.v1)

    def test_empresa_deshabilitada_no_descarga(self):
        self.config.habilitada=False
        self.config.save(update_fields=["habilitada"])
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(self.url(self.v1)).status_code,404)
        self.assertEqual(self.client.head(self.url(self.v2)).status_code,404)

    def test_empresa_inactiva_no_descarga(self):
        self.empresa.activa=False
        self.empresa.save(update_fields=["activa"])
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(self.url(self.v2)).status_code,404)

    def test_sin_configuracion_no_descarga(self):
        self.config.delete()
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(self.url(self.v1)).status_code,404)

    def test_sin_permiso_no_descarga(self):
        self.client.force_login(self.ajeno)
        self.assertEqual(self.client.get(self.url(self.v2)).status_code,403)
