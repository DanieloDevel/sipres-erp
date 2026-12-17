from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.utils import timezone
from .plantillas_seguras_service import abrir_plantilla_segura, renderizar_plantilla

from apps.recursos_humanos.models import PlantillaDocumento, ConstanciaLaboral
from .plantillas_service import empresa_del_trabajador, obtener_plantilla_para_empresa


def obtener_mes_en_espanol(numero_mes):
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

    return meses.get(numero_mes, '')


def formatear_fecha_larga(fecha):
    if not fecha:
        return ''

    return f'{fecha.day} de {obtener_mes_en_espanol(fecha.month)} de {fecha.year}'


def obtener_plantilla_constancia(constancia):
    return obtener_plantilla_para_empresa(
        tipo_documento=PlantillaDocumento.TipoDocumento.CONSTANCIA_LABORAL,
        empresa=empresa_del_trabajador(constancia.trabajador),
        plantilla=constancia.plantilla if constancia.plantilla_id else None,
    )


def obtener_verbo_laboral(trabajador):
    estados_no_activos = [
        'BAJA',
        'INACTIVO',
        'FINIQUITADO',
        'TERMINADO',
    ]

    if trabajador.estado_laboral in estados_no_activos:
        return 'laboró'

    return 'labora'


def obtener_texto_periodo_laboral(trabajador, fecha_emision):
    fecha_ingreso = formatear_fecha_larga(trabajador.fecha_ingreso)

    estados_no_activos = [
        'BAJA',
        'INACTIVO',
        'FINIQUITADO',
        'TERMINADO',
    ]

    if trabajador.estado_laboral in estados_no_activos:
        fecha_fin = trabajador.fecha_baja or fecha_emision
        return f'desde el pasado {fecha_ingreso} al {formatear_fecha_larga(fecha_fin)}'

    return f'desde el pasado {fecha_ingreso} a la fecha'

def construir_contexto_constancia(constancia):
    trabajador = constancia.trabajador
    empresa = empresa_del_trabajador(trabajador)

    return {
        'empresa_firma': (empresa.lugar_firma or '').upper(),
        'empresa_razon_social': (empresa.razon_social or empresa.nombre_comercial).upper(),
        'empresa_rfc': (empresa.rfc or '').upper(),
        'empresa_domicilio': (empresa.domicilio_fiscal or '').upper(),
        'representante_nombre': (empresa.representante_legal or '').upper(),

        'fecha_emision_larga': formatear_fecha_larga(constancia.fecha_emision).upper(),

        'destinatario': (constancia.destinatario or 'A QUIEN CORRESPONDA').upper(),

        'trabajador_nombre_completo': trabajador.nombre_completo.upper(),
        'verbo_laboral': obtener_verbo_laboral(trabajador).upper(),
        'trabajador_area': trabajador.area.nombre.upper() if trabajador.area else '',
        'trabajador_puesto': trabajador.puesto.nombre.upper() if trabajador.puesto else '',
        'trabajador_fecha_ingreso_larga': formatear_fecha_larga(trabajador.fecha_ingreso).upper(),
        'texto_periodo_laboral': obtener_texto_periodo_laboral(trabajador, constancia.fecha_emision).upper(),
        'trabajador_jornada': (trabajador.jornada_horas or '').upper(),
        'trabajador_curp': (trabajador.curp or '').upper(),
        'trabajador_rfc': (trabajador.rfc or '').upper(),
        'trabajador_nss': (trabajador.nss or '').upper(),

        'motivo': (constancia.motivo or '').upper(),
        'observaciones': (constancia.observaciones or '').upper(),
    }


def generar_constancia_docx(constancia: ConstanciaLaboral):
    plantilla = obtener_plantilla_constancia(constancia)

    if not plantilla.archivo:
        raise ValueError('La plantilla de constancia laboral no tiene archivo asociado.')

    documento = abrir_plantilla_segura(plantilla.archivo)

    contexto = construir_contexto_constancia(constancia)
    renderizar_plantilla(documento, contexto)

    output_dir = Path(settings.MEDIA_ROOT) / 'recursos_humanos' / 'constancias' / 'generadas'
    output_dir.mkdir(parents=True, exist_ok=True)

    nombre_archivo = (
        f'constancia_{constancia.id}_'
        f'{constancia.trabajador.id}_'
        f'{timezone.now().strftime("%Y%m%d_%H%M%S")}.docx'
    )

    output_path = output_dir / nombre_archivo
    documento.save(output_path)

    with open(output_path, 'rb') as archivo:
        constancia.documento_generado.save(nombre_archivo, File(archivo), save=False)

    if not constancia.plantilla:
        constancia.plantilla = plantilla

    if constancia.estado == ConstanciaLaboral.EstadoConstancia.BORRADOR:
        constancia.estado = ConstanciaLaboral.EstadoConstancia.GENERADA

    constancia.save()

    return constancia
