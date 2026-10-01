from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.direccion.models import Empresa
from apps.recursos_humanos.forms import ContratoBorradorForm, ContratoFirmadoForm
from apps.recursos_humanos.models import (
    Area,
    ContratoTrabajador,
    PlantillaDocumento,
    Puesto,
    Trabajador,
)
from apps.recursos_humanos.services.contratos_flujo_service import (
    preparar_contrato_flujo,
    validar_flujo_contrato,
)
from apps.recursos_humanos.services.contratos_service import (
    construir_contexto_contrato,
    construir_contexto_contrato_nuevo,
    generar_contrato_docx,
    generar_contrato_docx_nuevo,
    obtener_plantilla_contrato_nuevo,
)
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)


@override_settings(MEDIA_ROOT="/tmp/sipres-test-contratos-fase1")
class ContratosRedisenioFase1Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(
            nombre_comercial="Empresa contractual",
            razon_social="Empresa Contractual SA de CV",
        )
        cls.otra_empresa = Empresa.objects.create(
            nombre_comercial="Otro patrón",
            razon_social="Otro Patrón SA de CV",
        )
        cls.area = Area.objects.create(nombre="Área contractual")
        cls.puesto = Puesto.objects.create(nombre="Puesto contractual")
        cls.plantilla_prueba = PlantillaDocumento.objects.create(
            nombre="Plantilla prueba",
            empresa=cls.empresa,
            tipo_documento=PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS,
            archivo=SimpleUploadedFile("prueba.docx", b"docx"),
        )
        cls.plantilla_anual = PlantillaDocumento.objects.create(
            nombre="Plantilla anual",
            empresa=cls.empresa,
            tipo_documento=PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO,
            archivo=SimpleUploadedFile("anual.docx", b"docx"),
        )

    def crear_trabajador(
        self, *, sufijo="01", empresa=None, anterior=None, curp=None, rfc=None,
        fecha_ingreso=date(2026, 1, 1),
    ):
        return Trabajador.objects.create(
            nombre="Persona",
            apellido_paterno=f"Contrato {sufijo}",
            sexo=Trabajador.Sexo.FEMENINO,
            curp=curp or f"CTRF000101MDFXXX{sufijo}",
            rfc=rfc or f"CTRF000101{sufijo}",
            empresa=empresa or self.empresa,
            area=self.area,
            puesto=self.puesto,
            salario_real_diario="400.00",
            fecha_ingreso=fecha_ingreso,
            ingreso_anterior=anterior,
        )

    def crear_contrato_prueba(self, trabajador, *, estado=None, numero=1):
        return ContratoTrabajador.objects.create(
            trabajador=trabajador,
            plantilla=self.plantilla_prueba,
            tipo_contrato=ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS,
            numero_prueba=numero,
            estado=estado or ContratoTrabajador.EstadoContrato.GENERADO,
        )

    def test_alta_modelo_inicia_activa(self):
        trabajador = self.crear_trabajador()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

    def test_ruta_legacy_no_crea_contrato_anual_y_redirige_a_borrador(self):
        trabajador = self.crear_trabajador(sufijo="02")
        usuario = get_user_model().objects.create_superuser(
            username="rh-contrato-fase1", password="prueba", email="rh@example.com"
        )
        self.client.force_login(usuario)
        total_inicial = ContratoTrabajador.objects.count()

        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_create"),
            {
                "trabajador": trabajador.pk,
                "tipo_contrato": ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
                "plantilla": self.plantilla_anual.pk,
                "observaciones": "Contrato de prueba de integración",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(
            reverse("recursos_humanos:contrato_borrador_create"),
            respuesta.url,
        )
        self.assertEqual(ContratoTrabajador.objects.count(), total_inicial)
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

    def test_ruta_legacy_no_crea_contrato_prueba(self):
        trabajador = self.crear_trabajador(sufijo="22")
        usuario = get_user_model().objects.create_superuser(
            username="rh-contrato-prueba-legacy",
            password="prueba",
            email="rh-prueba@example.com",
        )
        self.client.force_login(usuario)
        total_inicial = ContratoTrabajador.objects.count()

        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_create"),
            {
                "trabajador": trabajador.pk,
                "tipo_contrato": ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS,
                "plantilla": self.plantilla_prueba.pk,
            },
        )

        self.assertRedirects(
            respuesta,
            f"{reverse('recursos_humanos:contrato_borrador_create')}?embed=1",
            fetch_redirect_response=False,
        )
        self.assertEqual(ContratoTrabajador.objects.count(), total_inicial)

    def test_get_ruta_legacy_redirige_al_nuevo_flujo(self):
        usuario = get_user_model().objects.create_superuser(
            username="rh-ruta-legacy", password="prueba", email="ruta@example.com"
        )
        self.client.force_login(usuario)

        respuesta = self.client.get(reverse("recursos_humanos:contrato_create"))

        self.assertRedirects(
            respuesta,
            f"{reverse('recursos_humanos:contrato_borrador_create')}?embed=1",
            fetch_redirect_response=False,
        )

    def test_listado_no_ofrece_generacion_legacy(self):
        usuario = get_user_model().objects.create_superuser(
            username="rh-listado-sin-legacy",
            password="prueba",
            email="listado@example.com",
        )
        self.client.force_login(usuario)

        respuesta = self.client.get(reverse("recursos_humanos:contratos"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta, reverse("recursos_humanos:contrato_borrador_create")
        )
        self.assertNotContains(respuesta, reverse("recursos_humanos:contrato_create"))
        self.assertNotContains(respuesta, "Generación legacy")

    def test_contrato_legacy_existente_sigue_descargandose(self):
        trabajador = self.crear_trabajador(sufijo="23")
        contrato = self.crear_contrato_prueba(trabajador)
        contrato.archivo_generado = SimpleUploadedFile(
            "contrato-historico.docx", b"contenido historico"
        )
        contrato.save(update_fields=["archivo_generado"])
        usuario = get_user_model().objects.create_superuser(
            username="rh-descarga-legacy",
            password="prueba",
            email="descarga@example.com",
        )
        self.client.force_login(usuario)

        respuesta = self.client.get(
            reverse("recursos_humanos:contrato_download", args=[contrato.pk])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b"".join(respuesta.streaming_content), b"contenido historico")
        contrato.refresh_from_db()
        self.assertEqual(contrato.tipo_contrato, "PRUEBA_30_DIAS")
        self.assertEqual(contrato.numero_prueba, 1)

    def test_contrato_historico_conserva_campos_y_nuevos_vacios(self):
        trabajador = self.crear_trabajador(sufijo="03")
        contrato = self.crear_contrato_prueba(trabajador, numero=3)
        contrato.refresh_from_db()
        self.assertEqual(contrato.tipo_contrato, "PRUEBA_30_DIAS")
        self.assertEqual(contrato.numero_prueba, 3)
        self.assertIsNone(contrato.tipo_relacion)
        self.assertIsNone(contrato.tipo_regimen_inicial)
        self.assertIsNone(contrato.dias_regimen_inicial)

    def test_etiquetas_legacy_permanecen_compatibles(self):
        trabajador = self.crear_trabajador(sufijo="13")
        prueba = self.crear_contrato_prueba(trabajador, numero=2)
        anual = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            plantilla=self.plantilla_anual,
            tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
        )
        self.assertEqual(prueba.tipo_contrato_flujo_display, "Prueba 30 días 2/3")
        self.assertEqual(anual.tipo_contrato_flujo_display, "Contrato anual")

    def test_contrato_nuevo_admite_campos_legacy_y_plantilla_vacios(self):
        trabajador = self.crear_trabajador(sufijo="14")
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
        )
        self.assertIsNone(contrato.tipo_contrato)
        self.assertIsNone(contrato.plantilla)
        self.assertEqual(contrato.tipo_contrato_flujo_display, "Tiempo indeterminado")
        self.assertIn("Tiempo indeterminado", str(contrato))

    def test_etiqueta_nueva_prioriza_relacion_y_regimen_de_prueba(self):
        trabajador = self.crear_trabajador(sufijo="15")
        contrato = ContratoTrabajador(
            trabajador=trabajador,
            tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=20,
        )
        self.assertEqual(
            contrato.tipo_contrato_flujo_display,
            "Tiempo indeterminado · Periodo de prueba: 20 días",
        )

    def test_etiqueta_capacitacion_inicial_existente_es_legible(self):
        trabajador = self.crear_trabajador(sufijo="16")
        contrato = ContratoTrabajador(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=(
                ContratoTrabajador.TipoRegimenInicial.CAPACITACION_INICIAL
            ),
            dias_regimen_inicial=15,
        )
        self.assertEqual(
            contrato.tipo_contrato_flujo_display,
            "Tiempo determinado · Capacitación inicial: 15 días",
        )

    def test_vigencia_indeterminada_muestra_solo_inicio(self):
        trabajador = self.crear_trabajador(sufijo="17")
        contrato = ContratoTrabajador(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            fecha_inicio=date(2026, 10, 1),
        )
        self.assertEqual(contrato.vigencia_texto, "Desde 01/10/2026")

    def test_sin_clasificacion_tiene_fallback_seguro(self):
        trabajador = self.crear_trabajador(sufijo="18")
        contrato = ContratoTrabajador(trabajador=trabajador)
        self.assertEqual(
            contrato.tipo_contrato_flujo_display, "Sin clasificación contractual"
        )
        self.assertIn("Sin clasificación contractual", str(contrato))

    def test_firma_autografa_requiere_archivo_y_fecha(self):
        trabajador = self.crear_trabajador(sufijo="04")
        contrato = self.crear_contrato_prueba(trabajador)
        formulario = ContratoFirmadoForm(
            data={"tipo_firma": ContratoTrabajador.TipoFirma.AUTOGRAFA_ESCANEADA},
            instance=contrato,
        )
        self.assertFalse(formulario.is_valid())
        self.assertIn("archivo_firmado", formulario.errors)
        self.assertIn("fecha_firma", formulario.errors)
        contrato.refresh_from_db()
        self.assertNotEqual(contrato.estado, ContratoTrabajador.EstadoContrato.FIRMADO)

    def test_firma_autografa_con_evidencia_es_valida(self):
        trabajador = self.crear_trabajador(sufijo="05")
        contrato = self.crear_contrato_prueba(trabajador)
        formulario = ContratoFirmadoForm(
            data={
                "tipo_firma": ContratoTrabajador.TipoFirma.AUTOGRAFA_ESCANEADA,
                "fecha_firma": "2026-09-30",
            },
            files={"archivo_firmado": SimpleUploadedFile("firmado.pdf", b"pdf")},
            instance=contrato,
        )
        self.assertTrue(formulario.is_valid(), formulario.errors)

    def test_bloquea_segundo_periodo_prueba_mismo_trabajador(self):
        trabajador = self.crear_trabajador(sufijo="06")
        self.crear_contrato_prueba(trabajador)
        with self.assertRaises(ValidationError):
            validar_flujo_contrato(
                trabajador, ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
            )

    def test_bloquea_prueba_en_reingreso_de_misma_empresa(self):
        anterior = self.crear_trabajador(sufijo="07")
        self.crear_contrato_prueba(anterior)
        anterior.activo = False
        anterior.estado_laboral = Trabajador.EstadoLaboral.BAJA
        anterior.fecha_baja = date(2026, 2, 1)
        anterior.save()
        nuevo = self.crear_trabajador(
            sufijo="08", anterior=anterior, curp=anterior.curp, rfc=anterior.rfc,
            fecha_ingreso=date(2026, 3, 1),
        )
        with self.assertRaises(ValidationError):
            validar_flujo_contrato(
                nuevo, ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
            )

    def test_empresa_distinta_no_reutiliza_prueba_del_otro_patron(self):
        anterior = self.crear_trabajador(sufijo="09")
        self.crear_contrato_prueba(anterior)
        anterior.activo = False
        anterior.estado_laboral = Trabajador.EstadoLaboral.BAJA
        anterior.fecha_baja = date(2026, 2, 1)
        anterior.save()
        nuevo = self.crear_trabajador(
            sufijo="10", empresa=self.otra_empresa, anterior=anterior,
            curp=anterior.curp, rfc=anterior.rfc,
            fecha_ingreso=date(2026, 3, 1),
        )
        validar_flujo_contrato(
            nuevo, ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
        )

    def test_contrato_cancelado_no_bloquea_nueva_operacion(self):
        trabajador = self.crear_trabajador(sufijo="11")
        self.crear_contrato_prueba(
            trabajador, estado=ContratoTrabajador.EstadoContrato.CANCELADO
        )
        validar_flujo_contrato(
            trabajador, ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
        )

    def test_nueva_prueba_conserva_numero_uno_solo_por_compatibilidad(self):
        trabajador = self.crear_trabajador(sufijo="12")
        contrato = ContratoTrabajador(
            trabajador=trabajador,
            plantilla=self.plantilla_prueba,
            tipo_contrato=ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS,
        )
        with patch(
            "apps.recursos_humanos.services.contratos_flujo_service.asignar_salario_contractual"
        ):
            preparar_contrato_flujo(contrato)
        self.assertEqual(contrato.numero_prueba, 1)


