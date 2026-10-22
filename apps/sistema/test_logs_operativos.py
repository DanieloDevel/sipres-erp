import threading
import uuid
from unittest import skipUnless

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, transaction
from django.test import Client, RequestFactory, TestCase, TransactionTestCase
from django.urls import reverse
from django.forms import modelform_factory

from apps.sistema.admin import EventoOperativoAdmin
from apps.sistema.auditoria_contexto import contexto_operativo
from apps.sistema.models import (
    EventoOperativo,
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.auditoria_operativa import (
    ErrorAuditoriaOperativa,
    EventoDuplicadoIncompatible,
    registrar_evento_operativo,
    registrar_politica_evento,
)
from apps.sistema.services.permisos_service import usuario_puede_ver_logs_operativos
from apps.sistema.admin_mixins import AdminAuditableMixin, AdminSoloLecturaOperativaMixin


User = get_user_model()
ACCION = 'PRUEBA_NUCLEO_LOGS'
registrar_politica_evento(
    ACCION,
    antes=('estado', 'cantidad'),
    despues=('estado', 'cantidad'),
    referencias=('objeto_id',),
    metadatos=('codigo',),
)


class _AdminAuditablePrueba(AdminAuditableMixin, admin.ModelAdmin):
    pass


class _AdminSoloLecturaPrueba(AdminSoloLecturaOperativaMixin, admin.ModelAdmin):
    pass


class EventoOperativoServiceTests(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user(
            username='auditora', first_name='Ana', last_name='Dirección',
            password='segura-test',
        )

    def datos(self, **cambios):
        datos = {
            'modulo': 'SISTEMA',
            'accion': ACCION,
            'resultado': EventoOperativo.Resultado.EXITOSO,
            'descripcion': 'Se completó una operación de prueba.',
            'entidad_tipo': 'sistema.Prueba',
            'entidad_id': '42',
            'entidad_etiqueta': 'Prueba 42',
            'actor': self.usuario,
            'antes': {'estado': 'PENDIENTE'},
            'despues': {'estado': 'COMPLETO'},
            'referencias': {'objeto_id': 42},
            'metadatos': {'codigo': 'OK'},
            'clave_deduplicacion': f'prueba:{uuid.uuid4()}',
            'origen': EventoOperativo.Origen.WEB,
        }
        datos.update(cambios)
        return datos

    def test_registra_todos_los_resultados_y_actor_historico(self):
        for resultado in EventoOperativo.Resultado.values:
            evento, creado = registrar_evento_operativo(**self.datos(
                resultado=resultado,
                clave_deduplicacion=f'resultado:{resultado}',
            ))
            self.assertTrue(creado)
            self.assertEqual(evento.actor_usuario, self.usuario)
            self.assertEqual(evento.actor_username_snapshot, 'auditora')
            self.assertEqual(evento.actor_nombre_snapshot, 'Ana Dirección')
        self.assertEqual(EventoOperativo.objects.count(), 4)

    def test_actor_sistema_y_api_no_requieren_usuario(self):
        sistema, _ = registrar_evento_operativo(**self.datos(
            actor=None, actor_tipo=EventoOperativo.ActorTipo.SISTEMA,
            actor_identificador='activador-operativo',
            clave_deduplicacion='actor:sistema',
        ))
        api, _ = registrar_evento_operativo(**self.datos(
            actor=None, actor_tipo=EventoOperativo.ActorTipo.API,
            actor_identificador='site-survey-gds',
            origen=EventoOperativo.Origen.API,
            clave_deduplicacion='actor:api',
        ))
        self.assertIsNone(sistema.actor_usuario)
        self.assertEqual(sistema.actor_username_snapshot, 'activador-operativo')
        self.assertEqual(api.actor_tipo, EventoOperativo.ActorTipo.API)

    def test_snapshot_actor_permanece_al_eliminar_usuario(self):
        evento, _ = registrar_evento_operativo(**self.datos())
        self.usuario.delete()
        evento.refresh_from_db()
        self.assertIsNone(evento.actor_usuario)
        self.assertEqual(evento.actor_username_snapshot, 'auditora')

    def test_sanitizacion_exige_politica_y_rechaza_secretos_objetos_y_binarios(self):
        with self.assertRaises(ErrorAuditoriaOperativa):
            registrar_evento_operativo(**self.datos(antes={'campo_no_permitido': 1}))
        with self.assertRaises(ErrorAuditoriaOperativa):
            registrar_evento_operativo(**self.datos(metadatos={'token': 'secreto'}))
        with self.assertRaises(ErrorAuditoriaOperativa):
            registrar_evento_operativo(**self.datos(despues={'estado': self.usuario}))
        with self.assertRaises(ErrorAuditoriaOperativa):
            registrar_evento_operativo(**self.datos(despues={'estado': b'binario'}))
        with self.assertRaises(ErrorAuditoriaOperativa):
            registrar_evento_operativo(**self.datos(
                despues={'estado': {'campo_interno_arbitrario': 'dato'}},
            ))

    def test_deduplicacion_devuelve_evento_y_rechaza_contenido_incompatible(self):
        datos = self.datos(clave_deduplicacion='operacion-unica')
        primero, creado = registrar_evento_operativo(**datos)
        segundo, creado_segundo = registrar_evento_operativo(**datos)
        self.assertTrue(creado)
        self.assertFalse(creado_segundo)
        self.assertEqual(primero.pk, segundo.pk)
        with self.assertRaises(EventoDuplicadoIncompatible):
            registrar_evento_operativo(**{
                **datos,
                'descripcion': 'Contenido diferente.',
            })

    def test_admin_legitimo_registra_diff_compacto_sin_valores_privados(self):
        request = RequestFactory().post('/admin/sistema/modulosistema/add/')
        request.user = self.usuario
        Formulario = modelform_factory(
            ModuloSistema, fields=('nombre', 'clave', 'activo')
        )
        form = Formulario({'nombre': 'Prueba admin', 'clave': 'PRUEBA_ADMIN', 'activo': True})
        self.assertTrue(form.is_valid())
        objeto = form.save(commit=False)
        administrador = _AdminAuditablePrueba(ModuloSistema, admin.site)
        with transaction.atomic():
            administrador.save_model(request, objeto, form, change=False)
        evento = EventoOperativo.objects.get(accion='ADMIN_REGISTRO_CREADO')
        self.assertEqual(evento.entidad_id, str(objeto.pk))
        self.assertEqual(evento.despues, {'atributos': {'activo': True}})
        self.assertNotIn('Prueba admin', str(evento.metadatos))

    def test_admin_operativo_permanece_solo_lectura_incluso_para_superusuario(self):
        request = RequestFactory().post('/admin/operacion/')
        request.user = User.objects.create_superuser('root-auditoria', 'root@example.test', 'x')
        administrador = _AdminSoloLecturaPrueba(ModuloSistema, admin.site)
        objeto = ModuloSistema.objects.create(nombre='Solo lectura', clave='SOLO_LECTURA')
        self.assertFalse(administrador.has_add_permission(request))
        self.assertFalse(administrador.has_change_permission(request, objeto))
        self.assertFalse(administrador.has_delete_permission(request, objeto))

    def test_varios_eventos_comparten_correlacion(self):
        correlacion = uuid.uuid4()
        primero, _ = registrar_evento_operativo(**self.datos(
            correlacion_id=correlacion, clave_deduplicacion='corr:1'
        ))
        segundo, _ = registrar_evento_operativo(**self.datos(
            correlacion_id=correlacion, clave_deduplicacion='corr:2'
        ))
        self.assertNotEqual(primero.pk, segundo.pk)
        self.assertEqual(primero.correlacion_id, segundo.correlacion_id)

    def test_contexto_explicito_propaga_correlacion_origen_y_metodo(self):
        correlacion = uuid.uuid4()
        with contexto_operativo(
            correlacion_id=correlacion, origen='PROCESO', usuario=self.usuario,
            ruta='tarea/automatica', metodo='JOB',
        ):
            evento, _ = registrar_evento_operativo(**self.datos(
                actor=None, origen=None, correlacion_id=None,
                clave_deduplicacion='contexto:1',
            ))
        self.assertEqual(evento.correlacion_id, correlacion)
        self.assertEqual(evento.actor_usuario, self.usuario)
        self.assertEqual(evento.metadatos['_metodo'], 'JOB')

    def test_evento_exitoso_se_revierte_con_transaccion(self):
        try:
            with transaction.atomic():
                registrar_evento_operativo(**self.datos(
                    clave_deduplicacion='rollback:exito'
                ))
                raise RuntimeError('revertir operación')
        except RuntimeError:
            pass
        self.assertFalse(
            EventoOperativo.objects.filter(
                clave_deduplicacion='rollback:exito'
            ).exists()
        )

    def test_evento_en_transaccion_anidada_sigue_a_la_operacion_exterior(self):
        try:
            with transaction.atomic():
                with transaction.atomic():
                    registrar_evento_operativo(**self.datos(
                        clave_deduplicacion='rollback:anidado'
                    ))
                raise RuntimeError('revertir transacción exterior')
        except RuntimeError:
            pass
        self.assertFalse(EventoOperativo.objects.filter(
            clave_deduplicacion='rollback:anidado').exists())

    def test_error_se_registra_despues_del_rollback(self):
        try:
            with transaction.atomic():
                registrar_evento_operativo(**self.datos(
                    clave_deduplicacion='rollback:interno'
                ))
                raise RuntimeError('falló negocio')
        except RuntimeError:
            registrar_evento_operativo(**self.datos(
                resultado=EventoOperativo.Resultado.ERROR,
                descripcion='La operación falló y fue revertida.',
                clave_deduplicacion='rollback:error',
            ))
        self.assertFalse(EventoOperativo.objects.filter(
            clave_deduplicacion='rollback:interno').exists())
        self.assertTrue(EventoOperativo.objects.filter(
            clave_deduplicacion='rollback:error', resultado='ERROR').exists())

    def test_modelo_impide_editar_y_eliminar_por_orm_ordinario(self):
        evento, _ = registrar_evento_operativo(**self.datos())
        evento.descripcion = 'Intento de alteración'
        with self.assertRaises(ValidationError):
            evento.save()
        with self.assertRaises(ValidationError):
            evento.delete()


class LogsOperativosAccesoInterfazTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sistema = ModuloSistema.objects.create(
            clave='SISTEMA', nombre='Sistema', activo=True,
        )
        cls.direccion = ModuloSistema.objects.create(
            clave='DIRECCION', nombre='Dirección', activo=True,
        )
        cls.rol_direccion = RolSistema.objects.create(
            nombre='Dirección auditoría', area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol_externo = RolSistema.objects.create(
            nombre='Ventas auditoría', area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_direccion, modulo=cls.direccion, puede_ver=True,
        )

    def usuario(self, username, rol, **campos):
        user = User.objects.create_user(username=username, password='segura-test', **campos)
        PerfilUsuarioSistema.objects.create(usuario=user, rol=rol, activo=True)
        return user

    def crear_evento(self, actor, indice=1, **cambios):
        datos = {
            'modulo': 'SISTEMA', 'accion': ACCION,
            'resultado': EventoOperativo.Resultado.EXITOSO,
            'descripcion': f'Evento {indice}', 'entidad_tipo': 'sistema.Prueba',
            'entidad_id': str(indice), 'actor': actor,
            'antes': {'estado': 'A'}, 'despues': {'estado': 'B'},
            'referencias': {'objeto_id': indice}, 'metadatos': {'codigo': 'OK'},
            'documento_referencia': f'DOC-{indice}',
            'expediente_id': indice,
            'clave_deduplicacion': f'ui:{actor.pk}:{indice}',
            'origen': 'WEB',
        }
        datos.update(cambios)
        return registrar_evento_operativo(**datos)[0]

    def test_direccion_vigente_puede_consultar(self):
        user = self.usuario('directora', self.rol_direccion)
        self.assertTrue(usuario_puede_ver_logs_operativos(user))
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('sistema:logs_operativos')).status_code, 200)

    def test_permiso_explicito_autoriza_otra_area(self):
        user = self.usuario('auditora-admin', self.rol_externo)
        perfil = user.perfil_sistema
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=self.sistema,
            puede_ver=True, puede_ver_logs_operativos=True,
        )
        self.assertTrue(usuario_puede_ver_logs_operativos(user))

    def test_sistema_ver_o_editar_no_concede_logs(self):
        user = self.usuario('sistema-general', self.rol_externo)
        PermisoUsuarioModulo.objects.create(
            perfil=user.perfil_sistema, modulo=self.sistema,
            puede_ver=True, puede_editar=True,
        )
        self.client.force_login(user)
        self.assertFalse(usuario_puede_ver_logs_operativos(user))
        self.assertEqual(self.client.get(reverse('sistema:logs_operativos')).status_code, 403)

    def test_usuario_inactivo_no_accede_a_url_directa(self):
        user = self.usuario('directora-inactiva', self.rol_direccion, is_active=False)
        self.assertFalse(usuario_puede_ver_logs_operativos(user))
        self.client.force_login(user)
        respuesta = self.client.get(reverse('sistema:logs_operativos'))
        self.assertIn(respuesta.status_code, (302, 403))

    def test_superusuario_accede(self):
        user = User.objects.create_superuser('root-auditoria', password='segura-test')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('sistema:logs_operativos')).status_code, 200)

    def test_get_listado_y_detalle_no_escriben_y_soportan_embed(self):
        user = self.usuario('directora-get', self.rol_direccion)
        evento = self.crear_evento(user)
        total = EventoOperativo.objects.count()
        self.client.force_login(user)
        listado = self.client.get(reverse('sistema:logs_operativos'), {'embed': '1'})
        detalle = self.client.get(
            reverse('sistema:logs_operativos_detail', args=[evento.pk]),
            {'embed': '1'},
        )
        self.assertEqual(listado.status_code, 200)
        self.assertContains(detalle, 'Antes')
        self.assertNotContains(detalle, "{'estado':")
        self.assertEqual(EventoOperativo.objects.count(), total)

    def test_filtros_y_paginacion_conservan_resultados(self):
        user = self.usuario('directora-filtros', self.rol_direccion)
        for indice in range(1, 52):
            self.crear_evento(user, indice)
        self.client.force_login(user)
        pagina = self.client.get(reverse('sistema:logs_operativos'), {
            'modulo': 'SISTEMA', 'actor': 'directora-filtros', 'page': 2,
        })
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(pagina.context['pagina'].number, 2)
        filtrado = self.client.get(reverse('sistema:logs_operativos'), {
            'documento': 'DOC-51', 'entidad_id': '51', 'expediente': '51',
        })
        self.assertEqual(filtrado.context['pagina'].paginator.count, 1)

    def test_middleware_asigna_correlaciones_distintas_y_no_crea_eventos(self):
        user = self.usuario('directora-contexto', self.rol_direccion)
        self.client.force_login(user)
        total = EventoOperativo.objects.count()
        primera = self.client.get(reverse('sistema:logs_operativos'))
        segunda = self.client.get(reverse('sistema:logs_operativos'))
        self.assertNotEqual(
            primera.headers['X-Correlation-ID'], segunda.headers['X-Correlation-ID']
        )
        self.assertEqual(EventoOperativo.objects.count(), total)

    def test_admin_es_solo_lectura(self):
        model_admin = EventoOperativoAdmin(EventoOperativo, admin.site)
        request = RequestFactory().get('/admin/sistema/eventooperativo/')
        request.user = User.objects.create_superuser('root-admin', password='segura-test')
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request))


