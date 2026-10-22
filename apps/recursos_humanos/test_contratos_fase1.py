from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from dateutil.relativedelta import relativedelta

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from docx import Document

from apps.direccion.models import (
    ConfiguracionSalarioContractual,
    Empresa,
    SalarioMinimoGeneral,
)
from apps.recursos_humanos.forms import ContratoBorradorForm, ContratoFirmadoForm
from apps.recursos_humanos.models import (
    Area,
    ContratoTrabajador,
    PlantillaDocumento,
    Puesto,
    Trabajador,
)
from apps.recursos_humanos.services.contratos_flujo_service import (
    obtener_etapa_contractual_siguiente,
    obtener_siguiente_numero_prueba,
    preparar_contrato_flujo,
    validar_borrador_secuencia,
    validar_flujo_contrato,
)
from apps.recursos_humanos.services.contratos_service import (
    construir_contexto_contrato,
    construir_contexto_contrato_nuevo,
    generar_contrato_docx,
    generar_contrato_docx_nuevo,
    obtener_plantilla_contrato_nuevo,
    salario_a_letras,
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

    def test_habilita_segunda_prueba_despues_de_la_primera(self):
        trabajador = self.crear_trabajador(sufijo="06")
        self.crear_contrato_prueba(trabajador)
        validar_flujo_contrato(
            trabajador, ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
        )

    def test_reingreso_misma_empresa_continua_la_secuencia(self):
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

    def test_usuario_normal_con_permiso_descarga_sin_cambiar_contrato(self):
        self.contrato.archivo_generado = SimpleUploadedFile(
            "contrato-consulta.docx", b"documento de prueba"
        )
        self.contrato.save(update_fields=["archivo_generado"])
        self.contrato.refresh_from_db()
        datos_antes = {
            "estado": self.contrato.estado,
            "actualizado_por_id": self.contrato.actualizado_por_id,
            "actualizado_en": self.contrato.actualizado_en,
        }
        url = reverse("recursos_humanos:contrato_download", args=[self.contrato.pk])

        primera = self.client.get(url)
        segunda = self.client.get(url)

        self.assertEqual(primera.status_code, 200)
        self.assertEqual(segunda.status_code, 200)
        self.contrato.refresh_from_db()
        self.assertEqual(
            {
                "estado": self.contrato.estado,
                "actualizado_por_id": self.contrato.actualizado_por_id,
                "actualizado_en": self.contrato.actualizado_en,
            },
            datos_antes,
        )

    def test_descarga_rechaza_post_incluso_con_permiso(self):
        self.contrato.archivo_generado = SimpleUploadedFile(
            "contrato-solo-get.docx", b"documento de prueba"
        )
        self.contrato.save(update_fields=["archivo_generado"])

        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_download", args=[self.contrato.pk])
        )

        self.assertEqual(respuesta.status_code, 405)

    def test_usuario_sin_permiso_no_descarga_contrato(self):
        self.contrato.archivo_generado = SimpleUploadedFile(
            "contrato-restringido.docx", b"documento de prueba"
        )
        self.contrato.save(update_fields=["archivo_generado"])
        usuario_sin_permiso = get_user_model().objects.create_user(
            username="sin-permiso-contrato", password="prueba"
        )
        self.client.force_login(usuario_sin_permiso)

        respuesta = self.client.get(
            reverse("recursos_humanos:contrato_download", args=[self.contrato.pk])
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_usuario_anonimo_no_descarga_contrato(self):
        self.contrato.archivo_generado = SimpleUploadedFile(
            "contrato-anonimo.docx", b"documento de prueba"
        )
        self.contrato.save(update_fields=["archivo_generado"])
        self.client.logout()

        respuesta = self.client.get(
            reverse("recursos_humanos:contrato_download", args=[self.contrato.pk])
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("login", respuesta.url)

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
            self.client.post(
                reverse("recursos_humanos:contrato_subir_firmado", args=[self.contrato.pk]),
                {},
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

    def datos_secuencia(self, trabajador, **cambios):
        inicio = trabajador.fecha_ingreso
        datos = self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio=inicio.isoformat(),
            fecha_fin=(inicio + timedelta(days=29)).isoformat(),
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="30",
            supuesto_temporalidad="Secuencia inicial",
            motivo_temporalidad="Secuencia contractual inicial",
        )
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
            PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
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
        self.assertTrue(formulario.is_valid(), formulario.errors)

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
        plantilla = self.plantilla_prueba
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
                self.datos_secuencia(trabajador, plantilla=plantilla.pk),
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

    def test_crear_primera_prueba_no_toca_estado_laboral(self):
        trabajador = self.crear_trabajador(sufijo="19")
        usuario = get_user_model().objects.create_superuser(
            username="rh-borrador", password="prueba", email="borrador@example.com"
        )
        self.client.force_login(usuario)
        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_borrador_create"),
            self.datos_secuencia(trabajador),
        )
        self.assertEqual(respuesta.status_code, 302)
        contrato = ContratoTrabajador.objects.get(trabajador=trabajador)
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        self.assertIsNone(contrato.tipo_contrato)
        self.assertEqual(contrato.numero_prueba, 1)
        self.assertEqual(contrato.plantilla, self.plantilla_prueba)
        self.assertEqual(contrato.fecha_fin, date(2026, 1, 30))
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

    def test_edicion_carga_fechas_iso_y_conserva_cambio(self):
        trabajador = self.crear_trabajador(sufijo="70")
        contrato = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.NINGUNO,
            fecha_inicio=date(2026, 10, 1),
            fecha_fin=date(2026, 12, 31),
            supuesto_temporalidad="prueba",
            motivo_temporalidad="prueba",
            observaciones="prueba",
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
        )
        usuario = get_user_model().objects.create_superuser(
            username="rh-edita-fechas", password="prueba",
            email="edita-fechas@example.com",
        )
        self.client.force_login(usuario)
        url = reverse(
            "recursos_humanos:contrato_borrador_update", args=[contrato.pk]
        )

        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'name="fecha_inicio" value="2026-10-01"')
        self.assertContains(respuesta, 'name="fecha_fin" value="2026-12-31"')

        datos = self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio="2026-10-02",
            fecha_fin="2026-12-30",
            supuesto_temporalidad="prueba",
            motivo_temporalidad="prueba",
            observaciones="prueba",
        )
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        self.assertEqual(contrato.fecha_inicio, date(2026, 10, 2))
        self.assertEqual(contrato.fecha_fin, date(2026, 12, 30))

        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'name="fecha_inicio" value="2026-10-02"')
        self.assertContains(respuesta, 'name="fecha_fin" value="2026-12-30"')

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

    def test_contexto_nuevo_incluye_modalidad_vigencia_y_fecha_local_generacion(self):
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
        fecha_generacion = timezone.make_aware(datetime(2026, 11, 15, 9, 30))
        contexto = construir_contexto_contrato_nuevo(
            contrato,
            fecha_generacion=fecha_generacion,
        )
        esperadas = {
            "tipo_relacion_codigo", "tipo_relacion_texto",
            "tipo_regimen_inicial_codigo", "tipo_regimen_inicial_texto",
            "incluye_periodo_prueba", "dias_periodo_prueba", "fecha_inicio",
            "fecha_fin", "vigencia_texto", "motivo_temporalidad",
            "supuesto_temporalidad", "fecha_inicio_dia", "fecha_inicio_mes",
            "fecha_inicio_anio", "fecha_fin_dia", "fecha_fin_mes",
            "fecha_fin_anio", "fecha_firma_dia", "fecha_firma_mes",
            "fecha_firma_anio", "salario_diario", "salario_diario_letras",
        }
        self.assertTrue(esperadas.issubset(contexto))
        self.assertTrue(contexto["incluye_periodo_prueba"])
        self.assertEqual(contexto["fecha_firma_dia"], 15)
        self.assertEqual(contexto["fecha_firma_mes"], "NOVIEMBRE")
        self.assertEqual(contexto["fecha_firma_anio"], 2026)
        self.assertNotEqual(contexto["fecha_firma_dia"], contrato.fecha_inicio.day)
        self.assertEqual(contexto["salario_diario"], "400.00")
        self.assertEqual(
            contexto["salario_diario_letras"],
            "CUATROCIENTOS PESOS 00/100 M.N.",
        )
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


