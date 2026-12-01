from decimal import Decimal
import threading
import uuid
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema,
)

from .models import (
    AlmacenFisico, CategoriaAlmacen, ExistenciaAlmacen,
    MovimientoInventarioAlmacen, ProductoAlmacen, UbicacionAlmacen,
    UnidadMedidaAlmacen,
)
from .services.movimientos_inventario import (
    ErrorMovimientoInventario, ajustar_inventario, trasladar_inventario,
)


class BaseMovimientosInventario:
    @classmethod
    def crear_datos(cls):
        cls.modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        cls.rol = RolSistema.objects.create(
            nombre="Editor inventario", area=RolSistema.AreaSistema.MESA_AYUDA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol, modulo=cls.modulo, puede_ver=True, puede_editar=True,
            puede_ajustar_inventario=True, puede_trasladar_inventario=True,
            puede_administrar_catalogos=True,
        )
        cls.usuario = get_user_model().objects.create_user(username="editor-inventario")
        PerfilUsuarioSistema.objects.create(usuario=cls.usuario, rol=cls.rol)
        cls.almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS, nombre="Principal movimientos",
        )
        cls.origen_ubicacion = UbicacionAlmacen.objects.create(
            almacen=cls.almacen, nombre="Origen A1",
        )
        cls.destino_ubicacion = UbicacionAlmacen.objects.create(
            almacen=cls.almacen, nombre="Destino B1",
        )
        cls.categoria = CategoriaAlmacen.objects.create(nombre="Movimientos")
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza", clave="PZA-MOV")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="MOV-001", nombre="Producto movimientos", categoria=cls.categoria,
            unidad=cls.unidad, ubicacion_predeterminada=cls.origen_ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        cls.existencia = ExistenciaAlmacen.objects.create(
            producto=cls.producto, ubicacion=cls.origen_ubicacion,
            cantidad_total=Decimal("10.00"), cantidad_reservada=Decimal("3.00"),
        )


