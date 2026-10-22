from datetime import date, time

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.direccion.models import Empresa
from apps.recursos_humanos.forms import DiaNoLaborableForm
from apps.recursos_humanos.models import (
    Area,
    AsistenciaDiaria,
    DetalleHorarioLaboral,
    DiaNoLaborable,
    HorarioLaboral,
    ImportacionAsistencia,
    Puesto,
    Trabajador,
)
from apps.recursos_humanos.services.asistencia_automaticos_service import (
    aplicar_estado_automatico_a_asistencia,
)
from apps.recursos_humanos.services.calendario_laboral_service import (
    es_no_laborable_para_trabajador,
)
from apps.recursos_humanos.services.vacaciones_service import es_dia_no_laborable
from apps.recursos_humanos.views import generar_faltas_para_importacion


class DiasNoLaborablesPorTrabajadorTests(TestCase):
    fecha = date(2026, 10, 15)

    @classmethod
    def setUpTestData(cls):
        cls.empresa = Empresa.objects.create(
            nombre_comercial="GDS DÍAS",
            razon_social="GDS DÍAS SA DE CV",
        )
        cls.area = Area.objects.create(nombre="Operación días")
        cls.puesto = Puesto.objects.create(nombre="Operativo días")
        cls.horario = HorarioLaboral.objects.create(nombre="Horario jueves")
        DetalleHorarioLaboral.objects.create(
            horario=cls.horario,
            dia_semana=DetalleHorarioLaboral.DiaSemana.JUEVES,
            labora=True,
            hora_entrada=time(9),
            hora_salida=time(18),
        )
        cls.trabajadores = []
        for indice, nombre in enumerate(("ANA", "BEATRIZ", "CARLOS"), start=1):
            cls.trabajadores.append(
                Trabajador.objects.create(
                    nombre=nombre,
                    apellido_paterno="PRUEBA",
                    sexo=Trabajador.Sexo.FEMENINO,
                    curp=f"CURPDIA{indice:011d}",
                    rfc=f"RFCDIA{indice:07d}",
                    empresa=cls.empresa,
                    area=cls.area,
                    puesto=cls.puesto,
                    horario_laboral=cls.horario,
                    id_biometrico=str(9000 + indice),
                    fecha_ingreso=date(2026, 1, 1),
                    salario_real_diario="500.00",
                )
            )

    def crear_dia_dirigido(self, *trabajadores):
        dia = DiaNoLaborable.objects.create(
            nombre="Suspensión selectiva",
            tipo="MEMORANDUM_INTERNO",
            fecha_inicio=self.fecha,
            fecha_fin=self.fecha,
            empresa=self.empresa,
            alcance=DiaNoLaborable.Alcance.TRABAJADORES,
        )
        dia.trabajadores.add(*trabajadores)
        return dia

    def crear_importacion(self):
        return ImportacionAsistencia.objects.create(
            archivo=SimpleUploadedFile("asistencia.xlsx", b"prueba"),
            nombre_archivo_original="asistencia.xlsx",
            periodo_inicio=self.fecha,
            periodo_fin=self.fecha,
        )

    def test_dos_seleccionados_no_generan_falta_y_no_seleccionado_si(self):
        ana, beatriz, carlos = self.trabajadores
        self.crear_dia_dirigido(ana, beatriz)

        resultado = generar_faltas_para_importacion(self.crear_importacion())

        self.assertEqual(AsistenciaDiaria.objects.get(trabajador=ana, fecha=self.fecha).estado, "NO_LABORABLE")
        self.assertEqual(AsistenciaDiaria.objects.get(trabajador=beatriz, fecha=self.fecha).estado, "NO_LABORABLE")
        self.assertEqual(AsistenciaDiaria.objects.get(trabajador=carlos, fecha=self.fecha).estado, "FALTA")
        self.assertEqual(resultado["faltas_generadas"], 1)

    def test_registro_biometrico_del_seleccionado_se_conserva_y_se_clasifica(self):
        trabajador = self.trabajadores[0]
        self.crear_dia_dirigido(trabajador)
        asistencia = AsistenciaDiaria.objects.create(
            importacion=self.crear_importacion(),
            trabajador=trabajador,
            id_biometrico=trabajador.id_biometrico,
            nombre_biometrico=trabajador.nombre_completo,
            fecha=self.fecha,
            cantidad_checadas=2,
            estado="ASISTENCIA",
        )

        aplicar_estado_automatico_a_asistencia(asistencia)

        asistencia.refresh_from_db()
        self.assertEqual(asistencia.estado, "NO_LABORABLE")
        self.assertEqual(asistencia.cantidad_checadas, 2)

    def test_formulario_exige_destinatarios_en_alcance_selectivo(self):
        datos = {
            "nombre": "Selectivo",
            "tipo": "MEMORANDUM_INTERNO",
            "fecha_inicio": "2026-10-15",
            "fecha_fin": "2026-10-15",
            "empresa": self.empresa.pk,
            "alcance": DiaNoLaborable.Alcance.TRABAJADORES,
            "activo": "on",
        }
        form = DiaNoLaborableForm(data=datos)
        self.assertFalse(form.is_valid())
        self.assertIn("trabajadores", form.errors)

        datos["trabajadores"] = [self.trabajadores[0].pk, self.trabajadores[0].pk]
        form = DiaNoLaborableForm(data=datos)
        self.assertTrue(form.is_valid(), form.errors)
        dia = form.save()
        self.assertEqual(dia.trabajadores.count(), 1)

    def test_dia_historico_sin_destinatarios_conserva_alcance_global(self):
        dia = DiaNoLaborable.objects.create(
            nombre="Histórico global",
            tipo="FESTIVO_OFICIAL",
            fecha_inicio=self.fecha,
            fecha_fin=self.fecha,
            empresa=self.empresa,
        )
        self.assertEqual(dia.alcance, DiaNoLaborable.Alcance.GLOBAL)
        for trabajador in self.trabajadores:
            self.assertTrue(es_no_laborable_para_trabajador(trabajador, self.fecha))

    def test_vacaciones_reutiliza_la_misma_regla_selectiva(self):
        seleccionado, no_seleccionado = self.trabajadores[:2]
        self.crear_dia_dirigido(seleccionado)
        self.assertTrue(es_dia_no_laborable(seleccionado, self.fecha))
        self.assertFalse(es_dia_no_laborable(no_seleccionado, self.fecha))
