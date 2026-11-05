from decimal import Decimal
import threading
import uuid
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)

from .forms import ExistenciaAlmacenForm
from .models import (
    AlmacenFisico,
    CategoriaAlmacen,
    ExistenciaAlmacen,
    MovimientoInventarioAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
)
from .services.entradas_inventario import (
    ErrorEntradaInventario,
    registrar_entrada_manual,
)


class BaseEntradaInventario:
    @classmethod
    def crear_catalogos(cls):
        cls.modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        cls.rol_jefe = RolSistema.objects.create(
            nombre="Jefatura almacén pruebas",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_jefe,
            modulo=cls.modulo,
            puede_ver=True,
            puede_crear=True,
            puede_editar=True,
            puede_autorizar=True,
            puede_registrar_entrada_manual=True,
            puede_administrar_catalogos=True,
            puede_ajustar_inventario=True,
        )
        cls.jefe = get_user_model().objects.create_user(username="jefe-entradas")
        PerfilUsuarioSistema.objects.create(usuario=cls.jefe, rol=cls.rol_jefe)
        cls.almacen = AlmacenFisico.objects.create(
            empresa=AlmacenFisico.Empresa.GDS,
            nombre="Principal entradas",
        )
        cls.ubicacion = UbicacionAlmacen.objects.create(
            almacen=cls.almacen,
            nombre="Rack entrada A1",
        )
        cls.otra_ubicacion = UbicacionAlmacen.objects.create(
            almacen=cls.almacen,
            nombre="Rack entrada B1",
        )
        cls.categoria = CategoriaAlmacen.objects.create(nombre="Entradas pruebas")
        cls.unidad = UnidadMedidaAlmacen.objects.create(nombre="Metro", clave="M-ENT")
        cls.producto = ProductoAlmacen.objects.create(
            codigo="ENT-001",
            nombre="Cable pruebas entrada",
            categoria=cls.categoria,
            unidad=cls.unidad,
            ubicacion_predeterminada=cls.ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )

    def entrada(self, **cambios):
        datos = {
            "producto_id": self.producto.pk,
            "ubicacion_id": self.ubicacion.pk,
            "cantidad": Decimal("5.00"),
            "motivo": "Recepción manual de prueba",
            "usuario": self.jefe,
            "clave_idempotencia": uuid.uuid4(),
        }
        datos.update(cambios)
        return registrar_entrada_manual(**datos)


