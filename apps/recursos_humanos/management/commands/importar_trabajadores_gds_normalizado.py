import hashlib
import json
from datetime import date, datetime
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction
from openpyxl import load_workbook

from apps.direccion.models import Empresa
from apps.recursos_humanos.models import Area, Puesto, Trabajador
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh


BASES_PROTEGIDAS = {"db_sipres", "sipres_piloto"}
FILAS_ESPERADAS = 19
CONTEOS_EMPRESA = {"GDS": 17, "OSFRA": 2}
ENCABEZADOS = {
    2: "ORDEN", 3: "NOMBRE", 4: "APELLIDO 1", 5: "APELLIDO 2",
    6: "FECHA DE NACIMIENTO", 7: "NACIONALIDAD",
    8: "FECHA DE INGRESO A GDS", 9: "FECHA DE ALTA DE IMSS",
    10: "GENERO", 11: "ESTADO CIVIL", 12: "CURP", 13: "RFC",
    14: "NSS", 15: "NUM TELEFONO", 16: "CORREO ELECTRONICO",
    17: "DIRECCION", 18: "CONYUGE", 19: "HIJOS", 20: "BENEFICIARIO",
    21: "PARENTESCO BENEFICIARIO", 22: "EMPRESA", 23: "PUESTO",
    24: "AREA", 25: "LICENCIA DE CONDUCIR",
    26: "FECHA DE INGRESO A GDS", 27: "INFONAVIT",
}
AREAS_SISTEMA = {
    "TECNICO": "TECNICOS", "VENTAS": "VENTAS", "PROYECTOS": "PROYECTOS",
    "LICITACIONES": "LICITACIONES", "FINANZAS": "CONTADURIA",
    "COCINA": "COCINA", "DIRECCION": "DIRECCION",
    "MESA DE AYUDA": "MESA_AYUDA", "ALMACEN": "ALMACENISTA",
}
PUESTOS_SISTEMA = {
    "JEFE": "JEFE_AREA", "OPERATIVO": "OPERATIVO_AREA",
    "AUXILIAR": "AUXILIAR_AREA",
}
VALORES_VACIOS = {"", "N/A", "NA", "PENDIENTE", "NONE"}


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


def pendiente(valor, motivo):
    if isinstance(valor, datetime):
        valor = valor.date()
    if isinstance(valor, date):
        valor = valor.isoformat()
    else:
        valor = opcional(valor)
    return {"estado": "PENDIENTE", "valor_original": valor, "motivo": motivo}


def nombre_base():
    return str(settings.DATABASES["default"]["NAME"]).strip()


def base_temporal():
    db = settings.DATABASES["default"]
    return db["ENGINE"].endswith("sqlite3") and (
        "settings_test" in settings.SETTINGS_MODULE
        or db["NAME"] == ":memory:"
        or str(db["NAME"]).startswith(("/tmp/", "file:memorydb_"))
    )


