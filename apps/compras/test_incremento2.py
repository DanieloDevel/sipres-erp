import json
import tempfile
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse

from apps.almacen.models import (
    AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen, ProductoAlmacen,
    UnidadMedidaAlmacen, ValidacionRequisicionAlmacen,
)
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo
from apps.ventas.models import (
    Cliente, Cotizacion, ExpedienteServicio, ProductoCotizable,
    RequisicionMaterialVenta, RequisicionMaterialVentaDetalle,
)

from .forms import ProveedorForm
from .models import (
    ComparativoCompra, CotizacionProveedor, DocumentoCotizacionProveedor,
    HistorialCotizacionProveedor, HistorialSeleccionCompra,
    PartidaCotizacionProveedor, PartidaSolicitudCompra,
    Proveedor, SeleccionPropuestaCompra, SolicitudCompra,
)
from .services.cotizaciones_proveedor import (
    preparar_comparativo, presentar_ofertas_comparables, seleccionar_oferta,
    validar_alternativa,
)
from .services import crear_solicitud_desde_requisicion


PNG_MINIMO = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDAT\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


class ComprasIncrementoDosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.compras = User.objects.create_user("compras-inc2", password="test")
        cls.proyectos = User.objects.create_user("proyectos-inc2", password="test")
        cls.sin_permiso = User.objects.create_user("sin-inc2", password="test")
        modulo_compras, _ = ModuloSistema.objects.get_or_create(clave="COMPRAS", defaults={"nombre": "Compras"})
        modulo_proyectos, _ = ModuloSistema.objects.get_or_create(clave="PROYECTOS", defaults={"nombre": "Proyectos"})
        perfil = PerfilUsuarioSistema.objects.create(usuario=cls.compras, activo=True)
        PermisoUsuarioModulo.objects.create(perfil=perfil, modulo=modulo_compras, puede_ver=True, puede_crear=True, puede_editar=True)
        perfil_p = PerfilUsuarioSistema.objects.create(usuario=cls.proyectos, activo=True)
        PermisoUsuarioModulo.objects.create(perfil=perfil_p, modulo=modulo_proyectos, puede_ver=True, puede_editar=True)
        PerfilUsuarioSistema.objects.create(usuario=cls.sin_permiso, activo=True)
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza inc2", clave="PZA-I2")
        categoria = CategoriaAlmacen.objects.create(nombre="Categoría inc2")
        cls.producto = ProductoAlmacen.objects.create(codigo="PRD-I2-1", nombre="Equipo solicitado", categoria=categoria, unidad=cls.unidad)
        cls.almacen = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén inc2")
        cls.solicitud = SolicitudCompra.objects.create(
            origen=SolicitudCompra.Origen.REABASTECIMIENTO, almacen_solicitante=cls.almacen,
            motivo="Comparar proveedores", solicitada_por=cls.compras,
        )
        cls.partida1 = PartidaSolicitudCompra.objects.create(
            solicitud=cls.solicitud, producto=cls.producto, unidad=cls.unidad,
            descripcion_snapshot="Equipo solicitado", unidad_snapshot="PZA-I2",
            cantidad_solicitada=Decimal("5"), estado_revision="PROCEDE", orden=1,
        )
        cls.partida2 = PartidaSolicitudCompra.objects.create(
            solicitud=cls.solicitud, producto=cls.producto, unidad=cls.unidad,
            descripcion_snapshot="Accesorio solicitado", unidad_snapshot="PZA-I2",
            cantidad_solicitada=Decimal("3"), estado_revision="PROCEDE", orden=2,
        )
        cls.no_procede = PartidaSolicitudCompra.objects.create(
            solicitud=cls.solicitud, producto=cls.producto, unidad=cls.unidad,
            descripcion_snapshot="Material rechazado", unidad_snapshot="PZA-I2",
            cantidad_solicitada=Decimal("2"), estado_revision="NO_PROCEDE", orden=3,
        )
        cls.proveedor1 = Proveedor.objects.create(nombre="Suministros Norte", rfc="SNO010101AA1", creado_por=cls.compras, actualizado_por=cls.compras)
        cls.proveedor2 = Proveedor.objects.create(nombre="Tecnología Centro", creado_por=cls.compras, actualizado_por=cls.compras)

    def datos_propuesta(self, proveedor, partidas):
        return {
            "clave_idempotencia": str(uuid.uuid4()),
            "proveedor": proveedor.pk, "referencia": f"REF-{proveedor.pk}",
            "fecha_cotizacion": "2026-10-26", "vigencia_hasta": "2026-11-26",
            "modalidad": "EN_LINEA", "moneda": "MXN", "tratamiento_iva": "ADICIONAL",
            "tasa_iva": "16", "descuento": "10", "costo_envio": "20", "otros_costos": "5",
            "tratamiento_iva_envio": "ADICIONAL", "tratamiento_iva_otros": "ADICIONAL",
            "costos_adicionales_confirmados": "on", "tiempo_entrega": "3 días",
            "modalidad_entrega": "PAQUETERIA", "lugar_entrega": "Almacén principal",
            "observaciones": "", "condiciones_comerciales": "Pago posterior",
            "partidas_json": json.dumps(partidas),
        }

    def crear_propuesta(self, proveedor=None, partidas=None, ajustes=None):
        self.client.force_login(self.compras)
        datos = self.datos_propuesta(proveedor or self.proveedor1, partidas or [
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100", "descripcion": "Equipo"},
        ])
        datos.update(ajustes or {})
        respuesta = self.client.post(
            reverse("compras:cotizacion_nueva", args=[self.solicitud.pk]),
            datos,
        )
        self.assertEqual(respuesta.status_code, 302)
        return CotizacionProveedor.objects.latest("pk")

    def test_alta_busqueda_edicion_y_duplicado_proveedor(self):
        self.client.force_login(self.compras)
        alta = self.client.post(reverse("compras:proveedor_nuevo"), {
            "nombre": "Proveedor Nuevo", "rfc": "PNU010101AA1", "contacto": "Contacto",
            "telefono": "", "correo": "ventas@example.com", "direccion": "", "sitio_web": "",
            "numero_cliente": "", "observaciones": "", "activo": "on",
        })
        self.assertEqual(alta.status_code, 302)
        proveedor = Proveedor.objects.get(nombre="Proveedor Nuevo")
        self.client.post(reverse("compras:proveedor_editar", args=[proveedor.pk]), {
            "nombre": "Proveedor Nuevo", "rfc": "PNU010101AA1", "contacto": "Contacto actualizado",
            "telefono": "", "correo": "ventas@example.com", "direccion": "", "sitio_web": "",
            "numero_cliente": "", "observaciones": "", "activo": "on",
        })
        proveedor.refresh_from_db(); self.assertEqual(proveedor.contacto, "Contacto actualizado")
        self.assertContains(self.client.get(reverse("compras:proveedores"), {"q": "PNU"}), "Proveedor Nuevo")
        duplicado = ProveedorForm(data={"nombre": "proveedor nuevo", "rfc": "", "activo": True})
        self.assertFalse(duplicado.is_valid())

    def test_formulario_rechaza_credenciales_en_observaciones(self):
        form = ProveedorForm(data={"nombre": "Proveedor seguro", "rfc": "", "observaciones": "password: secreto", "activo": True})
        self.assertFalse(form.is_valid())

    def test_propuesta_varias_partidas_multiples_proveedores_y_parcial(self):
        primera = self.crear_propuesta(partidas=[
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"},
            {"partida_id": self.partida2.pk, "cantidad": "2", "precio_unitario": "50"},
        ])
        segunda = self.crear_propuesta(self.proveedor2, [
            {"partida_id": self.partida1.pk, "cantidad": "4", "precio_unitario": "90"},
        ])
        self.assertEqual(primera.partidas.count(), 2)
        self.assertEqual(segunda.partidas.count(), 1)
        self.assertEqual(self.solicitud.cotizaciones_proveedor.count(), 2)

    def test_reenvio_idempotente_no_duplica_propuesta(self):
        self.client.force_login(self.compras)
        datos = self.datos_propuesta(self.proveedor1, [
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"},
        ])
        url = reverse("compras:cotizacion_nueva", args=[self.solicitud.pk])
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(CotizacionProveedor.objects.count(), 1)
        self.assertEqual(PartidaCotizacionProveedor.objects.count(), 1)

    def test_edita_cotizacion_antigua_conserva_identidad_documentos_e_historial(self):
        cotizacion = self.crear_propuesta(ajustes={
            "descuento": "0", "costo_envio": "0", "otros_costos": "0",
        })
        CotizacionProveedor.objects.filter(pk=cotizacion.pk).update(
            costos_adicionales_confirmados=False,
            tratamiento_iva_envio="NO_ESPECIFICADO",
            tratamiento_iva_otros="NO_ESPECIFICADO",
        )
        documento = DocumentoCotizacionProveedor.objects.create(
            cotizacion=cotizacion,
            archivo=SimpleUploadedFile("anterior.png", PNG_MINIMO, content_type="image/png"),
            nombre="Anterior", cargado_por=self.compras,
        )
        cotizacion.refresh_from_db()
        linea = cotizacion.partidas.get()
        datos = self.datos_propuesta(self.proveedor1, [{
            "partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "95",
            "descripcion": "Equipo revisado", "disponible": True,
        }])
        datos.update({
            "version_edicion": cotizacion.version_edicion,
            "descuento": "0", "costo_envio": "0", "otros_costos": "0",
            "tratamiento_iva_envio": "NO_APLICA", "tratamiento_iva_otros": "NO_APLICA",
            "documento": SimpleUploadedFile("nuevo.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"),
        })
        self.client.force_login(self.compras)
        respuesta = self.client.post(reverse("compras:cotizacion_editar", args=[cotizacion.pk]), datos)
        self.assertEqual(respuesta.status_code, 302)
        cotizacion.refresh_from_db(); linea.refresh_from_db()
        self.assertEqual(cotizacion.pk, documento.cotizacion_id)
        self.assertTrue(cotizacion.costos_adicionales_confirmados)
        self.assertEqual(cotizacion.version_edicion, 2)
        self.assertEqual(linea.precio_unitario, Decimal("95"))
        self.assertEqual(cotizacion.documentos.count(), 2)
        historial = HistorialCotizacionProveedor.objects.get(cotizacion=cotizacion)
        self.assertFalse(historial.valores_anteriores["datos"]["costos_adicionales_confirmados"])
        self.assertTrue(historial.valores_nuevos["datos"]["costos_adicionales_confirmados"])

    def test_edicion_rechaza_version_obsoleta_y_usuario_sin_permiso(self):
        cotizacion = self.crear_propuesta()
        linea = cotizacion.partidas.get()
        datos = self.datos_propuesta(self.proveedor1, [{
            "partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "80",
        }])
        datos["version_edicion"] = 0
        self.client.force_login(self.compras)
        self.assertEqual(self.client.post(reverse("compras:cotizacion_editar", args=[cotizacion.pk]), datos).status_code, 200)
        linea.refresh_from_db()
        self.assertEqual(linea.precio_unitario, Decimal("100"))
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.post(reverse("compras:cotizacion_editar", args=[cotizacion.pk]), datos).status_code, 403)

    def test_no_procede_no_puede_cotizarse(self):
        self.client.force_login(self.compras)
        respuesta = self.client.post(reverse("compras:cotizacion_nueva", args=[self.solicitud.pk]), self.datos_propuesta(
            self.proveedor1, [{"partida_id": self.no_procede.pk, "cantidad": "1", "precio_unitario": "10"}],
        ))
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(CotizacionProveedor.objects.exists())

    def test_calculos_decimal_iva_y_costos(self):
        cotizacion = self.crear_propuesta(partidas=[{"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"}])
        self.assertEqual(cotizacion.subtotal, Decimal("500.00"))
        self.assertEqual(cotizacion.base_comparable, Decimal("490.00"))
        self.assertEqual(cotizacion.iva_calculado, Decimal("82.40"))
        self.assertEqual(cotizacion.total_comparable, Decimal("597.40"))

    def test_iva_incluido_se_desglosa_sin_sumarse_dos_veces(self):
        cotizacion = self.crear_propuesta(
            partidas=[{"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "116"}],
            ajustes={"tratamiento_iva": "INCLUIDO", "descuento": "0", "costo_envio": "0", "otros_costos": "0"},
        )
        self.assertEqual(cotizacion.subtotal, Decimal("580.00"))
        self.assertEqual(cotizacion.iva_calculado, Decimal("80.00"))
        self.assertEqual(cotizacion.total_final, Decimal("580.00"))

    def test_costos_globales_multiproducto_no_se_prorratean_ni_duplican(self):
        cotizacion = self.crear_propuesta(partidas=[
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"},
            {"partida_id": self.partida2.pk, "cantidad": "3", "precio_unitario": "50"},
        ])
        self.assertEqual(cotizacion.total_final, Decimal("771.40"))
        for oferta in cotizacion.partidas.all():
            costo, motivo = oferta.costo_final_comparable()
            self.assertIsNone(costo)
            self.assertIn("sin prorrateo", motivo)

    def test_descuento_mayor_al_subtotal_revierte_toda_la_propuesta(self):
        self.client.force_login(self.compras)
        datos = self.datos_propuesta(self.proveedor1, [
            {"partida_id": self.partida1.pk, "cantidad": "1", "precio_unitario": "10"},
        ])
        datos["descuento"] = "11"
        respuesta = self.client.post(reverse("compras:cotizacion_nueva", args=[self.solicitud.pk]), datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(CotizacionProveedor.objects.exists())
        self.assertFalse(PartidaCotizacionProveedor.objects.exists())

    def test_precio_mas_bajo_y_advertencia_se_muestran_una_sola_vez(self):
        ajustes = {"descuento": "0", "costo_envio": "0", "otros_costos": "0"}
        self.crear_propuesta(self.proveedor1, ajustes=ajustes)
        self.crear_propuesta(self.proveedor2, [
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "90"},
        ], ajustes)
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:comparativo", args=[self.solicitud.pk]))
        self.assertContains(respuesta, "Precio más bajo", count=1)
        self.assertContains(respuesta, "Es la oferta de menor costo comparable", count=1)

    def test_empate_monedas_distintas_y_cantidad_parcial(self):
        ajustes = {"descuento": "0", "costo_envio": "0", "otros_costos": "0"}
        self.crear_propuesta(self.proveedor1, ajustes=ajustes)
        self.crear_propuesta(self.proveedor2, ajustes=ajustes)
        partidas = presentar_ofertas_comparables([self.partida1])
        self.assertEqual([o.indicador_precio for o in partidas[0].ofertas_presentadas], ["EMPATE", "EMPATE"])

        CotizacionProveedor.objects.filter(proveedor=self.proveedor2).update(moneda="USD")
        partidas = presentar_ofertas_comparables([self.partida1])
        self.assertTrue(all(o.costo_final_linea is None for o in partidas[0].ofertas_presentadas))
        self.assertTrue(all("monedas diferentes" in o.motivo_comparacion for o in partidas[0].ofertas_presentadas))

        parcial = self.crear_propuesta(self.proveedor1, [
            {"partida_id": self.partida2.pk, "cantidad": "2", "precio_unitario": "90"},
        ], ajustes).partidas.get()
        costo, motivo = parcial.costo_final_comparable()
        self.assertIsNone(costo)
        self.assertIn("parcial", motivo)

    def test_fiscalidad_no_especificada_no_se_presenta_como_comparable(self):
        self.client.force_login(self.compras)
        datos = self.datos_propuesta(self.proveedor1, [
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"},
        ])
        datos["tratamiento_iva"] = "NO_ESPECIFICADO"
        self.assertEqual(self.client.post(reverse("compras:cotizacion_nueva", args=[self.solicitud.pk]), datos).status_code, 302)
        cotizacion = CotizacionProveedor.objects.get()
        self.assertEqual(cotizacion.iva_productos, Decimal("0"))
        self.assertEqual(cotizacion.iva_calculado, Decimal("4.00"))
        self.assertFalse(cotizacion.comparabilidad_completa)

    def test_comparativo_seleccion_historial_y_cambio(self):
        uno = self.crear_propuesta()
        dos = self.crear_propuesta(self.proveedor2)
        oferta1 = uno.partidas.get(); oferta2 = dos.partidas.get()
        seleccionar_oferta(solicitud_id=self.solicitud.pk, partida_id=self.partida1.pk, oferta_id=oferta1.pk, cantidad=Decimal("5"), justificacion="Mejor plazo", usuario=self.compras)
        seleccionar_oferta(solicitud_id=self.solicitud.pk, partida_id=self.partida1.pk, oferta_id=oferta2.pk, cantidad=Decimal("4"), justificacion="Mejor precio", usuario=self.compras)
        seleccion = SeleccionPropuestaCompra.objects.get(partida_solicitud=self.partida1)
        self.assertEqual(seleccion.oferta, oferta2)
        self.assertEqual(HistorialSeleccionCompra.objects.filter(seleccion=seleccion).count(), 2)
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:comparativo", args=[self.solicitud.pk]))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Comparativo de proveedores")
        self.assertContains(respuesta, "Mejor precio")

    def test_alternativa_reabastecimiento_no_reabre_decision_tecnica(self):
        cotizacion = self.crear_propuesta(partidas=[{"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100", "es_alternativa": True}])
        oferta = cotizacion.partidas.get()
        self.assertEqual(oferta.estado_tecnico, "NO_REQUIERE")
        seleccion = seleccionar_oferta(solicitud_id=self.solicitud.pk, partida_id=self.partida1.pk, oferta_id=oferta.pk, cantidad=Decimal("5"), justificacion="Alternativa de stock", usuario=self.compras)
        self.assertEqual(seleccion.oferta, oferta)

    def test_alternativa_servicio_bloqueada_hasta_validacion_proyectos(self):
        cliente = Cliente.objects.create(nombre_comercial="Cliente técnico inc2")
        expediente = ExpedienteServicio.objects.create(cliente=cliente, descripcion_solicitud="Servicio técnico")
        cotizacion_venta = Cotizacion.objects.create(expediente=expediente, cliente=cliente, asunto="Alternativa técnica")
        requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion_venta, expediente=expediente, cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
            proyectos_reviso_resultado_almacen=True,
        )
        concepto = ProductoCotizable.objects.create(
            nombre="Equipo original inc2", descripcion_cotizacion="Equipo original inc2",
            tipo=ProductoCotizable.TipoConcepto.MATERIAL, unidad_cotizacion="PZA",
        )
        detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=requisicion, producto_cotizable=concepto, partida=1,
            tipo="MATERIAL", descripcion="Equipo original inc2",
            cantidad_requerida=Decimal("2"), unidad="PZA",
        )
        ValidacionRequisicionAlmacen.objects.create(
            requisicion=requisicion, detalle_requisicion=detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            cantidad_requerida=Decimal("2"), cantidad_cubierta=Decimal("0"),
            decision_proyectos=ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_SOLICITADO,
            decision_proyectos_por=self.proyectos,
        )
        solicitud_servicio, _ = crear_solicitud_desde_requisicion(
            requisicion_id=requisicion.pk, usuario=self.compras,
        )
        partida_servicio = solicitud_servicio.partidas.get()
        partida_servicio.estado_revision = PartidaSolicitudCompra.EstadoRevision.PROCEDE
        partida_servicio.save(update_fields=["estado_revision"])
        self.solicitud = solicitud_servicio
        cotizacion = self.crear_propuesta(partidas=[{"partida_id": partida_servicio.pk, "cantidad": "2", "precio_unitario": "100", "descripcion": "Modelo alternativo", "es_alternativa": True}])
        oferta = cotizacion.partidas.get()
        self.assertEqual(oferta.estado_tecnico, "PENDIENTE")
        with self.assertRaises(ValidationError):
            seleccionar_oferta(solicitud_id=solicitud_servicio.pk, partida_id=partida_servicio.pk, oferta_id=oferta.pk, cantidad=Decimal("2"), justificacion="Alternativa", usuario=self.compras)
        self.client.force_login(self.proyectos)
        self.assertEqual(self.client.get(reverse("compras:comparativo", args=[solicitud_servicio.pk])).status_code, 200)
        validar_alternativa(oferta_id=oferta.pk, decision="APROBADA", observaciones="Compatible", usuario=self.proyectos)
        seleccion = seleccionar_oferta(solicitud_id=solicitud_servicio.pk, partida_id=partida_servicio.pk, oferta_id=oferta.pk, cantidad=Decimal("2"), justificacion="Validada", usuario=self.compras)
        self.assertEqual(seleccion.oferta, oferta)

    def test_preparado_no_autoriza_gasto(self):
        cotizacion = self.crear_propuesta(partidas=[
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"},
            {"partida_id": self.partida2.pk, "cantidad": "3", "precio_unitario": "50"},
        ])
        for oferta in cotizacion.partidas.all():
            seleccionar_oferta(solicitud_id=self.solicitud.pk, partida_id=oferta.partida_solicitud_id, oferta_id=oferta.pk, cantidad=oferta.cantidad_ofertada, justificacion="Conveniente", usuario=self.compras)
        comparativo = preparar_comparativo(solicitud_id=self.solicitud.pk, usuario=self.compras)
        self.assertEqual(comparativo.estado, ComparativoCompra.Estado.PREPARADO)
        self.assertFalse(hasattr(comparativo, "autorizado_por"))

    def test_bandeja_recupera_comparativo_preparado_con_selecciones(self):
        cotizacion = self.crear_propuesta(partidas=[
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"},
            {"partida_id": self.partida2.pk, "cantidad": "3", "precio_unitario": "50"},
        ])
        for oferta in cotizacion.partidas.all():
            seleccionar_oferta(
                solicitud_id=self.solicitud.pk,
                partida_id=oferta.partida_solicitud_id,
                oferta_id=oferta.pk,
                cantidad=oferta.cantidad_ofertada,
                justificacion="Selección recuperable",
                usuario=self.compras,
            )
        comparativo = preparar_comparativo(solicitud_id=self.solicitud.pk, usuario=self.compras)
        self.client.force_login(self.compras)
        bandeja = self.client.get(reverse("compras:comparativos_compra"), {
            "q": self.solicitud.folio, "estado": ComparativoCompra.Estado.PREPARADO,
        })
        self.assertEqual(bandeja.status_code, 200)
        self.assertContains(bandeja, self.solicitud.folio)
        self.assertContains(bandeja, "Preparado para autorización")
        self.assertContains(bandeja, self.proveedor1.nombre)
        detalle = self.client.get(reverse("compras:comparativo", args=[self.solicitud.pk]))
        self.assertContains(detalle, "Selección recuperable", count=2)
        self.assertContains(detalle, self.compras.username)
        self.assertNotContains(detalle, ">Preparar para autorización</button>")
        comparativo.refresh_from_db()
        self.assertEqual(comparativo.selecciones.count(), 2)

    def test_solicitudes_separa_revision_y_estado_comercial(self):
        oferta = self.crear_propuesta().partidas.get()
        seleccionar_oferta(
            solicitud_id=self.solicitud.pk, partida_id=self.partida1.pk,
            oferta_id=oferta.pk, cantidad=Decimal("5"),
            justificacion="Seguimiento", usuario=self.compras,
        )
        self.client.force_login(self.compras)
        respuesta = self.client.get(reverse("compras:solicitudes"))
        self.assertContains(respuesta, "Revisión")
        self.assertContains(respuesta, "Comparativo comercial")
        self.assertContains(respuesta, "En preparación")
        self.assertContains(respuesta, reverse("compras:comparativo", args=[self.solicitud.pk]))

    def test_bandeja_comparativos_requiere_permiso_compras_ver(self):
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.get(reverse("compras:comparativos_compra")).status_code, 403)

    def test_editar_oferta_seleccionada_reabre_comparativo_y_revalida_costos(self):
        ajustes = {"descuento": "0", "costo_envio": "0", "otros_costos": "0"}
        cotizacion = self.crear_propuesta(partidas=[
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "100"},
            {"partida_id": self.partida2.pk, "cantidad": "3", "precio_unitario": "50"},
        ], ajustes=ajustes)
        for oferta in cotizacion.partidas.all():
            seleccionar_oferta(
                solicitud_id=self.solicitud.pk, partida_id=oferta.partida_solicitud_id,
                oferta_id=oferta.pk, cantidad=oferta.cantidad_ofertada,
                justificacion="Preparación inicial", usuario=self.compras,
            )
        comparativo = preparar_comparativo(solicitud_id=self.solicitud.pk, usuario=self.compras)
        self.assertEqual(comparativo.estado, ComparativoCompra.Estado.PREPARADO)
        datos = self.datos_propuesta(self.proveedor1, [
            {"partida_id": self.partida1.pk, "cantidad": "5", "precio_unitario": "99"},
            {"partida_id": self.partida2.pk, "cantidad": "3", "precio_unitario": "50"},
        ])
        datos.update(ajustes)
        datos["version_edicion"] = cotizacion.version_edicion
        self.client.force_login(self.compras)
        self.assertEqual(self.client.post(reverse("compras:cotizacion_editar", args=[cotizacion.pk]), datos).status_code, 302)
        comparativo.refresh_from_db()
        self.assertEqual(comparativo.estado, ComparativoCompra.Estado.EN_PREPARACION)
        self.assertIsNone(comparativo.preparado_por)

        CotizacionProveedor.objects.filter(pk=cotizacion.pk).update(costos_adicionales_confirmados=False)
        with self.assertRaises(ValidationError):
            preparar_comparativo(solicitud_id=self.solicitud.pk, usuario=self.compras)

    def test_usuario_sin_permiso_no_modifica_propuestas(self):
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.post(reverse("compras:proveedor_nuevo"), {}).status_code, 403)
        self.assertEqual(self.client.post(reverse("compras:cotizacion_nueva", args=[self.solicitud.pk]), {}).status_code, 403)
        cotizacion = self.crear_propuesta()
        oferta = cotizacion.partidas.get()
        self.client.force_login(self.sin_permiso)
        self.assertEqual(self.client.post(
            reverse("compras:seleccionar_oferta", args=[self.solicitud.pk, self.partida1.pk]),
            {"oferta_id": oferta.pk, "cantidad": "1", "justificacion": "No autorizado"},
        ).status_code, 403)

    def test_documento_protegido_por_permiso(self):
        with tempfile.TemporaryDirectory() as media:
            with self.settings(MEDIA_ROOT=media):
                cotizacion = self.crear_propuesta()
                documento = DocumentoCotizacionProveedor.objects.create(
                    cotizacion=cotizacion,
                    archivo=SimpleUploadedFile("evidencia.png", PNG_MINIMO, content_type="image/png"),
                    nombre="Evidencia", cargado_por=self.compras,
                )
                self.client.force_login(self.sin_permiso)
                self.assertEqual(self.client.get(reverse("compras:documento_cotizacion", args=[documento.pk])).status_code, 403)
                self.client.force_login(self.compras)
                self.assertEqual(self.client.get(reverse("compras:documento_cotizacion", args=[documento.pk])).status_code, 200)
                with self.assertRaises(ProtectedError):
                    cotizacion.delete()
                self.assertTrue(DocumentoCotizacionProveedor.objects.filter(pk=documento.pk).exists())

    def test_historial_impide_eliminacion_fisica_de_seleccion_y_comparativo(self):
        cotizacion = self.crear_propuesta()
        oferta = cotizacion.partidas.get()
        seleccion = seleccionar_oferta(
            solicitud_id=self.solicitud.pk, partida_id=self.partida1.pk,
            oferta_id=oferta.pk, cantidad=Decimal("5"),
            justificacion="Selección trazable", usuario=self.compras,
        )
        with self.assertRaises(ProtectedError):
            seleccion.delete()
        with self.assertRaises(ProtectedError):
            seleccion.comparativo.delete()

    def test_no_modifica_inventario(self):
        antes = ExistenciaAlmacen.objects.count()
        self.crear_propuesta()
        self.assertEqual(ExistenciaAlmacen.objects.count(), antes)
