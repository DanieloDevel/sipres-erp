from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.utils import timezone
from docxtpl import DocxTemplate

from apps.recursos_humanos.models import ContratoTrabajador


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


def construir_contexto_contrato(trabajador):
    hoy = timezone.localdate()

    return {
        # Empresa
        'empresa_razon_social': 'GRUPO DESARROLLADOR DE SISTEMAS EN REDES DE VOZ Y DATOS S.A. DE C.V.',
        'empresa_domicilio': 'Pipila no. 231-A, El Mirador, Xalapa, Veracruz, C.P. 91170',
        'empresa_rfc': 'GDS110211',  # Ajustar después con RFC real completo

        # Trabajador
        'trabajador_nombre_completo': trabajador.nombre_completo,
        'trabajador_nacionalidad': trabajador.nacionalidad or '',
        'trabajador_edad': trabajador.edad or '',
        'trabajador_sexo': trabajador.get_sexo_display(),
        'trabajador_estado_civil': trabajador.get_estado_civil_display() if trabajador.estado_civil else '',
        'trabajador_curp': trabajador.curp or '',
        'trabajador_rfc': trabajador.rfc or '',
        'trabajador_nss': trabajador.nss or '',
        'trabajador_domicilio': trabajador.domicilio or '',
        'trabajador_conyuge_hijos': trabajador.conyuge_hijos or 'No aplica',

        # Beneficiario
        'beneficiario_nombre': trabajador.beneficiario_nombre or '',
        'beneficiario_parentesco': trabajador.beneficiario_parentesco or '',

        # Datos laborales
        'puesto': trabajador.puesto.nombre if trabajador.puesto else '',
        'lugar_trabajo': trabajador.lugar_trabajo or '',
        'jornada_horas': trabajador.jornada_horas or '',
        'salario_diario': trabajador.salario_diario,

        # INFONAVIT
        'tiene_infonavit_texto': trabajador.tiene_infonavit_texto,

        # Firma
        'ciudad_firma': 'Xalapa, Veracruz',
        'fecha_firma_dia': hoy.day,
        'fecha_firma_mes': obtener_mes_en_espanol(hoy.month),
        'fecha_firma_anio': hoy.year,
        'representante_nombre': 'REPRESENTANTE LEGAL',
    }


def generar_contrato_docx(contrato: ContratoTrabajador):
    if not contrato.plantilla.archivo:
        raise ValueError('La plantilla seleccionada no tiene archivo.')

    trabajador = contrato.trabajador
    plantilla_path = contrato.plantilla.archivo.path

    documento = DocxTemplate(plantilla_path)
    contexto = construir_contexto_contrato(trabajador)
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