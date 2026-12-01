import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.almacen.models import (
    ConclusionVisitaAlmacen,
    ParticipacionServicioAlmacen,
    PreparacionServicioAlmacen,
    ValeSalidaAlmacen,
)
from apps.finanzas.models import (
    ClasificacionFiscalCotizacion,
    ConfiguracionFiscalEmisor,
    EmisorFiscal,
    ExpedienteFacturacion,
    Prefactura,
    PrefacturaConcepto,
    LoteCatalogoSAT,
    RegistroCatalogoSATStaging,
)
from apps.finanzas.services.cotizaciones_facturables import (
    EstadoEvaluacionCotizacion,
    cotizaciones_para_seleccion_prefactura,
)
from apps.finanzas.services.prefacturas import (
    crear_prefactura_independiente,
    crear_prefactura_vinculada,
)
from apps.finanzas.services.preparacion_vinculada import (
    finalizar_preparacion,
    guardar_preparacion,
)
from apps.finanzas.services.clasificacion_fiscal import (
    aprobar_clasificacion,
    guardar_asignaciones,
)
from apps.finanzas.services.receptores import versionar_datos_fiscales_cliente
from apps.proyectos.models import AutorizacionFacturacionPostoperativa
from apps.proyectos.services.cierre_postoperativo import (
    candidatos_autorizacion_direccion,
    decidir_autorizacion_direccion,
    decidir_cierre_tecnico_direccion,
    decidir_revision_proyectos,
    reabrir_decision_direccion,
)
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.ventas.models import (
    ClaveSAT,
    Cliente,
    Cotizacion,
    CotizacionDetalle,
    ExpedienteServicio,
    RequisicionMaterialVenta,
    RevisionCotizacion,
    UnidadSAT,
)
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba


class PrefacturacionVinculadaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.proyectos = User.objects.create_user("proyectos-postop-test")
        self.direccion = User.objects.create_user("direccion-postop-test")
        self.facturador = User.objects.create_user("facturador-vinculado-test")
        self.sin_permiso = User.objects.create_user("sin-permiso-postop-test")

        self.area_proyectos = Area.objects.create(
            nombre="Proyectos postop TEST", area_sistema=RolSistema.AreaSistema.PROYECTOS
        )
        self.area_direccion = Area.objects.create(
            nombre="Dirección postop TEST", area_sistema=RolSistema.AreaSistema.DIRECCION
        )
        self.area_ventas = Area.objects.create(
            nombre="Ventas postop TEST", area_sistema=RolSistema.AreaSistema.VENTAS
        )
        roles = {
            self.proyectos: RolSistema.objects.create(
                clave="PROYECTOS_POSTOP_TEST", nombre="Proyectos postop test",
                area=RolSistema.AreaSistema.PROYECTOS,
                jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            self.direccion: RolSistema.objects.create(
                clave="DIRECCION_POSTOP_TEST", nombre="Dirección postop test",
                area=RolSistema.AreaSistema.DIRECCION,
                jerarquia=RolSistema.Jerarquia.JEFE_AREA,
            ),
            self.facturador: RolSistema.objects.create(
                clave="VENTAS_FACTURA_POSTOP_TEST", nombre="Ventas factura postop test",
                area=RolSistema.AreaSistema.VENTAS,
                jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
            self.sin_permiso: RolSistema.objects.create(
                clave="SIN_POSTOP_TEST", nombre="Sin postop test",
                area=RolSistema.AreaSistema.PROYECTOS,
                jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
            ),
        }
        areas = {
            self.proyectos: self.area_proyectos,
            self.direccion: self.area_direccion,
            self.facturador: self.area_ventas,
            self.sin_permiso: self.area_proyectos,
        }
        perfiles = {}
        for usuario, rol in roles.items():
            perfiles[usuario] = PerfilUsuarioSistema.objects.create(
                usuario=usuario, rol=rol, area=areas[usuario], activo=True
            )
        mod_proy = ModuloSistema.objects.create(clave="PROYECTOS", nombre="Proyectos")
        mod_dir = ModuloSistema.objects.create(clave="DIRECCION", nombre="Dirección")
        mod_fin = ModuloSistema.objects.create(clave="FINANZAS", nombre="Finanzas")
        PermisoUsuarioModulo.objects.create(
            perfil=perfiles[self.proyectos], modulo=mod_proy,
            puede_ver=True, puede_autorizar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfiles[self.direccion], modulo=mod_dir,
            puede_ver=True, puede_autorizar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=perfiles[self.facturador], modulo=mod_fin,
            puede_ver=True, puede_crear_prefactura=True, puede_editar_prefactura=True,
        )

        self.cliente = Cliente.objects.create(nombre_comercial="Cliente vinculado TEST")
        self.expediente = ExpedienteServicio.objects.create(
            cliente=self.cliente,
            cotizador_responsable=self.facturador,
            descripcion_solicitud="EXP-2026-00002 equivalente aislado",
        )
        self.cotizacion = crear_cotizacion_con_folio_prueba(
            cliente=self.cliente,
            expediente=self.expediente,
            asunto="GDS/XAL-09841 equivalente aislado",
        )
        self.clave_sat = ClaveSAT.objects.create(
            clave="43231500", descripcion="Servicio de prueba"
        )
        self.unidad_sat = UnidadSAT.objects.create(
            clave="E48", descripcion="Unidad de servicio"
        )
        self.lote_clave = LoteCatalogoSAT.objects.create(
            tipo=LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV,
            estado=LoteCatalogoSAT.Estado.PROMOVIDO,
            archivo="test/clave-prod-serv.xlsx", nombre_archivo="clave-prod-serv.xlsx",
            sha256="1" * 64, origen_url="https://www.sat.gob.mx/catalogos",
            version_fuente="TEST-2026", fecha_publicacion=timezone.localdate(),
            cargado_por=self.facturador, validado_por=self.facturador,
            aprobado_por=self.facturador, promovido_por=self.facturador,
        )
        RegistroCatalogoSATStaging.objects.create(
            lote=self.lote_clave, numero_fila=2, clave=self.clave_sat.clave,
            descripcion=self.clave_sat.descripcion,
        )
        self.lote_unidad = LoteCatalogoSAT.objects.create(
            tipo=LoteCatalogoSAT.Tipo.CLAVE_UNIDAD,
            estado=LoteCatalogoSAT.Estado.PROMOVIDO,
            archivo="test/clave-unidad.xlsx", nombre_archivo="clave-unidad.xlsx",
            sha256="2" * 64, origen_url="https://www.sat.gob.mx/catalogos",
            version_fuente="TEST-2026", fecha_publicacion=timezone.localdate(),
            cargado_por=self.facturador, validado_por=self.facturador,
            aprobado_por=self.facturador, promovido_por=self.facturador,
        )
        RegistroCatalogoSATStaging.objects.create(
            lote=self.lote_unidad, numero_fila=2, clave=self.unidad_sat.clave,
            descripcion=self.unidad_sat.descripcion,
        )
        CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=1,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            descripcion="Servicio principal completo",
            cantidad=Decimal("1.00"),
            precio_unitario=Decimal("100.00"),
            clave_sat=self.clave_sat.clave,
            unidad_sat=self.unidad_sat.clave,
        )
        CotizacionDetalle.objects.create(
            cotizacion=self.cotizacion,
            partida=2,
            tipo=CotizacionDetalle.TipoConcepto.SERVICIO,
            descripcion="Servicio complementario completo",
            cantidad=Decimal("1.00"),
            precio_unitario=Decimal("50.00"),
            clave_sat=self.clave_sat.clave,
            unidad_sat=self.unidad_sat.clave,
        )
        self.cotizacion.refresh_from_db()
        self.cotizacion.estado = Cotizacion.EstadoCotizacion.ACEPTADA
        self.cotizacion.activo = True
        self.cotizacion.save(update_fields=("estado", "activo", "actualizado_en"))
        for etapa in (RevisionCotizacion.Etapa.PROYECTOS, RevisionCotizacion.Etapa.DIRECCION):
            RevisionCotizacion.objects.create(
                cotizacion=self.cotizacion,
                usuario=self.direccion,
                ciclo=1,
                etapa=etapa,
                decision=RevisionCotizacion.Decision.APROBADA,
            )

        self.requisicion = RequisicionMaterialVenta.objects.create(
            cliente=self.cliente, cotizacion=self.cotizacion, expediente=self.expediente
        )
        self.preparacion = PreparacionServicioAlmacen.objects.create(
            requisicion=self.requisicion,
            numero_visita=1,
            estado=PreparacionServicioAlmacen.Estado.ENTREGADA,
        )
        self.vale = ValeSalidaAlmacen.objects.create(
            preparacion=self.preparacion,
            numero_salida=1,
            folio="VS-POSTOP-TEST",
            estado=ValeSalidaAlmacen.Estado.VISITA_TERMINADA,
        )
        ConclusionVisitaAlmacen.objects.create(
            vale=self.vale,
            resultado=ConclusionVisitaAlmacen.Resultado.TRABAJO_CONCLUIDO,
            resumen_trabajo="Trabajo concluido sin pendientes",
            registrada_por=self.proyectos,
        )
        puesto = Puesto.objects.create(nombre="Técnico postop TEST")
        tecnico = Trabajador.objects.create(
            nombre="Técnico", apellido_paterno="Postop", sexo=Trabajador.Sexo.MASCULINO,
            estado_cartilla_militar=Trabajador.EstadoCartilla.PENDIENTE,
            area=self.area_proyectos, puesto=puesto,
        )
        ParticipacionServicioAlmacen.objects.create(
            preparacion=self.preparacion,
            trabajador=tecnico,
            rol=ParticipacionServicioAlmacen.Rol.RESPONSABLE_TECNICO,
            inicio_programado=timezone.now(),
            estado=ParticipacionServicioAlmacen.Estado.LIBERADA,
            fecha_liberacion=self.vale.actualizado_en,
            liberada_por=self.proyectos,
        )

        versionar_datos_fiscales_cliente(
            actor=self.facturador,
            cliente_id=self.cliente.pk,
            datos={
                "rfc": "XAXX010101000", "razon_social": "PUBLICO EN GENERAL",
                "regimen_fiscal": "616", "codigo_postal_fiscal": "91000",
                "domicilio_fiscal": "Domicilio prueba", "correo_facturacion": "fiscal@example.invalid",
            },
            motivo="Versión fiscal para prueba vinculada",
        )
        self.emisor = EmisorFiscal.objects.create(
            rfc="GDS8801014A2", alias="Emisor vinculado TEST",
            tipo_persona=EmisorFiscal.TipoPersona.MORAL,
            creado_por=self.facturador, actualizado_por=self.facturador,
        )
        self.configuracion = ConfiguracionFiscalEmisor.objects.create(
            emisor=self.emisor, version=1,
            estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
            razon_social="EMISOR VINCULADO SA DE CV", regimen_fiscal="601",
            codigo_postal_expedicion="91000",
            creada_por=self.facturador, actualizada_por=self.facturador,
        )

    def autorizar(self):
        decidir_cierre_tecnico_direccion(
            actor=self.direccion, cotizacion_id=self.cotizacion.pk,
            decision="APROBAR", observaciones="Cierre técnico comprobado por Dirección",
        )
        return decidir_autorizacion_direccion(
            actor=self.direccion, cotizacion_id=self.cotizacion.pk,
            decision="APROBAR", observaciones="Autorización final de prueba",
        )

    def crear_vinculada(self, **kwargs):
        return crear_prefactura_vinculada(
            actor=kwargs.pop("actor", self.facturador),
            cotizacion_id=kwargs.pop("cotizacion_id", self.cotizacion.pk),
            configuracion_id=self.configuracion.pk,
            area_id=self.area_ventas.pk,
            clave_idempotencia=kwargs.pop("clave", uuid.uuid4()),
            **kwargs,
        )

    def clasificar(self):
        asignaciones = {
            detalle.pk: {
                "clave_sat_id": self.clave_sat.pk,
                "unidad_sat_id": self.unidad_sat.pk,
                "lote_clave_id": self.lote_clave.pk,
                "lote_unidad_id": self.lote_unidad.pk,
            }
            for detalle in self.cotizacion.detalles.filter(activo=True)
        }
        guardar_asignaciones(
            actor=self.facturador, cotizacion_id=self.cotizacion.pk,
            asignaciones=asignaciones,
        )
        return aprobar_clasificacion(
            actor=self.facturador, cotizacion_id=self.cotizacion.pk
        )

    def test_dos_decisiones_exclusivas_de_direccion_son_explicitas_y_auditables(self):
        cierre = decidir_cierre_tecnico_direccion(
            actor=self.direccion, cotizacion_id=self.cotizacion.pk,
            decision="APROBAR", observaciones="Servicio finalizado y conciliado",
        )
        self.assertEqual(cierre.estado_cierre_tecnico, cierre.Estado.APROBADA)
        self.assertEqual(cierre.estado_proyectos, cierre.Estado.PENDIENTE)
        self.assertEqual(cierre.estado_direccion, cierre.Estado.PENDIENTE)
        self.assertFalse(cierre.autorizada_para_prefactura)
        cierre = decidir_autorizacion_direccion(
            actor=self.direccion, cotizacion_id=self.cotizacion.pk,
            decision="APROBAR", observaciones="Autorizado por Dirección",
        )
        self.assertTrue(cierre.autorizada_para_prefactura)
        self.assertEqual(cierre.evidencia_cierre_tecnico["participaciones_liberadas"], 1)
        self.assertIsNone(cierre.revisada_por_proyectos)

    def test_proyectos_no_puede_aprobar_cierre_tecnico_aun_con_permiso(self):
        with self.assertRaises(PermissionDenied):
            decidir_revision_proyectos(
                actor=self.proyectos, cotizacion_id=self.cotizacion.pk,
                decision="APROBAR",
            )
        with self.assertRaises(PermissionDenied):
            decidir_cierre_tecnico_direccion(
                actor=self.proyectos, cotizacion_id=self.cotizacion.pk,
                decision="APROBAR",
            )

    def test_usuarios_sin_facultad_no_pueden_decidir(self):
        with self.assertRaises(PermissionDenied):
            decidir_cierre_tecnico_direccion(
                actor=self.sin_permiso, cotizacion_id=self.cotizacion.pk,
                decision="APROBAR",
            )
        with self.assertRaises(PermissionDenied):
            decidir_autorizacion_direccion(
                actor=self.sin_permiso, cotizacion_id=self.cotizacion.pk,
                decision="APROBAR",
            )

    def test_direccion_no_puede_autorizar_factura_sin_cierre_tecnico(self):
        with self.assertRaises(ValidationError):
            decidir_autorizacion_direccion(
                actor=self.direccion, cotizacion_id=self.cotizacion.pk,
                decision="APROBAR",
            )

    def test_cierre_no_puede_repetirse_y_autorizacion_no_puede_sobrescribirse(self):
        self.autorizar()
        with self.assertRaises(ValidationError):
            decidir_cierre_tecnico_direccion(
                actor=self.direccion, cotizacion_id=self.cotizacion.pk,
                decision="APROBAR",
            )
        with self.assertRaises(ValidationError):
            decidir_autorizacion_direccion(
                actor=self.direccion, cotizacion_id=self.cotizacion.pk,
                decision="RECHAZAR", observaciones="Reintento indebido",
            )

    def test_reapertura_de_cierre_rechazado_es_explicita_y_auditable(self):
        rechazo = decidir_cierre_tecnico_direccion(
            actor=self.direccion, cotizacion_id=self.cotizacion.pk,
            decision="RECHAZAR", observaciones="Falta comprobante del regreso",
        )
        self.assertEqual(rechazo.estado_cierre_tecnico, rechazo.Estado.RECHAZADA)
        with self.assertRaises(ValidationError):
            decidir_autorizacion_direccion(
                actor=self.direccion, cotizacion_id=self.cotizacion.pk, decision="APROBAR",
            )
        reabierto = reabrir_decision_direccion(
            actor=self.direccion, cotizacion_id=self.cotizacion.pk,
            etapa="CIERRE_TECNICO", motivo="Evidencia actualizada",
        )
        self.assertEqual(reabierto.estado_cierre_tecnico, reabierto.Estado.PENDIENTE)
        confirmado = decidir_cierre_tecnico_direccion(
            actor=self.direccion, cotizacion_id=self.cotizacion.pk,
            decision="APROBAR", observaciones="Ahora cumple",
        )
        self.assertEqual(confirmado.estado_cierre_tecnico, confirmado.Estado.APROBADA)

    def test_selector_habilita_solo_tras_ambas_decisiones_de_direccion(self):
        antes = cotizaciones_para_seleccion_prefactura(self.facturador)
        self.assertEqual(antes[0].estado, EstadoEvaluacionCotizacion.PENDIENTE_AUTORIZACION_FINAL)
        self.autorizar()
        pendiente = cotizaciones_para_seleccion_prefactura(self.facturador)
        self.assertEqual(pendiente[0].estado, EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES)
        self.assertTrue(pendiente[0].puede_seleccionarse)
        self.clasificar()
        despues = cotizaciones_para_seleccion_prefactura(self.facturador)
        self.assertEqual(despues[0].estado, EstadoEvaluacionCotizacion.AUTORIZADA)
        self.assertTrue(despues[0].puede_seleccionarse)

    def test_selector_distingue_autorizacion_de_catalogos_sat_pendientes(self):
        self.autorizar()
        self.clasificar()
        self.unidad_sat.activo = False
        self.unidad_sat.save(update_fields=("activo", "actualizado_en"))

        evaluacion = cotizaciones_para_seleccion_prefactura(self.facturador)[0]

        self.assertEqual(
            evaluacion.estado,
            EstadoEvaluacionCotizacion.PENDIENTE_DATOS_FISCALES,
        )
        self.assertEqual(evaluacion.etiqueta_estado, "Unidad SAT inactiva")
        self.assertTrue(evaluacion.puede_seleccionarse)

    def test_permite_guardar_clasificacion_pendiente_pero_no_finalizarla(self):
        self.autorizar()
        selecciones = {
            str(detalle.pk): {"clave_sat": "", "unidad_sat": ""}
            for detalle in self.cotizacion.detalles.filter(activo=True)
        }

        preparacion = guardar_preparacion(
            actor=self.facturador,
            cotizacion_id=self.cotizacion.pk,
            configuracion_id=self.configuracion.pk,
            selecciones=selecciones,
            observaciones="Pendiente de clasificación fiscal",
            version_esperada=0,
        )

        self.assertEqual(preparacion.selecciones_fiscales, selecciones)
        with self.assertRaises(ValidationError):
            finalizar_preparacion(
                actor=self.facturador,
                preparacion_id=preparacion.pk,
            )
        self.assertFalse(ExpedienteFacturacion.objects.exists())

    def test_selector_distingue_receptor_fiscal_y_post_revalida(self):
        self.autorizar()
        self.clasificar()
        vigente = self.cliente.versiones_datos_fiscales.get(vigencia_slot="VIGENTE")
        vigente.vigencia_slot = None
        vigente.vigente_hasta = timezone.now()
        vigente._permitir_cierre_vigencia = True
        vigente.save(update_fields=("vigencia_slot", "vigente_hasta"))

        evaluacion = cotizaciones_para_seleccion_prefactura(self.facturador)[0]

        self.assertEqual(
            evaluacion.estado,
            EstadoEvaluacionCotizacion.PENDIENTE_RECEPTOR_FISCAL,
        )
        self.assertEqual(evaluacion.etiqueta_estado, "Receptor fiscal pendiente")
        with self.assertRaises(ValidationError):
            self.crear_vinculada()
        self.assertFalse(ExpedienteFacturacion.objects.exists())

    def test_clasificacion_no_modifica_partidas_comerciales(self):
        antes = list(self.cotizacion.detalles.order_by("pk").values(
            "pk", "descripcion", "cantidad", "precio_unitario", "importe",
            "clave_sat", "unidad_sat",
        ))
        clasificacion = self.clasificar()
        despues = list(self.cotizacion.detalles.order_by("pk").values(
            "pk", "descripcion", "cantidad", "precio_unitario", "importe",
            "clave_sat", "unidad_sat",
        ))
        self.assertEqual(antes, despues)
        self.assertEqual(clasificacion.estado, ClasificacionFiscalCotizacion.Estado.APROBADA)
        self.assertEqual(clasificacion.asignaciones.count(), 2)

    def test_usuario_sin_permiso_no_clasifica(self):
        detalle = self.cotizacion.detalles.first()
        with self.assertRaises(PermissionDenied):
            guardar_asignaciones(
                actor=self.sin_permiso,
                cotizacion_id=self.cotizacion.pk,
                asignaciones={detalle.pk: {
                    "clave_sat_id": self.clave_sat.pk,
                    "unidad_sat_id": self.unidad_sat.pk,
                    "lote_clave_id": self.lote_clave.pk,
                    "lote_unidad_id": self.lote_unidad.pk,
                }},
            )

    def test_importa_todas_las_partidas_y_conserva_totales_y_version_fiscal(self):
        self.autorizar()
        self.clasificar()
        prefactura = self.crear_vinculada()
        self.assertEqual(prefactura.expediente.origen, ExpedienteFacturacion.Origen.COTIZACION)
        self.assertEqual(prefactura.expediente.cotizacion, self.cotizacion)
        self.assertEqual(prefactura.conceptos.count(), 2)
        self.assertEqual(prefactura.subtotal, self.cotizacion.subtotal)
        self.assertEqual(prefactura.total_impuestos_trasladados, self.cotizacion.iva)
        self.assertEqual(prefactura.total, self.cotizacion.total)
        self.assertEqual(prefactura.receptor_version.cliente, self.cliente)
        self.assertEqual(prefactura.emisor, self.emisor)

    def test_reintento_vinculado_identico_reutiliza_documento(self):
        self.autorizar()
        self.clasificar()
        clave = uuid.uuid4()
        primero = self.crear_vinculada(clave=clave, observaciones="Misma solicitud")
        segundo = self.crear_vinculada(clave=clave, observaciones="Misma solicitud")
        self.assertEqual(primero.pk, segundo.pk)
        self.assertEqual(Prefactura.objects.count(), 1)
        self.assertEqual(ExpedienteFacturacion.objects.count(), 1)

    def test_reintento_vinculado_con_cambio_rechazado(self):
        self.autorizar()
        self.clasificar()
        clave = uuid.uuid4()
        primero = self.crear_vinculada(clave=clave, observaciones="Original")
        with self.assertRaises(ValidationError):
            self.crear_vinculada(clave=clave, observaciones="Cambio")
        primero.refresh_from_db()
        self.assertEqual(primero.observaciones, "Original")
        self.assertEqual(Prefactura.objects.count(), 1)
        self.assertEqual(ExpedienteFacturacion.objects.count(), 1)

    def test_impide_duplicado_por_cadena_aun_con_otra_idempotencia(self):
        self.autorizar()
        self.clasificar()
        self.crear_vinculada()
        with self.assertRaises(ValidationError):
            self.crear_vinculada(clave=uuid.uuid4())
        self.assertEqual(Prefactura.objects.count(), 1)
        self.assertEqual(ExpedienteFacturacion.objects.count(), 1)

    def test_version_comercial_posterior_invalida_la_autorizacion_anterior(self):
        self.autorizar()
        self.clasificar()
        posterior = Cotizacion.objects.create(
            consecutivo=self.cotizacion.consecutivo,
            version=2,
            expediente=self.expediente,
            cliente=self.cliente,
            asunto="Versión posterior",
            estado=Cotizacion.EstadoCotizacion.ACEPTADA,
            activo=True,
        )
        with self.assertRaises(ValidationError):
            self.crear_vinculada()
        self.assertNotIn(
            posterior.consecutivo,
            [item.cotizacion.consecutivo for item in candidatos_autorizacion_direccion()],
        )

    def test_clave_sat_inactiva_bloquea_sin_crear_expediente(self):
        self.autorizar()
        self.clasificar()
        self.clave_sat.activo = False
        self.clave_sat.save(update_fields=("activo", "actualizado_en"))
        with self.assertRaises(ValidationError):
            self.crear_vinculada()
        self.assertFalse(ExpedienteFacturacion.objects.exists())

    def test_prefacturacion_independiente_conserva_su_regresion(self):
        from apps.ventas.models import CatalogoClaveSAT
        CatalogoClaveSAT.objects.get_or_create(clave=self.clave_sat.clave, defaults={"descripcion": self.clave_sat.descripcion})
        prefactura = crear_prefactura_independiente(
            actor=self.facturador,
            cliente_id=self.cliente.pk,
            area_id=self.area_ventas.pk,
            configuracion_id=self.configuracion.pk,
            conceptos=[{
                "descripcion": "Concepto independiente",
                "descripcion_origen": "Concepto independiente",
                "clave_sat_catalogo_id": self.clave_sat.pk,
                "unidad_sat_catalogo_id": self.unidad_sat.pk,
                "cantidad": Decimal("1"), "valor_unitario": Decimal("10"),
                "tratamiento_fiscal": PrefacturaConcepto.TratamientoFiscal.IVA_16,
            }],
            clave_idempotencia=uuid.uuid4(),
        )
        self.assertEqual(prefactura.expediente.origen, ExpedienteFacturacion.Origen.INDEPENDIENTE)
        self.assertIsNone(prefactura.expediente.cotizacion_id)
