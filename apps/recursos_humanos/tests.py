from datetime import date, timedelta
from io import BytesIO
import tempfile
import zipfile
from types import SimpleNamespace
from unittest.mock import patch
from django.utils.html import escape

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from docx import Document
from openpyxl import load_workbook

from apps.direccion.models import Empresa
from apps.recursos_humanos.forms import (
    ActaAdministrativaForm,
    BajaTrabajadorForm,
    MemorandumForm,
    RenunciaVoluntariaFirmadaForm,
    validar_archivo_expediente,
)

from apps.sistema.models import (
    ModuloSistema,
    NotificacionSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    RolSistema,
)
from apps.recursos_humanos.services.alertas_documentos_service import (
    obtener_etapa_alerta,
    obtener_fecha_limite_documento,
    sincronizar_alerta_documento,
    sincronizar_alertas_documentos,
)
from apps.recursos_humanos.services.documentos_trabajador_service import (
    guardar_documento_trabajador,
)

from apps.mi_espacio.views import obtener_o_crear_intencion_renuncia
from apps.recursos_humanos.models import (
    Area,
    BajaTrabajador,
    IntencionRenuncia,
    IncapacidadTrabajador,
    Puesto,
    RenunciaVoluntaria,
    Trabajador,
    DocumentoTrabajador,
    PlantillaDocumento,
    ResguardoTrabajador,
    DetalleResguardoTrabajador,
    CierreResguardoTrabajador,
    DetalleCierreResguardoTrabajador,
    ResguardoColectivo,
    ParticipanteResguardoColectivo,
    DetalleResguardoColectivo,
    AsignacionDetalleResguardoColectivo,
    MovimientoArticuloResguardoColectivo,
    MovimientoParticipanteResguardoColectivo,
    Memorandum,
    DiaNoLaborable,
    AvisoInfonavit,
    CreditoInfonavit,
    DescuentoProgramadoInfonavit,
)
from apps.recursos_humanos.services.bajas_service import (
    cancelar_baja_trabajador,
    confirmar_baja_trabajador,
    obtener_resguardos_pendientes_devolucion,
    recibir_renuncia_firmada,
)
from apps.recursos_humanos.services.intenciones_renuncia_service import (
    registrar_seguimiento_intencion,
)
from apps.recursos_humanos.services.infonavit_service import (
    confirmar_descuento_programado,
    generar_calendario_descuentos,
    omitir_descuento_programado,
    registrar_aviso_infonavit,
    sincronizar_declaracion_trabajador,
    verificar_credito_infonavit,
    sincronizar_notificaciones_descuentos_infonavit,
)
from apps.recursos_humanos.services.incapacidades_service import (
    confirmar_reincorporacion_incapacidad,
    incapacidades_pendientes_reincorporacion,
)
from apps.recursos_humanos.services.resguardos_cierre_service import (
    registrar_cierre_resguardo,
)
from apps.recursos_humanos.services.resguardos_colectivos_service import (
    cantidad_pendiente_asignacion,
    cantidad_pendiente_compartida,
    cerrar_resguardo_colectivo,
    registrar_movimiento_articulo_colectivo,
    registrar_reincorporacion_participante_colectivo,
    registrar_reposicion_asignacion_colectiva,
    registrar_reposicion_compartida,
    registrar_salida_participante_colectivo,
)
from apps.recursos_humanos.services.documentos_trabajador_service import (
    guardar_documento_trabajador,
)
from apps.recursos_humanos.services.contratos_service import salario_a_letras
from apps.recursos_humanos.services.plantillas_service import (
    obtener_plantilla_para_empresa,
)
from apps.recursos_humanos.services.memorandums_service import (
    construir_variables_memorandum,
    generar_memorandum_docx,
    insertar_asunto_documento,
    obtener_destinatarios_memorandum,
    reemplazar_variables_documento,
)

from apps.recursos_humanos.services.vacaciones_service import (
    calcular_anios_cumplidos,
    calcular_fecha_reintegro_vacaciones,
    calcular_resumen_vacaciones,
    obtener_dias_vacaciones_por_ley,
    obtener_fechas_vacaciones_validas,
    obtener_periodo_anual_vacaciones,
)

from apps.recursos_humanos.services.cuentas_trabajador_service import (
    crear_cuenta_trabajador,
    generar_password_temporal,
    generar_username_trabajador,
    obtener_rol_trabajador,
    actualizar_rol_cuenta_trabajador,
)
from apps.recursos_humanos.services.expedientes_service import (
    obtener_estado_documental_trabajador,
    obtener_estado_expediente_completo,
)

from apps.sistema.models import NotificacionSistema


class TestigosActaAdministrativaTests(TestCase):
    def test_solo_muestra_testigos_autorizados_por_usuario(self):
        empresa = Empresa.objects.create(
            nombre_comercial="Empresa testigos", razon_social="Empresa Testigos SA"
        )
        area = Area.objects.create(nombre="Área testigos")
        puesto = Puesto.objects.create(nombre="Jefe de área testigos")
        ids_autorizados = []
        for indice, username in enumerate(("fabiola.preza", "anabell.coria"), 1):
            usuario = get_user_model().objects.create_user(username=username)
            trabajador = Trabajador.objects.create(
                nombre=username.split(".")[0].title(),
                apellido_paterno=username.split(".")[1].title(),
                sexo=Trabajador.Sexo.FEMENINO,
                curp=f"TEST000101MDFXX{indice:03d}",
                rfc=f"TEST000101{indice:03d}",
                empresa=empresa,
                area=area,
                puesto=puesto,
                usuario=usuario,
                salario_real_diario="400.00",
            )
            ids_autorizados.append(trabajador.pk)
        no_autorizado = Trabajador.objects.create(
            nombre="Otra",
            apellido_paterno="Jefatura",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="OTRA000101MDFXXX01",
            rfc="OTRA000101A01",
            empresa=empresa,
            area=area,
            puesto=puesto,
            salario_real_diario="400.00",
        )

        formulario = ActaAdministrativaForm()

        self.assertCountEqual(
            formulario.fields["testigo_1_trabajador"].queryset.values_list(
                "pk", flat=True
            ),
            ids_autorizados,
        )
        self.assertCountEqual(
            formulario.fields["testigo_2_trabajador"].queryset.values_list(
                "pk", flat=True
            ),
            ids_autorizados,
        )
        self.assertNotIn(
            no_autorizado.pk,
            formulario.fields["testigo_1_trabajador"].queryset.values_list(
                "pk", flat=True
            ),
        )


class MotorVacacionesTests(SimpleTestCase):
    def test_tabla_dias_por_antiguedad(self):
        casos = {
            0: 0,
            1: 12,
            2: 14,
            3: 16,
            4: 18,
            5: 20,
            6: 22,
            10: 22,
            11: 24,
            15: 24,
            16: 26,
        }

        for antiguedad, dias in casos.items():
            with self.subTest(antiguedad=antiguedad):
                self.assertEqual(obtener_dias_vacaciones_por_ley(antiguedad), dias)

    def test_aniversario_de_ingreso_en_29_de_febrero(self):
        trabajador = SimpleNamespace(fecha_ingreso=date(2024, 2, 29))

        self.assertEqual(
            calcular_anios_cumplidos(trabajador, date(2025, 2, 28)),
            1,
        )
        self.assertEqual(
            obtener_periodo_anual_vacaciones(trabajador, date(2025, 2, 28)),
            (date(2025, 2, 28), date(2026, 2, 27), 1),
        )

    @patch(
        "apps.recursos_humanos.services.vacaciones_service.calcular_dias_usados_en_periodo",
        return_value=3,
    )
    def test_resumen_unico_conserva_campos_de_dashboard_y_validacion(self, _calculo):
        trabajador = SimpleNamespace(fecha_ingreso=date(2023, 9, 1))

        resumen = calcular_resumen_vacaciones(trabajador, date(2026, 9, 8))

        self.assertEqual(resumen["dias_disponibles"], 16)
        self.assertEqual(resumen["dias_correspondientes"], 16)
        self.assertEqual(resumen["dias_usados"], 3)
        self.assertEqual(resumen["dias_utilizados"], 3)
        self.assertEqual(resumen["dias_restantes"], 13)

    @patch("apps.recursos_humanos.services.vacaciones_service.es_dia_no_laborable")
    @patch(
        "apps.recursos_humanos.services.vacaciones_service.trabajador_labora_en_fecha"
    )
    def test_festivo_dentro_del_rango_no_consume_vacaciones(
        self,
        trabajador_labora_en_fecha,
        es_dia_no_laborable,
    ):
        trabajador = SimpleNamespace()
        trabajador_labora_en_fecha.return_value = True
        es_dia_no_laborable.side_effect = lambda _trabajador, fecha: fecha == date(
            2026, 9, 16
        )

        fechas = obtener_fechas_vacaciones_validas(
            trabajador,
            date(2026, 9, 14),
            date(2026, 9, 17),
        )

        self.assertEqual(
            fechas,
            [date(2026, 9, 14), date(2026, 9, 15), date(2026, 9, 17)],
        )

    @patch("apps.recursos_humanos.services.vacaciones_service.es_dia_no_laborable")
    @patch(
        "apps.recursos_humanos.services.vacaciones_service.trabajador_labora_en_fecha"
    )
    def test_reintegro_salta_festivo(
        self,
        trabajador_labora_en_fecha,
        es_dia_no_laborable,
    ):
        trabajador = SimpleNamespace()
        trabajador_labora_en_fecha.return_value = True
        es_dia_no_laborable.side_effect = lambda _trabajador, fecha: fecha == date(
            2026, 9, 16
        )

        self.assertEqual(
            calcular_fecha_reintegro_vacaciones(trabajador, date(2026, 9, 15)),
            date(2026, 9, 17),
        )


class ContratosDocumentoTests(SimpleTestCase):
    def test_salario_contractual_a_letras(self):
        self.assertEqual(
            salario_a_letras("315.04"),
            "TRESCIENTOS QUINCE PESOS 04/100 M.N.",
        )

    def test_salario_terminado_en_uno_concuerda_con_pesos(self):
        self.assertEqual(
            salario_a_letras("321.00"),
            "TRESCIENTOS VEINTIÚN PESOS 00/100 M.N.",
        )


class FlujoRenunciaBajaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user(
            username="trabajador-renuncia",
            password="prueba",
        )
        cls.usuario_rh = get_user_model().objects.create_user(
            username="rh-renuncia",
            password="prueba",
        )
        area = Area.objects.create(nombre="Área prueba renuncia")
        puesto = Puesto.objects.create(nombre="Puesto prueba renuncia")
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA",
            apellido_paterno="PRUEBA",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPPRUEBA00000001",
            rfc="RFCRENUNCIA01",
            area=area,
            puesto=puesto,
            salario_real_diario="500.00",
            usuario=cls.usuario,
        )

    @patch("apps.mi_espacio.views.crear_notificacion_sistema")
    def test_entrar_repetidamente_no_duplica_intencion(self, crear_notificacion):
        primera = obtener_o_crear_intencion_renuncia(self.usuario, self.trabajador)
        segunda = obtener_o_crear_intencion_renuncia(self.usuario, self.trabajador)

        self.assertEqual(primera.pk, segunda.pk)
        self.assertEqual(
            IntencionRenuncia.objects.filter(trabajador=self.trabajador).count(),
            1,
        )
        crear_notificacion.assert_called_once()

    @patch("apps.mi_espacio.views.crear_notificacion_sistema")
    def test_cambio_de_usuario_no_duplica_intencion_abierta(self, crear_notificacion):
        otro_usuario = get_user_model().objects.create_user(
            username="otro-usuario-renuncia",
            password="prueba",
        )
        primera = obtener_o_crear_intencion_renuncia(self.usuario, self.trabajador)
        segunda = obtener_o_crear_intencion_renuncia(otro_usuario, self.trabajador)

        self.assertEqual(primera.pk, segunda.pk)
        self.assertEqual(
            IntencionRenuncia.objects.filter(trabajador=self.trabajador).count(),
            1,
        )
        crear_notificacion.assert_called_once()

    def test_seguimiento_contacta_y_descarta_con_auditoria(self):
        intencion = IntencionRenuncia.objects.create(
            trabajador=self.trabajador,
            usuario=self.usuario,
        )

        intencion = registrar_seguimiento_intencion(
            intencion=intencion,
            estado=IntencionRenuncia.EstadoIntencion.CONTACTADO,
            observaciones="Se realizó contacto telefónico.",
            usuario=self.usuario_rh,
        )
        self.assertEqual(intencion.estado, IntencionRenuncia.EstadoIntencion.CONTACTADO)
        self.assertEqual(intencion.atendido_por, self.usuario_rh)
        self.assertIsNotNone(intencion.fecha_atencion)

        intencion = registrar_seguimiento_intencion(
            intencion=intencion,
            estado=IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
            observaciones="Dirección da luz verde a Recursos Humanos.",
            usuario=self.usuario_rh,
        )
        self.assertEqual(
            intencion.estado,
            IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
        )

        intencion = registrar_seguimiento_intencion(
            intencion=intencion,
            estado=IntencionRenuncia.EstadoIntencion.DESCARTADO,
            observaciones="El trabajador confirmó que no continuará.",
            usuario=self.usuario_rh,
        )
        self.assertEqual(intencion.estado, IntencionRenuncia.EstadoIntencion.DESCARTADO)
        self.assertEqual(
            intencion.observaciones_rh,
            "El trabajador confirmó que no continuará.",
        )

    def test_modelo_rechaza_dos_intenciones_abiertas(self):
        IntencionRenuncia.objects.create(
            trabajador=self.trabajador,
            usuario=self.usuario,
        )
        duplicada = IntencionRenuncia(
            trabajador=self.trabajador,
            usuario=self.usuario,
        )

        with self.assertRaisesMessage(ValidationError, "ya tiene una intención"):
            duplicada.full_clean()

    def crear_renuncia_firmada(self, fecha_baja=None):
        intencion = IntencionRenuncia.objects.create(
            trabajador=self.trabajador,
            usuario=self.usuario,
            estado=IntencionRenuncia.EstadoIntencion.AUTORIZADO_RECEPCION_RH,
        )
        return RenunciaVoluntaria.objects.create(
            trabajador=self.trabajador,
            intencion_renuncia=intencion,
            fecha_renuncia=timezone.localdate(),
            fecha_baja=fecha_baja or timezone.localdate(),
            documento_firmado="recursos_humanos/renuncias_voluntarias/firmadas/prueba.pdf",
            fecha_firma=timezone.localdate(),
            estado=RenunciaVoluntaria.EstadoRenuncia.FIRMADA,
        )

    def test_rh_no_puede_recibir_sin_luz_verde_de_direccion(self):
        intencion = IntencionRenuncia.objects.create(
            trabajador=self.trabajador,
            usuario=self.usuario,
        )
        renuncia = RenunciaVoluntaria.objects.create(
            trabajador=self.trabajador,
            intencion_renuncia=intencion,
            fecha_renuncia=timezone.localdate(),
            fecha_baja=timezone.localdate(),
            documento_firmado="recursos_humanos/renuncias_voluntarias/firmadas/pendiente.pdf",
            fecha_firma=timezone.localdate(),
            estado=RenunciaVoluntaria.EstadoRenuncia.FIRMADA,
        )

        with self.assertRaisesMessage(ValidationError, "luz verde"):
            recibir_renuncia_firmada(renuncia, self.usuario_rh)

        self.assertFalse(
            BajaTrabajador.objects.filter(renuncia_origen=renuncia).exists()
        )

    def test_recibir_renuncia_prepara_una_sola_baja_sin_desactivar(self):
        renuncia = self.crear_renuncia_firmada()

        primera_baja, creada = recibir_renuncia_firmada(renuncia, self.usuario_rh)
        segunda_baja, creada_segunda = recibir_renuncia_firmada(
            renuncia,
            self.usuario_rh,
        )

        self.assertTrue(creada)
        self.assertFalse(creada_segunda)
        self.assertEqual(primera_baja.pk, segunda_baja.pk)
        self.assertEqual(BajaTrabajador.objects.count(), 1)
        self.assertEqual(primera_baja.renuncia_origen, renuncia)
        self.trabajador.refresh_from_db()
        renuncia.refresh_from_db()
        self.assertTrue(self.trabajador.activo)
        self.assertTrue(self.usuario.is_active)
        self.assertEqual(
            renuncia.estado,
            RenunciaVoluntaria.EstadoRenuncia.RECIBIDA_RH,
        )

    def test_cancelacion_administrativa_permite_preparar_baja_corregida(self):
        renuncia = self.crear_renuncia_firmada()
        baja_original, _ = recibir_renuncia_firmada(renuncia, self.usuario_rh)

        cancelar_baja_trabajador(
            baja=baja_original,
            usuario_cancela=self.usuario_rh,
            alcance=BajaTrabajador.AlcanceCancelacion.CORRECCION_ADMINISTRATIVA,
            motivo="La fecha efectiva requiere corrección.",
        )
        renuncia.refresh_from_db()
        baja_original.refresh_from_db()
        self.assertEqual(baja_original.estado, BajaTrabajador.EstadoBaja.CANCELADA)
        self.assertEqual(
            baja_original.alcance_cancelacion,
            BajaTrabajador.AlcanceCancelacion.CORRECCION_ADMINISTRATIVA,
        )
        self.assertEqual(renuncia.estado, RenunciaVoluntaria.EstadoRenuncia.RECIBIDA_RH)

        baja_corregida, creada = recibir_renuncia_firmada(renuncia, self.usuario_rh)
        self.assertTrue(creada)
        self.assertNotEqual(baja_original.pk, baja_corregida.pk)
        self.assertEqual(baja_corregida.renuncia_origen, renuncia)
        self.assertEqual(
            BajaTrabajador.objects.filter(renuncia_origen=renuncia).count(),
            2,
        )

    def test_desistimiento_cancela_baja_renuncia_e_intencion(self):
        renuncia = self.crear_renuncia_firmada()
        baja, _ = recibir_renuncia_firmada(renuncia, self.usuario_rh)

        cancelar_baja_trabajador(
            baja=baja,
            usuario_cancela=self.usuario_rh,
            alcance=BajaTrabajador.AlcanceCancelacion.DESISTIMIENTO_RENUNCIA,
            motivo="El trabajador decidió continuar laborando.",
        )

        baja.refresh_from_db()
        renuncia.refresh_from_db()
        renuncia.intencion_renuncia.refresh_from_db()
        self.trabajador.refresh_from_db()
        self.assertEqual(baja.estado, BajaTrabajador.EstadoBaja.CANCELADA)
        self.assertEqual(renuncia.estado, RenunciaVoluntaria.EstadoRenuncia.CANCELADA)
        self.assertEqual(
            renuncia.intencion_renuncia.estado,
            IntencionRenuncia.EstadoIntencion.DESCARTADO,
        )
        self.assertTrue(self.trabajador.activo)

    def test_baja_no_admite_renuncia_de_otro_trabajador(self):
        otro = Trabajador.objects.create(
            nombre="OTRA",
            apellido_paterno="PERSONA",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPOTRAPERSONA001",
            rfc="RFCOTRAPER01",
            area=self.trabajador.area,
            puesto=self.trabajador.puesto,
            salario_real_diario="500.00",
        )
        renuncia = self.crear_renuncia_firmada()
        baja = BajaTrabajador(
            trabajador=otro,
            renuncia_origen=renuncia,
            tipo_baja=BajaTrabajador.TipoBaja.RENUNCIA_VOLUNTARIA,
            fecha_baja=timezone.localdate(),
            motivo="PRUEBA",
        )

        with self.assertRaisesMessage(ValidationError, "mismo trabajador"):
            baja.full_clean()

    def test_no_permite_confirmar_baja_antes_de_fecha_efectiva(self):
        renuncia = self.crear_renuncia_firmada(
            fecha_baja=timezone.localdate() + timedelta(days=1),
        )
        baja, _ = recibir_renuncia_firmada(renuncia, self.usuario_rh)

        with self.assertRaisesMessage(ValidationError, "fecha futura"):
            confirmar_baja_trabajador(baja, self.usuario_rh)

    def test_no_permite_confirmar_baja_sin_documento_formal(self):
        baja = BajaTrabajador.objects.create(
            trabajador=self.trabajador,
            tipo_baja=BajaTrabajador.TipoBaja.TERMINO_CONTRATO,
            fecha_baja=timezone.localdate(),
            motivo="Término de contrato de prueba.",
            registrado_por=self.usuario_rh,
        )

        with self.assertRaisesMessage(ValidationError, "documento formal"):
            confirmar_baja_trabajador(baja, self.usuario_rh)

    def test_no_permite_recibir_renuncia_con_fecha_firma_futura(self):
        renuncia = self.crear_renuncia_firmada()
        renuncia.fecha_firma = timezone.localdate() + timedelta(days=1)
        RenunciaVoluntaria.objects.filter(pk=renuncia.pk).update(
            fecha_firma=renuncia.fecha_firma,
        )

        with self.assertRaisesMessage(ValidationError, "no puede ser futura"):
            recibir_renuncia_firmada(renuncia, self.usuario_rh)

    def test_formulario_rechaza_fecha_baja_anterior_al_ingreso(self):
        form = BajaTrabajadorForm(
            data={
                "trabajador": self.trabajador.pk,
                "tipo_baja": BajaTrabajador.TipoBaja.TERMINO_CONTRATO,
                "fecha_baja": self.trabajador.fecha_ingreso - timedelta(days=1),
                "motivo": "Prueba de validación cronológica.",
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("fecha_baja", form.errors)

    def test_formulario_renuncia_rechaza_fecha_firma_futura(self):
        renuncia = self.crear_renuncia_firmada()
        archivo = SimpleUploadedFile("renuncia.pdf", b"%PDF-1.4 prueba")
        form = RenunciaVoluntariaFirmadaForm(
            data={"fecha_firma": timezone.localdate() + timedelta(days=1)},
            files={"documento_firmado": archivo},
            instance=renuncia,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("fecha_firma", form.errors)

    def test_confirmar_baja_desactiva_trabajador_y_usuario(self):
        renuncia = self.crear_renuncia_firmada()
        baja, _ = recibir_renuncia_firmada(renuncia, self.usuario_rh)

        confirmar_baja_trabajador(baja, self.usuario_rh)

        self.trabajador.refresh_from_db()
        self.usuario.refresh_from_db()
        baja.refresh_from_db()
        self.assertEqual(baja.estado, BajaTrabajador.EstadoBaja.CONFIRMADA)
        self.assertEqual(
            self.trabajador.estado_laboral,
            Trabajador.EstadoLaboral.BAJA,
        )
        self.assertFalse(self.trabajador.activo)
        self.assertFalse(self.usuario.is_active)

    def test_resguardo_colectivo_activo_bloquea_baja_hasta_salida(self):
        empresa = Empresa.objects.create(
            nombre_comercial="EMPRESA BAJA COLECTIVA",
            razon_social="EMPRESA BAJA COLECTIVA, S.A. DE C.V.",
        )
        resguardo = ResguardoColectivo.objects.create(
            empresa=empresa,
            tipo_grupo=ResguardoColectivo.TipoGrupo.AREA,
            area=self.trabajador.area,
            modalidad_uso=ResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
            fecha_entrega=timezone.localdate(),
            estado=ResguardoColectivo.EstadoResguardo.ACTIVO,
        )
        participacion = ParticipanteResguardoColectivo.objects.create(
            resguardo=resguardo,
            trabajador=self.trabajador,
            estado=ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO,
        )
        renuncia = self.crear_renuncia_firmada()
        baja, _ = recibir_renuncia_firmada(renuncia, self.usuario_rh)

        with self.assertRaisesMessage(ValidationError, "colectivos"):
            confirmar_baja_trabajador(baja, self.usuario_rh)

        participacion.estado = ParticipanteResguardoColectivo.EstadoParticipante.SALIO
        participacion.save(update_fields=["estado"])
        confirmar_baja_trabajador(baja, self.usuario_rh)

        baja.refresh_from_db()
        self.assertEqual(baja.estado, BajaTrabajador.EstadoBaja.CONFIRMADA)


class CierreResguardoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario_rh = get_user_model().objects.create_superuser(
            username="rh-resguardos",
            password="prueba",
            email="rh-resguardos@example.com",
        )
        area = Area.objects.create(nombre="Área prueba resguardos")
        puesto = Puesto.objects.create(nombre="Puesto prueba resguardos")
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA",
            apellido_paterno="RESGUARDO",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPRESGUARDO0001X",
            rfc="RFCRESGUARDO1",
            area=area,
            puesto=puesto,
            salario_real_diario="500.00",
        )

    def setUp(self):
        self.client.force_login(self.usuario_rh)

    def crear_resguardo(self, tipo_control, cantidad="1.00"):
        resguardo = ResguardoTrabajador.objects.create(
            trabajador=self.trabajador,
            fecha_entrega=timezone.localdate(),
            estado=ResguardoTrabajador.EstadoResguardo.ACTIVO,
        )
        detalle = DetalleResguardoTrabajador.objects.create(
            resguardo=resguardo,
            tipo_articulo=DetalleResguardoTrabajador.TipoArticulo.HERRAMIENTA,
            tipo_control=tipo_control,
            nombre_articulo="ARTÍCULO DE PRUEBA",
            cantidad=cantidad,
        )
        return resguardo, detalle

    def test_resguardo_activo_no_puede_editarse(self):
        resguardo, _ = self.crear_resguardo(
            DetalleResguardoTrabajador.TipoControl.RETORNABLE
        )
        respuesta = self.client.get(
            reverse("recursos_humanos:resguardo_update", args=[resguardo.pk])
        )
        self.assertRedirects(
            respuesta,
            f"/recursos-humanos/resguardos/{resguardo.pk}/?embed=1",
            fetch_redirect_response=False,
        )

    def test_clasificacion_historica_solo_cambia_tipo_control(self):
        resguardo, detalle = self.crear_resguardo(
            DetalleResguardoTrabajador.TipoControl.POR_CLASIFICAR,
            cantidad="3.00",
        )
        respuesta = self.client.post(
            reverse(
                "recursos_humanos:resguardo_clasificar_articulos",
                args=[resguardo.pk],
            ),
            {f"tipo_control_{detalle.pk}": "RETORNABLE"},
        )
        self.assertEqual(respuesta.status_code, 302)
        detalle.refresh_from_db()
        self.assertEqual(
            detalle.tipo_control,
            DetalleResguardoTrabajador.TipoControl.RETORNABLE,
        )
        self.assertEqual(detalle.cantidad, 3)

    def test_fin_de_vida_cierra_resguardo_sin_recepcion_fisica(self):
        resguardo, detalle = self.crear_resguardo(
            DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
            cantidad="2.00",
        )
        resultado = registrar_cierre_resguardo(
            resguardo=resguardo,
            recibido_por=self.usuario_rh,
            movimientos=[
                {
                    "detalle_id": detalle.pk,
                    "cantidad": "2.00",
                    "resultado": DetalleCierreResguardoTrabajador.Resultado.FIN_VIDA_USO,
                }
            ],
        )
        resguardo.refresh_from_db()
        movimiento = resultado["cierre"].detalles.get()
        self.assertTrue(resultado["cerrado"])
        self.assertEqual(
            resguardo.estado,
            ResguardoTrabajador.EstadoResguardo.CERRADO,
        )
        self.assertFalse(movimiento.recibido_fisicamente)
        self.assertEqual(
            movimiento.responsabilidad,
            DetalleCierreResguardoTrabajador.Responsabilidad.NO_APLICA,
        )

    def test_cierre_parcial_conserva_activo_y_aparece_en_historial(self):
        resguardo, detalle = self.crear_resguardo(
            DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
            cantidad="2.00",
        )
        registrar_cierre_resguardo(
            resguardo=resguardo,
            recibido_por=self.usuario_rh,
            movimientos=[
                {
                    "detalle_id": detalle.pk,
                    "cantidad": "1.00",
                    "resultado": DetalleCierreResguardoTrabajador.Resultado.FIN_VIDA_USO,
                }
            ],
        )
        resguardo.refresh_from_db()
        self.assertEqual(
            resguardo.estado,
            ResguardoTrabajador.EstadoResguardo.ACTIVO,
        )
        respuesta = self.client.get(
            reverse("recursos_humanos:resguardo_detail", args=[resguardo.pk])
        )
        self.assertContains(respuesta, "Historial de devoluciones y cierres")
        self.assertContains(respuesta, "1.00")

    def test_devolucion_fisica_exige_evidencia_general(self):
        resguardo, detalle = self.crear_resguardo(
            DetalleResguardoTrabajador.TipoControl.RETORNABLE
        )
        with self.assertRaisesMessage(ValidationError, "evidencia general"):
            registrar_cierre_resguardo(
                resguardo=resguardo,
                recibido_por=self.usuario_rh,
                movimientos=[
                    {
                        "detalle_id": detalle.pk,
                        "cantidad": "1.00",
                        "resultado": DetalleCierreResguardoTrabajador.Resultado.DEVUELTO,
                    }
                ],
            )
        self.assertFalse(CierreResguardoTrabajador.objects.exists())

    def test_cierre_ignora_fila_adicional_sin_articulo(self):
        resguardo, detalle = self.crear_resguardo(
            DetalleResguardoTrabajador.TipoControl.RETORNABLE
        )
        respuesta_get = self.client.get(
            reverse(
                "recursos_humanos:resguardo_registrar_cierre",
                args=[resguardo.pk],
            )
        )
        self.assertEqual(respuesta_get.status_code, 200)
        self.assertEqual(
            len(respuesta_get.context["formset"].forms),
            1,
        )

        respuesta = self.client.post(
            reverse(
                "recursos_humanos:resguardo_registrar_cierre",
                args=[resguardo.pk],
            ),
            {
                "cierre-fecha_cierre": timezone.localdate().isoformat(),
                "cierre-observaciones": "",
                "cierre-evidencia_general": SimpleUploadedFile(
                    "recepcion.jpg",
                    b"evidencia de recepcion",
                    content_type="image/jpeg",
                ),
                "movimientos-TOTAL_FORMS": "2",
                "movimientos-INITIAL_FORMS": "0",
                "movimientos-MIN_NUM_FORMS": "1",
                "movimientos-MAX_NUM_FORMS": "1000",
                "movimientos-0-detalle": str(detalle.pk),
                "movimientos-0-cantidad": "1.00",
                "movimientos-0-resultado": (
                    DetalleCierreResguardoTrabajador.Resultado.DEVUELTO
                ),
                "movimientos-0-causa": (
                    DetalleCierreResguardoTrabajador.Causa.DEVOLUCION_NORMAL
                ),
                "movimientos-0-recibido_fisicamente": "on",
                "movimientos-0-responsabilidad": (
                    DetalleCierreResguardoTrabajador.Responsabilidad.NO_APLICA
                ),
                "movimientos-0-observaciones": "",
                # Fila agregada pero nunca utilizada: el navegador conserva
                # los valores predeterminados de sus selectores.
                "movimientos-1-detalle": "",
                "movimientos-1-cantidad": "",
                "movimientos-1-resultado": (
                    DetalleCierreResguardoTrabajador.Resultado.DEVUELTO
                ),
                "movimientos-1-causa": (
                    DetalleCierreResguardoTrabajador.Causa.POR_DETERMINAR
                ),
                "movimientos-1-responsabilidad": (
                    DetalleCierreResguardoTrabajador.Responsabilidad.POR_DETERMINAR
                ),
                "movimientos-1-observaciones": "",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        resguardo.refresh_from_db()
        self.assertEqual(
            resguardo.estado,
            ResguardoTrabajador.EstadoResguardo.CERRADO,
        )
        self.assertEqual(
            DetalleCierreResguardoTrabajador.objects.filter(
                detalle_resguardo=detalle,
            ).count(),
            1,
        )

    def test_cerrado_no_bloquea_baja(self):
        resguardo, _ = self.crear_resguardo(
            DetalleResguardoTrabajador.TipoControl.RETORNABLE
        )
        resguardo.estado = ResguardoTrabajador.EstadoResguardo.CERRADO
        resguardo.save(update_fields=["estado"])
        self.assertFalse(
            obtener_resguardos_pendientes_devolucion(self.trabajador).exists()
        )


class ResguardoColectivoModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(
            nombre_comercial="GDS PRUEBA",
            razon_social="GDS PRUEBA, S.A. DE C.V.",
        )
        cls.area = Area.objects.create(nombre="Ventas colectivo")
        cls.otra_area = Area.objects.create(nombre="Operaciones colectivo")
        puesto = Puesto.objects.create(nombre="Puesto colectivo")
        cls.trabajador = Trabajador.objects.create(
            nombre="ANA",
            apellido_paterno="COLECTIVO",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPCOLECTIVO0001X",
            rfc="RFCCOLECTIVO1",
            empresa=cls.empresa,
            area=cls.area,
            puesto=puesto,
            salario_real_diario="500.00",
        )
        cls.otro_trabajador = Trabajador.objects.create(
            nombre="LUIS",
            apellido_paterno="OTRAAREA",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPOTRAAREA00001X",
            rfc="RFCOTRAAREA01",
            empresa=cls.empresa,
            area=cls.otra_area,
            puesto=puesto,
            salario_real_diario="500.00",
        )

    def crear_resguardo_area(self):
        return ResguardoColectivo.objects.create(
            empresa=self.empresa,
            tipo_grupo=ResguardoColectivo.TipoGrupo.AREA,
            area=self.area,
            fecha_entrega=timezone.localdate(),
        )

    def test_catalogo_incluye_plantilla_de_resguardo_colectivo(self):
        self.assertIn(
            ("RESGUARDO_COLECTIVO_COMPARTIDO", "Resguardo colectivo de uso compartido"),
            PlantillaDocumento.TipoDocumento.choices,
        )
        self.assertIn(
            (
                "RESGUARDO_COLECTIVO_INDIVIDUAL",
                "Resguardo colectivo de asignación individual",
            ),
            PlantillaDocumento.TipoDocumento.choices,
        )

    def test_participante_trabajador_conserva_snapshot(self):
        resguardo = self.crear_resguardo_area()
        participante = ParticipanteResguardoColectivo.objects.create(
            resguardo=resguardo,
            trabajador=self.trabajador,
        )
        nombre_original = participante.nombre_snapshot
        self.trabajador.nombre = "NOMBRE CAMBIADO"
        self.trabajador.save()
        participante.observaciones = "Actualización posterior"
        participante.save()
        participante.refresh_from_db()
        self.assertEqual(participante.nombre_snapshot, nombre_original)
        self.assertEqual(participante.area_snapshot, self.area.nombre)

    def test_personal_externo_no_requiere_trabajador(self):
        resguardo = ResguardoColectivo.objects.create(
            empresa=self.empresa,
            tipo_grupo=ResguardoColectivo.TipoGrupo.PERSONAL_EXTERNO,
            nombre_grupo="PERSONAL EXTERNO",
            fecha_entrega=timezone.localdate(),
        )
        participante = ParticipanteResguardoColectivo.objects.create(
            resguardo=resguardo,
            nombre_externo="PERSONA EXTERNA",
            empresa_externa="PROVEEDOR",
        )
        self.assertEqual(participante.nombre_snapshot, "PERSONA EXTERNA")

    def test_area_rechaza_trabajador_de_otra_area(self):
        resguardo = self.crear_resguardo_area()
        with self.assertRaises(ValidationError):
            ParticipanteResguardoColectivo.objects.create(
                resguardo=resguardo,
                trabajador=self.otro_trabajador,
            )

    def test_uso_compartido_no_admite_asignacion_individual(self):
        resguardo = self.crear_resguardo_area()
        participante = ParticipanteResguardoColectivo.objects.create(
            resguardo=resguardo,
            trabajador=self.trabajador,
        )
        detalle = DetalleResguardoColectivo.objects.create(
            resguardo=resguardo,
            tipo_articulo=DetalleResguardoTrabajador.TipoArticulo.EQUIPO_TRABAJO,
            tipo_control=DetalleResguardoTrabajador.TipoControl.RETORNABLE,
            modalidad_uso=DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
            nombre_articulo="IMPRESORA",
            cantidad=1,
        )
        with self.assertRaises(ValidationError):
            AsignacionDetalleResguardoColectivo.objects.create(
                detalle=detalle,
                participante=participante,
                cantidad=1,
            )

    def test_asignaciones_no_superan_cantidad_del_articulo(self):
        resguardo = self.crear_resguardo_area()
        resguardo.modalidad_uso = ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
        resguardo.save(update_fields=["modalidad_uso"])
        participante = ParticipanteResguardoColectivo.objects.create(
            resguardo=resguardo,
            trabajador=self.trabajador,
        )
        detalle = DetalleResguardoColectivo.objects.create(
            resguardo=resguardo,
            tipo_articulo=DetalleResguardoTrabajador.TipoArticulo.OTRO,
            tipo_control=DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
            modalidad_uso=(
                DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
            ),
            nombre_articulo="PAÑO DE MICROFIBRA",
            cantidad=1,
        )
        AsignacionDetalleResguardoColectivo.objects.create(
            detalle=detalle,
            participante=participante,
            identificador="PAÑO 1",
            cantidad=1,
        )
        with self.assertRaisesMessage(ValidationError, "supera la cantidad"):
            AsignacionDetalleResguardoColectivo.objects.create(
                detalle=detalle,
                participante=participante,
                identificador="PAÑO 2",
                cantidad=1,
            )


class ValidacionArchivoExpedienteTests(SimpleTestCase):
    def test_rechaza_extension_no_permitida(self):
        archivo = SimpleUploadedFile("archivo.exe", b"contenido")
        with self.assertRaisesMessage(ValidationError, "Formato no permitido"):
            validar_archivo_expediente(archivo)

    def test_acepta_pdf_con_contenido(self):
        archivo = SimpleUploadedFile("documento.pdf", b"%PDF-1.4 prueba")
        self.assertIs(validar_archivo_expediente(archivo), archivo)

    def test_rechaza_archivo_renombrado_como_pdf(self):
        archivo = SimpleUploadedFile("documento.pdf", b"MZ ejecutable simulado")
        with self.assertRaisesMessage(ValidationError, "no corresponde"):
            validar_archivo_expediente(archivo)

    def test_rechaza_docx_corrupto(self):
        archivo = SimpleUploadedFile("documento.docx", b"no es un archivo zip")
        with self.assertRaisesMessage(ValidationError, "no corresponde"):
            validar_archivo_expediente(archivo)

    def test_acepta_docx_con_estructura_word(self):
        contenido = BytesIO()
        with zipfile.ZipFile(contenido, "w") as documento:
            documento.writestr("[Content_Types].xml", "<Types/>")
            documento.writestr("word/document.xml", "<document/>")
        archivo = SimpleUploadedFile("documento.docx", contenido.getvalue())
        self.assertIs(validar_archivo_expediente(archivo), archivo)

    def test_rechaza_archivo_vacio(self):
        archivo = SimpleUploadedFile("documento.pdf", b"")
        with self.assertRaisesMessage(ValidationError, "vacío"):
            validar_archivo_expediente(archivo)

    def test_rechaza_archivo_mayor_a_quince_mb(self):
        archivo = SimpleUploadedFile(
            "documento.pdf",
            b"%PDF-" + (b"x" * (15 * 1024 * 1024)),
        )
        with self.assertRaisesMessage(ValidationError, "15 MB"):
            validar_archivo_expediente(archivo)


class ExpedienteYListadoTrabajadorTests(TestCase):
    def test_resguardo_excluye_bajas_y_rechaza_post_manipulado(self):
        from apps.recursos_humanos.forms import ResguardoTrabajadorForm

        self.assertIn(self.trabajador, ResguardoTrabajadorForm().fields["trabajador"].queryset)
        for estado, activo in ((Trabajador.EstadoLaboral.BAJA, True),
                               (Trabajador.EstadoLaboral.FINIQUITADO, True),
                               (Trabajador.EstadoLaboral.ACTIVO, False)):
            self.trabajador.estado_laboral = estado
            self.trabajador.activo = activo
            self.trabajador.save()
            form = ResguardoTrabajadorForm(data={
                "trabajador": self.trabajador.pk,
                "fecha_entrega": timezone.localdate().isoformat(),
            })
            self.assertNotIn(self.trabajador, form.fields["trabajador"].queryset)
            self.assertFalse(form.is_valid())
            self.assertIn("trabajador", form.errors)

    def test_resguardo_individual_guarda_un_pano_y_muestra_control(self):
        url = reverse("recursos_humanos:resguardo_create")
        pagina = self.client.get(url)
        self.assertEqual(len(pagina.context["formset"].forms), 1)
        self.assertContains(pagina, 'name="detalles-0-tipo_control"')
        datos = {
            "trabajador": self.trabajador.pk, "responsable_entrega": "RH",
            "fecha_entrega": timezone.localdate().isoformat(),
            "detalles-TOTAL_FORMS": "1", "detalles-INITIAL_FORMS": "0",
            "detalles-0-tipo_articulo": "Limpieza",
            "detalles-0-tipo_control": "DESGASTE_USO",
            "detalles-0-nombre_articulo": "Paño de microfibra",
            "detalles-0-cantidad": "1",
        }
        respuesta = self.client.post(url, datos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, "/recursos-humanos/resguardos/?embed=1")
        resguardo = self.trabajador.resguardos.get()
        self.assertEqual(resguardo.detalles.count(), 1)
        self.assertEqual(resguardo.detalles.get().tipo_articulo, "Limpieza")
        datos.pop("detalles-0-tipo_control")
        respuesta = self.client.post(url, datos)
        self.assertContains(respuesta, "No se guardó el resguardo")
        self.assertEqual(self.trabajador.resguardos.count(), 1)

    @classmethod
    def setUpTestData(cls):
        cls.superusuario = get_user_model().objects.create_superuser(
            username="admin-expedientes",
            password="prueba",
            email="admin@example.com",
        )
        cls.area = Area.objects.create(nombre="Área expedientes")
        cls.puesto = Puesto.objects.create(nombre="Puesto expedientes")
        cls.trabajador = Trabajador.objects.create(
            nombre="ANA",
            apellido_paterno="ARCHIVO",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPARCHIVO000001A",
            rfc="RFCARCHIVO01",
            area=cls.area,
            puesto=cls.puesto,
            salario_real_diario="500.00",
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
        )

    def setUp(self):
        self.client.force_login(self.superusuario)

    def test_detalle_trabajador_habilita_resguardo_y_expediente_con_origen(self):
        respuesta = self.client.get(reverse(
            "recursos_humanos:trabajador_detail",
            args=[self.trabajador.pk],
        ))
        parametros = (
            f"?embed=1&amp;origen=trabajador_detail&amp;trabajador_id={self.trabajador.pk}"
        )
        self.assertContains(
            respuesta,
            reverse(
                "recursos_humanos:resguardo_create_trabajador",
                args=[self.trabajador.pk],
            ) + parametros,
            html=False,
        )
        self.assertContains(
            respuesta,
            reverse(
                "recursos_humanos:expediente_detail",
                args=[self.trabajador.pk],
            ) + parametros,
            html=False,
        )

    def test_resguardo_desde_trabajador_precarga_y_regresa_al_detalle(self):
        ruta = reverse(
            "recursos_humanos:resguardo_create_trabajador",
            args=[self.trabajador.pk],
        )
        url = (
            f"{ruta}?embed=1&origen=trabajador_detail&trabajador_id={self.trabajador.pk}"
        )
        pagina = self.client.get(url)
        campo = pagina.context["form"].fields["trabajador"]
        self.assertEqual(campo.initial, self.trabajador)
        self.assertTrue(campo.disabled)
        self.assertContains(
            pagina,
            f'{reverse("recursos_humanos:trabajador_detail", args=[self.trabajador.pk])}?embed=1',
        )

        respuesta = self.client.post(url, {
            "responsable_entrega": "RH",
            "fecha_entrega": timezone.localdate().isoformat(),
            "detalles-TOTAL_FORMS": "1",
            "detalles-INITIAL_FORMS": "0",
            "detalles-MIN_NUM_FORMS": "1",
            "detalles-MAX_NUM_FORMS": "1000",
            "detalles-0-tipo_articulo": "Limpieza",
            "detalles-0-tipo_control": "DESGASTE_USO",
            "detalles-0-nombre_articulo": "Paño",
            "detalles-0-cantidad": "1",
        })
        self.assertRedirects(
            respuesta,
            f'{reverse("recursos_humanos:trabajador_detail", args=[self.trabajador.pk])}?embed=1',
            fetch_redirect_response=False,
        )
        self.assertEqual(self.trabajador.resguardos.count(), 1)

    def test_expediente_con_origen_regresa_al_detalle_y_normal_a_lista(self):
        ruta = reverse(
            "recursos_humanos:expediente_detail",
            args=[self.trabajador.pk],
        )
        contextual = self.client.get(
            ruta,
            {
                "embed": "1",
                "origen": "trabajador_detail",
                "trabajador_id": self.trabajador.pk,
            },
        )
        self.assertContains(
            contextual,
            f'{reverse("recursos_humanos:trabajador_detail", args=[self.trabajador.pk])}?embed=1',
        )
        normal = self.client.get(ruta, {"embed": "1"})
        self.assertContains(
            normal,
            f'{reverse("recursos_humanos:expedientes")}?embed=1',
        )

    def test_resguardo_sin_origen_conserva_regreso_al_expediente(self):
        respuesta = self.client.get(reverse(
            "recursos_humanos:resguardo_create_trabajador",
            args=[self.trabajador.pk],
        ))
        self.assertContains(
            respuesta,
            f'{reverse("recursos_humanos:expediente_detail", args=[self.trabajador.pk])}?embed=1',
        )

    def test_reemplazo_de_documento_deja_una_sola_version_activa(self):
        anterior = DocumentoTrabajador.objects.create(
            trabajador=self.trabajador,
            tipo_documento=DocumentoTrabajador.TipoDocumento.INE,
            nombre="INE anterior",
            archivo="recursos_humanos/expedientes/documentos/ine-anterior.pdf",
        )
        nuevo = DocumentoTrabajador(
            tipo_documento=DocumentoTrabajador.TipoDocumento.INE,
            nombre="INE nueva",
            archivo="recursos_humanos/expedientes/documentos/ine-nueva.pdf",
        )
        guardar_documento_trabajador(documento=nuevo, trabajador=self.trabajador)
        anterior.refresh_from_db()
        self.assertFalse(anterior.activo)
        self.assertEqual(
            self.trabajador.documentos.filter(
                tipo_documento=DocumentoTrabajador.TipoDocumento.INE,
                activo=True,
            ).count(),
            1,
        )

    def test_exportacion_excel_contiene_lista_filtrada(self):
        respuesta = self.client.get(
            reverse("recursos_humanos:trabajadores_exportar"),
            {"q": "ANA"},
        )
        self.assertEqual(respuesta.status_code, 200)
        libro = load_workbook(BytesIO(respuesta.content))
        self.assertEqual(libro["Trabajadores activos"]["B2"].value, "ANA ARCHIVO")
        self.assertEqual(libro.sheetnames, ["Trabajadores activos", "Bajas"])
        self.assertNotIn("FECHA DE BAJA", [c.value for c in libro.worksheets[0][1]])

    def test_exportacion_separa_bajas_en_mismo_libro(self):
        self.trabajador.activo = False
        self.trabajador.estado_laboral = Trabajador.EstadoLaboral.BAJA
        self.trabajador.save()
        respuesta = self.client.get(reverse("recursos_humanos:trabajadores_exportar"))
        libro = load_workbook(BytesIO(respuesta.content))
        self.assertEqual(libro["Trabajadores activos"].max_row, 1)
        self.assertEqual(libro["Bajas"]["B2"].value, "ANA ARCHIVO")

    def test_descarga_selectiva_valida_y_solo_incluye_elegido(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            for tipo in (DocumentoTrabajador.TipoDocumento.CURP, DocumentoTrabajador.TipoDocumento.INE):
                DocumentoTrabajador.objects.create(
                    trabajador=self.trabajador, tipo_documento=tipo, nombre=tipo,
                    archivo=SimpleUploadedFile(f"{tipo}.pdf", tipo.encode()),
                )
            url = reverse("recursos_humanos:expediente_documentos_zip", args=[self.trabajador.pk])
            pagina = self.client.get(url)
            self.assertEqual(pagina.status_code, 200)
            self.assertEqual(pagina["Content-Type"].split(";")[0], "text/html")
            opciones = pagina.context["opciones"]
            self.assertEqual(len(opciones), 2)
            detalle = self.client.get(reverse("recursos_humanos:expediente_detail", args=[self.trabajador.pk]))
            self.assertContains(detalle, 'id="descargaDocumentosModal"')
            self.assertEqual(len(detalle.context["opciones_descarga"]), 2)
            error_modal = self.client.post(url, {}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
            self.assertEqual(error_modal.status_code, 400)
            self.assertIn("error", error_modal.json())
            for datos in ({}, {"documentos": ["ajeno"]}):
                self.assertEqual(self.client.post(url, datos).status_code, 400)
            respuesta = self.client.post(url, {"documentos": [opciones[0]["clave"]]})
            self.assertEqual(respuesta["Cache-Control"], "private, no-store")
            self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")
            self.assertEqual(respuesta["Content-Type"], "application/zip")
            with zipfile.ZipFile(BytesIO(b"".join(respuesta.streaming_content))) as archivo:
                documentos = [n for n in archivo.namelist() if n.endswith(".pdf")]
                self.assertEqual(len(documentos), 1)
            respuesta = self.client.post(url, {"alcance": "todos"})
            with zipfile.ZipFile(BytesIO(b"".join(respuesta.streaming_content))) as archivo:
                self.assertEqual(len([n for n in archivo.namelist() if n.endswith(".pdf")]), 2)

    def test_descarga_selectiva_incluye_varios_documentos_elegidos(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            for numero, tipo in enumerate((
                DocumentoTrabajador.TipoDocumento.CURP,
                DocumentoTrabajador.TipoDocumento.INE,
                DocumentoTrabajador.TipoDocumento.RFC,
            )):
                DocumentoTrabajador.objects.create(
                    trabajador=self.trabajador,
                    tipo_documento=tipo,
                    nombre=f"Documento {numero}",
                    archivo=SimpleUploadedFile(f"documento-{numero}.pdf", b"archivo"),
                )
            url = reverse("recursos_humanos:expediente_documentos_zip", args=[self.trabajador.pk])
            opciones = self.client.get(url, {"seleccionar": "1"}).context["opciones"]
            respuesta = self.client.post(url, {
                "documentos": [opciones[0]["clave"], opciones[2]["clave"]],
            })
            with zipfile.ZipFile(BytesIO(b"".join(respuesta.streaming_content))) as archivo:
                self.assertEqual(len([n for n in archivo.namelist() if n.endswith(".pdf")]), 2)

    def test_descarga_expediente_sin_documentos_no_genera_zip(self):
        url = reverse("recursos_humanos:expediente_documentos_zip", args=[self.trabajador.pk])
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(
            respuesta, "recursos_humanos/expedientes/descargar.html"
        )
        self.assertEqual(respuesta.context["opciones"], [])

    def test_descarga_exige_permiso_editar_rrhh(self):
        usuario = get_user_model().objects.create_user(
            username="sin-permiso-descarga",
            password="prueba",
        )
        PerfilUsuarioSistema.objects.create(usuario=usuario, activo=True)
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse(
            "recursos_humanos:expediente_documentos_zip",
            args=[self.trabajador.pk],
        ))
        self.assertEqual(respuesta.status_code, 403)

    def test_exportacion_zip_exige_csrf(self):
        cliente_csrf = Client(enforce_csrf_checks=True)
        cliente_csrf.force_login(self.superusuario)

        respuesta = cliente_csrf.post(
            reverse(
                "recursos_humanos:expediente_documentos_zip",
                args=[self.trabajador.pk],
            ),
            {"alcance": "todos"},
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_descarga_selectiva_funciona_en_expediente_historico(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            self.trabajador.activo = False
            self.trabajador.estado_laboral = Trabajador.EstadoLaboral.BAJA
            self.trabajador.save(update_fields=["activo", "estado_laboral"])
            BajaTrabajador.objects.create(
                trabajador=self.trabajador,
                tipo_baja=BajaTrabajador.TipoBaja.TERMINO_CONTRATO,
                fecha_baja=timezone.localdate(),
                motivo="Cierre.",
                documento_baja=SimpleUploadedFile("baja-selectiva.pdf", b"baja"),
            )
            url = reverse("recursos_humanos:expediente_documentos_zip", args=[self.trabajador.pk])
            opcion = self.client.get(url, {"seleccionar": "1"}).context["opciones"][0]
            respuesta = self.client.post(url, {"documentos": [opcion["clave"]]})
            with zipfile.ZipFile(BytesIO(b"".join(respuesta.streaming_content))) as archivo:
                nombres = archivo.namelist()
            self.assertTrue(any(n.startswith("03_renuncias_y_bajas/") for n in nombres))

    def test_formulario_y_listados_renderizan(self):
        respuestas = [
            self.client.get(reverse("recursos_humanos:trabajador_create")),
            self.client.get(reverse("recursos_humanos:trabajadores")),
            self.client.get(reverse("recursos_humanos:trabajadores_bajas")),
            self.client.get(
                reverse("recursos_humanos:trabajador_detail", args=[self.trabajador.pk])
            ),
            self.client.get(
                reverse("recursos_humanos:expediente_detail", args=[self.trabajador.pk])
            ),
        ]
        self.assertTrue(all(respuesta.status_code == 200 for respuesta in respuestas))

    def test_descarga_zip_incluye_indice_y_documento(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                DocumentoTrabajador.objects.create(
                    trabajador=self.trabajador,
                    tipo_documento=DocumentoTrabajador.TipoDocumento.CURP,
                    nombre="CURP vigente",
                    archivo=SimpleUploadedFile("curp.pdf", b"contenido curp"),
                )
                respuesta = self.client.post(
                    reverse(
                        "recursos_humanos:expediente_documentos_zip",
                        args=[self.trabajador.pk],
                    ),
                    {"alcance": "todos"},
                )
                contenido = b"".join(respuesta.streaming_content)
                with zipfile.ZipFile(BytesIO(contenido)) as archivo_zip:
                    nombres = archivo_zip.namelist()
                self.assertIn("INDICE_DOCUMENTOS.txt", nombres)
                self.assertTrue(any(nombre.endswith(".pdf") for nombre in nombres))

    def test_zip_historico_incluye_documento_de_baja(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                BajaTrabajador.objects.create(
                    trabajador=self.trabajador,
                    tipo_baja=BajaTrabajador.TipoBaja.TERMINO_CONTRATO,
                    fecha_baja=timezone.localdate(),
                    motivo="Cierre de prueba.",
                    documento_baja=SimpleUploadedFile("baja.pdf", b"%PDF-1.4 baja"),
                )
                respuesta = self.client.post(
                    reverse(
                        "recursos_humanos:expediente_documentos_zip",
                        args=[self.trabajador.pk],
                    ),
                    {"alcance": "todos"},
                )
                contenido = b"".join(respuesta.streaming_content)
                with zipfile.ZipFile(BytesIO(contenido)) as archivo_zip:
                    nombres = archivo_zip.namelist()
                self.assertTrue(
                    any(
                        nombre.startswith("03_renuncias_y_bajas/")
                        and nombre.endswith(".pdf")
                        for nombre in nombres
                    )
                )

    def test_expediente_de_baja_es_historico_y_bloquea_nuevas_cargas(self):
        self.trabajador.activo = False
        self.trabajador.estado_laboral = Trabajador.EstadoLaboral.BAJA
        self.trabajador.save(update_fields=["activo", "estado_laboral"])

        detalle = self.client.get(
            reverse(
                "recursos_humanos:expediente_detail",
                args=[self.trabajador.pk],
            )
        )
        self.assertContains(detalle, "Expediente histórico de solo consulta")
        self.assertNotContains(detalle, "Administrar documentos")
        respuesta = self.client.post(
            reverse(
                "recursos_humanos:expediente_documento_tipo_upload",
                args=[self.trabajador.pk, DocumentoTrabajador.TipoDocumento.CURP],
            ),
            {"archivo": SimpleUploadedFile("curp.pdf", b"%PDF-1.4 prueba")},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(
            DocumentoTrabajador.objects.filter(trabajador=self.trabajador).exists()
        )


class HojasFirmasMemorandumTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(
            nombre_comercial="EMPRESA MEMORÁNDUM",
            razon_social="EMPRESA MEMORÁNDUM, S.A. DE C.V.",
        )
        cls.area = Area.objects.create(nombre="Área firmas")
        cls.otra_area = Area.objects.create(nombre="Otra área firmas")
        cls.puesto = Puesto.objects.create(nombre="Puesto firmas")
        cls.destinatario = Trabajador.objects.create(
            nombre="ANA",
            apellido_paterno="FIRMA",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPFIRMA00000001X",
            rfc="RFCFIRMA0001",
            empresa=cls.empresa,
            area=cls.area,
            puesto=cls.puesto,
            salario_real_diario="500.00",
        )
        cls.fuera_area = Trabajador.objects.create(
            nombre="LUIS",
            apellido_paterno="OTRAAREA",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPOTRAAREA00001X",
            rfc="RFCOTRAREA01",
            empresa=cls.empresa,
            area=cls.otra_area,
            puesto=cls.puesto,
            salario_real_diario="500.00",
        )

    def setUp(self):
        self.media_root = tempfile.TemporaryDirectory()
        self.media_override = override_settings(MEDIA_ROOT=self.media_root.name)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
        self.addCleanup(self.media_root.cleanup)

        plantilla_doc = Document()
        plantilla_doc.sections[0].header.paragraphs[0].text = "MEMBRETE EMPRESA"
        plantilla_doc.sections[0].footer.paragraphs[0].text = "PIE CORPORATIVO"
        plantilla_doc.add_paragraph("{{lugar_fecha}}")
        plantilla_doc.add_paragraph("{{dirigido_a}}")
        plantilla_doc.add_paragraph("PRESENTE")
        plantilla_doc.add_paragraph("{{contenido}}")
        contenido = BytesIO()
        plantilla_doc.save(contenido)
        self.plantilla = PlantillaDocumento.objects.create(
            empresa=self.empresa,
            nombre="Plantilla memorándum firmas",
            tipo_documento=PlantillaDocumento.TipoDocumento.MEMORANDUM,
            archivo=SimpleUploadedFile("memorandum.docx", contenido.getvalue()),
            es_predeterminada=True,
        )

    def test_crear_dia_no_laborable_desde_memorandum_precarga_y_vincula(self):
        User = get_user_model()

        usuario = User.objects.create_superuser(
            username="admin_memorandum_test",
            password="Temporal123*",
            email="admin@test.local",
        )

        self.client.force_login(usuario)

        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 14),
            fecha_relacionada=date(2026, 9, 16),
            fecha_fin_periodo=date(2026, 9, 17),
            asunto="Suspensión de actividades",
            contenido="Contenido de prueba.",
        )

        url = reverse("recursos_humanos:dia_no_laborable_create")

        respuesta_get = self.client.get(
            url,
            {
                "memorandum": memorandum.pk,
                "embed": "1",
            },
        )

        self.assertEqual(
            respuesta_get.status_code,
            200,
        )

        form = respuesta_get.context["form"]

        self.assertEqual(
            form.initial["nombre"],
            memorandum.asunto,
        )

        self.assertEqual(
            form.initial["tipo"],
            "MEMORANDUM_INTERNO",
        )

        self.assertEqual(
            form.initial["fecha_inicio"],
            memorandum.fecha_relacionada,
        )

        self.assertEqual(
            form.initial["fecha_fin"],
            memorandum.fecha_fin_periodo,
        )

        self.assertEqual(
            form.initial["empresa"],
            memorandum.empresa_id,
        )

        self.assertEqual(
            form.initial["referencia"],
            memorandum.folio,
        )

        respuesta_post = self.client.post(
            url,
            {
                "memorandum_id": memorandum.pk,
                "nombre": memorandum.asunto,
                "tipo": "MEMORANDUM_INTERNO",
                "fecha_inicio": "2026-09-16",
                "fecha_fin": "2026-09-17",
                "empresa": memorandum.empresa_id,
                "referencia": memorandum.folio,
                "observaciones": "",
                "activo": "on",
            },
        )

        self.assertEqual(
            respuesta_post.status_code,
            302,
        )

        memorandum.refresh_from_db()

        self.assertIsNotNone(memorandum.dia_no_laborable_id)

        dia = memorandum.dia_no_laborable

        self.assertEqual(
            dia.nombre,
            memorandum.asunto,
        )

        self.assertEqual(
            dia.tipo,
            "MEMORANDUM_INTERNO",
        )

        self.assertEqual(
            dia.empresa_id,
            memorandum.empresa_id,
        )

        self.assertEqual(
            dia.fecha_inicio,
            date(2026, 9, 16),
        )

        self.assertEqual(
            dia.fecha_fin,
            date(2026, 9, 17),
        )

        self.assertEqual(
            dia.referencia,
            memorandum.folio,
        )

    def test_memorandum_no_permite_crear_segundo_dia_no_laborable(self):
        User = get_user_model()

        usuario = User.objects.create_superuser(
            username="admin_memorandum_duplicado",
            password="Temporal123*",
            email="admin2@test.local",
        )

        self.client.force_login(usuario)

        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 14),
            fecha_relacionada=date(2026, 9, 16),
            fecha_fin_periodo=date(2026, 9, 17),
            asunto="Suspensión de actividades",
            contenido="Contenido.",
        )

        dia_existente = DiaNoLaborable.objects.create(
            nombre=memorandum.asunto,
            tipo="MEMORANDUM_INTERNO",
            fecha_inicio=memorandum.fecha_relacionada,
            fecha_fin=memorandum.fecha_fin_periodo,
            empresa=memorandum.empresa,
            referencia=memorandum.folio,
        )

        memorandum.dia_no_laborable = dia_existente
        memorandum.save(
            update_fields=[
                "dia_no_laborable",
                "actualizado_en",
            ]
        )

        url = reverse("recursos_humanos:dia_no_laborable_create")

        respuesta = self.client.get(
            url,
            {
                "memorandum": memorandum.pk,
                "embed": "1",
            },
        )

        self.assertEqual(
            respuesta.status_code,
            302,
        )

        self.assertEqual(
            DiaNoLaborable.objects.filter(memorandum=memorandum).count(),
            1,
        )

        self.assertEqual(
            memorandum.dia_no_laborable_id,
            dia_existente.pk,
        )

    def test_area_incluye_solo_trabajadores_activos_de_su_alcance(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            area=self.area,
            tipo_destinatario=Memorandum.DestinatarioTipo.AREA,
            fecha_emision=date(2026, 9, 14),
            asunto="Aviso de prueba",
            contenido="Contenido de prueba.",
        )
        destinatarios = list(obtener_destinatarios_memorandum(memorandum))
        self.assertEqual(destinatarios, [self.destinatario])

    def test_documento_anexa_tabla_y_conserva_membrete(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 14),
            asunto="Aviso general",
            contenido="Contenido de prueba.",
        )
        generar_memorandum_docx(memorandum)
        documento = Document(memorandum.documento_generado.path)
        self.assertEqual(
            documento.sections[0].header.paragraphs[0].text, "MEMBRETE EMPRESA"
        )
        self.assertEqual(
            documento.sections[0].footer.paragraphs[0].text, "PIE CORPORATIVO"
        )
        self.assertEqual(len(documento.tables), 1)
        texto_tabla = "\n".join(
            celda.text for fila in documento.tables[0].rows for celda in fila.cells
        )
        self.assertIn("CONSTANCIA DE NOTIFICACIÓN", texto_tabla)
        self.assertIn("ANA FIRMA", texto_tabla)
        self.assertIn("LUIS OTRAAREA", texto_tabla)
        self.assertIn("MEM-2026-", texto_tabla)
        texto_documento = "\n".join(parrafo.text for parrafo in documento.paragraphs)
        self.assertIn("ASUNTO: AVISO GENERAL", texto_documento)

    def test_folio_se_asigna_una_vez_y_permanece_inmutable(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 14),
            asunto="Folio formal",
            contenido="Contenido.",
        )
        folio_original = memorandum.folio
        self.assertEqual(folio_original, f"MEM-2026-{memorandum.pk:04d}")

        memorandum.fecha_emision = date(2027, 1, 10)
        memorandum.save()
        memorandum.refresh_from_db()
        self.assertEqual(memorandum.folio, folio_original)

    def test_memorandum_puede_vincular_dia_creado_posteriormente(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 14),
            fecha_relacionada=date(2026, 9, 16),
            fecha_fin_periodo=date(2026, 9, 17),
            asunto="Suspensión de actividades",
            contenido="Contenido.",
        )

        self.assertIsNotNone(memorandum.folio)

        dia = DiaNoLaborable.objects.create(
            nombre=memorandum.asunto,
            tipo="MEMORANDUM_INTERNO",
            fecha_inicio=memorandum.fecha_relacionada,
            fecha_fin=memorandum.fecha_fin_periodo,
            empresa=memorandum.empresa,
            referencia=memorandum.folio,
        )

        memorandum.dia_no_laborable = dia
        memorandum.save(
            update_fields=[
                "dia_no_laborable",
                "actualizado_en",
            ]
        )

        memorandum.refresh_from_db()
        dia.refresh_from_db()

        self.assertEqual(
            memorandum.dia_no_laborable_id,
            dia.pk,
        )

        self.assertEqual(
            dia.referencia,
            memorandum.folio,
        )

        self.assertEqual(
            dia.fecha_inicio,
            memorandum.fecha_relacionada,
        )

        self.assertEqual(
            dia.fecha_fin,
            memorandum.fecha_fin_periodo,
        )

    def test_memorandum_no_requiere_dia_no_laborable_previo(self):
        form = MemorandumForm(
            data={
                "empresa": self.empresa.pk,
                "tipo_destinatario": Memorandum.DestinatarioTipo.EMPRESA,
                "fecha_emision": "2026-09-14",
                "fecha_relacionada": "2026-09-16",
                "fecha_fin_periodo": "2026-09-17",
                "asunto": "Suspensión de actividades",
                "contenido": "Contenido.",
            }
        )

        self.assertTrue(
            form.is_valid(),
            form.errors,
        )

        self.assertNotIn(
            "dia_no_laborable",
            form.fields,
        )

        memorandum = form.save()

        self.assertIsNone(memorandum.dia_no_laborable_id)

        self.assertEqual(
            memorandum.fecha_relacionada,
            date(2026, 9, 16),
        )

        self.assertEqual(
            memorandum.fecha_fin_periodo,
            date(2026, 9, 17),
        )

        self.assertTrue(memorandum.folio)

    def test_documento_compone_periodo_y_texto_variable_sin_duplicarlo(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 14),
            fecha_relacionada=date(2026, 9, 25),
            fecha_fin_periodo=date(2026, 9, 25),
            asunto="Descanso",
            contenido="se otorgará como día de descanso",
        )
        variables = construir_variables_memorandum(memorandum)
        self.assertEqual(
            variables["{{contenido}}"],
            "el 25 de septiembre del 2026, se otorgará como día de descanso",
        )

    def test_trabajador_infiere_empresa_y_limpia_area(self):
        form = MemorandumForm(
            data={
                "tipo_destinatario": Memorandum.DestinatarioTipo.TRABAJADOR,
                "area": self.otra_area.pk,
                "trabajador": self.destinatario.pk,
                "fecha_emision": "2026-09-15",
                "asunto": "Aviso individual",
                "contenido": "debe presentarse en Dirección",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        memorandum = form.save()
        self.assertEqual(memorandum.empresa, self.destinatario.empresa)
        self.assertIsNone(memorandum.area)

    def test_memorandum_colectivo_guarda_destinatarios_seleccionados(self):
        form = MemorandumForm(
            data={
                "empresa": self.empresa.pk,
                "tipo_destinatario": Memorandum.DestinatarioTipo.TRABAJADORES,
                "destinatarios": [self.destinatario.pk, self.fuera_area.pk],
                "fecha_emision": "2026-09-15",
                "asunto": "Aviso colectivo",
                "contenido": "deben presentarse en Dirección",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)
        memorandum = form.save()
        self.assertCountEqual(
            memorandum.destinatarios.all(),
            [self.destinatario, self.fuera_area],
        )
        self.assertIsNone(memorandum.trabajador_id)
        self.assertIn("ANA FIRMA", memorandum.destinatario_texto)
        self.assertIn("LUIS OTRAAREA", memorandum.destinatario_texto)

    def test_memorandum_colectivo_rechaza_lista_vacia(self):
        form = MemorandumForm(
            data={
                "empresa": self.empresa.pk,
                "tipo_destinatario": Memorandum.DestinatarioTipo.TRABAJADORES,
                "fecha_emision": "2026-09-15",
                "asunto": "Aviso sin destinatarios",
                "contenido": "Contenido.",
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("destinatarios", form.errors)

    def test_memorandum_colectivo_no_duplica_destinatarios(self):
        form = MemorandumForm(
            data={
                "empresa": self.empresa.pk,
                "tipo_destinatario": Memorandum.DestinatarioTipo.TRABAJADORES,
                "destinatarios": [self.destinatario.pk, self.destinatario.pk],
                "fecha_emision": "2026-09-15",
                "asunto": "Aviso sin duplicados",
                "contenido": "Contenido.",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)
        memorandum = form.save()
        self.assertEqual(memorandum.destinatarios.count(), 1)

    def test_documento_colectivo_incluye_solo_destinatarios_explicitos(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.TRABAJADORES,
            fecha_emision=date(2026, 9, 15),
            asunto="Aviso seleccionado",
            contenido="Contenido colectivo.",
        )
        memorandum.destinatarios.add(self.destinatario)

        generar_memorandum_docx(memorandum)
        documento = Document(memorandum.documento_generado.path)
        texto = "\n".join(
            celda.text for tabla in documento.tables
            for fila in tabla.rows for celda in fila.cells
        )
        self.assertIn("ANA FIRMA", texto)
        self.assertNotIn("LUIS OTRAAREA", texto)

    def test_creacion_web_colectiva_y_consulta_desde_trabajador(self):
        usuario = get_user_model().objects.create_superuser(
            username="admin-memorandum-colectivo",
            password="prueba",
        )
        self.client.force_login(usuario)
        respuesta = self.client.post(
            reverse("recursos_humanos:memorandum_create"),
            {
                "empresa": self.empresa.pk,
                "tipo_destinatario": Memorandum.DestinatarioTipo.TRABAJADORES,
                "destinatarios": [self.destinatario.pk, self.fuera_area.pk],
                "fecha_emision": "2026-09-15",
                "asunto": "Aviso desde interfaz",
                "contenido": "Contenido colectivo.",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        memorandum = Memorandum.objects.get(asunto="Aviso desde interfaz")
        self.assertCountEqual(
            memorandum.destinatarios.all(),
            [self.destinatario, self.fuera_area],
        )
        detalle = self.client.get(
            reverse("recursos_humanos:trabajador_detail", args=[self.destinatario.pk])
        )
        self.assertContains(detalle, "Aviso desde interfaz")

    def test_buscador_incremental_filtra_y_respeta_permisos(self):
        usuario = get_user_model().objects.create_superuser(
            username="admin-buscador-memorandum",
            password="prueba",
        )
        url = reverse("recursos_humanos:memorandum_buscar_trabajadores")
        respuesta_anonima = self.client.get(url, {"q": "ANA"})
        self.assertEqual(respuesta_anonima.status_code, 302)

        self.client.force_login(usuario)
        respuesta = self.client.get(
            url,
            {"q": "ANA", "empresa": self.empresa.pk},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            [item["id"] for item in respuesta.json()["resultados"]],
            [self.destinatario.pk],
        )

    def test_rrhh_y_direccion_conservan_acceso_compartido(self):
        for clave, area, indice in (
            ("RRHH", RolSistema.AreaSistema.RRHH, 1),
            ("DIRECCION", RolSistema.AreaSistema.DIRECCION, 2),
        ):
            with self.subTest(modulo=clave):
                modulo = ModuloSistema.objects.create(
                    clave=clave,
                    nombre=clave,
                    orden=indice,
                )
                rol = RolSistema.objects.create(
                    nombre=f"{clave} memorándums",
                    area=area,
                    jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
                )
                usuario = get_user_model().objects.create_user(
                    username=f"{clave.lower()}-memorandums",
                    password="prueba",
                )
                PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
                PermisoRolModulo.objects.create(
                    rol=rol,
                    modulo=modulo,
                    puede_ver=True,
                    puede_crear=True,
                )
                self.client.force_login(usuario)

                respuesta = self.client.get(
                    reverse("recursos_humanos:memorandum_create")
                )

                self.assertEqual(respuesta.status_code, 200)

    def test_memorandum_individual_historico_permanece_sin_conversion(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            trabajador=self.destinatario,
            tipo_destinatario=Memorandum.DestinatarioTipo.TRABAJADOR,
            fecha_emision=date(2026, 9, 15),
            asunto="Aviso histórico individual",
            contenido="Contenido.",
        )

        self.assertEqual(memorandum.trabajador, self.destinatario)
        self.assertFalse(memorandum.destinatarios.exists())
        self.assertEqual(
            list(obtener_destinatarios_memorandum(memorandum)),
            [self.destinatario],
        )

    def test_cuerpo_no_repite_destinatario(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 15),
            asunto="Aviso",
            contenido="se suspenderán las actividades",
        )
        documento = Document()
        documento.add_paragraph("{{dirigido_a}}")
        documento.add_paragraph(
            "A través de la presente, le informa a {{dirigido_a}} "
            "que labora en esta Empresa que {{contenido}}."
        )
        reemplazar_variables_documento(
            documento, construir_variables_memorandum(memorandum)
        )
        texto = "\n".join(parrafo.text for parrafo in documento.paragraphs)
        self.assertEqual(texto.count(memorandum.destinatario_texto), 1)
        self.assertIn("le informa que se suspenderán las actividades", texto)

    def test_plantilla_con_periodo_no_duplica_fecha_en_contenido(self):
        memorandum = Memorandum.objects.create(
            empresa=self.empresa,
            tipo_destinatario=Memorandum.DestinatarioTipo.EMPRESA,
            fecha_emision=date(2026, 9, 15),
            fecha_relacionada=date(2026, 9, 25),
            fecha_fin_periodo=date(2026, 9, 25),
            asunto="Aviso",
            contenido="se otorgará como día de descanso",
        )
        documento = Document()
        documento.add_paragraph(
            "Se informa que durante el periodo {{periodo_memorandum}} " "{{contenido}}."
        )
        reemplazar_variables_documento(
            documento, construir_variables_memorandum(memorandum)
        )
        texto = documento.paragraphs[0].text
        self.assertEqual(texto.count("25 de septiembre del 2026"), 1)
        self.assertIn(
            "el 25 de septiembre del 2026 se otorgará como día de descanso",
            texto,
        )

    def test_asunto_se_inserta_despues_de_presente(self):
        documento = Document()
        documento.add_paragraph("A TODO EL PERSONAL")
        documento.add_paragraph("PRESENTE")
        documento.add_paragraph("Cuerpo del memorándum")
        insertar_asunto_documento(documento, "Cambio de horario")
        self.assertEqual(
            [parrafo.text for parrafo in documento.paragraphs],
            [
                "A TODO EL PERSONAL",
                "PRESENTE",
                "ASUNTO: CAMBIO DE HORARIO",
                "Cuerpo del memorándum",
            ],
        )


class ReincorporacionIncapacidadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario_rh = get_user_model().objects.create_superuser(
            username="rh-incapacidad", password="prueba"
        )
        area = Area.objects.create(nombre="Área incapacidad")
        puesto = Puesto.objects.create(nombre="Puesto incapacidad")
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA",
            apellido_paterno="INCAPACIDAD",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPINCAPACIDAD001",
            rfc="RFCINCAPAC001",
            area=area,
            puesto=puesto,
            salario_real_diario="500.00",
        )

    def crear_incapacidad(self, fecha_fin=None):
        fecha_fin = fecha_fin or timezone.localdate() - timedelta(days=1)
        return IncapacidadTrabajador.objects.create(
            trabajador=self.trabajador,
            fecha_inicio=fecha_fin - timedelta(days=2),
            fecha_fin=fecha_fin,
            registrado_por=self.usuario_rh,
        )

    def test_incapacidad_vencida_aparece_pendiente(self):
        incapacidad = self.crear_incapacidad()
        self.assertTrue(
            incapacidades_pendientes_reincorporacion()
            .filter(pk=incapacidad.pk)
            .exists()
        )

    def test_confirma_reincorporacion_con_auditoria(self):
        incapacidad = self.crear_incapacidad()
        resultado = confirmar_reincorporacion_incapacidad(
            incapacidad=incapacidad,
            resultado=(IncapacidadTrabajador.EstadoReincorporacion.REINCORPORADO),
            fecha_reincorporacion=timezone.localdate(),
            observaciones="Se verificó directamente con el área.",
            usuario=self.usuario_rh,
        )
        self.assertEqual(
            resultado.estado_reincorporacion,
            IncapacidadTrabajador.EstadoReincorporacion.REINCORPORADO,
        )
        self.assertEqual(resultado.reincorporacion_confirmada_por, self.usuario_rh)
        self.assertIsNotNone(resultado.fecha_confirmacion_reincorporacion)

    def test_no_reincorporado_exige_observaciones(self):
        incapacidad = self.crear_incapacidad()
        with self.assertRaisesMessage(ValidationError, "seguimiento requerido"):
            confirmar_reincorporacion_incapacidad(
                incapacidad=incapacidad,
                resultado=(
                    IncapacidadTrabajador.EstadoReincorporacion.NO_REINCORPORADO
                ),
                fecha_reincorporacion=timezone.localdate(),
                observaciones="",
                usuario=self.usuario_rh,
            )

    def test_no_permite_confirmar_antes_de_que_termine(self):
        incapacidad = self.crear_incapacidad(fecha_fin=timezone.localdate())
        with self.assertRaisesMessage(ValidationError, "todavía no ha concluido"):
            confirmar_reincorporacion_incapacidad(
                incapacidad=incapacidad,
                resultado=(IncapacidadTrabajador.EstadoReincorporacion.REINCORPORADO),
                fecha_reincorporacion=timezone.localdate(),
                observaciones="",
                usuario=self.usuario_rh,
            )


class PlantillasPorEmpresaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gds = Empresa.objects.create(
            nombre_comercial="GDS TEST",
            razon_social="GDS TEST S.A. DE C.V.",
        )
        cls.osfra = Empresa.objects.create(
            nombre_comercial="OSFRA TEST",
            razon_social="OSFRA TEST S.A. DE C.V.",
        )
        cls.gds_constancia = PlantillaDocumento.objects.create(
            empresa=cls.gds,
            nombre="Constancia GDS",
            tipo_documento=PlantillaDocumento.TipoDocumento.CONSTANCIA_LABORAL,
            archivo="recursos_humanos/plantillas/gds.docx",
            es_predeterminada=True,
        )
        cls.osfra_constancia = PlantillaDocumento.objects.create(
            empresa=cls.osfra,
            nombre="Constancia OSFRA",
            tipo_documento=PlantillaDocumento.TipoDocumento.CONSTANCIA_LABORAL,
            archivo="recursos_humanos/plantillas/osfra.docx",
            es_predeterminada=True,
        )

    def test_seleccion_automatica_no_mezcla_empresas(self):
        resultado = obtener_plantilla_para_empresa(
            tipo_documento=PlantillaDocumento.TipoDocumento.CONSTANCIA_LABORAL,
            empresa=self.osfra,
        )
        self.assertEqual(resultado, self.osfra_constancia)

    def test_rechaza_plantilla_explicita_de_otra_empresa(self):
        with self.assertRaisesMessage(ValidationError, "no pertenece"):
            obtener_plantilla_para_empresa(
                tipo_documento=PlantillaDocumento.TipoDocumento.CONSTANCIA_LABORAL,
                empresa=self.osfra,
                plantilla=self.gds_constancia,
            )

    def test_predeterminada_es_unica_por_empresa_y_tipo(self):
        duplicada = PlantillaDocumento(
            empresa=self.gds,
            nombre="Otra GDS",
            tipo_documento=PlantillaDocumento.TipoDocumento.CONSTANCIA_LABORAL,
            archivo="recursos_humanos/plantillas/otra.docx",
            es_predeterminada=True,
        )
        with self.assertRaisesMessage(ValidationError, "Ya existe"):
            duplicada.full_clean()


class FlujoResguardoColectivoServiceTests(TestCase):
    def test_activacion_revalida_trabajador_dado_de_baja(self):
        self.client.force_login(self.usuario_rh)
        resguardo, participante = self.crear_resguardo(ResguardoColectivo.EstadoResguardo.GENERADO)
        participante.estado = ParticipanteResguardoColectivo.EstadoParticipante.PENDIENTE
        participante.save()
        detalle = self.crear_detalle(resguardo)
        asignacion = self.crear_asignacion(detalle, participante)
        asignacion.estado = AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE
        asignacion.save()
        self.trabajador.activo = False
        self.trabajador.estado_laboral = Trabajador.EstadoLaboral.BAJA
        self.trabajador.save()
        url = reverse("recursos_humanos:resguardo_colectivo_subir_firmado", args=[resguardo.pk])
        respuesta = self.client.post(url, {
            "fecha_firma": timezone.localdate().isoformat(),
            "documento_firmado": SimpleUploadedFile("firmado.pdf", b"%PDF-1.4 prueba"),
        })
        self.assertContains(respuesta, "No se puede activar el resguardo")
        resguardo.refresh_from_db()
        asignacion.refresh_from_db()
        participante.refresh_from_db()
        self.assertEqual(resguardo.estado, ResguardoColectivo.EstadoResguardo.GENERADO)
        self.assertFalse(resguardo.documento_firmado)
        self.assertEqual(asignacion.estado, AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE)
        self.assertEqual(participante.estado, ParticipanteResguardoColectivo.EstadoParticipante.PENDIENTE)
        self.assertFalse(MovimientoArticuloResguardoColectivo.objects.filter(detalle=detalle).exists())
        self.trabajador.activo = True
        self.trabajador.estado_laboral = Trabajador.EstadoLaboral.ACTIVO
        # Restauración del fixture, no una reactivación del flujo de negocio.
        Trabajador.objects.filter(pk=self.trabajador.pk).update(
            activo=True, estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
        )
        respuesta = self.client.post(url, {
            "fecha_firma": timezone.localdate().isoformat(),
            "documento_firmado": SimpleUploadedFile("firmado.pdf", b"%PDF-1.4 prueba"),
        })
        self.assertEqual(respuesta.status_code, 302)
        resguardo.refresh_from_db()
        self.assertEqual(resguardo.estado, ResguardoColectivo.EstadoResguardo.ACTIVO)

    @classmethod
    def setUpTestData(cls):
        cls.usuario_rh = get_user_model().objects.create_superuser(
            username="rh-colectivos-service",
            password="prueba",
            email="rh-colectivos-service@example.com",
        )
        cls.empresa = Empresa.objects.create(
            nombre_comercial="EMPRESA COLECTIVOS SERVICE",
            razon_social="EMPRESA COLECTIVOS SERVICE, S.A. DE C.V.",
        )
        cls.area = Area.objects.create(nombre="Área colectivos service")
        cls.puesto = Puesto.objects.create(nombre="Puesto colectivos service")
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA",
            apellido_paterno="COLECTIVA",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPCOLECTSERV001X",
            rfc="RFCCOLSERV001",
            empresa=cls.empresa,
            area=cls.area,
            puesto=cls.puesto,
            salario_real_diario="500.00",
        )

    def setUp(self):
        self.media_root = tempfile.TemporaryDirectory()
        self.media_override = override_settings(MEDIA_ROOT=self.media_root.name)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
        self.addCleanup(self.media_root.cleanup)

    def crear_resguardo(self, estado=ResguardoColectivo.EstadoResguardo.ACTIVO):
        resguardo = ResguardoColectivo.objects.create(
            empresa=self.empresa,
            tipo_grupo=ResguardoColectivo.TipoGrupo.AREA,
            area=self.area,
            fecha_entrega=timezone.localdate(),
            estado=estado,
        )
        participante = ParticipanteResguardoColectivo.objects.create(
            resguardo=resguardo,
            trabajador=self.trabajador,
            estado=ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO,
        )
        return resguardo, participante

    def crear_detalle(
        self,
        resguardo,
        *,
        modalidad=DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL,
        control=DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
        cantidad="1.00",
        nombre="PAÑO DE PRUEBA",
    ):
        resguardo.modalidad_uso = modalidad
        resguardo.save(update_fields=["modalidad_uso"])
        return DetalleResguardoColectivo.objects.create(
            resguardo=resguardo,
            tipo_articulo=DetalleResguardoTrabajador.TipoArticulo.OTRO,
            tipo_control=control,
            modalidad_uso=modalidad,
            nombre_articulo=nombre,
            cantidad=cantidad,
        )

    def crear_asignacion(
        self,
        detalle,
        participante,
        *,
        cantidad="1.00",
        identificador="UNIDAD 1",
    ):
        return AsignacionDetalleResguardoColectivo.objects.create(
            detalle=detalle,
            participante=participante,
            cantidad=cantidad,
            identificador=identificador,
            estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.ACTIVA,
        )

    def resolver(
        self,
        detalle,
        *,
        cantidad="1.00",
        asignacion=None,
        tipo=MovimientoArticuloResguardoColectivo.TipoMovimiento.FIN_VIDA_USO,
        **kwargs,
    ):
        return registrar_movimiento_articulo_colectivo(
            detalle=detalle,
            asignacion=asignacion,
            tipo_movimiento=tipo,
            cantidad=cantidad,
            registrado_por=self.usuario_rh,
            **kwargs,
        )

    def test_resolucion_individual_parcial_y_total_actualiza_estado(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(resguardo, cantidad="2.00")
        asignacion = self.crear_asignacion(detalle, participante, cantidad="2.00")

        primera = self.resolver(detalle, asignacion=asignacion, cantidad="1.00")
        asignacion.refresh_from_db()
        resguardo.refresh_from_db()
        self.assertEqual(
            asignacion.estado,
            AsignacionDetalleResguardoColectivo.EstadoAsignacion.PARCIAL,
        )
        self.assertEqual(cantidad_pendiente_asignacion(asignacion), 1)
        self.assertFalse(primera["puede_cerrarse"])
        self.assertEqual(
            resguardo.estado,
            ResguardoColectivo.EstadoResguardo.ACTIVO,
        )

        segunda = self.resolver(detalle, asignacion=asignacion, cantidad="1.00")
        asignacion.refresh_from_db()
        resguardo.refresh_from_db()
        self.assertEqual(
            asignacion.estado,
            AsignacionDetalleResguardoColectivo.EstadoAsignacion.CERRADA,
        )
        self.assertTrue(segunda["puede_cerrarse"])
        self.assertEqual(
            resguardo.estado,
            ResguardoColectivo.EstadoResguardo.ACTIVO,
        )

    def test_fin_de_vida_rechaza_articulo_retornable(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(
            resguardo,
            control=DetalleResguardoTrabajador.TipoControl.RETORNABLE,
        )
        asignacion = self.crear_asignacion(detalle, participante)

        with self.assertRaisesMessage(ValidationError, "desgaste por uso"):
            self.resolver(detalle, asignacion=asignacion)

        self.assertFalse(MovimientoArticuloResguardoColectivo.objects.exists())

    def test_resolucion_no_supera_cantidad_pendiente(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(resguardo)
        asignacion = self.crear_asignacion(detalle, participante)

        with self.assertRaisesMessage(ValidationError, "supera"):
            self.resolver(detalle, asignacion=asignacion, cantidad="2.00")

    def test_dano_exige_observaciones_y_evidencia(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(
            resguardo,
            control=DetalleResguardoTrabajador.TipoControl.RETORNABLE,
        )
        asignacion = self.crear_asignacion(detalle, participante)

        with self.assertRaisesMessage(ValidationError, "describir"):
            self.resolver(
                detalle,
                asignacion=asignacion,
                tipo=MovimientoArticuloResguardoColectivo.TipoMovimiento.DANADO,
            )

        evidencia = SimpleUploadedFile("dano.jpg", b"imagen")
        resultado = self.resolver(
            detalle,
            asignacion=asignacion,
            tipo=MovimientoArticuloResguardoColectivo.TipoMovimiento.DANADO,
            causa=DetalleCierreResguardoTrabajador.Causa.ACCIDENTE_OPERATIVO,
            observaciones="DAÑO DURANTE LA OPERACIÓN",
            evidencia=evidencia,
        )
        self.assertTrue(resultado["movimiento"].recibido_fisicamente)

    def test_un_resguardo_no_mezcla_articulos_ni_modalidades(self):
        resguardo, participante = self.crear_resguardo()
        compartido = self.crear_detalle(
            resguardo,
            modalidad=DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
        )
        with self.assertRaisesMessage(ValidationError, "solo puede contener"):
            DetalleResguardoColectivo.objects.create(
                resguardo=resguardo,
                tipo_articulo="PAÑO",
                tipo_control=DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
                modalidad_uso=DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
                nombre_articulo="OTRO PAÑO",
                cantidad=1,
            )

    def test_reposicion_individual_crea_nueva_asignacion_y_conserva_origen(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(resguardo)
        origen = self.crear_asignacion(detalle, participante)
        resolucion = self.resolver(detalle, asignacion=origen)["movimiento"]

        resultado = registrar_reposicion_asignacion_colectiva(
            detalle=detalle,
            asignacion_origen=origen,
            cantidad="1.00",
            identificador="UNIDAD 2",
            registrado_por=self.usuario_rh,
        )

        origen.refresh_from_db()
        nueva = resultado["asignacion"]
        self.assertNotEqual(origen.pk, nueva.pk)
        self.assertEqual(
            origen.estado,
            AsignacionDetalleResguardoColectivo.EstadoAsignacion.CERRADA,
        )
        self.assertEqual(nueva.asignacion_origen, origen)
        self.assertEqual(nueva.participante, participante)
        self.assertEqual(
            nueva.estado,
            AsignacionDetalleResguardoColectivo.EstadoAsignacion.ACTIVA,
        )
        self.assertEqual(resultado["movimiento"].asignacion, nueva)
        self.assertEqual(resultado["movimiento"].movimiento_origen, resolucion)

    def test_reposicion_individual_exige_origen_cerrado(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(resguardo)
        origen = self.crear_asignacion(detalle, participante)

        with self.assertRaisesMessage(ValidationError, "cerrada"):
            registrar_reposicion_asignacion_colectiva(
                detalle=detalle,
                asignacion_origen=origen,
                cantidad="1.00",
                identificador="UNIDAD 2",
                registrado_por=self.usuario_rh,
            )

    def test_reposicion_individual_respeta_capacidad_simultanea(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(resguardo, cantidad="2.00")
        origen = self.crear_asignacion(detalle, participante, identificador="UNIDAD 1")
        self.crear_asignacion(detalle, participante, identificador="UNIDAD 2")
        self.resolver(detalle, asignacion=origen)
        registrar_reposicion_asignacion_colectiva(
            detalle=detalle,
            asignacion_origen=origen,
            cantidad="1.00",
            identificador="UNIDAD 3",
            registrado_por=self.usuario_rh,
        )

        with self.assertRaisesMessage(ValidationError, "capacidad"):
            registrar_reposicion_asignacion_colectiva(
                detalle=detalle,
                asignacion_origen=origen,
                cantidad="1.00",
                identificador="UNIDAD 4",
                registrado_por=self.usuario_rh,
            )

    def test_reposicion_compartida_parcial_no_duplica_resolucion(self):
        resguardo, _ = self.crear_resguardo()
        detalle = self.crear_detalle(
            resguardo,
            modalidad=DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
            cantidad="2.00",
        )
        origen = self.resolver(
            detalle,
            asignacion=None,
            cantidad="2.00",
        )["movimiento"]

        primera = registrar_reposicion_compartida(
            detalle=detalle,
            movimiento_origen=origen,
            cantidad="1.00",
            registrado_por=self.usuario_rh,
        )
        self.assertIsNone(primera["movimiento"].asignacion)
        self.assertEqual(primera["cantidad_pendiente_origen"], 1)
        self.assertEqual(cantidad_pendiente_compartida(detalle), 1)

        registrar_reposicion_compartida(
            detalle=detalle,
            movimiento_origen=origen,
            cantidad="1.00",
            registrado_por=self.usuario_rh,
        )
        with self.assertRaisesMessage(ValidationError, "pendiente de reponer"):
            registrar_reposicion_compartida(
                detalle=detalle,
                movimiento_origen=origen,
                cantidad="1.00",
                registrado_por=self.usuario_rh,
            )

    def test_salida_bloqueada_hasta_resolver_asignaciones(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(resguardo)
        asignacion = self.crear_asignacion(detalle, participante)

        with self.assertRaisesMessage(ValidationError, "pendientes"):
            registrar_salida_participante_colectivo(
                participante=participante,
                tipo_salida=(
                    MovimientoParticipanteResguardoColectivo.TipoMovimiento.SALIDA_RENUNCIA
                ),
                registrado_por=self.usuario_rh,
            )

        self.resolver(detalle, asignacion=asignacion)
        resultado = registrar_salida_participante_colectivo(
            participante=participante,
            tipo_salida=(
                MovimientoParticipanteResguardoColectivo.TipoMovimiento.SALIDA_RENUNCIA
            ),
            registrado_por=self.usuario_rh,
        )
        self.assertEqual(
            resultado["participante"].estado,
            ParticipanteResguardoColectivo.EstadoParticipante.SALIO,
        )

    def test_articulo_compartido_no_bloquea_salida_y_permite_reincorporar(self):
        resguardo, participante = self.crear_resguardo()
        self.crear_detalle(
            resguardo,
            modalidad=DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
        )
        registrar_salida_participante_colectivo(
            participante=participante,
            tipo_salida=(
                MovimientoParticipanteResguardoColectivo.TipoMovimiento.SALIDA_GRUPO
            ),
            registrado_por=self.usuario_rh,
        )
        resultado = registrar_reincorporacion_participante_colectivo(
            participante=participante,
            registrado_por=self.usuario_rh,
        )
        self.assertEqual(
            resultado["participante"].estado,
            ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO,
        )

    def test_cierre_explicito_rechaza_pendientes_y_no_es_automatico(self):
        resguardo, participante = self.crear_resguardo()
        detalle = self.crear_detalle(resguardo)
        asignacion = self.crear_asignacion(detalle, participante)

        with self.assertRaisesMessage(ValidationError, "pendientes"):
            cerrar_resguardo_colectivo(resguardo=resguardo)

        self.resolver(detalle, asignacion=asignacion)
        resguardo.refresh_from_db()
        self.assertEqual(
            resguardo.estado,
            ResguardoColectivo.EstadoResguardo.ACTIVO,
        )

        cerrar_resguardo_colectivo(resguardo=resguardo)
        resguardo.refresh_from_db()
        participante.refresh_from_db()
        asignacion.refresh_from_db()
        self.assertEqual(
            resguardo.estado,
            ResguardoColectivo.EstadoResguardo.CERRADO,
        )
        self.assertEqual(
            participante.estado,
            ParticipanteResguardoColectivo.EstadoParticipante.ACTIVO,
        )
        self.assertEqual(
            asignacion.estado,
            AsignacionDetalleResguardoColectivo.EstadoAsignacion.CERRADA,
        )

    def test_cierre_rechaza_articulo_por_clasificar(self):
        resguardo, _ = self.crear_resguardo()
        self.crear_detalle(
            resguardo,
            modalidad=DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
            control=DetalleResguardoTrabajador.TipoControl.POR_CLASIFICAR,
        )

        with self.assertRaisesMessage(ValidationError, "clasificarse"):
            cerrar_resguardo_colectivo(resguardo=resguardo)

    def test_interfaces_colectivas_renderizan(self):
        self.client.force_login(self.usuario_rh)
        resguardo, _ = self.crear_resguardo(
            estado=ResguardoColectivo.EstadoResguardo.BORRADOR
        )
        respuestas = [
            self.client.get(reverse("recursos_humanos:resguardos_colectivos")),
            self.client.get(reverse("recursos_humanos:resguardo_colectivo_create")),
            self.client.get(
                reverse(
                    "recursos_humanos:resguardo_colectivo_detail",
                    args=[resguardo.pk],
                )
            ),
            self.client.get(
                reverse(
                    "recursos_humanos:resguardo_colectivo_update",
                    args=[resguardo.pk],
                )
            ),
        ]
        self.assertTrue(all(respuesta.status_code == 200 for respuesta in respuestas))

    def test_alta_colectiva_fuerza_estados_iniciales(self):
        self.client.force_login(self.usuario_rh)
        respuesta = self.client.post(
            reverse("recursos_humanos:resguardo_colectivo_create"),
            {
                "empresa": self.empresa.pk,
                "tipo_grupo": ResguardoColectivo.TipoGrupo.AREA,
                "area": self.area.pk,
                "nombre_grupo": "",
                "modalidad_uso": ResguardoColectivo.ModalidadUso.USO_COMPARTIDO,
                "plantilla": "",
                "responsable_entrega": "PERSONA RH",
                "fecha_entrega": timezone.localdate().isoformat(),
                "observaciones": "",
                "participantes-TOTAL_FORMS": "1",
                "participantes-INITIAL_FORMS": "0",
                "participantes-MIN_NUM_FORMS": "1",
                "participantes-MAX_NUM_FORMS": "1000",
                "participantes-0-trabajador": self.trabajador.pk,
                "participantes-0-nombre_externo": "",
                "participantes-0-empresa_externa": "",
                "participantes-0-orden": "1",
                "participantes-0-observaciones": "",
                "detalles-TOTAL_FORMS": "1",
                "detalles-INITIAL_FORMS": "0",
                "detalles-MIN_NUM_FORMS": "1",
                "detalles-MAX_NUM_FORMS": "1000",
                "detalles-0-tipo_articulo": (
                    DetalleResguardoTrabajador.TipoArticulo.OTRO
                ),
                "detalles-0-tipo_control": (
                    DetalleResguardoTrabajador.TipoControl.DESGASTE_USO
                ),
                "detalles-0-modalidad_uso": (
                    DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO
                ),
                "detalles-0-nombre_articulo": "PAÑOS COLECTIVOS",
                "detalles-0-cantidad": "5.00",
                "detalles-0-talla": "",
                "detalles-0-color": "",
                "detalles-0-marca": "",
                "detalles-0-modelo": "",
                "detalles-0-numero_serie": "",
                "detalles-0-descripcion": "",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        creado = ResguardoColectivo.objects.get(responsable_entrega="PERSONA RH")
        self.assertEqual(
            creado.estado,
            ResguardoColectivo.EstadoResguardo.BORRADOR,
        )
        self.assertEqual(
            creado.participantes.get().estado,
            ParticipanteResguardoColectivo.EstadoParticipante.PENDIENTE,
        )

    def test_alta_individual_muestra_error_si_asignaciones_superan_total(self):
        self.client.force_login(self.usuario_rh)
        responsable = "RH VALIDACION CAPACIDAD"
        respuesta = self.client.post(
            reverse("recursos_humanos:resguardo_colectivo_create"),
            {
                "empresa": self.empresa.pk,
                "tipo_grupo": ResguardoColectivo.TipoGrupo.PERSONAL_EXTERNO,
                "area": "",
                "nombre_grupo": "PERSONAL EXTERNO",
                "modalidad_uso": ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL,
                "plantilla": "",
                "responsable_entrega": responsable,
                "fecha_entrega": timezone.localdate().isoformat(),
                "observaciones": "",
                "participantes-TOTAL_FORMS": "2",
                "participantes-INITIAL_FORMS": "0",
                "participantes-MIN_NUM_FORMS": "1",
                "participantes-MAX_NUM_FORMS": "1000",
                "participantes-0-trabajador": "",
                "participantes-0-nombre_externo": "PERSONA EXTERNA UNO",
                "participantes-0-empresa_externa": "PROVEEDOR",
                "participantes-0-observaciones": "",
                "participantes-0-articulo_identificador": "PAÑO 1",
                "participantes-0-articulo_cantidad": "1.00",
                "participantes-1-trabajador": "",
                "participantes-1-nombre_externo": "PERSONA EXTERNA DOS",
                "participantes-1-empresa_externa": "PROVEEDOR",
                "participantes-1-observaciones": "",
                "participantes-1-articulo_identificador": "PAÑO 2",
                "participantes-1-articulo_cantidad": "1.00",
                "detalles-TOTAL_FORMS": "1",
                "detalles-INITIAL_FORMS": "0",
                "detalles-MIN_NUM_FORMS": "1",
                "detalles-MAX_NUM_FORMS": "1",
                "detalles-0-tipo_articulo": DetalleResguardoTrabajador.TipoArticulo.OTRO,
                "detalles-0-tipo_control": DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
                "detalles-0-nombre_articulo": "PAÑO DE MICROFIBRA",
                "detalles-0-cantidad": "1.00",
                "detalles-0-talla": "",
                "detalles-0-color": "",
                "detalles-0-marca": "",
                "detalles-0-modelo": "",
                "detalles-0-numero_serie": "",
                "detalles-0-descripcion": "",
            },
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            "debe ser igual a la cantidad total del artículo",
        )
        self.assertFalse(
            ResguardoColectivo.objects.filter(responsable_entrega=responsable).exists()
        )

    def test_alta_individual_guarda_caracteristicas_por_participante(self):
        self.client.force_login(self.usuario_rh)
        responsable = "RH PARTIDA INDIVIDUAL"
        respuesta = self.client.post(
            reverse("recursos_humanos:resguardo_colectivo_create"),
            {
                "empresa": self.empresa.pk,
                "tipo_grupo": ResguardoColectivo.TipoGrupo.PERSONAL_EXTERNO,
                "area": "",
                "nombre_grupo": "PERSONAL EXTERNO",
                "modalidad_uso": ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL,
                "responsable_entrega": responsable,
                "fecha_entrega": timezone.localdate().isoformat(),
                "observaciones": "",
                "participantes-TOTAL_FORMS": "1",
                "participantes-INITIAL_FORMS": "0",
                "participantes-MIN_NUM_FORMS": "1",
                "participantes-MAX_NUM_FORMS": "1000",
                "participantes-0-trabajador": "",
                "participantes-0-nombre_externo": "PERSONA EXTERNA",
                "participantes-0-empresa_externa": "PROVEEDOR",
                "participantes-0-observaciones": "",
                "participantes-0-articulo_identificador": "PAÑO 7",
                "participantes-0-articulo_cantidad": "1.00",
                "participantes-0-articulo_talla": "MEDIANA",
                "participantes-0-articulo_color": "VERDE",
                "participantes-0-articulo_marca": "MARCA PRUEBA",
                "participantes-0-articulo_modelo": "MODELO 7",
                "participantes-0-articulo_numero_serie": "SERIE-007",
                "participantes-0-articulo_descripcion": "ASIGNACIÓN ESPECÍFICA",
                "detalles-TOTAL_FORMS": "1",
                "detalles-INITIAL_FORMS": "0",
                "detalles-MIN_NUM_FORMS": "1",
                "detalles-MAX_NUM_FORMS": "1",
                "detalles-0-tipo_articulo": "INSUMO DE LIMPIEZA",
                "detalles-0-tipo_control": DetalleResguardoTrabajador.TipoControl.DESGASTE_USO,
                "detalles-0-nombre_articulo": "PAÑO DE MICROFIBRA",
                "detalles-0-cantidad": "1.00",
                "detalles-0-talla": "",
                "detalles-0-color": "",
                "detalles-0-marca": "",
                "detalles-0-modelo": "",
                "detalles-0-numero_serie": "",
                "detalles-0-descripcion": "",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        asignacion = (
            ResguardoColectivo.objects.get(responsable_entrega=responsable)
            .detalles.get()
            .asignaciones.get()
        )
        self.assertEqual(asignacion.identificador, "PAÑO 7")
        self.assertEqual(asignacion.talla, "MEDIANA")
        self.assertEqual(asignacion.color, "VERDE")
        self.assertEqual(asignacion.marca, "MARCA PRUEBA")
        self.assertEqual(asignacion.modelo, "MODELO 7")
        self.assertEqual(asignacion.numero_serie, "SERIE-007")
        self.assertEqual(asignacion.descripcion, "ASIGNACIÓN ESPECÍFICA")

    def test_distribucion_individual_crea_asignaciones_pendientes(self):
        self.client.force_login(self.usuario_rh)
        resguardo, participante = self.crear_resguardo(
            estado=ResguardoColectivo.EstadoResguardo.BORRADOR
        )
        detalle = self.crear_detalle(resguardo, cantidad="2.00")
        prefix = f"detalle-{detalle.pk}"

        respuesta = self.client.post(
            reverse(
                "recursos_humanos:resguardo_colectivo_asignaciones",
                args=[resguardo.pk],
            ),
            {
                f"{prefix}-TOTAL_FORMS": "2",
                f"{prefix}-INITIAL_FORMS": "0",
                f"{prefix}-MIN_NUM_FORMS": "0",
                f"{prefix}-MAX_NUM_FORMS": "1000",
                f"{prefix}-0-participante": participante.pk,
                f"{prefix}-0-identificador": "PAÑO 1",
                f"{prefix}-0-cantidad": "1.00",
                f"{prefix}-0-observaciones": "",
                f"{prefix}-1-participante": participante.pk,
                f"{prefix}-1-identificador": "PAÑO 2",
                f"{prefix}-1-cantidad": "1.00",
                f"{prefix}-1-observaciones": "",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        asignaciones = detalle.asignaciones.order_by("identificador")
        self.assertEqual(asignaciones.count(), 2)
        self.assertTrue(
            all(
                asignacion.estado
                == AsignacionDetalleResguardoColectivo.EstadoAsignacion.PENDIENTE
                for asignacion in asignaciones
            )
        )
        self.assertTrue(
            all(asignacion.asignacion_origen_id is None for asignacion in asignaciones)
        )

    def test_distribucion_individual_rechaza_exceso_con_error_visible(self):
        self.client.force_login(self.usuario_rh)
        resguardo, participante = self.crear_resguardo(
            estado=ResguardoColectivo.EstadoResguardo.BORRADOR
        )
        detalle = self.crear_detalle(resguardo, cantidad="1.00")
        prefix = f"detalle-{detalle.pk}"
        respuesta = self.client.post(
            reverse(
                "recursos_humanos:resguardo_colectivo_asignaciones",
                args=[resguardo.pk],
            ),
            {
                f"{prefix}-TOTAL_FORMS": "1",
                f"{prefix}-INITIAL_FORMS": "0",
                f"{prefix}-MIN_NUM_FORMS": "0",
                f"{prefix}-MAX_NUM_FORMS": "1000",
                f"{prefix}-0-participante": participante.pk,
                f"{prefix}-0-identificador": "PAÑO 1",
                f"{prefix}-0-cantidad": "2.00",
                f"{prefix}-0-observaciones": "",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "supera la cantidad disponible")
        self.assertFalse(detalle.asignaciones.exists())


class CuentaTrabajadorServiceTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.area = Area.objects.create(
            nombre="Proyectos cuentas",
            area_sistema="PROYECTOS",
        )

        cls.puesto = Puesto.objects.create(
            nombre="Operativo cuentas",
            jerarquia_sistema="OPERATIVO_AREA",
        )

        cls.rol = RolSistema.objects.create(
            nombre="Proyectos cuentas - Operativo",
            area="PROYECTOS",
            jerarquia="OPERATIVO_AREA",
            activo=True,
        )

    def crear_trabajador(
        self,
        *,
        nombre="Daniel",
        apellido_paterno="Vázquez",
        apellido_materno="Roque",
        curp="VARD000101HVZXXX01",
        rfc="VARD000101ABC",
        correo="",
        area=None,
        puesto=None,
    ):
        return Trabajador.objects.create(
            nombre=nombre,
            apellido_paterno=apellido_paterno,
            apellido_materno=apellido_materno,
            sexo=Trabajador.Sexo.MASCULINO,
            estado_cartilla_militar=(Trabajador.EstadoCartilla.PENDIENTE),
            curp=curp,
            rfc=rfc,
            correo=correo,
            area=area or self.area,
            puesto=puesto or self.puesto,
            salario_real_diario="315.04",
            estado_laboral=Trabajador.EstadoLaboral.REGISTRADO,
            activo=True,
        )

    def test_generar_username_nombre_apellido(self):
        trabajador = self.crear_trabajador()

        username = generar_username_trabajador(trabajador)

        self.assertEqual(
            username,
            "daniel.vazquez",
        )

    def test_generar_username_elimina_acentos(self):
        trabajador = self.crear_trabajador(
            nombre="José Ángel",
            apellido_paterno="Hernández",
            curp="HEAJ000101HVZXXX02",
            rfc="HEAJ000101ABC",
        )

        username = generar_username_trabajador(trabajador)

        self.assertEqual(
            username,
            "jose.hernandez",
        )

    def test_generar_username_resuelve_duplicado(self):
        User = get_user_model()

        User.objects.create_user(
            username="daniel.vazquez",
            password="Temporal123!",
        )

        trabajador = self.crear_trabajador()

        username = generar_username_trabajador(trabajador)

        self.assertEqual(
            username,
            "daniel.vazquez2",
        )

    def test_password_temporal_tiene_longitud_minima(self):
        password = generar_password_temporal()

        self.assertGreaterEqual(
            len(password),
            12,
        )

        self.assertTrue(any(c.islower() for c in password))

        self.assertTrue(any(c.isupper() for c in password))

        self.assertTrue(any(c.isdigit() for c in password))

        self.assertTrue(any(c in "!@#$%&*?" for c in password))

    def test_obtener_rol_trabajador(self):
        trabajador = self.crear_trabajador()

        rol = obtener_rol_trabajador(trabajador)

        self.assertEqual(
            rol.pk,
            self.rol.pk,
        )

    def test_rechaza_si_no_existe_rol_para_area_y_puesto(self):
        area = Area.objects.create(
            nombre="Área sin rol",
            area_sistema="AREA_INEXISTENTE",
        )

        trabajador = self.crear_trabajador(
            area=area,
            curp="VARD000101HVZXXX03",
            rfc="VARD000101ABD",
        )

        with self.assertRaises(ValidationError) as contexto:
            obtener_rol_trabajador(trabajador)

        self.assertIn(
            "No existe un rol activo",
            str(contexto.exception),
        )

    def test_crear_cuenta_vincula_usuario_perfil_y_trabajador(self):
        trabajador = self.crear_trabajador(
            correo="daniel@example.com",
        )

        resultado = crear_cuenta_trabajador(trabajador)

        usuario = resultado["usuario"]
        perfil = resultado["perfil"]
        password_temporal = resultado["password_temporal"]

        trabajador.refresh_from_db()
        usuario.refresh_from_db()
        perfil.refresh_from_db()

        self.assertEqual(
            usuario.username,
            "daniel.vazquez",
        )

        self.assertTrue(usuario.is_active)

        self.assertFalse(usuario.is_staff)

        self.assertFalse(usuario.is_superuser)

        self.assertEqual(
            usuario.first_name,
            "Daniel",
        )

        self.assertEqual(
            usuario.last_name,
            "Vázquez Roque",
        )

        self.assertEqual(
            usuario.email,
            "daniel@example.com",
        )

        self.assertTrue(usuario.check_password(password_temporal))

        self.assertNotEqual(
            usuario.password,
            password_temporal,
        )

        self.assertEqual(
            trabajador.usuario_id,
            usuario.pk,
        )

        self.assertEqual(
            perfil.usuario_id,
            usuario.pk,
        )

        self.assertEqual(
            perfil.trabajador_id,
            trabajador.pk,
        )

        self.assertEqual(
            perfil.rol_id,
            self.rol.pk,
        )

        self.assertTrue(perfil.activo)

        self.assertTrue(perfil.debe_cambiar_password)

        self.assertEqual(
            usuario.trabajador_profile.pk,
            trabajador.pk,
        )

        self.assertEqual(
            usuario.perfil_sistema.pk,
            perfil.pk,
        )

    def test_segunda_creacion_de_cuenta_es_bloqueada(self):
        trabajador = self.crear_trabajador()

        crear_cuenta_trabajador(trabajador)

        trabajador.refresh_from_db()

        usuarios_antes = get_user_model().objects.count()

        perfiles_antes = PerfilUsuarioSistema.objects.count()

        with self.assertRaises(ValidationError):
            crear_cuenta_trabajador(trabajador)

        self.assertEqual(
            get_user_model().objects.count(),
            usuarios_antes,
        )

        self.assertEqual(
            PerfilUsuarioSistema.objects.count(),
            perfiles_antes,
        )

    def test_actualizar_area_puesto_actualiza_rol_sin_crear_otro_usuario(self):
        trabajador = self.crear_trabajador()

        resultado = crear_cuenta_trabajador(trabajador)

        usuario_original = resultado["usuario"]

        otra_area = Area.objects.create(
            nombre="Ventas cambio rol",
            area_sistema="VENTAS",
        )

        otro_puesto = Puesto.objects.create(
            nombre="Jefe cambio rol",
            jerarquia_sistema="JEFE_AREA",
        )

        nuevo_rol = RolSistema.objects.create(
            nombre="Ventas cambio rol - Jefe",
            area="VENTAS",
            jerarquia="JEFE_AREA",
            activo=True,
        )

        trabajador.area = otra_area
        trabajador.puesto = otro_puesto
        trabajador.save()

        actualizar_rol_cuenta_trabajador(trabajador)

        trabajador.refresh_from_db()

        perfil = PerfilUsuarioSistema.objects.get(usuario=usuario_original)

        self.assertEqual(
            trabajador.usuario_id,
            usuario_original.pk,
        )

        self.assertEqual(
            perfil.rol_id,
            nuevo_rol.pk,
        )

        self.assertEqual(
            perfil.trabajador_id,
            trabajador.pk,
        )

        self.assertEqual(
            get_user_model().objects.filter(pk=usuario_original.pk).count(),
            1,
        )


class TrabajadorCreateCuentaIntegrationTests(TestCase):
    def preparar_historico(self, estado="BAJA"):
        self.client.post(reverse("recursos_humanos:trabajador_create"), self.datos_trabajador())
        anterior = Trabajador.objects.get(curp="CUEN000101HVZNTA01")
        anterior.activo = False
        anterior.estado_laboral = estado
        anterior.fecha_baja = date(2026, 9, 16)
        anterior.save()
        anterior.usuario.is_active = False
        anterior.usuario.save()
        DocumentoTrabajador.objects.create(
            trabajador=anterior, tipo_documento=DocumentoTrabajador.TipoDocumento.CURP,
            nombre="Documento histórico", archivo="historico/curp.pdf",
        )
        return anterior

    def comprobar_reingreso(self, estado):
        anterior = self.preparar_historico(estado)
        snapshot = Trabajador.objects.filter(pk=anterior.pk).values().get()
        password_anterior = anterior.usuario.password
        datos = self.datos_trabajador()
        datos["fecha_ingreso"] = "2026-09-20"
        url = reverse("recursos_humanos:trabajador_create")
        aviso = self.client.post(url, datos)
        self.assertContains(aviso, "Esta persona tiene historial laboral previo")
        self.assertEqual(Trabajador.objects.count(), 1)
        datos["confirmar_reingreso"] = "on"
        respuesta = self.client.post(url, datos)
        self.assertTemplateUsed(respuesta, "recursos_humanos/trabajadores/credenciales.html")
        nuevo = Trabajador.objects.exclude(pk=anterior.pk).get()
        self.assertEqual(nuevo.ingreso_anterior_id, anterior.pk)
        self.assertNotEqual(nuevo.usuario_id, anterior.usuario_id)
        self.assertNotEqual(nuevo.usuario.username, anterior.usuario.username)
        self.assertTrue(nuevo.usuario.is_active)
        for relacion in ("documentos", "contratos", "resguardos", "actas_administrativas", "incapacidades", "solicitudes_vacaciones"):
            self.assertFalse(getattr(nuevo, relacion).exists())
        self.assertEqual(snapshot, Trabajador.objects.filter(pk=anterior.pk).values().get())
        anterior.usuario.refresh_from_db()
        self.assertFalse(anterior.usuario.is_active)
        self.assertEqual(anterior.usuario.password, password_anterior)
        self.assertEqual(anterior.documentos.count(), 1)

    def test_reingreso_despues_de_baja_preserva_historial(self):
        self.comprobar_reingreso("BAJA")

    def test_reingreso_despues_de_finiquito(self):
        self.comprobar_reingreso("FINIQUITADO")

    def test_rechaza_segunda_alta_vigente_aunque_confirme(self):
        url = reverse("recursos_humanos:trabajador_create")
        datos = self.datos_trabajador()
        self.client.post(url, datos)
        datos["confirmar_reingreso"] = "on"
        self.assertContains(self.client.post(url, datos), "Ya existe un trabajador vigente")
        self.assertEqual(Trabajador.objects.count(), 1)

    def test_historico_no_se_reactiva(self):
        anterior = self.preparar_historico()
        anterior.activo = True
        anterior.estado_laboral = Trabajador.EstadoLaboral.REGISTRADO
        with self.assertRaises(ValidationError):
            anterior.save()

    def test_base_datos_rechaza_duplicado_sin_validacion_python(self):
        from django.db import IntegrityError, transaction
        url = reverse("recursos_humanos:trabajador_create")
        self.client.post(url, self.datos_trabajador())
        copia = Trabajador.objects.get()
        copia.pk = None
        copia.usuario = None
        with self.assertRaises(IntegrityError), transaction.atomic():
            Trabajador.objects.bulk_create([copia])

    def test_recuperacion_elige_cuenta_nueva_con_mismo_correo(self):
        from apps.accounts.forms import RecuperacionTrabajadorForm
        anterior = self.preparar_historico()
        anterior.correo = "reingreso@example.com"
        anterior.save()
        datos = self.datos_trabajador()
        datos.update(confirmar_reingreso="on", fecha_ingreso="2026-09-20", correo=anterior.correo)
        self.client.post(reverse("recursos_humanos:trabajador_create"), datos)
        nuevo = Trabajador.objects.exclude(pk=anterior.pk).get()
        usuarios = list(RecuperacionTrabajadorForm().get_users(anterior.correo))
        self.assertEqual([u.pk for u in usuarios], [nuevo.usuario_id])

    @classmethod
    def setUpTestData(cls):
        cls.usuario_rh = get_user_model().objects.create_superuser(
            username="admin-cuentas-rh",
            email="admin-cuentas@test.com",
            password="AdminTemporal123!",
        )

        cls.area = Area.objects.create(
            nombre="Proyectos integración cuentas",
            area_sistema="PROYECTOS",
        )

        cls.puesto = Puesto.objects.create(
            nombre="Operativo integración cuentas",
            jerarquia_sistema="OPERATIVO_AREA",
        )

        cls.rol = RolSistema.objects.create(
            nombre="Proyectos integración - Operativo",
            area="PROYECTOS",
            jerarquia="OPERATIVO_AREA",
            activo=True,
        )

    def setUp(self):
        self.client.force_login(self.usuario_rh)

    def datos_trabajador(
        self,
        *,
        area=None,
        puesto=None,
        curp="CUEN000101HVZNTA01",
        rfc="CUEN000101ABC",
    ):
        return {
            "nombre": "Daniel",
            "apellido_paterno": "Vázquez",
            "apellido_materno": "Roque",
            "nacionalidad": "Mexicana",
            "sexo": Trabajador.Sexo.MASCULINO,
            "curp": curp,
            "rfc": rfc,
            "estado_cartilla_militar": (Trabajador.EstadoCartilla.PENDIENTE),
            "area": (area.pk if area else self.area.pk),
            "puesto": (puesto.pk if puesto else self.puesto.pk),
            "fecha_ingreso": "2026-09-15",
            "salario_real_diario": "315.04",
            "estado_laboral": (Trabajador.EstadoLaboral.REGISTRADO),
        }

    def crear_induccion(self, **cambios):
        from apps.reglamento.services.checklist_induccion_service import (
            crear_checklist_induccion,
        )

        datos = {
            "nombre_persona": "Daniel Vázquez Roque",
            "empresa_texto": "GDS",
            "area_texto": self.area.nombre,
            "puesto_texto": self.puesto.nombre,
            "fecha_induccion": date(2026, 9, 15),
            "usuario": self.usuario_rh,
        }
        datos.update(cambios)
        return crear_checklist_induccion(**datos)

    def test_alta_trabajador_crea_cuenta_y_muestra_credenciales(self):
        url = reverse("recursos_humanos:trabajador_create")

        response = self.client.post(
            url,
            data=self.datos_trabajador(),
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertTemplateUsed(
            response,
            "recursos_humanos/trabajadores/credenciales.html",
        )

        trabajador = Trabajador.objects.get(curp="CUEN000101HVZNTA01")

        self.assertIsNotNone(trabajador.usuario_id)

        usuario = trabajador.usuario

        self.assertEqual(
            usuario.username,
            "daniel.vazquez",
        )

        self.assertTrue(usuario.is_active)

        self.assertFalse(usuario.is_staff)

        perfil = PerfilUsuarioSistema.objects.get(usuario=usuario)

        self.assertEqual(
            perfil.trabajador_id,
            trabajador.pk,
        )

        self.assertEqual(
            perfil.rol_id,
            self.rol.pk,
        )

        self.assertTrue(perfil.activo)

        self.assertTrue(perfil.debe_cambiar_password)

        self.assertEqual(
            trabajador.usuario_id,
            usuario.pk,
        )

        self.assertEqual(
            response.context["trabajador"].pk,
            trabajador.pk,
        )

        self.assertEqual(
            response.context["username"],
            "daniel.vazquez",
        )

        password_temporal = response.context["password_temporal"]

        self.assertTrue(password_temporal)

        self.assertTrue(usuario.check_password(password_temporal))

        self.assertContains(
            response,
            "daniel.vazquez",
        )

        self.assertContains(
            response,
            escape(password_temporal),
        )

    def test_alta_desde_induccion_precarga_y_vincula_sin_duplicar(self):
        induccion = self.crear_induccion()
        url = (
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion.pk}"
        )

        formulario = self.client.get(url)
        self.assertEqual(formulario.status_code, 200)
        self.assertEqual(formulario.context["induccion_origen"].pk, induccion.pk)
        self.assertEqual(formulario.context["form"].initial["area"], self.area)
        self.assertEqual(formulario.context["form"].initial["puesto"], self.puesto)
        self.assertNotIn("fecha_ingreso", formulario.context["form"].initial)

        datos = self.datos_trabajador()
        datos["fecha_ingreso"] = "2026-09-20"
        datos["induccion"] = str(induccion.pk)
        respuesta = self.client.post(url, datos)
        self.assertTemplateUsed(
            respuesta,
            "recursos_humanos/trabajadores/credenciales.html",
        )
        induccion.refresh_from_db()
        self.assertIsNotNone(induccion.trabajador_id)
        self.assertEqual(
            induccion.trabajador.curp,
            "CUEN000101HVZNTA01",
        )
        self.assertEqual(
            induccion.trabajador.fecha_ingreso,
            date(2026, 9, 20),
        )

        total_trabajadores = Trabajador.objects.count()
        repeticion = self.client.post(
            url,
            {
                **self.datos_trabajador(
                    curp="CUEN000101HVZNTA02",
                    rfc="CUEN000101ABD",
                ),
                "induccion": str(induccion.pk),
            },
        )
        self.assertEqual(repeticion.status_code, 302)
        self.assertEqual(Trabajador.objects.count(), total_trabajadores)

    def test_induccion_cancelada_no_inicia_alta(self):
        from apps.reglamento.models import ChecklistInduccion

        induccion = self.crear_induccion()
        induccion.estado = ChecklistInduccion.EstadoChecklist.CANCELADO
        induccion.save(update_fields=["estado", "actualizado_en"])

        response = self.client.get(
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion.pk}"
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Trabajador.objects.exists())

    def test_induccion_inactiva_no_inicia_alta(self):
        induccion = self.crear_induccion()
        induccion.activo = False
        induccion.save(update_fields=["activo", "actualizado_en"])

        response = self.client.get(
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion.pk}"
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Trabajador.objects.exists())

    def test_induccion_ya_vinculada_no_ofrece_una_nueva_alta(self):
        induccion = self.crear_induccion()
        url = (
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion.pk}"
        )
        datos = self.datos_trabajador()
        datos["induccion"] = str(induccion.pk)
        self.client.post(url, datos)
        induccion.refresh_from_db()

        response = self.client.get(url)

        self.assertEqual(response.status_code, 302)
        self.assertIn(
            f"/recursos-humanos/trabajadores/{induccion.trabajador_id}/",
            response.url,
        )
        self.assertEqual(Trabajador.objects.count(), 1)

    def test_post_no_puede_cambiar_la_induccion_del_get(self):
        induccion_get = self.crear_induccion()
        induccion_post = self.crear_induccion(
            nombre_persona="Otra Persona Inducción",
        )
        url = (
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion_get.pk}"
        )
        datos = self.datos_trabajador()
        datos["induccion"] = str(induccion_post.pk)

        response = self.client.post(url, datos)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "recursos_humanos/trabajadores/form.html",
        )
        self.assertContains(response, "La referencia de inducción cambió")
        self.assertFalse(Trabajador.objects.exists())
        induccion_get.refresh_from_db()
        induccion_post.refresh_from_db()
        self.assertIsNone(induccion_get.trabajador_id)
        self.assertIsNone(induccion_post.trabajador_id)

    def test_fallo_en_cuenta_revierte_trabajador_y_vinculo_de_induccion(self):
        induccion = self.crear_induccion()
        url = (
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion.pk}"
        )
        datos = self.datos_trabajador()
        datos["induccion"] = str(induccion.pk)

        with patch(
            "apps.recursos_humanos.views.crear_cuenta_trabajador",
            side_effect=ValidationError("Fallo de negocio controlado"),
        ):
            response = self.client.post(url, datos)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Fallo de negocio controlado")
        self.assertFalse(Trabajador.objects.exists())
        induccion.refresh_from_db()
        self.assertIsNone(induccion.trabajador_id)

    def test_conflicto_de_integridad_revierte_alta_desde_induccion(self):
        from django.db import IntegrityError

        induccion = self.crear_induccion()
        url = (
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion.pk}"
        )
        datos = self.datos_trabajador()
        datos["induccion"] = str(induccion.pk)

        with patch(
            "apps.recursos_humanos.views.crear_cuenta_trabajador",
            side_effect=IntegrityError("conflicto concurrente simulado"),
        ):
            response = self.client.post(url, datos)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "existe un conflicto de identidad o de cuenta")
        self.assertFalse(Trabajador.objects.exists())
        induccion.refresh_from_db()
        self.assertIsNone(induccion.trabajador_id)

    def test_usuario_sin_permiso_rrhh_crear_no_abre_alta_desde_induccion(self):
        induccion = self.crear_induccion()
        usuario_sin_permiso = get_user_model().objects.create_user(
            username="rrhh-sin-crear",
            password="Temporal123!",
        )
        PerfilUsuarioSistema.objects.create(usuario=usuario_sin_permiso)
        self.client.force_login(usuario_sin_permiso)

        response = self.client.get(
            reverse("recursos_humanos:trabajador_create")
            + f"?induccion={induccion.pk}"
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Trabajador.objects.exists())

    def test_si_no_existe_rol_revierte_toda_el_alta(self):
        area_sin_rol = Area.objects.create(
            nombre="Área integración sin rol",
            area_sistema="AREA_SIN_ROL",
        )

        trabajadores_antes = Trabajador.objects.count()

        usuarios_antes = get_user_model().objects.count()

        perfiles_antes = PerfilUsuarioSistema.objects.count()

        url = reverse("recursos_humanos:trabajador_create")

        response = self.client.post(
            url,
            data=self.datos_trabajador(
                area=area_sin_rol,
                curp="FALL000101HVZNTA02",
                rfc="FALL000101ABC",
            ),
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertTemplateUsed(
            response,
            "recursos_humanos/trabajadores/form.html",
        )

        self.assertEqual(
            Trabajador.objects.count(),
            trabajadores_antes,
        )

        self.assertEqual(
            get_user_model().objects.count(),
            usuarios_antes,
        )

        self.assertEqual(
            PerfilUsuarioSistema.objects.count(),
            perfiles_antes,
        )

        self.assertFalse(Trabajador.objects.filter(curp="FALL000101HVZNTA02").exists())

        self.assertContains(
            response,
            "No existe un rol activo",
        )


class InfonavitServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="rh-infonavit", password="prueba", email="rh@example.com"
        )
        area = Area.objects.create(nombre="Área Infonavit")
        puesto = Puesto.objects.create(nombre="Puesto Infonavit")
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA",
            apellido_paterno="INFONAVIT",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="CURPINFONAVIT0001X",
            rfc="RFCINFONAV001",
            area=area,
            puesto=puesto,
            salario_real_diario="500.00",
            tiene_credito_infonavit=True,
            numero_credito_infonavit="1234567890",
        )

    def test_declaracion_crea_un_solo_expediente(self):
        credito, creado = sincronizar_declaracion_trabajador(self.trabajador)
        repetido, creado_repetido = sincronizar_declaracion_trabajador(self.trabajador)
        self.assertTrue(creado)
        self.assertFalse(creado_repetido)
        self.assertEqual(credito.pk, repetido.pk)
        self.assertEqual(credito.estado, CreditoInfonavit.Estado.DECLARADO)

    def test_retencion_requiere_verificacion_y_actualiza_dato_compatible(self):
        credito, _ = sincronizar_declaracion_trabajador(self.trabajador)
        with self.assertRaisesMessage(ValidationError, "verificarse en el portal"):
            registrar_aviso_infonavit(
                credito=credito,
                usuario=self.usuario,
                datos=self._datos_retencion(),
            )

        verificar_credito_infonavit(
            credito=credito,
            numero_credito="1234567890",
            fecha_verificacion=timezone.localdate(),
            usuario=self.usuario,
        )
        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=self._datos_retencion(),
        )
        credito.refresh_from_db()
        self.trabajador.refresh_from_db()
        self.assertEqual(aviso.estado, AvisoInfonavit.Estado.VIGENTE)
        self.assertEqual(credito.estado, CreditoInfonavit.Estado.ACTIVO)
        self.assertEqual(self.trabajador.descuento_infonavit, aviso.descuento_quincenal)

    def test_suspension_conserva_historial_y_limpia_descuento_actual(self):
        credito, _ = sincronizar_declaracion_trabajador(self.trabajador)
        verificar_credito_infonavit(
            credito=credito,
            numero_credito="1234567890",
            fecha_verificacion=timezone.localdate(),
            usuario=self.usuario,
        )
        retencion = registrar_aviso_infonavit(
            credito=credito, usuario=self.usuario, datos=self._datos_retencion()
        )
        suspension = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos={
                "tipo": AvisoInfonavit.Tipo.SUSPENSION,
                "fecha_aviso": timezone.localdate(),
                "fecha_inicio_aplicacion": timezone.localdate(),
                "archivo": "recursos_humanos/infonavit/avisos/suspension.pdf",
                "cuota_aviso": None,
                "periodicidad": None,
                "numero_descuentos": None,
                "descuento_quincenal": None,
                "observaciones": "",
            },
        )
        retencion.refresh_from_db()
        credito.refresh_from_db()
        self.trabajador.refresh_from_db()
        self.assertEqual(retencion.estado, AvisoInfonavit.Estado.SUSTITUIDO)
        self.assertEqual(suspension.estado, AvisoInfonavit.Estado.VIGENTE)
        self.assertEqual(credito.estado, CreditoInfonavit.Estado.SUSPENDIDO)
        self.assertIsNone(self.trabajador.descuento_infonavit)

    def _credito_verificado(self):
        credito, _ = sincronizar_declaracion_trabajador(self.trabajador)

        verificar_credito_infonavit(
            credito=credito,
            numero_credito="1234567890",
            fecha_verificacion=date(2026, 9, 1),
            usuario=self.usuario,
        )

        credito.refresh_from_db()

        return credito

    def test_retencion_genera_calendario_quincenal(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 1),
                "fecha_inicio_aplicacion": date(2026, 9, 1),
                "numero_descuentos": 6,
                "descuento_quincenal": "500.00",
                "cuota_aviso": "3000.00",
            }
        )

        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        descuentos = list(aviso.descuentos_programados.order_by("numero_parcialidad"))

        self.assertEqual(
            len(descuentos),
            6,
        )

        self.assertEqual(
            [d.numero_parcialidad for d in descuentos],
            [1, 2, 3, 4, 5, 6],
        )

        self.assertEqual(
            [d.fecha_programada for d in descuentos],
            [
                date(2026, 9, 15),
                date(2026, 9, 30),
                date(2026, 10, 15),
                date(2026, 10, 31),
                date(2026, 11, 15),
                date(2026, 11, 30),
            ],
        )

        self.assertTrue(
            all(
                d.estado == DescuentoProgramadoInfonavit.Estado.PENDIENTE
                for d in descuentos
            )
        )

        self.assertTrue(all(d.importe == 500 for d in descuentos))

    def test_regenerar_calendario_no_duplica_descuentos(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 1),
                "fecha_inicio_aplicacion": date(2026, 9, 1),
                "numero_descuentos": 4,
                "descuento_quincenal": "1000.00",
                "cuota_aviso": "4000.00",
            }
        )

        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        self.assertEqual(
            aviso.descuentos_programados.count(),
            4,
        )

        generar_calendario_descuentos(aviso)

        self.assertEqual(
            aviso.descuentos_programados.count(),
            4,
        )

    def test_confirmar_descuento_y_bloquear_segunda_confirmacion(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 1),
                "fecha_inicio_aplicacion": date(2026, 9, 1),
                "numero_descuentos": 2,
                "descuento_quincenal": "500.00",
                "cuota_aviso": "1000.00",
            }
        )

        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        descuento = aviso.descuentos_programados.get(numero_parcialidad=1)

        confirmar_descuento_programado(
            descuento=descuento,
            usuario=self.usuario,
            observaciones="Capturado en nómina.",
        )

        descuento.refresh_from_db()

        self.assertEqual(
            descuento.estado,
            DescuentoProgramadoInfonavit.Estado.CONFIRMADO,
        )

        self.assertEqual(
            descuento.gestionado_por,
            self.usuario,
        )

        self.assertIsNotNone(descuento.gestionado_en)

        with self.assertRaisesMessage(
            ValidationError,
            "Solo se puede confirmar un descuento pendiente.",
        ):
            confirmar_descuento_programado(
                descuento=descuento,
                usuario=self.usuario,
            )

    def test_omitir_descuento_requiere_observacion(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 1),
                "fecha_inicio_aplicacion": date(2026, 9, 1),
                "numero_descuentos": 2,
                "descuento_quincenal": "500.00",
                "cuota_aviso": "1000.00",
            }
        )

        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        descuento = aviso.descuentos_programados.get(numero_parcialidad=1)

        with self.assertRaisesMessage(
            ValidationError,
            "Debes indicar por qué se omitió el descuento.",
        ):
            omitir_descuento_programado(
                descuento=descuento,
                usuario=self.usuario,
                observaciones="",
            )

        omitir_descuento_programado(
            descuento=descuento,
            usuario=self.usuario,
            observaciones=("No se procesó en la nómina correspondiente."),
        )

        descuento.refresh_from_db()

        self.assertEqual(
            descuento.estado,
            DescuentoProgramadoInfonavit.Estado.OMITIDO,
        )

    def test_modificacion_conserva_confirmados_y_reemplaza_futuros(self):
        credito = self._credito_verificado()

        datos_retencion = self._datos_retencion()
        datos_retencion.update(
            {
                "fecha_aviso": date(2026, 9, 1),
                "fecha_inicio_aplicacion": date(2026, 9, 1),
                "numero_descuentos": 6,
                "descuento_quincenal": "500.00",
                "cuota_aviso": "3000.00",
            }
        )

        retencion = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos_retencion,
        )

        parcialidad_1 = retencion.descuentos_programados.get(numero_parcialidad=1)

        parcialidad_2 = retencion.descuentos_programados.get(numero_parcialidad=2)

        with patch(
            "apps.recursos_humanos.services.infonavit_service.timezone.localdate",
            return_value=date(2026, 9, 30),
        ):
            confirmar_descuento_programado(
                descuento=parcialidad_1,
                usuario=self.usuario,
            )

            confirmar_descuento_programado(
                descuento=parcialidad_2,
                usuario=self.usuario,
            )

        modificacion = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos={
                "tipo": AvisoInfonavit.Tipo.MODIFICACION,
                "fecha_aviso": date(2026, 10, 1),
                "fecha_inicio_aplicacion": date(2026, 10, 1),
                "archivo": ("recursos_humanos/infonavit/" "avisos/modificacion.pdf"),
                "cuota_aviso": "4800.00",
                "periodicidad": (AvisoInfonavit.Periodicidad.QUINCENAL),
                "numero_descuentos": 4,
                "descuento_quincenal": "1200.00",
                "observaciones": "",
            },
        )

        retencion.refresh_from_db()

        self.assertEqual(
            retencion.estado,
            AvisoInfonavit.Estado.SUSTITUIDO,
        )

        estados_anteriores = list(
            retencion.descuentos_programados.order_by("numero_parcialidad").values_list(
                "estado",
                flat=True,
            )
        )

        self.assertEqual(
            estados_anteriores,
            [
                DescuentoProgramadoInfonavit.Estado.CONFIRMADO,
                DescuentoProgramadoInfonavit.Estado.CONFIRMADO,
                DescuentoProgramadoInfonavit.Estado.CANCELADO,
                DescuentoProgramadoInfonavit.Estado.CANCELADO,
                DescuentoProgramadoInfonavit.Estado.CANCELADO,
                DescuentoProgramadoInfonavit.Estado.CANCELADO,
            ],
        )

        nuevas_fechas = list(
            modificacion.descuentos_programados.order_by(
                "numero_parcialidad"
            ).values_list(
                "fecha_programada",
                flat=True,
            )
        )

        self.assertEqual(
            nuevas_fechas,
            [
                date(2026, 10, 15),
                date(2026, 10, 31),
                date(2026, 11, 15),
                date(2026, 11, 30),
            ],
        )

    def test_suspension_cancela_pendientes_y_no_genera_calendario(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 1),
                "fecha_inicio_aplicacion": date(2026, 9, 1),
                "numero_descuentos": 4,
                "descuento_quincenal": "500.00",
                "cuota_aviso": "2000.00",
            }
        )

        retencion = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        primer_descuento = retencion.descuentos_programados.get(numero_parcialidad=1)

        confirmar_descuento_programado(
            descuento=primer_descuento,
            usuario=self.usuario,
        )

        suspension = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos={
                "tipo": AvisoInfonavit.Tipo.SUSPENSION,
                "fecha_aviso": date(2026, 9, 16),
                "fecha_inicio_aplicacion": date(2026, 9, 16),
                "archivo": ("recursos_humanos/infonavit/" "avisos/suspension.pdf"),
                "cuota_aviso": None,
                "periodicidad": None,
                "numero_descuentos": None,
                "descuento_quincenal": None,
                "observaciones": "",
            },
        )

        retencion.refresh_from_db()
        credito.refresh_from_db()
        self.trabajador.refresh_from_db()

        self.assertEqual(
            retencion.estado,
            AvisoInfonavit.Estado.SUSTITUIDO,
        )

        self.assertEqual(
            credito.estado,
            CreditoInfonavit.Estado.SUSPENDIDO,
        )

        self.assertIsNone(self.trabajador.descuento_infonavit)

        self.assertEqual(
            suspension.descuentos_programados.count(),
            0,
        )

        estados = list(
            retencion.descuentos_programados.order_by("numero_parcialidad").values_list(
                "estado",
                flat=True,
            )
        )

        self.assertEqual(
            estados,
            [
                DescuentoProgramadoInfonavit.Estado.CONFIRMADO,
                DescuentoProgramadoInfonavit.Estado.CANCELADO,
                DescuentoProgramadoInfonavit.Estado.CANCELADO,
                DescuentoProgramadoInfonavit.Estado.CANCELADO,
            ],
        )

    def test_no_permite_confirmar_ni_omitir_parcialidad_futura(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 15),
                "fecha_inicio_aplicacion": date(2026, 9, 30),
                "numero_descuentos": 1,
                "descuento_quincenal": "500.00",
                "cuota_aviso": "500.00",
            }
        )

        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        descuento = aviso.descuentos_programados.get(numero_parcialidad=1)

        with patch(
            "apps.recursos_humanos.services.infonavit_service.timezone.localdate",
            return_value=date(2026, 9, 15),
        ):
            with self.assertRaisesMessage(
                ValidationError,
                "todavía no puede confirmarse",
            ):
                confirmar_descuento_programado(
                    descuento=descuento,
                    usuario=self.usuario,
                )

            with self.assertRaisesMessage(
                ValidationError,
                "todavía no puede marcarse como omitida",
            ):
                omitir_descuento_programado(
                    descuento=descuento,
                    usuario=self.usuario,
                    observaciones="Prueba de fecha futura.",
                )

        descuento.refresh_from_db()

        self.assertEqual(
            descuento.estado,
            DescuentoProgramadoInfonavit.Estado.PENDIENTE,
        )

    def test_notificacion_infonavit_no_duplica_y_escala_por_fecha(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 15),
                "fecha_inicio_aplicacion": date(2026, 9, 30),
                "numero_descuentos": 1,
                "descuento_quincenal": "1057.50",
                "cuota_aviso": "1057.50",
            }
        )

        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        descuento = aviso.descuentos_programados.get(numero_parcialidad=1)

        # ------------------------------------------------------
        # 4 días antes: todavía NO debe existir notificación
        # ------------------------------------------------------

        sincronizar_notificaciones_descuentos_infonavit(
            hoy=date(2026, 9, 26),
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo="DescuentoProgramadoInfonavit",
                referencia_id=descuento.pk,
            ).count(),
            0,
        )

        # ------------------------------------------------------
        # 3 días antes: crea UNA notificación preventiva
        # ------------------------------------------------------

        sincronizar_notificaciones_descuentos_infonavit(
            hoy=date(2026, 9, 27),
        )

        notificaciones = NotificacionSistema.objects.filter(
            referencia_modelo="DescuentoProgramadoInfonavit",
            referencia_id=descuento.pk,
        )

        self.assertEqual(
            notificaciones.count(),
            1,
        )

        notificacion = notificaciones.get()

        self.assertEqual(
            notificacion.titulo,
            "Próximo descuento Infonavit",
        )

        self.assertTrue(notificacion.activo)

        # ------------------------------------------------------
        # Volver a sincronizar NO debe duplicarla
        # ------------------------------------------------------

        sincronizar_notificaciones_descuentos_infonavit(
            hoy=date(2026, 9, 27),
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo="DescuentoProgramadoInfonavit",
                referencia_id=descuento.pk,
            ).count(),
            1,
        )

        # ------------------------------------------------------
        # Día programado: reutiliza la misma y escala a HOY
        # ------------------------------------------------------

        sincronizar_notificaciones_descuentos_infonavit(
            hoy=date(2026, 9, 30),
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo="DescuentoProgramadoInfonavit",
                referencia_id=descuento.pk,
            ).count(),
            1,
        )

        notificacion.refresh_from_db()

        self.assertEqual(
            notificacion.titulo,
            "Descuento Infonavit para hoy",
        )

        # ------------------------------------------------------
        # Día siguiente: la misma pasa a VENCIDA
        # ------------------------------------------------------

        sincronizar_notificaciones_descuentos_infonavit(
            hoy=date(2026, 10, 1),
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo="DescuentoProgramadoInfonavit",
                referencia_id=descuento.pk,
            ).count(),
            1,
        )

        notificacion.refresh_from_db()

        self.assertEqual(
            notificacion.titulo,
            "Descuento Infonavit vencido",
        )

        self.assertTrue(notificacion.activo)

    def test_notificacion_infonavit_se_desactiva_al_confirmar(self):
        credito = self._credito_verificado()

        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 15),
                "fecha_inicio_aplicacion": date(2026, 9, 30),
                "numero_descuentos": 1,
                "descuento_quincenal": "1057.50",
                "cuota_aviso": "1057.50",
            }
        )

        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )

        descuento = aviso.descuentos_programados.get(numero_parcialidad=1)

        sincronizar_notificaciones_descuentos_infonavit(
            hoy=date(2026, 9, 30),
        )

        notificacion = NotificacionSistema.objects.get(
            referencia_modelo="DescuentoProgramadoInfonavit",
            referencia_id=descuento.pk,
        )

        self.assertTrue(notificacion.activo)

        # Simulamos que ya llegó la fecha para que el backend
        # permita confirmar la parcialidad.
        with patch(
            "apps.recursos_humanos.services.infonavit_service.timezone.localdate",
            return_value=date(2026, 9, 30),
        ):
            confirmar_descuento_programado(
                descuento=descuento,
                usuario=self.usuario,
            )

        descuento.refresh_from_db()

        self.assertEqual(
            descuento.estado,
            DescuentoProgramadoInfonavit.Estado.CONFIRMADO,
        )

        notificacion.refresh_from_db()
        self.assertFalse(notificacion.activo)

        # La siguiente sincronización no debe crear otra alerta.
        sincronizar_notificaciones_descuentos_infonavit(
            hoy=date(2026, 9, 30),
        )

        notificacion.refresh_from_db()

        self.assertFalse(notificacion.activo)

        # Y tampoco debe crear otra.
        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo="DescuentoProgramadoInfonavit",
                referencia_id=descuento.pk,
            ).count(),
            1,
        )

    def test_modelo_rechaza_estado_resuelto_sin_datos_de_gestion(self):
        credito = self._credito_verificado()
        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=self._datos_retencion(),
        )
        descuento = aviso.descuentos_programados.first()
        descuento.estado = DescuentoProgramadoInfonavit.Estado.CONFIRMADO
        with self.assertRaises(ValidationError):
            descuento.full_clean()

    def test_comando_sincroniza_alertas_sin_duplicarlas(self):
        credito = self._credito_verificado()
        datos = self._datos_retencion()
        datos.update(
            {
                "fecha_aviso": date(2026, 9, 15),
                "fecha_inicio_aplicacion": date(2026, 9, 30),
                "numero_descuentos": 1,
                "cuota_aviso": "500.00",
                "descuento_quincenal": "500.00",
            }
        )
        aviso = registrar_aviso_infonavit(
            credito=credito,
            usuario=self.usuario,
            datos=datos,
        )
        call_command("sincronizar_infonavit", fecha="2026-09-27")
        call_command("sincronizar_infonavit", fecha="2026-09-27")
        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo="DescuentoProgramadoInfonavit",
                referencia_id=aviso.descuentos_programados.get().pk,
            ).count(),
            1,
        )

    @staticmethod
    def _datos_retencion():
        hoy = timezone.localdate()
        return {
            "tipo": AvisoInfonavit.Tipo.RETENCION,
            "fecha_aviso": hoy,
            "fecha_inicio_aplicacion": hoy,
            "archivo": "recursos_humanos/infonavit/avisos/retencion.pdf",
            "cuota_aviso": "4000.00",
            "periodicidad": AvisoInfonavit.Periodicidad.BIMESTRAL,
            "numero_descuentos": 4,
            "descuento_quincenal": "1000.00",
            "observaciones": "",
        }