class EntradaManualInventarioTests(BaseEntradaInventario, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.crear_catalogos()

    def test_alta_inicial_crea_posicion_y_movimiento(self):
        resultado = self.entrada()
        self.assertTrue(resultado.creada_posicion)
        self.assertEqual(resultado.existencia.cantidad_total, Decimal("5.00"))
        self.assertEqual(resultado.movimiento.saldo_total_anterior, Decimal("0.00"))
        self.assertEqual(resultado.movimiento.saldo_total_posterior, Decimal("5.00"))
        self.assertEqual(resultado.movimiento.registrado_por, self.jefe)

    def test_nueva_entrada_reutiliza_posicion_incluso_despues_de_saldo_cero(self):
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion,
            cantidad_total=Decimal("0.00"),
        )
        resultado = self.entrada(cantidad="3.25")
        self.assertFalse(resultado.creada_posicion)
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("3.25"))

    def test_entrada_conserva_milesimas_para_unidades_fraccionarias(self):
        resultado = self.entrada(cantidad="0.163")
        resultado.existencia.refresh_from_db()
        resultado.movimiento.refresh_from_db()
        self.assertEqual(resultado.existencia.cantidad_total, Decimal("0.163"))
        self.assertEqual(resultado.existencia.cantidad_disponible, Decimal("0.163"))
        self.assertEqual(resultado.movimiento.cantidad, Decimal("0.163"))

    def test_entrada_no_modifica_reservas_activas(self):
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion,
            cantidad_total=Decimal("10.00"),
            cantidad_reservada=Decimal("4.00"),
        )
        resultado = self.entrada(cantidad="2")
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_reservada, Decimal("4.00"))
        self.assertEqual(existencia.cantidad_total, Decimal("12.00"))
        self.assertEqual(existencia.cantidad_disponible, Decimal("8.00"))
        self.assertEqual(resultado.movimiento.saldo_reservado, Decimal("4.00"))

    def test_permita_ubicacion_distinta_de_la_predeterminada(self):
        resultado = self.entrada(ubicacion_id=self.otra_ubicacion.pk)
        self.assertEqual(resultado.existencia.ubicacion, self.otra_ubicacion)

    def test_reintento_misma_clave_no_incrementa_dos_veces(self):
        clave = uuid.uuid4()
        primero = self.entrada(clave_idempotencia=clave)
        segundo = self.entrada(clave_idempotencia=clave)
        primero.existencia.refresh_from_db()
        self.assertTrue(primero.operacion_nueva)
        self.assertFalse(segundo.operacion_nueva)
        self.assertEqual(primero.existencia.cantidad_total, Decimal("5.00"))
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 1)

    def test_dos_entradas_legitimas_iguales_se_registran(self):
        self.entrada()
        self.entrada()
        existencia = ExistenciaAlmacen.objects.get(
            producto=self.producto, ubicacion=self.ubicacion
        )
        self.assertEqual(existencia.cantidad_total, Decimal("10.00"))
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 2)

    def test_rechaza_cantidad_no_positiva_y_motivo_vacio(self):
        for cantidad in ("0", "-1", "texto"):
            with self.subTest(cantidad=cantidad), self.assertRaises(ErrorEntradaInventario):
                self.entrada(cantidad=cantidad)
        with self.assertRaises(ErrorEntradaInventario):
            self.entrada(motivo=" ")

    def test_evidencia_invalida_no_crea_posicion_movimiento_ni_saldo(self):
        evidencia = SimpleUploadedFile(
            "ataque.svg", b"<svg><script>alert(1)</script></svg>",
            content_type="image/png",
        )
        with self.assertRaises(ErrorEntradaInventario):
            self.entrada(evidencia=evidencia)
        self.assertFalse(ExistenciaAlmacen.objects.exists())
        self.assertFalse(MovimientoInventarioAlmacen.objects.exists())

    def test_bloquea_producto_ubicacion_almacen_o_posicion_inactivos(self):
        self.producto.activo = False
        self.producto.save(update_fields=["activo"])
        with self.assertRaises(ErrorEntradaInventario):
            self.entrada()
        self.producto.activo = True
        self.producto.save(update_fields=["activo"])

        self.ubicacion.activo = False
        self.ubicacion.save(update_fields=["activo"])
        with self.assertRaises(ErrorEntradaInventario):
            self.entrada()
        self.ubicacion.activo = True
        self.ubicacion.save(update_fields=["activo"])

        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto, ubicacion=self.ubicacion, activo=False
        )
        with self.assertRaises(ErrorEntradaInventario):
            self.entrada()
        self.assertFalse(ExistenciaAlmacen.objects.get(pk=existencia.pk).activo)

        existencia.activo = True
        existencia.save(update_fields=["activo"])
        self.almacen.activo = False
        self.almacen.save(update_fields=["activo"])
        with self.assertRaises(ErrorEntradaInventario):
            self.entrada()

    def test_usuario_no_jefe_o_sin_facultad_es_rechazado(self):
        operativo = get_user_model().objects.create_user(username="operativo-entrada")
        rol = RolSistema.objects.create(
            nombre="Operativo entradas",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PerfilUsuarioSistema.objects.create(usuario=operativo, rol=rol)
        PermisoRolModulo.objects.create(
            rol=rol, modulo=self.modulo, puede_crear=True, puede_editar=True
        )
        with self.assertRaises(PermissionDenied):
            self.entrada(usuario=operativo)

        self.client.force_login(operativo)
        respuesta = self.client.get(reverse("almacen:existencia_create"))
        self.assertEqual(respuesta.status_code, 403)

    def test_vista_sugiere_ubicacion_y_registra_con_idempotencia(self):
        self.client.force_login(self.jefe)
        url = reverse("almacen:existencia_create")
        respuesta = self.client.get(url, {"producto": self.producto.pk, "embed": 1})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["ubicacion_contextual"], self.ubicacion)
        clave = respuesta.context["form"].initial["clave_idempotencia"]
        datos = {
            "seleccion_producto": respuesta.context["form"].initial["seleccion_producto"],
            "cantidad": "2.50",
            "motivo": "Entrada desde interfaz",
            "clave_idempotencia": clave,
        }
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        self.assertEqual(self.client.post(url, datos).status_code, 302)
        existencia = ExistenciaAlmacen.objects.get(
            producto=self.producto, ubicacion=self.ubicacion
        )
        self.assertEqual(existencia.cantidad_total, Decimal("2.50"))

    def test_existencias_incluye_saldo_cero_y_detalle_muestra_movimiento(self):
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto, ubicacion=self.ubicacion, cantidad_total=Decimal("0.00")
        )
        self.client.force_login(self.jefe)
        listado = self.client.get(reverse("almacen:existencias"))
        self.assertContains(listado, self.producto.nombre)
        self.assertContains(listado, "Saldo cero")
        self.entrada(cantidad="3.00")
        detalle = self.client.get(reverse("almacen:existencia_detail", args=[existencia.pk]))
        self.assertContains(detalle, "Entrada manual")
        self.assertContains(detalle, "Recepción manual de prueba")

    def test_token_de_otro_usuario_no_permite_registrar(self):
        self.client.force_login(self.jefe)
        url = reverse("almacen:existencia_create")
        seleccion = self.client.get(url, {"producto": self.producto.pk}).context["form"].initial["seleccion_producto"]
        otro = get_user_model().objects.create_superuser(
            username="otro-token", email="otro-token@example.test", password="x"
        )
        self.client.force_login(otro)
        respuesta = self.client.post(url, {
            "seleccion_producto": seleccion, "cantidad": "1", "motivo": "Manipulado",
            "clave_idempotencia": uuid.uuid4(),
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "no pertenece a tu sesión")
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_permiso_especifico_habilita_usuario_de_otra_area(self):
        rol = RolSistema.objects.create(
            nombre="Operativo mesa con facultad inventario",
            area=RolSistema.AreaSistema.MESA_AYUDA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        usuario = get_user_model().objects.create_user(username="jefe-adicional")
        perfil = PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=self.modulo, puede_ver=True,
            puede_registrar_entrada_manual=True,
        )
        self.client.force_login(usuario)
        respuesta = self.client.get(reverse("almacen:producto_detail", args=[self.producto.pk]))
        self.assertContains(respuesta, "Agregar existencias")
        self.assertEqual(
            self.client.get(reverse("almacen:producto_agregar_existencias", args=[self.producto.pk])).status_code,
            200,
        )

    def test_otra_area_con_autorizar_generico_no_recibe_facultad_especifica(self):
        rol = RolSistema.objects.create(
            nombre="Operativo mesa solo autorizar almacén",
            area=RolSistema.AreaSistema.MESA_AYUDA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        usuario = get_user_model().objects.create_user(username="mesa-solo-autorizar")
        perfil = PerfilUsuarioSistema.objects.create(usuario=usuario, rol=rol)
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=self.modulo, puede_ver=True, puede_autorizar=True,
        )
        self.client.force_login(usuario)
        detalle = self.client.get(reverse("almacen:producto_detail", args=[self.producto.pk]))
        self.assertNotContains(detalle, "Agregar existencias")
        url = reverse("almacen:producto_agregar_existencias", args=[self.producto.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_superusuario_conserva_excepcion_administrativa(self):
        usuario = get_user_model().objects.create_superuser(
            username="super-entradas", email="super@example.test", password="x"
        )
        self.client.force_login(usuario)
        detalle = self.client.get(reverse("almacen:producto_detail", args=[self.producto.pk]))
        self.assertContains(detalle, "Agregar existencias")

    def test_detalle_y_entrada_contextual_ignoran_producto_y_ubicacion_manipulados(self):
        otro = ProductoAlmacen.objects.create(
            codigo="ENT-OTRO", nombre="Otro producto", categoria=self.categoria,
            unidad=self.unidad, ubicacion_predeterminada=self.otra_ubicacion,
            tipo_control=ProductoAlmacen.TipoControl.CONSUMIBLE,
        )
        self.client.force_login(self.jefe)
        url = reverse("almacen:producto_agregar_existencias", args=[self.producto.pk])
        respuesta = self.client.get(url, {"embed": 1})
        self.assertContains(respuesta, self.producto.nombre)
        self.assertContains(respuesta, self.ubicacion.etiqueta_completa)
        datos = {
            "cantidad": "4.00", "motivo": "Entrada contextual",
            "clave_idempotencia": respuesta.context["form"].initial["clave_idempotencia"],
            "producto": otro.pk, "ubicacion": self.otra_ubicacion.pk,
        }
        respuesta = self.client.post(url + "?embed=1", datos)
        self.assertRedirects(
            respuesta, reverse("almacen:producto_detail", args=[self.producto.pk]) + "?embed=1",
            fetch_redirect_response=False,
        )
        self.assertEqual(
            ExistenciaAlmacen.objects.get(producto=self.producto, ubicacion=self.ubicacion).cantidad_total,
            Decimal("4.00"),
        )
        self.assertFalse(ExistenciaAlmacen.objects.filter(producto=otro).exists())

    def test_producto_sin_ubicacion_bloquea_entrada_contextual(self):
        self.producto.ubicacion_predeterminada = None
        self.producto.save(update_fields=["ubicacion_predeterminada"])
        self.client.force_login(self.jefe)
        respuesta = self.client.get(
            reverse("almacen:producto_agregar_existencias", args=[self.producto.pk])
        )
        self.assertRedirects(
            respuesta, reverse("almacen:producto_detail", args=[self.producto.pk]) + "?embed=1",
            fetch_redirect_response=False,
        )
        self.assertFalse(ExistenciaAlmacen.objects.exists())

    def test_alta_producto_guarda_ubicacion_predeterminada_opcional(self):
        self.client.force_login(self.jefe)
        datos = {
            "codigo": "ENT-NUEVO", "nombre": "Producto con ubicación",
            "categoria": self.categoria.pk, "unidad": self.unidad.pk,
            "almacen": self.almacen.pk,
            "ubicacion_predeterminada": self.ubicacion.pk,
            "tipo_control": ProductoAlmacen.TipoControl.CONSUMIBLE,
            "stock_minimo": "0", "dias_alerta_caducidad": "30",
            "meses_alerta_obsolescencia": "12", "estado_uso": ProductoAlmacen.EstadoUso.NUEVO,
            "activo": "on",
        }
        respuesta = self.client.post(reverse("almacen:producto_create"), datos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            ProductoAlmacen.objects.get(codigo="PRD-00001").ubicacion_predeterminada,
            self.ubicacion,
        )

    def test_edicion_ordinaria_no_expone_ni_cambia_saldo(self):
        existencia = ExistenciaAlmacen.objects.create(
            producto=self.producto,
            ubicacion=self.ubicacion,
            cantidad_total=Decimal("7.00"),
        )
        self.assertNotIn("cantidad_total", ExistenciaAlmacenForm(instance=existencia).fields)
        self.client.force_login(self.jefe)
        respuesta = self.client.post(
            reverse("almacen:existencia_update", args=[existencia.pk]),
            {
                "producto": self.producto.pk,
                "almacen": self.almacen.pk,
                "ubicacion": self.otra_ubicacion.pk,
                "cantidad_total": "999.00",
                "observaciones": "Solo metadatos",
                "activo": "on",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("7.00"))
        self.assertEqual(existencia.ubicacion, self.ubicacion)
        self.assertEqual(existencia.observaciones, "Solo metadatos")


@skipUnless(connection.vendor == "mysql", "La concurrencia real requiere MySQL/InnoDB.")
class EntradaManualConcurrenciaMySQLTests(BaseEntradaInventario, TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.crear_catalogos()

    def test_dos_solicitudes_simultaneas_con_misma_clave_incrementan_una_vez(self):
        clave = uuid.uuid4()
        barrera = threading.Barrier(2)
        resultados = []
        errores = []

        def ejecutar():
            close_old_connections()
            try:
                barrera.wait()
                usuario = get_user_model().objects.get(pk=self.jefe.pk)
                resultados.append(
                    registrar_entrada_manual(
                        producto_id=self.producto.pk,
                        ubicacion_id=self.ubicacion.pk,
                        cantidad="5",
                        motivo="Concurrencia",
                        usuario=usuario,
                        clave_idempotencia=clave,
                    )
                )
            except Exception as exc:  # pragma: no cover - diagnóstico del motor
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [threading.Thread(target=ejecutar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join()
        self.assertFalse(errores, errores)
        existencia = ExistenciaAlmacen.objects.get(
            producto=self.producto, ubicacion=self.ubicacion
        )
        self.assertEqual(existencia.cantidad_total, Decimal("5.00"))
        self.assertEqual(MovimientoInventarioAlmacen.objects.count(), 1)
        self.assertEqual(sum(resultado.operacion_nueva for resultado in resultados), 1)
