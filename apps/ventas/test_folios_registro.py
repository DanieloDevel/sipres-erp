from concurrent.futures import ThreadPoolExecutor
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.sistema.models import (
    EventoOperativo,
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.ventas.models import (
    Cliente,
    Cotizacion,
    ExpedienteServicio,
    HistorialFolioCotizacion,
    RegistroFolioCotizacion,
    SerieFolioCotizacion,
    SiteSurveyEntrada,
)
from apps.ventas.services.folios_cotizacion import (
    ConfiguracionFolioCotizacionInvalida,
    asignar_folio_cotizacion,
    cancelar_folio,
    confirmar_conciliacion_serie,
    consultar_disponibilidad,
    corregir_ancho_numerico_serie,
    diagnosticar_conciliacion_serie,
    registrar_folio_historico,
    reservar_folio_excel,
)


REGISTRO = {
    "COTIZACION_FOLIO_SERIE_CLAVE": "GDS_XAL",
}


@override_settings(**REGISTRO)
class RegistroFolioCotizacionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="folios-registro", password="prueba"
        )
        rol = RolSistema.objects.create(
            clave="VENTAS_FOLIOS_TEST",
            nombre="Ventas folios test",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=rol)
        cls.cliente = Cliente.objects.create(nombre_comercial="Cliente folios central")

    def setUp(self):
        self.serie = SerieFolioCotizacion.objects.create(
            clave="GDS_XAL",
            serie="GDS",
            sucursal="XAL",
            prefijo="GDS/XAL-",
            siguiente_consecutivo=10001,
            ultimo_consecutivo_protegido=10000,
            conciliada=True,
            confirmacion_administrativa=True,
            conciliada_en=timezone.now(),
            conciliada_por=self.usuario,
        )

    def expediente(self, numero=1):
        return ExpedienteServicio.objects.create(
            cliente=self.cliente,
            descripcion_solicitud=f"Servicio central {numero}",
            requiere_site_survey=False,
            site_survey_externo_id=f"SS-CENTRAL-{numero}",
            estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            cotizador_responsable=self.usuario,
        )

    def cotizacion_sin_guardar(self, numero=1):
        expediente = self.expediente(numero)
        return Cotizacion(
            expediente=expediente,
            cliente=self.cliente,
            asunto=f"Cotizacion central {numero}",
            creada_por=self.usuario,
        )

    def test_asignacion_sipres_crea_registro_utilizado(self):
        cotizacion = asignar_folio_cotizacion(
            self.cotizacion_sin_guardar(), usuario=self.usuario
        )
        registro = cotizacion.registro_folio
        self.assertEqual(cotizacion.folio, "GDS/XAL-10001")
        self.assertEqual(registro.estado, RegistroFolioCotizacion.Estado.UTILIZADO)
        self.assertEqual(registro.origen, RegistroFolioCotizacion.Origen.SIPRES)
        self.assertEqual(self.serie.__class__.objects.get(pk=self.serie.pk).siguiente_consecutivo, 10002)
        self.assertTrue(registro.historial.filter(accion="FOLIO_ASIGNADO_SIPRES").exists())

    @override_settings(COTIZACION_FOLIO_SERIE_CLAVE="")
    def test_unica_serie_operativa_se_resuelve_sin_interruptor(self):
        cotizacion = asignar_folio_cotizacion(
            self.cotizacion_sin_guardar(), usuario=self.usuario
        )
        self.assertEqual(cotizacion.folio, "GDS/XAL-10001")

    @override_settings(COTIZACION_FOLIO_SERIE_CLAVE="")
    def test_multiples_series_requieren_seleccion_inequivoca(self):
        SerieFolioCotizacion.objects.create(
            clave="OTRA_XAL", serie="OTRA", sucursal="XAL",
            prefijo="OTRA/XAL-", siguiente_consecutivo=20001,
            ultimo_consecutivo_protegido=20000, conciliada=True,
            confirmacion_administrativa=True, activa=True,
        )
        with self.assertRaises(ConfiguracionFolioCotizacionInvalida):
            asignar_folio_cotizacion(
                self.cotizacion_sin_guardar(), usuario=self.usuario
            )

    def test_reserva_excel_y_cancelacion_no_liberan_consecutivo(self):
        reserva = reservar_folio_excel(
            descripcion="Propuesta elaborada en Excel",
            cotizador=self.usuario,
            usuario=self.usuario,
        )
        self.assertEqual(reserva.folio, "GDS/XAL-10001")
        cancelar_folio(reserva.pk, usuario=self.usuario, observaciones="No continuara")
        siguiente = reservar_folio_excel(
            descripcion="Segunda propuesta Excel",
            cotizador=self.usuario,
            usuario=self.usuario,
        )
        self.assertEqual(siguiente.folio, "GDS/XAL-10002")
        reserva.refresh_from_db()
        self.assertEqual(reserva.estado, RegistroFolioCotizacion.Estado.CANCELADO)

    def test_historico_no_mueve_secuencia_y_es_idempotente(self):
        registro, creado = registrar_folio_historico(
            serie_clave=self.serie.clave,
            consecutivo=9900,
            descripcion="Historico libreta",
            origen=RegistroFolioCotizacion.Origen.EXCEL_MANUAL,
            estado=RegistroFolioCotizacion.Estado.UTILIZADO,
            usuario=self.usuario,
        )
        repetido, creado_repetido = registrar_folio_historico(
            serie_clave=self.serie.clave,
            consecutivo=9900,
            descripcion="Historico libreta",
            origen=RegistroFolioCotizacion.Origen.EXCEL_MANUAL,
            estado=RegistroFolioCotizacion.Estado.UTILIZADO,
            usuario=self.usuario,
        )
        self.assertTrue(creado)
        self.assertFalse(creado_repetido)
        self.assertEqual(registro.pk, repetido.pk)
        self.serie.refresh_from_db()
        self.assertEqual(self.serie.siguiente_consecutivo, 10001)

    def test_version_no_consume_folio_nuevo(self):
        base = asignar_folio_cotizacion(
            self.cotizacion_sin_guardar(), usuario=self.usuario
        )
        version = Cotizacion.objects.create(
            expediente=base.expediente,
            cliente=self.cliente,
            asunto=base.asunto,
            consecutivo=base.consecutivo,
            version=2,
            creada_por=self.usuario,
        )
        self.assertEqual(version.folio, "GDS/XAL-10001-V2")
        self.assertEqual(RegistroFolioCotizacion.objects.count(), 1)
        self.serie.refresh_from_db()
        self.assertEqual(self.serie.siguiente_consecutivo, 10002)

    def test_orm_directo_no_puede_omitir_servicio_central(self):
        with self.assertRaises(ConfiguracionFolioCotizacionInvalida) as contexto:
            Cotizacion.objects.create(
                expediente=self.expediente(),
                cliente=self.cliente,
                asunto="Intento directo",
                creada_por=self.usuario,
            )
        self.assertIn("registro central", str(contexto.exception))
        self.assertFalse(Cotizacion.objects.exists())

    def test_transaccion_revertida_no_consume_folio(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                asignar_folio_cotizacion(
                    self.cotizacion_sin_guardar(), usuario=self.usuario
                )
                raise RuntimeError("rollback intencional")
        self.assertFalse(Cotizacion.objects.exists())
        self.assertFalse(RegistroFolioCotizacion.objects.exists())
        self.serie.refresh_from_db()
        self.assertEqual(self.serie.siguiente_consecutivo, 10001)

    def test_disponibilidad_solo_con_serie_conciliada(self):
        self.assertEqual(
            consultar_disponibilidad()["siguiente_estimado"], "GDS/XAL-10001"
        )
        self.serie.delete()
        SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            siguiente_consecutivo=10001, conciliada=False,
        )
        self.assertFalse(consultar_disponibilidad()["disponible"])

    def test_correccion_a_cuatro_digitos_es_auditada_antes_de_operar(self):
        self.serie.delete()
        self.serie = SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=9841,
            ultimo_consecutivo_protegido=9840, conciliada=True,
            confirmacion_administrativa=True, conciliada_en=timezone.now(),
            activa=False,
            conciliada_por=self.usuario,
        )

        serie, modificada = corregir_ancho_numerico_serie(
            usuario=self.usuario,
            serie_clave=self.serie.clave,
            ancho_actual=5,
            ancho_nuevo=4,
            motivo="La libreta institucional usa cuatro dígitos.",
            confirmacion="GDS_XAL:5->4",
        )

        self.assertTrue(modificada)
        self.assertEqual(serie.ancho_numerico, 4)
        self.assertEqual(serie.formar_folio(9841), "GDS/XAL-9841")
        self.assertTrue(EventoOperativo.objects.filter(
            entidad_tipo="ventas.SerieFolioCotizacion",
            entidad_id=str(serie.pk),
            accion="FOLIO_SERIE_FORMATO_CORREGIDO",
        ).exists())

    def test_correccion_de_ancho_bloquea_si_registro_esta_habilitado(self):
        with self.assertRaises(ValidationError):
            corregir_ancho_numerico_serie(
                usuario=self.usuario,
                serie_clave=self.serie.clave,
                ancho_actual=5,
                ancho_nuevo=4,
                motivo="Intento con registro activo.",
                confirmacion="GDS_XAL:5->4",
            )

    def test_correccion_de_ancho_bloquea_si_ya_hay_folios_centrales(self):
        reservar_folio_excel(
            descripcion="Reserva previa",
            cotizador=self.usuario,
            usuario=self.usuario,
        )
        self.serie.activa = False
        self.serie.save(update_fields=["activa", "actualizado_en"])
        with self.assertRaises(ValidationError):
            corregir_ancho_numerico_serie(
                usuario=self.usuario,
                serie_clave=self.serie.clave,
                ancho_actual=5,
                ancho_nuevo=4,
                motivo="Intento posterior a una reserva.",
                confirmacion="GDS_XAL:5->4",
            )

    def test_comando_de_correccion_diagnostica_sin_escribir(self):
        self.serie.activa = False
        self.serie.save(update_fields=["activa", "actualizado_en"])
        salida = StringIO()
        call_command(
            "corregir_ancho_serie_folios",
            serie=self.serie.clave,
            ancho_actual=5,
            ancho_nuevo=4,
            stdout=salida,
        )
        self.serie.refresh_from_db()
        self.assertEqual(self.serie.ancho_numerico, 5)
        self.assertIn("APLICABLE=SI", salida.getvalue())
        self.assertIn("SOLO_DIAGNOSTICO=1", salida.getvalue())

    def test_comando_de_correccion_aplica_con_serie_inactiva(self):
        self.serie.activa = False
        self.serie.save(update_fields=["activa", "actualizado_en"])
        salida = StringIO()
        call_command(
            "corregir_ancho_serie_folios",
            serie=self.serie.clave,
            ancho_actual=5,
            ancho_nuevo=4,
            usuario_id=self.usuario.pk,
            motivo="Corrección de formato validada en prueba aislada.",
            confirmar="GDS_XAL:5->4",
            aplicar=True,
            stdout=salida,
        )
        self.serie.refresh_from_db()
        self.assertEqual(self.serie.ancho_numerico, 4)
        self.assertIn("RESULTADO=CORREGIDO", salida.getvalue())

    def test_confirmacion_administrativa_es_obligatoria(self):
        self.serie.delete()
        self.serie = SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            siguiente_consecutivo=10001, conciliada=True,
            ultimo_consecutivo_protegido=10000,
            confirmacion_administrativa=False,
        )
        self.assertFalse(consultar_disponibilidad()["disponible"])
        with self.assertRaises(ValidationError):
            confirmar_conciliacion_serie(
                usuario=self.usuario,
                serie_id=self.serie.pk,
                ultimo_consecutivo_protegido=10000,
                observaciones="Libreta física revisada",
                confirmacion=False,
                ancho_numerico=5,
            )

    def test_corte_protege_rango_y_asigna_desde_siguiente(self):
        self.serie.delete()
        self.serie = SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            ancho_numerico=5, siguiente_consecutivo=1,
        )
        confirmada, diagnostico = confirmar_conciliacion_serie(
            usuario=self.usuario,
            serie_id=self.serie.pk,
            ultimo_consecutivo_protegido=10020,
            observaciones="Cotejo controlado con libreta física",
            confirmacion=True,
            ancho_numerico=5,
        )
        self.assertEqual(confirmada.siguiente_consecutivo, 10021)
        self.assertFalse(diagnostico["bloquea_confirmacion"])
        reserva = reservar_folio_excel(
            descripcion="Primera posterior al corte",
            cotizador=self.usuario,
            usuario=self.usuario,
        )
        self.assertEqual(reserva.folio, "GDS/XAL-10021")

    def test_historico_conocido_dentro_del_corte_no_consume_secuencia(self):
        registro, creado = registrar_folio_historico(
            serie_clave=self.serie.clave,
            consecutivo=9999,
            descripcion="Evidencia de libreta",
            origen=RegistroFolioCotizacion.Origen.EXCEL_MANUAL,
            estado=RegistroFolioCotizacion.Estado.UTILIZADO,
            usuario=self.usuario,
        )
        self.assertTrue(creado)
        self.assertTrue(registro.es_historico)
        self.serie.refresh_from_db()
        self.assertEqual(self.serie.siguiente_consecutivo, 10001)
        with self.assertRaises(ValidationError):
            registrar_folio_historico(
                serie_clave=self.serie.clave,
                consecutivo=10001,
                descripcion="Fuera del corte",
                origen=RegistroFolioCotizacion.Origen.EXCEL_MANUAL,
                estado=RegistroFolioCotizacion.Estado.UTILIZADO,
                usuario=self.usuario,
            )

    def test_corte_no_puede_reducirse(self):
        with self.assertRaises(ValidationError):
            confirmar_conciliacion_serie(
                usuario=self.usuario,
                serie_id=self.serie.pk,
                ultimo_consecutivo_protegido=9999,
                observaciones="Intento de reducción",
                confirmacion=True,
                ancho_numerico=5,
            )

    def test_ampliacion_rechaza_reservas_existentes(self):
        reserva = reservar_folio_excel(
            descripcion="Reserva posterior",
            cotizador=self.usuario,
            usuario=self.usuario,
        )
        diagnostico = diagnosticar_conciliacion_serie(self.serie, reserva.consecutivo)
        self.assertTrue(diagnostico["bloquea_confirmacion"])
        with self.assertRaises(ValidationError):
            confirmar_conciliacion_serie(
                usuario=self.usuario,
                serie_id=self.serie.pk,
                ultimo_consecutivo_protegido=reserva.consecutivo,
                observaciones="Ampliación con una reserva existente",
                confirmacion=True,
                ancho_numerico=5,
            )

    def test_protecciones_orm_impiden_escrituras_masivas(self):
        with self.assertRaises(ValidationError):
            RegistroFolioCotizacion.objects.bulk_create([])
        with self.assertRaises(ValidationError):
            RegistroFolioCotizacion.objects.filter(pk=-1).update(estado="CANCELADO")

    def test_cotizacion_adicional_consume_folio_base_distinto(self):
        base = asignar_folio_cotizacion(
            self.cotizacion_sin_guardar(), usuario=self.usuario
        )
        self.client.force_login(self.usuario)
        response = self.client.post(
            reverse("ventas:cotizacion_adicional_crear", args=[base.pk])
        )
        self.assertEqual(response.status_code, 302)
        adicional = Cotizacion.objects.exclude(pk=base.pk).get()
        self.assertEqual(adicional.folio, "GDS/XAL-10002")
        self.assertEqual(adicional.tipo_cotizacion, Cotizacion.TipoCotizacion.ADICIONAL)

    def test_site_survey_crea_cotizacion_con_registro(self):
        expediente = self.expediente()
        site_survey = SiteSurveyEntrada.objects.create(
            sistema_origen="folios-registro",
            folio_externo="SS-FOLIO-CENTRAL",
            titulo_proyecto="Servicio desde Site Survey",
            cliente_nombre=self.cliente.nombre_comercial,
            cliente_direccion="Direccion sintetica",
            cliente_vinculado=self.cliente,
            expediente=expediente,
            fecha_revision=timezone.now(),
            estado=SiteSurveyEntrada.Estado.EXPEDIENTE_CREADO,
        )
        self.client.force_login(self.usuario)
        response = self.client.post(
            reverse("ventas:site_survey_crear_cotizacion", args=[site_survey.pk]),
            {
                "membrete": Cotizacion.Membrete.GDS,
                "tipo_formato": Cotizacion.TipoFormato.PUBLICO_GENERAL,
                "condicion_pago": Cotizacion.CondicionPago.ANTICIPO_70,
                "asunto": "Servicio Site Survey central",
                "fecha": "2026-10-28",
                "porcentaje_ganancia": "35.00",
                "tiempo_entrega": "Programado",
                "observaciones_internas": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        cotizacion = Cotizacion.objects.get()
        self.assertEqual(cotizacion.folio, "GDS/XAL-10001")
        self.assertTrue(hasattr(cotizacion, "registro_folio"))

    def test_diagnostico_es_solo_lectura_y_reporta_09841(self):
        registrar_folio_historico(
            serie_clave=self.serie.clave,
            consecutivo=9841,
            descripcion="Folio piloto",
            origen=RegistroFolioCotizacion.Origen.SIPRES,
            estado=RegistroFolioCotizacion.Estado.RESERVADO,
            usuario=self.usuario,
        )
        conteos = (
            SerieFolioCotizacion.objects.count(),
            RegistroFolioCotizacion.objects.count(),
            HistorialFolioCotizacion.objects.count(),
        )
        salida = StringIO()
        call_command(
            "diagnosticar_folios_cotizacion",
            serie=self.serie.clave,
            salida_json=True,
            stdout=salida,
        )
        self.assertIn('"registro_estado": "RESERVADO"', salida.getvalue())
        self.assertEqual(conteos, (
            SerieFolioCotizacion.objects.count(),
            RegistroFolioCotizacion.objects.count(),
            HistorialFolioCotizacion.objects.count(),
        ))


@override_settings(**REGISTRO)
class PermisoAdministrarFoliosTests(TestCase):
    def setUp(self):
        self.modulo, _ = ModuloSistema.objects.get_or_create(
            clave="VENTAS", defaults={"nombre": "Ventas"}
        )
        self.rol_principal = RolSistema.objects.create(
            clave="PRINCIPAL_SIN_FOLIOS",
            nombre="Principal sin folios",
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        self.rol_adicional = RolSistema.objects.create(
            clave="ADICIONAL_FOLIOS",
            nombre="Adicional folios",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        self.usuario = get_user_model().objects.create_user("admin-folios")
        self.perfil = PerfilUsuarioSistema.objects.create(
            usuario=self.usuario, rol=self.rol_principal
        )
        self.serie = SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            siguiente_consecutivo=10001, ultimo_consecutivo_protegido=10000,
            conciliada=True, confirmacion_administrativa=True,
        )

    def test_ver_no_permite_reservar(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil, modulo=self.modulo, puede_ver=True
        )
        with self.assertRaises(PermissionDenied):
            reservar_folio_excel(
                descripcion="No autorizado", cotizador=self.usuario, usuario=self.usuario
            )

    def test_rol_adicional_y_permiso_individual_son_efectivos(self):
        PermisoRolModulo.objects.create(
            rol=self.rol_adicional,
            modulo=self.modulo,
            puede_ver=True,
            puede_administrar_folios=True,
        )
        self.perfil.roles_adicionales.add(self.rol_adicional)
        reserva = reservar_folio_excel(
            descripcion="Autorizada por rol adicional",
            cotizador=self.usuario,
            usuario=self.usuario,
        )
        self.assertEqual(reserva.folio, "GDS/XAL-10001")

        otro = get_user_model().objects.create_user("individual-folios")
        perfil_otro = PerfilUsuarioSistema.objects.create(
            usuario=otro, rol=self.rol_principal
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfil_otro,
            modulo=self.modulo,
            puede_ver=True,
            puede_administrar_folios=True,
        )
        segunda = reservar_folio_excel(
            descripcion="Autorizada individual", cotizador=otro, usuario=otro
        )
        self.assertEqual(segunda.folio, "GDS/XAL-10002")


@override_settings(**REGISTRO)
class ConcurrenciaRegistroFoliosMariaDBTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        if connection.vendor != "mysql":
            self.skipTest("Requiere MariaDB/MySQL con conexiones independientes.")
        self.usuario = get_user_model().objects.create_superuser(
            username="folios-concurrentes", password="prueba"
        )
        self.cliente = Cliente.objects.create(nombre_comercial="Cliente concurrencia")
        SerieFolioCotizacion.objects.create(
            clave="GDS_XAL", serie="GDS", sucursal="XAL", prefijo="GDS/XAL-",
            siguiente_consecutivo=10001, ultimo_consecutivo_protegido=10000,
            conciliada=True, confirmacion_administrativa=True,
        )
        self.expedientes = [
            ExpedienteServicio.objects.create(
                cliente=self.cliente,
                descripcion_solicitud=f"Concurrente {numero}",
                requiere_site_survey=False,
                estado=ExpedienteServicio.EstadoExpediente.LISTO_PARA_COTIZAR,
            ) for numero in (1, 2)
        ]

    def _crear(self, expediente_id):
        close_old_connections()
        try:
            expediente = ExpedienteServicio.objects.get(pk=expediente_id)
            usuario = get_user_model().objects.get(pk=self.usuario.pk)
            cotizacion = asignar_folio_cotizacion(
                Cotizacion(
                    expediente=expediente,
                    cliente=expediente.cliente,
                    asunto="Concurrente registro",
                    creada_por=usuario,
                ),
                usuario=usuario,
            )
            return cotizacion.folio
        finally:
            close_old_connections()

    def test_dos_conexiones_asignan_folios_distintos(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            folios = list(executor.map(
                self._crear, [item.pk for item in self.expedientes]
            ))
        self.assertCountEqual(folios, ["GDS/XAL-10001", "GDS/XAL-10002"])
        self.assertEqual(RegistroFolioCotizacion.objects.count(), 2)