class MovimientosInventarioTests(BaseMovimientosInventario, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.crear_datos()

    def ajuste(self, **cambios):
        datos = dict(
            existencia_id=self.existencia.pk, conteo_fisico="12",
            saldo_esperado="10", motivo="Conteo físico", usuario=self.usuario,
            clave_idempotencia=uuid.uuid4(),
        )
        datos.update(cambios)
        return ajustar_inventario(**datos)

    def traslado(self, **cambios):
        datos = dict(
            existencia_origen_id=self.existencia.pk,
            ubicacion_destino_id=self.destino_ubicacion.pk, cantidad="4",
            saldo_esperado="10", motivo="Reorganización", usuario=self.usuario,
            clave_idempotencia=uuid.uuid4(),
        )
        datos.update(cambios)
        return trasladar_inventario(**datos)

    def test_ajustes_positivo_y_negativo_conservan_reserva(self):
        positivo = self.ajuste()
        self.assertEqual(positivo.movimiento.tipo, MovimientoInventarioAlmacen.Tipo.AJUSTE_POSITIVO)
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("12.00"))
        self.assertEqual(self.existencia.cantidad_reservada, Decimal("3.00"))
        negativo = self.ajuste(
            conteo_fisico="8", saldo_esperado="12", clave_idempotencia=uuid.uuid4()
        )
        self.assertEqual(negativo.movimiento.tipo, MovimientoInventarioAlmacen.Tipo.AJUSTE_NEGATIVO)
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("8.00"))
        self.assertEqual(self.existencia.cantidad_disponible, Decimal("5.00"))

    def test_no_desactiva_existencia_con_stock_o_reserva(self):
        self.existencia.activo = False
        with self.assertRaises(ValidationError):
            self.existencia.save(update_fields=["activo", "actualizado_en"])

    def test_no_desactiva_producto_con_existencias_fisicas(self):
        self.producto.activo = False
        with self.assertRaises(ValidationError):
            self.producto.save(update_fields=["activo", "actualizado_en"])

    def test_posicion_vacia_sin_obligaciones_puede_desactivarse(self):
        vacia = ExistenciaAlmacen.objects.create(
            producto=self.producto, ubicacion=self.destino_ubicacion,
        )
        vacia.activo = False
        vacia.save(update_fields=["activo", "actualizado_en"])
        vacia.refresh_from_db()
        self.assertFalse(vacia.activo)

    def test_ajuste_rechaza_menor_a_reserva_y_saldo_obsoleto(self):
        with self.assertRaises(ErrorMovimientoInventario):
            self.ajuste(conteo_fisico="2")
        with self.assertRaises(ErrorMovimientoInventario):
            self.ajuste(saldo_esperado="9")
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("10.00"))

    def test_evidencia_invalida_no_aplica_ajuste_ni_traslado(self):
        def evidencia():
            return SimpleUploadedFile(
                "falsa.jpg", b"<html>contenido activo</html>",
                content_type="image/jpeg",
            )

        with self.assertRaises(ErrorMovimientoInventario):
            self.ajuste(evidencia=evidencia())
        with self.assertRaises(ErrorMovimientoInventario):
            self.traslado(evidencia=evidencia())
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("10.00"))
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())

    def test_ajuste_idempotente_no_repite_saldo(self):
        clave = uuid.uuid4()
        primero = self.ajuste(clave_idempotencia=clave)
        segundo = self.ajuste(clave_idempotencia=clave)
        self.assertTrue(primero.operacion_nueva)
        self.assertFalse(segundo.operacion_nueva)
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 1)

    def test_traslado_crea_destino_y_mueve_solo_disponible(self):
        resultado = self.traslado()
        self.existencia.refresh_from_db()
        destino = resultado.existencia_destino
        destino.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("6.00"))
        self.assertEqual(self.existencia.cantidad_reservada, Decimal("3.00"))
        self.assertEqual(destino.cantidad_total, Decimal("4.00"))
        self.assertEqual(destino.cantidad_reservada, Decimal("0.00"))
        self.assertEqual(resultado.movimiento_origen.operacion_vinculada,
                         resultado.movimiento_destino.operacion_vinculada)
        self.assertEqual(
            self.existencia.cantidad_total + destino.cantidad_total, Decimal("10.00")
        )

    def test_traslado_incrementa_destino_existente_y_es_idempotente(self):
        destino = ExistenciaAlmacen.objects.create(
            producto=self.producto, ubicacion=self.destino_ubicacion,
            cantidad_total=Decimal("2.00"),
        )
        clave = uuid.uuid4()
        primero = self.traslado(clave_idempotencia=clave)
        segundo = self.traslado(clave_idempotencia=clave)
        destino.refresh_from_db()
        self.assertEqual(destino.cantidad_total, Decimal("6.00"))
        self.assertFalse(segundo.operacion_nueva)
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 2)
        self.assertEqual(primero.movimiento_origen.operacion_vinculada, clave)

    def test_traslado_total_conserva_visible_por_defecto(self):
        self.existencia.cantidad_reservada = Decimal("0.00")
        self.existencia.save(update_fields=["cantidad_reservada", "cantidad_disponible"])
        resultado = self.traslado(cantidad="10")
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("0.00"))
        self.assertFalse(self.existencia.oculta_en_listado)
        self.assertFalse(resultado.movimiento_origen.ocultar_origen_vacio)

    def test_traslado_total_puede_ocultar_solo_presentacion(self):
        self.existencia.cantidad_reservada = Decimal("0.00")
        self.existencia.save(update_fields=["cantidad_reservada", "cantidad_disponible"])
        resultado = self.traslado(cantidad="10", ocultar_origen_vacio=True)
        self.existencia.refresh_from_db()
        self.assertTrue(self.existencia.activo)
        self.assertTrue(self.existencia.oculta_efectiva)
        self.assertEqual(resultado.movimiento_origen.ocultar_origen_vacio, True)
        self.assertEqual(resultado.movimiento_origen.saldo_total_posterior, Decimal("0.00"))

    def test_no_oculta_traslado_parcial_ni_con_reservas(self):
        with self.assertRaises(ErrorMovimientoInventario):
            self.traslado(ocultar_origen_vacio=True)
        self.existencia.refresh_from_db()
        self.assertFalse(self.existencia.oculta_en_listado)

    def test_decision_de_ocultar_es_idempotente_e_inmutable(self):
        self.existencia.cantidad_reservada = Decimal("0.00")
        self.existencia.save(update_fields=["cantidad_reservada", "cantidad_disponible"])
        clave = uuid.uuid4()
        primero = self.traslado(cantidad="10", ocultar_origen_vacio=True, clave_idempotencia=clave)
        segundo = self.traslado(cantidad="10", ocultar_origen_vacio=True, clave_idempotencia=clave)
        self.assertTrue(primero.operacion_nueva)
        self.assertFalse(segundo.operacion_nueva)
        with self.assertRaises(ErrorMovimientoInventario):
            self.traslado(cantidad="10", ocultar_origen_vacio=False, clave_idempotencia=clave)

    def test_stock_posterior_hace_visible_posicion_sin_afectar_operatividad(self):
        self.existencia.cantidad_reservada = Decimal("0.00")
        self.existencia.save(update_fields=["cantidad_reservada", "cantidad_disponible"])
        salida = self.traslado(cantidad="10", ocultar_origen_vacio=True)
        trasladar_inventario(
            existencia_origen_id=salida.existencia_destino.pk,
            ubicacion_destino_id=self.origen_ubicacion.pk,
            cantidad="1", saldo_esperado="10", motivo="Regreso al origen",
            usuario=self.usuario, clave_idempotencia=uuid.uuid4(),
        )
        self.existencia.refresh_from_db()
        self.assertTrue(self.existencia.oculta_en_listado)
        self.assertFalse(self.existencia.oculta_efectiva)
        self.assertTrue(self.existencia.es_operativa)

    def test_traslado_no_mueve_reservado_y_rechaza_destino_inactivo(self):
        with self.assertRaises(ErrorMovimientoInventario):
            self.traslado(cantidad="8")
        self.destino_ubicacion.activo = False
        self.destino_ubicacion.save(update_fields=["activo"])
        with self.assertRaises(ErrorMovimientoInventario):
            self.traslado()

    def test_permiso_editar_es_suficiente_sin_pertenencia_a_almacen(self):
        self.ajuste()
        self.client.force_login(self.usuario)
        detalle = self.client.get(reverse("almacen:existencia_detail", args=[self.existencia.pk]))
        self.assertContains(detalle, "Ajustar inventario")
        self.assertContains(detalle, "Trasladar existencias")

    def test_sin_editar_no_ve_botones_ni_invoca_endpoints(self):
        rol = RolSistema.objects.create(
            nombre="Consulta inventario", area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(rol=rol, modulo=self.modulo, puede_ver=True)
        usuario = get_user_model().objects.create_user(username="solo-ver-inventario")
        PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
        self.client.force_login(usuario)
        detalle = self.client.get(reverse("almacen:existencia_detail", args=[self.existencia.pk]))
        self.assertEqual(detalle.status_code, 403)
        # La consulta transversal no incluye el detalle de existencias.
        producto = self.client.get(reverse("almacen:producto_detail", args=[self.producto.pk]))
        self.assertEqual(producto.status_code, 200)
        self.assertNotContains(producto, "Ajustar inventario")
        for nombre in ("existencia_ajustar", "existencia_trasladar", "existencia_restaurar_visibilidad"):
            url = reverse(f"almacen:{nombre}", args=[self.existencia.pk])
            if nombre != "existencia_restaurar_visibilidad":
                self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_vista_ajuste_y_traslado_registran_operaciones(self):
        self.client.force_login(self.usuario)
        url_ajuste = reverse("almacen:existencia_ajustar", args=[self.existencia.pk])
        respuesta = self.client.get(url_ajuste)
        respuesta = self.client.post(url_ajuste, {
            "conteo_fisico": "11", "motivo": "Conteo vista",
            "contexto_operacion": respuesta.context["form"].initial["contexto_operacion"],
            "clave_idempotencia": respuesta.context["form"].initial["clave_idempotencia"],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.existencia.refresh_from_db()
        url_traslado = reverse("almacen:existencia_trasladar", args=[self.existencia.pk])
        respuesta = self.client.get(url_traslado)
        respuesta = self.client.post(url_traslado, {
            "almacen_destino": self.almacen.pk,
            "ubicacion_destino": self.destino_ubicacion.pk, "cantidad": "2",
            "motivo": "Traslado vista",
            "contexto_operacion": respuesta.context["form"].initial["contexto_operacion"],
            "clave_idempotencia": respuesta.context["form"].initial["clave_idempotencia"],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 3)

    def test_vista_muestra_decision_total_y_permite_restaurar(self):
        self.existencia.cantidad_reservada = Decimal("0.00")
        self.existencia.save(update_fields=["cantidad_reservada", "cantidad_disponible"])
        self.client.force_login(self.usuario)
        url = reverse("almacen:existencia_trasladar", args=[self.existencia.pk])
        respuesta = self.client.get(url + "?embed=1")
        self.assertContains(respuesta, "Ocultar la posición vacía")
        respuesta = self.client.post(url + "?embed=1", {
            "almacen_destino": self.almacen.pk,
            "ubicacion_destino": self.destino_ubicacion.pk, "cantidad": "10",
            "motivo": "Vaciar posición", "gestion_posicion_origen": "OCULTAR",
            "contexto_operacion": respuesta.context["form"].initial["contexto_operacion"],
            "clave_idempotencia": respuesta.context["form"].initial["clave_idempotencia"],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.existencia.refresh_from_db()
        self.assertTrue(self.existencia.oculta_efectiva)
        restaurar = self.client.post(
            reverse("almacen:existencia_restaurar_visibilidad", args=[self.existencia.pk])
        )
        self.assertEqual(restaurar.status_code, 302)
        self.existencia.refresh_from_db()
        self.assertFalse(self.existencia.oculta_en_listado)
        self.assertEqual(self.existencia.restaurada_por, self.usuario)

    def test_listado_habitual_oculta_cero_y_permite_consultarla(self):
        self.existencia.cantidad_total = Decimal("0.00")
        self.existencia.cantidad_reservada = Decimal("0.00")
        self.existencia.oculta_en_listado = True
        self.existencia.save(update_fields=[
            "cantidad_total", "cantidad_reservada", "cantidad_disponible", "oculta_en_listado",
        ])
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse("almacen:existencias"))
        self.assertContains(respuesta, 'data-oculta="1"')
        self.assertContains(respuesta, 'value="OCULTAS"')
        self.assertContains(respuesta, "Mostrar nuevamente")

    def test_contexto_manipulado_no_omite_control_de_saldo(self):
        self.client.force_login(self.usuario)
        url = reverse("almacen:existencia_ajustar", args=[self.existencia.pk])
        respuesta = self.client.get(url)
        respuesta = self.client.post(url, {
            "conteo_fisico": "25", "motivo": "Intento manipulado",
            "contexto_operacion": "saldo-alterado",
            "clave_idempotencia": respuesta.context["form"].initial["clave_idempotencia"],
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "formulario venció")
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("10.00"))

    def test_traslado_reutiliza_selector_mapa_y_conserva_captura_invalida(self):
        self.client.force_login(self.usuario)
        url = reverse("almacen:existencia_trasladar", args=[self.existencia.pk])
        respuesta = self.client.get(url + "?embed=1")
        self.assertContains(respuesta, 'data-selector-ubicacion="true"')
        self.assertContains(respuesta, "selector_ubicacion_mapa.js")
        self.assertContains(respuesta, "Elegir ubicación")
        self.assertContains(respuesta, self.existencia.ubicacion.etiqueta_completa)
        respuesta = self.client.post(url + "?embed=1", {
            "almacen_destino": self.almacen.pk,
            "ubicacion_destino": self.existencia.ubicacion_id,
            "cantidad": "2.50", "motivo": "Conservar datos capturados",
            "contexto_operacion": respuesta.context["form"].initial["contexto_operacion"],
            "clave_idempotencia": respuesta.context["form"].initial["clave_idempotencia"],
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Conservar datos capturados")
        self.assertContains(respuesta, 'value="2.50"')
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())

    def test_api_selector_excluye_ubicaciones_inactivas_y_producto_la_reutiliza(self):
        inactiva = UbicacionAlmacen.objects.create(
            almacen=self.almacen, nombre="Fuera de operación", activo=False,
        )
        self.client.force_login(self.usuario)
        respuesta = self.client.get(
            reverse("almacen:ubicaciones_almacen_ajax", args=[self.almacen.pk])
        )
        ids = {item["id"] for item in respuesta.json()["ubicaciones"]}
        self.assertNotIn(inactiva.pk, ids)
        producto_form = self.client.get(reverse("almacen:producto_update", args=[self.producto.pk]))
        self.assertContains(producto_form, "selector_ubicacion_mapa.js")


@skipUnless(connection.vendor == "mysql", "La concurrencia real requiere MySQL/InnoDB.")
class TrasladoConcurrenciaMySQLTests(BaseMovimientosInventario, TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.crear_datos()

    def test_misma_clave_concurrente_traslada_una_vez(self):
        clave = uuid.uuid4()
        barrera = threading.Barrier(2)
        resultados, errores = [], []

        def ejecutar():
            close_old_connections()
            try:
                barrera.wait()
                resultados.append(trasladar_inventario(
                    existencia_origen_id=self.existencia.pk,
                    ubicacion_destino_id=self.destino_ubicacion.pk,
                    cantidad="4", saldo_esperado="10", motivo="Concurrente",
                    usuario=get_user_model().objects.get(pk=self.usuario.pk),
                    clave_idempotencia=clave,
                ))
            except Exception as exc:  # pragma: no cover
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [threading.Thread(target=ejecutar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join()
        self.assertFalse(errores, errores)
        self.existencia.refresh_from_db()
        self.assertEqual(self.existencia.cantidad_total, Decimal("6.00"))
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 2)
        self.assertEqual(sum(resultado.operacion_nueva for resultado in resultados), 1)
