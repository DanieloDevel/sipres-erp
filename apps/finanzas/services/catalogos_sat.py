"""Staging, validación y promoción controlada de catálogos oficiales SAT."""

import csv
import hashlib
import io
import re
import unicodedata
import tempfile
import zipfile
from itertools import islice
from contextlib import closing
from xml.etree.ElementTree import ParseError
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.core.files import File
from django.utils import timezone

from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.ventas.models import ClaveSAT, UnidadSAT

from ..models import LoteCatalogoSAT, RegistroCatalogoSATStaging
from . import auditoria  # noqa: F401: registra contratos estrictos
from .emisores import puede_administrar_configuracion


def _exigir_permiso(actor):
    if not puede_administrar_configuracion(actor):
        raise PermissionDenied(
            "Solo la administración fiscal autorizada puede gestionar catálogos SAT."
        )


def _normalizar_cabecera(valor):
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")


def _fecha(valor):
    if valor in (None, ""):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def _es_origen_oficial(url):
    parsed = urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "sat.gob.mx" or host.endswith(".sat.gob.mx"))


MAX_ARCHIVO = 16 * 1024 * 1024
MAX_DESCOMPRIMIDO = 128 * 1024 * 1024
MAX_FILAS = 100_000
MAX_COLUMNAS = 64
MAX_ENTRADAS_ZIP = 1024
MAX_CELDA = 8192
TAM_LOTE = 1000


def validar_archivo_sat(archivo):
    if Path(archivo.name).suffix.lower() not in {".xlsx", ".xlsm", ".csv", ".txt"}:
        raise ValidationError("Carga un archivo XLSX, XLSM, CSV o TXT.")
    if getattr(archivo, "size", 0) > MAX_ARCHIVO:
        raise ValidationError("El archivo supera el límite de 16 MiB.")


def _filas_csv(contenido):
    contenido.seek(0)
    texto = io.TextIOWrapper(contenido, encoding="utf-8-sig", errors="strict", newline="")
    try:
        muestra = texto.read(8192)
        texto.seek(0)
        try:
            dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t|")
        except csv.Error:
            dialecto = csv.excel
        yield from csv.reader(texto, dialect=dialecto, strict=True)
    finally:
        texto.detach()


def _filas_xlsx(contenido, tipo):
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    contenido.seek(0)
    with zipfile.ZipFile(contenido) as paquete:
        entradas = paquete.infolist()
        if len(entradas) > MAX_ENTRADAS_ZIP or sum(e.file_size for e in entradas) > MAX_DESCOMPRIMIDO:
            raise ValidationError("El XLSX excede los límites de expansión.")
        if len({e.filename for e in entradas}) != len(entradas) or any(e.flag_bits & 1 for e in entradas):
            raise ValidationError("El XLSX contiene entradas duplicadas o cifradas.")
        # Leer por bloques también verifica CRC sin extraer archivos al disco.
        total = 0
        for entrada in entradas:
            with paquete.open(entrada) as flujo:
                while bloque := flujo.read(65536):
                    total += len(bloque)
                    if total > MAX_DESCOMPRIMIDO:
                        raise ValidationError("El XLSX excede los límites de expansión.")
    contenido.seek(0)
    try:
        libro = load_workbook(contenido, read_only=True, data_only=True, keep_links=False)
    except InvalidFileException as exc:
        raise ValidationError("El archivo Excel no es válido.") from exc
    try:
        esperado = "c_ClaveProdServ" if tipo == LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV else "c_ClaveUnidad"
        hoja = libro[esperado] if esperado in libro.sheetnames else libro.active
        if hoja is None or not hasattr(hoja, "iter_rows"):
            raise ValidationError("El Excel no contiene una hoja de datos.")
        if (hoja.max_column or 0) > MAX_COLUMNAS or (hoja.max_row or 0) > MAX_FILAS:
            raise ValidationError("La hoja supera los límites de filas o columnas.")
        # No confiar en dimensiones declaradas: comprobar filas reales.
        hoja.reset_dimensions()
        yield from hoja.iter_rows(values_only=True)
    finally:
        libro.close()


