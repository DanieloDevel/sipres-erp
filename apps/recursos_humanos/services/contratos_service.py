from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File
from django.utils import timezone
from docxtpl import DocxTemplate
from jinja2 import Environment, StrictUndefined

from apps.recursos_humanos.models import ContratoTrabajador, PlantillaDocumento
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


def numero_entero_a_letras(numero):
    unidades = ['', 'UNO', 'DOS', 'TRES', 'CUATRO', 'CINCO', 'SEIS', 'SIETE', 'OCHO', 'NUEVE']
    especiales = {
        10: 'DIEZ', 11: 'ONCE', 12: 'DOCE', 13: 'TRECE', 14: 'CATORCE', 15: 'QUINCE',
        16: 'DIECISÉIS', 17: 'DIECISIETE', 18: 'DIECIOCHO', 19: 'DIECINUEVE',
        20: 'VEINTE', 21: 'VEINTIUNO', 22: 'VEINTIDÓS', 23: 'VEINTITRÉS',
        24: 'VEINTICUATRO', 25: 'VEINTICINCO', 26: 'VEINTISÉIS',
        27: 'VEINTISIETE', 28: 'VEINTIOCHO', 29: 'VEINTINUEVE',
    }
    decenas = ['', '', 'VEINTE', 'TREINTA', 'CUARENTA', 'CINCUENTA', 'SESENTA', 'SETENTA', 'OCHENTA', 'NOVENTA']
    centenas = ['', 'CIENTO', 'DOSCIENTOS', 'TRESCIENTOS', 'CUATROCIENTOS', 'QUINIENTOS', 'SEISCIENTOS', 'SETECIENTOS', 'OCHOCIENTOS', 'NOVECIENTOS']
    if numero == 0:
        return 'CERO'
    if numero == 100:
        return 'CIEN'
    if numero < 10:
        return unidades[numero]
    if numero < 30:
        return especiales[numero]
    if numero < 100:
        return decenas[numero // 10] + (f' Y {unidades[numero % 10]}' if numero % 10 else '')
    if numero < 1000:
        return centenas[numero // 100] + (f' {numero_entero_a_letras(numero % 100)}' if numero % 100 else '')
    if numero < 1_000_000:
        miles = numero // 1000
        prefijo = 'MIL' if miles == 1 else f'{numero_entero_a_letras(miles)} MIL'
        return prefijo + (f' {numero_entero_a_letras(numero % 1000)}' if numero % 1000 else '')
    raise ValueError('El monto contractual es demasiado grande para convertirlo a letras.')


def salario_a_letras(monto):
    monto = Decimal(monto).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    pesos = int(monto)
    centavos = int((monto - pesos) * 100)
    texto_pesos = numero_entero_a_letras(pesos)
    if texto_pesos.endswith('VEINTIUNO'):
        texto_pesos = f'{texto_pesos[:-9]}VEINTIÚN'
    elif texto_pesos.endswith(' Y UNO'):
        texto_pesos = f'{texto_pesos[:-6]} Y UN'
    elif texto_pesos.endswith('UNO'):
        texto_pesos = f'{texto_pesos[:-3]}UN'
    return f'{texto_pesos} PESOS {centavos:02d}/100 M.N.'


TIPO_DOCUMENTO_POR_TIPO_RELACION = {
    ContratoTrabajador.TipoRelacion.TIEMPO_INDETERMINADO:
        PlantillaDocumento.TipoDocumento.TIEMPO_INDETERMINADO,
    ContratoTrabajador.TipoRelacion.TIEMPO_DETERMINADO:
        PlantillaDocumento.TipoDocumento.TIEMPO_DETERMINADO,
    ContratoTrabajador.TipoRelacion.OBRA_DETERMINADA:
        PlantillaDocumento.TipoDocumento.OBRA_DETERMINADA,
    ContratoTrabajador.TipoRelacion.TEMPORADA:
        PlantillaDocumento.TipoDocumento.TEMPORADA,
}


def _fecha_desglosada(fecha, prefijo):
    return {
        f'{prefijo}_dia': fecha.day if fecha else '',
        f'{prefijo}_mes': obtener_mes_en_espanol(fecha.month).upper() if fecha else '',
        f'{prefijo}_anio': fecha.year if fecha else '',
    }


def construir_contexto_base_contrato(contrato):
    trabajador = contrato.trabajador
    empresa = empresa_del_trabajador(trabajador)

    return {
        # Empresa
        'empresa_razon_social': (empresa.razon_social or empresa.nombre_comercial).upper(),
        'empresa_domicilio': (empresa.domicilio_fiscal or '').upper(),
        'empresa_rfc': (empresa.rfc or '').upper(),

        # Trabajador
        'trabajador_nombre_completo': trabajador.nombre_completo.upper(),
        'trabajador_nacionalidad': (trabajador.nacionalidad or '').upper(),
        'trabajador_edad': trabajador.edad or '',
        'trabajador_sexo': trabajador.get_sexo_display().upper(),
        'trabajador_estado_civil': trabajador.get_estado_civil_display().upper() if trabajador.estado_civil else '',
        'trabajador_curp': (trabajador.curp or '').upper(),
        'trabajador_rfc': (trabajador.rfc or '').upper(),
        'trabajador_nss': (trabajador.nss or '').upper(),
        'trabajador_domicilio': (trabajador.domicilio or '').upper(),
        'trabajador_conyuge_hijos': (trabajador.conyuge_hijos or 'NO APLICA').upper(),

        # Beneficiario
        'beneficiario_nombre': (trabajador.beneficiario_nombre or '').upper(),
        'beneficiario_parentesco': (trabajador.beneficiario_parentesco or '').upper(),

        # Datos laborales
        'puesto': trabajador.puesto.nombre.upper() if trabajador.puesto else '',
        'lugar_trabajo': (trabajador.lugar_trabajo or '').upper(),
        'jornada_horas': (trabajador.jornada_horas or '').upper(),
        'salario_diario': contrato.salario_contractual_diario,
        'salario_diario_letras': salario_a_letras(contrato.salario_contractual_diario),

        # INFONAVIT
        'tiene_infonavit_texto': trabajador.tiene_infonavit_texto.upper(),

        # Firma
        'ciudad_firma': (empresa.lugar_firma or '').upper(),
        'representante_nombre': (empresa.representante_legal or '').upper(),
    }


def construir_contexto_contrato_legacy(contrato):
    """Conserva el contexto y la fecha documental usados por los DOCX legacy."""
    contexto = construir_contexto_base_contrato(contrato)
    fecha_firma = contrato.fecha_inicio or timezone.localdate()
    contexto.update({
        'fecha_firma_dia': fecha_firma.day,
        'fecha_firma_mes': obtener_mes_en_espanol(fecha_firma.month).upper(),
        'fecha_firma_anio': fecha_firma.year,
    })
    return contexto


def construir_contexto_contrato(contrato):
    """Alias histórico; no debe utilizarse para contratos del modelo nuevo."""
    return construir_contexto_contrato_legacy(contrato)


def construir_contexto_contrato_nuevo(contrato, *, fecha_generacion=None):
    if fecha_generacion is None:
        fecha_firma = timezone.localdate()
    elif hasattr(fecha_generacion, 'hour'):
        fecha_firma = timezone.localtime(fecha_generacion).date()
    else:
        fecha_firma = fecha_generacion
    contexto = construir_contexto_base_contrato(contrato)
    contexto.update({
        'tipo_relacion_codigo': contrato.tipo_relacion or '',
        'tipo_relacion_texto': (
            contrato.get_tipo_relacion_display() if contrato.tipo_relacion else ''
        ),
        'tipo_regimen_inicial_codigo': contrato.tipo_regimen_inicial or '',
        'tipo_regimen_inicial_texto': (
            contrato.get_tipo_regimen_inicial_display()
            if contrato.tipo_regimen_inicial else ''
        ),
        'incluye_periodo_prueba': (
            contrato.tipo_regimen_inicial
            == ContratoTrabajador.TipoRegimenInicial.PRUEBA
        ),
        'dias_periodo_prueba': contrato.dias_regimen_inicial or '',
        'numero_prueba': contrato.numero_prueba or '',
        'fecha_inicio': contrato.fecha_inicio.strftime('%d/%m/%Y') if contrato.fecha_inicio else '',
        'fecha_fin': contrato.fecha_fin.strftime('%d/%m/%Y') if contrato.fecha_fin else '',
        'vigencia_texto': contrato.vigencia_texto,
        'motivo_temporalidad': contrato.motivo_temporalidad or '',
        'supuesto_temporalidad': contrato.supuesto_temporalidad or '',
        'fecha_firma_dia': fecha_firma.day,
        'fecha_firma_mes': obtener_mes_en_espanol(fecha_firma.month).upper(),
        'fecha_firma_anio': fecha_firma.year,
    })
    contexto.update(_fecha_desglosada(contrato.fecha_inicio, 'fecha_inicio'))
    contexto.update(_fecha_desglosada(contrato.fecha_fin, 'fecha_fin'))
    return contexto


def obtener_plantilla_contrato_nuevo(contrato):
    if not contrato.tipo_relacion:
        raise ValidationError(
            'El contrato no tiene una modalidad contractual nueva definida.'
        )
    tipo_documento = _tipo_documento_para_borrador(
        tipo_relacion=contrato.tipo_relacion,
        etapa_codigo=_etapa_codigo_contrato(contrato),
    )
    if not tipo_documento:
        raise ValidationError('La modalidad contractual no tiene una plantilla compatible.')
    return obtener_plantilla_para_empresa(
        tipo_documento=tipo_documento,
        empresa=empresa_del_trabajador(contrato.trabajador),
        plantilla=contrato.plantilla,
    )


def _tipo_documento_para_borrador(*, tipo_relacion, etapa_codigo=None):
    if (etapa_codigo or "").startswith("PRUEBA_"):
        return PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS
    if etapa_codigo in {"ANUAL", "RENOVACION_ANUAL"}:
        return PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO
    return TIPO_DOCUMENTO_POR_TIPO_RELACION.get(tipo_relacion)


def _etapa_codigo_contrato(contrato):
    if contrato.numero_prueba in (1, 2, 3):
        return f"PRUEBA_{contrato.numero_prueba}"
    from .contratos_flujo_service import contrato_pertenece_secuencia_inicial
    if contrato_pertenece_secuencia_inicial(contrato):
        return "ANUAL"
    return None


def plantillas_compatibles_contrato_nuevo(
    *, trabajador, tipo_relacion, etapa_codigo=None
):
    tipo_documento = _tipo_documento_para_borrador(
        tipo_relacion=tipo_relacion,
        etapa_codigo=etapa_codigo,
    )
    if not trabajador or not trabajador.empresa_id or not tipo_documento:
        return PlantillaDocumento.objects.none()
    return PlantillaDocumento.objects.filter(
        empresa_id=trabajador.empresa_id,
        tipo_documento=tipo_documento,
        activa=True,
    ).order_by("nombre", "id")


def resolver_plantilla_borrador(
    *, trabajador, tipo_relacion, plantilla=None, etapa_codigo=None
):
    """Valida una selección explícita o devuelve solo la predeterminada compatible."""
    tipo_documento = _tipo_documento_para_borrador(
        tipo_relacion=tipo_relacion,
        etapa_codigo=etapa_codigo,
    )
    if not trabajador or not trabajador.empresa_id or not tipo_documento:
        if plantilla:
            raise ValidationError("La plantilla no corresponde a los datos del contrato.")
        return None
    if plantilla:
        return obtener_plantilla_para_empresa(
            tipo_documento=tipo_documento,
            empresa=empresa_del_trabajador(trabajador),
            plantilla=plantilla,
        )
    compatibles = plantillas_compatibles_contrato_nuevo(
        trabajador=trabajador,
        tipo_relacion=tipo_relacion,
        etapa_codigo=etapa_codigo,
    )
    predeterminada = compatibles.filter(es_predeterminada=True).first()
    if predeterminada:
        return predeterminada
    if compatibles.count() == 1:
        return compatibles.first()
    return None


def _renderizar_y_guardar_contrato(
    *, contrato, plantilla, contexto, nombre_tipo, variables_estrictas=False
):
    if not plantilla.archivo:
        raise ValueError('La plantilla seleccionada no tiene archivo.')

    trabajador = contrato.trabajador
    documento = DocxTemplate(plantilla.archivo.path)
    entorno_jinja = (
        Environment(undefined=StrictUndefined) if variables_estrictas else None
    )
    documento.render(contexto, jinja_env=entorno_jinja)

    output_dir = Path(settings.MEDIA_ROOT) / 'recursos_humanos' / 'contratos' / 'generados'
    output_dir.mkdir(parents=True, exist_ok=True)
    nombre_archivo = (
        f'contrato_{nombre_tipo.lower()}_'
        f'{trabajador.id}_{timezone.now().strftime("%Y%m%d_%H%M%S")}.docx'
    )
    output_path = output_dir / nombre_archivo
    documento.save(output_path)

    with open(output_path, 'rb') as archivo:
        contrato.archivo_generado.save(nombre_archivo, File(archivo), save=True)
    return contrato


def generar_contrato_docx_legacy(contrato: ContratoTrabajador):
    tipos_legacy = {
        ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS,
        ContratoTrabajador.TipoContrato.CONTRATO_1_ANIO,
    }
    if contrato.tipo_contrato not in tipos_legacy:
        raise ValidationError(
            'Este contrato pertenece al flujo nuevo y no puede usar el generador legacy.'
        )
    if contrato.salario_contractual_diario is None:
        raise ValidationError(
            'Este contrato no tiene un salario contractual histórico verificable. '
            'No puede generarse o regenerarse hasta regularizar ese dato.'
        )
    empresa = empresa_del_trabajador(contrato.trabajador)
    plantilla = obtener_plantilla_para_empresa(
        tipo_documento=(
            PlantillaDocumento.TipoDocumento.CONTRATO_PRUEBA_30_DIAS
            if contrato.tipo_contrato == ContratoTrabajador.TipoContrato.PRUEBA_30_DIAS
            else PlantillaDocumento.TipoDocumento.CONTRATO_1_ANIO
        ),
        empresa=empresa,
        plantilla=contrato.plantilla,
    )
    return _renderizar_y_guardar_contrato(
        contrato=contrato,
        plantilla=plantilla,
        contexto=construir_contexto_contrato_legacy(contrato),
        nombre_tipo=contrato.tipo_contrato,
    )


def generar_contrato_docx_nuevo(
    contrato: ContratoTrabajador, *, fecha_generacion=None
):
    if contrato.tipo_contrato:
        raise ValidationError(
            'Un contrato legacy no puede utilizar el generador contractual nuevo.'
        )
    if not contrato.tipo_relacion:
        raise ValidationError('El contrato no tiene una modalidad contractual definida.')
    if contrato.estado != ContratoTrabajador.EstadoContrato.BORRADOR:
        raise ValidationError('El contrato nuevo debe encontrarse en estado borrador.')
    if contrato.salario_contractual_diario is None:
        raise ValidationError('El contrato no tiene un salario contractual verificable.')
    plantilla = obtener_plantilla_contrato_nuevo(contrato)
    estado_original = contrato.estado
    resultado = _renderizar_y_guardar_contrato(
        contrato=contrato,
        plantilla=plantilla,
        contexto=construir_contexto_contrato_nuevo(
            contrato,
            fecha_generacion=fecha_generacion,
        ),
        nombre_tipo=contrato.tipo_relacion,
        variables_estrictas=True,
    )
    # Esta fase prepara el motor, pero no implementa BORRADOR → GENERADO.
    if resultado.estado != estado_original:
        raise ValidationError('La generación documental no debe cambiar el estado contractual.')
    return resultado



def generar_contrato_docx(contrato: ContratoTrabajador):
    """Wrapper compatible con el generador histórico."""
    return generar_contrato_docx_legacy(contrato)
