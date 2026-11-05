from datetime import date
from io import StringIO

from django.contrib.auth import authenticate, get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.management.commands.crear_cuentas_trabajadores_docker import (
    CONFIRMACION_APLICAR,
    password_temporal_laboratorio,
    username_laboratorio,
)
from apps.sistema.models import PerfilUsuarioSistema, RolSistema


@override_settings(SETTINGS_MODULE="config.settings_test")
class CrearCuentasTrabajadoresDockerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gds = Empresa.objects.create(
            nombre_comercial="GDS", razon_social="GDS pruebas"
        )
        cls.osfra = Empresa.objects.create(
            nombre_comercial="OSFRA", razon_social="OSFRA pruebas"
        )
        cls.area = Area.objects.create(
            nombre="Ventas laboratorio", area_sistema=RolSistema.AreaSistema.VENTAS
        )
        cls.puesto = Puesto.objects.create(
            nombre="Auxiliar laboratorio",
            jerarquia_sistema=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        cls.rol = RolSistema.objects.create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.VENTAS,
                RolSistema.Jerarquia.AUXILIAR_AREA,
            ),
            nombre="Ventas - Auxiliar laboratorio",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
            activo=True,
        )
        cls.actor = get_user_model().objects.create_superuser(
            username="actor-docker-pruebas", password="actor-seguro"
        )

    def setUp(self):
        for numero in range(1, 20):
            Trabajador.objects.create(
                nombre="Citlali María" if numero == 1 else f"Nombre{numero}",
                apellido_paterno="Guzmán" if numero == 1 else f"Apellido{numero}",
                apellido_materno="Prueba",
                fecha_nacimiento=date(1990, (numero % 12) + 1, (numero % 27) + 1),
                sexo=Trabajador.Sexo.OTRO,
                empresa=self.gds if numero <= 17 else self.osfra,
                area=self.area,
                puesto=self.puesto,
                estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
                activo=True,
            )

    def ejecutar(self, modo, **extras):
        salida = StringIO()
        argumentos = {
            modo: True,
            "stdout": salida,
        }
        argumentos.update(extras)
        call_command("crear_cuentas_trabajadores_docker", **argumentos)
        return salida.getvalue()

    def aplicar(self):
        return self.ejecutar(
            "aplicar",
            actor=self.actor.username,
            confirmar=CONFIRMACION_APLICAR,
        )

    def test_primera_y_segunda_ejecucion_son_idempotentes(self):
        primera = self.aplicar()
        self.assertEqual(get_user_model().objects.exclude(pk=self.actor.pk).count(), 19)
        hashes = dict(
            get_user_model().objects.exclude(pk=self.actor.pk).values_list(
                "username", "password"
            )
        )

        segunda = self.aplicar()

        self.assertIn("Usuarios nuevos creados: 19", primera)
        self.assertIn("Usuarios existentes: 19", segunda)
        self.assertEqual(
            hashes,
            dict(
                get_user_model().objects.exclude(pk=self.actor.pk).values_list(
                    "username", "password"
                )
            ),
        )

    def test_username_y_password_normalizan_acentos_y_conservan_ceros(self):
        trabajador = Trabajador.objects.order_by("pk").first()
        trabajador.fecha_nacimiento = date(1990, 4, 5)
        self.assertEqual(username_laboratorio(trabajador), "citlali.guzman")
        self.assertEqual(password_temporal_laboratorio(trabajador), "05041990cigu")

    def test_aplicar_vincula_perfil_empresa_rol_y_cambio_obligatorio(self):
        trabajador_gds = Trabajador.objects.filter(empresa=self.gds).first()
        trabajador_osfra = Trabajador.objects.filter(empresa=self.osfra).first()
        password = password_temporal_laboratorio(trabajador_gds)

        self.aplicar()

        for trabajador in (trabajador_gds, trabajador_osfra):
            trabajador.refresh_from_db()
            perfil = trabajador.usuario.perfil_sistema
            self.assertEqual(perfil.trabajador, trabajador)
            self.assertEqual(perfil.empresa, trabajador.empresa)
            self.assertEqual(perfil.area, trabajador.area)
            self.assertEqual(perfil.rol, self.rol)
            self.assertTrue(perfil.activo)
            self.assertTrue(perfil.debe_cambiar_password)
            self.assertFalse(trabajador.usuario.is_staff)
            self.assertFalse(trabajador.usuario.is_superuser)
            self.assertEqual(perfil.roles_adicionales.count(), 0)
        self.assertIsNotNone(
            authenticate(username=trabajador_gds.usuario.username, password=password)
        )

    def test_primer_acceso_obliga_cambio_e_invalida_password_temporal(self):
        trabajador = Trabajador.objects.order_by("pk").first()
        temporal = password_temporal_laboratorio(trabajador)
        self.aplicar()
        trabajador.refresh_from_db()
        usuario = trabajador.usuario

        self.assertTrue(self.client.login(username=usuario.username, password=temporal))
        respuesta = self.client.get(reverse("mi_espacio:index"))
        self.assertRedirects(
            respuesta,
            reverse("accounts:cambiar_password_inicial"),
            fetch_redirect_response=False,
        )
        nueva = "CambioSeguro#8264Qz"
        respuesta = self.client.post(
            reverse("accounts:cambiar_password_inicial"),
            {"new_password1": nueva, "new_password2": nueva},
        )
        self.assertEqual(respuesta.status_code, 302)
        usuario.refresh_from_db()
        usuario.perfil_sistema.refresh_from_db()
        self.assertFalse(usuario.perfil_sistema.debe_cambiar_password)
        self.assertTrue(usuario.check_password(nueva))
        self.assertFalse(usuario.check_password(temporal))

    def test_cuenta_existente_conserva_password_rol_y_estado(self):
        trabajador = Trabajador.objects.order_by("pk").first()
        otro_rol = RolSistema.objects.create(
            clave="PRUEBA_ROL_EXISTENTE_DOCKER",
            nombre="Rol previo",
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        usuario = get_user_model().objects.create_user(
            username=username_laboratorio(trabajador),
            password="password-previo",
            is_active=False,
        )
        hash_anterior = usuario.password
        trabajador.usuario = usuario
        trabajador.save(update_fields=["usuario", "actualizado_en"])
        PerfilUsuarioSistema.objects.create(
            usuario=usuario, trabajador=trabajador, rol=otro_rol, activo=False
        )

        self.aplicar()

        usuario.refresh_from_db()
        self.assertEqual(usuario.password, hash_anterior)
        self.assertFalse(usuario.is_active)
        self.assertEqual(usuario.perfil_sistema.rol, otro_rol)
        self.assertFalse(usuario.perfil_sistema.activo)

    def test_username_existente_de_otra_identidad_es_conflicto_y_revierte_lote(self):
        trabajador = Trabajador.objects.order_by("pk").first()
        get_user_model().objects.create_user(username=username_laboratorio(trabajador))

        with self.assertRaises(CommandError):
            self.aplicar()

        self.assertEqual(PerfilUsuarioSistema.objects.count(), 0)
        self.assertEqual(Trabajador.objects.filter(usuario__isnull=False).count(), 0)

    def test_vinculo_incompleto_es_conflicto(self):
        trabajador = Trabajador.objects.order_by("pk").first()
        usuario = get_user_model().objects.create_user(username="cuenta-distinta")
        trabajador.usuario = usuario
        trabajador.save(update_fields=["usuario", "actualizado_en"])

        with self.assertRaises(CommandError):
            self.ejecutar("validar")

    def test_fecha_faltante_y_rol_inactivo_bloquean_sin_escrituras(self):
        trabajador = Trabajador.objects.order_by("pk").first()
        trabajador.fecha_nacimiento = None
        trabajador.save(update_fields=["fecha_nacimiento", "actualizado_en"])
        self.rol.activo = False
        self.rol.save(update_fields=["activo", "actualizado_en"])

        with self.assertRaises(CommandError):
            self.aplicar()

        self.assertEqual(PerfilUsuarioSistema.objects.count(), 0)

    def test_dry_run_no_escribe_ni_expone_password_o_fecha(self):
        salida = self.ejecutar("dry_run")

        self.assertIn("Usuarios nuevos por crear: 19", salida)
        self.assertEqual(PerfilUsuarioSistema.objects.count(), 0)
        for trabajador in Trabajador.objects.all():
            self.assertNotIn(password_temporal_laboratorio(trabajador), salida)
            self.assertNotIn(trabajador.fecha_nacimiento.isoformat(), salida)

    @override_settings(
        SETTINGS_MODULE="config.settings_docker",
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": "db_sipres"}},
    )
    def test_rechaza_base_protegida(self):
        with self.assertRaises(CommandError):
            self.ejecutar("validar")

    @override_settings(SETTINGS_MODULE="config.settings")
    def test_rechaza_aplicar_en_sandbox_sin_identidad_de_pruebas(self):
        with self.assertRaisesMessage(CommandError, "exige config.settings_docker"):
            self.ejecutar("aplicar")

    def test_cantidad_o_distribucion_incorrecta_se_rechaza(self):
        Trabajador.objects.order_by("pk").last().delete()
        with self.assertRaises(CommandError):
            self.ejecutar("validar")