class SecuenciaContractualInicialTests(ContratosRedisenioFase1Tests):
    def crear_etapa(self, trabajador, numero, inicio, *, estado=None):
        return ContratoTrabajador.objects.create(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=30,
            numero_prueba=numero,
            fecha_inicio=inicio,
            fecha_fin=inicio + timedelta(days=29),
            motivo_temporalidad="Secuencia contractual inicial",
            estado=estado or ContratoTrabajador.EstadoContrato.GENERADO,
        )

    def test_resuelve_prueba_uno_dos_tres_y_anual_en_orden(self):
        trabajador = self.crear_trabajador(sufijo="71")
        self.assertEqual(obtener_siguiente_numero_prueba(trabajador), 1)

        inicio = date(2026, 1, 1)
        for numero in (1, 2, 3):
            etapa = obtener_etapa_contractual_siguiente(trabajador)
            self.assertEqual(etapa["codigo"], f"PRUEBA_{numero}")
            contrato = self.crear_etapa(trabajador, numero, inicio)
            self.assertEqual(contrato.numero_prueba, numero)
            inicio = contrato.fecha_fin + timedelta(days=1)

        etapa = obtener_etapa_contractual_siguiente(trabajador)
        self.assertEqual(etapa["codigo"], "ANUAL")
        anual = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.NINGUNO,
            fecha_inicio=inicio,
            fecha_fin=inicio + relativedelta(years=1) - timedelta(days=1),
            motivo_temporalidad="Continuidad anual",
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
        )
        self.assertEqual(anual.tipo_contrato_flujo_display, "Contrato anual")
        self.assertEqual(
            obtener_etapa_contractual_siguiente(trabajador)["codigo"],
            "RENOVACION_ANUAL",
        )
        renovacion = obtener_etapa_contractual_siguiente(trabajador)
        self.assertEqual(renovacion["nombre"], "Renovación anual")
        self.assertEqual(renovacion["fecha_inicio_sugerida"], anual.fecha_fin + timedelta(days=1))

    def test_formulario_determina_prueba_y_fechas_sin_campos_tecnicos(self):
        trabajador = self.crear_trabajador(sufijo="80")
        plantilla = self.plantilla_prueba
        formulario = ContratoBorradorForm(
            data={
                "trabajador": trabajador.pk,
                "fecha_inicio": "2026-10-03",
                "observaciones": "Primera prueba",
            },
            aplicar_secuencia_inicial=True,
        )
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertEqual(
            formulario.cleaned_data["tipo_relacion"],
            ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
        )
        self.assertEqual(
            formulario.cleaned_data["tipo_regimen_inicial"],
            ContratoTrabajador.TipoRegimenInicial.PRUEBA,
        )
        self.assertEqual(formulario.cleaned_data["dias_regimen_inicial"], 30)
        self.assertEqual(formulario.cleaned_data["fecha_fin"], date(2026, 11, 1))
        self.assertEqual(formulario.cleaned_data["plantilla"], plantilla)

    def test_campos_determinados_por_secuencia_no_son_controles_editables(self):
        formulario = ContratoBorradorForm(aplicar_secuencia_inicial=True)
        for nombre in (
            "tipo_relacion",
            "tipo_regimen_inicial",
            "dias_regimen_inicial",
            "fecha_fin",
            "supuesto_temporalidad",
            "motivo_temporalidad",
        ):
            self.assertIsInstance(formulario.fields[nombre].widget, forms.HiddenInput)
            self.assertFalse(formulario.fields[nombre].required)

    def test_renovacion_anual_se_calcula_y_no_reinicia_pruebas(self):
        trabajador = self.crear_trabajador(sufijo="81")
        inicio = date(2026, 1, 1)
        for numero in (1, 2, 3):
            contrato = self.crear_etapa(trabajador, numero, inicio)
            inicio = contrato.fecha_fin + timedelta(days=1)
        anual = ContratoTrabajador.objects.create(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.NINGUNO,
            fecha_inicio=inicio,
            fecha_fin=inicio + relativedelta(years=1) - timedelta(days=1),
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
        )
        inicio_renovacion = anual.fecha_fin + timedelta(days=1)
        formulario = ContratoBorradorForm(
            data={
                "trabajador": trabajador.pk,
                "fecha_inicio": inicio_renovacion.isoformat(),
                "observaciones": "Renovación anual",
            },
            aplicar_secuencia_inicial=True,
        )
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertEqual(formulario.etapa_secuencia["codigo"], "RENOVACION_ANUAL")
        self.assertEqual(
            formulario.cleaned_data["fecha_fin"],
            inicio_renovacion + relativedelta(years=1) - timedelta(days=1),
        )
        self.assertEqual(
            formulario.cleaned_data["tipo_regimen_inicial"],
            ContratoTrabajador.TipoRegimenInicial.NINGUNO,
        )
        self.assertIsNone(formulario.cleaned_data["dias_regimen_inicial"])
        self.assertEqual(formulario.cleaned_data["plantilla"], self.plantilla_anual)

    def test_predecesor_borrador_no_habilita_etapa_siguiente(self):
        trabajador = self.crear_trabajador(sufijo="72")
        self.crear_etapa(
            trabajador,
            1,
            date(2026, 1, 1),
            estado=ContratoTrabajador.EstadoContrato.BORRADOR,
        )
        with self.assertRaises(ValidationError):
            obtener_etapa_contractual_siguiente(trabajador)

    def test_no_admite_prueba_fuera_de_orden_ni_cuarta_prueba(self):
        trabajador = self.crear_trabajador(sufijo="73")
        ContratoTrabajador.objects.create(
            trabajador=trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial=30,
            numero_prueba=2,
            fecha_inicio=date(2026, 1, 31),
            fecha_fin=date(2026, 3, 1),
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
        )
        with self.assertRaises(ValidationError):
            obtener_siguiente_numero_prueba(trabajador)

        ContratoTrabajador.objects.filter(trabajador=trabajador).delete()
        inicio = date(2026, 1, 1)
        for numero in (1, 2, 3):
            contrato = self.crear_etapa(trabajador, numero, inicio)
            inicio = contrato.fecha_fin + timedelta(days=1)
        self.assertIsNone(obtener_siguiente_numero_prueba(trabajador))
        with self.assertRaises(ValidationError):
            validar_borrador_secuencia(
                trabajador,
                tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
                tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
                dias_regimen_inicial=30,
                fecha_inicio=inicio,
                fecha_fin=inicio + timedelta(days=29),
            )

    def test_cancelado_no_cuenta_reingreso_continua_y_empresa_distinta_reinicia(self):
        anterior = self.crear_trabajador(sufijo="74")
        self.crear_etapa(
            anterior,
            1,
            date(2026, 1, 1),
            estado=ContratoTrabajador.EstadoContrato.CANCELADO,
        )
        self.assertEqual(obtener_siguiente_numero_prueba(anterior), 1)
        ContratoTrabajador.objects.filter(trabajador=anterior).delete()
        self.crear_etapa(anterior, 1, date(2026, 1, 1))
        anterior.activo = False
        anterior.estado_laboral = Trabajador.EstadoLaboral.BAJA
        anterior.save(update_fields=["activo", "estado_laboral"])
        reingreso = self.crear_trabajador(
            sufijo="75", anterior=anterior, curp=anterior.curp, rfc=anterior.rfc,
            fecha_ingreso=date(2026, 2, 1),
        )
        self.assertEqual(obtener_siguiente_numero_prueba(reingreso), 2)
        reingreso.activo = False
        reingreso.estado_laboral = Trabajador.EstadoLaboral.BAJA
        reingreso.save(update_fields=["activo", "estado_laboral"])
        otra_empresa = self.crear_trabajador(
            sufijo="76", empresa=self.otra_empresa, anterior=reingreso,
            curp=anterior.curp, rfc=anterior.rfc,
        )
        self.assertEqual(obtener_siguiente_numero_prueba(otra_empresa), 1)


