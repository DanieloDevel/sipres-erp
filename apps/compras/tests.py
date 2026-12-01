from decimal import Decimal
import json
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.almacen.models import (
    AlmacenFisico, ExistenciaAlmacen, ProductoAlmacen, UnidadMedidaAlmacen,
    CategoriaAlmacen, UbicacionAlmacen, ValidacionRequisicionAlmacen,
)
from apps.sistema.models import (
    ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo, RolSistema,
)
from apps.ventas.models import (
    Cliente, Cotizacion, ExpedienteServicio, ProductoCotizable,
    RequisicionMaterialVenta, RequisicionMaterialVentaDetalle,
)
from apps.ventas.test_helpers_folios import crear_cotizacion_con_folio_prueba

from .forms import SolicitudReabastecimientoForm
from .models import DestinoSolicitudCompra, PartidaSolicitudCompra, SolicitudCompra
from .services import crear_solicitud_desde_requisicion, revisar_partida_solicitud


class ComprasIncrementoUnoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.usuario_compras = User.objects.create_user("compras-operativo", password="test")
        cls.usuario_almacen = User.objects.create_user("almacen-operativo", password="test")
        cls.usuario_sin_permiso = User.objects.create_user("sin-compras", password="test")
        cls.perfil_compras = PerfilUsuarioSistema.objects.create(usuario=cls.usuario_compras, activo=True)
        cls.perfil_almacen = PerfilUsuarioSistema.objects.create(usuario=cls.usuario_almacen, activo=True)
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario_sin_permiso, activo=True)
        modulo_compras, _ = ModuloSistema.objects.get_or_create(clave="COMPRAS", defaults={"nombre": "Compras"})
        modulo_almacen, _ = ModuloSistema.objects.get_or_create(clave="ALMACEN", defaults={"nombre": "Almacén"})
        modulo_proyectos, _ = ModuloSistema.objects.get_or_create(clave="PROYECTOS", defaults={"nombre": "Proyectos"})
        PermisoUsuarioModulo.objects.create(
            perfil=cls.perfil_compras, modulo=modulo_compras,
            puede_ver=True, puede_crear=True, puede_editar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.perfil_compras, modulo=modulo_proyectos,
            puede_ver=True, puede_editar=True,
        )
        PermisoUsuarioModulo.objects.create(
            perfil=cls.perfil_almacen, modulo=modulo_almacen,
            puede_ver=True, puede_preparar_material=True,
        )
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-COMP")
        categoria = CategoriaAlmacen.objects.create(nombre="Compras prueba")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="PRD-COMP-1", nombre="Material catalogado",
            categoria=categoria, unidad=cls.unidad,
        )
        cls.productos_adicionales = [ProductoAlmacen.objects.create(
            codigo=f"PRD-COMP-{indice}", nombre=f"Material catalogado {indice}",
            categoria=categoria, unidad=cls.unidad,
        ) for indice in range(2, 6)]
        cls.almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS, nombre="Almacén Compras Test"
        )
        cliente = Cliente.objects.create(nombre_comercial="Cliente Compras Test")
        expediente = ExpedienteServicio.objects.create(
            cliente=cliente, descripcion_solicitud="Servicio para compras"
        )
        cotizacion = crear_cotizacion_con_folio_prueba(
            expediente=expediente, cliente=cliente, asunto="Compra requerida"
        )
        cls.requisicion = RequisicionMaterialVenta.objects.create(
            cotizacion=cotizacion, expediente=expediente, cliente=cliente,
            estado=RequisicionMaterialVenta.EstadoRequisicion.LISTA_PARA_COMPRAS,
            proyectos_reviso_resultado_almacen=True,
        )
        concepto = ProductoCotizable.objects.create(
            nombre="Material faltante", descripcion_cotizacion="Material faltante",
            tipo=ProductoCotizable.TipoConcepto.MATERIAL, unidad_cotizacion="PZA",
        )
        cls.detalle = RequisicionMaterialVentaDetalle.objects.create(
            requisicion=cls.requisicion, producto_cotizable=concepto,
            partida=1, tipo="MATERIAL", descripcion="Material faltante",
            cantidad_requerida=Decimal("7.00"), unidad="PZA",
        )
        cls.validacion = ValidacionRequisicionAlmacen.objects.create(
            requisicion=cls.requisicion, detalle_requisicion=cls.detalle,
            estado=ValidacionRequisicionAlmacen.EstadoValidacion.NO_DISPONIBLE,
            cantidad_requerida=Decimal("7.00"), cantidad_cubierta=Decimal("0.00"),
            decision_proyectos=ValidacionRequisicionAlmacen.DecisionProyectos.COMPRAR_SOLICITADO,
            decision_proyectos_por=cls.usuario_compras,
        )

    def test_necesidad_servicio_es_idempotente_y_trazable(self):
        primera, creada = crear_solicitud_desde_requisicion(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
        segunda, creada_segunda = crear_solicitud_desde_requisicion(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
        self.assertTrue(creada)
        self.assertFalse(creada_segunda)
        self.assertEqual(primera.pk, segunda.pk)
        self.assertEqual(SolicitudCompra.objects.count(), 1)
        self.assertEqual(PartidaSolicitudCompra.objects.count(), 1)
        partida = primera.partidas.get()
        self.assertEqual(partida.validacion_origen, self.validacion)
        self.assertEqual(partida.cantidad_solicitada, Decimal("7.00"))
        destino = partida.destinos.get()
        self.assertEqual(destino.detalle_requisicion, self.detalle)
        self.assertEqual(destino.tipo, DestinoSolicitudCompra.Tipo.SERVICIO)

    def test_reabastecimiento_manual_no_modifica_inventario(self):
        self.client.force_login(self.usuario_almacen)
        existencias_antes = ExistenciaAlmacen.objects.count()
        respuesta = self.client.post(reverse("almacen:solicitud_compra_nueva"), {
            "clave_idempotencia": uuid.uuid4(),
            "partidas_json": json.dumps([{"producto_id": self.producto.pk, "cantidad": "12.50"}]),
            "almacen": self.almacen.pk,
            "motivo": "Recuperar nivel de stock", "prioridad": "ALTA",
        })
        self.assertRedirects(
            respuesta, f"{reverse('almacen:solicitudes_compra_enviadas')}?embed=1",
            fetch_redirect_response=False,
        )
        solicitud = SolicitudCompra.objects.get(origen=SolicitudCompra.Origen.REABASTECIMIENTO)
        self.assertEqual(solicitud.partidas.get().producto, self.producto)
        self.assertEqual(solicitud.partidas.get().cantidad_solicitada, Decimal("12.50"))
        self.assertEqual(ExistenciaAlmacen.objects.count(), existencias_antes)

    def test_cinco_partidas_crean_una_sola_solicitud_con_destinos_consistentes(self):
        productos = [self.producto, *self.productos_adicionales]
        partidas = [{"producto_id": producto.pk, "cantidad": str(indice)} for indice, producto in enumerate(productos, 1)]
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.post(reverse("almacen:solicitud_compra_nueva"), {
            "clave_idempotencia": uuid.uuid4(), "partidas_json": json.dumps(partidas),
            "almacen": self.almacen.pk, "motivo": "Reabastecimiento multiproducto",
            "prioridad": "ALTA",
        })
        self.assertEqual(respuesta.status_code, 302)
        solicitud = SolicitudCompra.objects.get(origen=SolicitudCompra.Origen.REABASTECIMIENTO)
        self.assertEqual(solicitud.partidas.count(), 5)
        for indice, partida in enumerate(solicitud.partidas.all(), 1):
            self.assertEqual(partida.orden, indice)
            self.assertEqual(partida.destinos.count(), 1)
            self.assertEqual(partida.destinos.get().cantidad_asignada, partida.cantidad_solicitada)

    def test_material_descriptivo_no_crea_producto(self):
        productos_antes = ProductoAlmacen.objects.count()
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.post(reverse("almacen:solicitud_compra_nueva"), {
            "clave_idempotencia": uuid.uuid4(),
            "partidas_json": json.dumps([{
                "producto_id": None, "descripcion": "Conector especial por confirmar",
                "unidad_id": self.unidad.pk, "cantidad": "4",
            }]),
            "almacen": self.almacen.pk, "motivo": "Material aún no catalogado", "prioridad": "NORMAL",
        })
        self.assertEqual(respuesta.status_code, 302)
        partida = PartidaSolicitudCompra.objects.get()
        self.assertIsNone(partida.producto)
        self.assertTrue(partida.producto_requiere_alta)
        self.assertEqual(ProductoAlmacen.objects.count(), productos_antes)

    def test_reenvio_reabastecimiento_no_duplica_solicitud(self):
        clave = uuid.uuid4()
        datos = {
            "clave_idempotencia": clave,
            "partidas_json": json.dumps([{"producto_id": self.producto.pk, "cantidad": "3"}]),
            "almacen": self.almacen.pk, "motivo": "Stock preventivo",
            "prioridad": "NORMAL",
        }
        self.client.force_login(self.usuario_almacen)
        self.assertEqual(self.client.post(reverse("almacen:solicitud_compra_nueva"), datos).status_code, 302)
        self.assertEqual(self.client.post(reverse("almacen:solicitud_compra_nueva"), datos).status_code, 302)
        self.assertEqual(SolicitudCompra.objects.filter(clave_idempotencia=clave).count(), 1)

    def test_material_no_catalogado_requiere_descripcion_y_unidad(self):
        formulario = SolicitudReabastecimientoForm(data={
            "clave_idempotencia": uuid.uuid4(),
            "partidas_json": json.dumps([{"producto_id": None, "descripcion": "", "unidad_id": "", "cantidad": "2"}]),
            "almacen": self.almacen.pk,
            "motivo": "Necesidad operativa", "prioridad": "NORMAL",
        })
        self.assertFalse(formulario.is_valid())
        self.assertIn("partidas_json", formulario.errors)

    def test_producto_repetido_se_rechaza_sin_persistencia_parcial(self):
        formulario = SolicitudReabastecimientoForm(data={
            "clave_idempotencia": uuid.uuid4(),
            "partidas_json": json.dumps([
                {"producto_id": self.producto.pk, "cantidad": "2"},
                {"producto_id": self.producto.pk, "cantidad": "3"},
            ]),
            "almacen": self.almacen.pk, "motivo": "Duplicado", "prioridad": "NORMAL",
        })
        self.assertFalse(formulario.is_valid())
        self.assertIn("no puede repetirse", str(formulario.errors))

    def test_usuario_sin_compras_no_accede_a_bandeja(self):
        self.client.force_login(self.usuario_sin_permiso)
        self.assertEqual(self.client.get(reverse("compras:solicitudes")).status_code, 403)

    def test_usuario_compras_consulta_bandeja_y_detalle(self):
        solicitud, _ = crear_solicitud_desde_requisicion(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
        self.client.force_login(self.usuario_compras)
        respuesta = self.client.get(reverse("compras:solicitudes"), {"origen": "SERVICIO"})
        self.assertContains(respuesta, solicitud.folio)
        detalle = self.client.get(reverse("compras:solicitud_detalle", args=[solicitud.pk]))
        self.assertContains(detalle, self.requisicion.folio)
        self.assertContains(detalle, "no constituye una compra autorizada")
        listado = self.client.get(reverse("compras:solicitudes"))
        self.assertContains(listado, "Ver requisición")
        self.assertNotContains(listado, 'href="/almacen/?embed=1"')

    def test_revision_individual_deriva_estado_y_no_autoriza_compra(self):
        solicitud, _ = crear_solicitud_desde_requisicion(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
        partida = solicitud.partidas.get()
        decision_tecnica = self.validacion.decision_proyectos
        self.client.force_login(self.usuario_compras)
        respuesta = self.client.post(
            reverse("compras:revisar_partida", args=[solicitud.pk, partida.pk]),
            {"decision": "NO_PROCEDE", "observaciones": "No cumple la política interna."},
        )
        self.assertEqual(respuesta.status_code, 302)
        solicitud.refresh_from_db(); partida.refresh_from_db(); self.validacion.refresh_from_db()
        self.assertEqual(partida.estado_revision, PartidaSolicitudCompra.EstadoRevision.NO_PROCEDE)
        self.assertEqual(solicitud.estado, SolicitudCompra.Estado.NO_PROCEDE)
        self.assertEqual(self.validacion.decision_proyectos, decision_tecnica)
        self.assertEqual(ExistenciaAlmacen.objects.count(), 0)

    def test_no_procede_exige_motivo_y_permiso(self):
        solicitud, _ = crear_solicitud_desde_requisicion(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
        partida = solicitud.partidas.get()
        self.client.force_login(self.usuario_compras)
        self.client.post(reverse("compras:revisar_partida", args=[solicitud.pk, partida.pk]), {
            "decision": "NO_PROCEDE", "observaciones": "",
        })
        partida.refresh_from_db()
        self.assertEqual(partida.estado_revision, PartidaSolicitudCompra.EstadoRevision.PENDIENTE)
        self.client.force_login(self.usuario_sin_permiso)
        self.assertEqual(self.client.post(
            reverse("compras:revisar_partida", args=[solicitud.pk, partida.pk]),
            {"decision": "PROCEDE", "observaciones": ""},
        ).status_code, 403)

    def test_documento_contiene_todas_las_partidas(self):
        clave = uuid.uuid4()
        self.client.force_login(self.usuario_almacen)
        self.client.post(reverse("almacen:solicitud_compra_nueva"), {
            "clave_idempotencia": clave,
            "partidas_json": json.dumps([
                {"producto_id": self.producto.pk, "cantidad": "2"},
                {"producto_id": self.productos_adicionales[0].pk, "cantidad": "3"},
            ]),
            "almacen": self.almacen.pk, "motivo": "Documento", "prioridad": "NORMAL",
        })
        solicitud = SolicitudCompra.objects.get(clave_idempotencia=clave)
        self.client.force_login(self.usuario_compras)
        respuesta = self.client.get(reverse("compras:solicitud_documento", args=[solicitud.pk]))
        self.assertContains(respuesta, self.producto.nombre)
        self.assertContains(respuesta, self.productos_adicionales[0].nombre)
        self.assertContains(respuesta, "No constituye autorización")

    def test_busqueda_ajax_filtra_sin_cargar_catalogo_completo(self):
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.get(reverse("compras:buscar_productos"), {
            "q": "PRD-COMP-1", "almacen": self.almacen.pk,
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["resultados"][0]["id"], self.producto.pk)

    def test_busqueda_reabastecimiento_por_campos_ampliados(self):
        self.producto.codigo_barras = "000123456789"
        self.producto.sku = "SKU-UNICO-COMP"
        self.producto.modelo = "MOD-UNICO-COMP"
        self.producto.descripcion = "Texto distintivo reabastecimiento"
        self.producto.save()
        self.client.force_login(self.usuario_almacen)
        for q in ("000123456789", "SKU-UNICO-COMP", "MOD-UNICO-COMP", "Texto distintivo"):
            with self.subTest(q=q):
                respuesta = self.client.get(reverse("compras:buscar_productos"), {"q": q, "almacen": self.almacen.pk})
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual([r["id"] for r in respuesta.json()["resultados"]], [self.producto.pk])

    def test_catalogo_ajax_incluye_producto_sin_posicion_y_no_escribe_datos(self):
        self.client.force_login(self.usuario_almacen)
        conteos_antes = (
            ProductoAlmacen.objects.count(), ExistenciaAlmacen.objects.count(),
            SolicitudCompra.objects.count(),
        )
        respuesta = self.client.get(reverse("compras:buscar_productos"), {
            "q": self.producto.codigo, "almacen": self.almacen.pk,
        })
        self.assertEqual(respuesta.status_code, 200)
        resultado = respuesta.json()["resultados"][0]
        self.assertEqual(resultado["id"], self.producto.pk)
        self.assertEqual(Decimal(resultado["existencia"]), Decimal("0.000"))
        self.assertEqual(resultado["estado_stock"], "SIN_EXISTENCIAS")
        self.assertEqual(conteos_antes, (
            ProductoAlmacen.objects.count(), ExistenciaAlmacen.objects.count(),
            SolicitudCompra.objects.count(),
        ))

    def test_stock_bajo_usa_disponible_estrictamente_menor_al_minimo(self):
        ubicacion = UbicacionAlmacen.objects.create(
            almacen=self.almacen, nombre="Rack prueba", rack="R-BAJO"
        )
        self.producto.stock_minimo = Decimal("10.00")
        self.producto.save(update_fields=["stock_minimo"])
        ExistenciaAlmacen.objects.create(
            producto=self.producto, ubicacion=ubicacion,
            cantidad_total=Decimal("6.000"), cantidad_reservada=Decimal("3.000"),
            cantidad_disponible=Decimal("3.000"),
        )
        producto_igual = self.productos_adicionales[0]
        producto_igual.stock_minimo = Decimal("10.00")
        producto_igual.save(update_fields=["stock_minimo"])
        ExistenciaAlmacen.objects.create(
            producto=producto_igual, ubicacion=ubicacion,
            cantidad_total=Decimal("10.000"), cantidad_reservada=Decimal("0.000"),
            cantidad_disponible=Decimal("10.000"),
        )
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.get(reverse("compras:buscar_productos"), {
            "almacen": self.almacen.pk, "stock_bajo": "1",
        })
        ids = {item["id"] for item in respuesta.json()["resultados"]}
        self.assertIn(self.producto.pk, ids)
        self.assertNotIn(producto_igual.pk, ids)

    def test_stock_bajo_incluye_sin_posicion_con_minimo_positivo_y_excluye_minimo_cero(self):
        self.producto.stock_minimo = Decimal("5.00")
        self.producto.save(update_fields=["stock_minimo"])
        producto_sin_minimo = self.productos_adicionales[0]
        self.assertEqual(producto_sin_minimo.stock_minimo, Decimal("0.00"))
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.get(reverse("compras:buscar_productos"), {
            "almacen": self.almacen.pk, "stock_bajo": "1",
        })
        ids = {item["id"] for item in respuesta.json()["resultados"]}
        self.assertIn(self.producto.pk, ids)
        self.assertNotIn(producto_sin_minimo.pk, ids)

    def test_catalogo_suma_multiples_ubicaciones_y_filtra_rack_sin_duplicar(self):
        ubicacion_a = UbicacionAlmacen.objects.create(
            almacen=self.almacen, nombre="Ubicación A", rack="R-MULTI"
        )
        ubicacion_b = UbicacionAlmacen.objects.create(
            almacen=self.almacen, nombre="Ubicación B", rack="R-MULTI"
        )
        for ubicacion, total, reservada in (
            (ubicacion_a, "7.000", "2.000"), (ubicacion_b, "5.000", "1.000"),
        ):
            ExistenciaAlmacen.objects.create(
                producto=self.producto, ubicacion=ubicacion,
                cantidad_total=Decimal(total), cantidad_reservada=Decimal(reservada),
                cantidad_disponible=Decimal(total) - Decimal(reservada),
            )
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.get(reverse("compras:buscar_productos"), {
            "almacen": self.almacen.pk, "rack": "R-MULTI",
        })
        resultados = [
            item for item in respuesta.json()["resultados"]
            if item["id"] == self.producto.pk
        ]
        self.assertEqual(len(resultados), 1)
        self.assertEqual(Decimal(resultados[0]["existencia"]), Decimal("9.000"))
        self.assertEqual(resultados[0]["racks"], ["R-MULTI"])

    def test_catalogo_filtra_categoria_y_busca_codigo_con_texto_acentuado(self):
        categoria = CategoriaAlmacen.objects.create(nombre="Categoría eléctrica")
        producto = ProductoAlmacen.objects.create(
            codigo="PRD-ÁCIDO-01", nombre="Conector de señal",
            descripcion="Conexión técnica", categoria=categoria, unidad=self.unidad,
        )
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.get(reverse("compras:buscar_productos"), {
            "q": "ACIDO", "categoria": categoria.pk,
        })
        self.assertEqual(
            [item["id"] for item in respuesta.json()["resultados"]], [producto.pk]
        )

    def test_catalogo_ajax_exige_permiso_de_preparar_material(self):
        self.client.force_login(self.usuario_sin_permiso)
        respuesta = self.client.get(reverse("compras:buscar_productos"))
        self.assertEqual(respuesta.status_code, 403)

    def test_almacen_consulta_solicitud_enviada_una_sola_vez_y_solo_lectura(self):
        clave = uuid.uuid4()
        self.client.force_login(self.usuario_almacen)
        self.client.post(reverse("almacen:solicitud_compra_nueva"), {
            "clave_idempotencia": clave,
            "partidas_json": json.dumps([{"producto_id": self.producto.pk, "cantidad": "2"}]),
            "almacen": self.almacen.pk, "motivo": "Seguimiento", "prioridad": "NORMAL",
        })
        solicitud = SolicitudCompra.objects.get(clave_idempotencia=clave)
        listado = self.client.get(reverse("almacen:solicitudes_compra_enviadas"))
        self.assertEqual(listado.status_code, 200)
        self.assertContains(listado, solicitud.folio)
        self.assertEqual(SolicitudCompra.objects.filter(clave_idempotencia=clave).count(), 1)
        detalle = self.client.get(reverse("almacen:solicitud_compra_detalle", args=[solicitud.pk]))
        self.assertContains(detalle, "Seguimiento de solo lectura")
        self.assertNotContains(detalle, "Guardar revisión")
        self.assertNotContains(detalle, '<select class="form-select form-select-sm')

    def test_almacen_lee_decision_y_motivo_pero_post_directo_es_403(self):
        clave = uuid.uuid4()
        self.client.force_login(self.usuario_almacen)
        self.client.post(reverse("almacen:solicitud_compra_nueva"), {
            "clave_idempotencia": clave,
            "partidas_json": json.dumps([{"producto_id": self.producto.pk, "cantidad": "2"}]),
            "almacen": self.almacen.pk, "motivo": "Seguimiento", "prioridad": "NORMAL",
        })
        solicitud = SolicitudCompra.objects.get(clave_idempotencia=clave)
        partida = solicitud.partidas.get()
        respuesta = self.client.post(
            reverse("compras:revisar_partida", args=[solicitud.pk, partida.pk]),
            {"decision": "NO_PROCEDE", "observaciones": "Intento no autorizado"},
        )
        self.assertEqual(respuesta.status_code, 403)
        partida.refresh_from_db()
        self.assertEqual(partida.estado_revision, PartidaSolicitudCompra.EstadoRevision.PENDIENTE)
        revisar_partida_solicitud(
            partida_id=partida.pk, usuario=self.usuario_compras,
            decision=PartidaSolicitudCompra.EstadoRevision.NO_PROCEDE,
            observaciones="Motivo visible para Almacén",
        )
        detalle = self.client.get(reverse("almacen:solicitud_compra_detalle", args=[solicitud.pk]))
        self.assertContains(detalle, "No procede")
        self.assertContains(detalle, "Motivo visible para Almacén")

    def test_usuario_con_ambos_roles_revisa_en_compras_pero_almacen_sigue_solo_lectura(self):
        modulo_compras = ModuloSistema.objects.get(clave="COMPRAS")
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil_almacen, modulo=modulo_compras,
            puede_ver=True, puede_editar=True,
        )
        clave = uuid.uuid4()
        self.client.force_login(self.usuario_almacen)
        self.client.post(reverse("almacen:solicitud_compra_nueva"), {
            "clave_idempotencia": clave,
            "partidas_json": json.dumps([{"producto_id": self.producto.pk, "cantidad": "1"}]),
            "almacen": self.almacen.pk, "motivo": "Doble rol", "prioridad": "NORMAL",
        })
        solicitud = SolicitudCompra.objects.get(clave_idempotencia=clave)
        partida = solicitud.partidas.get()
        seguimiento = self.client.get(reverse("almacen:solicitud_compra_detalle", args=[solicitud.pk]))
        self.assertNotContains(seguimiento, "Guardar revisión")
        compras = self.client.get(reverse("compras:solicitud_detalle", args=[solicitud.pk]))
        self.assertContains(compras, "Guardar revisión")
        self.assertEqual(self.client.post(
            reverse("compras:revisar_partida", args=[solicitud.pk, partida.pk]),
            {"decision": "PROCEDE", "observaciones": ""},
        ).status_code, 302)

    def test_sin_permiso_almacen_no_consulta_seguimiento_ni_documento(self):
        self.client.force_login(self.usuario_sin_permiso)
        self.assertEqual(self.client.get(reverse("almacen:solicitudes_compra_enviadas")).status_code, 403)
        solicitud, _ = crear_solicitud_desde_requisicion(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
        self.assertEqual(self.client.get(
            reverse("almacen:solicitud_compra_documento", args=[solicitud.pk])
        ).status_code, 403)

    def test_solicitudes_de_proyectos_no_aparecen_en_seguimiento_almacen(self):
        solicitud, _ = crear_solicitud_desde_requisicion(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
        self.client.force_login(self.usuario_almacen)
        respuesta = self.client.get(reverse("almacen:solicitudes_compra_enviadas"))
        self.assertNotContains(respuesta, solicitud.folio)

    def test_usuario_compras_no_puede_capturar_reabastecimiento_sin_permiso_almacen(self):
        self.client.force_login(self.usuario_compras)
        self.assertEqual(self.client.get(reverse("almacen:solicitud_compra_nueva")).status_code, 403)

    def test_rol_institucional_compras_otorga_acceso_sin_asignarse_indiscriminadamente(self):
        rol = RolSistema.objects.get(clave="INSTITUCIONAL_COMPRAS_OPERATIVO_AREA")
        usuario = get_user_model().objects.create_user("compras-por-rol", password="test")
        PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol, activo=True)
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse("compras:index")).status_code, 200)
        self.assertFalse(
            PerfilUsuarioSistema.objects.exclude(usuario=usuario).filter(rol__area="COMPRAS").exists()
        )

    def test_confirmacion_proyectos_envia_necesidad_a_compras(self):
        self.requisicion.proyectos_reviso_resultado_almacen = False
        self.requisicion.resultado_almacen_enviado = True
        self.requisicion.save(update_fields=[
            "proyectos_reviso_resultado_almacen", "resultado_almacen_enviado", "actualizado_en"
        ])
        self.client.force_login(self.usuario_compras)
        visita = SimpleNamespace(pk=912, numero_visita=1)
        with patch(
            "apps.compras.services.crear_solicitud_desde_requisicion"
        ) as crear, patch(
            "apps.proyectos.views.solicitar_visita_inicial", return_value=(visita, True)
        ):
            respuesta = self.client.post(
                reverse("proyectos:confirmar_decisiones", args=[self.requisicion.pk])
            )
        self.assertEqual(respuesta.status_code, 302)
        crear.assert_called_once_with(
            requisicion_id=self.requisicion.pk, usuario=self.usuario_compras
        )
