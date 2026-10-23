from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.sistema.models import (
    EventoOperativo,
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.permisos_service import (
    obtener_accesos_efectivos_usuario,
    obtener_modulos_visibles_usuario,
    usuario_tiene_permiso,
)


class AsignacionRolesAdicionalesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username='admin-roles', email='admin@example.test', password='prueba'
        )
        self.usuario = User.objects.create_user(username='colaborador', password='prueba')
        self.sin_permiso = User.objects.create_user(username='consulta-no-autorizada')
        self.rol_principal, _ = RolSistema.objects.get_or_create(
            clave='INSTITUCIONAL_PROYECTOS_OPERATIVO_AREA',
            defaults={'nombre': 'Proyectos operativo', 'area': 'PROYECTOS', 'jerarquia': 'OPERATIVO_AREA'},
        )
        self.rol_adicional, _ = RolSistema.objects.get_or_create(
            clave='INSTITUCIONAL_TECNICOS_AUXILIAR_AREA',
            defaults={'nombre': 'Técnicos auxiliar', 'area': 'TECNICOS', 'jerarquia': 'AUXILIAR_AREA'},
        )
        self.rol_inactivo, _ = RolSistema.objects.get_or_create(
            clave='INSTITUCIONAL_LICITACIONES_AUXILIAR_AREA',
            defaults={'nombre': 'Licitaciones inactivo', 'area': 'LICITACIONES',
                      'jerarquia': 'AUXILIAR_AREA', 'activo': False},
        )
        self.rol_inactivo.activo = False
        self.rol_inactivo.save(update_fields=['activo', 'actualizado_en'])
        self.modulo_proyectos, _ = ModuloSistema.objects.get_or_create(
            clave='PROYECTOS', defaults={'nombre': 'Proyectos', 'orden': 1}
        )
        self.modulo_tecnicos, _ = ModuloSistema.objects.get_or_create(
            clave='CENTRO_REPORTES', defaults={'nombre': 'Centro de reportes', 'orden': 2}
        )
        self.modulo_individual, _ = ModuloSistema.objects.get_or_create(
            clave='ALMACEN', defaults={'nombre': 'Almacén', 'orden': 3}
        )
        PermisoRolModulo.objects.update_or_create(
            rol=self.rol_principal, modulo=self.modulo_proyectos,
            defaults={'puede_ver': True, 'puede_editar': True},
        )
        PermisoRolModulo.objects.update_or_create(
            rol=self.rol_adicional, modulo=self.modulo_tecnicos,
            defaults={'puede_ver': True},
        )
        self.perfil = PerfilUsuarioSistema.objects.create(
            usuario=self.usuario, rol=self.rol_principal,
        )
        self.url_guardar = reverse('sistema:asignar_roles_update', args=[self.perfil.pk])

    def test_asigna_y_retira_sin_cambiar_rol_principal_y_audita(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            self.url_guardar, {'roles_adicionales': [self.rol_adicional.pk]}
        )
        self.assertEqual(respuesta.status_code, 302)
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.rol, self.rol_principal)
        self.assertEqual(list(self.perfil.roles_adicionales.all()), [self.rol_adicional])
        evento = EventoOperativo.objects.get(accion='ROL_ADICIONAL_ASIGNADO')
        self.assertEqual(evento.actor_usuario, self.admin)
        self.assertEqual(evento.referencias['rol_id'], self.rol_adicional.pk)

        self.client.post(self.url_guardar, {})
        self.assertFalse(self.perfil.roles_adicionales.exists())
        self.assertTrue(
            EventoOperativo.objects.filter(accion='ROL_ADICIONAL_RETIRADO').exists()
        )

    def test_permisos_efectivos_y_navegacion_suman_todos_los_origenes(self):
        self.perfil.roles_adicionales.add(self.rol_adicional)
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil, modulo=self.modulo_individual, puede_ver=True,
        )
        self.assertTrue(usuario_tiene_permiso(self.usuario, 'PROYECTOS', 'editar'))
        self.assertTrue(usuario_tiene_permiso(self.usuario, 'CENTRO_REPORTES', 'ver'))
        self.assertTrue(usuario_tiene_permiso(self.usuario, 'ALMACEN', 'ver'))
        claves = set(obtener_modulos_visibles_usuario(self.usuario).values_list('clave', flat=True))
        self.assertEqual(claves, {'PROYECTOS', 'CENTRO_REPORTES', 'ALMACEN'})
        accesos = {
            item['modulo'].clave: item for item in obtener_accesos_efectivos_usuario(self.usuario)
        }
        self.assertEqual(accesos['CENTRO_REPORTES']['origen'], 'Roles institucionales')
        self.assertIn(self.rol_adicional, accesos['CENTRO_REPORTES']['roles_origen'])
        self.assertEqual(accesos['ALMACEN']['origen'], 'Permiso individual')

    def test_previene_duplicar_principal_e_incluir_rol_inactivo(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            self.url_guardar,
            {'roles_adicionales': [self.rol_principal.pk, self.rol_inactivo.pk]},
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(self.perfil.roles_adicionales.exists())

    def test_usuario_no_autorizado_no_puede_asignar(self):
        self.client.force_login(self.sin_permiso)
        respuesta = self.client.post(
            self.url_guardar, {'roles_adicionales': [self.rol_adicional.pk]}
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(self.perfil.roles_adicionales.exists())

    def test_usuario_y_perfil_inactivos_no_reciben_permisos_efectivos(self):
        self.perfil.roles_adicionales.add(self.rol_adicional)
        self.usuario.is_active = False
        self.usuario.save(update_fields=['is_active'])
        self.assertFalse(usuario_tiene_permiso(self.usuario, 'CENTRO_REPORTES', 'ver'))
        self.usuario.is_active = True
        self.usuario.save(update_fields=['is_active'])
        self.perfil.activo = False
        self.perfil.save(update_fields=['activo'])
        self.assertFalse(usuario_tiene_permiso(self.usuario, 'CENTRO_REPORTES', 'ver'))
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            self.url_guardar, {'roles_adicionales': [self.rol_adicional.pk]}
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertTrue(
            self.perfil.roles_adicionales.filter(pk=self.rol_adicional.pk).exists()
        )

    def test_listado_y_detalle_muestran_roles_y_permisos(self):
        self.perfil.roles_adicionales.add(self.rol_adicional)
        self.client.force_login(self.admin)
        listado = self.client.get(reverse('sistema:asignar_roles'), {'embed': 1, 'q': 'Técnicos'})
        self.assertEqual(listado.status_code, 200)
        self.assertContains(listado, 'colaborador')
        self.assertContains(listado, self.rol_adicional.nombre)
        detalle = self.client.get(
            reverse('sistema:asignar_roles_detail', args=[self.perfil.pk]), {'embed': 1}
        )
        self.assertContains(detalle, 'Roles adicionales')
        self.assertContains(detalle, 'Centro de reportes')
