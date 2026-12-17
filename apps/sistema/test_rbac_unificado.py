from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Permission
from django.test import TestCase

from apps.recursos_humanos.models import Area
from apps.sistema.models import (
    ModuloSistema,
    PerfilUsuarioSistema,
    PermisoRolModulo,
    PermisoUsuarioModulo,
    RolSistema,
)
from apps.sistema.services.rbac_autorizacion import (
    EstadoAlcance,
    EstadoDecision,
    TipoFuentePermiso,
    evaluar_autorizacion,
)
from apps.sistema.services.rbac_catalogo import (
    EstadoFuncionalAccion,
    obtener_accion_canonica,
)
from apps.sistema.services.rbac_sombra import (
    EstadoComparacion,
    NivelAutorizacion,
    PreparacionMigracion,
    construir_matriz_cobertura,
    comparar_autorizacion,
)


class NucleoRBACUnificadoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.finanzas = ModuloSistema.objects.create(
            clave="FINANZAS", nombre="Finanzas", activo=True,
        )
        cls.ventas = ModuloSistema.objects.create(
            clave="VENTAS", nombre="Ventas", activo=True,
        )
        cls.almacen = ModuloSistema.objects.create(
            clave="ALMACEN", nombre="Almacén", activo=True,
        )
        cls.sistema = ModuloSistema.objects.create(
            clave="SISTEMA", nombre="Sistema", activo=True,
        )
        cls.direccion = ModuloSistema.objects.create(
            clave="DIRECCION", nombre="Dirección", activo=True,
        )
        cls.proyectos_inactivo = ModuloSistema.objects.create(
            clave="PROYECTOS", nombre="Proyectos", activo=False,
        )

        cls.rol_operativo = RolSistema.objects.create(
            clave="INSTITUCIONAL_VENTAS_OPERATIVO_AREA",
            nombre="Ventas operativo",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.rol_jefatura = RolSistema.objects.create(
            clave="INSTITUCIONAL_VENTAS_JEFE_AREA",
            nombre="Ventas jefatura",
            area=RolSistema.AreaSistema.VENTAS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
        )
        cls.rol_representante = RolSistema.objects.create(
            clave="DIRECCION_REPRESENTANTE_LEGAL",
            nombre="Representante Legal",
            area=RolSistema.AreaSistema.DIRECCION,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        cls.rol_tecnico = RolSistema.objects.create(
            clave="INSTITUCIONAL_SOPORTE_TECNICO_AUXILIAR_AREA",
            nombre="Administrador técnico",
            area=RolSistema.AreaSistema.SOPORTE_TECNICO,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        cls.rol_inactivo = RolSistema.objects.create(
            clave="INSTITUCIONAL_PROYECTOS_JEFE_AREA",
            nombre="Rol inactivo",
            area=RolSistema.AreaSistema.PROYECTOS,
            jerarquia=RolSistema.Jerarquia.JEFE_AREA,
            activo=False,
        )

        cls.operador = User.objects.create_user("rbac-operador")
        cls.jefatura = User.objects.create_user("rbac-jefatura")
        cls.representante = User.objects.create_user("rbac-representante")
        cls.admin_tecnico = User.objects.create_user("rbac-admin-tecnico")
        cls.sin_perfil = User.objects.create_user("rbac-sin-perfil")
        cls.inactivo = User.objects.create_user("rbac-inactivo", is_active=False)
        cls.perfil_inactivo_user = User.objects.create_user("rbac-perfil-inactivo")
        cls.usuario_rol_inactivo = User.objects.create_user("rbac-rol-inactivo")
        cls.superusuario = User.objects.create_superuser(
            "rbac-superusuario", "rbac-super@example.test", "prueba",
        )

        cls.perfil_operador = PerfilUsuarioSistema.objects.create(
            usuario=cls.operador, rol=cls.rol_operativo,
        )
        cls.perfil_jefatura = PerfilUsuarioSistema.objects.create(
            usuario=cls.jefatura, rol=cls.rol_jefatura,
        )
        cls.perfil_representante = PerfilUsuarioSistema.objects.create(
            usuario=cls.representante, rol=cls.rol_representante,
        )
        cls.perfil_admin = PerfilUsuarioSistema.objects.create(
            usuario=cls.admin_tecnico, rol=cls.rol_tecnico,
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.perfil_inactivo_user,
            rol=cls.rol_operativo,
            activo=False,
        )
        PerfilUsuarioSistema.objects.create(
            usuario=cls.usuario_rol_inactivo,
            rol=cls.rol_inactivo,
        )

        PermisoRolModulo.objects.create(
            rol=cls.rol_operativo,
            modulo=cls.ventas,
            puede_ver=True,
            puede_crear=True,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_jefatura,
            modulo=cls.ventas,
            puede_ver=True,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_tecnico,
            modulo=cls.sistema,
            puede_ver=True,
            puede_autorizar=True,
        )
        PermisoRolModulo.objects.create(
            rol=cls.rol_inactivo,
            modulo=cls.ventas,
            puede_ver=True,
        )

    def permiso_individual(self, perfil, modulo, **acciones):
        permiso, _ = PermisoUsuarioModulo.objects.update_or_create(
            perfil=perfil,
            modulo=modulo,
            defaults=acciones,
        )
        return permiso

    def habilitar_finanzas(self, perfil, **acciones):
        return self.permiso_individual(
            perfil,
            self.finanzas,
            puede_ver=True,
            **acciones,
        )

    def test_catalogo_mapea_acciones_generales_y_especificas(self):
        general = obtener_accion_canonica("ventas.modulo.crear")
        especifica = obtener_accion_canonica("FINANZAS.PREFACTURA.CREAR")
        preparada = obtener_accion_canonica("FINANZAS.PREFACTURA.REASIGNAR")
        self.assertEqual(general.campo_heredado, "puede_crear")
        self.assertEqual(especifica.campo_heredado, "puede_crear_prefactura")
        self.assertEqual(preparada.estado_funcional, EstadoFuncionalAccion.PREPARADA)

    def test_usuario_anonimo_sin_perfil_e_inactivo_son_denegados(self):
        self.assertEqual(
            evaluar_autorizacion(usuario=AnonymousUser(), accion="VENTAS.MODULO.VER").motivo,
            "USUARIO_NO_AUTENTICADO",
        )
        self.assertEqual(
            evaluar_autorizacion(usuario=self.sin_perfil, accion="VENTAS.MODULO.VER").motivo,
            "PERFIL_INSTITUCIONAL_AUSENTE",
        )
        self.assertEqual(
            evaluar_autorizacion(usuario=self.inactivo, accion="VENTAS.MODULO.VER").motivo,
            "USUARIO_INACTIVO",
        )

    def test_perfil_y_rol_inactivos_no_conceden(self):
        self.assertEqual(
            evaluar_autorizacion(
                usuario=self.perfil_inactivo_user, accion="VENTAS.MODULO.VER"
            ).motivo,
            "PERFIL_INACTIVO",
        )
        decision_rol = evaluar_autorizacion(
            usuario=self.usuario_rol_inactivo, accion="VENTAS.MODULO.VER"
        )
        self.assertFalse(decision_rol.permitido)
        self.assertEqual(decision_rol.motivo, "SIN_CONCESION")

    def test_rol_unico_concede_permiso_general(self):
        decision = evaluar_autorizacion(
            usuario=self.operador, accion="VENTAS.MODULO.CREAR"
        )
        self.assertTrue(decision.permitido)
        self.assertEqual(decision.fuentes[0].tipo, TipoFuentePermiso.ROL)

    def test_roles_adicionales_se_suman_y_roles_inactivos_se_ignoran(self):
        rol_almacen = RolSistema.objects.create(
            clave="INSTITUCIONAL_ALMACENISTA_OPERATIVO_AREA",
            nombre="Almacén operativo",
            area=RolSistema.AreaSistema.ALMACENISTA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        PermisoRolModulo.objects.create(
            rol=rol_almacen,
            modulo=self.almacen,
            puede_entregar_material=True,
        )
        self.perfil_operador.roles_adicionales.add(rol_almacen, self.rol_inactivo)
        decision = evaluar_autorizacion(
            usuario=self.operador, accion="ALMACEN.MATERIAL.ENTREGAR"
        )
        self.assertTrue(decision.permitido)
        self.assertIn(rol_almacen.clave, decision.roles_efectivos)
        self.assertNotIn(self.rol_inactivo.clave, decision.roles_efectivos)

    def test_modulo_inactivo_deniega_incluso_en_modo_superusuario_nuevo(self):
        decision = evaluar_autorizacion(
            usuario=self.superusuario, accion="PROYECTOS.MODULO.VER"
        )
        self.assertFalse(decision.permitido)
        self.assertEqual(decision.motivo, "MODULO_INACTIVO")

    def test_accion_inexistente_se_deniega_por_defecto(self):
        decision = evaluar_autorizacion(
            usuario=self.operador, accion="VENTAS.COTIZACION.INVENTAR"
        )
        self.assertFalse(decision.permitido)
        self.assertEqual(decision.motivo, "ACCION_NO_REGISTRADA")

    def test_concesion_individual_positiva_y_casilla_desmarcada(self):
        self.permiso_individual(
            self.perfil_operador,
            self.almacen,
            puede_entregar_material=True,
            puede_ajustar_inventario=False,
        )
        self.assertTrue(evaluar_autorizacion(
            usuario=self.operador, accion="ALMACEN.MATERIAL.ENTREGAR"
        ).permitido)
        self.assertFalse(evaluar_autorizacion(
            usuario=self.operador, accion="ALMACEN.INVENTARIO.AJUSTAR"
        ).permitido)

    def test_permiso_individual_redundante_conserva_ambas_fuentes(self):
        self.permiso_individual(
            self.perfil_operador, self.ventas, puede_ver=True,
        )
        decision = evaluar_autorizacion(
            usuario=self.operador, accion="VENTAS.MODULO.VER"
        )
        self.assertTrue(decision.permitido)
        self.assertTrue(decision.tiene_concesion_redundante)
        self.assertEqual(
            {fuente.tipo for fuente in decision.fuentes},
            {TipoFuentePermiso.ROL, TipoFuentePermiso.INDIVIDUAL},
        )
        individual = next(
            fuente
            for fuente in decision.fuentes
            if fuente.tipo is TipoFuentePermiso.INDIVIDUAL
        )
        self.assertFalse(individual.excepcion.historicos_disponibles)
        self.assertIsNone(individual.excepcion.motivo)

    def test_superusuario_tecnico_no_se_convierte_en_representante_legal(self):
        decision_general = evaluar_autorizacion(
            usuario=self.superusuario, accion="FINANZAS.MODULO.VER"
        )
        decision_fiscal = evaluar_autorizacion(
            usuario=self.superusuario, accion="FINANZAS.EMISOR.ADMINISTRAR"
        )
        self.assertTrue(decision_general.permitido)
        self.assertFalse(decision_fiscal.permitido)
        self.assertEqual(decision_fiscal.motivo, "REQUIERE_REPRESENTANTE_LEGAL")

    def test_administrador_tecnico_con_granular_no_supera_restriccion_fiscal(self):
        self.habilitar_finanzas(
            self.perfil_admin, puede_administrar_emisores=True,
        )
        decision = evaluar_autorizacion(
            usuario=self.admin_tecnico, accion="FINANZAS.EMISOR.ADMINISTRAR"
        )
        self.assertTrue(evaluar_autorizacion(
            usuario=self.admin_tecnico, accion="SISTEMA.MODULO.AUTORIZAR"
        ).permitido)
        self.assertFalse(decision.permitido)
        self.assertEqual(decision.alcance, EstadoAlcance.DENEGADO)

    def test_jefatura_ventas_conserva_gestion_de_site_surveys(self):
        decision = evaluar_autorizacion(
            usuario=self.jefatura,
            accion="VENTAS.SITE_SURVEY.GESTIONAR",
        )
        comparacion = comparar_autorizacion(
            usuario=self.jefatura,
            accion="VENTAS.SITE_SURVEY.GESTIONAR",
        )
        self.assertTrue(decision.permitido)
        self.assertEqual(
            decision.fuentes[0].tipo,
            TipoFuentePermiso.POLITICA_INSTITUCIONAL,
        )
        self.assertEqual(comparacion.estado, EstadoComparacion.EQUIVALENTE)
        self.assertEqual(
            comparacion.heredada.niveles_cubiertos,
            (NivelAutorizacion.POLITICA_INSTITUCIONAL,),
        )
        self.assertEqual(
            comparacion.niveles_nuevos,
            (NivelAutorizacion.POLITICA_INSTITUCIONAL,),
        )

    def test_permiso_django_site_survey_es_equivalente_con_ventas_ver(self):
        permiso = Permission.objects.get(
            content_type__app_label="ventas",
            content_type__model="sitesurveyentrada",
            codename="gestionar_site_surveys",
        )
        self.operador.user_permissions.add(permiso)

        comparacion = comparar_autorizacion(
            usuario=self.operador,
            accion="VENTAS.SITE_SURVEY.GESTIONAR",
        )

        self.assertEqual(comparacion.estado, EstadoComparacion.EQUIVALENTE)
        self.assertTrue(comparacion.heredada.permitido)
        self.assertTrue(comparacion.nueva.permitido)
        self.assertTrue(comparacion.permiso_base_equivalente)
        self.assertEqual(
            comparacion.heredada.niveles_cubiertos,
            (NivelAutorizacion.PERMISO_BASE,),
        )
        self.assertEqual(
            comparacion.niveles_nuevos,
            (NivelAutorizacion.PERMISO_BASE,),
        )

    def test_ventas_ver_sin_permiso_site_survey_equivale_a_denegacion(self):
        permisos_individuales = PermisoUsuarioModulo.objects.count()
        permisos_django = self.operador.user_permissions.count()

        comparacion = comparar_autorizacion(
            usuario=self.operador,
            accion="VENTAS.SITE_SURVEY.GESTIONAR",
        )

        self.assertEqual(comparacion.estado, EstadoComparacion.EQUIVALENTE)
        self.assertFalse(comparacion.heredada.permitido)
        self.assertFalse(comparacion.nueva.permitido)
        self.assertTrue(comparacion.permiso_base_equivalente)
        self.assertEqual(
            set(comparacion.niveles_nuevos),
            {
                NivelAutorizacion.PERMISO_BASE,
                NivelAutorizacion.POLITICA_INSTITUCIONAL,
            },
        )
        self.assertEqual(PermisoUsuarioModulo.objects.count(), permisos_individuales)
        self.assertEqual(self.operador.user_permissions.count(), permisos_django)

    def test_permiso_django_site_survey_sin_ventas_ver_no_habilita(self):
        permiso = Permission.objects.get(
            content_type__app_label="ventas",
            content_type__model="sitesurveyentrada",
            codename="gestionar_site_surveys",
        )
        self.admin_tecnico.user_permissions.add(permiso)

        comparacion = comparar_autorizacion(
            usuario=self.admin_tecnico,
            accion="VENTAS.SITE_SURVEY.GESTIONAR",
        )

        self.assertEqual(comparacion.estado, EstadoComparacion.EQUIVALENTE)
        self.assertFalse(comparacion.heredada.permitido)
        self.assertFalse(comparacion.nueva.permitido)

    def test_bypass_tecnico_site_survey_permanece_no_comparable(self):
        comparacion = comparar_autorizacion(
            usuario=self.superusuario,
            accion="VENTAS.SITE_SURVEY.GESTIONAR",
        )

        self.assertEqual(comparacion.estado, EstadoComparacion.NO_COMPARABLE)
        self.assertTrue(comparacion.heredada.permitido)
        self.assertTrue(comparacion.nueva.permitido)
        self.assertNotEqual(
            set(comparacion.heredada.niveles_cubiertos),
            set(comparacion.niveles_nuevos),
        )

    def test_representante_legal_con_granular_administra_emisores(self):
        self.habilitar_finanzas(
            self.perfil_representante, puede_administrar_emisores=True,
        )
        decision = evaluar_autorizacion(
            usuario=self.representante, accion="FINANZAS.EMISOR.ADMINISTRAR"
        )
        self.assertTrue(decision.permitido)
        self.assertEqual(decision.alcance, EstadoAlcance.VALIDADO)

    def test_accion_especializada_no_se_deduce_de_crear_generico(self):
        PermisoRolModulo.objects.create(
            rol=self.rol_operativo,
            modulo=self.finanzas,
            puede_ver=True,
            puede_crear=True,
        )
        decision = evaluar_autorizacion(
            usuario=self.operador, accion="FINANZAS.PREFACTURA.CREAR"
        )
        self.assertFalse(decision.permitido)
        self.assertEqual(decision.motivo, "SIN_CONCESION")

    def test_contaduria_no_se_convierte_en_facturador_por_permiso_individual(self):
        User = get_user_model()
        rol_contaduria = RolSistema.objects.create(
            clave="INSTITUCIONAL_CONTADURIA_OPERATIVO_AREA",
            nombre="Contaduría operativo",
            area=RolSistema.AreaSistema.CONTADURIA,
            jerarquia=RolSistema.Jerarquia.OPERATIVO_AREA,
        )
        usuario = User.objects.create_user("rbac-contaduria")
        perfil = PerfilUsuarioSistema.objects.create(
            usuario=usuario, rol=rol_contaduria,
        )
        self.habilitar_finanzas(perfil, puede_crear_prefactura=True)
        decision = evaluar_autorizacion(
            usuario=usuario, accion="FINANZAS.PREFACTURA.CREAR"
        )
        self.assertFalse(decision.permitido)
        self.assertEqual(decision.motivo, "REQUIERE_FUNCION_VENTAS")

    def test_facturador_ventas_requiere_concesion_especifica(self):
        sin_granular = evaluar_autorizacion(
            usuario=self.operador, accion="FINANZAS.PREFACTURA.CREAR"
        )
        self.habilitar_finanzas(
            self.perfil_operador, puede_crear_prefactura=True,
        )
        autorizado = evaluar_autorizacion(
            usuario=self.operador, accion="FINANZAS.PREFACTURA.CREAR"
        )
        self.assertFalse(sin_granular.permitido)
        self.assertTrue(autorizado.permitido)

    def test_permiso_especifico_exige_acceso_general_finanzas(self):
        self.permiso_individual(
            self.perfil_operador,
            self.finanzas,
            puede_ver=False,
            puede_crear_prefactura=True,
        )
        decision = evaluar_autorizacion(
            usuario=self.operador, accion="FINANZAS.PREFACTURA.CREAR"
        )
        self.assertFalse(decision.permitido)
        self.assertEqual(
            decision.prerrequisitos_faltantes,
            ("FINANZAS.MODULO.VER",),
        )

    def test_consulta_global_exige_granular_y_funcion_institucional(self):
        self.habilitar_finanzas(
            self.perfil_operador, puede_consultar_todas_prefacturas=True,
        )
        self.habilitar_finanzas(
            self.perfil_jefatura, puede_consultar_todas_prefacturas=True,
        )
        ordinario = evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.CONSULTAR_GLOBAL",
        )
        jefatura = evaluar_autorizacion(
            usuario=self.jefatura,
            accion="FINANZAS.PREFACTURA.CONSULTAR_GLOBAL",
        )
        self.assertFalse(ordinario.permitido)
        self.assertTrue(jefatura.permitido)

    def test_edicion_requiere_responsable_actual_y_estado_borrador(self):
        self.habilitar_finanzas(
            self.perfil_operador, puede_editar_prefactura=True,
        )
        propia = SimpleNamespace(responsable_id=self.operador.pk, estado="BORRADOR")
        ajena = SimpleNamespace(responsable_id=self.jefatura.pk, estado="BORRADOR")
        cerrada = SimpleNamespace(responsable_id=self.operador.pk, estado="ACEPTADA")
        self.assertTrue(evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.EDITAR",
            objeto=propia,
        ).permitido)
        self.assertEqual(evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.EDITAR",
            objeto=ajena,
        ).motivo, "USUARIO_NO_ES_RESPONSABLE_ACTUAL")
        self.assertEqual(evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.EDITAR",
            objeto=cerrada,
        ).motivo, "PREFACTURA_NO_ESTA_EN_BORRADOR")

    def test_accion_sobre_objeto_sin_objeto_queda_pendiente(self):
        self.habilitar_finanzas(
            self.perfil_operador, puede_editar_prefactura=True,
        )
        decision = evaluar_autorizacion(
            usuario=self.operador, accion="FINANZAS.PREFACTURA.EDITAR"
        )
        self.assertEqual(decision.estado, EstadoDecision.REQUIERE_CONTEXTO)
        self.assertFalse(decision.completa)
        self.assertEqual(decision.alcance, EstadoAlcance.PENDIENTE)

    def test_reasignacion_exige_area_y_jefatura_competente(self):
        self.habilitar_finanzas(
            self.perfil_jefatura, puede_reasignar_prefactura=True,
        )
        pendiente = evaluar_autorizacion(
            usuario=self.jefatura, accion="FINANZAS.PREFACTURA.REASIGNAR"
        )
        ventas = evaluar_autorizacion(
            usuario=self.jefatura,
            accion="FINANZAS.PREFACTURA.REASIGNAR",
            contexto={"area": "VENTAS"},
        )
        compras = evaluar_autorizacion(
            usuario=self.jefatura,
            accion="FINANZAS.PREFACTURA.REASIGNAR",
            contexto={"area": "COMPRAS"},
        )
        self.assertEqual(pendiente.estado, EstadoDecision.REQUIERE_CONTEXTO)
        self.assertTrue(ventas.permitido)
        self.assertFalse(compras.permitido)

    def test_modo_sombra_confirma_equivalencia_compatible(self):
        comparacion = comparar_autorizacion(
            usuario=self.operador, accion="VENTAS.MODULO.VER"
        )
        self.assertEqual(comparacion.estado, EstadoComparacion.EQUIVALENTE)
        self.assertTrue(comparacion.coincide)

    def test_modo_sombra_identifica_discrepancia_explicable(self):
        comparacion = comparar_autorizacion(
            usuario=self.superusuario, accion="PROYECTOS.MODULO.VER"
        )
        self.assertEqual(
            comparacion.estado,
            EstadoComparacion.REGRESION_POTENCIAL,
        )
        self.assertTrue(comparacion.heredada.permitido)
        self.assertFalse(comparacion.nueva.permitido)

    def test_modo_sombra_preserva_pendiente_de_contexto(self):
        self.habilitar_finanzas(
            self.perfil_operador, puede_editar_prefactura=True,
        )
        comparacion = comparar_autorizacion(
            usuario=self.operador, accion="FINANZAS.PREFACTURA.EDITAR"
        )
        self.assertEqual(
            comparacion.estado,
            EstadoComparacion.CONTEXTO_INSUFICIENTE,
        )

    def test_modo_sombra_distingue_cambio_institucional_previsto(self):
        User = get_user_model()
        rol_contaduria = RolSistema.objects.create(
            clave="INSTITUCIONAL_CONTADURIA_AUXILIAR_AREA",
            nombre="Contaduría auxiliar",
            area=RolSistema.AreaSistema.CONTADURIA,
            jerarquia=RolSistema.Jerarquia.AUXILIAR_AREA,
        )
        usuario = User.objects.create_user("rbac-sombra-contaduria")
        perfil = PerfilUsuarioSistema.objects.create(
            usuario=usuario,
            rol=rol_contaduria,
        )
        self.habilitar_finanzas(perfil, puede_crear_prefactura=True)

        comparacion = comparar_autorizacion(
            usuario=usuario,
            accion="FINANZAS.PREFACTURA.CREAR",
        )

        self.assertEqual(
            comparacion.estado,
            EstadoComparacion.CAMBIO_INSTITUCIONAL_PREVISTO,
        )
        self.assertTrue(comparacion.heredada.permitido)
        self.assertFalse(comparacion.nueva.permitido)
        self.assertTrue(comparacion.permiso_base_equivalente)

    def test_resultados_iguales_en_niveles_distintos_no_simulan_equivalencia(self):
        self.habilitar_finanzas(
            self.perfil_operador,
            puede_crear_prefactura=True,
        )

        comparacion = comparar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.CREAR",
        )

        self.assertEqual(comparacion.estado, EstadoComparacion.NO_COMPARABLE)
        self.assertTrue(comparacion.heredada.permitido)
        self.assertTrue(comparacion.nueva.permitido)
        self.assertTrue(comparacion.permiso_base_equivalente)
        self.assertEqual(
            comparacion.heredada.niveles_cubiertos,
            (NivelAutorizacion.PERMISO_BASE,),
        )
        self.assertIn(
            NivelAutorizacion.POLITICA_INSTITUCIONAL,
            comparacion.niveles_nuevos,
        )

    def test_adaptador_pendiente_no_se_declara_equivalente(self):
        self.permiso_individual(
            self.perfil_operador,
            self.almacen,
            puede_preparar_material=True,
        )

        comparacion = comparar_autorizacion(
            usuario=self.operador,
            accion="ALMACEN.MATERIAL.PREPARAR",
        )

        self.assertEqual(
            comparacion.estado,
            EstadoComparacion.ADAPTADOR_PENDIENTE,
        )
        self.assertTrue(comparacion.permiso_base_equivalente)

    def test_accion_desconocida_no_es_comparable(self):
        comparacion = comparar_autorizacion(
            usuario=self.operador,
            accion="VENTAS.COTIZACION.INVENTAR",
        )
        self.assertEqual(comparacion.estado, EstadoComparacion.NO_COMPARABLE)
        self.assertEqual(comparacion.heredada.motivo, "ACCION_NO_MAPEADA")

    def test_area_del_perfil_no_sustituye_area_del_rol(self):
        area_compras = Area.objects.create(
            nombre="Compras sintética RBAC",
            area_sistema=RolSistema.AreaSistema.COMPRAS,
        )
        self.perfil_operador.area = area_compras
        self.perfil_operador.save(update_fields=("area",))
        self.habilitar_finanzas(
            self.perfil_operador,
            puede_crear_prefactura=True,
        )

        decision = evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.CREAR",
        )

        self.assertTrue(decision.permitido)
        self.assertIn(self.rol_operativo.clave, decision.roles_efectivos)

    def test_superusuario_con_representacion_legal_cumple_politica_fiscal(self):
        User = get_user_model()
        usuario = User.objects.create_superuser(
            "rbac-super-representante",
            "rbac-super-representante@example.test",
            "prueba",
        )
        PerfilUsuarioSistema.objects.create(
            usuario=usuario,
            rol=self.rol_representante,
        )

        comparacion = comparar_autorizacion(
            usuario=usuario,
            accion="FINANZAS.EMISOR.ADMINISTRAR",
        )

        self.assertEqual(comparacion.estado, EstadoComparacion.EQUIVALENTE)
        self.assertTrue(comparacion.heredada.permitido)
        self.assertTrue(comparacion.nueva.permitido)

    def test_superusuario_sin_perfil_explica_bypass_y_limite_institucional(self):
        acceso = comparar_autorizacion(
            usuario=self.superusuario,
            accion="FINANZAS.MODULO.VER",
        )
        emisor = comparar_autorizacion(
            usuario=self.superusuario,
            accion="FINANZAS.EMISOR.ADMINISTRAR",
        )

        self.assertEqual(acceso.estado, EstadoComparacion.EQUIVALENTE)
        self.assertTrue(acceso.heredada.permitido)
        self.assertTrue(acceso.nueva.permitido)
        # El servicio fiscal vigente concede acceso tecnico al superusuario
        # activo; el nucleo institucional no le atribuye representacion legal.
        # La diferencia debe seguir visible hasta una decision de migracion.
        self.assertEqual(emisor.estado, EstadoComparacion.CAMBIO_INSTITUCIONAL_PREVISTO)
        self.assertTrue(emisor.heredada.permitido)
        self.assertFalse(emisor.nueva.permitido)
        self.assertEqual(emisor.motivo, "RESTRICCION_INSTITUCIONAL_APROBADA_NO_ACTIVA")

        configuracion = comparar_autorizacion(
            usuario=self.superusuario,
            accion="FINANZAS.CONFIGURACION_FISCAL.ADMINISTRAR",
        )
        self.assertEqual(configuracion.estado, EstadoComparacion.CAMBIO_INSTITUCIONAL_PREVISTO)
        self.assertTrue(configuracion.heredada.permitido)
        self.assertFalse(configuracion.nueva.permitido)
        self.assertEqual(configuracion.motivo, "RESTRICCION_INSTITUCIONAL_APROBADA_NO_ACTIVA")

    def test_modo_sombra_cubre_operaciones_finanzas_por_nivel(self):
        self.habilitar_finanzas(
            self.perfil_representante,
            puede_administrar_emisores=True,
            puede_administrar_configuracion_fiscal=True,
        )
        self.habilitar_finanzas(
            self.perfil_jefatura,
            puede_consultar_todas_prefacturas=True,
            puede_reasignar_prefactura=True,
        )
        self.habilitar_finanzas(
            self.perfil_operador,
            puede_editar_prefactura=True,
            puede_confirmar_envio_prefactura=True,
            puede_registrar_aceptacion_prefactura=True,
        )
        propia = SimpleNamespace(
            responsable_id=self.operador.pk,
            estado="BORRADOR",
        )

        equivalentes = (
            comparar_autorizacion(
                usuario=self.representante,
                accion="FINANZAS.EMISOR.ADMINISTRAR",
            ),
            comparar_autorizacion(
                usuario=self.representante,
                accion="FINANZAS.CONFIGURACION_FISCAL.ADMINISTRAR",
            ),
            comparar_autorizacion(
                usuario=self.jefatura,
                accion="FINANZAS.PREFACTURA.CONSULTAR_GLOBAL",
            ),
            comparar_autorizacion(
                usuario=self.jefatura,
                accion="FINANZAS.PREFACTURA.REASIGNAR",
                contexto={"area": "VENTAS"},
            ),
        )
        niveles_distintos = (
            comparar_autorizacion(
                usuario=self.operador,
                accion="FINANZAS.PREFACTURA.EDITAR",
                objeto=propia,
            ),
            comparar_autorizacion(
                usuario=self.operador,
                accion="FINANZAS.PREFACTURA.CONFIRMAR_ENVIO",
            ),
            comparar_autorizacion(
                usuario=self.operador,
                accion="FINANZAS.PREFACTURA.REGISTRAR_ACEPTACION",
            ),
        )

        self.assertTrue(all(
            item.estado is EstadoComparacion.EQUIVALENTE
            for item in equivalentes
        ))
        self.assertTrue(all(
            item.estado is EstadoComparacion.NO_COMPARABLE
            and item.permiso_base_equivalente
            for item in niveles_distintos
        ))

    def test_consulta_global_no_concede_edicion_global(self):
        self.habilitar_finanzas(
            self.perfil_jefatura,
            puede_consultar_todas_prefacturas=True,
            puede_editar_prefactura=False,
        )
        ajena = SimpleNamespace(
            responsable_id=self.operador.pk,
            estado="BORRADOR",
        )

        consulta = evaluar_autorizacion(
            usuario=self.jefatura,
            accion="FINANZAS.PREFACTURA.CONSULTAR_GLOBAL",
        )
        edicion = evaluar_autorizacion(
            usuario=self.jefatura,
            accion="FINANZAS.PREFACTURA.EDITAR",
            objeto=ajena,
        )

        self.assertTrue(consulta.permitido)
        self.assertFalse(edicion.permitido)
        self.assertEqual(edicion.motivo, "SIN_CONCESION")

    def test_alcance_distingue_responsable_actual_anterior_y_estado(self):
        self.habilitar_finanzas(
            self.perfil_operador,
            puede_editar_prefactura=True,
        )
        actual = SimpleNamespace(
            responsable_id=self.operador.pk,
            responsable_anterior_id=self.jefatura.pk,
            estado="BORRADOR",
        )
        anterior = SimpleNamespace(
            responsable_id=self.jefatura.pk,
            responsable_anterior_id=self.operador.pk,
            estado="BORRADOR",
        )
        cerrada = SimpleNamespace(
            responsable_id=self.operador.pk,
            responsable_anterior_id=self.jefatura.pk,
            estado="ACEPTADA",
        )

        self.assertTrue(evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.EDITAR",
            objeto=actual,
        ).permitido)
        self.assertEqual(evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.EDITAR",
            objeto=anterior,
        ).motivo, "USUARIO_NO_ES_RESPONSABLE_ACTUAL")
        self.assertEqual(evaluar_autorizacion(
            usuario=self.operador,
            accion="FINANZAS.PREFACTURA.EDITAR",
            objeto=cerrada,
        ).motivo, "PREFACTURA_NO_ESTA_EN_BORRADOR")

    def test_matriz_cobertura_separa_pilotos_y_acciones_no_preparadas(self):
        matriz = {
            fila.accion: fila
            for fila in construir_matriz_cobertura(
                ("REGLAMENTO", "ALMACEN", "COMPRAS")
            )
        }

        self.assertEqual(
            matriz["REGLAMENTO.MODULO.VER"].preparacion,
            PreparacionMigracion.CANDIDATA_PILOTO,
        )
        self.assertEqual(
            matriz["ALMACEN.MATERIAL.PREPARAR"].preparacion,
            PreparacionMigracion.NO_PREPARADA,
        )
        self.assertTrue(
            matriz["ALMACEN.MATERIAL.PREPARAR"].adaptaciones_pendientes
        )
        self.assertIn("VENTAS.FOLIO.ADMINISTRAR", matriz)
        self.assertIn("DIRECCION.PAGO.REGISTRAR", matriz)
        self.assertIn("VENTAS.SITE_SURVEY.GESTIONAR", matriz)

    def test_folios_y_registro_pago_conservan_equivalencia_base(self):
        permiso_ventas = PermisoRolModulo.objects.get(
            rol=self.rol_jefatura,
            modulo=self.ventas,
        )
        permiso_ventas.puede_administrar_folios = True
        permiso_ventas.save(update_fields=("puede_administrar_folios",))
        PermisoRolModulo.objects.create(
            rol=self.rol_representante,
            modulo=self.direccion,
            puede_ver=True,
            puede_registrar_pago=True,
        )

        folios = comparar_autorizacion(
            usuario=self.jefatura,
            accion="VENTAS.FOLIO.ADMINISTRAR",
        )
        pagos = comparar_autorizacion(
            usuario=self.representante,
            accion="DIRECCION.PAGO.REGISTRAR",
        )

        self.assertEqual(folios.estado, EstadoComparacion.EQUIVALENTE)
        self.assertEqual(pagos.estado, EstadoComparacion.EQUIVALENTE)

    def test_evaluacion_no_materializa_filas_de_permisos(self):
        filas_antes = PermisoUsuarioModulo.objects.count()
        perfiles_antes = PerfilUsuarioSistema.objects.count()
        matrices_antes = PermisoRolModulo.objects.count()
        evaluar_autorizacion(usuario=self.operador, accion="VENTAS.MODULO.VER")
        evaluar_autorizacion(usuario=self.sin_perfil, accion="VENTAS.MODULO.VER")
        self.assertEqual(PermisoUsuarioModulo.objects.count(), filas_antes)
        self.assertEqual(PerfilUsuarioSistema.objects.count(), perfiles_antes)
        self.assertEqual(PermisoRolModulo.objects.count(), matrices_antes)
        self.assertFalse(
            PerfilUsuarioSistema.objects.filter(usuario=self.sin_perfil).exists()
        )