def _filas_limitadas(filas):
    for numero, fila in enumerate(filas, 1):
        if numero > MAX_FILAS or len(fila) > MAX_COLUMNAS:
            raise ValidationError("El catálogo supera los límites de filas o columnas.")
        if any(isinstance(celda, str) and len(celda) > MAX_CELDA for celda in fila):
            raise ValidationError("El catálogo contiene una celda demasiado extensa.")
        yield numero, fila


def _extraer_registros(contenido, nombre, tipo):
    extension = Path(nombre).suffix.lower()
    lector = _filas_xlsx(contenido, tipo) if extension in {".xlsx", ".xlsm"} else _filas_csv(contenido)
    with closing(lector):
        filas = _filas_limitadas(lector)
        aliases_clave = {"c_claveprodserv", "claveprodserv", "clave", "c_claveunidad", "claveunidad"}
        aliases_desc = {"descripcion", "nombre", "descripcion_de_la_clave", "texto"}
        aliases_inicio = {"fecha_inicio_de_vigencia", "fecha_inicio_vigencia", "inicio_vigencia", "fechainiciovigencia"}
        aliases_fin = {"fecha_fin_de_vigencia", "fecha_fin_vigencia", "fin_vigencia", "fechafinvigencia"}
        cabecera = None
        for _, fila in islice(filas, 30):
            normalizada = [_normalizar_cabecera(valor) for valor in fila]
            if aliases_clave.intersection(normalizada) and aliases_desc.intersection(normalizada):
                cabecera = normalizada
                break
        if cabecera is None:
            raise ValidationError(
                "No se localizaron las columnas oficiales de clave y descripción."
            )

        def posicion(aliases):
            return next((cabecera.index(item) for item in aliases if item in cabecera), None)

        pos_clave = posicion(aliases_clave)
        pos_desc = posicion(aliases_desc)
        pos_inicio = posicion(aliases_inicio)
        pos_fin = posicion(aliases_fin)
        patron = re.compile(r"^\d{8}$") if tipo == LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV else re.compile(r"^[A-Z0-9]{1,3}$")
        cantidad = 0
        for numero_fila, fila in filas:
            def celda(posicion):
                return fila[posicion] if posicion is not None and posicion < len(fila) else None

            valor_clave = celda(pos_clave)
            clave = ("" if valor_clave is None else str(valor_clave)).strip().upper()
            # Excel puede entregar claves numericas como 12345678.0.
            if isinstance(valor_clave, (float, int)) and not isinstance(valor_clave, bool):
                if float(valor_clave).is_integer():
                    clave = str(int(valor_clave))
            valor_descripcion = celda(pos_desc)
            descripcion = " ".join(("" if valor_descripcion is None else str(valor_descripcion)).split())
            if not clave and not descripcion:
                continue
            errores = []
            if not patron.fullmatch(clave):
                errores.append("CLAVE_INVALIDA")
            if not descripcion:
                errores.append("DESCRIPCION_VACIA")
            valor_inicio, valor_fin = celda(pos_inicio), celda(pos_fin)
            inicio = _fecha(valor_inicio)
            fin = _fecha(valor_fin)
            if valor_inicio is not None and str(valor_inicio).strip() and inicio is None:
                errores.append("FECHA_INICIO_INVALIDA")
            if valor_fin is not None and str(valor_fin).strip() and fin is None:
                errores.append("FECHA_FIN_INVALIDA")
            if inicio and fin and fin < inicio:
                errores.append("VIGENCIA_INVALIDA")
            if len(clave) > 20:
                raise ValidationError("Una clave supera la longitud máxima de almacenamiento.")
            cantidad += 1
            yield {
                "numero_fila": numero_fila,
                "clave": clave,
                "descripcion": descripcion,
                "fecha_inicio_vigencia": inicio,
                "fecha_fin_vigencia": fin,
                "valido": not errores,
                "errores": errores,
            }
        if not cantidad:
            raise ValidationError("El archivo no contiene registros de catálogo.")


def _auditar(accion, actor, lote, *, reporte=None):
    reporte = dict(reporte or {})
    promocion = dict(reporte.get("promocion") or {})
    registrar_evento_operativo(
        modulo="FINANZAS", accion=accion, resultado="EXITOSO",
        descripcion=accion.replace("_", " ").title(), actor=actor,
        entidad_tipo="finanzas.LoteCatalogoSAT", entidad_id=str(lote.pk),
        entidad_etiqueta=str(lote), antes={},
        despues={"estado": {"estado": lote.estado}},
        referencias={"lote_sat_id": lote.pk, "sha256": lote.sha256},
        metadatos={
            "tipo": lote.tipo,
            "version": lote.version_fuente,
            "total": reporte.get("total", reporte.get("filas_cargadas")),
            "invalidos": reporte.get("invalidos"),
            "creadas_inactivas": promocion.get("creadas_inactivas"),
        },
        clave_deduplicacion=f"finanzas:lote-sat:{lote.pk}:{accion.lower()}",
    )


