import json
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.db import IntegrityError, transaction

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area
from apps.recursos_humanos.models import Puesto, Trabajador
from apps.sistema.forms import UsuarioSistemaCreateForm
from apps.sistema.models import (
    EntregaCredencialInicial, ModuloSistema, PerfilUsuarioSistema, PermisoRolModulo, RolSistema,
)
from apps.sistema.services.credenciales_iniciales import proponer_usernames


CREDENCIALES_ENTREGADAS = []


def entrega_prueba(*, usuario, password_temporal, perfil):
    CREDENCIALES_ENTREGADAS.append((usuario.pk, bool(password_temporal), perfil.pk))


@override_settings(SETTINGS_MODULE="config.settings_test")
class PreparacionUsuariosGDSTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(nombre_comercial="GDS", razon_social="GDS")
        cls.area = Area.objects.create(nombre="Dirección", area_sistema="DIRECCION")
        for clave in ("MI_ESPACIO", "DIRECCION", "VENTAS", "PROYECTOS", "ALMACEN", "CENTRO_REPORTES", "FINANZAS", "SISTEMA"):
            ModuloSistema.objects.create(clave=clave, nombre=clave)
        cls.rol_jefe_institucional = RolSistema.objects.create(
            clave="INSTITUCIONAL_DIRECCION_JEFE_AREA",
            nombre="Dirección - Jefe de área", area="DIRECCION", jerarquia="JEFE_AREA",
        )
        cls.rol_operativo_institucional = RolSistema.objects.create(
            clave="INSTITUCIONAL_DIRECCION_OPERATIVO_AREA",
            nombre="Dirección - Operativo de área", area="DIRECCION", jerarquia="OPERATIVO_AREA",
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_jefe_institucional,
            modulo=ModuloSistema.objects.get(clave="DIRECCION"),
            puede_ver=True, puede_editar=True, puede_enviar=True,
        )

    def test_roles_directivos_separan_programacion_y_no_conceden_sistema(self):
        call_command("preparar_roles_direccion_gds", aplicar=True)
        ids_primera = set(RolSistema.objects.filter(
            clave__in=("DIRECCION_GERENCIA_GENERAL", "DIRECCION_REPRESENTANTE_LEGAL")
        ).values_list("pk", flat=True))
        call_command("preparar_roles_direccion_gds", aplicar=True)
        gerencia = RolSistema.objects.get(nombre="Dirección — Gerencia General")
        legal = RolSistema.objects.get(nombre="Dirección — Representante Legal")
        self.assertEqual(ids_primera, {gerencia.pk, legal.pk})
        self.rol_jefe_institucional.refresh_from_db()
        permiso_institucional = self.rol_jefe_institucional.permisos_modulo.get(
            modulo__clave="DIRECCION"
        )
        self.assertEqual(self.rol_jefe_institucional.nombre, "Dirección - Jefe de área")
        self.assertTrue(permiso_institucional.puede_enviar)
        self.assertEqual(RolSistema.objects.filter(area="DIRECCION").count(), 4)
        self.assertTrue(gerencia.permisos_modulo.get(modulo__clave="DIRECCION").puede_editar)
        self.assertFalse(legal.permisos_modulo.get(modulo__clave="DIRECCION").puede_editar)
        self.assertTrue(legal.permisos_modulo.get(modulo__clave="DIRECCION").puede_ver)
        self.assertFalse(gerencia.permisos_modulo.filter(modulo__clave="SISTEMA", puede_ver=True).exists())
        self.assertFalse(legal.permisos_modulo.filter(modulo__clave="SISTEMA", puede_ver=True).exists())

    def test_formulario_crea_usuario_sin_expediente_y_exige_cambio(self):
        call_command("preparar_roles_direccion_gds", aplicar=True)
        rol = RolSistema.objects.get(nombre="Dirección — Representante Legal")
        form = UsuarioSistemaCreateForm(data={
            "tipo_persona": "USUARIO_SISTEMA", "empresa": self.empresa.pk,
            "area": self.area.pk, "username": "directivo.prueba",
            "password1": "Temporal-segura-123!", "password2": "Temporal-segura-123!",
            "rol": rol.pk, "is_active": "on", "perfil_activo": "on",
            "debe_cambiar_password": "on",
        })
        self.assertTrue(form.is_valid(), form.errors.as_json())
        user = form.save()
        self.assertFalse(hasattr(user, "trabajador_profile"))
        self.assertFalse(hasattr(user, "personal_externo"))
        self.assertTrue(user.perfil_sistema.debe_cambiar_password)
        self.assertFalse(user.is_staff)

    @override_settings(SETTINGS_MODULE="config.settings")
    def test_roles_rechaza_aplicar_si_no_es_entorno_autorizado(self):
        with self.assertRaisesMessage(CommandError, "La aplicación solo se permite"):
            call_command("preparar_roles_direccion_gds", aplicar=True)

    def test_rechaza_clave_especializada_asignada_a_clasificacion_ambigua(self):
        RolSistema.objects.create(
            clave="DIRECCION_GERENCIA_GENERAL", nombre="Conflicto",
            area="VENTAS", jerarquia="JEFE_AREA",
        )
        with self.assertRaises(CommandError):
            call_command("preparar_roles_direccion_gds", validar=True)

    @override_settings(
        SETTINGS_MODULE="config.settings_test",
        SIPRES_CREDENTIAL_DELIVERY_BACKEND=(
            "apps.sistema.test_preparacion_usuarios_gds.entrega_prueba"
        )
    )
    def test_alta_controlada_simula_aplica_e_idempotente(self):
        CREDENCIALES_ENTREGADAS.clear()
        call_command("preparar_roles_direccion_gds", aplicar=True)
        actor = get_user_model().objects.create_superuser("actor-tecnico", "", "prueba")
        datos = [{
            "username": "propietario.prueba", "tipo": "USUARIO_SISTEMA",
            "empresa": "GDS", "area": "Dirección",
            "rol_clave": "DIRECCION_REPRESENTANTE_LEGAL", "email": "",
        }]
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "manifiesto.json"
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            call_command("preparar_cuentas_gds", ruta, dry_run=True)
            self.assertFalse(get_user_model().objects.filter(username="propietario.prueba").exists())
            call_command("preparar_cuentas_gds", ruta, aplicar=True, actor=actor.username)
            call_command("preparar_cuentas_gds", ruta, aplicar=True, actor=actor.username)
        self.assertEqual(get_user_model().objects.filter(username="propietario.prueba").count(), 1)
        perfil = PerfilUsuarioSistema.objects.get(usuario__username="propietario.prueba")
        self.assertTrue(perfil.debe_cambiar_password)
        self.assertEqual(len(CREDENCIALES_ENTREGADAS), 1)


