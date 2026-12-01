from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.management import call_command
from django.template import Context, Template
from django.utils import timezone
from django.urls import reverse
from django.http import QueryDict

from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.permisos_service import (
    obtener_accesos_efectivos_usuario,
    usuario_tiene_permiso,
)
from datetime import date


class RolesChoferesTecnicosTests(TestCase):
    def test_carga_base_incluye_todas_las_jerarquias_sin_duplicar(self):
        from io import StringIO

        for _ in range(2):
            call_command("cargar_sistema_base", stdout=StringIO())
        for area, modulo in (("CHOFERES", "PARQUE_VEHICULAR"),
                             ("TECNICOS", "CENTRO_REPORTES")):
            for jerarquia in RolSistema.Jerarquia.values:
                rol = RolSistema.objects.get(area=area, jerarquia=jerarquia)
                self.assertTrue(rol.activo)
                permiso = PermisoRolModulo.objects.get(rol=rol, modulo__clave=modulo)
                self.assertTrue(permiso.puede_ver)
                self.assertTrue(
                    PermisoRolModulo.objects.get(
                        rol=rol, modulo__clave="MI_ESPACIO"
                    ).puede_ver
                )
                self.assertFalse(permiso.puede_autorizar)
                self.assertFalse(
                    PermisoRolModulo.objects.filter(rol=rol)
                    .exclude(modulo__clave__in={"MI_ESPACIO", modulo})
                    .filter(puede_ver=True)
                    .exists()
                )
                if jerarquia != "OPERATIVO_AREA":
                    self.assertIn(RolSistema.Jerarquia(jerarquia).label, rol.nombre)

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.direccion.models import Empresa
from apps.sistema.forms import (
    UsuarioSistemaCreateForm,
    UsuarioSistemaUpdateForm,
)
from apps.sistema.models import NotificacionSistema, PerfilUsuarioSistema, RolSistema
from apps.sistema.services.flujo_notificaciones_service import (
    clave_evento_flujo,
    notificar_evento_flujo,
    resolver_evento_flujo,
)



class PermisoEnviarTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            username="ventas-prueba",
            password="prueba",
        )
        self.rol = RolSistema.objects.create(
            nombre="Ventas prueba",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        self.modulo = ModuloSistema.objects.create(
            clave="VENTAS",
            nombre="Ventas",
        )
        self.perfil = PerfilUsuarioSistema.objects.create(
            usuario=self.usuario,
            rol=self.rol,
        )
        self.permiso_rol = PermisoRolModulo.objects.create(
            rol=self.rol,
            modulo=self.modulo,
            puede_ver=True,
        )

    def test_enviar_no_se_confunde_con_editar(self):
        self.permiso_rol.puede_editar = True
        self.permiso_rol.save(update_fields=["puede_editar"])

        self.assertFalse(usuario_tiene_permiso(self.usuario, "VENTAS", "enviar"))

    def test_permiso_enviar_puede_venir_del_rol(self):
        self.permiso_rol.puede_enviar = True
        self.permiso_rol.save(update_fields=["puede_enviar"])

        self.assertTrue(usuario_tiene_permiso(self.usuario, "VENTAS", "enviar"))
        acceso = obtener_accesos_efectivos_usuario(self.usuario)[0]
        self.assertTrue(acceso["puede_enviar"])

    def test_permiso_enviar_puede_ser_adicional(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil,
            modulo=self.modulo,
            puede_enviar=True,
        )

        self.assertTrue(usuario_tiene_permiso(self.usuario, "VENTAS", "enviar"))


class FacultadEntradaManualInventarioTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="facultad-inventario")
        self.rol = RolSistema.objects.create(
            nombre="Mesa ayuda para facultad",
            area=RolSistema.AreaSistema.MESA_AYUDA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        self.modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén facultad")
        self.perfil = PerfilUsuarioSistema.objects.create(usuario=self.usuario, rol=self.rol)

    def test_autorizar_generico_no_implica_entrada_manual(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil, modulo=self.modulo, puede_ver=True, puede_autorizar=True,
        )
        self.assertFalse(
            usuario_tiene_permiso(self.usuario, "ALMACEN", "registrar_entrada_manual")
        )

    def test_facultad_especifica_es_independiente_del_area_laboral(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil, modulo=self.modulo,
            puede_registrar_entrada_manual=True,
        )
        self.assertTrue(
            usuario_tiene_permiso(self.usuario, "ALMACEN", "registrar_entrada_manual")
        )
        acceso = obtener_accesos_efectivos_usuario(self.usuario)[0]
        self.assertTrue(acceso["puede_registrar_entrada_manual"])

    def test_facultad_se_asigna_desde_permisos_adicionales(self):
        administrador = get_user_model().objects.create_superuser(
            username="admin-facultades", email="admin@example.test", password="x"
        )
        self.client.force_login(administrador)
        url = reverse("sistema:usuario_permisos_update", args=[self.usuario.pk])
        respuesta = self.client.get(url)
        self.assertContains(respuesta, "Entrada manual")
        permiso = PermisoUsuarioModulo.objects.get(perfil=self.perfil, modulo=self.modulo)
        respuesta = self.client.post(url, {
            f"permiso_{permiso.pk}_registrar_entrada_manual": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        permiso.refresh_from_db()
        self.assertTrue(permiso.puede_registrar_entrada_manual)
        self.assertTrue(permiso.puede_ver)


class MatrizJerarquiaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("cargar_sistema_base", verbosity=0)

    def permiso(self, area, jerarquia, modulo):
        return PermisoRolModulo.objects.get(
            rol__area=area,
            rol__jerarquia=jerarquia,
            modulo__clave=modulo,
        )

    def test_jefe_gestiona_y_autoriza_su_modulo(self):
        permiso = self.permiso("ALMACENISTA", "JEFE_AREA", "ALMACEN")
        self.assertTrue(permiso.puede_ver)
        self.assertFalse(permiso.puede_crear)
        self.assertFalse(permiso.puede_editar)
        self.assertTrue(permiso.puede_autorizar)
        self.assertTrue(permiso.puede_preparar_material)
        self.assertTrue(permiso.puede_entregar_material)
        self.assertTrue(permiso.puede_conciliar_devolucion)
        self.assertTrue(permiso.puede_ajustar_inventario)
        self.assertTrue(permiso.puede_administrar_catalogos)

    def test_dashboard_global_no_existe_y_mi_espacio_es_base(self):
        self.assertFalse(ModuloSistema.objects.filter(clave="DASHBOARD").exists())
        for rol in RolSistema.objects.filter(clave__startswith="INSTITUCIONAL_"):
            permiso = self.permiso(rol.area, rol.jerarquia, "MI_ESPACIO")
            self.assertTrue(permiso.puede_ver)

    def test_rrhh_no_se_concede_a_contabilidad_ni_direccion_auxiliar(self):
        self.assertFalse(self.permiso("CONTADURIA", "JEFE_AREA", "RRHH").puede_ver)
        self.assertFalse(self.permiso("DIRECCION", "AUXILIAR_AREA", "RRHH").puede_ver)

    def test_auxiliar_almacen_no_recibe_operaciones_sensibles(self):
        permiso = self.permiso("ALMACENISTA", "AUXILIAR_AREA", "ALMACEN")
        self.assertFalse(permiso.puede_ajustar_inventario)
        self.assertFalse(permiso.puede_trasladar_inventario)
        self.assertFalse(permiso.puede_resolver_incidencias)
        self.assertFalse(permiso.puede_administrar_catalogos)

    def test_operativo_ejecuta_sin_autorizar(self):
        permiso = self.permiso("VENTAS", "OPERATIVO_AREA", "VENTAS")
        self.assertTrue(permiso.puede_ver)
        self.assertTrue(permiso.puede_crear)
        self.assertTrue(permiso.puede_editar)
        self.assertFalse(permiso.puede_autorizar)
        self.assertFalse(permiso.puede_enviar)

    def test_auxiliar_captura_sin_editar_ni_autorizar(self):
        permiso = self.permiso("PROYECTOS", "AUXILIAR_AREA", "PROYECTOS")
        self.assertTrue(permiso.puede_ver)
        self.assertTrue(permiso.puede_crear)
        self.assertFalse(permiso.puede_editar)
        self.assertFalse(permiso.puede_autorizar)

    def test_todas_las_jerarquias_de_ventas_preparan_prefacturas(self):
        for jerarquia in RolSistema.Jerarquia.values:
            with self.subTest(jerarquia=jerarquia):
                permiso = self.permiso("VENTAS", jerarquia, "FINANZAS")
                self.assertTrue(permiso.puede_ver)
                self.assertTrue(permiso.puede_crear_prefactura)
                self.assertTrue(permiso.puede_editar_prefactura)
                self.assertFalse(permiso.puede_crear)
                self.assertFalse(permiso.puede_editar)
                self.assertFalse(permiso.puede_consultar_todas_prefacturas)
                self.assertFalse(permiso.puede_reasignar_prefactura)
                self.assertFalse(permiso.puede_confirmar_envio_prefactura)
                self.assertFalse(permiso.puede_registrar_aceptacion_prefactura)
                self.assertFalse(permiso.puede_administrar_emisores)
                self.assertFalse(
                    permiso.puede_administrar_configuracion_fiscal
                )

    def test_contabilidad_no_hereda_creacion_ni_edicion_de_prefacturas(self):
        for jerarquia in RolSistema.Jerarquia.values:
            with self.subTest(jerarquia=jerarquia):
                permiso = self.permiso("CONTADURIA", jerarquia, "FINANZAS")
                self.assertFalse(permiso.puede_crear_prefactura)
                self.assertFalse(permiso.puede_editar_prefactura)

    def test_recursos_humanos_tiene_roles_formales(self):
        self.assertEqual(RolSistema.objects.filter(area="RRHH").count(), 3)
        permiso = self.permiso("RRHH", "JEFE_AREA", "RRHH")
        self.assertTrue(permiso.puede_autorizar)


class PermisosPlantillaTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="operativo-ui")
        self.rol = RolSistema.objects.create(
            nombre="Operativo UI",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        self.modulo = ModuloSistema.objects.create(clave="ALMACEN", nombre="Almacén")
        self.perfil = PerfilUsuarioSistema.objects.create(usuario=self.usuario, rol=self.rol)
        PermisoRolModulo.objects.create(
            rol=self.rol,
            modulo=self.modulo,
            puede_ver=True,
            puede_editar=True,
        )

    def render_permiso(self):
        plantilla = Template(
            '{% load permisos_tags %}'
            '{% tiene_permiso usuario "ALMACEN" "autorizar" as autorizado %}'
            '{% if autorizado %}AUTORIZA{% else %}NO_AUTORIZA{% endif %}'
        )
        return plantilla.render(Context({"usuario": self.usuario}))

    def test_oculta_accion_si_el_rol_no_autoriza(self):
        self.assertEqual(self.render_permiso(), "NO_AUTORIZA")

    def test_muestra_accion_con_excepcion_individual(self):
        PermisoUsuarioModulo.objects.create(
            perfil=self.perfil,
            modulo=self.modulo,
            puede_autorizar=True,
        )
        self.assertEqual(self.render_permiso(), "AUTORIZA")

# Create your tests here.

User = get_user_model()


class UsuarioSistemaTrabajadorSyncTests(TestCase):

    def setUp(self):
        self.empresa = Empresa.objects.create(
            nombre_comercial='Empresa pruebas usuarios',
            razon_social='Empresa pruebas usuarios',
        )
        self.area = Area.objects.create(
            nombre='Área pruebas usuarios',
            area_sistema='PROYECTOS',
        )

        self.puesto = Puesto.objects.create(
            nombre='Puesto pruebas usuarios',
            jerarquia_sistema='OPERATIVO_AREA',
        )

        self.rol = RolSistema.objects.create(
            nombre='Rol pruebas usuarios',
            area='PROYECTOS',
            jerarquia='OPERATIVO_AREA',
            activo=True,
        )

    def crear_trabajador(
        self,
        nombre,
        apellido,
        curp,
        rfc,
    ):
        return Trabajador.objects.create(
            nombre=nombre,
            apellido_paterno=apellido,
            nacionalidad='Mexicana',
            sexo=Trabajador.Sexo.MASCULINO,
            curp=curp,
            rfc=rfc,
            empresa=self.empresa,
            area=self.area,
            puesto=self.puesto,
            fecha_ingreso=date(2026, 9, 17),
            salario_real_diario=350,
            estado_laboral=Trabajador.EstadoLaboral.REGISTRADO,
            estado_cartilla_militar=Trabajador.EstadoCartilla.PENDIENTE,
        )

    def test_crear_usuario_sincroniza_trabajador_y_perfil(self):
        trabajador = self.crear_trabajador(
            nombre='Juan',
            apellido='Prueba',
            curp='JUPR900101HVZNBN01',
            rfc='JUPR900101AB1',
        )

        form = UsuarioSistemaCreateForm(
            data={
                'username': 'juan.prueba',
                'first_name': 'Juan',
                'last_name': 'Prueba',
                'email': 'juan@example.com',
                'is_active': 'on',
                'password1': 'Temporal123*',
                'password2': 'Temporal123*',
                'rol': self.rol.pk,
                'trabajador': trabajador.pk,
                'perfil_activo': 'on',
            }
        )

        self.assertTrue(
            form.is_valid(),
            form.errors.as_json(),
        )

        usuario = form.save()

        trabajador.refresh_from_db()

        perfil = PerfilUsuarioSistema.objects.get(
            usuario=usuario
        )

        self.assertEqual(
            trabajador.usuario_id,
            usuario.pk,
        )

        self.assertEqual(
            perfil.trabajador_id,
            trabajador.pk,
        )

    def datos_alta(self, trabajador=None, **cambios):
        datos = {
            'tipo_persona': 'TRABAJADOR',
            'username': 'cuenta.trabajador',
            'first_name': 'Cuenta',
            'last_name': 'Trabajador',
            'email': 'cuenta@example.test',
            'is_active': 'on',
            'password1': 'Temporal123*',
            'password2': 'Temporal123*',
            'rol': str(self.rol.pk),
            'trabajador': str(trabajador.pk) if trabajador else '',
            'perfil_activo': 'on',
        }
        datos.update(cambios)
        return datos

    def test_alta_recupera_trabajador_si_una_plantilla_envia_selector_duplicado(self):
        trabajador = self.crear_trabajador(
            nombre='Fabiola', apellido='Prueba',
            curp='FAPR900101MVZNBB01', rfc='FAPR900101AB1',
        )
        datos = QueryDict('', mutable=True)
        datos.update(self.datos_alta(trabajador))
        datos.setlist('trabajador', [str(trabajador.pk), ''])

        form = UsuarioSistemaCreateForm(data=datos)

        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.cleaned_data['trabajador'], trabajador)

    def test_alta_exige_trabajador_y_conserva_seleccion_ante_otro_error(self):
        sin_trabajador = UsuarioSistemaCreateForm(data=self.datos_alta())
        self.assertFalse(sin_trabajador.is_valid())
        self.assertIn('trabajador', sin_trabajador.errors)

        trabajador = self.crear_trabajador(
            nombre='Persona', apellido='Seleccionada',
            curp='PESE900101MVZNLL01', rfc='PESE900101AB1',
        )
        form = UsuarioSistemaCreateForm(data=self.datos_alta(
            trabajador, password2='NoCoincide123*'
        ))
        self.assertFalse(form.is_valid())
        self.assertEqual(str(form['trabajador'].value()), str(trabajador.pk))
        self.assertIn('password2', form.errors)

    def test_alta_rechaza_trabajador_ya_vinculado_con_mensaje_claro(self):
        trabajador = self.crear_trabajador(
            nombre='Persona', apellido='Vinculada',
            curp='PEVI900101MVZNNL01', rfc='PEVI900101AB1',
        )
        existente = User.objects.create_user(username='cuenta.existente')
        trabajador.usuario = existente
        trabajador.save(update_fields=['usuario', 'actualizado_en'])

        form = UsuarioSistemaCreateForm(data=self.datos_alta(trabajador))

        self.assertFalse(form.is_valid())
        self.assertIn('ya tiene un usuario vinculado', ' '.join(form.errors['trabajador']))

    def test_selector_filtra_trabajadores_por_empresa_y_area(self):
        incluido = self.crear_trabajador(
            nombre='Persona', apellido='Incluida',
            curp='PEIN900101MVZNNC01', rfc='PEIN900101AB1',
        )
        otra_empresa = Empresa.objects.create(
            nombre_comercial='Otra empresa pruebas', razon_social='Otra empresa pruebas'
        )
        otra_area = Area.objects.create(nombre='Otra área usuarios')
        excluido = Trabajador.objects.create(
            nombre='Persona', apellido_paterno='Excluida',
            sexo=Trabajador.Sexo.FEMENINO,
            curp='PEEX900101MVZNXC01', rfc='PEEX900101AB1',
            empresa=otra_empresa, area=otra_area, puesto=self.puesto,
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
        )
        form = UsuarioSistemaCreateForm(data=self.datos_alta(
            incluido, empresa=str(self.empresa.pk), area=str(self.area.pk),
        ))

        self.assertIn(incluido, form.fields['trabajador'].queryset)
        self.assertNotIn(excluido, form.fields['trabajador'].queryset)

    def test_editar_usuario_reasigna_trabajador(self):
        trabajador_anterior = self.crear_trabajador(
            nombre='Pedro',
            apellido='Anterior',
            curp='PEAN900101HVZNND01',
            rfc='PEAN900101AB1',
        )

        trabajador_nuevo = self.crear_trabajador(
            nombre='Luis',
            apellido='Nuevo',
            curp='LUNU900101HVZNVV01',
            rfc='LUNU900101AB1',
        )

        usuario = User.objects.create_user(
            username='usuario.reasignar',
            password='Temporal123*',
            first_name='Pedro',
            last_name='Anterior',
        )

        PerfilUsuarioSistema.objects.create(
            usuario=usuario,
            rol=self.rol,
            trabajador=trabajador_anterior,
            activo=True,
        )

        trabajador_anterior.usuario = usuario
        trabajador_anterior.save(
            update_fields=[
                'usuario',
                'actualizado_en',
            ]
        )

        form = UsuarioSistemaUpdateForm(
            instance=usuario,
            data={
                'username': usuario.username,
                'first_name': usuario.first_name,
                'last_name': usuario.last_name,
                'email': usuario.email,
                'is_active': 'on',
                'rol': self.rol.pk,
                'trabajador': trabajador_nuevo.pk,
                'perfil_activo': 'on',
            }
        )

        self.assertTrue(
            form.is_valid(),
            form.errors.as_json(),
        )

        form.save()

        trabajador_anterior.refresh_from_db()
        trabajador_nuevo.refresh_from_db()

        perfil = PerfilUsuarioSistema.objects.get(
            usuario=usuario
        )

        self.assertIsNone(
            trabajador_anterior.usuario_id
        )

        self.assertEqual(
            trabajador_nuevo.usuario_id,
            usuario.pk,
        )

        self.assertEqual(
            perfil.trabajador_id,
            trabajador_nuevo.pk,
        )

    def test_editar_usuario_permite_desvincular_trabajador(self):
        trabajador = self.crear_trabajador(
            nombre='Mario',
            apellido='Desvincular',
            curp='MADE900101HVZRSN01',
            rfc='MADE900101AB1',
        )

        usuario = User.objects.create_user(
            username='usuario.desvincular',
            password='Temporal123*',
            first_name='Mario',
            last_name='Desvincular',
        )

        perfil = PerfilUsuarioSistema.objects.create(
            usuario=usuario,
            rol=self.rol,
            trabajador=trabajador,
            activo=True,
        )

        trabajador.usuario = usuario
        trabajador.save(
            update_fields=[
                'usuario',
                'actualizado_en',
            ]
        )

        form = UsuarioSistemaUpdateForm(
            instance=usuario,
            data={
                'username': usuario.username,
                'first_name': usuario.first_name,
                'last_name': usuario.last_name,
                'email': usuario.email,
                'is_active': 'on',
                'rol': self.rol.pk,
                'trabajador': '',
                'perfil_activo': 'on',
            }
        )

        self.assertTrue(
            form.is_valid(),
            form.errors.as_json(),
        )

        form.save()

        trabajador.refresh_from_db()
        perfil.refresh_from_db()

        self.assertIsNone(
            trabajador.usuario_id
        )

        self.assertIsNone(
            perfil.trabajador_id
        )


class FlujoNotificacionesServiceTests(TestCase):
    def test_reintento_no_duplica_ni_reactiva_notificacion_resuelta(self):
        datos = {
            "evento": "REQUISICION_ENVIADA_ALMACEN",
            "referencia_id": 91,
            "titulo": "Nueva requisición",
            "mensaje": "RMV-PRUEBA",
            "modulo_origen": "PROYECTOS",
            "modulo_destino": NotificacionSistema.ModuloDestino.ALMACEN,
        }

        notificacion, creada = notificar_evento_flujo(**datos)
        self.assertTrue(creada)

        notificacion.leida = True
        notificacion.save(update_fields=["leida"])
        resolver_evento_flujo(
            evento=datos["evento"],
            referencia_id=datos["referencia_id"],
            modulo_destino=datos["modulo_destino"],
        )

        repetida, creada_repetida = notificar_evento_flujo(
            **{**datos, "mensaje": "RMV-PRUEBA actualizada"}
        )
        repetida.refresh_from_db()

        self.assertFalse(creada_repetida)
        self.assertEqual(repetida.pk, notificacion.pk)
        self.assertTrue(repetida.leida)
        self.assertFalse(repetida.activo)
        self.assertEqual(repetida.mensaje, "RMV-PRUEBA actualizada")
        self.assertEqual(
            NotificacionSistema.objects.filter(
                referencia_modelo=clave_evento_flujo(datos["evento"]),
                referencia_id=datos["referencia_id"],
            ).count(),
            1,
        )

    def test_resolver_evento_no_desactiva_otro_destino(self):
        for destino in (
            NotificacionSistema.ModuloDestino.ALMACEN,
            NotificacionSistema.ModuloDestino.PROYECTOS,
        ):
            notificar_evento_flujo(
                evento="EVENTO_COMPARTIDO",
                referencia_id=7,
                titulo="Evento",
                mensaje="Pendiente",
                modulo_origen="PRUEBA",
                modulo_destino=destino,
            )

        resolver_evento_flujo(
            evento="EVENTO_COMPARTIDO",
            referencia_id=7,
            modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN,
        )

        self.assertFalse(
            NotificacionSistema.objects.get(
                modulo_destino=NotificacionSistema.ModuloDestino.ALMACEN
            ).activo
        )
        self.assertTrue(
            NotificacionSistema.objects.get(
                modulo_destino=NotificacionSistema.ModuloDestino.PROYECTOS
            ).activo
        )

    def test_flujo_ciclico_puede_reactivar_tarea_resuelta(self):
        datos = {
            "evento": "COTIZACION_REVISION_DIRECCION",
            "referencia_id": 35,
            "titulo": "Cotización pendiente",
            "mensaje": "GDS/XAL-PRUEBA",
            "modulo_origen": "VENTAS",
            "modulo_destino": NotificacionSistema.ModuloDestino.DIRECCION,
        }
        notificacion, _ = notificar_evento_flujo(**datos)
        notificacion.leida = True
        notificacion.fecha_leida = timezone.now()
        notificacion.save(update_fields=["leida", "fecha_leida"])
        resolver_evento_flujo(
            evento=datos["evento"],
            referencia_id=datos["referencia_id"],
            modulo_destino=datos["modulo_destino"],
        )

        reactivada, fue_reactivada = notificar_evento_flujo(
            **datos,
            reactivar_si_resuelta=True,
        )
        reactivada.refresh_from_db()

        self.assertTrue(fue_reactivada)
        self.assertTrue(reactivada.activo)
        self.assertFalse(reactivada.leida)
        self.assertIsNone(reactivada.fecha_leida)