class LicenciaConducirTrabajadorTests(TestCase):

    def setUp(self):
        self.area_choferes = Area.objects.create(
            nombre="Choferes",
            area_sistema="CHOFERES",
        )
        self.area_ventas = Area.objects.create(
            nombre="Ventas prueba licencia",
            area_sistema="VENTAS",
        )

        self.puesto_operativo = Puesto.objects.create(
            nombre="Operativo prueba licencia",
            jerarquia_sistema="OPERATIVO_AREA",
        )
        self.puesto_auxiliar = Puesto.objects.create(
            nombre="Auxiliar prueba licencia",
            jerarquia_sistema="AUXILIAR_AREA",
        )

    def crear_trabajador(
        self,
        *,
        area,
        puesto,
        tiene_licencia_conducir=False,
        curp="VARD900101MVZRRL01",
        rfc="VARD900101AB1",
    ):
        return Trabajador(
            nombre="Daniela",
            apellido_paterno="Vargas",
            apellido_materno="Ruiz",
            sexo=Trabajador.Sexo.FEMENINO,
            curp=curp,
            rfc=rfc,
            area=area,
            puesto=puesto,
            salario_real_diario="500.00",
            tiene_licencia_conducir=tiene_licencia_conducir,
        )

    def test_chofer_operativo_requiere_manifestar_licencia(self):
        trabajador = self.crear_trabajador(
            area=self.area_choferes,
            puesto=self.puesto_operativo,
            tiene_licencia_conducir=False,
        )

        with self.assertRaises(ValidationError) as contexto:
            trabajador.save()

        self.assertIn(
            "tiene_licencia_conducir",
            contexto.exception.message_dict,
        )

    def test_chofer_con_licencia_la_tiene_como_documento_obligatorio(self):
        trabajador = self.crear_trabajador(
            area=self.area_choferes,
            puesto=self.puesto_operativo,
            tiene_licencia_conducir=True,
        )
        trabajador.save()

        estado = obtener_estado_expediente_completo(trabajador)

        obligatorios = {
            item["clave"]: item for item in estado["documentos_obligatorios"]
        }

        clave_licencia = DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR

        self.assertIn(clave_licencia, obligatorios)
        self.assertTrue(obligatorios[clave_licencia]["requerido"])
        self.assertFalse(obligatorios[clave_licencia]["cargado"])
        self.assertIn(
            "Licencia de conducir",
            estado["faltantes"],
        )

    def test_trabajador_normal_sin_licencia_no_muestra_documento(self):
        trabajador = self.crear_trabajador(
            area=self.area_ventas,
            puesto=self.puesto_auxiliar,
            tiene_licencia_conducir=False,
        )
        trabajador.save()

        estado = obtener_estado_expediente_completo(trabajador)

        claves = {
            item["clave"]
            for item in (
                estado["documentos_obligatorios"] + estado["documentos_opcionales"]
            )
        }

        self.assertNotIn(
            DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
            claves,
        )

    def test_trabajador_normal_con_licencia_la_muestra_como_opcional(self):
        trabajador = self.crear_trabajador(
            area=self.area_ventas,
            puesto=self.puesto_auxiliar,
            tiene_licencia_conducir=True,
        )
        trabajador.save()

        estado = obtener_estado_expediente_completo(trabajador)

        opcionales = {item["clave"]: item for item in estado["documentos_opcionales"]}

        clave_licencia = DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR

        self.assertIn(clave_licencia, opcionales)
        self.assertFalse(opcionales[clave_licencia]["requerido"])
        self.assertNotIn(
            "Licencia de conducir",
            estado["faltantes"],
        )

    def test_reporte_considera_licencia_faltante_para_chofer(self):
        trabajador = self.crear_trabajador(
            area=self.area_choferes,
            puesto=self.puesto_operativo,
            tiene_licencia_conducir=True,
        )
        trabajador.save()

        estado = obtener_estado_documental_trabajador(trabajador)

        clave_licencia = DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR

        self.assertIn(
            clave_licencia,
            estado["documentos_requeridos"],
        )
        self.assertIn(
            "Licencia de conducir",
            estado["documentos_faltantes"],
        )
        self.assertFalse(estado["estado_por_documento"][clave_licencia]["cargado"])