def cargar_lote(*, actor, tipo, archivo, origen_url, version_fuente, fecha_publicacion):
    _exigir_permiso(actor)
    if tipo not in LoteCatalogoSAT.Tipo.values:
        raise ValidationError("Tipo de catálogo no válido.")
    if not _es_origen_oficial(origen_url):
        raise ValidationError("La procedencia debe ser una URL HTTPS oficial del dominio sat.gob.mx.")
    validar_archivo_sat(archivo)
    lote = None
    guardado = None
    try:
        with tempfile.TemporaryFile() as contenido:
            huella = hashlib.sha256()
            total_bytes = 0
            archivo.seek(0)
            while bloque := archivo.read(65536):
                total_bytes += len(bloque)
                if total_bytes > MAX_ARCHIVO:
                    raise ValidationError("El archivo supera el límite de 16 MiB.")
                huella.update(bloque)
                contenido.write(bloque)
            if not total_bytes:
                raise ValidationError("El archivo está vacío.")
            sha256 = huella.hexdigest()
            with transaction.atomic():
                if LoteCatalogoSAT.objects.filter(tipo=tipo, sha256=sha256).exists():
                    raise ValidationError("Este archivo ya fue registrado para el mismo catálogo.")
                lote = LoteCatalogoSAT.objects.create(
                    tipo=tipo, nombre_archivo=Path(archivo.name).name,
                    sha256=sha256, origen_url=origen_url,
                    version_fuente=str(version_fuente).strip(), fecha_publicacion=fecha_publicacion,
                    cargado_por=actor,
                )
                conteos = Counter()
                total = 0
                registros = _extraer_registros(contenido, archivo.name, tipo)
                try:
                    while batch := list(islice(registros, TAM_LOTE)):
                        conteos.update(r["clave"] for r in batch if r["clave"])
                        RegistroCatalogoSATStaging.objects.bulk_create(
                            [RegistroCatalogoSATStaging(lote=lote, **r) for r in batch], batch_size=TAM_LOTE,
                        )
                        total += len(batch)
                finally:
                    registros.close()
                duplicadas = [clave for clave, n in conteos.items() if n > 1]
                for i in range(0, len(duplicadas), TAM_LOTE):
                    qs = lote.registros.filter(clave__in=duplicadas[i:i + TAM_LOTE])
                    pendientes = []
                    for registro in qs.iterator(chunk_size=TAM_LOTE):
                        registro.errores = [*registro.errores, "CLAVE_DUPLICADA"]
                        registro.valido = False
                        pendientes.append(registro)
                        if len(pendientes) == TAM_LOTE:
                            RegistroCatalogoSATStaging.objects.bulk_update(pendientes, ["errores", "valido"], batch_size=TAM_LOTE)
                            pendientes.clear()
                    if pendientes:
                        RegistroCatalogoSATStaging.objects.bulk_update(pendientes, ["errores", "valido"], batch_size=TAM_LOTE)
                lote.reporte = {"filas_cargadas": total, "archivo_sha256": sha256}
                contenido.seek(0)
                lote.archivo.save(lote.nombre_archivo, File(contenido), save=False)
                guardado = lote.archivo.name
                lote.save(update_fields=("archivo", "reporte"))
                _auditar("CATALOGO_SAT_CARGADO_STAGING", actor, lote, reporte=lote.reporte)
            return lote
    except Exception as exc:
        if guardado:
            lote.archivo.storage.delete(guardado)
        if isinstance(exc, IntegrityError) and LoteCatalogoSAT.objects.filter(tipo=tipo, sha256=sha256).exists():
            raise ValidationError("Este archivo ya fue registrado para el mismo catálogo.") from exc
        if isinstance(exc, (csv.Error, UnicodeError, zipfile.BadZipFile, ParseError, SyntaxError, ValueError, KeyError, IndexError, RuntimeError, OSError)):
            raise ValidationError("No se pudo leer el catálogo: archivo dañado o formato no válido.") from exc
        raise
    finally:
        archivo.seek(0)