class GeneracionContratoBorradorTests(ContratosRedisenioFase1Tests):
    def test_salario_a_letras_conserva_centavos(self):
        self.assertEqual(
            salario_a_letras("315.04"),
            "TRESCIENTOS QUINCE PESOS 04/100 M.N.",
        )
        self.assertEqual(
            salario_a_letras("315.67"),
            "TRESCIENTOS QUINCE PESOS 67/100 M.N.",
        )

    def test_integracion_prueba_uno_dos_tres_y_anual_genera_cada_documento(self):
        self.crear_salario_minimo()
        trabajador = self.crear_trabajador(sufijo="79")
        plantilla_prueba = self.crear_plantilla(
            tipo_documento=PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS
        )
        plantilla_anual = self.crear_plantilla(
            tipo_documento=PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO
        )
        usuario = self.usuario_rh("secuencia-completa")
        self.client.force_login(usuario)
        inicio = date(2026, 1, 1)

        for numero in (1, 2, 3):
            respuesta = self.client.post(
                reverse("recursos_humanos:contrato_borrador_create"),
                {
                    "trabajador": trabajador.pk,
                    "plantilla": plantilla_prueba.pk,
                    "tipo_relacion": ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
                    "fecha_inicio": inicio.isoformat(),
                    "fecha_fin": (inicio + timedelta(days=29)).isoformat(),
                    "tipo_regimen_inicial": ContratoTrabajador.TipoRegimenInicial.PRUEBA,
                    "dias_regimen_inicial": "30",
                    "supuesto_temporalidad": "Secuencia inicial",
                    "motivo_temporalidad": "Secuencia contractual inicial",
                    "observaciones": f"Prueba {numero}",
                },
            )
            self.assertEqual(respuesta.status_code, 302)
            contrato = ContratoTrabajador.objects.get(
                trabajador=trabajador, numero_prueba=numero
            )
            self.generar(contrato, usuario)
            contrato.refresh_from_db()
            self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.GENERADO)
            self.assertTrue(contrato.archivo_generado)
            self.assertIsNotNone(contrato.fecha_generacion_documento)
            self.assertEqual(
                contrato.salario_contractual_diario,
                trabajador.salario_real_diario,
            )
            self.assertIsNotNone(contrato.salario_minimo_referencia)
            self.assertIsNone(contrato.configuracion_salarial)
            inicio = contrato.fecha_fin + timedelta(days=1)

        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_borrador_create"),
            {
                "trabajador": trabajador.pk,
                "plantilla": plantilla_anual.pk,
                "tipo_relacion": ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
                "fecha_inicio": inicio.isoformat(),
                "fecha_fin": (
                    inicio + relativedelta(years=1) - timedelta(days=1)
                ).isoformat(),
                "tipo_regimen_inicial": ContratoTrabajador.TipoRegimenInicial.NINGUNO,
                "dias_regimen_inicial": "",
                "supuesto_temporalidad": "Continuidad anual",
                "motivo_temporalidad": "Continuidad anual",
                "observaciones": "Contrato anual",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        anual = ContratoTrabajador.objects.get(
            trabajador=trabajador,
            numero_prueba__isnull=True,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
        )
        self.generar(anual, usuario)
        anual.refresh_from_db()
        trabajador.refresh_from_db()
        self.assertEqual(anual.estado, ContratoTrabajador.EstadoContrato.GENERADO)
        self.assertTrue(anual.archivo_generado)
        self.assertEqual(anual.tipo_contrato_flujo_display, "Contrato anual")
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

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

    def datos_secuencia(self, trabajador, **cambios):
        inicio = trabajador.fecha_ingreso
        datos = self.datos_borrador(
            trabajador,
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio=inicio.isoformat(),
            fecha_fin=(inicio + timedelta(days=29)).isoformat(),
            tipo_regimen_inicial=ContratoTrabajador.TipoRegimenInicial.PRUEBA,
            dias_regimen_inicial="30",
            supuesto_temporalidad="Secuencia inicial",
            motivo_temporalidad="Secuencia contractual inicial",
        )
        datos.update(cambios)
        return datos

    def archivo_docx(
        self,
        nombre="contrato-nuevo.docx",
        texto=(
            "Trabajador: {{ trabajador_nombre_completo }} · Firma: "
            "{{ fecha_firma_dia }} {{ fecha_firma_mes }} {{ fecha_firma_anio }} "
            "· Salario: ${{ salario_diario }} "
            "({{ salario_diario_letras }})"
        ),
    ):
        documento = Document()
        documento.add_paragraph(texto)
        contenido = BytesIO()
        documento.save(contenido)
        return SimpleUploadedFile(
            nombre,
            contenido.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
        )

    def crear_plantilla(self, *, empresa=None, tipo_documento=None, activa=True):
        return PlantillaDocumento.objects.create(
            nombre="Plantilla contractual nueva",
            empresa=empresa or self.empresa,
            tipo_documento=(
                tipo_documento
                or PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO
            ),
            archivo=self.archivo_docx(),
            activa=activa,
        )

    def crear_salario_minimo(self, **cambios):
        datos = {
            "anio": 2026,
            "monto_diario": "315.04",
            "vigencia_inicio": date(2026, 1, 1),
            "vigencia_fin": date(2026, 12, 31),
            "fuente_referencia": "Resolución salario mínimo 2026",
            "activo": True,
        }
        datos.update(cambios)
        return SalarioMinimoGeneral.objects.create(**datos)

    def crear_borrador(self, *, trabajador=None, plantilla=None, **cambios):
        datos = {
            "trabajador": trabajador or self.crear_trabajador(sufijo="80"),
            "plantilla": plantilla,
            "estado": ContratoTrabajador.EstadoContrato.BORRADOR,
            "tipo_relacion": ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO,
            "tipo_regimen_inicial": ContratoTrabajador.TipoRegimenInicial.NINGUNO,
            "fecha_inicio": date(2026, 10, 1),
        }
        datos.update(cambios)
        return ContratoTrabajador.objects.create(**datos)

    def usuario_rh(self, sufijo="principal"):
        return get_user_model().objects.create_superuser(
            username=f"rh-genera-{sufijo}",
            password="prueba",
            email=f"rh-genera-{sufijo}@example.com",
        )

    def generar(self, contrato, usuario=None):
        self.client.force_login(usuario or self.usuario_rh())
        return self.client.post(
            reverse(
                "recursos_humanos:contrato_borrador_generar",
                args=[contrato.pk],
            )
        )

    def regresar_a_borrador(self, contrato, usuario=None):
        self.client.force_login(usuario or self.usuario_rh("edicion"))
        return self.client.post(
            reverse(
                "recursos_humanos:contrato_regresar_borrador",
                args=[contrato.pk],
            )
        )

    def contrato_con_documento(self, *, estado, sufijo="90"):
        contrato = self.crear_borrador(
            trabajador=self.crear_trabajador(sufijo=sufijo),
            plantilla=self.crear_plantilla(),
            estado=estado,
            salario_contractual_diario="315.04",
            fecha_generacion_documento=timezone.now(),
            observaciones="Información contractual conservada",
        )
        contrato.archivo_generado = self.archivo_docx(
            nombre=f"contrato-anterior-{sufijo}.docx"
        )
        contrato.save(update_fields=["archivo_generado"])
        return contrato

    def test_borrador_valido_genera_documento_estado_fecha_y_salario(self):
        salario_minimo = self.crear_salario_minimo()
        trabajador = self.crear_trabajador(sufijo="81")
        plantilla = self.crear_plantilla()
        contrato = self.crear_borrador(
            trabajador=trabajador,
            plantilla=plantilla,
        )
        estado_laboral = trabajador.estado_laboral
        momento_generacion = timezone.make_aware(datetime(2026, 11, 15, 9, 30))

        with patch(
            "apps.recursos_humanos.views.timezone.now",
            return_value=momento_generacion,
        ):
            respuesta = self.generar(contrato)

        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        trabajador.refresh_from_db()
        self.assertEqual(
            contrato.estado, ContratoTrabajador.EstadoContrato.GENERADO
        )
        self.assertTrue(contrato.archivo_generado)
        self.assertEqual(contrato.fecha_generacion_documento, momento_generacion)
        self.assertIsNone(contrato.configuracion_salarial)
        self.assertEqual(contrato.salario_minimo_referencia, salario_minimo)
        self.assertEqual(
            contrato.salario_contractual_diario,
            trabajador.salario_real_diario,
        )
        self.assertEqual(trabajador.estado_laboral, estado_laboral)
        documento = Document(contrato.archivo_generado.path)
        texto_generado = "\n".join(
            parrafo.text for parrafo in documento.paragraphs
        )
        self.assertIn("15 NOVIEMBRE 2026", texto_generado)
        self.assertNotIn("1 OCTUBRE 2026", texto_generado)
        self.assertIn("$400.00", texto_generado)
        self.assertIn(
            "CUATROCIENTOS PESOS 00/100 M.N.", texto_generado
        )
        self.assertNotIn("Escribir en letra la cantidad", texto_generado)
        self.assertNotIn("{{", texto_generado)
        self.assertNotIn("}}", texto_generado)

    def test_salario_igual_al_minimo_genera(self):
        salario_minimo = self.crear_salario_minimo()
        trabajador = self.crear_trabajador(sufijo="82")
        trabajador.salario_real_diario = salario_minimo.monto_diario
        trabajador.save(update_fields=["salario_real_diario"])
        contrato = self.crear_borrador(
            trabajador=trabajador,
            plantilla=self.crear_plantilla(),
        )

        self.generar(contrato)

        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.GENERADO)
        self.assertEqual(contrato.salario_contractual_diario, Decimal("315.04"))
        self.assertEqual(contrato.salario_minimo_referencia, salario_minimo)
        self.assertIsNone(contrato.configuracion_salarial)

    def test_salario_inferior_al_minimo_no_genera(self):
        self.crear_salario_minimo()
        trabajador = self.crear_trabajador(sufijo="83")
        trabajador.salario_real_diario = Decimal("300.00")
        trabajador.save(update_fields=["salario_real_diario"])
        contrato = self.crear_borrador(
            trabajador=trabajador,
            plantilla=self.crear_plantilla(),
        )

        self.generar(contrato)

        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        self.assertIsNone(contrato.salario_minimo_referencia)
        self.assertIsNone(contrato.salario_contractual_diario)
        self.assertFalse(contrato.archivo_generado)

    def test_contrato_historico_conserva_configuracion_y_snapshot(self):
        configuracion = ConfiguracionSalarioContractual.objects.create(
            nombre="Monto contractual histórico",
            monto_diario="315.04",
            vigencia_inicio=date(2025, 1, 1),
            vigencia_fin=date(2025, 12, 31),
            activa=True,
        )
        contrato = ContratoTrabajador.objects.create(
            trabajador=self.crear_trabajador(sufijo="84"),
            tipo_contrato=ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            configuracion_salarial=configuracion,
            salario_contractual_diario="315.04",
        )
        self.crear_salario_minimo()

        contrato.refresh_from_db()
        self.assertEqual(contrato.configuracion_salarial, configuracion)
        self.assertEqual(contrato.salario_contractual_diario, Decimal("315.04"))
        self.assertIsNone(contrato.salario_minimo_referencia)

    def test_contrato_que_cruza_anio_conserva_snapshot_y_referencia_inicial(self):
        salario_2026 = self.crear_salario_minimo()
        trabajador = self.crear_trabajador(sufijo="85")
        contrato = self.crear_borrador(
            trabajador=trabajador,
            plantilla=self.crear_plantilla(
                tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
            ),
            tipo_relacion=ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO,
            fecha_inicio=date(2026, 7, 1),
            fecha_fin=date(2027, 6, 30),
            motivo_temporalidad="Vigencia anual",
        )

        self.generar(contrato)
        contrato.refresh_from_db()
        snapshot = contrato.salario_contractual_diario
        SalarioMinimoGeneral.objects.create(
            anio=2027,
            monto_diario="330.00",
            vigencia_inicio=date(2027, 1, 1),
            vigencia_fin=date(2027, 12, 31),
            fuente_referencia="Resolución salario mínimo 2027",
            activo=True,
        )

        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.GENERADO)
        self.assertEqual(contrato.salario_minimo_referencia, salario_2026)
        self.assertEqual(contrato.salario_contractual_diario, snapshot)
        self.assertEqual(snapshot, trabajador.salario_real_diario)

    @patch("apps.recursos_humanos.views.generar_contrato_docx_nuevo")
    def test_doble_solicitud_no_genera_dos_documentos(self, generar):
        self.crear_salario_minimo()
        contrato = self.crear_borrador(plantilla=self.crear_plantilla())
        generar.side_effect = lambda contrato, **kwargs: contrato
        usuario = self.usuario_rh("doble")

        self.generar(contrato, usuario)
        self.generar(contrato, usuario)

        contrato.refresh_from_db()
        self.assertEqual(
            contrato.estado, ContratoTrabajador.EstadoContrato.GENERADO
        )
        generar.assert_called_once()

    def test_generado_regresa_a_borrador_sin_borrar_archivo_fisico(self):
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
        )
        contrato.refresh_from_db()
        trabajador = contrato.trabajador
        estado_laboral = trabajador.estado_laboral
        archivo_anterior = contrato.archivo_generado.name
        storage = contrato.archivo_generado.storage
        datos_antes = {
            "trabajador_id": contrato.trabajador_id,
            "tipo_relacion": contrato.tipo_relacion,
            "tipo_regimen_inicial": contrato.tipo_regimen_inicial,
            "fecha_inicio": contrato.fecha_inicio,
            "plantilla_id": contrato.plantilla_id,
            "salario_contractual_diario": contrato.salario_contractual_diario,
            "observaciones": contrato.observaciones,
        }

        respuesta = self.regresar_a_borrador(contrato)

        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        trabajador.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        self.assertFalse(contrato.archivo_generado)
        self.assertIsNone(contrato.fecha_generacion_documento)
        self.assertTrue(storage.exists(archivo_anterior))
        self.assertEqual(
            {campo: getattr(contrato, campo) for campo in datos_antes},
            datos_antes,
        )
        self.assertEqual(trabajador.estado_laboral, estado_laboral)

    def test_descargado_regresa_a_borrador(self):
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.DESCARGADO,
            sufijo="91",
        )

        self.regresar_a_borrador(contrato)

        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR)
        self.assertFalse(contrato.archivo_generado)

    def test_firmado_no_puede_regresar_a_borrador(self):
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.FIRMADO,
            sufijo="92",
        )
        archivo_anterior = contrato.archivo_generado.name

        self.regresar_a_borrador(contrato)

        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.FIRMADO)
        self.assertEqual(contrato.archivo_generado.name, archivo_anterior)
        self.assertIsNotNone(contrato.fecha_generacion_documento)

    def test_regresar_a_borrador_y_regenerar_crea_documento_nuevo(self):
        self.crear_salario_minimo()
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            sufijo="93",
        )
        archivo_anterior = contrato.archivo_generado.name
        storage = contrato.archivo_generado.storage

        self.regresar_a_borrador(contrato)
        contrato.refresh_from_db()
        self.generar(contrato, self.usuario_rh("regeneracion"))

        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.GENERADO)
        self.assertTrue(contrato.archivo_generado)
        self.assertNotEqual(contrato.archivo_generado.name, archivo_anterior)
        self.assertTrue(storage.exists(archivo_anterior))
        self.assertTrue(storage.exists(contrato.archivo_generado.name))
        self.assertIsNotNone(contrato.fecha_generacion_documento)

    def test_usuario_sin_permiso_no_regresa_contrato_a_borrador(self):
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            sufijo="94",
        )
        usuario = get_user_model().objects.create_user(
            username="sin-permiso-editar-contrato", password="prueba"
        )

        respuesta = self.regresar_a_borrador(contrato, usuario)

        self.assertEqual(respuesta.status_code, 403)
        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.GENERADO)
        self.assertTrue(contrato.archivo_generado)

    def test_borrador_sin_plantilla_permanece_borrador(self):
        self.crear_salario_minimo()
        contrato = self.crear_borrador(plantilla=None)

        self.generar(contrato)

        contrato.refresh_from_db()
        self.assertEqual(
            contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR
        )
        self.assertFalse(contrato.archivo_generado)

    def test_rechaza_plantilla_de_otra_empresa_o_modalidad(self):
        self.crear_salario_minimo()
        casos = (
            self.crear_plantilla(empresa=self.otra_empresa),
            self.crear_plantilla(
                tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO
            ),
        )
        for indice, plantilla in enumerate(casos, start=1):
            with self.subTest(plantilla=plantilla.pk):
                contrato = self.crear_borrador(
                    trabajador=self.crear_trabajador(sufijo=f"8{indice + 1}"),
                    plantilla=plantilla,
                )
                self.generar(contrato, self.usuario_rh(f"incompatible-{indice}"))
                contrato.refresh_from_db()
                self.assertEqual(
                    contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR
                )
                self.assertFalse(contrato.archivo_generado)

    def test_sin_salario_minimo_general_no_genera(self):
        contrato = self.crear_borrador(plantilla=self.crear_plantilla())

        self.generar(contrato)

        contrato.refresh_from_db()
        self.assertEqual(
            contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR
        )
        self.assertIsNone(contrato.salario_contractual_diario)
        self.assertFalse(contrato.archivo_generado)

    def test_usuario_sin_permiso_no_puede_generar(self):
        contrato = self.crear_borrador(plantilla=self.crear_plantilla())
        usuario = get_user_model().objects.create_user(
            username="sin-permiso-generar", password="prueba"
        )

        respuesta = self.generar(contrato, usuario)

        self.assertEqual(respuesta.status_code, 403)
        contrato.refresh_from_db()
        self.assertEqual(
            contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR
        )

    @patch("apps.recursos_humanos.views.generar_contrato_docx_nuevo")
    def test_error_renderizador_deja_borrador_sin_fecha(self, generar):
        self.crear_salario_minimo()
        contrato = self.crear_borrador(plantilla=self.crear_plantilla())
        generar.side_effect = RuntimeError("Fallo controlado del renderizador")

        self.generar(contrato)

        contrato.refresh_from_db()
        self.assertEqual(
            contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR
        )
        self.assertIsNone(contrato.fecha_generacion_documento)
        self.assertIsNone(contrato.salario_minimo_referencia)
        self.assertIsNone(contrato.salario_contractual_diario)
        self.assertFalse(contrato.archivo_generado)

    def test_variable_jinja_desconocida_deja_contrato_en_borrador(self):
        self.crear_salario_minimo()
        plantilla = PlantillaDocumento.objects.create(
            nombre="Plantilla con variable desconocida",
            empresa=self.empresa,
            tipo_documento=PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
            archivo=self.archivo_docx(
                "variable-desconocida.docx",
                "Dato: {{ variable_que_no_existe }}",
            ),
            activa=True,
        )
        contrato = self.crear_borrador(plantilla=plantilla)

        self.generar(contrato)

        contrato.refresh_from_db()
        self.assertEqual(
            contrato.estado, ContratoTrabajador.EstadoContrato.BORRADOR
        )
        self.assertIsNone(contrato.fecha_generacion_documento)
        self.assertFalse(contrato.archivo_generado)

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
            self.datos_secuencia(trabajador, observaciones="Captura inicial"),
        )
        self.assertEqual(respuesta.status_code, 302)
        contrato = ContratoTrabajador.objects.get(trabajador=trabajador)
        self.assertEqual(contrato.creado_por, creador)
        self.assertEqual(contrato.actualizado_por, creador)

        self.client.force_login(editor)
        respuesta = self.client.post(
            reverse("recursos_humanos:contrato_borrador_update", args=[contrato.pk]),
            self.datos_secuencia(trabajador, observaciones="Captura actualizada"),
        )
        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        self.assertEqual(contrato.creado_por, creador)
        self.assertEqual(contrato.actualizado_por, editor)
        self.assertEqual(contrato.observaciones, "Captura actualizada")
        trabajador.refresh_from_db()
        self.assertEqual(trabajador.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

    def test_descarga_no_modifica_estado_ni_trazabilidad_contractual(self):
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            sufijo="55",
        )
        usuario = self.usuario_rh("descarga-traza")
        self.client.force_login(usuario)
        estado_anterior = contrato.estado
        actualizado_por_anterior = contrato.actualizado_por_id
        actualizado_en_anterior = contrato.actualizado_en

        url = reverse("recursos_humanos:contrato_download", args=[contrato.pk])
        primera_respuesta = self.client.get(url)
        segunda_respuesta = self.client.get(url)

        self.assertEqual(primera_respuesta.status_code, 200)
        self.assertEqual(segunda_respuesta.status_code, 200)
        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, estado_anterior)
        self.assertEqual(contrato.actualizado_por_id, actualizado_por_anterior)
        self.assertEqual(contrato.actualizado_en, actualizado_en_anterior)
        self.assertEqual(primera_respuesta["Cache-Control"], "private, no-store")
        self.assertEqual(primera_respuesta["X-Content-Type-Options"], "nosniff")

    def test_firma_registra_archivo_fecha_y_usuario(self):
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.GENERADO,
            sufijo="56",
        )
        usuario = self.usuario_rh("firma-traza")
        self.client.force_login(usuario)

        respuesta = self.client.post(
            reverse(
                "recursos_humanos:contrato_subir_firmado", args=[contrato.pk]
            ),
            {
                "tipo_firma": ContratoTrabajador.TipoFirma.AUTOGRAFA_ESCANEADA,
                "fecha_firma": "2026-10-04",
                "archivo_firmado": SimpleUploadedFile(
                    "contrato-firmado.pdf", b"documento-firmado"
                ),
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.FIRMADO)
        self.assertEqual(contrato.fecha_firma, date(2026, 10, 4))
        self.assertTrue(contrato.archivo_firmado)
        self.assertEqual(contrato.actualizado_por, usuario)

    def test_contrato_cancelado_no_admite_registrar_firma(self):
        contrato = self.contrato_con_documento(
            estado=ContratoTrabajador.EstadoContrato.CANCELADO,
            sufijo="57",
        )
        usuario = self.usuario_rh("firma-cancelado")
        self.client.force_login(usuario)

        respuesta = self.client.get(
            reverse(
                "recursos_humanos:contrato_subir_firmado", args=[contrato.pk]
            )
        )

        self.assertEqual(respuesta.status_code, 404)
        contrato.refresh_from_db()
        self.assertEqual(contrato.estado, ContratoTrabajador.EstadoContrato.CANCELADO)
        self.assertFalse(contrato.archivo_firmado)
