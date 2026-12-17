import shutil
import tempfile
from datetime import date, datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto
from apps.sistema.models import ModuloSistema, PerfilUsuarioSistema, PermisoUsuarioModulo

from .models import ChecklistInduccion
from .services.checklist_induccion_service import crear_checklist_induccion


class ChecklistInduccionFlujoTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media_dir = tempfile.mkdtemp()
        cls._override_media = override_settings(MEDIA_ROOT=cls._media_dir)
        cls._override_media.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override_media.disable()
        shutil.rmtree(cls._media_dir, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.empresa_gds = Empresa.objects.create(
            nombre_comercial='GDS',
            razon_social='Grupo Desarrollador de Sistemas',
            activa=True,
        )
        self.area = Area.objects.create(nombre='Proyectos', activa=True)
        self.puesto = Puesto.objects.create(nombre='Auxiliar', activo=True)
        self.modulo = ModuloSistema.objects.create(clave='REGLAMENTO', nombre='Reglamento')
        self.usuario_editor = self._crear_usuario_con_permisos(
            'editor-reglamento', puede_ver=True, puede_crear=True, puede_editar=True,
        )
        self.usuario_consulta = self._crear_usuario_con_permisos(
            'consulta-reglamento', puede_ver=True,
        )
        self.checklist = crear_checklist_induccion(
            nombre_persona='Persona Nuevo Ingreso',
            empresa_texto='Grupo Desarrollador de Sistemas',
            fecha_induccion=date(2026, 10, 5),
            usuario=self.usuario_editor,
        )

    def _crear_usuario_con_permisos(self, username, **permisos):
        usuario = get_user_model().objects.create_user(
            username=username, password='prueba-segura',
        )
        perfil = PerfilUsuarioSistema.objects.create(usuario=usuario)
        PermisoUsuarioModulo.objects.create(
            perfil=perfil, modulo=self.modulo, **permisos,
        )
        return usuario

    def _marcar_todos(self):
        self.checklist.detalles.update(marcado=True)

    def _preparar_listo_para_firma(self):
        self._marcar_todos()
        self.checklist.documento_generado.save(
            'checklist.docx',
            SimpleUploadedFile('checklist.docx', b'documento de prueba'),
        )
        self.checklist.estado = ChecklistInduccion.EstadoChecklist.LISTO_PARA_FIRMA
        self.checklist.save()

    def _post_actualizar(self, detalles=None):
        return self.client.post(
            reverse('reglamento:checklist_induccion_actualizar', args=[self.checklist.pk]),
            {'detalles': detalles or []},
        )

    def _post_generar(self):
        return self.client.post(
            reverse('reglamento:checklist_induccion_generar_documento', args=[self.checklist.pk]),
        )

    def _post_firmado(self):
        return self.client.post(
            reverse('reglamento:checklist_induccion_subir_firmado', args=[self.checklist.pk]),
            {'documento_firmado': SimpleUploadedFile('firmado.pdf', b'%PDF-1.4\n%%EOF\n')},
        )

    def test_en_proceso_permite_guardar_avance(self):
        self.client.force_login(self.usuario_editor)
        detalle = self.checklist.detalles.order_by('orden').first()
        response = self._post_actualizar([detalle.pk])
        self.assertEqual(response.status_code, 302)
        detalle.refresh_from_db()
        self.assertTrue(detalle.marcado)

    def test_en_proceso_completo_permite_generar_word(self):
        self.client.force_login(self.usuario_editor)
        self._marcar_todos()
        response = self._post_generar()
        self.assertEqual(response.status_code, 302)
        self.checklist.refresh_from_db()
        self.assertEqual(self.checklist.estado, ChecklistInduccion.EstadoChecklist.LISTO_PARA_FIRMA)
        self.assertTrue(self.checklist.documento_generado)

    def test_listo_para_firma_bloquea_puntos_y_regeneracion(self):
        self.client.force_login(self.usuario_editor)
        self._preparar_listo_para_firma()
        detalle = self.checklist.detalles.order_by('orden').first()
        detalle.marcado = False
        detalle.save()
        nombre_documento = self.checklist.documento_generado.name
        self._post_actualizar([detalle.pk])
        self._post_generar()
        detalle.refresh_from_db()
        self.checklist.refresh_from_db()
        self.assertFalse(detalle.marcado)
        self.assertEqual(self.checklist.estado, ChecklistInduccion.EstadoChecklist.LISTO_PARA_FIRMA)
        self.assertEqual(self.checklist.documento_generado.name, nombre_documento)

    def test_listo_para_firma_permite_subir_firmado(self):
        self.client.force_login(self.usuario_editor)
        self._preparar_listo_para_firma()
        response = self._post_firmado()
        self.assertEqual(response.status_code, 302)
        self.checklist.refresh_from_db()
        self.assertEqual(self.checklist.estado, ChecklistInduccion.EstadoChecklist.FIRMADO_FISICO)
        self.assertTrue(self.checklist.documento_firmado)
        self.assertIsNotNone(self.checklist.fecha_subida_firmado)

    def test_firmado_fisico_bloquea_todas_las_modificaciones(self):
        self.client.force_login(self.usuario_editor)
        self._preparar_listo_para_firma()
        self._post_firmado()
        self.checklist.refresh_from_db()
        documento_firmado = self.checklist.documento_firmado.name
        detalle = self.checklist.detalles.order_by('orden').first()
        detalle.marcado = False
        detalle.save()
        self._post_actualizar([detalle.pk])
        self._post_generar()
        self._post_firmado()
        detalle.refresh_from_db()
        self.checklist.refresh_from_db()
        self.assertFalse(detalle.marcado)
        self.assertEqual(self.checklist.estado, ChecklistInduccion.EstadoChecklist.FIRMADO_FISICO)
        self.assertEqual(self.checklist.documento_firmado.name, documento_firmado)

    def test_cancelado_bloquea_todas_las_modificaciones(self):
        self.client.force_login(self.usuario_editor)
        self.checklist.estado = ChecklistInduccion.EstadoChecklist.CANCELADO
        self.checklist.save()
        detalle = self.checklist.detalles.order_by('orden').first()
        self._post_actualizar([detalle.pk])
        self._post_generar()
        self._post_firmado()
        detalle.refresh_from_db()
        self.checklist.refresh_from_db()
        self.assertFalse(detalle.marcado)
        self.assertEqual(self.checklist.estado, ChecklistInduccion.EstadoChecklist.CANCELADO)
        self.assertFalse(self.checklist.documento_generado)
        self.assertFalse(self.checklist.documento_firmado)

    def test_usuario_con_ver_no_ejecuta_acciones_de_modificacion(self):
        self.client.force_login(self.usuario_consulta)
        detalle = self.checklist.detalles.order_by('orden').first()
        respuestas = [self._post_actualizar([detalle.pk]), self._post_generar(), self._post_firmado()]
        self.assertTrue(all(response.status_code == 403 for response in respuestas))
        detalle.refresh_from_db()
        self.checklist.refresh_from_db()
        self.assertFalse(detalle.marcado)
        self.assertEqual(self.checklist.estado, ChecklistInduccion.EstadoChecklist.EN_PROCESO)

    def test_usuario_con_ver_no_visualiza_controles_de_modificacion(self):
        self.client.force_login(self.usuario_consulta)
        response = self.client.get(reverse('reglamento:checklist_induccion_detail', args=[self.checklist.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Guardar avance')
        self.assertNotContains(response, reverse('reglamento:checklist_induccion_generar_documento', args=[self.checklist.pk]))
        self.assertNotContains(response, reverse('reglamento:checklist_induccion_subir_firmado', args=[self.checklist.pk]))
        self.assertNotContains(response, 'type="file"')

    def test_editor_visualiza_solo_acciones_del_estado(self):
        self.client.force_login(self.usuario_editor)
        actualizar = reverse('reglamento:checklist_induccion_actualizar', args=[self.checklist.pk])
        generar = reverse('reglamento:checklist_induccion_generar_documento', args=[self.checklist.pk])
        firmado = reverse('reglamento:checklist_induccion_subir_firmado', args=[self.checklist.pk])
        detalle_url = reverse('reglamento:checklist_induccion_detail', args=[self.checklist.pk])
        response = self.client.get(detalle_url)
        self.assertContains(response, actualizar)
        self.assertContains(response, generar)
        self.assertNotContains(response, firmado)
        self._preparar_listo_para_firma()
        response = self.client.get(detalle_url)
        self.assertNotContains(response, 'Guardar avance')
        self.assertNotContains(response, generar)
        self.assertContains(response, firmado)

    def test_creacion_invalida_conserva_permiso_y_muestra_error(self):
        self.client.force_login(self.usuario_editor)
        response = self.client.post(
            reverse('reglamento:checklist_induccion_create'),
            {
                'nombre_persona': 'Nombre',
                'area': self.area.pk,
                'puesto': self.puesto.pk,
                'fecha_induccion': '2026-10-05',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['puede_crear_checklist'])
        self.assertContains(response, 'Escribe el nombre completo, no solo el nombre.')
        self.assertNotContains(response, 'No tienes permiso para crear checklists')

    def test_formulario_nuevo_evalua_fecha_local_al_construirse(self):
        from .forms import ChecklistInduccionCreateForm

        with patch(
            'apps.reglamento.forms.timezone.localdate',
            return_value=date(2026, 11, 14),
        ) as localdate:
            form = ChecklistInduccionCreateForm()

        self.assertEqual(form.initial['fecha_induccion'], date(2026, 11, 14))
        localdate.assert_called_once_with()

    def test_fecha_inicial_se_renderiza_en_formato_html_date(self):
        from .forms import ChecklistInduccionCreateForm

        form = ChecklistInduccionCreateForm(
            initial={'fecha_induccion': date(2026, 11, 14)},
        )

        self.assertIn('value="2026-11-14"', form['fecha_induccion'].as_widget())

    def test_fecha_explicita_se_conserva_como_valor_de_edicion(self):
        from .forms import ChecklistInduccionCreateForm

        fecha_historica = date(2026, 8, 20)
        form = ChecklistInduccionCreateForm(
            initial={'fecha_induccion': fecha_historica},
        )

        self.assertEqual(form.initial['fecha_induccion'], fecha_historica)
        self.assertIn('value="2026-08-20"', form['fecha_induccion'].as_widget())

    def test_formulario_invalido_conserva_fecha_enviada(self):
        self.client.force_login(self.usuario_editor)
        response = self.client.post(
            reverse('reglamento:checklist_induccion_create'),
            {
                'nombre_persona': 'Nombre',
                'area': self.area.pk,
                'puesto': self.puesto.pk,
                'fecha_induccion': '2026-08-21',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="2026-08-21"', html=False)

    def test_fecha_inicial_respeta_la_fecha_local_activa(self):
        from .forms import ChecklistInduccionCreateForm

        instante = timezone.make_aware(
            datetime(2026, 11, 15, 1, 30),
            timezone.get_fixed_timezone(0),
        )
        with timezone.override('America/Mexico_City'):
            with patch(
                'apps.reglamento.forms.timezone.now',
                return_value=instante,
            ):
                form = ChecklistInduccionCreateForm()

        self.assertEqual(form.initial['fecha_induccion'], date(2026, 11, 14))

    def test_crear_checklist_sin_trabajador_sigue_funcionando(self):
        self.client.force_login(self.usuario_editor)
        response = self.client.post(
            reverse('reglamento:checklist_induccion_create'),
            {
                'nombre_persona': 'Nueva Persona Prueba',
                'area': self.area.pk,
                'puesto': self.puesto.pk,
                'fecha_induccion': '2026-10-05',
            },
        )
        self.assertEqual(response.status_code, 302)
        checklist = ChecklistInduccion.objects.get(nombre_persona='Nueva Persona Prueba')
        self.assertIsNone(checklist.trabajador)
        self.assertEqual(checklist.empresa_texto, 'GDS')
        self.assertEqual(checklist.area_texto, self.area.nombre)
        self.assertEqual(checklist.puesto_texto, self.puesto.nombre)
        self.assertEqual(checklist.detalles.count(), 17)

    def test_creacion_bloquea_resolucion_ambigua_de_empresa_gds(self):
        Empresa.objects.create(
            nombre_comercial='Grupo Desarrollador de Sistemas',
            razon_social='Otra identidad institucional por depurar',
            activa=True,
        )
        self.client.force_login(self.usuario_editor)

        response = self.client.post(
            reverse('reglamento:checklist_induccion_create'),
            {
                'nombre_persona': 'Nueva Persona Ambigüedad',
                'area': self.area.pk,
                'puesto': self.puesto.pk,
                'fecha_induccion': '2026-10-05',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'Hay más de una empresa activa que podría representar a GDS.',
        )
        self.assertFalse(
            ChecklistInduccion.objects.filter(
                nombre_persona='Nueva Persona Ambigüedad',
            ).exists()
        )

    def test_accion_registrar_trabajador_exige_permiso_rrhh_crear(self):
        self.client.force_login(self.usuario_editor)
        detalle_url = reverse(
            'reglamento:checklist_induccion_detail',
            args=[self.checklist.pk],
        )
        sin_permiso = self.client.get(detalle_url)
        self.assertNotContains(sin_permiso, 'Registrar trabajador')

        modulo_rrhh = ModuloSistema.objects.create(
            clave='RRHH',
            nombre='Recursos Humanos',
        )
        PermisoUsuarioModulo.objects.create(
            perfil=self.usuario_editor.perfil_sistema,
            modulo=modulo_rrhh,
            puede_ver=True,
            puede_crear=True,
        )
        con_permiso = self.client.get(detalle_url)
        self.assertContains(con_permiso, 'Registrar trabajador')
        self.assertContains(
            con_permiso,
            reverse('recursos_humanos:trabajador_create'),
        )

    def test_creacion_bloquea_si_gds_no_existe_en_catalogo(self):
        self.empresa_gds.delete()
        self.client.force_login(self.usuario_editor)
        response = self.client.post(
            reverse('reglamento:checklist_induccion_create'),
            {
                'nombre_persona': 'Nueva Persona Sin Empresa',
                'area': self.area.pk,
                'puesto': self.puesto.pk,
                'fecha_induccion': '2026-10-05',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No se encontró la empresa activa de GDS')
        self.assertFalse(
            ChecklistInduccion.objects.filter(
                nombre_persona='Nueva Persona Sin Empresa',
            ).exists()
        )
