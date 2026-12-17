from pathlib import Path
from io import BytesIO

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File
from django.utils import timezone
from docx.shared import Cm
from docxtpl import InlineImage
from .plantillas_seguras_service import abrir_plantilla_segura, renderizar_plantilla
from PIL import Image, ImageOps

from apps.recursos_humanos.models import (
    AsignacionDetalleResguardoColectivo,
    DetalleResguardoColectivo,
    PlantillaDocumento,
    ResguardoColectivo,
)
from .plantillas_service import obtener_plantilla_para_empresa
from .resguardos_service import obtener_mes_en_espanol


def _cantidad_formateada(cantidad):
    return str(int(cantidad)) if cantidad == int(cantidad) else str(cantidad)


def tipo_plantilla_resguardo_colectivo(resguardo):
    if resguardo.modalidad_uso == ResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL:
        return PlantillaDocumento.TipoDocumento.RESGUARDO_COLECTIVO_INDIVIDUAL
    return PlantillaDocumento.TipoDocumento.RESGUARDO_COLECTIVO_COMPARTIDO


def _imagen_ajustada(documento, campo_archivo, *, max_ancho_cm, max_alto_cm):
    if not campo_archivo:
        return ''
    try:
        with Image.open(campo_archivo.path) as imagen:
            ancho_px, alto_px = imagen.size
        proporcion = ancho_px / max(alto_px, 1)
        if proporcion >= max_ancho_cm / max_alto_cm:
            return InlineImage(documento, campo_archivo.path, width=Cm(max_ancho_cm))
        return InlineImage(documento, campo_archivo.path, height=Cm(max_alto_cm))
    except (OSError, ValueError):
        return InlineImage(documento, campo_archivo.path, width=Cm(max_ancho_cm))


def _mosaico_asignaciones(documento, asignaciones):
    asignaciones_con_foto = [
        asignacion for asignacion in asignaciones if asignacion.evidencia_entrega
    ]
    if not asignaciones_con_foto:
        return ''

    columnas = min(5, len(asignaciones_con_foto))
    filas = (len(asignaciones_con_foto) + columnas - 1) // columnas
    ancho_celda, alto_celda, separacion = 360, 260, 18
    lienzo = Image.new(
        'RGB',
        (
            columnas * ancho_celda + (columnas - 1) * separacion,
            filas * alto_celda + (filas - 1) * separacion,
        ),
        'white',
    )
    for indice, asignacion in enumerate(asignaciones_con_foto):
        with Image.open(asignacion.evidencia_entrega.path) as original:
            imagen = ImageOps.exif_transpose(original).convert('RGB')
            imagen.thumbnail((ancho_celda, alto_celda), Image.Resampling.LANCZOS)
        columna, fila = indice % columnas, indice // columnas
        x = columna * (ancho_celda + separacion) + (ancho_celda - imagen.width) // 2
        y = fila * (alto_celda + separacion) + (alto_celda - imagen.height) // 2
        lienzo.paste(imagen, (x, y))

    archivo = BytesIO()
    lienzo.save(archivo, format='PNG', optimize=True)
    archivo.seek(0)
    return InlineImage(documento, archivo, width=Cm(13))


def _caracteristicas_articulo(detalle):
    if (
        detalle.modalidad_uso
        == DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL
    ):
        partidas = []
        asignaciones = detalle.asignaciones.select_related('participante').filter(
            asignacion_origen__isnull=True
        ).exclude(
            estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.CANCELADA
        ).order_by('participante__orden', 'pk')
        for asignacion in asignaciones:
            datos = []
            if asignacion.identificador:
                datos.append(f'IDENTIFICADOR {asignacion.identificador}')
            for etiqueta, valor in (
                ('TALLA', asignacion.talla),
                ('COLOR', asignacion.color),
                ('MARCA', asignacion.marca),
                ('MODELO', asignacion.modelo),
                ('SERIE', asignacion.numero_serie),
            ):
                if valor:
                    datos.append(f'{etiqueta} {valor}')
            if asignacion.descripcion:
                datos.append(asignacion.descripcion)
            resumen = ' · '.join(datos) or 'SIN CARACTERÍSTICAS ADICIONALES'
            partidas.append(
                f'{asignacion.participante.nombre_snapshot}: '
                f'{_cantidad_formateada(asignacion.cantidad)} PZA(S) · {resumen}'
            )
        return '\n'.join(partidas)

    datos = []
    for etiqueta, valor in (
        ('TALLA', detalle.talla),
        ('COLOR', detalle.color),
        ('MARCA', detalle.marca),
        ('MODELO', detalle.modelo),
        ('SERIE', detalle.numero_serie),
    ):
        if valor:
            datos.append(f'{etiqueta} {valor}')
    if detalle.descripcion:
        datos.append(detalle.descripcion)
    return '\n'.join(datos)


def validar_resguardo_colectivo_generable(resguardo):
    if resguardo.estado != ResguardoColectivo.EstadoResguardo.BORRADOR:
        raise ValidationError('Solo puede generarse un resguardo colectivo en borrador.')
    if not resguardo.participantes.exists():
        raise ValidationError('Agrega al menos un participante.')
    detalles = list(resguardo.detalles.prefetch_related('asignaciones'))
    if not detalles:
        raise ValidationError('Agrega al menos un artículo.')
    for detalle in detalles:
        if detalle.tipo_control == 'POR_CLASIFICAR':
            raise ValidationError(f'Clasifica el artículo "{detalle.nombre_articulo}".')
        if detalle.modalidad_uso == DetalleResguardoColectivo.ModalidadUso.ASIGNACION_INDIVIDUAL:
            total = sum(
                asignacion.cantidad
                for asignacion in detalle.asignaciones.all()
                if asignacion.estado != AsignacionDetalleResguardoColectivo.EstadoAsignacion.CANCELADA
                and asignacion.asignacion_origen_id is None
            )
            if total != detalle.cantidad:
                raise ValidationError(
                    f'Distribuye completamente "{detalle.nombre_articulo}". '
                    f'Asignado: {total} de {detalle.cantidad}.'
                )
    return detalles