class Command(BaseCommand):
    help = "Valida o importa los 19 trabajadores normalizados sin crear usuarios."

    def add_arguments(self, parser):
        grupo = parser.add_mutually_exclusive_group(required=True)
        grupo.add_argument("--validar", metavar="XLSX")
        grupo.add_argument("--dry-run", metavar="XLSX")
        grupo.add_argument("--aplicar", metavar="XLSX")
        parser.add_argument("--complementos", metavar="JSON")

    def handle(self, *args, **opciones):
        ruta = Path(opciones["validar"] or opciones["dry_run"] or opciones["aplicar"]).expanduser().resolve()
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
        filas = list(libro[libro.sheetnames[0]].iter_rows(values_only=True))
        ancho = max((len(fila) for fila in filas), default=0)
        filas = [tuple(fila) + (None,) * (ancho - len(fila)) for fila in filas]
        if not filas:
            raise CommandError("El archivo no contiene encabezados.")
        for columna, esperado in ENCABEZADOS.items():
            encontrado = texto(filas[0][columna - 1] if ancho >= columna else None).upper()
            if encontrado != esperado:
                raise CommandError(f"Encabezado incompatible en fila 1, columna {columna}.")
        datos = []
        for numero, fila in enumerate(filas[1:], 2):
            if not any(texto(valor) for valor in fila):
                continue
            if not texto(fila[1]):
                raise CommandError(f"Fila {numero}: contiene datos pero no tiene número de orden.")
            datos.append((numero, fila))
        if len(datos) != FILAS_ESPERADAS:
            raise CommandError(f"Se esperaban {FILAS_ESPERADAS} trabajadores y se encontraron {len(datos)}.")
        if [texto(fila[1]) for _, fila in datos] != [str(i) for i in range(1, 20)]:
            raise CommandError("La columna Orden debe contener la secuencia única del 1 al 19.")
        empresas = [texto(fila[21]).upper() for _, fila in datos]
        if {empresa: empresas.count(empresa) for empresa in set(empresas)} != CONTEOS_EMPRESA:
            raise CommandError("La distribución debe ser exactamente 17 GDS y 2 OSFRA.")

        registros, errores, advertencias, claves = [], [], [], {}
        for numero, fila in datos:
            registro, errores_fila, advertencias_fila = self.validar_fila(
                fila, numero, complementos.get(str(numero), {})
            )
            errores.extend((numero, campo, mensaje) for campo, mensaje in errores_fila)
            advertencias.extend((numero, campo, mensaje) for campo, mensaje in advertencias_fila)
            if registro:
                clave = registro["clave_importacion"]
                if clave in claves:
                    errores.append((numero, "identidad", f"duplicada con fila {claves[clave]}"))
                else:
                    claves[clave] = numero
                registros.append(registro)
        return registros, errores, advertencias

    def validar_fila(self, fila, numero, complemento):
        valor = lambda columna: fila[columna - 1]
        errores, advertencias, pendientes = [], [], {}
        nacimiento, ingreso = fecha(valor(6)), fecha(valor(8))
        if not nacimiento:
            errores.append(("fecha_nacimiento", "formato no reconocido"))
        if not ingreso or ingreso != fecha(valor(26)):
            errores.append(("fecha_ingreso", "fechas ausentes o diferentes"))

        empresa_nombre = texto(valor(22)).upper()
        empresa = Empresa.objects.filter(nombre_comercial__iexact=empresa_nombre, activa=True).first()
        if not empresa:
            errores.append(("empresa", "no existe activa en el catálogo preparado"))
        area_codigo = AREAS_SISTEMA.get(texto(valor(24)).upper())
        areas = Area.objects.filter(area_sistema=area_codigo, activa=True) if area_codigo else Area.objects.none()
        area = areas.first() if areas.count() == 1 else None
        if not area:
            errores.append(("area", "no tiene una equivalencia única en el catálogo"))
        puesto_codigo = PUESTOS_SISTEMA.get(texto(valor(23)).upper())
        puestos = Puesto.objects.filter(jerarquia_sistema=puesto_codigo, activo=True) if puesto_codigo else Puesto.objects.none()
        puesto = puestos.first() if puestos.count() == 1 else None
        if not puesto:
            errores.append(("puesto", "no tiene una equivalencia única en el catálogo"))

        curp_original = texto(valor(12)).upper()
        curp = curp_original if (
            len(curp_original) == 18 and nacimiento
            and nacimiento.strftime("%y%m%d") == curp_original[4:10]
        ) else None
        if not curp:
            pendientes["curp"] = pendiente(valor(12), "Requiere confirmación contra la fecha de nacimiento.")
            advertencias.append(("curp", "quedará pendiente de confirmación"))
        rfc_original = texto(valor(13)).upper()
        rfc = rfc_original if len(rfc_original) in (12, 13) else None
        if not rfc:
            pendientes["rfc"] = pendiente(valor(13), "Longitud no válida para un RFC confirmado.")
            advertencias.append(("rfc", "quedará pendiente de confirmación"))
        nss_original = texto(valor(14))
        nss = nss_original if nss_original.isdigit() and len(nss_original) == 11 else None
        if not nss:
            pendientes["nss"] = pendiente(valor(14), "Debe confirmarse como 11 dígitos.")
            advertencias.append(("nss", "quedará pendiente de confirmación"))
        alta_imss = fecha(valor(9))
        if not alta_imss:
            pendientes["fecha_alta_imss"] = pendiente(valor(9), "La fecha no tiene un formato confirmado.")
            advertencias.append(("fecha_alta_imss", "quedará pendiente de confirmación"))

        correo = opcional(valor(16))
        if correo:
            try:
                validate_email(correo)
            except ValidationError:
                pendientes["correo"] = pendiente(valor(16), "El correo requiere confirmación.")
                correo = None
                advertencias.append(("correo", "quedará pendiente de confirmación"))
        sexo = texto(valor(10)).upper()
        if sexo not in Trabajador.Sexo.values:
            errores.append(("sexo", "no corresponde al catálogo permitido"))
        civil = {"SOLTERA": "SOLTERO", "CASADA": "CASADO"}.get(
            texto(valor(11)).upper(), texto(valor(11)).upper()
        )
        if civil not in Trabajador.EstadoCivil.values:
            errores.append(("estado_civil", "no corresponde al catálogo permitido"))
        estado_cartilla = (
            Trabajador.EstadoCartilla.PENDIENTE
            if sexo == Trabajador.Sexo.MASCULINO else Trabajador.EstadoCartilla.NO_APLICA
        )
        if sexo == Trabajador.Sexo.MASCULINO:
            pendientes["estado_cartilla_militar"] = pendiente(None, "RRHH debe confirmar la cartilla militar.")
        pendientes["salario_real_diario"] = pendiente(None, "El archivo no proporciona salario diario real.")
        tiene_infonavit = texto(valor(27)).upper() == "SI"
        numero_infonavit = opcional(complemento.get("numero_credito_infonavit"))
        if tiene_infonavit and not numero_infonavit:
            pendientes["numero_credito_infonavit"] = pendiente(None, "Falta confirmar el número de crédito.")
        if errores:
            return None, errores, advertencias

        clave = hashlib.sha256("|".join((empresa_nombre, curp_original, rfc_original)).encode()).hexdigest()
        registro = {
            "fila": numero, "nombre": texto(valor(3)),
            "apellido_paterno": texto(valor(4)), "apellido_materno": opcional(valor(5)),
            "fecha_nacimiento": nacimiento, "nacionalidad": texto(valor(7)),
            "sexo": sexo, "estado_civil": civil, "curp": curp, "rfc": rfc,
            "nss": nss, "fecha_alta_imss": alta_imss, "telefono": opcional(valor(15)),
            "correo": correo, "domicilio": opcional(valor(17)),
            "conyuge_hijos": "\n".join(
                dato for dato in (opcional(valor(18)), opcional(valor(19))) if dato
            ) or None,
            "beneficiario_nombre": opcional(valor(20)),
            "beneficiario_parentesco": opcional(valor(21)), "empresa": empresa,
            "area": area, "puesto": puesto,
            "tiene_licencia_conducir": texto(valor(25)).upper() == "SI",
            "fecha_ingreso": ingreso, "salario_real_diario": None,
            "estado_laboral": Trabajador.EstadoLaboral.ACTIVO, "activo": True,
            "estado_cartilla_militar": estado_cartilla,
            "tiene_credito_infonavit": tiene_infonavit,
            "numero_credito_infonavit": numero_infonavit,
            "descuento_infonavit": complemento.get("descuento_infonavit") or None,
            "informacion_pendiente": pendientes,
            "estado_expediente": Trabajador.EstadoExpediente.PENDIENTE,
            "clave_importacion": clave,
        }
        prueba = Trabajador(**{k: v for k, v in registro.items() if k != "fila"})
        existente = Trabajador.objects.filter(clave_importacion=clave).first()
        candidatos = Trabajador.objects.none()
        if curp:
            candidatos = Trabajador.objects.filter(curp__iexact=curp)
        if rfc:
            candidatos = candidatos | Trabajador.objects.filter(rfc__iexact=rfc)
        if candidatos.distinct().exclude(pk=getattr(existente, "pk", None)).exists():
            errores.append(("identidad", "coincide con otro trabajador vigente"))
            return None, errores, advertencias
        if existente:
            prueba.pk, prueba._state.adding = existente.pk, False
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
        for fuente in registros:
            registro = dict(fuente)
            fila = registro.pop("fila")
            existente = Trabajador.objects.select_for_update().filter(
                clave_importacion=registro["clave_importacion"]
            ).first()
            if existente:
                comparables = (
                    "nombre", "apellido_paterno", "apellido_materno", "empresa", "area",
                    "puesto", "fecha_ingreso", "estado_laboral", "activo",
                )
                if any(getattr(existente, campo) != registro[campo] for campo in comparables):
                    raise CommandError(f"Fila {fila}: el trabajador existente difiere; no se sobrescribió.")
                existentes += 1
                continue
            trabajador = Trabajador.objects.create(**registro)
            registrar_evento_rrhh(
                accion="TRABAJADOR_CREADO",
                descripcion="Se importó un trabajador con expediente pendiente.",
                entidad_tipo="Trabajador", entidad_id=trabajador.pk,
                entidad_etiqueta=f"Trabajador {trabajador.pk}",
                despues={
                    "estado": {"estado_laboral": trabajador.estado_laboral,
                               "activo": trabajador.activo,
                               "estado_expediente": trabajador.estado_expediente},
                    "atributos": {"empresa_id": trabajador.empresa_id,
                                  "area_id": trabajador.area_id,
                                  "puesto_id": trabajador.puesto_id},
                },
                referencias={"trabajador_id": trabajador.pk,
                             "empresa_id": trabajador.empresa_id,
                             "area_id": trabajador.area_id,
                             "puesto_id": trabajador.puesto_id},
                clave_deduplicacion=f"rrhh:trabajador:importado:{trabajador.clave_importacion}",
            )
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
