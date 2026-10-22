import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador


BASES_PROTEGIDAS = {"db_sipres", "sipres_piloto"}
FILAS_ESPERADAS = 19
SECCIONES_ESPERADAS = (
    {
        "empresa": "GDS",
        "total": 17,
        "titulo": "GRUPO DESARROLLADOR DE SISTEMAS EN REDES DE VOZ Y DATOS, S.A. DE C.V.",
    },
    {"empresa": "OSFRA", "total": 2, "titulo": "OSFRA, S.A. DE C.V."},
)
ENCABEZADOS = {
    3: "NOMBRE", 4: "APELLIDO PATERNO", 5: "APELLIDO MATERNO",
    6: "FECHA DE NACIMIENTO", 7: "NACIONALIDAD", 8: "FECHA DE INGRESO",
    9: "FECHA DE ALTA IMSS", 10: "SEXO", 11: "EDO CIVIL", 12: "CURP",
    13: "RFC", 14: "NSS", 15: "TELEFONO", 16: "CORREO", 17: "DOMICILIO",
    18: "CONYUGE", 19: "HIJOS", 20: "BENEFICIARIO NOMBRE Y PARENTESCO",
    21: "GDS/ OSFRA", 22: "AREA/ PUESTO", 23: "LICENCIA DE MANEJO",
    24: "FECHA DE INGRESO", 25: "INFONAVIT",
}
VALORES_VACIOS = {"", "N/A", "NA", "PENDIENTE", "NONE"}
ESTADOS_VALIDOS = set(Trabajador.EstadoLaboral.values)
ESTADOS_CARTILLA = set(Trabajador.EstadoCartilla.values)


def texto(valor):
    return "" if valor is None else " ".join(str(valor).strip().split())


def opcional(valor):
    resultado = texto(valor)
    return None if resultado.upper() in VALORES_VACIOS else resultado


