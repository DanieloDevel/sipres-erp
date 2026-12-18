from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import (
    Area,
    PersonalExterno,
    PersonaOperativa,
    ParticipanteResguardoColectivo,
    Puesto,
    ResguardoColectivo,
    ResguardoTrabajador,
    Trabajador,
)
from apps.recursos_humanos.services.personas_operativas_service import (
    BackfillPersonasOperativasBloqueado,
    IdentidadOperativaAmbigua,
    construir_plan_vinculacion_operativa,
    crear_identidad_multiple_confirmada,
    ejecutar_backfill_personas_operativas,
    estado_vigencia_operativa,
    representacion_publica_persona,
    resolver_desde_personal_externo,
    resolver_desde_trabajador,
    resolver_desde_usuario,
    roles_efectivos_persona,
    validar_integridad_personas_operativas,
    validar_plan_backfill_personas_operativas,
)
from apps.recursos_humanos.services.instaladores_service import (
    persona_puede_ser_responsable_tecnico,
)
from apps.sistema.models import PerfilUsuarioSistema, RolSistema
from apps.recursos_humanos.management.commands.backfill_personas_operativas_docker import (
    Command as BackfillCommand,
)


class PersonaOperativaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(
            nombre_comercial="Empresa identidad", razon_social="Empresa identidad"
        )
        cls.area = Area.objects.create(nombre="Área identidad")
        cls.puesto = Puesto.objects.create(nombre="Puesto identidad")
        cls.actor = get_user_model().objects.create_user("actor-identidad")

    def trabajador(self, usuario=None, **cambios):
        datos = {
            "nombre": "Persona",
            "apellido_paterno": "Laboral",
            "sexo": Trabajador.Sexo.OTRO,
            "empresa": self.empresa,
            "area": self.area,
            "puesto": self.puesto,
            "estado_laboral": Trabajador.EstadoLaboral.ACTIVO,
            "usuario": usuario,
        }
        datos.update(cambios)
        return Trabajador.objects.create(**datos)

    def externo(self, usuario=None, **cambios):
        datos = {
            "empresa": self.empresa,
            "area": self.area,
            "puesto": self.puesto,
            "nombre": "Persona",
            "apellido_paterno": "Externa",
            "modalidad": "Residencia profesional",
            "fecha_inicio": timezone.localdate() - timedelta(days=30),
            "usuario": usuario,
        }
        datos.update(cambios)
        return PersonalExterno.objects.create(**datos)

    def test_exige_al_menos_un_origen(self):
        with self.assertRaises(ValidationError):
            PersonaOperativa.objects.create()

    def test_resuelve_origen_trabajador_sin_exigir_usuario(self):
        trabajador = self.trabajador()
        persona = PersonaOperativa.objects.create(trabajador=trabajador)
        self.assertEqual(resolver_desde_trabajador(trabajador), persona)
        self.assertIsNone(persona.usuario)
        self.assertTrue(estado_vigencia_operativa(persona).vigente)

    def test_resuelve_externo_y_usuario_vinculado(self):
        usuario = get_user_model().objects.create_user("externo-identidad")
        externo = self.externo(usuario=usuario)
        persona = PersonaOperativa.objects.create(
            personal_externo=externo, usuario=usuario
        )
        self.assertEqual(resolver_desde_personal_externo(externo), persona)
        self.assertEqual(resolver_desde_usuario(usuario), persona)
        self.assertTrue(estado_vigencia_operativa(persona).externo_vigente)

    def test_origen_con_cuenta_exige_conservar_la_misma_cuenta(self):
        usuario = get_user_model().objects.create_user("laboral-identidad")
        otro = get_user_model().objects.create_user("otra-identidad")
        trabajador = self.trabajador(usuario=usuario)
        with self.assertRaises(ValidationError):
            PersonaOperativa.objects.create(trabajador=trabajador)
        with self.assertRaises(ValidationError):
            PersonaOperativa.objects.create(trabajador=trabajador, usuario=otro)

    def test_ambos_origenes_requieren_confirmacion_auditada(self):
        usuario = get_user_model().objects.create_user("doble-identidad")
        trabajador = self.trabajador(usuario=usuario)
        externo = self.externo()
        with self.assertRaises(ValidationError):
            PersonaOperativa.objects.create(
                trabajador=trabajador, personal_externo=externo, usuario=usuario
            )

        persona = crear_identidad_multiple_confirmada(
            trabajador=trabajador,
            personal_externo=externo,
            usuario=usuario,
            confirmada_por=self.actor,
            motivo="Correspondencia revisada documentalmente.",
        )
        self.assertTrue(persona.vinculacion_multiple_confirmada)
        self.assertEqual(persona.vinculada_por, self.actor)
        self.assertEqual(persona.vinculacion_confirmada_por, self.actor)
        self.assertIsNotNone(persona.fecha_confirmacion_vinculacion)

    def test_rechaza_usuarios_inconsistentes_entre_origenes(self):
        usuario_laboral = get_user_model().objects.create_user("laboral-distinto")
        usuario_externo = get_user_model().objects.create_user("externo-distinto")
        trabajador = self.trabajador(usuario=usuario_laboral)
        externo = self.externo(usuario=usuario_externo)
        persona = PersonaOperativa(
            trabajador=trabajador,
            personal_externo=externo,
            usuario=usuario_laboral,
            vinculada_por=self.actor,
            vinculacion_multiple_confirmada=True,
            vinculacion_confirmada_por=self.actor,
            fecha_confirmacion_vinculacion=timezone.now(),
        )
        with self.assertRaises(ValidationError):
            persona.full_clean()

    def test_unicidad_impide_duplicar_origen_y_usuario(self):
        usuario = get_user_model().objects.create_user("unico-identidad")
        trabajador = self.trabajador(usuario=usuario)
        PersonaOperativa.objects.create(trabajador=trabajador, usuario=usuario)
        with self.assertRaises(ValidationError):
            PersonaOperativa.objects.create(trabajador=trabajador, usuario=usuario)

    def test_vigencia_laboral_y_externa_se_evalua_sin_modificar_origen(self):
        trabajador = self.trabajador(
            activo=False,
            estado_laboral=Trabajador.EstadoLaboral.BAJA,
            fecha_baja=timezone.localdate(),
        )
        externo = self.externo(
            estado=PersonalExterno.Estado.FINALIZADO,
            fecha_termino=timezone.localdate() - timedelta(days=1),
        )
        persona_laboral = PersonaOperativa.objects.create(trabajador=trabajador)
        persona_externa = PersonaOperativa.objects.create(personal_externo=externo)
        self.assertFalse(estado_vigencia_operativa(persona_laboral).vigente)
        self.assertFalse(estado_vigencia_operativa(persona_externa).vigente)

    def test_roles_principal_y_adicional_se_conservan_sin_conceder_otros(self):
        usuario = get_user_model().objects.create_user("roles-identidad")
        trabajador = self.trabajador(usuario=usuario)
        principal = RolSistema.objects.create(
            clave="ROL_IDENTIDAD_PRINCIPAL",
            nombre="Rol identidad principal",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        adicional = RolSistema.objects.create(
            clave="ROL_IDENTIDAD_ADICIONAL",
            nombre="Rol identidad adicional",
            area=RolSistema.AreaSistema.TECNICOS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        perfil = PerfilUsuarioSistema.objects.create(
            usuario=usuario, trabajador=trabajador, rol=principal
        )
        perfil.roles_adicionales.add(adicional)
        persona = PersonaOperativa.objects.create(
            trabajador=trabajador, usuario=usuario
        )
        self.assertEqual(
            {rol.pk for rol in roles_efectivos_persona(persona)},
            {principal.pk, adicional.pk},
        )

    def test_externo_con_rol_tecnico_adicional_es_elegible(self):
        usuario = get_user_model().objects.create_user("externo-tecnico-identidad")
        externo = self.externo(usuario=usuario)
        principal = RolSistema.objects.create(
            clave="INSTITUCIONAL_VENTAS_AUXILIAR_AREA",
            nombre="Ventas auxiliar identidad",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        tecnico = RolSistema.objects.create(
            clave=RolSistema.clave_institucional(
                RolSistema.AreaSistema.SOPORTE_TECNICO,
                RolSistema.Jerarquia.AUXILIAR_AREA,
            ),
            nombre="Soporte técnico auxiliar identidad",
            area=RolSistema.AreaSistema.SOPORTE_TECNICO,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        perfil = PerfilUsuarioSistema.objects.create(usuario=usuario, rol=principal)
        perfil.roles_adicionales.add(tecnico)
        persona = PersonaOperativa.objects.create(
            personal_externo=externo, usuario=usuario
        )
        self.assertTrue(persona_puede_ser_responsable_tecnico(persona))

    def test_representacion_publica_no_copia_datos_a_la_identidad(self):
        trabajador = self.trabajador()
        persona = PersonaOperativa.objects.create(trabajador=trabajador)
        representacion = representacion_publica_persona(persona)
        self.assertEqual(representacion.nombre, trabajador.nombre_completo)
        self.assertEqual(representacion.tipo, "TRABAJADOR")
        self.assertFalse(hasattr(persona, "nombre"))

    def test_externo_puede_ser_titular_de_resguardo_individual_y_colectivo(self):
        externo = self.externo()
        persona = PersonaOperativa.objects.create(personal_externo=externo)
        individual = ResguardoTrabajador.objects.create(
            persona_operativa=persona,
            responsable_entrega="Responsable de prueba",
            fecha_entrega=timezone.localdate(),
        )
        self.assertIsNone(individual.trabajador_id)
        self.assertEqual(individual.persona_resguardada, persona)
        colectivo = ResguardoColectivo.objects.create(
            empresa=self.empresa,
            tipo_grupo=ResguardoColectivo.TipoGrupo.PERSONAL_EXTERNO,
            nombre_grupo="Residentes",
            modalidad_uso=ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL,
            responsable_entrega="Responsable de prueba",
            fecha_entrega=timezone.localdate(),
        )
        participante = ParticipanteResguardoColectivo.objects.create(
            resguardo=colectivo, persona_operativa=persona
        )
        self.assertEqual(participante.nombre_snapshot, externo.nombre_completo)
        self.assertEqual(participante.persona_operativa, persona)

    def test_plan_y_comando_son_solo_lectura_y_no_exponen_nombres(self):
        self.trabajador()
        self.externo()
        casos = construir_plan_vinculacion_operativa()
        self.assertEqual(len(casos), 2)
        self.assertTrue(all(caso.estado == "VINCULABLE" for caso in casos))
        salida = StringIO()
        call_command(
            "diagnosticar_personas_operativas", "--mostrar-casos", stdout=salida
        )
        self.assertEqual(PersonaOperativa.objects.count(), 0)
        texto = salida.getvalue()
        self.assertIn("solo lectura", texto)
        self.assertNotIn("Persona Laboral", texto)
        self.assertNotIn("Persona Externa", texto)

    def test_usuario_con_dos_identidades_se_reporta_ambiguo(self):
        usuario = get_user_model().objects.create_user("usuario-ambiguo")
        trabajador = self.trabajador(usuario=usuario)
        externo = self.externo()
        persona_trabajador = PersonaOperativa.objects.create(
            trabajador=trabajador, usuario=usuario
        )
        persona_externo = PersonaOperativa.objects.create(personal_externo=externo)
        externo.usuario = usuario
        # Simula un legado inconsistente sin invocar las validaciones de escritura.
        PersonalExterno.objects.filter(pk=externo.pk).update(usuario=usuario)
        with self.assertRaises(IdentidadOperativaAmbigua):
            resolver_desde_usuario(usuario)
        self.assertNotEqual(persona_trabajador.pk, persona_externo.pk)

    def test_backfill_crea_identidades_simples_y_conserva_usuarios(self):
        usuario = get_user_model().objects.create_user("backfill-externo")
        trabajador = self.trabajador()
        externo = self.externo(usuario=usuario)

        resultado = ejecutar_backfill_personas_operativas(actor=self.actor)

        self.assertEqual(resultado.creados, 2)
        identidad_trabajador = trabajador.identidad_operativa
        identidad_externo = externo.identidad_operativa
        self.assertIsNone(identidad_trabajador.usuario_id)
        self.assertEqual(identidad_externo.usuario_id, usuario.pk)
        self.assertEqual(identidad_trabajador.vinculada_por, self.actor)
        self.assertEqual(
            identidad_externo.metadatos_vinculacion["origen"],
            "BACKFILL_CONTROLADO",
        )

    def test_backfill_repetido_es_idempotente_y_conserva_uuid(self):
        trabajador = self.trabajador()
        primero = ejecutar_backfill_personas_operativas(actor=self.actor)
        clave = trabajador.identidad_operativa.clave

        segundo = ejecutar_backfill_personas_operativas(actor=self.actor)

        self.assertEqual(primero.creados, 1)
        self.assertEqual(segundo.creados, 0)
        self.assertEqual(segundo.existentes, 1)
        self.assertEqual(PersonaOperativa.objects.get().clave, clave)

    def test_backfill_respeta_identidad_multiple_previamente_confirmada(self):
        usuario = get_user_model().objects.create_user("backfill-confirmado")
        trabajador = self.trabajador(usuario=usuario)
        externo = self.externo()
        persona = crear_identidad_multiple_confirmada(
            trabajador=trabajador,
            personal_externo=externo,
            usuario=usuario,
            confirmada_por=self.actor,
            motivo="Correspondencia confirmada antes del backfill.",
        )

        resultado = ejecutar_backfill_personas_operativas(actor=self.actor)

        self.assertEqual(resultado.creados, 0)
        self.assertEqual(resultado.existentes, 2)
        self.assertEqual(PersonaOperativa.objects.get(), persona)

    def test_backfill_bloquea_lote_completo_si_usuario_esta_compartido(self):
        usuario = get_user_model().objects.create_user("backfill-compartido")
        self.trabajador(usuario=usuario)
        externo = self.externo()
        PersonalExterno.objects.filter(pk=externo.pk).update(usuario=usuario)

        casos = construir_plan_vinculacion_operativa()
        self.assertEqual(
            {caso.estado for caso in casos}, {"REVISION_MANUAL"}
        )
        with self.assertRaises(BackfillPersonasOperativasBloqueado):
            validar_plan_backfill_personas_operativas(casos)
        with self.assertRaises(BackfillPersonasOperativasBloqueado):
            ejecutar_backfill_personas_operativas(actor=self.actor)
        self.assertEqual(PersonaOperativa.objects.count(), 0)

    def test_backfill_bloquea_usuario_ocupado_por_otra_identidad(self):
        usuario = get_user_model().objects.create_user("backfill-ocupado")
        trabajador = self.trabajador(usuario=usuario)
        externo = self.externo()
        PersonaOperativa.objects.create(personal_externo=externo, usuario=None)
        # Simula un vínculo heredado posterior e inconsistente.
        PersonaOperativa.objects.filter(personal_externo=externo).update(
            usuario=usuario
        )

        casos = construir_plan_vinculacion_operativa()
        caso = next(
            item for item in casos
            if item.origen_tipo == "TRABAJADOR" and item.origen_id == trabajador.pk
        )
        self.assertEqual(caso.estado, "CONFLICTO")
        with self.assertRaises(BackfillPersonasOperativasBloqueado):
            ejecutar_backfill_personas_operativas(actor=self.actor)
        self.assertFalse(
            PersonaOperativa.objects.filter(trabajador=trabajador).exists()
        )

    def test_backfill_revierte_todo_si_falla_una_creacion(self):
        self.trabajador()
        self.externo()
        guardado_original = PersonaOperativa.save
        llamadas = 0

        def guardar_con_fallo(instancia, *args, **kwargs):
            nonlocal llamadas
            llamadas += 1
            if llamadas == 2:
                raise ValidationError("Fallo controlado de prueba.")
            return guardado_original(instancia, *args, **kwargs)

        with patch.object(PersonaOperativa, "save", guardar_con_fallo):
            with self.assertRaises(ValidationError):
                ejecutar_backfill_personas_operativas(actor=self.actor)
        self.assertEqual(PersonaOperativa.objects.count(), 0)

    def test_validacion_posterior_reporta_origenes_pendientes(self):
        self.trabajador()
        self.externo()
        estado = validar_integridad_personas_operativas()
        self.assertEqual(estado["identidades"], 0)
        self.assertEqual(estado["trabajadores_sin_identidad"], 1)
        self.assertEqual(estado["externos_sin_identidad"], 1)
        self.assertEqual(estado["errores"], ())

    @patch.object(settings, "SETTINGS_MODULE", "config.settings_test")
    def test_comando_validar_y_dry_run_no_escriben(self):
        self.trabajador()
        salida_validar = StringIO()
        call_command(
            "backfill_personas_operativas_docker", "--validar",
            stdout=salida_validar,
        )
        salida_dry_run = StringIO()
        call_command(
            "backfill_personas_operativas_docker", "--dry-run",
            stdout=salida_dry_run,
        )
        self.assertEqual(PersonaOperativa.objects.count(), 0)
        self.assertIn("Validación terminada sin escrituras", salida_validar.getvalue())
        self.assertIn("VINCULABLE TRABAJADOR#", salida_dry_run.getvalue())

    def test_comando_prohibe_aplicar_con_settings_test(self):
        with patch.object(
            settings, "SETTINGS_MODULE", "config.settings_test"
        ), self.assertRaisesMessage(
            CommandError, "--aplicar está prohibido con config.settings_test"
        ):
            call_command(
                "backfill_personas_operativas_docker",
                "--aplicar",
                "--actor=actor-identidad",
                "--confirmar=BACKFILL_PERSONAS_OPERATIVAS_SIPRES_DOCKER",
            )

    def test_comando_rechaza_expresamente_bases_protegidas(self):
        comando = BackfillCommand()
        for nombre in ("db_sipres", "sipres_piloto", "sipres_gds_limpio"):
            with self.subTest(nombre=nombre), patch.dict(
                settings.DATABASES, {"default": {"NAME": nombre}}, clear=True
            ):
                with self.assertRaisesMessage(CommandError, "está protegida"):
                    comando._validar_entorno(aplicar=False)
