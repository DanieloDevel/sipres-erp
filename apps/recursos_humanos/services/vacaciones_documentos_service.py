from io import BytesIO

from django.core.files.base import ContentFile
from django.utils import timezone

from docx import Document

from apps.recursos_humanos.models import (
    PlantillaDocumento,
    SolicitudVacaciones,
)
from .plantillas_service import empresa_del_trabajador, obtener_plantilla_para_empresa


def formatear_fecha_larga(fecha):
    if not fecha:
        return 'N/A'

    meses = {
        1: 'enero',
        2: 'febrero',
        3: 'marzo',
        4: 'abril',
        5: 'mayo',
        6: 'junio',
        7: 'julio',
        8: 'agosto',
        9: 'septiembre',
        10: 'octubre',
        11: 'noviembre',
        12: 'diciembre',
    }

    return f'{fecha.day} de {meses[fecha.month]} del {fecha.year}'


def numero_a_texto_dias(dias):
    try:
        dias_int = int(dias)
    except (TypeError, ValueError):
        return f'{dias} DÍAS'

    mapa = {
        1: 'UN DÍA',
        2: 'DOS DÍAS',
        3: 'TRES DÍAS',
        4: 'CUATRO DÍAS',
        5: 'CINCO DÍAS',
        6: 'SEIS DÍAS',
        7: 'SIETE DÍAS',
        8: 'OCHO DÍAS',
        9: 'NUEVE DÍAS',
        10: 'DIEZ DÍAS',
        11: 'ONCE DÍAS',
        12: 'DOCE DÍAS',
        13: 'TRECE DÍAS',
        14: 'CATORCE DÍAS',
        15: 'QUINCE DÍAS',
        16: 'DIECISÉIS DÍAS',
        17: 'DIECISIETE DÍAS',
        18: 'DIECIOCHO DÍAS',
        19: 'DIECINUEVE DÍAS',
        20: 'VEINTE DÍAS',
        21: 'VEINTIÚN DÍAS',
        22: 'VEINTIDÓS DÍAS',
        23: 'VEINTITRÉS DÍAS',
        24: 'VEINTICUATRO DÍAS',
        25: 'VEINTICINCO DÍAS',
        26: 'VEINTISÉIS DÍAS',
        27: 'VEINTISIETE DÍAS',
        28: 'VEINTIOCHO DÍAS',
        29: 'VEINTINUEVE DÍAS',
        30: 'TREINTA DÍAS',
    }

    return mapa.get(dias_int, f'{dias_int} DÍAS')


def reemplazar_texto_en_parrafo(parrafo, variables):
    """
    Reemplaza variables tipo {{variable}} dentro de un párrafo.

    Nota:
    Si Word parte una variable en varios runs, este método reconstruye el texto del párrafo.
    Es más estable para plantillas sencillas.
    """

    texto_original = ''.join(run.text for run in parrafo.runs)

    if not texto_original:
        return

    marcadores = {
        f'{{{{{clave}}}}}': str(valor)
        for clave, valor in variables.items()
    }

    if not any(marcador in texto_original for marcador in marcadores):
        return

    for run in parrafo.runs:
        for marcador, valor in marcadores.items():
            run.text = run.text.replace(marcador, valor)

    texto_intermedio = ''.join(run.text for run in parrafo.runs)
    if not any(marcador in texto_intermedio for marcador in marcadores):
        return

    texto_nuevo = texto_intermedio
    for marcador, valor in marcadores.items():
        texto_nuevo = texto_nuevo.replace(marcador, valor)

    for run in parrafo.runs:
        run.text = ''

    if parrafo.runs:
        parrafo.runs[0].text = texto_nuevo
    else:
        parrafo.add_run(texto_nuevo)


def reemplazar_variables_docx(documento, variables):
    for parrafo in documento.paragraphs:
        reemplazar_texto_en_parrafo(parrafo, variables)

    for tabla in documento.tables:
        for fila in tabla.rows:
            for celda in fila.cells:
                for parrafo in celda.paragraphs:
                    reemplazar_texto_en_parrafo(parrafo, variables)

    for seccion in documento.sections:
        for parrafo in seccion.header.paragraphs:
            reemplazar_texto_en_parrafo(parrafo, variables)

        for tabla in seccion.header.tables:
            for fila in tabla.rows:
                for celda in fila.cells:
                    for parrafo in celda.paragraphs:
                        reemplazar_texto_en_parrafo(parrafo, variables)

        for parrafo in seccion.footer.paragraphs:
            reemplazar_texto_en_parrafo(parrafo, variables)

        for tabla in seccion.footer.tables:
            for fila in tabla.rows:
                for celda in fila.cells:
                    for parrafo in celda.paragraphs:
                        reemplazar_texto_en_parrafo(parrafo, variables)