class AlertasVencimientoDocumentosTests(TestCase):

    def setUp(self):
        self.fecha_base = date(2026, 9, 17)

        self.area = Area.objects.create(
            nombre="Área pruebas alertas documentales",
            area_sistema="VENTAS",
        )

        self.puesto = Puesto.objects.create(
            nombre="Puesto pruebas alertas documentales",
            jerarquia_sistema="AUXILIAR_AREA",
        )

        User = get_user_model()

        self.usuario = User.objects.create_user(
            username="trabajador.alertas",
            password="Temporal123!",
        )

        self.trabajador = Trabajador.objects.create(
            nombre="Daniela",
            apellido_paterno="Vargas",
            apellido_materno="Ruiz",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="VARD900101MVZRRL01",
            rfc="VARD900101AB1",
            area=self.area,
            puesto=self.puesto,
            salario_real_diario="500.00",
            usuario=self.usuario,
        )

    def crear_documento(
        self,
        tipo,
        *,
        fecha_documento=None,
        fecha_vencimiento=None,
        nombre="Documento de prueba",
    ):
        return DocumentoTrabajador.objects.create(
            trabajador=self.trabajador,
            tipo_documento=tipo,
            nombre=nombre,
            archivo="pruebas/documento.pdf",
            fecha_documento=fecha_documento,
            fecha_vencimiento=fecha_vencimiento,
            activo=True,
        )

    def test_documento_a_61_dias_no_genera_alerta(self):
        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.INE,
            fecha_vencimiento=(self.fecha_base + timedelta(days=61)),
        )

        creadas = sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        self.assertEqual(creadas, 0)

        self.assertFalse(
            NotificacionSistema.objects.filter(
                referencia_id=documento.id,
                referencia_modelo__startswith=("DocumentoTrabajador:"),
            ).exists()
        )

    def test_documento_a_60_dias_notifica_rrhh_y_trabajador(self):
        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.INE,
            fecha_vencimiento=(self.fecha_base + timedelta(days=60)),
        )

        creadas = sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        self.assertEqual(creadas, 2)

        notificaciones = NotificacionSistema.objects.filter(
            referencia_id=documento.id,
            activo=True,
        )

        self.assertEqual(notificaciones.count(), 2)

        self.assertTrue(
            notificaciones.filter(
                modulo_destino=(NotificacionSistema.ModuloDestino.RRHH),
                usuario_destino__isnull=True,
            ).exists()
        )

        self.assertTrue(
            notificaciones.filter(
                modulo_destino=(NotificacionSistema.ModuloDestino.GENERAL),
                usuario_destino=self.usuario,
            ).exists()
        )

    def test_avanza_de_30_a_7_dias_sin_dejar_alerta_anterior_activa(self):
        fecha_vencimiento = self.fecha_base + timedelta(days=30)

        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.INE,
            fecha_vencimiento=fecha_vencimiento,
        )

        sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_id=documento.id,
                activo=True,
                referencia_modelo__endswith="30D",
            ).count(),
            2,
        )

        sincronizar_alerta_documento(
            documento,
            fecha_referencia=(fecha_vencimiento - timedelta(days=7)),
        )

        self.assertFalse(
            NotificacionSistema.objects.filter(
                referencia_id=documento.id,
                activo=True,
                referencia_modelo__endswith="30D",
            ).exists()
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_id=documento.id,
                activo=True,
                referencia_modelo__endswith="7D",
            ).count(),
            2,
        )

    def test_documento_vencido_genera_etapa_vencido(self):
        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
            fecha_vencimiento=(self.fecha_base - timedelta(days=1)),
        )

        sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_id=documento.id,
                activo=True,
                referencia_modelo__endswith="VENCIDO",
            ).count(),
            2,
        )

    def test_misma_etapa_no_duplica_notificaciones(self):
        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.INE,
            fecha_vencimiento=(self.fecha_base + timedelta(days=30)),
        )

        sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_id=documento.id,
            ).count(),
            2,
        )

    def test_notificacion_leida_no_reaparece_en_misma_etapa(self):
        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.INE,
            fecha_vencimiento=(self.fecha_base + timedelta(days=30)),
        )

        sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        notificacion_rrhh = NotificacionSistema.objects.get(
            referencia_id=documento.id,
            modulo_destino=(NotificacionSistema.ModuloDestino.RRHH),
        )

        notificacion_rrhh.marcar_como_leida()

        sincronizar_alerta_documento(
            documento,
            fecha_referencia=self.fecha_base,
        )

        notificacion_rrhh.refresh_from_db()

        self.assertTrue(notificacion_rrhh.leida)

        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_id=documento.id,
                modulo_destino=(NotificacionSistema.ModuloDestino.RRHH),
            ).count(),
            1,
        )

    def test_comprobante_domicilio_vence_a_seis_meses(self):
        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO,
            fecha_documento=date(2026, 9, 17),
        )

        self.assertEqual(
            obtener_fecha_limite_documento(documento),
            date(2027, 3, 17),
        )

    def test_examen_medico_se_renueva_a_doce_meses(self):
        documento = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.EXAMEN_MEDICO,
            fecha_documento=date(2026, 9, 17),
        )

        self.assertEqual(
            obtener_fecha_limite_documento(documento),
            date(2027, 9, 17),
        )

    def test_reemplazo_desactiva_alertas_del_documento_anterior(self):
        documento_anterior = self.crear_documento(
            DocumentoTrabajador.TipoDocumento.INE,
            fecha_vencimiento=(self.fecha_base + timedelta(days=30)),
        )

        sincronizar_alerta_documento(
            documento_anterior,
            fecha_referencia=self.fecha_base,
        )

        documento_nuevo = DocumentoTrabajador(
            trabajador=self.trabajador,
            tipo_documento=(DocumentoTrabajador.TipoDocumento.INE),
            nombre="INE renovada",
            archivo="pruebas/ine_renovada.pdf",
            fecha_vencimiento=date(2036, 9, 17),
        )

        guardar_documento_trabajador(
            documento=documento_nuevo,
            trabajador=self.trabajador,
        )

        documento_anterior.refresh_from_db()

        self.assertFalse(documento_anterior.activo)

        self.assertFalse(
            NotificacionSistema.objects.filter(
                referencia_id=documento_anterior.id,
                activo=True,
            ).exists()
        )

        self.assertTrue(documento_nuevo.activo)