@override_settings(SETTINGS_MODULE="config.settings_test")
class CuentasLaboralesGDSTests(TestCase):
    def setUp(self):
        self.empresa = Empresa.objects.create(nombre_comercial="Empresa prueba", razon_social="Empresa prueba")
        self.area = Area.objects.create(nombre="Soporte", area_sistema="SOPORTE_TECNICO")
        self.puesto = Puesto.objects.create(nombre="Auxiliar", jerarquia_sistema="AUXILIAR_AREA")
        self.modulo = ModuloSistema.objects.create(clave="SOPORTE_TECNICO", nombre="Soporte")
        self.rol = RolSistema.objects.create(clave="INSTITUCIONAL_SOPORTE_TECNICO_AUXILIAR_AREA", nombre="Soporte auxiliar", area="SOPORTE_TECNICO", jerarquia="AUXILIAR_AREA")
        PermisoRolModulo.objects.create(rol=self.rol, modulo=self.modulo, puede_ver=True)
        self.trabajador = Trabajador.objects.create(
            nombre="Ángel Segundo", apellido_paterno="Pérez", apellido_materno="Prueba",
            sexo="OTRO", empresa=self.empresa, area=self.area, puesto=self.puesto,
            estado_laboral="ACTIVO", activo=True,
        )
        self.actor = get_user_model().objects.create_superuser("actor-lote", "", "prueba")

    def manifiesto(self, carpeta, username="angel.perez"):
        ruta = Path(carpeta) / "cuentas.json"
        ruta.write_text(json.dumps([{
            "trabajador_id": self.trabajador.pk, "tipo": "TRABAJADOR",
            "username": username, "rol_clave": self.rol.clave,
        }]), encoding="utf-8")
        return ruta

    @override_settings(SETTINGS_MODULE="config.settings")
    def test_cuentas_rechaza_aplicar_si_no_es_entorno_autorizado(self):
        with self.assertRaisesMessage(CommandError, "Se prohíbe aplicar"):
            call_command(
                "preparar_cuentas_trabajadores_gds",
                Path("/tmp/manifiesto-no-leer.json"),
                aplicar=True,
                esperados=1,
            )

    def test_username_unicode_y_colision_determinista(self):
        propuestas = proponer_usernames([self.trabajador], {"angel.perez"})
        self.assertEqual(propuestas[self.trabajador.pk], "angel.segundo.perez")

    def test_validar_y_dry_run_no_generan_secretos_ni_escrituras(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = self.manifiesto(carpeta)
            call_command("preparar_cuentas_trabajadores_gds", ruta, validar=True, esperados=1)
            call_command("preparar_cuentas_trabajadores_gds", ruta, dry_run=True, esperados=1)
        self.assertFalse(get_user_model().objects.filter(username="angel.perez").exists())
        self.assertFalse(EntregaCredencialInicial.objects.exists())

    def test_aplicar_genera_ficha_privada_cuenta_y_entrega_pendiente(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as carpeta:
            ruta = self.manifiesto(carpeta)
            fichas = Path(carpeta) / "fichas"
            call_command(
                "preparar_cuentas_trabajadores_gds", ruta, aplicar=True,
                esperados=1, actor=self.actor.username,
                confirmar="CREAR_19_CUENTAS_GDS", directorio_fichas=fichas,
                acceso_url="https://sipres.example.test/",
            )
            entrega = EntregaCredencialInicial.objects.get()
            archivo = fichas / entrega.ficha_nombre
            self.assertTrue(archivo.exists())
            self.assertEqual(archivo.stat().st_mode & 0o777, 0o600)
            self.assertTrue(archivo.read_bytes().startswith(b"%PDF"))
        usuario = get_user_model().objects.get(username="angel.perez")
        self.assertTrue(usuario.is_active)
        self.assertFalse(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)
        self.assertTrue(usuario.perfil_sistema.debe_cambiar_password)
        self.assertEqual(entrega.estado, "PENDIENTE")

    def test_error_pdf_revierte_cuenta_y_vinculo(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as carpeta:
            ruta = self.manifiesto(carpeta)
            with self.assertRaises(Exception):
                call_command(
                    "preparar_cuentas_trabajadores_gds", ruta, aplicar=True,
                    esperados=1, actor=self.actor.username,
                    confirmar="CREAR_19_CUENTAS_GDS", directorio_fichas=Path(carpeta) / "fichas",
                    acceso_url="javascript:invalido",
                )
        self.trabajador.refresh_from_db()
        self.assertIsNone(self.trabajador.usuario_id)
        self.assertFalse(get_user_model().objects.filter(username="angel.perez").exists())

    def test_slot_unico_impide_dos_fichas_pendientes_en_mariadb(self):
        usuario = get_user_model().objects.create_user(username="trabajador.slot")
        primera = EntregaCredencialInicial.objects.create(
            usuario=usuario, trabajador=self.trabajador, folio="CRED-SLOT-1",
            ficha_nombre="uno.pdf", creada_por=self.actor,
        )
        self.assertEqual(primera.pendiente_usuario_id, usuario.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            EntregaCredencialInicial.objects.create(
                usuario=usuario, trabajador=self.trabajador, folio="CRED-SLOT-2",
                ficha_nombre="dos.pdf", creada_por=self.actor,
            )
        primera.estado = EntregaCredencialInicial.Estado.ANULADA
        primera.save(update_fields=["estado"])
        segunda = EntregaCredencialInicial.objects.create(
            usuario=usuario, trabajador=self.trabajador, folio="CRED-SLOT-3",
            ficha_nombre="tres.pdf", creada_por=self.actor,
        )
        self.assertEqual(segunda.pendiente_usuario_id, usuario.pk)
