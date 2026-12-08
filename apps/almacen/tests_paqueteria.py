from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.models import NotificacionSistema

from .forms_paqueteria import PaqueteIdentificacionForm, PaqueteRecepcionForm
from .models import (
    AlmacenFisico,
    CategoriaAlmacen,
    ContenidoReabastecimientoPaquete,
    EntradaInventarioPaquete,
    EvidenciaPaqueteAlmacen,
    ExistenciaAlmacen,
    HistorialPaqueteAlmacen,
    PaqueteAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
    UnidadMedidaAlmacen,
)
from .services.paqueteria import (
    ErrorPaqueteria,
    entregar_paquete,
    ingresar_reabastecimiento,
    registrar_paquete,
)


def imagen(nombre):
    salida = BytesIO()
    Image.new("RGB", (2, 2), color="white").save(salida, format="JPEG")
    return SimpleUploadedFile(nombre, salida.getvalue(), content_type="image/jpeg")


class PaqueteriaAlmacenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser("paqueteria", "paq@test.local", "test")
        cls.usuario_trabajador = get_user_model().objects.create_user("destinatario", password="test")
        cls.principal = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Principal")
        cls.trasero = AlmacenFisico.objects.create(empresa="GDS", nombre="Almacén Trasero")
        cls.ubicacion_principal = UbicacionAlmacen.objects.create(almacen=cls.principal, nombre="Rack A · Espacio 1", rack="Rack A", espacio=1)
        cls.ubicacion_trasero = UbicacionAlmacen.objects.create(almacen=cls.trasero, nombre="Rack A · Espacio 1", rack="Rack A", espacio=1)
        area = Area.objects.create(nombre="Pruebas paquetería")
        puesto = Puesto.objects.create(nombre="Puesto paquetería")
        cls.trabajador = Trabajador.objects.create(
            nombre="Ana", apellido_paterno="Paquete", sexo="FEMENINO",
            curp="PAAA900101MVZRNN01", rfc="PAAA900101AA1", area=area,
            puesto=puesto, salario_real_diario=Decimal("500"), usuario=cls.usuario_trabajador,
        )
        cls.trabajador_sin_usuario = Trabajador.objects.create(
            nombre="Luis", apellido_paterno="Sinusuario", sexo="MASCULINO",
            curp="SIUL900101HVZNNS01", rfc="SIUL900101AA1", area=area,
            puesto=puesto, salario_real_diario=Decimal("500"),
            estado_cartilla_militar=Trabajador.EstadoCartilla.PENDIENTE,
        )
        categoria = CategoriaAlmacen.objects.create(nombre="Paquetería pruebas")
        unidad = UnidadMedidaAlmacen.objects.create(nombre="Pieza paquetería", clave="PZ-PAQ")
        cls.producto = ProductoAlmacen.objects.create(codigo="PAQ-001", nombre="Producto recibido", categoria=categoria, unidad=unidad)

    def setUp(self):
        self.media = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        self.media.cleanup()

    def _registrar(self, clasificacion="POR_IDENTIFICAR", trabajador=None, ubicacion=None, almacen=None):
        almacen = almacen or self.principal
        datos = {
            "clasificacion": clasificacion,
            "ubicacion_resguardo": ubicacion.pk if ubicacion else "",
            "trabajador_destinatario": trabajador.pk if trabajador else "",
            "descripcion_contenido": "Contenido de prueba",
            "observaciones": "",
        }
        form = PaqueteRecepcionForm(datos, {
            "evidencia_caja": imagen("caja.jpg"), "evidencia_etiqueta": imagen("etiqueta.jpg"),
            "evidencia_contenido": imagen("contenido.jpg"),
        })
        self.assertTrue(form.is_valid(), form.errors)
        return registrar_paquete(form=form, usuario=self.usuario)

    def test_registra_paquete_inesperado_sin_trabajador_y_tres_evidencias(self):
        paquete = self._registrar()
        self.assertEqual(paquete.estado, PaqueteAlmacen.Estado.RECIBIDO)
        self.assertIsNone(paquete.trabajador_destinatario)
        self.assertEqual(paquete.evidencias.count(), 3)
        self.assertEqual(set(paquete.evidencias.values_list("tipo", flat=True)), {"CAJA", "ETIQUETA", "CONTENIDO"})
        self.assertTrue(paquete.folio.startswith("PAQ-"))

    def test_almacen_receptor_es_fijo_incluso_con_post_manipulado(self):
        datos = {
            "clasificacion": "POR_IDENTIFICAR",
            "almacen_receptor": str(self.trasero.pk),  # POST falsificado; debe ignorarse.
            "ubicacion_resguardo": str(self.ubicacion_principal.pk),
            "descripcion_contenido": "Caja física",
        }
        form = PaqueteRecepcionForm(datos, {
            "evidencia_caja": imagen("a.jpg"),
            "evidencia_etiqueta": imagen("b.jpg"),
            "evidencia_contenido": imagen("c.jpg"),
        })
        self.assertNotIn("almacen_receptor", form.fields)
        self.assertEqual(form.almacen_receptor_fijo.pk, self.principal.pk)
        self.assertTrue(form.is_valid(), form.errors)
        paquete = registrar_paquete(form=form, usuario=self.usuario)
        self.assertEqual(paquete.almacen_receptor_id, self.principal.pk)
        self.assertEqual(paquete.ubicacion_resguardo_id, self.ubicacion_principal.pk)

    def test_ubicaciones_filtradas_y_edicion_sin_selector_receptor(self):
        form = PaqueteRecepcionForm()
        self.assertIn(self.ubicacion_principal, form.fields["ubicacion_resguardo"].queryset)
        self.assertNotIn(self.ubicacion_trasero, form.fields["ubicacion_resguardo"].queryset)
        paquete = self._registrar(ubicacion=self.ubicacion_principal)
        identificacion = PaqueteIdentificacionForm(instance=paquete)
        self.assertNotIn("almacen_receptor", identificacion.fields)
        self.assertNotIn(self.ubicacion_trasero, identificacion.fields["ubicacion_resguardo"].queryset)

    @override_settings(PAQUETERIA_RECEPCION_ALMACEN="Inexistente")
    def test_almacen_receptor_ausente_bloquea_recepcion(self):
        form = PaqueteRecepcionForm({"clasificacion": "POR_IDENTIFICAR"}, {
            "evidencia_caja": imagen("a.jpg"),
            "evidencia_etiqueta": imagen("b.jpg"),
            "evidencia_contenido": imagen("c.jpg"),
        })
        self.assertFalse(form.is_valid())
        self.assertIn("No está disponible", str(form.non_field_errors()))

    def test_trabajador_con_resguardo_notifica_una_sola_vez(self):
        paquete = self._registrar("TRABAJADOR", self.trabajador, self.ubicacion_principal)
        self.assertEqual(paquete.estado, PaqueteAlmacen.Estado.EN_RESGUARDO)
        self.assertEqual(NotificacionSistema.objects.filter(usuario_destino=self.usuario_trabajador).count(), 1)
        # Repetir el evento transversal conserva una sola referencia.
        from apps.almacen.services.paqueteria import _notificar_trabajador
        _notificar_trabajador(paquete)
        self.assertEqual(NotificacionSistema.objects.filter(usuario_destino=self.usuario_trabajador).count(), 1)

    def test_trabajador_sin_usuario_no_bloquea_recepcion(self):
        paquete = self._registrar("TRABAJADOR", self.trabajador_sin_usuario, self.ubicacion_principal)
        self.assertEqual(paquete.estado, PaqueteAlmacen.Estado.EN_RESGUARDO)
        self.assertEqual(NotificacionSistema.objects.count(), 0)

    def test_no_acepta_ubicacion_de_otro_almacen(self):
        datos = {
            "clasificacion": "POR_IDENTIFICAR",
            "ubicacion_resguardo": self.ubicacion_trasero.pk, "trabajador_destinatario": "",
            "descripcion_contenido": "", "observaciones": "",
        }
        form = PaqueteRecepcionForm(datos, {"evidencia_caja": imagen("a.jpg"), "evidencia_etiqueta": imagen("b.jpg"), "evidencia_contenido": imagen("c.jpg")})
        self.assertFalse(form.is_valid())
        self.assertIn("ubicacion_resguardo", form.errors)

    def test_recepcion_reabastecimiento_no_modifica_inventario(self):
        paquete = self._registrar("REABASTECIMIENTO", ubicacion=self.ubicacion_principal)
        self.assertEqual(paquete.estado, PaqueteAlmacen.Estado.PENDIENTE_INVENTARIO)
        self.assertFalse(ExistenciaAlmacen.objects.filter(producto=self.producto).exists())

    def test_entrada_controlada_incrementa_y_no_permite_doble_ingreso(self):
        paquete = self._registrar("REABASTECIMIENTO", ubicacion=self.ubicacion_principal)
        ContenidoReabastecimientoPaquete.objects.create(
            paquete=paquete, producto=self.producto, cantidad=Decimal("5"),
            ubicacion_destino=self.ubicacion_principal,
        )
        ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.usuario)
        existencia = ExistenciaAlmacen.objects.get(producto=self.producto, ubicacion=self.ubicacion_principal)
        self.assertEqual(existencia.cantidad_total, Decimal("5"))
        self.assertEqual(EntradaInventarioPaquete.objects.count(), 1)
        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.usuario)
        existencia.refresh_from_db()
        self.assertEqual(existencia.cantidad_total, Decimal("5"))

    def test_entrada_rechaza_destino_de_otro_almacen(self):
        paquete = self._registrar("REABASTECIMIENTO", ubicacion=self.ubicacion_principal)
        ContenidoReabastecimientoPaquete.objects.create(
            paquete=paquete, producto=self.producto, cantidad=Decimal("2"),
            ubicacion_destino=self.ubicacion_trasero,
        )
        with self.assertRaises(ErrorPaqueteria):
            ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.usuario)

    def test_entrada_rechaza_producto_inactivo(self):
        paquete = self._registrar("REABASTECIMIENTO", ubicacion=self.ubicacion_principal)
        ContenidoReabastecimientoPaquete.objects.create(
            paquete=paquete, producto=self.producto, cantidad=Decimal("2"),
            ubicacion_destino=self.ubicacion_principal,
        )
        self.producto.activo = False
        self.producto.save(update_fields=["activo", "actualizado_en"])
        with self.assertRaisesRegex(ErrorPaqueteria, "producto"):
            ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.usuario)

    def test_entrada_rechaza_almacen_o_ubicacion_inactivos(self):
        for campo in ("almacen", "ubicacion"):
            paquete = self._registrar("REABASTECIMIENTO", ubicacion=self.ubicacion_principal)
            ContenidoReabastecimientoPaquete.objects.create(
                paquete=paquete, producto=self.producto, cantidad=Decimal("2"),
                ubicacion_destino=self.ubicacion_principal,
            )
            objetivo = self.principal if campo == "almacen" else self.ubicacion_principal
            objetivo.activo = False
            objetivo.save(update_fields=["activo", "actualizado_en"])
            with self.assertRaisesRegex(ErrorPaqueteria, "ubicación"):
                ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.usuario)
            objetivo.activo = True
            objetivo.save(update_fields=["activo", "actualizado_en"])

    def test_entrada_rechaza_posicion_existente_inactiva(self):
        paquete = self._registrar("REABASTECIMIENTO", ubicacion=self.ubicacion_principal)
        ContenidoReabastecimientoPaquete.objects.create(
            paquete=paquete, producto=self.producto, cantidad=Decimal("2"),
            ubicacion_destino=self.ubicacion_principal,
        )
        ExistenciaAlmacen.objects.create(
            producto=self.producto, ubicacion=self.ubicacion_principal, activo=False,
        )
        with self.assertRaisesRegex(ErrorPaqueteria, "inactiva"):
            ingresar_reabastecimiento(paquete_id=paquete.pk, usuario=self.usuario)

    def test_entrega_es_unica_resuelve_notificacion_y_deja_historial(self):
        paquete = self._registrar("TRABAJADOR", self.trabajador, self.ubicacion_principal)
        entregar_paquete(paquete_id=paquete.pk, recibido_por_nombre="Ana Paquete", observaciones="Completo", usuario=self.usuario)
        paquete.refresh_from_db()
        self.assertEqual(paquete.estado, PaqueteAlmacen.Estado.ENTREGADO)
        self.assertFalse(NotificacionSistema.objects.get(usuario_destino=self.usuario_trabajador).activo)
        self.assertTrue(HistorialPaqueteAlmacen.objects.filter(paquete=paquete, accion="ENTREGA").exists())
        with self.assertRaises(ErrorPaqueteria):
            entregar_paquete(paquete_id=paquete.pk, recibido_por_nombre="Ana Paquete", observaciones="", usuario=self.usuario)

    def test_vistas_exigen_autenticacion_y_permiso(self):
        self.assertEqual(self.client.get(reverse("almacen:paqueteria")).status_code, 302)
        usuario = get_user_model().objects.create_user("sin-permiso", password="test")
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse("almacen:paqueteria")).status_code, 403)

    def test_listado_y_detalle_renderizan_con_worktab_embed(self):
        paquete = self._registrar()
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse("almacen:paqueteria"), {"embed": 1}).status_code, 200)
        respuesta = self.client.get(reverse("almacen:paqueteria_detalle", args=[paquete.pk]), {"embed": 1})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, paquete.folio)

    def test_paq_rc1_normaliza_formatos_por_contenido(self):
        from .services.paqueteria import normalizar_evidencia_paquete
        for formato in ('JPEG', 'PNG', 'WEBP', 'BMP', 'TIFF', 'GIF'):
            with self.subTest(formato=formato):
                salida = BytesIO()
                Image.new('RGB', (10, 8), 'blue').save(salida, format=formato)
                archivo = SimpleUploadedFile('foto.extension-distinta', salida.getvalue())
                resultado = normalizar_evidencia_paquete(archivo)
                self.assertTrue(resultado.name.endswith('.png'))
                with Image.open(resultado) as foto:
                    self.assertEqual(foto.format, 'PNG')
                    self.assertEqual(foto.size, (10, 8))
        with self.assertRaises(ErrorPaqueteria):
            normalizar_evidencia_paquete(SimpleUploadedFile('falsa.png', b'<svg>no es una foto</svg>'))

    def test_paq_rc1_ubicacion_habitual_no_inventa_rack(self):
        from .services.recepcion_fisica import ubicacion_habitual_stock
        self.assertIsNone(ubicacion_habitual_stock(self.producto, self.principal.pk))
        ExistenciaAlmacen.objects.create(producto=self.producto, ubicacion=self.ubicacion_principal, cantidad_total=Decimal('0'))
        self.assertEqual(ubicacion_habitual_stock(self.producto, self.principal.pk), self.ubicacion_principal)
        otra = UbicacionAlmacen.objects.create(almacen=self.principal, nombre='Rack alterno PAQ')
        ExistenciaAlmacen.objects.create(producto=self.producto, ubicacion=otra, cantidad_total=Decimal('1'))
        self.assertIsNone(ubicacion_habitual_stock(self.producto, self.principal.pk))
        self.producto.ubicacion_predeterminada = otra
        self.producto.save(update_fields=['ubicacion_predeterminada'])
        self.assertEqual(ubicacion_habitual_stock(self.producto, self.principal.pk), otra)