@skipUnless(connection.vendor == 'mysql', 'La concurrencia real requiere MySQL/InnoDB.')
class EventoOperativoConcurrenciaMySQLTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.usuario = User.objects.create_user('audit-concurrente')

    def test_clave_concurrente_crea_un_solo_evento(self):
        barrera = threading.Barrier(2)
        resultados = []
        errores = []

        def ejecutar():
            close_old_connections()
            try:
                usuario = User.objects.get(pk=self.usuario.pk)
                barrera.wait(timeout=5)
                evento, creado = registrar_evento_operativo(
                    modulo='SISTEMA', accion=ACCION, resultado='EXITOSO',
                    descripcion='Operación concurrente', entidad_tipo='sistema.Prueba',
                    entidad_id='1', actor=usuario, antes={'estado': 'A'},
                    despues={'estado': 'B'}, referencias={'objeto_id': 1},
                    metadatos={'codigo': 'OK'}, origen='PROCESO',
                    clave_deduplicacion='concurrencia:evento:1',
                    correlacion_id=uuid.UUID('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'),
                )
                resultados.append((evento.pk, creado))
            except Exception as exc:
                errores.append(exc)
            finally:
                close_old_connections()

        hilos = [threading.Thread(target=ejecutar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=10)
        self.assertFalse(errores)
        self.assertEqual(EventoOperativo.objects.filter(
            clave_deduplicacion='concurrencia:evento:1').count(), 1)
        self.assertEqual(len(resultados), 2)
