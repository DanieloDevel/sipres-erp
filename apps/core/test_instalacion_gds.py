import json
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.forms.models import model_to_dict
from openpyxl import Workbook

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.recursos_humanos.forms import TrabajadorForm
from apps.recursos_humanos.services.instaladores_service import (
    trabajadores_activos_para_servicio,
)


class CatalogosInstalacionGDSTests(TestCase):
    @patch("apps.core.management.commands.catalogos_instalacion_gds.base_temporal", return_value=True)
    def test_exportacion_y_simulacion_no_conservan_escrituras(self, _base_temporal):
        Empresa.objects.create(nombre_comercial="GDS", razon_social="GDS de prueba")
        with tempfile.TemporaryDirectory() as temporal:
            manifiesto = Path(temporal) / "catalogos.json"
            call_command(
                "catalogos_instalacion_gds",
                exportar=str(manifiesto),
                secciones="empresas",
                stdout=StringIO(),
            )
            datos = json.loads(manifiesto.read_text(encoding="utf-8"))
            self.assertFalse(datos["incluye_operaciones"])
            self.assertEqual(datos["conteos"], {"empresas": 1})
            self.assertEqual(len(datos["sha256_datos"]), 64)
            Empresa.objects.all().delete()
            call_command(
                "catalogos_instalacion_gds",
                dry_run=str(manifiesto),
                stdout=StringIO(),
            )
            self.assertFalse(Empresa.objects.exists())
            call_command(
                "catalogos_instalacion_gds",
                aplicar=str(manifiesto),
                stdout=StringIO(),
            )
            self.assertEqual(Empresa.objects.get().nombre_comercial, "GDS")

    def test_destinos_operativos_estan_protegidos(self):
        from apps.core.management.commands.catalogos_instalacion_gds import Command

        for protegida in ("db_sipres", "sipres_piloto"):
            configuracion = dict(settings.DATABASES["default"])
            configuracion["NAME"] = protegida
            with patch.dict(settings.DATABASES, {"default": configuracion}):
                with self.assertRaises(CommandError):
                    Command().proteger_destino()

    @patch("apps.core.management.commands.catalogos_instalacion_gds.base_temporal", return_value=True)
    def test_manifiesto_adulterado_es_rechazado(self, _base_temporal):
        from apps.core.management.commands.catalogos_instalacion_gds import Command

        Empresa.objects.create(nombre_comercial="GDS", razon_social="GDS de prueba")
        with tempfile.TemporaryDirectory() as temporal:
            manifiesto = Path(temporal) / "catalogos.json"
            call_command(
                "catalogos_instalacion_gds", exportar=str(manifiesto),
                secciones="empresas", stdout=StringIO(),
            )
            datos = json.loads(manifiesto.read_text(encoding="utf-8"))
            datos["datos"]["empresas"][0]["razon_social"] = "Contenido alterado"
            with self.assertRaises(CommandError):
                Command.validar(datos)


class ImportacionTrabajadoresGDSTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Empresa.objects.create(nombre_comercial="GDS", razon_social="GDS de prueba")
        Empresa.objects.create(nombre_comercial="OSFRA", razon_social="OSFRA de prueba")
        cls.area = Area.objects.create(
            nombre="Ventas", area_sistema="VENTAS", activa=True
        )
        cls.puesto = Puesto.objects.create(
            nombre="Operativo de área", jerarquia_sistema="OPERATIVO_AREA", activo=True
        )

    def crear_fuentes(
        self, directorio, rfc_invalido=False, encabezado_invalido=False,
        trabajador_adicional=False, trabajador_faltante=False,
    ):
        encabezados = [None, "Orden"] + [
            "Nombre", "Apellido 1", "Apellido 2", "Fecha de nacimiento",
            "Nacionalidad", "Fecha de ingreso a GDS", "Fecha de alta de imss", "Genero",
            "Estado civil", "CURP", "RFC", "NSS", "Num telefono", "Correo electronico",
            "Direccion", "Conyuge", "Hijos", "Beneficiario", "Parentesco beneficiario",
            "Empresa", "Puesto", "Area", "Licencia de conducir",
            "Fecha de ingreso a GDS", "Infonavit",
        ]
        libro = Workbook()
        hoja = libro.active
        for columna, valor in enumerate(encabezados, 1):
            hoja.cell(1, columna, valor)
        if encabezado_invalido:
            hoja.cell(1, 13, "IDENTIFICADOR DISTINTO")
        filas = list(range(2, 21))
        if trabajador_faltante:
            filas.remove(20)
        complementos = {"version": 1, "filas": {}}
        for indice, fila in enumerate(filas, 1):
            anio = 80 + indice
            nacimiento = date(1900 + anio, 1, 1)
            curp = f"AAAA{anio:02d}0101MTESTAA{indice % 10:01d}"
            rfc = f"AAAA{anio:02d}0101A{indice % 10:01d}B"
            if rfc_invalido and indice == 1:
                rfc = "CORTO"
            valores = {
                2: indice, 3: f"Persona{indice}", 4: "Prueba", 5: "Control",
                6: nacimiento, 7: "MEXICANA", 8: date(2026, 1, 1),
                9: date(2026, 1, 2), 10: "FEMENINO", 11: "SOLTERA",
                12: curp, 13: rfc, 14: f"{indice:011d}", 15: "PENDIENTE",
                16: f"persona{indice}@example.invalid", 17: "Domicilio de prueba",
                18: "N/A", 19: "N/A", 20: "N/A", 21: "N/A",
                22: "GDS" if indice <= 17 else "OSFRA", 23: "OPERATIVO",
                24: "VENTAS", 25: "NO", 26: date(2026, 1, 1), 27: "NO",
            }
            for columna, valor in valores.items():
                hoja.cell(fila, columna, valor)
            complementos["filas"][str(fila)] = {}
        if trabajador_adicional:
            for columna in range(1, 28):
                hoja.cell(21, columna, hoja.cell(20, columna).value)
            hoja.cell(21, 2, 20)
        xlsx = Path(directorio) / "personal.xlsx"
        json_privado = Path(directorio) / "complementos.json"
        libro.save(xlsx)
        json_privado.write_text(json.dumps(complementos), encoding="utf-8")
        return xlsx, json_privado

    def test_identifica_las_19_filas_normalizadas(self):
        from apps.recursos_humanos.management.commands.importar_trabajadores_gds import Command

        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal)
            registros, errores, _ = Command().analizar(
                xlsx, Command.leer_complementos(str(complementos))
            )
            self.assertEqual([registro["fila"] for registro in registros], list(range(2, 21)))
            self.assertEqual(errores, [])

    def test_rechaza_encabezado_incompatible(self):
        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal, encabezado_invalido=True)
            with self.assertRaisesMessage(CommandError, "Encabezado incompatible"):
                call_command(
                    "importar_trabajadores_gds", validar=str(xlsx),
                    complementos=str(complementos), stdout=StringIO(),
                )

    def test_rechaza_trabajador_adicional(self):
        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal, trabajador_adicional=True)
            with self.assertRaisesMessage(CommandError, "19 trabajadores"):
                call_command(
                    "importar_trabajadores_gds", validar=str(xlsx),
                    complementos=str(complementos), stdout=StringIO(),
                )

    def test_rechaza_trabajador_faltante(self):
        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal, trabajador_faltante=True)
            with self.assertRaisesMessage(CommandError, "19 trabajadores"):
                call_command(
                    "importar_trabajadores_gds", validar=str(xlsx),
                    complementos=str(complementos), stdout=StringIO(),
                )

    @patch("apps.recursos_humanos.management.commands.importar_trabajadores_gds_normalizado.base_temporal", return_value=True)
    def test_validar_dry_run_aplicar_y_repetir_sin_usuarios(self, _base_temporal):
        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal)
            call_command(
                "importar_trabajadores_gds", validar=str(xlsx),
                complementos=str(complementos), stdout=StringIO(),
            )
            call_command(
                "importar_trabajadores_gds", dry_run=str(xlsx),
                complementos=str(complementos), stdout=StringIO(),
            )
            self.assertEqual(Trabajador.objects.count(), 0)
            call_command(
                "importar_trabajadores_gds", aplicar=str(xlsx),
                complementos=str(complementos), stdout=StringIO(),
            )
            self.assertEqual(Trabajador.objects.count(), 19)
            self.assertEqual(Trabajador.objects.filter(empresa__nombre_comercial="GDS").count(), 17)
            self.assertEqual(Trabajador.objects.filter(empresa__nombre_comercial="OSFRA").count(), 2)
            self.assertFalse(Trabajador.objects.exclude(estado_laboral="ACTIVO").exists())
            self.assertFalse(Trabajador.objects.exclude(estado_expediente="PENDIENTE").exists())
            self.assertFalse(Trabajador.objects.exclude(salario_real_diario__isnull=True).exists())
            self.assertFalse(Trabajador.objects.filter(usuario__isnull=False).exists())
            self.assertEqual(trabajadores_activos_para_servicio().count(), 19)
            call_command(
                "importar_trabajadores_gds", aplicar=str(xlsx),
                complementos=str(complementos), stdout=StringIO(),
            )
            self.assertEqual(Trabajador.objects.count(), 19)

    @patch("apps.recursos_humanos.management.commands.importar_trabajadores_gds_normalizado.base_temporal", return_value=True)
    def test_identidad_inconsistente_se_conserva_como_pendiente(self, _base_temporal):
        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal, rfc_invalido=True)
            call_command(
                "importar_trabajadores_gds", aplicar=str(xlsx),
                complementos=str(complementos), stdout=StringIO(),
            )
            trabajador = Trabajador.objects.get(clave_importacion__isnull=False, nombre="Persona1")
            self.assertIsNone(trabajador.rfc)
            self.assertEqual(trabajador.informacion_pendiente["rfc"]["estado"], "PENDIENTE")

    @patch("apps.recursos_humanos.management.commands.importar_trabajadores_gds_normalizado.base_temporal", return_value=True)
    def test_rrhh_puede_completar_expediente_sin_perder_estado_laboral(self, _base_temporal):
        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal)
            call_command(
                "importar_trabajadores_gds", aplicar=str(xlsx),
                complementos=str(complementos), stdout=StringIO(),
            )
            trabajador = Trabajador.objects.order_by("pk").first()
            datos = model_to_dict(trabajador)
            datos.update({
                "salario_real_diario": "500.00",
                "curp": trabajador.curp,
                "rfc": trabajador.rfc,
                "nss": trabajador.nss,
                "fecha_nacimiento": trabajador.fecha_nacimiento.isoformat(),
                "fecha_ingreso": trabajador.fecha_ingreso.isoformat(),
                "fecha_alta_imss": trabajador.fecha_alta_imss.isoformat(),
            })
            form = TrabajadorForm(datos, instance=trabajador)
            self.assertTrue(form.is_valid(), form.errors)
            actualizado = form.save()
            self.assertEqual(actualizado.estado_expediente, Trabajador.EstadoExpediente.COMPLETO)
            self.assertEqual(actualizado.estado_laboral, Trabajador.EstadoLaboral.ACTIVO)

    @patch("apps.recursos_humanos.management.commands.importar_trabajadores_gds_normalizado.base_temporal", return_value=True)
    def test_fallo_intermedio_revierte_toda_la_importacion(self, _base_temporal):
        with tempfile.TemporaryDirectory() as temporal:
            xlsx, complementos = self.crear_fuentes(temporal)
            with patch(
                "apps.recursos_humanos.management.commands."
                "importar_trabajadores_gds_normalizado.registrar_evento_rrhh",
                side_effect=RuntimeError("fallo controlado"),
            ), self.assertRaises(RuntimeError):
                call_command(
                    "importar_trabajadores_gds", aplicar=str(xlsx),
                    complementos=str(complementos), stdout=StringIO(),
                )
            self.assertEqual(Trabajador.objects.count(), 0)

    def test_importador_rechaza_destinos_operativos(self):
        from apps.recursos_humanos.management.commands.importar_trabajadores_gds import Command

        for protegida in ("db_sipres", "sipres_piloto"):
            configuracion = dict(settings.DATABASES["default"])
            configuracion["NAME"] = protegida
            with patch.dict(settings.DATABASES, {"default": configuracion}):
                with self.assertRaises(CommandError):
                    Command.proteger_destino()
