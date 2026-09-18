from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File
from django.utils import timezone
from docxtpl import DocxTemplate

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


def construir_contexto_contrato(contrato):
    trabajador = contrato.trabajador
    fecha_firma = contrato.fecha_inicio or timezone.localdate()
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
        'fecha_firma_dia': fecha_firma.day,
        'fecha_firma_mes': obtener_mes_en_espanol(fecha_firma.month).upper(),
        'fecha_firma_anio': fecha_firma.year,
        'representante_nombre': (empresa.representante_legal or '').upper(),
    }


def generar_contrato_docx(contrato: ContratoTrabajador):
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
    if not plantilla.archivo:
        raise ValueError('La plantilla seleccionada no tiene archivo.')

    trabajador = contrato.trabajador
    plantilla_path = plantilla.archivo.path

    documento = DocxTemplate(plantilla_path)
    contexto = construir_contexto_contrato(contrato)
    documento.render(contexto)

    output_dir = Path(settings.MEDIA_ROOT) / 'recursos_humanos' / 'contratos' / 'generados'
    output_dir.mkdir(parents=True, exist_ok=True)

    nombre_archivo = (
        f'contrato_{contrato.tipo_contrato.lower()}_'
        f'{trabajador.id}_{timezone.now().strftime("%Y%m%d_%H%M%S")}.docx'
    )

    output_path = output_dir / nombre_archivo
    documento.save(output_path)

    with open(output_path, 'rb') as archivo:
        contrato.archivo_generado.save(nombre_archivo, File(archivo), save=True)

    return contrato