def obtener_plantilla_vacaciones(trabajador):
    return obtener_plantilla_para_empresa(
        tipo_documento=PlantillaDocumento.TipoDocumento.CARTA_VACACIONES,
        empresa=empresa_del_trabajador(trabajador),
    )


def generar_documento_vacaciones_docx(solicitud):
    if solicitud.estado != SolicitudVacaciones.EstadoSolicitud.APROBADA:
        raise ValueError('Solo se puede generar documento para solicitudes aprobadas.')

    trabajador = solicitud.trabajador
    plantilla = obtener_plantilla_vacaciones(trabajador)
    empresa_obj = empresa_del_trabajador(trabajador)

    empresa_nombre = empresa_obj.razon_social or empresa_obj.nombre_comercial

    autorizado_por = 'N/A'

    if solicitud.autorizado_por:
        autorizado_por = (
            solicitud.autorizado_por.get_full_name()
            or solicitud.autorizado_por.username
        )

    if solicitud.fecha_inicio == solicitud.fecha_fin:
        periodo_vacaciones = formatear_fecha_larga(solicitud.fecha_inicio).upper()
    else:
        periodo_vacaciones = (
            f'DEL {formatear_fecha_larga(solicitud.fecha_inicio).upper()} '
            f'AL {formatear_fecha_larga(solicitud.fecha_fin).upper()}'
        )

    variables = {
        'fecha_documento': formatear_fecha_larga(timezone.localdate()),
        'director_general': empresa_obj.representante_legal or '',
        'empresa': empresa_nombre.upper(),
        'trabajador_nombre': trabajador.nombre_completo.upper(),
        'trabajador_puesto': trabajador.puesto.nombre.upper() if trabajador.puesto else 'N/A',
        'trabajador_area': trabajador.area.nombre.upper() if trabajador.area else 'N/A',
        'fecha_ingreso': formatear_fecha_larga(trabajador.fecha_ingreso).upper() if trabajador.fecha_ingreso else 'N/A',
        'dias_texto': numero_a_texto_dias(solicitud.dias_solicitados),
        'dias_numero': solicitud.dias_solicitados,
        'periodo_vacaciones': periodo_vacaciones,
        'fecha_inicio': formatear_fecha_larga(solicitud.fecha_inicio).upper(),
        'fecha_fin': formatear_fecha_larga(solicitud.fecha_fin).upper(),
        'fecha_reintegro': formatear_fecha_larga(solicitud.fecha_reintegro).upper() if solicitud.fecha_reintegro else 'N/A',
        'fecha_autorizacion': formatear_fecha_larga(solicitud.fecha_autorizacion).upper() if solicitud.fecha_autorizacion else '____/____/______',
        'autorizado_por': autorizado_por.upper(),
        'observacion_direccion': solicitud.observacion_direccion or '',
        'periodo_anual_inicio': formatear_fecha_larga(solicitud.periodo_anual_inicio).upper() if solicitud.periodo_anual_inicio else 'N/A',
        'periodo_anual_fin': formatear_fecha_larga(solicitud.periodo_anual_fin).upper() if solicitud.periodo_anual_fin else 'N/A',
        'dias_disponibles': solicitud.dias_disponibles_al_solicitar,
        'dias_usados': solicitud.dias_usados_al_solicitar,
        'dias_restantes': solicitud.dias_restantes_al_solicitar,
    }

    documento = Document(plantilla.archivo.path)
    reemplazar_variables_docx(documento, variables)

    buffer = BytesIO()
    documento.save(buffer)
    buffer.seek(0)

    nombre_archivo = (
        f'solicitud_vacaciones_{solicitud.id}_'
        f'{trabajador.nombre_completo.replace(" ", "_")}.docx'
    )

    solicitud.documento_generado.save(
        nombre_archivo,
        ContentFile(buffer.getvalue()),
        save=False
    )

    solicitud.save(update_fields=['documento_generado', 'actualizado_en'])

    return solicitud