def generar_resguardo_colectivo_docx(resguardo):
    detalles = validar_resguardo_colectivo_generable(resguardo)
    tipo_plantilla = tipo_plantilla_resguardo_colectivo(resguardo)
    plantilla_explicita = resguardo.plantilla if (
        resguardo.plantilla_id and resguardo.plantilla.tipo_documento == tipo_plantilla
    ) else None
    plantilla = obtener_plantilla_para_empresa(
        tipo_documento=tipo_plantilla,
        empresa=resguardo.empresa,
        plantilla=plantilla_explicita,
    )
    documento = abrir_plantilla_segura(plantilla.archivo)
    fecha = resguardo.fecha_entrega
    imagen_general = ''
    detalle_principal = detalles[0]
    asignaciones_iniciales = list(
        detalle_principal.asignaciones.exclude(
            estado=AsignacionDetalleResguardoColectivo.EstadoAsignacion.CANCELADA
        ).filter(asignacion_origen__isnull=True).order_by('participante__orden', 'pk')
    )
    mosaico_asignaciones = _mosaico_asignaciones(documento, asignaciones_iniciales)
    if (
        detalle_principal.modalidad_uso
        == DetalleResguardoColectivo.ModalidadUso.USO_COMPARTIDO
        and detalle_principal.evidencia_entrega
    ):
        imagen_general = _imagen_ajustada(
            documento,
            detalle_principal.evidencia_entrega,
            max_ancho_cm=12,
            max_alto_cm=4.5,
        )
    articulo = {
        'cantidad_formateada': _cantidad_formateada(detalle_principal.cantidad),
        'unidad': 'PZA' if detalle_principal.cantidad == 1 else 'PZAS',
        'nombre': detalle_principal.nombre_articulo,
        'caracteristicas': _caracteristicas_articulo(detalle_principal),
    }
    contexto = {
        'lugar_entrega': resguardo.empresa.lugar_firma or '',
        'fecha_entrega_texto': (
            f'{fecha.day} de {obtener_mes_en_espanol(fecha.month)} del {fecha.year}'
        ),
        'imagen_general': imagen_general,
        'empresa_razon_social': (
            resguardo.empresa.razon_social or resguardo.empresa.nombre_comercial
        ),
        'nombre_grupo': resguardo.nombre_colectivo,
        'responsable_entrega': resguardo.responsable_entrega or '',
        'articulo': articulo,
        'articulos': [
            {
                'cantidad_formateada': _cantidad_formateada(detalle.cantidad),
                'unidad': 'PZA' if detalle.cantidad == 1 else 'PZAS',
                'nombre': detalle.nombre_articulo,
                'caracteristicas': _caracteristicas_articulo(detalle),
            }
            for detalle in detalles
        ],
        # La plantilla conserva su ciclo, pero recibe un único mosaico para evitar
        # que Word envíe fotos a otra línea o desplace el membrete.
        'asignaciones': [{'imagen': mosaico_asignaciones}] if mosaico_asignaciones else [],
        'participantes': [
            {
                'numero': numero,
                'nombre': participante.nombre_snapshot,
                'asignaciones': [
                    {
                        'identificador': asignacion.identificador,
                        'cantidad_formateada': _cantidad_formateada(asignacion.cantidad),
                        'talla': asignacion.talla,
                        'color': asignacion.color,
                        'marca': asignacion.marca,
                        'modelo': asignacion.modelo,
                        'numero_serie': asignacion.numero_serie,
                        'descripcion': asignacion.descripcion,
                        'imagen': InlineImage(
                            documento,
                            asignacion.evidencia_entrega.path,
                            width=Cm(6),
                        ) if asignacion.evidencia_entrega else '',
                    }
                    for asignacion in participante.asignaciones.all()
                    if asignacion.detalle.resguardo_id == resguardo.pk
                    and asignacion.asignacion_origen_id is None
                ],
            }
            for numero, participante in enumerate(
                resguardo.participantes.prefetch_related(
                    'asignaciones__detalle'
                ).order_by('orden', 'pk'),
                start=1,
            )
        ],
    }
    renderizar_plantilla(documento, contexto)
    output_dir = Path(settings.MEDIA_ROOT) / 'recursos_humanos' / 'resguardos_colectivos' / 'generados'
    output_dir.mkdir(parents=True, exist_ok=True)
    nombre = f'resguardo_colectivo_{resguardo.pk}_{timezone.now():%Y%m%d_%H%M%S}.docx'
    output_path = output_dir / nombre
    documento.save(output_path)
    with output_path.open('rb') as archivo:
        resguardo.documento_generado.save(nombre, File(archivo), save=False)
    resguardo.plantilla = plantilla
    resguardo.estado = ResguardoColectivo.EstadoResguardo.GENERADO
    resguardo.save(update_fields=['documento_generado', 'plantilla', 'estado', 'actualizado_en'])
    return resguardo
