import uuid
from decimal import Decimal
from threading import Barrier, Thread
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.finanzas.models import (
    ConfiguracionFiscalEmisor,
    EmisorFiscal,
    Prefactura,
    PrefacturaConcepto,
)
from apps.finanzas.services.prefacturas import (
    actualizar_prefactura_borrador,
    crear_prefactura_independiente,
    prefacturas_visibles_para,
)
from apps.finanzas.services.receptores import versionar_datos_fiscales_cliente
from apps.recursos_humanos.models import Area
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.ventas.models import CatalogoClaveSAT, ClaveSAT, Cliente, UnidadSAT


class BasePrefacturaIndependiente:
    def crear_contexto(self):
        usuarios = get_user_model()
        self.modulo = ModuloSistema.objects.create(
            clave="FINANZAS", nombre="Finanzas", activo=True
        )
        self.area = Area.objects.create(
            nombre="Ventas fiscal pruebas", area_sistema=RolSistema.AreaSistema.VENTAS
        )
        self.rol = RolSistema.objects.create(
            clave="PRUEBA_FACTURADOR_VENTAS",
            nombre="Facturador de prueba",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        self.actor = usuarios.objects.create_user("facturador-prefactura")
        self.otro = usuarios.objects.create_user("otro-facturador-prefactura")
        self.sin_permiso = usuarios.objects.create_user("sin-prefactura")
        for usuario in (self.actor, self.otro, self.sin_permiso):
            perfil = PerfilUsuarioSistema.objects.create(
                usuario=usuario, rol=self.rol, area=self.area, activo=True
            )
            PermisoUsuarioModulo.objects.create(
                perfil=perfil,
                modulo=self.modulo,
                puede_ver=True,
                puede_crear_prefactura=usuario != self.sin_permiso,
                puede_editar_prefactura=usuario != self.sin_permiso,
            )
        self.cliente = Cliente.objects.create(nombre_comercial="Receptor de prueba")
        versionar_datos_fiscales_cliente(
            actor=self.actor,
            cliente_id=self.cliente.pk,
            datos={
                "rfc": "XAXX010101000",
                "razon_social": "PUBLICO EN GENERAL",
                "regimen_fiscal": "616",
                "codigo_postal_fiscal": "91000",
                "domicilio_fiscal": "Domicilio fiscal de prueba",
                "correo_facturacion": "fiscal@example.invalid",
            },
            motivo="Fixture fiscal explícita",
        )
        self.emisor = EmisorFiscal.objects.create(
            rfc="GDS8801014A2",
            alias="Emisor de prueba",
            tipo_persona=EmisorFiscal.TipoPersona.MORAL,
            creado_por=self.actor,
            actualizado_por=self.actor,
        )
        self.configuracion = ConfiguracionFiscalEmisor.objects.create(
            emisor=self.emisor,
            version=1,
            estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
            razon_social="EMISOR DE PRUEBA SA DE CV",
            regimen_fiscal="601",
            codigo_postal_expedicion="91000",
            creada_por=self.actor,
            actualizada_por=self.actor,
        )
        self.clave_sat = ClaveSAT.objects.create(
            clave="43231500", descripcion="Software funcional de prueba"
        )
        CatalogoClaveSAT.objects.create(clave=self.clave_sat.clave, descripcion=self.clave_sat.descripcion)
        self.unidad_sat = UnidadSAT.objects.create(
            clave="E48", descripcion="Unidad de servicio"
        )

    def concepto(self, **cambios):
        datos = {
            "descripcion": "Servicio independiente verificable",
            "descripcion_origen": "Servicio independiente verificable",
            "clave_sat_catalogo_id": self.clave_sat.pk,
            "unidad_sat_catalogo_id": self.unidad_sat.pk,
            "cantidad": Decimal("2.000000"),
            "valor_unitario": Decimal("100.000000"),
            "tratamiento_fiscal": PrefacturaConcepto.TratamientoFiscal.IVA_16,
        }
        datos.update(cambios)
        return datos

    def crear(self, *, actor=None, clave=None, conceptos=None):
        return crear_prefactura_independiente(
            actor=actor or self.actor,
            cliente_id=self.cliente.pk,
            area_id=self.area.pk,
            configuracion_id=self.configuracion.pk,
            conceptos=conceptos or [self.concepto()],
            observaciones="Borrador independiente de prueba",
            clave_idempotencia=clave or uuid.uuid4(),
        )


class PrefacturaIndependienteTests(BasePrefacturaIndependiente, TestCase):
    def setUp(self):
        self.crear_contexto()

    def test_crea_borrador_independiente_con_identidad_inmutable(self):
        prefactura = self.crear()
        self.assertEqual(prefactura.estado, Prefactura.Estado.BORRADOR)
        self.assertEqual(prefactura.creador_original, self.actor)
        self.assertEqual(prefactura.responsable, self.actor)
        self.assertEqual(prefactura.area_competente, self.area)
        self.assertEqual(prefactura.expediente.cliente, self.cliente)
        self.assertEqual(prefactura.expediente.origen, "INDEPENDIENTE")
        self.assertEqual(prefactura.conceptos.count(), 1)
        prefactura.creador_original = self.otro
        prefactura._permitir_edicion_borrador = True
        with self.assertRaises(ValidationError):
            prefactura.save()

    def test_calcula_subtotal_iva_16_y_total_con_decimal(self):
        prefactura = self.crear()
        self.assertEqual(prefactura.subtotal, Decimal("200.00"))
        self.assertEqual(prefactura.total_impuestos_trasladados, Decimal("32.00"))
        self.assertEqual(prefactura.total, Decimal("232.00"))
        impuesto = prefactura.conceptos.get().impuestos.get()
        self.assertEqual(impuesto.tasa_cuota, Decimal("0.160000"))
        self.assertEqual(impuesto.importe, Decimal("32.00"))

    def test_usuario_sin_permiso_no_crea(self):
        with self.assertRaises(PermissionDenied):
            self.crear(actor=self.sin_permiso)
        self.assertFalse(Prefactura.objects.exists())

    def test_area_fuera_de_roles_efectivos_es_rechazada(self):
        ajena = Area.objects.create(
            nombre="Compras prueba", area_sistema=RolSistema.AreaSistema.COMPRAS
        )
        with self.assertRaises(ValidationError):
            crear_prefactura_independiente(
                actor=self.actor,
                cliente_id=self.cliente.pk,
                area_id=ajena.pk,
                configuracion_id=self.configuracion.pk,
                conceptos=[self.concepto()],
                clave_idempotencia=uuid.uuid4(),
            )

    def test_emisor_inactivo_o_sin_configuracion_vigente_es_rechazado(self):
        self.emisor.activo = False
        self.emisor.actualizado_por = self.actor
        self.emisor.save(update_fields=("activo", "actualizado_por", "actualizado_en"))
        with self.assertRaises(ValidationError):
            self.crear()

    def test_facturador_puede_elegir_otro_emisor_activo_sin_asignacion_por_rfc(self):
        alterno = EmisorFiscal.objects.create(
            rfc="OSF880101AA1",
            alias="Emisor alterno",
            tipo_persona=EmisorFiscal.TipoPersona.MORAL,
            creado_por=self.actor,
            actualizado_por=self.actor,
        )
        configuracion_alterna = ConfiguracionFiscalEmisor.objects.create(
            emisor=alterno,
            version=1,
            estado=ConfiguracionFiscalEmisor.Estado.VIGENTE,
            razon_social="EMISOR ALTERNO SA DE CV",
            regimen_fiscal="601",
            codigo_postal_expedicion="91000",
            creada_por=self.actor,
            actualizada_por=self.actor,
        )
        prefactura = crear_prefactura_independiente(
            actor=self.actor,
            cliente_id=self.cliente.pk,
            area_id=self.area.pk,
            configuracion_id=configuracion_alterna.pk,
            conceptos=[self.concepto()],
            clave_idempotencia=uuid.uuid4(),
        )
        self.assertEqual(prefactura.emisor, alterno)
        self.assertEqual(prefactura.configuracion_emisor, configuracion_alterna)

    def test_divergencia_del_maestro_fiscal_bloquea_creacion(self):
        maestro = self.cliente.datos_fiscales
        maestro.razon_social = "CAMBIO SIN VERSIONAR"
        maestro.save(update_fields=("razon_social", "actualizado_en"))
        with self.assertRaises(ValidationError):
            self.crear()

    def test_snapshot_del_receptor_no_cambia_con_el_maestro(self):
        prefactura = self.crear()
        snapshot = dict(prefactura.receptor_snapshot)
        maestro = self.cliente.datos_fiscales
        maestro.razon_social = "CAMBIO POSTERIOR NO VERSIONADO"
        maestro.save(update_fields=("razon_social", "actualizado_en"))
        prefactura.refresh_from_db()
        self.assertEqual(prefactura.receptor_snapshot, snapshot)

    def test_no_admite_tasa_o_tratamiento_arbitrario(self):
        with self.assertRaises(ValidationError):
            self.crear(conceptos=[self.concepto(tratamiento_fiscal="EXENTO")])

    def test_idempotencia_repite_resultado_y_rechaza_payload_distinto(self):
        clave = uuid.uuid4()
        primera = self.crear(clave=clave)
        repetida = self.crear(clave=clave)
        self.assertEqual(repetida.pk, primera.pk)
        with self.assertRaises(ValidationError):
            self.crear(
                clave=clave,
                conceptos=[self.concepto(descripcion="Contenido diferente")],
            )
        self.assertEqual(Prefactura.objects.count(), 1)

    def test_edicion_exige_responsable_y_version_optimista(self):
        prefactura = self.crear()
        with self.assertRaises(PermissionDenied):
            actualizar_prefactura_borrador(
                actor=self.otro,
                prefactura_id=prefactura.pk,
                configuracion_id=self.configuracion.pk,
                conceptos=[self.concepto()],
                version_esperada=1,
            )
        with self.assertRaises(ValidationError):
            actualizar_prefactura_borrador(
                actor=self.actor,
                prefactura_id=prefactura.pk,
                configuracion_id=self.configuracion.pk,
                conceptos=[self.concepto(descripcion="Edición")],
                version_esperada=99,
            )

    def test_edita_conceptos_solo_en_borrador_y_preserva_creador(self):
        prefactura = self.crear()
        editada = actualizar_prefactura_borrador(
            actor=self.actor,
            prefactura_id=prefactura.pk,
            configuracion_id=self.configuracion.pk,
            conceptos=[self.concepto(descripcion="Servicio editado")],
            observaciones="Cambio controlado",
            version_esperada=1,
        )
        self.assertEqual(editada.version_contenido, 2)
        self.assertEqual(editada.creador_original, self.actor)
        self.assertEqual(editada.conceptos.get().descripcion, "Servicio editado")

    def test_alcance_propio_no_expone_documentos_ajenos(self):
        propia = self.crear()
        ajena = self.crear(actor=self.otro, clave=uuid.uuid4())
        self.assertQuerySetEqual(
            prefacturas_visibles_para(self.actor), [propia], transform=lambda item: item
        )
        self.assertNotEqual(propia.pk, ajena.pk)

    def test_listado_http_respeta_alcance_propio(self):
        propia = self.crear()
        ajena = self.crear(actor=self.otro, clave=uuid.uuid4())
        self.client.force_login(self.actor)
        respuesta = self.client.get(reverse("finanzas:index"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, propia.identificador_corto)
        self.assertNotContains(respuesta, ajena.identificador_corto)
        self.assertEqual(respuesta.context["total_borradores"], 1)

    def test_documento_ajeno_oculto_y_alta_sin_permiso_prohibida(self):
        ajena = self.crear(actor=self.otro)
        version = ajena.version_contenido
        huella = ajena.huella_contenido
        self.client.force_login(self.actor)
        for ruta in ("prefactura_editar", "prefactura_detalle", "prefactura_pdf"):
            with self.subTest(ruta=ruta, metodo="GET"):
                respuesta = self.client.get(reverse(f"finanzas:{ruta}", args=(ajena.pk,)))
                self.assertEqual(respuesta.status_code, 404)
        for ruta in ("prefactura_editar", "prefactura_detalle"):
            with self.subTest(ruta=ruta, metodo="POST"):
                respuesta = self.client.post(
                    reverse(f"finanzas:{ruta}", args=(ajena.pk,)),
                    self._datos_formulario_http(version=version, descripcion="Cambio ajeno"),
                )
                self.assertEqual(respuesta.status_code, 404)
        ajena.refresh_from_db()
        self.assertEqual(ajena.version_contenido, version)
        self.assertEqual(ajena.huella_contenido, huella)
        self.assertEqual(ajena.conceptos.get().descripcion, "Servicio independiente verificable")
        self.assertEqual(Prefactura.objects.count(), 1)
        self.client.force_login(self.sin_permiso)
        for metodo in (self.client.get, self.client.post):
            respuesta = metodo(reverse("finanzas:prefactura_nueva"))
            self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Prefactura.objects.count(), 1)

    def _datos_formulario_http(
        self, *, total_forms=1, initial_forms=0, eliminar_segundo=False,
        descripcion="Servicio independiente verificable", clave=None, version=None,
    ):
        datos = {
            "cliente": str(self.cliente.pk),
            "configuracion_emisor": str(self.configuracion.pk),
            "observaciones": "Captura operativa desde la interfaz",
            "clave_idempotencia": str(clave or uuid.uuid4()),
            "conceptos-TOTAL_FORMS": str(total_forms),
            "conceptos-INITIAL_FORMS": str(initial_forms),
            "conceptos-MIN_NUM_FORMS": "1",
            "conceptos-MAX_NUM_FORMS": "1000",
        }
        if version is not None:
            datos["version_contenido"] = str(version)
        for indice in range(total_forms):
            datos.update({
                f"conceptos-{indice}-descripcion": descripcion if indice == 0 else "Concepto retirado",
                f"conceptos-{indice}-clave_sat_catalogo": str(self.clave_sat.pk),
                f"conceptos-{indice}-unidad_sat_catalogo": str(self.unidad_sat.pk),
                f"conceptos-{indice}-cantidad": "2.000000",
                f"conceptos-{indice}-valor_unitario": "100.000000",
                f"conceptos-{indice}-tratamiento_fiscal": PrefacturaConcepto.TratamientoFiscal.IVA_16,
            })
        if eliminar_segundo:
            datos["conceptos-1-DELETE"] = "on"
        return datos

    def test_formulario_ui2_renderiza_editor_sin_crear_documentos(self):
        self.client.force_login(self.actor)
        respuesta = self.client.get(
            reverse("finanzas:prefactura_nueva"),
            {"configuracion_emisor": self.configuracion.pk},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Nueva prefactura")
        self.assertContains(respuesta, "Documento preliminar")
        self.assertContains(respuesta, "data-prefactura-editor")
        self.assertContains(respuesta, "data-concepto-row")
        self.assertContains(respuesta, 'name="conceptos-TOTAL_FORMS"')
        self.assertContains(respuesta, "prefactura-receptores-fiscales")
        self.assertContains(respuesta, self.configuracion.emisor.rfc)
        self.assertNotContains(respuesta, "Área competente")
        self.assertNotIn("area_competente", respuesta.context["form"].fields)
        self.assertFalse(Prefactura.objects.exists())

    def test_formulario_http_crea_y_respeta_fila_retirada_del_formset(self):
        self.client.force_login(self.actor)
        respuesta = self.client.post(
            reverse("finanzas:prefactura_nueva"),
            self._datos_formulario_http(total_forms=2, eliminar_segundo=True),
        )
        self.assertEqual(respuesta.status_code, 302)
        prefactura = Prefactura.objects.get()
        self.assertEqual(prefactura.configuracion_emisor, self.configuracion)
        self.assertEqual(prefactura.conceptos.count(), 1)
        self.assertEqual(prefactura.subtotal, Decimal("200.00"))
        self.assertEqual(prefactura.total_impuestos_trasladados, Decimal("32.00"))
        self.assertEqual(prefactura.total, Decimal("232.00"))

    def test_formulario_invalido_conserva_emisor_y_muestra_errores(self):
        self.client.force_login(self.actor)
        respuesta = self.client.post(
            reverse("finanzas:prefactura_nueva"),
            self._datos_formulario_http(descripcion=""),
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Este campo es obligatorio")
        self.assertEqual(
            respuesta.context["form"]["configuracion_emisor"].value(),
            str(self.configuracion.pk),
        )
        self.assertFalse(Prefactura.objects.exists())

    def test_edicion_renderiza_referencia_snapshot_y_totales_guardados(self):
        prefactura = self.crear()
        self.client.force_login(self.actor)
        respuesta = self.client.get(
            reverse("finanzas:prefactura_editar", args=(prefactura.pk,))
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Mesa de trabajo para facturar")
        self.assertContains(respuesta, f"Editar {prefactura.identificador_corto}")
        self.assertContains(respuesta, "data-prefactura-editor")
        self.assertContains(respuesta, "Guardar borrador")
        for campo in ("metodo_pago", "forma_pago", "uso_cfdi"):
            self.assertContains(respuesta, f'name="{campo}"')
        self.assertContains(respuesta, prefactura.identificador_corto)
        self.assertContains(respuesta, prefactura.receptor_snapshot["razon_social"])
        self.assertContains(respuesta, "$200.00")
        self.assertContains(respuesta, "$32.00")
        self.assertContains(respuesta, "$232.00")

    def test_alta_http_resuelve_area_desde_adscripcion_sin_campo_visible(self):
        self.client.force_login(self.actor)
        respuesta = self.client.post(
            reverse("finanzas:prefactura_nueva"),
            self._datos_formulario_http(),
        )
        self.assertEqual(respuesta.status_code, 302)
        prefactura = Prefactura.objects.get()
        self.assertEqual(prefactura.area_competente, self.area)
        self.assertEqual(prefactura.expediente.area, self.area)

    def test_area_ambigua_sin_adscripcion_rechaza_sin_crear_documentos(self):
        Area.objects.create(
            nombre="Otra área de Ventas",
            area_sistema=RolSistema.AreaSistema.VENTAS,
        )
        perfil = self.actor.perfil_sistema
        perfil.area = None
        perfil.save(update_fields=("area", "actualizado_en"))
        with self.assertRaisesMessage(
            ValidationError, "más de un área autorizada"
        ):
            crear_prefactura_independiente(
                actor=self.actor,
                cliente_id=self.cliente.pk,
                configuracion_id=self.configuracion.pk,
                conceptos=[self.concepto()],
                clave_idempotencia=uuid.uuid4(),
            )
        self.assertFalse(Prefactura.objects.exists())

    def test_edicion_http_preserva_area_historica_sin_recapturarla(self):
        prefactura = self.crear()
        area_original = prefactura.area_competente
        self.client.force_login(self.actor)
        datos = self._datos_formulario_http(
            initial_forms=1,
            clave=prefactura.clave_idempotencia,
            version=prefactura.version_contenido,
            descripcion="Servicio editado sin selector de área",
        )
        respuesta = self.client.post(
            reverse("finanzas:prefactura_editar", args=(prefactura.pk,)),
            datos,
        )
        self.assertEqual(respuesta.status_code, 302)
        prefactura.refresh_from_db()
        self.assertEqual(prefactura.area_competente, area_original)
        self.assertEqual(prefactura.expediente.area, area_original)
        self.assertEqual(prefactura.version_contenido, 2)


@skipUnless(connection.vendor == "mysql", "La concurrencia se valida exclusivamente en MariaDB.")
class PrefacturaConcurrenteMariaDBTests(BasePrefacturaIndependiente, TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.crear_contexto()

    def test_doble_envio_con_misma_clave_crea_un_solo_borrador(self):
        barrera = Barrier(2)
        clave = uuid.uuid4()
        resultados = []

        def ejecutar():
            close_old_connections()
            try:
                actor = get_user_model().objects.get(pk=self.actor.pk)
                barrera.wait()
                resultado = self.crear(actor=actor, clave=clave)
                resultados.append(("ok", resultado.pk))
            except Exception as exc:  # se inspecciona el tipo sin ocultar fallos
                resultados.append((type(exc).__name__, None))
            finally:
                close_old_connections()

        hilos = [Thread(target=ejecutar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(20)

        self.assertFalse(any(hilo.is_alive() for hilo in hilos))
        self.assertEqual(Prefactura.objects.filter(clave_idempotencia=clave).count(), 1)
        self.assertEqual(len({pk for estado, pk in resultados if estado == "ok"}), 1)
