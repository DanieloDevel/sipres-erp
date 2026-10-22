from html.parser import HTMLParser
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.forms.models import model_to_dict
from django.test import TestCase
from django.urls import reverse

from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.recursos_humanos.forms import TrabajadorForm
from apps.recursos_humanos.utils import calcular_antiguedad


class _TablaTrabajadoresParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.en_tabla = False
        self.seccion = None
        self.fila = None
        self.celda = None
        self.encabezados = []
        self.filas = []

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        if tag == "table" and "ui-table" in atributos.get("class", "").split():
            self.en_tabla = True
        elif self.en_tabla and tag in {"thead", "tbody"}:
            self.seccion = tag
        elif self.en_tabla and tag == "tr":
            self.fila = []
        elif self.en_tabla and tag in {"th", "td"}:
            self.celda = []

    def handle_data(self, data):
        if self.celda is not None:
            self.celda.append(data)

    def handle_endtag(self, tag):
        if self.en_tabla and tag in {"th", "td"} and self.celda is not None:
            self.fila.append(" ".join("".join(self.celda).split()))
            self.celda = None
        elif self.en_tabla and tag == "tr" and self.fila is not None:
            if self.seccion == "thead":
                self.encabezados = self.fila
            elif self.seccion == "tbody":
                self.filas.append(self.fila)
            self.fila = None
        elif self.en_tabla and tag in {"thead", "tbody"}:
            self.seccion = None
        elif self.en_tabla and tag == "table":
            self.en_tabla = False


class PresentacionTrabajadoresTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_superuser(
            username="admin-presentacion-rh",
            email="admin-presentacion@example.invalid",
            password="prueba",
        )
        cls.area = Area.objects.create(nombre="Área de prueba")
        cls.puesto = Puesto.objects.create(nombre="Puesto de prueba")
        cls.trabajador = Trabajador.objects.create(
            nombre="PERSONA",
            apellido_paterno="DEMOSTRACION",
            sexo=Trabajador.Sexo.FEMENINO,
            curp="AAAA900101MTESTA01",
            rfc="AAAA900101A01",
            area=cls.area,
            puesto=cls.puesto,
            fecha_ingreso=date(2024, 1, 31),
            salario_real_diario=None,
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
            informacion_pendiente={
                "salario_real_diario": {
                    "estado": "PENDIENTE",
                    "valor_original": None,
                    "motivo": "Dato pendiente de confirmación.",
                }
            },
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_encabezados_y_celdas_conservan_el_mismo_orden(self):
        with patch(
            "apps.recursos_humanos.utils.timezone.localdate",
            return_value=date(2026, 3, 8),
        ):
            respuesta = self.client.get(reverse("recursos_humanos:trabajadores"))
        self.assertEqual(respuesta.status_code, 200)
        parser = _TablaTrabajadoresParser()
        parser.feed(respuesta.content.decode())

        self.assertEqual(
            parser.encabezados,
            ["Trabajador", "CURP", "RFC", "Área", "Puesto", "Antigüedad",
             "Estado", "Expediente", "Cartilla", ""],
        )
        self.assertEqual(len(parser.filas), 1)
        celdas = parser.filas[0]
        self.assertIn("PERSONA DEMOSTRACION", celdas[0])
        self.assertEqual(celdas[1], self.trabajador.curp)
        self.assertEqual(celdas[2], self.trabajador.rfc)
        self.assertEqual(celdas[3], self.area.nombre)
        self.assertEqual(celdas[4], self.puesto.nombre)
        self.assertEqual(celdas[5], "2 años, 1 mes y 8 días")
        self.assertEqual(celdas[6], "Activo")
        self.assertEqual(celdas[7], "Pendiente de información")
        self.assertEqual(celdas[8], "No aplica")

    def test_detalle_y_edicion_representan_expediente_pendiente(self):
        detalle = self.client.get(reverse(
            "recursos_humanos:trabajador_detail", args=[self.trabajador.pk]
        ))
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(detalle, "Pendiente de información")
        self.assertContains(detalle, self.trabajador.curp)
        self.assertContains(detalle, self.trabajador.rfc)

        edicion = self.client.get(reverse(
            "recursos_humanos:trabajador_update", args=[self.trabajador.pk]
        ))
        self.assertEqual(edicion.status_code, 200)
        self.assertContains(edicion, "Expediente pendiente de información")
        self.assertContains(edicion, f'value="{self.trabajador.curp}"', html=False)
        self.assertContains(edicion, f'value="{self.trabajador.rfc}"', html=False)

    def _datos_edicion(self, **cambios):
        datos = model_to_dict(self.trabajador)
        campos_formulario = set(TrabajadorForm(instance=self.trabajador).fields)
        datos = {clave: valor for clave, valor in datos.items() if clave in campos_formulario}
        datos.pop("foto", None)
        datos = {clave: ("" if valor is None else valor) for clave, valor in datos.items()}
        datos.update({
            "fecha_nacimiento": "1990-01-01",
            "fecha_ingreso": self.trabajador.fecha_ingreso.isoformat(),
            "curp": self.trabajador.curp,
            "rfc": self.trabajador.rfc,
            "area": self.area.pk,
            "puesto": self.puesto.pk,
            "sexo": self.trabajador.sexo,
            "estado_laboral": self.trabajador.estado_laboral,
            "salario_real_diario": "",
            "telefono": "",
            "beneficiario_nombre": "",
            "beneficiario_parentesco": "",
        })
        datos.update(cambios)
        return datos

    def test_guardado_parcial_persiste_muestra_confirmacion_y_conserva_wt(self):
        ruta = reverse("recursos_humanos:trabajador_update", args=[self.trabajador.pk])
        respuesta = self.client.post(
            f"{ruta}?embed=1&wt=1",
            self._datos_edicion(observaciones="Cambio administrativo confirmado"),
            follow=True,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.redirect_chain,
            [("/recursos-humanos/trabajadores/?embed=1&wt=1", 302)],
        )
        self.assertContains(respuesta, "Trabajador actualizado correctamente")
        self.trabajador.refresh_from_db()
        self.assertEqual(self.trabajador.observaciones, "Cambio administrativo confirmado")
        self.assertEqual(
            self.trabajador.estado_expediente,
            Trabajador.EstadoExpediente.PENDIENTE,
        )
        self.assertIsNone(self.trabajador.salario_real_diario)

    def test_error_permanece_en_formulario_y_no_persiste(self):
        ruta = reverse("recursos_humanos:trabajador_update", args=[self.trabajador.pk])
        respuesta = self.client.post(
            ruta,
            self._datos_edicion(curp="CURP INVALIDA", observaciones="No persistir"),
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "La CURP debe tener 18 caracteres")
        self.trabajador.refresh_from_db()
        self.assertNotEqual(self.trabajador.observaciones, "No persistir")

    def test_modal_conserva_filtros_y_muestra_contador(self):
        respuesta = self.client.get(reverse("recursos_humanos:trabajadores"), {
            "q": "DEMOSTRACION",
            "area": str(self.area.pk),
            "estado_expediente": Trabajador.EstadoExpediente.PENDIENTE,
            "wt": "1",
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'id="modalFiltrosTrabajadores"', html=False)
        self.assertContains(respuesta, 'value="DEMOSTRACION"', html=False)
        self.assertContains(respuesta, 'name="wt" value="1"', html=False)
        self.assertContains(respuesta, 'aria-label="3 filtros activos"', html=False)
        self.assertEqual(list(respuesta.context["trabajadores"]), [self.trabajador])

    def test_filtro_sin_resultados_conserva_estructura_vacia(self):
        respuesta = self.client.get(
            reverse("recursos_humanos:trabajadores"), {"q": "SIN COINCIDENCIAS"}
        )
        self.assertContains(respuesta, "Sin trabajadores registrados")
        self.assertContains(respuesta, 'colspan="10"', html=False)

    def test_orden_antiguedad_y_resaltado_cruzado(self):
        reciente = Trabajador.objects.create(
            nombre="RECIENTE", apellido_paterno="PRUEBA", sexo=Trabajador.Sexo.FEMENINO,
            area=self.area, puesto=self.puesto, fecha_ingreso=date(2025, 1, 1),
            estado_laboral=Trabajador.EstadoLaboral.ACTIVO,
        )
        respuesta = self.client.get(reverse("recursos_humanos:trabajadores"))
        self.assertEqual(list(respuesta.context["trabajadores"]), [self.trabajador, reciente])
        respuesta = self.client.get(reverse("recursos_humanos:trabajadores"), {"orden": "antiguedad_asc"})
        self.assertEqual(list(respuesta.context["trabajadores"]), [reciente, self.trabajador])
        self.assertContains(respuesta, 'id="trabajadoresTable"', html=False)
        self.assertContains(respuesta, "trabajadores-sort-link")


class CalculoAntiguedadTests(TestCase):
    def test_dias_meses_y_anios_de_calendario(self):
        self.assertEqual(calcular_antiguedad(date(2026, 2, 21), date(2026, 3, 8)), "15 días")
        self.assertEqual(calcular_antiguedad(date(2025, 9, 24), date(2026, 3, 8)), "5 meses y 12 días")
        self.assertEqual(calcular_antiguedad(date(2023, 11, 30), date(2026, 3, 8)), "2 años, 3 meses y 8 días")

    def test_aniversario_fin_de_mes_y_bisiesto(self):
        self.assertEqual(calcular_antiguedad(date(2024, 3, 8), date(2026, 3, 8)), "2 años")
        self.assertEqual(calcular_antiguedad(date(2024, 1, 31), date(2024, 2, 29)), "1 mes")
        self.assertEqual(calcular_antiguedad(date(2024, 2, 29), date(2025, 2, 28)), "1 año")

    def test_fecha_futura_y_ausente(self):
        self.assertEqual(
            calcular_antiguedad(date(2027, 1, 1), date(2026, 1, 1)),
            "Fecha de ingreso requiere revisión",
        )
        self.assertEqual(calcular_antiguedad(None, date(2026, 1, 1)), "Sin fecha de ingreso")