def _diferencias(lote):
    modelo = ClaveSAT if lote.tipo == LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV else UnidadSAT
    existentes = {item.clave: item for item in modelo.objects.all()}
    nuevos = cambios = iguales = usados = 0
    for item in lote.registros.filter(valido=True):
        actual = existentes.get(item.clave)
        if not actual:
            nuevos += 1
            continue
        if " ".join(str(actual.descripcion).split()) == item.descripcion:
            iguales += 1
        else:
            cambios += 1
        usados += int(actual.productos.exists() or actual.conceptos_prefactura.exists())
    return {"nuevos": nuevos, "cambios_descripcion": cambios, "sin_cambios": iguales,
            "claves_operativas_en_uso": usados}


@transaction.atomic
def validar_lote(*, actor, lote_id):
    _exigir_permiso(actor)
    lote = LoteCatalogoSAT.objects.select_for_update().get(pk=lote_id)
    if lote.estado != LoteCatalogoSAT.Estado.CARGADO:
        raise ValidationError("Solo un lote cargado puede validarse.")
    total = lote.registros.count()
    invalidos = lote.registros.filter(valido=False).count()
    reporte = {**dict(lote.reporte or {}), "total": total, "invalidos": invalidos,
               "validos": total - invalidos, "diferencias": _diferencias(lote)}
    lote.reporte = reporte
    lote.validado_por = actor
    lote.validado_en = timezone.now()
    lote.estado = LoteCatalogoSAT.Estado.VALIDADO
    lote.save(update_fields=("reporte", "validado_por", "validado_en", "estado"))
    _auditar("CATALOGO_SAT_VALIDADO", actor, lote, reporte=reporte)
    return lote


@transaction.atomic
def aprobar_lote(*, actor, lote_id):
    _exigir_permiso(actor)
    lote = LoteCatalogoSAT.objects.select_for_update().get(pk=lote_id)
    if lote.estado != LoteCatalogoSAT.Estado.VALIDADO:
        raise ValidationError("El lote debe estar validado antes de aprobarse.")
    if lote.registros.filter(valido=False).exists():
        raise ValidationError("Corrige el archivo de origen: el staging contiene claves inválidas o duplicadas.")
    lote.estado = LoteCatalogoSAT.Estado.APROBADO
    lote.aprobado_por = actor
    lote.aprobado_en = timezone.now()
    lote.save(update_fields=("estado", "aprobado_por", "aprobado_en"))
    _auditar("CATALOGO_SAT_APROBADO", actor, lote, reporte=lote.reporte)
    return lote


@transaction.atomic
def promover_lote_sin_activar(*, actor, lote_id):
    """Crea claves faltantes inactivas; nunca sobreescribe ni activa existentes."""
    _exigir_permiso(actor)
    lote = LoteCatalogoSAT.objects.select_for_update().get(pk=lote_id)
    if lote.estado != LoteCatalogoSAT.Estado.APROBADO:
        raise ValidationError("El lote requiere aprobación explícita antes de promoverse.")
    modelo = ClaveSAT if lote.tipo == LoteCatalogoSAT.Tipo.CLAVE_PROD_SERV else UnidadSAT
    existentes = set(modelo.objects.values_list("clave", flat=True))
    nuevos = [
        modelo(clave=item.clave, descripcion=item.descripcion, activo=False)
        for item in lote.registros.filter(valido=True)
        if item.clave not in existentes
    ]
    modelo.objects.bulk_create(nuevos, batch_size=1000)
    lote.estado = LoteCatalogoSAT.Estado.PROMOVIDO
    lote.promovido_por = actor
    lote.promovido_en = timezone.now()
    reporte = {**dict(lote.reporte or {}), "promocion": {
        "creadas_inactivas": len(nuevos),
        "existentes_no_modificadas": lote.registros.filter(valido=True).count() - len(nuevos),
        "activadas": 0,
    }}
    lote.reporte = reporte
    lote.save(update_fields=("estado", "promovido_por", "promovido_en", "reporte"))
    _auditar("CATALOGO_SAT_PROMOVIDO_SIN_ACTIVAR", actor, lote, reporte=reporte)
    return lote
