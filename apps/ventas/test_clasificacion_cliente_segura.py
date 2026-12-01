"""Controles de clasificacion comercial en formularios y endpoints.

Datos ficticios en SQLite temporal. No se modifican clientes reales.
"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import EventoOperativo
from apps.ventas.forms import ClienteForm
from apps.ventas.models import Cliente


class ClasificacionClienteProtegidaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuario = get_user_model()
        cls.vendedor = usuario.objects.create_user(username='ventas-clasificacion-test')
        cls.superusuario = usuario.objects.create_superuser(
            username='tecnico-clasificacion-test',
            email='tecnico@test.invalid', password='solo-pruebas'
        )

    def setUp(self):
        self.cliente_nuevo = Cliente.objects.create(
            nombre_comercial='Cliente inicial de pruebas',
            tipo_cliente=Cliente.TipoCliente.NUEVO,
        )
        self.cliente_frecuente = Cliente.objects.create(
            nombre_comercial='Cliente frecuente preexistente',
            tipo_cliente=Cliente.TipoCliente.FRECUENTE,
        )

    def datos(self, nombre, tipo):
        return {'nombre_comercial': nombre, 'tipo_cliente': tipo, 'activo': 'on'}

    def post(self, usuario, url, datos):
        self.client.force_login(usuario)
        # El permiso genérico VENTAS/crear o editar ya fue obtenido;
        # aqui se verifica la restriccion especializada de clasificacion.
        with patch('apps.sistema.decorators.usuario_tiene_permiso', return_value=True):
            return self.client.post(url, datos)

    def test_formulario_no_ofrece_frecuente_a_vendedor_nuevo(self):
        formulario = ClienteForm(usuario=self.vendedor)
        valores = [clave for clave, _ in formulario.fields['tipo_cliente'].choices]
        self.assertNotIn(Cliente.TipoCliente.FRECUENTE, valores)
        self.assertIn(Cliente.TipoCliente.NUEVO, valores)
        self.assertIn(Cliente.TipoCliente.GOBIERNO, valores)

    def test_formulario_sin_usuario_no_permita_alta_frecuente(self):
        formulario = ClienteForm(data=self.datos('Alta no autorizada', 'FRECUENTE'))
        self.assertFalse(formulario.is_valid())
        self.assertIn('tipo_cliente', formulario.errors)

    def test_post_vendedor_no_puede_crear_frecuente(self):
        antes = Cliente.objects.count()
        respuesta = self.post(self.vendedor, reverse('ventas:cliente_create'),
                              self.datos('Alta forzada', 'FRECUENTE'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('tipo_cliente', respuesta.context['form'].errors)
        self.assertEqual(Cliente.objects.count(), antes)

    def test_post_vendedor_no_puede_convertir_nuevo_en_frecuente(self):
        respuesta = self.post(self.vendedor,
                             reverse('ventas:cliente_update', args=[self.cliente_nuevo.pk]),
                             self.datos('Intento de promocion', 'FRECUENTE'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('tipo_cliente', respuesta.context['form'].errors)
        self.cliente_nuevo.refresh_from_db()
        self.assertEqual(self.cliente_nuevo.tipo_cliente, Cliente.TipoCliente.NUEVO)
        self.assertEqual(self.cliente_nuevo.nombre_comercial,
                         'Cliente inicial de pruebas')

    def test_vendedor_puede_seguir_editando_nombre_y_telefono(self):
        datos = self.datos('Cambio normal de nombre', Cliente.TipoCliente.NUEVO)
        datos['telefono'] = '0000000000'
        respuesta = self.post(self.vendedor,
                             reverse('ventas:cliente_update', args=[self.cliente_nuevo.pk]),
                             datos)
        self.assertEqual(respuesta.status_code, 302)
        self.cliente_nuevo.refresh_from_db()
        self.assertEqual(self.cliente_nuevo.nombre_comercial, 'Cambio normal de nombre')
        self.assertEqual(self.cliente_nuevo.tipo_cliente, Cliente.TipoCliente.NUEVO)

    def test_vendedor_puede_editar_ficha_que_ya_es_frecuente(self):
        formulario = ClienteForm(instance=self.cliente_frecuente,
                                usuario=self.vendedor)
        self.assertIn(Cliente.TipoCliente.FRECUENTE,
                      [c for c, _ in formulario.fields['tipo_cliente'].choices])
        respuesta = self.post(self.vendedor,
                             reverse('ventas:cliente_update', args=[self.cliente_frecuente.pk]),
                             self.datos('Frecuente actualizado', 'FRECUENTE'))
        self.assertEqual(respuesta.status_code, 302)
        self.cliente_frecuente.refresh_from_db()
        self.assertEqual(self.cliente_frecuente.tipo_cliente, Cliente.TipoCliente.FRECUENTE)

    def test_vendedor_puede_registrar_gobierno(self):
        respuesta = self.post(self.vendedor, reverse('ventas:cliente_create'),
                             self.datos('Municipio de prueba', 'GOBIERNO'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(Cliente.objects.filter(nombre_comercial='Municipio de prueba',
                                               tipo_cliente='GOBIERNO').exists())

    def test_superusuario_puede_registrar_frecuente_excepcional(self):
        respuesta = self.post(self.superusuario, reverse('ventas:cliente_create'),
                             self.datos('Frecuente especial', 'FRECUENTE'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(Cliente.objects.filter(nombre_comercial='Frecuente especial',
                                               tipo_cliente='FRECUENTE').exists())
        self.assertTrue(EventoOperativo.objects.filter(accion='CLIENTE_CREADO',
                                                      actor_usuario=self.superusuario).exists())

    def test_superusuario_puede_reclasificar_y_evento_conserva_actor(self):
        respuesta = self.post(self.superusuario,
                             reverse('ventas:cliente_update', args=[self.cliente_nuevo.pk]),
                             self.datos('Reclasificacion controlada', 'FRECUENTE'))
        self.assertEqual(respuesta.status_code, 302)
        self.cliente_nuevo.refresh_from_db()
        self.assertEqual(self.cliente_nuevo.tipo_cliente, Cliente.TipoCliente.FRECUENTE)
        self.assertTrue(EventoOperativo.objects.filter(accion='CLIENTE_EDITADO',
                                                      actor_usuario=self.superusuario).exists())

    def test_inactivo_no_gana_excepcion_por_flag_superuser(self):
        self.superusuario.is_active = False
        self.superusuario.save(update_fields=['is_active'])
        form = ClienteForm(data=self.datos('Prueba inactivo', 'FRECUENTE'),
                           usuario=self.superusuario)
        self.assertFalse(form.is_valid())
        self.assertIn('tipo_cliente', form.errors)
