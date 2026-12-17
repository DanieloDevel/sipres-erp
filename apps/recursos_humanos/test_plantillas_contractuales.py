from io import BytesIO
from docx import Document
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.direccion.models import Empresa
from apps.recursos_humanos.forms import PlantillaContratoNuevaForm
from apps.recursos_humanos.models import ContratoTrabajador, PlantillaDocumento
from apps.recursos_humanos.services.plantillas_service import (
    obtener_plantilla_para_empresa,
)


@override_settings(MEDIA_ROOT="/tmp/sipres-test-plantillas-contractuales")
class AdministracionPlantillasContractualesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(
            nombre_comercial="Empresa plantillas",
            razon_social="Empresa Plantillas SA de CV",
        )
        cls.otra_empresa = Empresa.objects.create(
            nombre_comercial="Otra empresa plantillas",
            razon_social="Otra Empresa Plantillas SA de CV",
        )
        cls.usuario_admin = get_user_model().objects.create_superuser(
            username="admin-plantillas-contractuales",
            password="prueba",
            email="plantillas@example.com",
        )
        cls.usuario_sin_permiso = get_user_model().objects.create_user(
            username="sin-permiso-plantillas",
            password="prueba",
        )

    def datos_formulario(self, tipo_documento, **cambios):
        datos = {
            "empresa": self.empresa.pk,
            "nombre": f"Plantilla {tipo_documento}",
            "tipo_documento": tipo_documento,
            "descripcion": "Archivo proporcionado por Recursos Humanos.",
            "variables_detectadas": (
                "trabajador_nombre_completo\nfecha_inicio\nvigencia_texto"
            ),
            "activa": True,
            "es_predeterminada": False,
        }
        datos.update(cambios)
        return datos

    def archivo(self, nombre="plantilla.docx", contenido=None):
        if contenido is None:
            buffer = BytesIO()
            documento = Document()
            documento.add_paragraph("Plantilla de prueba")
            documento.save(buffer)
            contenido = buffer.getvalue()
        return SimpleUploadedFile(
            nombre,
            contenido,
            content_type=(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            ),
        )

    def crear_plantilla(self, tipo_documento, **cambios):
        datos = {
            "empresa": self.empresa,
            "nombre": f"Plantilla {tipo_documento}",
            "tipo_documento": tipo_documento,
            "archivo": self.archivo(f"{tipo_documento.lower()}.docx"),
            "activa": True,
        }
        datos.update(cambios)
        return PlantillaDocumento.objects.create(**datos)

    def test_formulario_admite_las_cuatro_modalidades_nuevas(self):
        for tipo in (
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
            PlantillaDocumento.TipoDocumento.OBRA_DETERMINADA,
            PlantillaDocumento.TipoDocumento.TEMPORADA,
        ):
            with self.subTest(tipo=tipo):
                formulario = PlantillaContratoNuevaForm(
                    data=self.datos_formulario(tipo),
                    files={"archivo": self.archivo(f"{tipo.lower()}.docx")},
                )
                self.assertTrue(formulario.is_valid(), formulario.errors)
                plantilla = formulario.save()
                self.assertEqual(plantilla.empresa, self.empresa)
                self.assertEqual(plantilla.tipo_documento, tipo)
                self.assertTrue(plantilla.activa)

    def test_vista_renderiza_todos_los_campos_contractuales(self):
        self.client.force_login(self.usuario_admin)
        respuesta = self.client.get(
            reverse("recursos_humanos:plantilla_contrato_create")
        )
        self.assertEqual(respuesta.status_code, 200)
        for nombre in (
            "empresa",
            "nombre",
            "tipo_documento",
            "archivo",
            "descripcion",
            "variables_detectadas",
            "activa",
            "es_predeterminada",
        ):
            with self.subTest(campo=nombre):
                self.assertContains(respuesta, f'name="{nombre}"')
        formulario = respuesta.context["form"]
        self.assertEqual(
            [nombre for nombre, campo in formulario.fields.items()
             if campo.widget.__class__.__name__ == "Textarea"],
            ["descripcion", "variables_detectadas"],
        )

    def test_variables_contractuales_se_guardan_desde_formulario(self):
        formulario = PlantillaContratoNuevaForm(
            data=self.datos_formulario(
                PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO
            ),
            files={"archivo": self.archivo("indeterminado.docx")},
        )
        self.assertTrue(formulario.is_valid(), formulario.errors)
        plantilla = formulario.save()
        self.assertEqual(
            plantilla.variables_detectadas,
            "trabajador_nombre_completo\nfecha_inicio\nvigencia_texto",
        )

    def test_formulario_rechaza_tipo_legacy_y_archivo_no_docx(self):
        formulario = PlantillaContratoNuevaForm(
            data=self.datos_formulario(
                PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO
            ),
            files={"archivo": self.archivo("plantilla.pdf")},
        )
        self.assertFalse(formulario.is_valid())
        self.assertIn("tipo_documento", formulario.errors)
        self.assertIn("archivo", formulario.errors)

    def test_predeterminada_debe_ser_activa_y_unica_por_empresa_modalidad(self):
        self.crear_plantilla(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            es_predeterminada=True,
        )
        duplicada = PlantillaDocumento(
            empresa=self.empresa,
            nombre="Otra predeterminada",
            tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            archivo=self.archivo("otra.docx"),
            activa=True,
            es_predeterminada=True,
        )
        with self.assertRaises(ValidationError):
            duplicada.full_clean()

        inactiva = PlantillaDocumento(
            empresa=self.otra_empresa,
            nombre="Predeterminada inactiva",
            tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            archivo=self.archivo("inactiva.docx"),
            activa=False,
            es_predeterminada=True,
        )
        with self.assertRaisesMessage(ValidationError, "debe estar activa"):
            inactiva.full_clean()

    def test_selector_resuelve_misma_empresa_modalidad_activa_y_predeterminada(self):
        self.crear_plantilla(
            PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
            nombre="Alterna",
        )
        predeterminada = self.crear_plantilla(
            PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
            nombre="Predeterminada",
            es_predeterminada=True,
        )
        resultado = obtener_plantilla_para_empresa(
            tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
            empresa=self.empresa,
        )
        self.assertEqual(resultado, predeterminada)

    def test_selector_rechaza_empresa_modalidad_y_tipo_legacy_incompatibles(self):
        plantilla = self.crear_plantilla(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO
        )
        with self.assertRaisesMessage(ValidationError, "no pertenece"):
            obtener_plantilla_para_empresa(
                tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
                empresa=self.otra_empresa,
                plantilla=plantilla,
            )
        with self.assertRaisesMessage(ValidationError, "no corresponde"):
            obtener_plantilla_para_empresa(
                tipo_documento=PlantillaDocumento.TipoDocumento.TEMPORADA,
                empresa=self.empresa,
                plantilla=plantilla,
            )

        legacy = self.crear_plantilla(
            PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO,
            nombre="Legacy anual",
        )
        with self.assertRaisesMessage(ValidationError, "no corresponde"):
            obtener_plantilla_para_empresa(
                tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
                empresa=self.empresa,
                plantilla=legacy,
            )

    def test_modalidad_sin_plantilla_no_crea_archivo_artificial(self):
        cantidad_antes = PlantillaDocumento.objects.count()
        with self.assertRaisesMessage(ValidationError, "No existe una plantilla activa"):
            obtener_plantilla_para_empresa(
                tipo_documento=PlantillaDocumento.TipoDocumento.OBRA_DETERMINADA,
                empresa=self.empresa,
            )
        self.assertEqual(PlantillaDocumento.objects.count(), cantidad_antes)

    def test_archivo_docx_se_conserva_sin_alteraciones(self):
        contenido = b"CONTENIDO-DOCX-PROPORCIONADO-POR-RRHH"
        plantilla = self.crear_plantilla(
            PlantillaDocumento.TipoDocumento.TEMPORADA,
            archivo=self.archivo("temporada.docx", contenido),
        )
        with plantilla.archivo.open("rb") as archivo:
            self.assertEqual(archivo.read(), contenido)

    def test_creacion_contractual_respeta_permiso_backend_y_visibilidad(self):
        url = reverse("recursos_humanos:plantilla_contrato_create")
        self.client.force_login(self.usuario_sin_permiso)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(
                url,
                self.datos_formulario(
                    PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO
                ),
            ).status_code,
            403,
        )
        respuesta = self.client.get(reverse("recursos_humanos:plantillas"))
        self.assertEqual(respuesta.status_code, 403)

        self.client.force_login(self.usuario_admin)
        respuesta = self.client.get(reverse("recursos_humanos:plantillas"))
        self.assertContains(respuesta, url)

    def test_creacion_desde_vista_no_modifica_historicos(self):
        legacy = self.crear_plantilla(
            PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS,
            nombre="Prueba histórica",
        )
        snapshot = (
            legacy.tipo_documento,
            legacy.nombre,
            legacy.archivo.name,
            legacy.activa,
        )
        contratos_antes = list(
            ContratoTrabajador.objects.values_list("pk", "estado", "tipo_contrato")
        )
        self.client.force_login(self.usuario_admin)
        respuesta = self.client.post(
            reverse("recursos_humanos:plantilla_contrato_create"),
            data={
                **self.datos_formulario(
                    PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
                    es_predeterminada=True,
                ),
                "archivo": self.archivo("indeterminado.docx"),
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        legacy.refresh_from_db()
        self.assertEqual(
            (legacy.tipo_documento, legacy.nombre, legacy.archivo.name, legacy.activa),
            snapshot,
        )
        self.assertEqual(
            list(ContratoTrabajador.objects.values_list("pk", "estado", "tipo_contrato")),
            contratos_antes,
        )
