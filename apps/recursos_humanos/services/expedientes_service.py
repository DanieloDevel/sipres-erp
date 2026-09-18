from apps.recursos_humanos.constants import (
    DOCUMENTOS_EXPEDIENTE,
    obtener_documentos_obligatorios_expediente,
    obtener_nombre_documento,
)
from apps.recursos_humanos.models import DocumentoTrabajador


DOCUMENTOS_REPORTE_EXPEDIENTE = obtener_documentos_obligatorios_expediente()




def obtener_documentos_expediente_trabajador(trabajador):
    documentos = []

    for item in DOCUMENTOS_EXPEDIENTE:
        item_trabajador = item.copy()

        if (
            item['clave']
            == DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR
        ):
            if trabajador.es_chofer_operativo:
                item_trabajador['requerido'] = True
                item_trabajador['grupo'] = 'obligatorio'
                item_trabajador['descripcion'] = (
                    'Licencia de conducir vigente obligatoria '
                    'para personal con funciones de chofer.'
                )

            elif trabajador.tiene_licencia_conducir:
                item_trabajador['requerido'] = False
                item_trabajador['grupo'] = 'opcional'
                item_trabajador['descripcion'] = (
                    'Licencia de conducir vigente declarada '
                    'por el trabajador.'
                )

            else:
                continue

        documentos.append(item_trabajador)

    return documentos


def obtener_claves_documentos_reporte(trabajador=None):
    claves = [
        item['clave']
        for item in DOCUMENTOS_REPORTE_EXPEDIENTE
    ]

    if (
        trabajador
        and trabajador.es_chofer_operativo
        and DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR
        not in claves
    ):
        claves.append(
            DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR
        )

    return claves


def obtener_nombre_documento_por_clave(clave):
    return obtener_nombre_documento(clave)


def normalizar_documentos_seleccionados(
    documentos_seleccionados,
    trabajador=None,
):
    """
    Si no seleccionan documentos, se revisan todos los documentos obligatorios.
    Cartilla militar y Otro no se toman como obligatorios.
    """

    documentos_validos = obtener_claves_documentos_reporte(
        trabajador=trabajador
    )

    if not documentos_seleccionados:
        return documentos_validos

    return [
        documento
        for documento in documentos_seleccionados
        if documento in documentos_validos
    ]


def obtener_estado_documental_trabajador(trabajador, documentos_requeridos=None):
    documentos_requeridos = normalizar_documentos_seleccionados(
        documentos_requeridos,
        trabajador=trabajador,
    )

    documentos_cargados = set(
        trabajador.documentos.filter(
            activo=True
        ).values_list(
            'tipo_documento',
            flat=True
        )
    )

    documentos_faltantes = []
    documentos_presentes = []
    estado_por_documento = {}

    for clave in documentos_requeridos:
        nombre = obtener_nombre_documento_por_clave(clave)
        cargado = clave in documentos_cargados

        estado_por_documento[clave] = {
            'clave': clave,
            'nombre': nombre,
            'cargado': cargado,
            'estado': 'Cargado' if cargado else 'Faltante',
        }

        if cargado:
            documentos_presentes.append(nombre)
        else:
            documentos_faltantes.append(nombre)

    total_requeridos = len(documentos_requeridos)
    total_cargados = len(documentos_presentes)
    total_faltantes = len(documentos_faltantes)

    return {
        'trabajador': trabajador,
        'documentos_requeridos': documentos_requeridos,
        'estado_por_documento': estado_por_documento,
        'documentos_presentes': documentos_presentes,
        'documentos_faltantes': documentos_faltantes,
        'total_requeridos': total_requeridos,
        'total_cargados': total_cargados,
        'total_faltantes': total_faltantes,
        'expediente_completo': total_faltantes == 0,
    }


def obtener_estado_expediente_completo(trabajador):
    """
    Estado documental completo usando todos los documentos del catálogo.
    Incluye obligatorios y opcionales visualmente, pero solo los requeridos
    afectan expediente completo/incompleto.
    """

    documentos_trabajador = trabajador.documentos.filter(
        activo=True
    ).order_by(
        '-creado_en'
    )

    documentos_por_tipo = {}

    for documento in documentos_trabajador:
        if documento.tipo_documento not in documentos_por_tipo:
            documentos_por_tipo[documento.tipo_documento] = documento

    documentos_obligatorios = []
    documentos_opcionales = []

    total_obligatorios = 0
    total_obligatorios_cargados = 0
    faltantes = []

    for item in obtener_documentos_expediente_trabajador(trabajador):
        documento_cargado = documentos_por_tipo.get(item['clave'])

        item_estado = {
            'clave': item['clave'],
            'nombre': item['nombre'],
            'descripcion': item.get('descripcion', ''),
            'requerido': item['requerido'],
            'grupo': item.get('grupo', 'obligatorio'),
            'documento': documento_cargado,
            'cargado': documento_cargado is not None,
        }

        if item['requerido']:
            total_obligatorios += 1

            if documento_cargado:
                total_obligatorios_cargados += 1
            else:
                faltantes.append(item['nombre'])

            documentos_obligatorios.append(item_estado)
        else:
            documentos_opcionales.append(item_estado)

    return {
        'documentos_obligatorios': documentos_obligatorios,
        'documentos_opcionales': documentos_opcionales,
        'total_obligatorios': total_obligatorios,
        'total_obligatorios_cargados': total_obligatorios_cargados,
        'total_obligatorios_faltantes': total_obligatorios - total_obligatorios_cargados,
        'faltantes': faltantes,
        'completo': total_obligatorios == total_obligatorios_cargados,
    }


def trabajador_cumple_filtro_documental(estado_documental, modo_filtro):
    """
    modo_filtro:
    - cualquiera: incluye trabajadores que tengan al menos un documento faltante
    - todos: incluye trabajadores que tengan todos los documentos seleccionados como faltantes
    """

    total_requeridos = estado_documental['total_requeridos']
    total_faltantes = estado_documental['total_faltantes']

    if total_requeridos == 0:
        return False

    if modo_filtro == 'todos':
        return total_faltantes == total_requeridos

    return total_faltantes > 0


def construir_reporte_documentos_faltantes(
    trabajadores,
    documentos_seleccionados=None,
    modo_filtro='cualquiera'
):
    documentos_requeridos = normalizar_documentos_seleccionados(
        documentos_seleccionados
    )

    filas = []

    for trabajador in trabajadores:
        estado_documental = obtener_estado_documental_trabajador(
            trabajador=trabajador,
            documentos_requeridos=documentos_requeridos
        )

        if trabajador_cumple_filtro_documental(estado_documental, modo_filtro):
            filas.append(estado_documental)

    return {
        'documentos_requeridos': documentos_requeridos,
        'filas': filas,
        'total_trabajadores': len(filas),
        'total_completos': sum(1 for fila in filas if fila['expediente_completo']),
        'total_incompletos': sum(1 for fila in filas if not fila['expediente_completo']),
    }