def fecha(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return None


def fila_tiene_contenido(hoja, numero):
    return any(texto(hoja.cell(numero, columna).value) for columna in range(1, 26))


def fila_anterior_con_contenido(hoja, numero):
    for candidata in range(numero - 1, 0, -1):
        if fila_tiene_contenido(hoja, candidata):
            return candidata
    return None


def nombre_base():
    return str(settings.DATABASES["default"]["NAME"]).strip()


def base_temporal():
    db = settings.DATABASES["default"]
    return db["ENGINE"].endswith("sqlite3") and (
        "settings_test" in settings.SETTINGS_MODULE
        or db["NAME"] == ":memory:"
        or str(db["NAME"]).startswith(("/tmp/", "file:memorydb_"))
    )


class CommandLegacy(BaseCommand):
    help = "Valida o importa la lista autorizada de trabajadores GDS/OSFRA sin crear usuarios."

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--validar", metavar="XLSX")
        grupo.add_argument("--dry-run", metavar="XLSX")
        grupo.add_argument("--aplicar", metavar="XLSX")
        parser.add_argument(
            "--complementos",
            metavar="JSON",
            help="Archivo privado externo con decisiones faltantes, indexadas por fila.",
        )

    def handle(self, *args, **opciones):
        ruta = Path(
            opciones["validar"] or opciones["dry_run"] or opciones["aplicar"]
        ).expanduser().resolve()
        if not opciones["validar"]:
            self.proteger_destino()
        complementos = self.leer_complementos(opciones.get("complementos"))
        registros, errores, advertencias = self.analizar(ruta, complementos)
        self.informar(errores, advertencias, len(registros))
        if errores:
            raise CommandError(
                f"Validación detenida: {len(errores)} incidencia(s). "
                "Se reportaron solo números de fila y campos."
            )
        if opciones["validar"]:
            self.stdout.write(self.style.SUCCESS("Validación correcta; no se realizaron escrituras."))
            return
        return self.importar(registros, simulacion=bool(opciones["dry_run"]))

    @staticmethod
    def leer_complementos(ruta):
        if not ruta:
            return {}
        archivo = Path(ruta).expanduser().resolve()
        try:
            datos = json.loads(archivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError("El archivo privado de complementos no es JSON válido.") from exc
        if datos.get("version") != 1 or not isinstance(datos.get("filas"), dict):
            raise CommandError("El archivo de complementos no corresponde al formato versión 1.")
        return datos["filas"]

    @staticmethod
    def proteger_destino():
        actual = nombre_base().casefold()
        if actual in BASES_PROTEGIDAS:
            raise CommandError(f"Se rechazó la escritura sobre la base protegida {nombre_base()}.")
        if actual != "sipres_gds_limpio" and not base_temporal():
            raise CommandError("El destino no es sipres_gds_limpio ni una base temporal de tests.")

    def analizar(self, ruta, complementos):
        if not ruta.is_file() or ruta.suffix.lower() != ".xlsx":
            raise CommandError("No se encontró un archivo XLSX válido.")
        try:
            libro = load_workbook(ruta, read_only=True, data_only=True)
        except Exception as exc:
            raise CommandError("No fue posible abrir el XLSX.") from exc
        if len(libro.sheetnames) != 1:
            raise CommandError("El archivo debe contener exactamente una hoja.")
        hoja = libro[libro.sheetnames[0]]
        filas_encabezado = []
        for numero in range(1, hoja.max_row + 1):
            if texto(hoja.cell(numero, 3).value).upper() == "NOMBRE":
                filas_encabezado.append(numero)
                for columna, esperado in ENCABEZADOS.items():
                    if texto(hoja.cell(numero, columna).value).upper() != esperado:
                        raise CommandError(f"Encabezado incompatible en fila {numero}, columna {columna}.")
        if len(filas_encabezado) != 2:
            raise CommandError("No se encontraron las dos secciones esperadas del archivo.")
        titulos = []
        for encabezado, seccion in zip(filas_encabezado, SECCIONES_ESPERADAS):
            fila_titulo = fila_anterior_con_contenido(hoja, encabezado)
            valores_titulo = [
                columna for columna in range(1, 26)
                if texto(hoja.cell(fila_titulo, columna).value)
            ] if fila_titulo else []
            if (
                valores_titulo != [3]
                or texto(hoja.cell(fila_titulo, 3).value).upper()
                != seccion["titulo"].upper()
            ):
                raise CommandError(
                    f"No se encontró el título esperado de {seccion['empresa']} antes "
                    f"del encabezado de la fila {encabezado}."
                )
            titulos.append(fila_titulo)

        numeros = []
        for indice, (encabezado, seccion) in enumerate(
            zip(filas_encabezado, SECCIONES_ESPERADAS)
        ):
            limite = titulos[indice + 1] - 1 if indice + 1 < len(titulos) else hoja.max_row
            filas_seccion = [
                numero for numero in range(encabezado + 1, limite + 1)
                if fila_tiene_contenido(hoja, numero)
            ]
            if len(filas_seccion) != seccion["total"]:
                raise CommandError(
                    f"La sección {seccion['empresa']} debe contener exactamente "
                    f"{seccion['total']} trabajadores y contiene {len(filas_seccion)}."
                )
            for numero in filas_seccion:
                empresa_fila = texto(hoja.cell(numero, 21).value).upper()
                if empresa_fila != seccion["empresa"]:
                    raise CommandError(
                        f"Fila {numero}: la empresa no corresponde a la sección "
                        f"{seccion['empresa']}."
                    )
            numeros.extend(filas_seccion)
        if len(numeros) != FILAS_ESPERADAS:
            raise CommandError("La estructura no contiene los 19 trabajadores autorizados.")
        registros, errores, advertencias = [], [], []
        curps, rfcs = {}, {}
        for numero in numeros:
            registro, errores_fila, advertencias_fila = self.validar_fila(
                hoja, numero, complementos.get(str(numero), {})
            )
            errores.extend((numero, campo, mensaje) for campo, mensaje in errores_fila)
            advertencias.extend((numero, campo, mensaje) for campo, mensaje in advertencias_fila)
            if registro:
                for campo, vistos in (("curp", curps), ("rfc", rfcs)):
                    valor = registro[campo]
                    if valor in vistos:
                        errores.append((numero, campo, f"duplicado con fila {vistos[valor]}"))
                    else:
                        vistos[valor] = numero
                registros.append(registro)
        return registros, errores, advertencias

    def validar_fila(self, hoja, numero, complemento):
        valor = lambda columna: hoja.cell(numero, columna).value
        errores, advertencias = [], []
        empresa_nombre = texto(valor(21)).upper()
        curp = texto(valor(12)).upper()
        rfc = texto(valor(13)).upper()
        nss = opcional(valor(14))
        nacimiento = fecha(valor(6))
        ingreso = fecha(valor(8))
        if not nacimiento:
            errores.append(("fecha_nacimiento", "formato no reconocido"))
        if not ingreso or ingreso != fecha(valor(24)):
            errores.append(("fecha_ingreso", "fechas ausentes o diferentes"))
        if len(curp) != 18:
            errores.append(("curp", "longitud distinta de 18"))
        elif nacimiento and nacimiento.strftime("%y%m%d") != curp[4:10]:
            errores.append(("fecha_nacimiento", "no coincide con la CURP"))
        if len(rfc) not in (12, 13):
            errores.append(("rfc", "longitud distinta de 12 o 13"))
        if nss and not nss.isdigit():
            errores.append(("nss", "contiene caracteres no numéricos"))
        empresa = Empresa.objects.filter(nombre_comercial__iexact=empresa_nombre, activa=True).first()
        if not empresa:
            errores.append(("empresa", "no existe activa en el catálogo preparado"))
        area_nombre = texto(complemento.get("area"))
        puesto_nombre = texto(complemento.get("puesto"))
        area = Area.objects.filter(nombre__iexact=area_nombre, activa=True).first() if area_nombre else None
        puesto = Puesto.objects.filter(nombre__iexact=puesto_nombre, activo=True).first() if puesto_nombre else None
        if not area:
            errores.append(("area", "falta una decisión válida en complementos"))
        if not puesto:
            errores.append(("puesto", "falta una decisión válida en complementos"))
        try:
            salario = Decimal(str(complemento.get("salario_real_diario", "")))
            if salario <= 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            salario = None
            errores.append(("salario_real_diario", "falta un valor positivo confirmado"))
        estado_laboral = texto(complemento.get("estado_laboral")).upper()
        if estado_laboral not in ESTADOS_VALIDOS:
            errores.append(("estado_laboral", "falta una decisión válida"))
        sexo = texto(valor(10)).upper()
        estado_cartilla = texto(complemento.get("estado_cartilla_militar")).upper()
        if sexo == Trabajador.Sexo.MASCULINO and estado_cartilla not in ESTADOS_CARTILLA - {Trabajador.EstadoCartilla.NO_APLICA}:
            errores.append(("estado_cartilla_militar", "falta una decisión aplicable"))
        if sexo != Trabajador.Sexo.MASCULINO:
            estado_cartilla = Trabajador.EstadoCartilla.NO_APLICA
        tiene_infonavit = texto(valor(25)).upper() == "SI"
        numero_infonavit = opcional(complemento.get("numero_credito_infonavit"))
        if tiene_infonavit and not numero_infonavit:
            errores.append(("numero_credito_infonavit", "falta para declaración positiva"))
        beneficiario_fuente = opcional(valor(20))
        beneficiario_nombre = opcional(complemento.get("beneficiario_nombre"))
        beneficiario_parentesco = opcional(complemento.get("beneficiario_parentesco"))
        if beneficiario_fuente and (not beneficiario_nombre or not beneficiario_parentesco):
            errores.append(("beneficiario", "requiere separación confirmada de nombre y parentesco"))
        if not fecha(valor(9)):
            advertencias.append(("fecha_alta_imss", "no existe campo destino o el formato requiere revisión"))
        if errores:
            return None, errores, advertencias
        civil = texto(valor(11)).upper()
        mapa_civil = {"SOLTERA": "SOLTERO", "CASADA": "CASADO"}
        civil = mapa_civil.get(civil, civil)
        conyuge_hijos = "\n".join(x for x in (opcional(valor(18)), opcional(valor(19))) if x) or None
        activo = estado_laboral not in {Trabajador.EstadoLaboral.BAJA, Trabajador.EstadoLaboral.FINIQUITADO}
        registro = {
            "fila": numero, "nombre": texto(valor(3)), "apellido_paterno": texto(valor(4)),
            "apellido_materno": opcional(valor(5)), "fecha_nacimiento": nacimiento,
            "nacionalidad": texto(valor(7)), "sexo": sexo, "estado_civil": civil,
            "curp": curp, "rfc": rfc, "nss": nss, "telefono": opcional(valor(15)),
            "correo": opcional(valor(16)), "domicilio": opcional(valor(17)),
            "conyuge_hijos": conyuge_hijos, "beneficiario_nombre": beneficiario_nombre,
            "beneficiario_parentesco": beneficiario_parentesco, "empresa": empresa,
            "area": area, "puesto": puesto, "tiene_licencia_conducir": texto(valor(23)).upper() == "SI",
            "fecha_ingreso": ingreso, "salario_real_diario": salario,
            "estado_laboral": estado_laboral, "activo": activo,
            "estado_cartilla_militar": estado_cartilla,
            "numero_cartilla_militar": opcional(complemento.get("numero_cartilla_militar")),
            "tiene_credito_infonavit": tiene_infonavit,
            "numero_credito_infonavit": numero_infonavit,
            "descuento_infonavit": complemento.get("descuento_infonavit") or None,
        }
        prueba = Trabajador(**{k: v for k, v in registro.items() if k != "fila"})
        existente_curp = Trabajador.objects.filter(curp__iexact=curp).first()
        existente_rfc = Trabajador.objects.filter(rfc__iexact=rfc).first()
        if existente_curp or existente_rfc:
            if not existente_curp or existente_curp != existente_rfc:
                errores.append(("identidad", "CURP y RFC corresponden a registros diferentes"))
                return None, errores, advertencias
            # Valida una repetición idempotente contra el mismo objeto. La fase de
            # importación exige igualdad operativa y nunca sobrescribe existentes.
            prueba.pk = existente_curp.pk
            prueba._state.adding = False
        try:
            prueba.full_clean(exclude=("curp_vigente", "rfc_vigente"))
        except ValidationError as exc:
            for campo in sorted(exc.message_dict):
                errores.append((campo, "no cumple las validaciones vigentes de RRHH"))
            return None, errores, advertencias
        return registro, errores, advertencias

    @transaction.atomic
    def importar(self, registros, simulacion):
        creados = existentes = 0
        for registro in registros:
            fila = registro.pop("fila")
            por_curp = Trabajador.objects.filter(curp__iexact=registro["curp"]).first()
            por_rfc = Trabajador.objects.filter(rfc__iexact=registro["rfc"]).first()
            if por_curp or por_rfc:
                if not por_curp or por_curp != por_rfc:
                    raise CommandError(f"Fila {fila}: conflicto entre CURP y RFC existentes.")
                comparables = (
                    "nombre", "apellido_paterno", "apellido_materno", "empresa", "area", "puesto",
                    "fecha_ingreso", "estado_laboral", "activo",
                )
                if any(getattr(por_curp, campo) != registro[campo] for campo in comparables):
                    raise CommandError(f"Fila {fila}: el trabajador existente difiere; no se sobrescribió.")
                existentes += 1
                continue
            Trabajador.objects.create(**registro)
            creados += 1
        if simulacion:
            transaction.set_rollback(True)
        modo = "Simulación" if simulacion else "Importación"
        self.stdout.write(self.style.SUCCESS(
            f"{modo} correcta: creados={creados}, existentes_idénticos={existentes}, usuarios_creados=0."
        ))

    def informar(self, errores, advertencias, validos):
        for fila, campo, mensaje in advertencias:
            self.stdout.write(self.style.WARNING(f"Fila {fila} [{campo}]: {mensaje}."))
        for fila, campo, mensaje in errores:
            self.stdout.write(self.style.ERROR(f"Fila {fila} [{campo}]: {mensaje}."))
        self.stdout.write(
            f"Resumen seguro: filas válidas={validos}, errores={len(errores)}, advertencias={len(advertencias)}."
        )


# La versión normalizada se mantiene separada para preservar el lector histórico
# durante la transición del formato fuente. Django expone únicamente este Command.
from .importar_trabajadores_gds_normalizado import Command  # noqa: E402,F401
