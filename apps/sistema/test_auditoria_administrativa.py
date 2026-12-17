from unittest.mock import patch
import threading
from unittest import skipUnless

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.db import close_old_connections, connection
from django.test import RequestFactory, TestCase, TransactionTestCase
from django.urls import reverse

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area
from apps.sistema.admin import RolSistemaAdmin, UsuarioAuditadoAdmin
from apps.sistema.models import (
    EventoOperativo, ModuloSistema, PerfilUsuarioSistema,
    PermisoRolModulo, PermisoUsuarioModulo, RolSistema,
)
from apps.sistema.services.auditoria_operativa import ErrorAuditoriaOperativa
from apps.sistema.views import usuario_permisos_update


User = get_user_model()


class AuditoriaAdministrativaViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sistema = ModuloSistema.objects.create(clave='SISTEMA', nombre='Sistema')
        cls.almacen = ModuloSistema.objects.create(clave='ALMACEN', nombre='Almacén')
        cls.rol = RolSistema.objects.create(
            nombre='Rol inicial', area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.otro_rol = RolSistema.objects.create(
            nombre='Rol posterior', area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        for rol in (cls.rol, cls.otro_rol):
            for modulo in (cls.sistema, cls.almacen):
                PermisoRolModulo.objects.create(rol=rol, modulo=modulo)
        cls.admin_user = User.objects.create_superuser(
            username='admin-auditoria', email='admin@test.local', password='Segura123*'
        )
        cls.empresa = Empresa.objects.create(
            nombre_comercial='Empresa auditoría', razon_social='Empresa auditoría',
        )
        cls.area = Area.objects.create(nombre='Área auditoría')

    def setUp(self):
        self.client.force_login(self.admin_user)

    def payload_usuario(self, **cambios):
        datos = {
            'username': 'cuenta.auditada', 'first_name': 'Cuenta',
            'last_name': 'Auditada', 'email': 'cuenta@test.local',
            'is_active': 'on', 'rol': str(self.rol.pk), 'perfil_activo': 'on',
            'tipo_persona': 'USUARIO_SISTEMA', 'empresa': str(self.empresa.pk),
            'area': str(self.area.pk),
        }
        datos.update(cambios)
        return datos

    def crear_usuario_objetivo(self):
        usuario = User.objects.create_user(
            username='cuenta.auditada', password='Anterior123*',
            first_name='Cuenta', last_name='Auditada',
            email='cuenta@test.local', is_active=True,
        )
        PerfilUsuarioSistema.objects.create(
            usuario=usuario, rol=self.rol, activo=True,
        )
        return usuario

    def test_crear_usuario_registra_actor_sin_password(self):
        datos = self.payload_usuario(
            password1='Temporal123*', password2='Temporal123*'
        )
        respuesta = self.client.post(reverse('sistema:usuario_create'), datos)
        self.assertEqual(respuesta.status_code, 302)
        evento = EventoOperativo.objects.get(accion='USUARIO_CREADO')
        self.assertEqual(evento.actor_usuario, self.admin_user)
        self.assertEqual(evento.despues['estado']['username'], 'cuenta.auditada')
        self.assertNotIn('Temporal123', str(evento.antes) + str(evento.despues) + str(evento.metadatos))

    def test_edicion_real_y_envio_sin_cambios(self):
        usuario = self.crear_usuario_objetivo()
        url = reverse('sistema:usuario_update', args=[usuario.pk])
        respuesta = self.client.post(url, self.payload_usuario(first_name='Nombre nuevo'))
        self.assertEqual(respuesta.status_code, 302)
        evento = EventoOperativo.objects.get(accion='USUARIO_EDITADO')
        self.assertIn('first_name', evento.metadatos['campos_modificados'])
        cantidad = EventoOperativo.objects.count()
        respuesta = self.client.post(url, self.payload_usuario(first_name='Nombre nuevo'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(EventoOperativo.objects.count(), cantidad)

    def test_activar_desactivar_y_cambiar_rol(self):
        usuario = self.crear_usuario_objetivo()
        toggle = reverse('sistema:usuario_toggle_activo', args=[usuario.pk])
        self.assertEqual(self.client.post(toggle).status_code, 302)
        self.assertTrue(EventoOperativo.objects.filter(
            accion='USUARIO_DESACTIVADO', entidad_id=str(usuario.pk)).exists())
        usuario.is_active = True
        usuario.save(update_fields=['is_active'])
        usuario.perfil_sistema.activo = True
        usuario.perfil_sistema.save(update_fields=['activo', 'actualizado_en'])
        url = reverse('sistema:usuario_update', args=[usuario.pk])
        self.client.post(url, self.payload_usuario(rol=str(self.otro_rol.pk)))
        self.assertTrue(EventoOperativo.objects.filter(
            accion='ROL_CAMBIADO', entidad_id=str(usuario.pk)).exists())

    def test_password_no_guarda_secreto_hash_ni_payload(self):
        usuario = self.crear_usuario_objetivo()
        respuesta = self.client.post(
            reverse('sistema:usuario_password_update', args=[usuario.pk]),
            {'password1': 'Nueva987*', 'password2': 'Nueva987*'},
        )
        self.assertEqual(respuesta.status_code, 302)
        evento = EventoOperativo.objects.get(accion='PASSWORD_RESTABLECIDA_ADMIN')
        serializado = f'{evento.antes}{evento.despues}{evento.referencias}{evento.metadatos}'
        self.assertNotIn('Nueva987', serializado)
        self.assertNotIn('pbkdf2_', serializado.lower())
        self.assertNotIn('password1', serializado.lower())

    def test_permisos_usuario_otorga_revoca_y_audita_logs(self):
        usuario = self.crear_usuario_objetivo()
        url = reverse('sistema:usuario_permisos_update', args=[usuario.pk])
        self.client.get(url)
        permiso = PermisoUsuarioModulo.objects.get(
            perfil=usuario.perfil_sistema, modulo=self.sistema,
        )
        respuesta = self.client.post(url, {
            f'permiso_{permiso.pk}_ver_logs_operativos': 'on',
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(EventoOperativo.objects.filter(
            accion='PERMISOS_USUARIO_OTORGADOS').exists())
        respuesta = self.client.post(url, {})
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(EventoOperativo.objects.filter(
            accion='PERMISOS_USUARIO_REVOCADOS').exists())

    def test_permisos_rol_se_compactan_en_un_evento(self):
        permiso = PermisoRolModulo.objects.get(rol=self.rol, modulo=self.almacen)
        respuesta = self.client.post(
            reverse('sistema:rol_permisos_update', args=[self.rol.pk]),
            {f'permiso_{permiso.pk}_ver': 'on', f'permiso_{permiso.pk}_editar': 'on'},
        )
        self.assertEqual(respuesta.status_code, 302)
        eventos = EventoOperativo.objects.filter(accion='PERMISOS_ROL_MODIFICADOS')
        self.assertEqual(eventos.count(), 1)
        self.assertIn('ALMACEN', eventos.get().metadatos['modulos_modificados'])

    def test_rechazo_por_permiso_se_audita_sin_exito(self):
        operador = User.objects.create_user(username='sin-permiso', password='x')
        self.client.force_login(operador)
        respuesta = self.client.post(reverse('sistema:usuario_create'), {})
        self.assertEqual(respuesta.status_code, 403)
        self.assertTrue(EventoOperativo.objects.filter(
            accion='OPERACION_ADMINISTRATIVA_RECHAZADA', resultado='RECHAZADO').exists())
        self.assertFalse(EventoOperativo.objects.filter(accion='USUARIO_CREADO').exists())

    def test_no_se_puede_elevar_acceso_logs_sin_tenerlo(self):
        operador = User.objects.create_user(username='autoriza-sin-logs', password='x')
        perfil_operador = PerfilUsuarioSistema.objects.create(usuario=operador, rol=self.rol)
        PermisoUsuarioModulo.objects.create(
            perfil=perfil_operador, modulo=self.sistema,
            puede_ver=True, puede_autorizar=True,
        )
        objetivo = self.crear_usuario_objetivo()
        self.client.force_login(operador)
        url = reverse('sistema:usuario_permisos_update', args=[objetivo.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        permiso = PermisoUsuarioModulo.objects.create(
            perfil=objetivo.perfil_sistema, modulo=self.sistema,
        )
        respuesta = self.client.post(url, {
            f'permiso_{permiso.pk}_ver_logs_operativos': 'on',
        })
        self.assertEqual(respuesta.status_code, 403)
        permiso.refresh_from_db()
        self.assertFalse(permiso.puede_ver_logs_operativos)
        self.assertTrue(EventoOperativo.objects.filter(
            accion='OPERACION_ADMINISTRATIVA_RECHAZADA').exists())

    def test_fallo_de_auditoria_revierte_creacion_y_error_se_registra_seguro(self):
        datos = self.payload_usuario(password1='Temporal123*', password2='Temporal123*')
        with patch(
            'apps.sistema.views.registrar_evento_operativo',
            side_effect=ErrorAuditoriaOperativa('fallo controlado'),
        ):
            with self.assertRaises(ErrorAuditoriaOperativa):
                self.client.post(reverse('sistema:usuario_create'), datos)
        self.assertFalse(User.objects.filter(username='cuenta.auditada').exists())
        evento = EventoOperativo.objects.get(accion='ERROR_ADMINISTRATIVO_SISTEMA')
        self.assertEqual(evento.metadatos['tipo_error'], 'ErrorAuditoriaOperativa')
        self.assertNotIn('Temporal123', str(evento.metadatos))


class AuditoriaAdministrativaAdminTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.actor = User.objects.create_superuser('admin-django', 'a@test.local', 'x')
        self.request = self.factory.post('/admin/sistema/rolsistema/add/')
        self.request.user = self.actor

    def test_crear_rol_desde_admin(self):
        rol = RolSistema(
            nombre='Rol desde Admin', area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        formulario = type('Form', (), {'changed_data': ['nombre', 'area', 'jerarquia']})()
        RolSistemaAdmin(RolSistema, admin.site).save_model(
            self.request, rol, formulario, change=False,
        )
        self.assertTrue(EventoOperativo.objects.filter(
            accion='ROL_CREADO', origen='ADMIN', entidad_id=str(rol.pk)).exists())

    def test_editar_usuario_desde_admin_sin_datos_sensibles(self):
        usuario = User.objects.create_user(username='admin-editado', password='secreto')
        usuario.first_name = 'Nuevo'
        formulario = type('Form', (), {'changed_data': ['first_name']})()
        UsuarioAuditadoAdmin(User, admin.site).save_model(
            self.request, usuario, formulario, change=True,
        )
        evento = EventoOperativo.objects.get(accion='USUARIO_EDITADO')
        self.assertEqual(evento.origen, 'ADMIN')
        self.assertNotIn('password', str(evento.metadatos).lower())


@skipUnless(connection.vendor == 'mysql', 'Requiere bloqueos reales de MySQL/InnoDB')
class AuditoriaPermisosConcurrenciaTests(TransactionTestCase):
    reset_sequences = True

    def test_dos_concesiones_simultaneas_dejan_un_solo_diff(self):
        sistema = ModuloSistema.objects.create(clave='SISTEMA', nombre='Sistema')
        rol = RolSistema.objects.create(
            nombre='Rol concurrente', area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        actor = User.objects.create_superuser('admin-concurrente', 'a@test.local', 'x')
        objetivo = User.objects.create_user(username='objetivo-concurrente')
        perfil = PerfilUsuarioSistema.objects.create(usuario=objetivo, rol=rol)
        permiso = PermisoUsuarioModulo.objects.create(perfil=perfil, modulo=sistema)
        barrera = threading.Barrier(2)
        errores = []

        def conceder():
            close_old_connections()
            try:
                usuario_actor = User.objects.get(pk=actor.pk)
                request = RequestFactory().post(
                    reverse('sistema:usuario_permisos_update', args=[objetivo.pk]),
                    {f'permiso_{permiso.pk}_ver_logs_operativos': 'on'},
                )
                request.user = usuario_actor
                barrera.wait(timeout=5)
                usuario_permisos_update(request, objetivo.pk)
            except Exception as exc:  # se reporta en el hilo principal
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [threading.Thread(target=conceder) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=10)

        self.assertFalse(errores)
        permiso.refresh_from_db()
        self.assertTrue(permiso.puede_ver_logs_operativos)
        self.assertEqual(EventoOperativo.objects.filter(
            accion='PERMISOS_USUARIO_OTORGADOS').count(), 1)