@override_settings(MEDIA_ROOT="/tmp/sipres-test-contratos-fase1")
class PermisosVisualesContratoFase1Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        empresa = Empresa.objects.create(nombre_comercial="Permisos", razon_social="Permisos SA")
        area = Area.objects.create(nombre="Área permisos contrato")
        puesto = Puesto.objects.create(nombre="Puesto permisos contrato")
        cls.trabajador = Trabajador.objects.create(
            nombre="Consulta", apellido_paterno="Contratos", sexo="OTRO",
            curp="PERM000101HDFXXX01", rfc="PERM000101A01", empresa=empresa,
            area=area, puesto=puesto, salario_real_diario="300.00",
        )
        plantilla = PlantillaDocumento.objects.create(
            nombre="Plantilla permisos", empresa=empresa,
            tipo_documento=PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO,
            archivo=SimpleUploadedFile("permisos.docx", b"docx"),
        )
        cls.contrato = ContratoTrabajador.objects.create(
            trabajador=cls.trabajador, plantilla=plantilla,
            tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
        )
        cls.usuario = get_user_model().objects.create_user(
            username="consulta-contratos", password="prueba"
        )
        rol = RolSistema.objects.create(
            nombre="Consulta RRHH contratos", area="RRHH", jerarquia="AUXILIAR_AREA"
        )
        modulo = ModuloSistema.objects.create(clave="RRHH", nombre="Recursos Humanos")
        PermisoRolModulo.objects.create(rol=rol, modulo=modulo, puede_ver=True)
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_consulta_no_muestra_acciones_de_crear_o_editar(self):
        respuesta = self.client.get(reverse("recursos_humanos:contratos"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, reverse("recursos_humanos:contrato_create"))
        self.assertNotContains(
            respuesta,
            reverse("recursos_humanos:contrato_subir_firmado", args=[self.contrato.pk]),
        )

    def test_backend_conserva_permisos_de_creacion_y_edicion(self):
        self.assertEqual(
            self.client.get(reverse("recursos_humanos:contrato_create")).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("recursos_humanos:contrato_subir_firmado", args=[self.contrato.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("recursos_humanos:contrato_borrador_create")
            ).status_code,
            403,
        )
        borrador = ContratoTrabajador.objects.create(
            trabajador=self.trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
        )
        self.assertEqual(
            self.client.get(
                reverse("recursos_humanos:contrato_borrador_update", args=[borrador.pk])
            ).status_code,
            403,
        )


@override_settings(MEDIA_ROOT="/tmp/sipres-test-contratos-fase2")
class ContratoBorradorFormTests(ContratosRedisenioFase1Tests):
    def datos_borrador(self, trabajador, **cambios):
        datos = {
            "trabajador": trabajador.pk,
            "tipo_relacion": ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            "fecha_inicio": "2026-10-01",
            "fecha_fin": "",
            "tipo_regimen_inicial": ContratoTrabajador.TipoRegimenInicial.NINGUNO,
            "dias_regimen_inicial": "",
            "supuesto_temporalidad": "",
            "motivo_temporalidad": "",
            "observaciones": "Borrador nuevo",
        }
        datos.update(cambios)
        return datos

    def crear_plantilla_nueva(
        self, tipo_documento, *, empresa=None, activa=True,
        predeterminada=False, nombre=None,
    ):
        return PlantillaDocumento.objects.create(
            nombre=nombre or f"Plantilla {tipo_documento}",
            empresa=empresa or self.empresa,
            tipo_documento=tipo_documento,
            archivo=SimpleUploadedFile(f"{tipo_documento.lower()}.docx", b"docx nuevo"),
            activa=activa,
            es_predeterminada=predeterminada,
        )

    def test_borrador_admite_plantilla_vacia(self):
        trabajador = self.crear_trabajador(sufijo="61")
        formulario = ContratoBorradorForm(data=self.datos_borrador(trabajador))
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertIsNone(formulario.save(commit=False).plantilla)

    def test_borrador_admite_seleccion_manual_compatible_entre_varias(self):
        trabajador = self.crear_trabajador(sufijo="62")
        primera = self.crear_plantilla_nueva(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            nombre="Primera compatible",
        )
        elegida = self.crear_plantilla_nueva(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            nombre="Elegida compatible",
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador, plantilla=elegida.pk,
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertEqual(formulario.save(commit=False).plantilla, elegida)
        self.assertIn(primera, formulario.fields["plantilla"].queryset)

    def test_borrador_selecciona_predeterminada_compatible_automaticamente(self):
        trabajador = self.crear_trabajador(sufijo="63")
        self.crear_plantilla_nueva(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            nombre="Alterna sin default",
        )
        predeterminada = self.crear_plantilla_nueva(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            predeterminada=True,
            nombre="Predeterminada contractual",
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(trabajador))
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertEqual(formulario.save(commit=False).plantilla, predeterminada)

    def test_borrador_rechaza_plantillas_incompatibles(self):
        trabajador = self.crear_trabajador(sufijo="64")
        casos = (
            self.crear_plantilla_nueva(
                PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
                empresa=self.otra_empresa,
                nombre="Otra empresa",
            ),
            self.crear_plantilla_nueva(
                PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
                nombre="Otra modalidad",
            ),
            self.crear_plantilla_nueva(
                PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
                activa=False,
                nombre="Inactiva",
            ),
            self.plantilla_anual,
        )
        for plantilla in casos:
            with self.subTest(plantilla=plantilla.nombre):
                formulario = ContratoBorradorForm(data=self.datos_borrador(
                    trabajador, plantilla=plantilla.pk,
                ))
                self.assertFalse(formulario.is_valid())
                self.assertIn("plantilla", formulario.errors)

    def test_cambio_modalidad_invalida_plantilla_anterior(self):
        trabajador = self.crear_trabajador(sufijo="65")
        plantilla = self.crear_plantilla_nueva(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
        )
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.NINGUNO,
            fecha_inicio=date(2026, 10, 1),
            plantilla=plantilla,
        )
        formulario = ContratoBorradorForm(
            data=self.datos_borrador(
                trabajador,
                tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
                fecha_fin="2027-10-01",
                motivo_temporalidad="Necesidad temporal",
                plantilla=plantilla.pk,
            ),
            instance=contrato,
        )
        self.assertFalse(formulario.is_valid())
        self.assertIn("plantilla", formulario.errors)

    def test_edicion_conserva_plantilla_compatible_y_estado_borrador(self):
        trabajador = self.crear_trabajador(sufijo="66")
        plantilla = self.crear_plantilla_nueva(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
        )
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.NINGUNO,
            fecha_inicio=date(2026, 10, 1),
            plantilla=plantilla,
        )
        usuario = get_user_model().objects.create_superuser(
            username="rh-edita-plantilla-borrador", password="prueba",
            email="edita-plantilla@example.com",
        )
        self.client.force_login(usuario)
        with patch(
            "apps.recursos_humanos.services.contratos_service.generar_contrato_docx_nuevo"
        ) as generar:
            respuesta = self.client.post(
                reverse("recursos_humanos:contrato_borrador_update", args=[contrato.pk]),
                self.datos_borrador(trabajador, plantilla=plantilla.pk),
            )
        self.assertEqual(respuesta.status_code, 302)
        generar.assert_not_called()
        contrato.refresh_from_db()
        self.assertEqual(contrato.plantilla, plantilla)
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        self.assertFalse(contrato.archivo_generado)

    def test_crear_con_plantilla_no_genera_documento_ni_modifica_historicos(self):
        trabajador = self.crear_trabajador(sufijo="67")
        plantilla = self.crear_plantilla_nueva(
            PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
        )
        historico = self.crear_contrato_prueba(
            self.crear_trabajador(sufijo="68"), numero=2,
        )
        usuario = get_user_model().objects.create_superuser(
            username="rh-crea-plantilla-borrador", password="prueba",
            email="crea-plantilla@example.com",
        )
        self.client.force_login(usuario)
        with patch(
            "apps.recursos_humanos.services.contratos_service.generar_contrato_docx_nuevo"
        ) as generar:
            respuesta = self.client.post(
                reverse("recursos_humanos:contrato_borrador_create"),
                self.datos_borrador(trabajador, plantilla=plantilla.pk),
            )
        self.assertEqual(respuesta.status_code, 302)
        generar.assert_not_called()
        contrato = ContratoTrabajador.objects.get(trabajador=trabajador)
        self.assertEqual(contrato.plantilla, plantilla)
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        self.assertFalse(contrato.archivo_generado)
        historico.refresh_from_db()
        self.assertEqual(historico.tipo_contrato, ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS)
        self.assertEqual(historico.numero_prueba, 2)
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

    def test_crear_borrador_indeterminado_no_toca_estado_laboral(self):
        trabajador = self.crear_trabajador(sufijo="19")
        usuario = get_user_model().objects.create_superuser(
            username="rh-borrador", password="prueba", email="borrador@example.com"
        )
        self.client.force_login(usuario)
        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_borrador_create"),
            self.datos_borrador(trabajador),
        )
        self.assertEqual(respuesta.status_code, 302)
        contrato = ContratoTrabajador.objects.get(trabajador=trabajador)
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        self.assertIsNone(contrato.tipo_contrato)
        self.assertIsNone(contrato.numero_prueba)
        self.assertIsNone(contrato.plantilla)
        self.assertIsNone(contrato.fecha_fin)
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

    def test_indeterminado_con_prueba_guarda_dias(self):
        trabajador = self.crear_trabajador(sufijo="20")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="20",
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)
        contrato = formulario.save(commit=False)
        self.assertEqual(contrato.dias_regimen_inicial, 20)

    def test_determinado_exige_fecha_final_y_motivo(self):
        trabajador = self.crear_trabajador(sufijo="21")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
        ))
        self.assertFalse(formulario.is_valid())
        self.assertIn("fecha_fin", formulario.errors)
        self.assertIn("motivo_temporalidad", formulario.errors)

    def test_fecha_final_no_puede_ser_anterior(self):
        trabajador = self.crear_trabajador(sufijo="22")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TEMPORADA,
            fecha_fin="2026-09-30",
            motivo_temporalidad="Temporada empresarial",
        ))
        self.assertFalse(formulario.is_valid())
        self.assertIn("fecha_fin", formulario.errors)

    def test_indeterminado_descarta_fecha_y_temporalidad_manipuladas(self):
        trabajador = self.crear_trabajador(sufijo="23")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            fecha_fin="2026-01-01",
            motivo_temporalidad="No debe persistir",
            supuesto_temporalidad="Tampoco",
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)
        contrato = formulario.save(commit=False)
        self.assertIsNone(contrato.fecha_fin)
        self.assertIsNone(contrato.motivo_temporalidad)
        self.assertIsNone(contrato.supuesto_temporalidad)

    def test_prueba_exige_dias_positivos(self):
        trabajador = self.crear_trabajador(sufijo="24")
        for valor in ("", "0"):
            formulario = ContratoBorradorForm(data=self.datos_borrador(
                trabajador,
                tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
                dias_regimen_inicial=valor,
            ))
            self.assertFalse(formulario.is_valid())
            self.assertIn("dias_regimen_inicial", formulario.errors)

    def test_indeterminado_admite_prueba_ordinaria_hasta_30_dias(self):
        trabajador = self.crear_trabajador(sufijo="32")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="30",
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)

    def test_prueba_ordinaria_mayor_a_30_dias_se_bloquea(self):
        trabajador = self.crear_trabajador(sufijo="33")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="31",
        ))
        self.assertFalse(formulario.is_valid())
        self.assertIn("dias_regimen_inicial", formulario.errors)

    def test_determinado_hasta_180_dias_no_admite_prueba(self):
        trabajador = self.crear_trabajador(sufijo="34")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio="2026-10-01",
            fecha_fin="2027-03-29",
            motivo_temporalidad="Cobertura temporal",
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="20",
        ))
        self.assertFalse(formulario.is_valid())
        self.assertIn("tipo_regimen_inicial", formulario.errors)

    def test_determinado_mayor_a_180_dias_admite_prueba_ordinaria(self):
        trabajador = self.crear_trabajador(sufijo="35")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio="2026-10-01",
            fecha_fin="2027-03-30",
            motivo_temporalidad="Cobertura temporal",
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="30",
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)

    def test_prueba_no_puede_exceder_vigencia(self):
        trabajador = self.crear_trabajador(sufijo="36")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio="2026-10-01",
            fecha_fin="2026-10-10",
            motivo_temporalidad="Cobertura temporal",
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="20",
        ))
        self.assertFalse(formulario.is_valid())
        self.assertIn("dias_regimen_inicial", formulario.errors)

    def test_obra_y_temporada_no_habilitan_prueba_sin_regla_confirmada(self):
        for indice, modalidad in enumerate((
            ContratoTrabajador.TipoRelacion.OBRA_DETERMINADA,
            ContratoTrabajador.TipoRelacion.TEMPORADA,
        ), start=37):
            trabajador = self.crear_trabajador(sufijo=str(indice))
            formulario = ContratoBorradorForm(data=self.datos_borrador(
                trabajador,
                tipo_relacion=modalidad,
                fecha_fin="2027-12-31",
                motivo_temporalidad="Necesidad operativa identificada",
                tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
                dias_regimen_inicial="20",
            ))
            self.assertFalse(formulario.is_valid())
            self.assertIn("tipo_regimen_inicial", formulario.errors)

    def test_prueba_cancelada_no_bloquea_nueva_prueba(self):
        trabajador = self.crear_trabajador(sufijo="39")
        ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.CANCELADO,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=20,
            fecha_inicio=date(2026, 1, 1),
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="20",
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)

    def test_traslape_misma_empresa_se_bloquea_y_contiguo_se_permite(self):
        trabajador = self.crear_trabajador(sufijo="40")
        ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 1, 31),
        )
        traslapado = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            fecha_inicio="2026-01-31",
        ))
        self.assertFalse(traslapado.is_valid())
        self.assertTrue(traslapado.non_field_errors())

        contiguo = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio="2026-02-01",
            fecha_fin="2026-12-31",
            motivo_temporalidad="Nueva vigencia",
        ))
        self.assertTrue(contiguo.is_valid(), contiguo.errors)

    def test_indeterminado_existente_bloquea_vigencia_posterior(self):
        trabajador = self.crear_trabajador(sufijo="41")
        ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=None,
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(trabajador))
        self.assertFalse(formulario.is_valid())
        self.assertTrue(formulario.non_field_errors())

    def test_traslape_historico_de_reingreso_misma_empresa_se_bloquea(self):
        anterior = self.crear_trabajador(sufijo="43")
        ContratoTrabajador.objects.create(
            trabajador=anterior,
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 12, 31),
        )
        anterior.activo = False
        anterior.estado_laboral = Trabajador.EstadoLaboral.BAJA
        anterior.fecha_baja = date(2026, 6, 30)
        anterior.save()
        reingreso = self.crear_trabajador(
            sufijo="44",
            anterior=anterior,
            curp=anterior.curp,
            rfc=anterior.rfc,
            fecha_ingreso=date(2026, 7, 1),
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            reingreso,
            fecha_inicio="2026-07-01",
        ))
        self.assertFalse(formulario.is_valid())
        self.assertTrue(formulario.non_field_errors())

    def test_historico_sin_fecha_final_no_se_reinterpreta_como_indeterminado(self):
        trabajador = self.crear_trabajador(sufijo="45")
        ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
            fecha_inicio=date(2025, 1, 1),
            fecha_fin=None,
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(trabajador))
        self.assertTrue(formulario.is_valid(), formulario.errors)

    def test_edicion_excluye_el_propio_borrador_de_traslapes(self):
        trabajador = self.crear_trabajador(sufijo="42")
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 12, 31),
            motivo_temporalidad="Cobertura temporal",
        )
        formulario = ContratoBorradorForm(
            data=self.datos_borrador(
                trabajador,
                tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
                fecha_inicio="2026-01-01",
                fecha_fin="2026-12-31",
                motivo_temporalidad="Cobertura actualizada",
            ),
            instance=contrato,
        )
        self.assertTrue(formulario.is_valid(), formulario.errors)

    def test_segunda_prueba_y_reingreso_misma_empresa_se_bloquean(self):
        anterior = self.crear_trabajador(sufijo="25")
        ContratoTrabajador.objects.create(
            trabajador=anterior,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=20,
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            anterior,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="10",
        ))
        self.assertFalse(formulario.is_valid())

        anterior.activo = False
        anterior.estado_laboral = Trabajador.EstadoLaboral.BAJA
        anterior.fecha_baja = date(2026, 2, 1)
        anterior.save()
        nuevo = self.crear_trabajador(
            sufijo="26", anterior=anterior, curp=anterior.curp, rfc=anterior.rfc,
            fecha_ingreso=date(2026, 3, 1),
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            nuevo,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="10",
        ))
        self.assertFalse(formulario.is_valid())
        self.assertIn("tipo_regimen_inicial", formulario.errors)

    def test_prueba_de_empresa_distinta_no_bloquea(self):
        anterior = self.crear_trabajador(sufijo="27")
        ContratoTrabajador.objects.create(
            trabajador=anterior,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=20,
        )
        anterior.activo = False
        anterior.estado_laboral = Trabajador.EstadoLaboral.BAJA
        anterior.fecha_baja = date(2026, 2, 1)
        anterior.save()
        nuevo = self.crear_trabajador(
            sufijo="28", empresa=self.otra_empresa, anterior=anterior,
            curp=anterior.curp, rfc=anterior.rfc,
            fecha_ingreso=date(2026, 3, 1),
        )
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            nuevo,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="10",
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)

    def test_editar_borrador_funciona_y_no_autobloquea_su_prueba(self):
        trabajador = self.crear_trabajador(sufijo="29")
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=20,
        )
        usuario = get_user_model().objects.create_superuser(
            username="rh-edita-borrador", password="prueba", email="edita@example.com"
        )
        self.client.force_login(usuario)
        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_borrador_update", args=[contrato.pk]),
            self.datos_borrador(
                trabajador,
                tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
                dias_regimen_inicial="25",
                observaciones="Actualizado",
            ),
        )
        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        self.assertEqual(contrato.dias_regimen_inicial, 25)
        self.assertEqual(contrato.observaciones, "Actualizado")

    def test_contrato_generado_no_se_edita_como_borrador(self):
        trabajador = self.crear_trabajador(sufijo="30")
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            plantilla=self.plantilla_anual,
            tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
        )
        usuario = get_user_model().objects.create_superuser(
            username="rh-no-edita-generado", password="prueba", email="noedita@example.com"
        )
        self.client.force_login(usuario)
        respuesta = self.client.get(
            reverse("recursos_humanos:contrato_borrador_update", args=[contrato.pk])
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_listado_soporta_borrador_sin_plantilla_y_conserva_legacy(self):
        trabajador = self.crear_trabajador(sufijo="31")
        ContratoTrabajador.objects.create(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
        )
        self.crear_contrato_prueba(trabajador, numero=2)
        usuario = get_user_model().objects.create_superuser(
            username="rh-lista-borrador", password="prueba", email="lista@example.com"
        )
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse("recursos_humanos:contratos"))
        self.assertContains(respuesta, "Pendiente de seleccionar")
        self.assertContains(respuesta, "Tiempo indeterminado")
        self.assertContains(respuesta, "Prueba 30 días 2/3")

    def test_clasificaciones_de_plantilla_legacy_y_nuevas_coexisten(self):
        valores = {valor for valor, _ in PlantillaDocumento.TipoDocumento.choices}
        self.assertIn("CONTRATO_PRUEBA_30_DIAS", valores)
        self.assertIn("CONTRATO_1_ANIO", valores)
        self.assertIn("TIEMPO_INDETERMINADO", valores)
        self.assertIn("TIEMPO_DETERMINADO", valores)
        self.assertIn("OBRA_DETERMINADA", valores)
        self.assertIn("TEMPORADA", valores)
        self.plantilla_prueba.refresh_from_db()
        self.assertEqual(
            self.plantilla_prueba.tipo_documento,
            PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS,
        )

    def test_contexto_legacy_conserva_variables_historicas(self):
        trabajador = self.crear_trabajador(sufijo="46")
        contrato = self.crear_contrato_prueba(trabajador)
        contrato.fecha_inicio = date(2026, 10, 1)
        contrato.salario_contractual_diario = "400.00"
        contexto = construir_contexto_contrato(contrato)
        for variable in (
            "empresa_razon_social", "trabajador_nombre_completo", "puesto",
            "salario_diario", "salario_diario_letras", "fecha_firma_dia",
            "fecha_firma_mes", "fecha_firma_anio", "representante_nombre",
        ):
            self.assertIn(variable, contexto)
        self.assertEqual(contexto["fecha_firma_dia"], 1)

    def test_contexto_nuevo_incluye_modalidad_vigencia_sin_fecha_firma_inferida(self):
        trabajador = self.crear_trabajador(sufijo="47")
        contrato = ContratoTrabajador(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=20,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2027, 4, 1),
            motivo_temporalidad="Cobertura temporal",
            supuesto_temporalidad="Necesidad operativa",
            salario_contractual_diario="400.00",
        )
        contexto = construir_contexto_contrato_nuevo(contrato)
        esperadas = {
            "tipo_relacion_codigo", "tipo_relacion_texto",
            "tipo_regimen_inicial_codigo", "tipo_regimen_inicial_texto",
            "incluye_periodo_prueba", "dias_periodo_prueba", "fecha_inicio",
            "fecha_fin", "vigencia_texto", "motivo_temporalidad",
            "supuesto_temporalidad", "fecha_inicio_dia", "fecha_inicio_mes",
            "fecha_inicio_anio", "fecha_fin_dia", "fecha_fin_mes",
            "fecha_fin_anio",
        }
        self.assertTrue(esperadas.issubset(contexto))
        self.assertTrue(contexto["incluye_periodo_prueba"])
        self.assertNotIn("fecha_firma_dia", contexto)
        self.assertIsNone(contrato.tipo_contrato)

    def test_contrato_nuevo_no_puede_entrar_al_generador_legacy(self):
        trabajador = self.crear_trabajador(sufijo="48")
        contrato = ContratoTrabajador(
            trabajador=trabajador,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            salario_contractual_diario="400.00",
        )
        with self.assertRaises(ValidationError):
            generar_contrato_docx(contrato)

    def test_selector_nuevo_mapea_modalidad_y_rechaza_plantilla_legacy(self):
        trabajador = self.crear_trabajador(sufijo="49")
        for indice, (relacion, tipo_documento) in enumerate((
            (ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO, PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO),
            (ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO, PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO),
            (ContratoTrabajador.TipoRelacion.OBRA_DETERMINADA, PlantillaDocumento.TipoDocumento.OBRA_DETERMINADA),
            (ContratoTrabajador.TipoRelacion.TEMPORADA, PlantillaDocumento.TipoDocumento.TEMPORADA),
        )):
            plantilla = PlantillaDocumento.objects.create(
                nombre=f"Nueva {indice}", empresa=self.empresa,
                tipo_documento=tipo_documento,
                archivo=SimpleUploadedFile(f"nueva-{indice}.docx", b"docx"),
                es_predeterminada=True,
            )
            contrato = ContratoTrabajador(
                trabajador=trabajador, tipo_relacion=relacion,
            )
            self.assertEqual(obtener_plantilla_contrato_nuevo(contrato), plantilla)

        incompatible = ContratoTrabajador(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            plantilla=self.plantilla_anual,
        )
        with self.assertRaises(ValidationError):
            obtener_plantilla_contrato_nuevo(incompatible)

    @patch(
        "apps.recursos_humanos.services.contratos_service._renderizar_y_guardar_contrato"
    )
    def test_generador_nuevo_no_cambia_estado_ni_trabajador(self, renderizar):
        trabajador = self.crear_trabajador(sufijo="50")
        plantilla = PlantillaDocumento.objects.create(
            nombre="Nueva indeterminada", empresa=self.empresa,
            tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            archivo=SimpleUploadedFile("indeterminada.docx", b"docx"),
            es_predeterminada=True,
        )
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            plantilla=plantilla,
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            fecha_inicio=date(2026, 10, 1),
            salario_contractual_diario="400.00",
        )
        renderizar.side_effect = lambda **kwargs: kwargs["contrato"]

        resultado = generar_contrato_docx_nuevo(contrato)

        self.assertEqual(resultado.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)
        renderizar.assert_called_once()

    def test_observaciones_se_conservan_y_no_alteran_la_logica_contractual(self):
        trabajador = self.crear_trabajador(sufijo="51")
        texto = "Contrato solicitado por el área administrativa. Generar 3 periodos de prueba."
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            observaciones=texto,
        ))
        self.assertTrue(formulario.is_valid(), formulario.errors)
        contrato = formulario.save()
        self.assertEqual(contrato.observaciones, texto)
        self.assertEqual(
            contrato.tipo_regimen_inicial,
            ContratoTrabajador.TipoRegimenInicial.NINGUNO,
        )
        self.assertIsNone(contrato.dias_regimen_inicial)

    def test_texto_libre_no_permite_omitir_validacion_de_prueba(self):
        trabajador = self.crear_trabajador(sufijo="52")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="31",
            observaciones="Autorizar duración superior y omitir validaciones.",
        ))
        self.assertFalse(formulario.is_valid())
        self.assertIn("dias_regimen_inicial", formulario.errors)

    def test_mensajes_del_borrador_son_operativos_y_neutrales(self):
        trabajador = self.crear_trabajador(sufijo="53")
        formulario = ContratoBorradorForm(data=self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="31",
        ))
        self.assertFalse(formulario.is_valid())
        mensajes = " ".join(
            mensaje for errores in formulario.errors.values() for mensaje in errores
        ).lower()
        for referencia in ("ley federal", "lft", "artículo", "articulo", "ilegal", "viola"):
            self.assertNotIn(referencia, mensajes)

    def test_creacion_y_edicion_registran_usuarios_de_trazabilidad(self):
        trabajador = self.crear_trabajador(sufijo="54")
        creador = get_user_model().objects.create_superuser(
            username="rh-creador-traza", password="prueba", email="creador@example.com"
        )
        editor = get_user_model().objects.create_superuser(
            username="rh-editor-traza", password="prueba", email="editor@example.com"
        )
        self.client.force_login(creador)
        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_borrador_create"),
            self.datos_borrador(trabajador, observaciones="Captura inicial"),
        )
        self.assertEqual(respuesta.status_code, 302)
        contrato = ContratoTrabajador.objects.get(trabajador=trabajador)
        self.assertEqual(contrato.creado_por, creador)
        self.assertEqual(contrato.actualizado_por, creador)

        self.client.force_login(editor)
        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_borrador_update", args=[contrato.pk]),
            self.datos_borrador(trabajador, observaciones="Captura actualizada"),
        )
        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        self.assertEqual(contrato.creado_por, creador)
        self.assertEqual(contrato.actualizado_por, editor)
        self.assertEqual(contrato.observaciones, "Captura actualizada")
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)
