from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.utils import timezone
from docx.shared import Cm
from docxtpl import DocxTemplate, InlineImage

from apps.recursos_humanos.models import PlantillaDocumento, ResguardoTrabajador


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


def construir_articulos_resguardados(resguardo):
    lineas = []

    for detalle in resguardo.detalles.all():
        partes = []

        if detalle.cantidad:
            cantidad = int(detalle.cantidad) if detalle.cantidad == int(detalle.cantidad) else detalle.cantidad
            partes.append(str(cantidad))

        if detalle.nombre_articulo:
            partes.append(detalle.nombre_articulo)

        if detalle.talla:
            partes.append(f'Talla {detalle.talla}')

        if detalle.color:
            partes.append(f'Color {detalle.color}')

        if detalle.marca:
            partes.append(f'Marca {detalle.marca}')

        if detalle.modelo:
            partes.append(f'Modelo {detalle.modelo}')

        if detalle.numero_serie:
            partes.append(f'Serie {detalle.numero_serie}')

        if detalle.descripcion:
            partes.append(detalle.descripcion)

        if partes:
            lineas.append('- ' + ' '.join(partes))

    return '\n'.join(lineas)


def obtener_plantilla_resguardo(resguardo):
    if resguardo.plantilla:
        return resguardo.plantilla

    plantilla = PlantillaDocumento.objects.filter(
        tipo_documento=PlantillaDocumento.TipoDocumento.RESGUARDO,
        activa=True,
        es_predeterminada=True
    ).first()

    if not plantilla:
        plantilla = PlantillaDocumento.objects.filter(
            tipo_documento=PlantillaDocumento.TipoDocumento.RESGUARDO,
            activa=True
        ).first()

    if not plantilla:
        raise ValueError('No existe una plantilla activa de tipo Resguardo.')

    return plantilla


def obtener_imagen_inline(documento, imagen_field):
    if not imagen_field:
        return ''

    try:
        return InlineImage(documento, imagen_field.path, width=Cm(9))
    except Exception:
        return ''


def construir_contexto_resguardo(resguardo, documento):
    trabajador = resguardo.trabajador
    fecha = resguardo.fecha_entrega

    return {
        'empresa_firma': 'Xalapa, Ver',
        'empresa_razon_social': 'GRUPO DESARROLLADOR DE SISTEMAS EN REDES DE VOZ Y DATOS, S.A. DE C.V.',

        'fecha_resguardo_dia': fecha.day,
        'fecha_resguardo_mes': obtener_mes_en_espanol(fecha.month),
        'fecha_resguardo_anio': fecha.year,

        'responsable_entrega': resguardo.responsable_entrega or '',
        'trabajador_nombre_completo': trabajador.nombre_completo,
        'trabajador_domicilio': trabajador.domicilio or '',

        'articulos_resguardados': construir_articulos_resguardados(resguardo),

        'evidencia_fotografica_1': obtener_imagen_inline(documento, resguardo.evidencia_fotografica_1),
        'evidencia_fotografica_2': obtener_imagen_inline(documento, resguardo.evidencia_fotografica_2),
        'evidencia_fotografica_3': obtener_imagen_inline(documento, resguardo.evidencia_fotografica_3),
    }


def generar_resguardo_docx(resguardo: ResguardoTrabajador):
    plantilla = obtener_plantilla_resguardo(resguardo)

    if not plantilla.archivo:
        raise ValueError('La plantilla de resguardo no tiene archivo asociado.')

    documento = DocxTemplate(plantilla.archivo.path)

    contexto = construir_contexto_resguardo(resguardo, documento)
    documento.render(contexto)

    output_dir = Path(settings.MEDIA_ROOT) / 'recursos_humanos' / 'resguardos' / 'generados'
    output_dir.mkdir(parents=True, exist_ok=True)

    nombre_archivo = (
        f'resguardo_{resguardo.id}_'
        f'{resguardo.trabajador.id}_'
        f'{timezone.now().strftime("%Y%m%d_%H%M%S")}.docx'
    )

    output_path = output_dir / nombre_archivo
    documento.save(output_path)

    with open(output_path, 'rb') as archivo:
        resguardo.documento_generado.save(nombre_archivo, File(archivo), save=False)

    if not resguardo.plantilla:
        resguardo.plantilla = plantilla

    if resguardo.estado == ResguardoTrabajador.EstadoResguardo.BORRADOR:
        resguardo.estado = ResguardoTrabajador.EstadoResguardo.GENERADO

    resguardo.save()

    return resguardo