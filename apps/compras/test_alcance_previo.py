import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.almacen.models import AlmacenFisico, CategoriaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo

from .models import (
    CotizacionProveedor, DecisionAlcancePartidaCompra, PartidaSolicitudCompra,
    Proveedor, SolicitudCompra, ValidacionAlcanceCompra,
)
from .services.alcances import decidir_validacion_alcance, solicitar_validacion_alcance
from .services.cotizaciones_proveedor import crear_cotizacion_proveedor


class ValidacionAlcancePreviaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.compras = User.objects.create_user("compras-alcance", password="test")
        cls.direccion = User.objects.create_user("direccion-alcance", password="test")
        cls.consulta = User.objects.create_user("consulta-alcance", password="test")
        modulo_compras, _ = ModuloSistema.objects.get_or_create(
            clave="COMPRAS", defaults={"nombre": "Compras"},
        )
        modulo_direccion, _ = ModuloSistema.objects.get_or_create(
            clave="DIRECCION", defaults={"nombre": "Dirección"},
        )
        for usuario in (cls.compras, cls.direccion, cls.consulta):
            PerfilUsuarioSistema.objects.create(usuario=usuario, activo=True)
        PermisoUsuarioModulo.objects.create(
            perfil=cls.compras.perfil_sistema, modulo=modulo_compras,
            puede_ver=True, puede_crear=True, puede_editar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.direccion.perfil_sistema, modulo=modulo_direccion,
            puede_ver=True, puede_autorizar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.consulta.perfil_sistema, modulo=modulo_direccion,
            puede_ver=True,
        )
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza alcance", clave="PZA-ALC")
        cls.categoria = CategoriaAlmacen.objects.create(nombre="Categoría alcance")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="PRD-ALC-1", nombre="Material alcance", categoria=cls.categoria,
            unidad=cls.unidad,
        )
        cls.almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén alcance")
        cls.proveedor = Proveedor.objects.create(
            nombre="Proveedor alcance", creado_por=cls.compras, actualizado_por=cls.compras,
        )

    def setUp(self):
        self.solicitud = SolicitudCompra.objects.create(
            origen=SolicitudCompra.Origen.REABASTECIMIENTO,
            flujo_comercial_version=SolicitudCompra.FlujoComercial.ALCANCE_V1,
            estado=SolicitudCompra.Estado.REVISADA,
            almacen_solicitante=self.almacen,
            motivo="Validar alcance antes de cotizar",
            solicitada_por=self.compras,
        )
        self.partida_1 = PartidaSolicitudCompra.objects.create(
            solicitud=self.solicitud, producto=self.producto, unidad=self.unidad,
            descripcion_snapshot="Cinta", unidad_snapshot="PZA-ALC",
            cantidad_solicitada=Decimal("10"), estado_revision="PROCEDE", orden=1,
        )
        self.partida_2 = PartidaSolicitudCompra.objects.create(
            solicitud=self.solicitud, producto=self.producto, unidad=self.unidad,
            descripcion_snapshot="Conector", unidad_snapshot="PZA-ALC",
            cantidad_solicitada=Decimal("4"), estado_revision="PROCEDE", orden=2,
        )

    def solicitar(self, clave=None, justificacion="Validar cantidades"):
        return solicitar_validacion_alcance(
            solicitud_id=self.solicitud.pk, usuario=self.compras,
            justificacion=justificacion, clave_idempotencia=clave or uuid.uuid4(),
        )[0]

    def decisiones_validas(self):
        return [
            {
                "partida_id": self.partida_1.pk,
                "cantidad_autorizada": "6",
                "tratamiento_exclusion": "NO_ADQUIRIR_EN_ESTA_SOLICITUD",
                "justificacion": "Dirección autoriza seis",
            },
            {
                "partida_id": self.partida_2.pk,
                "cantidad_autorizada": "0",
                "tratamiento_exclusion": "DIFERIR_A_NUEVA_SOLICITUD",
                "justificacion": "Se gestionará posteriormente",
            },
        ]

    def test_direccion_muestra_imagen_catalogo_almacen_en_alcance_pendiente(self):
        self.producto.imagen = "almacen/productos/cinta-alcance.png"
        self.producto.save(update_fields=["imagen"])
        validacion = self.solicitar()
        self.client.force_login(self.direccion)
        respuesta = self.client.get(
            reverse("direccion:validacion_alcance_compra_detalle", args=[validacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse(
            "ventas:imagen_almacen_protegida", kwargs={"nombre": "cinta-alcance.png"}
        ))
        self.assertContains(respuesta, "Ampliar imagen")

    def test_direccion_muestra_imagen_en_alcance_ya_decidido(self):
        self.producto.imagen = "almacen/productos/cinta-alcance.png"
        self.producto.save(update_fields=["imagen"])
        validacion = self.solicitar()
        decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Seis autorizadas",
            clave_idempotencia=uuid.uuid4(), decisiones=self.decisiones_validas(),
        )
        self.client.force_login(self.direccion)
        respuesta = self.client.get(
            reverse("direccion:validacion_alcance_compra_detalle", args=[validacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse(
            "ventas:imagen_almacen_protegida", kwargs={"nombre": "cinta-alcance.png"}
        ))

    def test_compras_muestra_imagen_en_resultado_de_alcance(self):
        self.producto.imagen = "almacen/productos/cinta-alcance.png"
        self.producto.save(update_fields=["imagen"])
        validacion = self.solicitar()
        decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Seis autorizadas",
            clave_idempotencia=uuid.uuid4(), decisiones=self.decisiones_validas(),
        )
        self.client.force_login(self.compras)
        respuesta = self.client.get(
            reverse("compras:validacion_alcance_detalle", args=[validacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse(
            "ventas:imagen_almacen_protegida", kwargs={"nombre": "cinta-alcance.png"}
        ))

    def test_direccion_muestra_placeholder_sin_imagen(self):
        validacion = self.solicitar()
        self.client.force_login(self.direccion)
        respuesta = self.client.get(
            reverse("direccion:validacion_alcance_compra_detalle", args=[validacion.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Sin imagen")

    def test_autorizacion_parcial_preserva_necesidad_original(self):
        validacion = self.solicitar()
        decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Alcance aprobado",
            clave_idempotencia=uuid.uuid4(), decisiones=self.decisiones_validas(),
        )
        validacion.refresh_from_db()
        self.partida_1.refresh_from_db()
        self.assertEqual(validacion.estado, ValidacionAlcanceCompra.Estado.AUTORIZADA)
        self.assertEqual(self.partida_1.cantidad_solicitada, Decimal("10"))
        decision = validacion.decisiones.get(partida=self.partida_1)
        self.assertEqual(decision.cantidad_autorizada, Decimal("6"))
        self.assertEqual(decision.cantidad_excluida, Decimal("4"))
        self.assertEqual(
            decision.resolucion,
            DecisionAlcancePartidaCompra.Resolucion.AUTORIZAR_PARCIAL,
        )

    def test_no_autoriza_version_con_partidas_sin_resolver(self):
        validacion = self.solicitar()
        with self.assertRaises(ValidationError):
            decidir_validacion_alcance(
                validacion_id=validacion.pk, usuario=self.direccion,
                decision="AUTORIZAR", observaciones="Incompleta",
                clave_idempotencia=uuid.uuid4(),
                decisiones=self.decisiones_validas()[:1],
            )
        validacion.refresh_from_db()
        self.assertEqual(validacion.estado, ValidacionAlcanceCompra.Estado.PENDIENTE)
        self.assertFalse(validacion.decisiones.exists())

    def test_reduccion_exige_tratamiento_y_justificacion(self):
        validacion = self.solicitar()
        decisiones = self.decisiones_validas()
        decisiones[0]["tratamiento_exclusion"] = ""
        decisiones[0]["justificacion"] = ""
        with self.assertRaises(ValidationError):
            decidir_validacion_alcance(
                validacion_id=validacion.pk, usuario=self.direccion,
                decision="AUTORIZAR", observaciones="",
                clave_idempotencia=uuid.uuid4(), decisiones=decisiones,
            )

    def test_permiso_direccion_autorizar_es_obligatorio(self):
        validacion = self.solicitar()
        with self.assertRaises(PermissionDenied):
            decidir_validacion_alcance(
                validacion_id=validacion.pk, usuario=self.consulta,
                decision="AUTORIZAR", observaciones="",
                clave_idempotencia=uuid.uuid4(), decisiones=self.decisiones_validas(),
            )
        self.client.force_login(self.consulta)
        response = self.client.post(
            reverse("direccion:validacion_alcance_compra_decidir", args=[validacion.pk]),
            {"decision": "DEVOLVER", "observaciones": "No permitido", "clave_idempotencia": uuid.uuid4()},
        )
        self.assertEqual(response.status_code, 403)

    def test_decision_es_idempotente(self):
        validacion = self.solicitar()
        clave = uuid.uuid4()
        _, creada = decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Aprobada",
            clave_idempotencia=clave, decisiones=self.decisiones_validas(),
        )
        historial_primera = validacion.historial.count()
        _, creada_repetida = decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Aprobada",
            clave_idempotencia=clave, decisiones=self.decisiones_validas(),
        )
        self.assertTrue(creada)
        self.assertFalse(creada_repetida)
        self.assertEqual(validacion.decisiones.count(), 2)
        self.assertEqual(validacion.historial.count(), historial_primera)

    def test_reintento_con_misma_clave_y_cantidades_distintas_es_conflicto(self):
        validacion = self.solicitar()
        clave = uuid.uuid4()
        decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Aprobada",
            clave_idempotencia=clave, decisiones=self.decisiones_validas(),
        )
        historial_original = validacion.historial.count()
        diferentes = self.decisiones_validas()
        diferentes[0].update({
            "cantidad_autorizada": "5",
            "justificacion": "Contenido diferente",
        })
        with self.assertRaisesMessage(ValidationError, "cantidades diferentes"):
            decidir_validacion_alcance(
                validacion_id=validacion.pk, usuario=self.direccion,
                decision="AUTORIZAR", observaciones="Aprobada",
                clave_idempotencia=clave, decisiones=diferentes,
            )
        validacion.refresh_from_db()
        self.assertEqual(validacion.decisiones.count(), 2)
        self.assertEqual(validacion.historial.count(), historial_original)
        self.assertEqual(
            validacion.decisiones.get(partida=self.partida_1).cantidad_autorizada,
            Decimal("6"),
        )

    def test_solicitud_nueva_sin_alcance_no_puede_cotizar(self):
        datos = {
            "proveedor": self.proveedor, "modalidad": "EN_LINEA", "moneda": "MXN",
            "tratamiento_iva": "ADICIONAL", "tasa_iva": Decimal("16"),
            "descuento": Decimal("0"), "costo_envio": Decimal("0"),
            "otros_costos": Decimal("0"), "tratamiento_iva_envio": "NO_APLICA",
            "tratamiento_iva_otros": "NO_APLICA", "costos_adicionales_confirmados": True,
        }
        with self.assertRaisesMessage(ValidationError, "no autorizada"):
            crear_cotizacion_proveedor(
                solicitud=self.solicitud, usuario=self.compras, datos=datos,
                partidas=[{
                    "partida": self.partida_1, "cantidad": Decimal("1"),
                    "precio_unitario": Decimal("10"), "descripcion": "Cinta",
                    "disponible": True, "tiempo_entrega": "", "observaciones": "",
                    "es_alternativa": False,
                }], clave_idempotencia=uuid.uuid4(),
            )
        self.assertFalse(CotizacionProveedor.objects.exists())

    def test_cotizacion_respeta_cantidad_autorizada(self):
        validacion = self.solicitar()
        decidir_validacion_alcance(
            validacion_id=validacion.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Aprobada",
            clave_idempotencia=uuid.uuid4(), decisiones=self.decisiones_validas(),
        )
        datos = {
            "proveedor": self.proveedor, "modalidad": "EN_LINEA", "moneda": "MXN",
            "tratamiento_iva": "ADICIONAL", "tasa_iva": Decimal("16"),
            "descuento": Decimal("0"), "costo_envio": Decimal("0"),
            "otros_costos": Decimal("0"), "tratamiento_iva_envio": "NO_APLICA",
            "tratamiento_iva_otros": "NO_APLICA", "costos_adicionales_confirmados": True,
        }
        partida = {
            "partida": self.partida_1, "cantidad": Decimal("7"),
            "precio_unitario": Decimal("10"), "descripcion": "Cinta",
            "disponible": True, "tiempo_entrega": "", "observaciones": "",
            "es_alternativa": False,
        }
        with self.assertRaises(ValidationError):
            crear_cotizacion_proveedor(
                solicitud=self.solicitud, usuario=self.compras, datos=datos,
                partidas=[partida], clave_idempotencia=uuid.uuid4(),
            )
        partida["cantidad"] = Decimal("6")
        cotizacion = crear_cotizacion_proveedor(
            solicitud=self.solicitud, usuario=self.compras, datos=datos,
            partidas=[partida], clave_idempotencia=uuid.uuid4(),
        )
        self.assertEqual(cotizacion.partidas.get().cantidad_ofertada, Decimal("6"))

    def test_nueva_revision_sustituye_sin_mutar_version_anterior(self):
        primera = self.solicitar()
        decidir_validacion_alcance(
            validacion_id=primera.pk, usuario=self.direccion,
            decision="AUTORIZAR", observaciones="Primera",
            clave_idempotencia=uuid.uuid4(), decisiones=self.decisiones_validas(),
        )
        segunda = self.solicitar(justificacion="Cambió la necesidad")
        primera.refresh_from_db()
        self.assertEqual(primera.estado, ValidacionAlcanceCompra.Estado.SUSTITUIDA)
        self.assertEqual(segunda.sustituye_a, primera)
        self.assertEqual(primera.decisiones.get(partida=self.partida_1).cantidad_autorizada, Decimal("6"))

    def test_expediente_historico_conserva_limite_original(self):
        self.solicitud.flujo_comercial_version = None
        self.solicitud.save(update_fields=["flujo_comercial_version", "actualizado_en"])
        datos = {
            "proveedor": self.proveedor, "modalidad": "EN_LINEA", "moneda": "MXN",
            "tratamiento_iva": "ADICIONAL", "tasa_iva": Decimal("16"),
            "descuento": Decimal("0"), "costo_envio": Decimal("0"),
            "otros_costos": Decimal("0"), "tratamiento_iva_envio": "NO_APLICA",
            "tratamiento_iva_otros": "NO_APLICA", "costos_adicionales_confirmados": True,
        }
        cotizacion = crear_cotizacion_proveedor(
            solicitud=self.solicitud, usuario=self.compras, datos=datos,
            partidas=[{
                "partida": self.partida_1, "cantidad": Decimal("10"),
                "precio_unitario": Decimal("10"), "descripcion": "Cinta",
                "disponible": True, "tiempo_entrega": "", "observaciones": "",
                "es_alternativa": False,
            }], clave_idempotencia=uuid.uuid4(),
        )
        self.assertEqual(cotizacion.partidas.get().cantidad_ofertada, Decimal("10"))
