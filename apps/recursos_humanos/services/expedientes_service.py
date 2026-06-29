from apps.recursos_humanos.models import DocumentoTrabajador


DOCUMENTOS_REPORTE_EXPEDIENTE = [
    {
        'clave': DocumentoTrabajador.TipoDocumento.INE,
        'nombre': 'INE',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.CURP,
        'nombre': 'CURP',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.RFC,
        'nombre': 'RFC',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.NSS,
        'nombre': 'NSS',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO,
        'nombre': 'Comprobante de domicilio',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.ACTA_NACIMIENTO,
        'nombre': 'Acta de nacimiento',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.COMPROBANTE_ESTUDIOS,
        'nombre': 'Comprobante de estudios',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
        'nombre': 'Licencia de conducir',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.IMSS,
        'nombre': 'IMSS',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.INFONAVIT,
        'nombre': 'INFONAVIT',
    },
]


def obtener_claves_documentos_reporte():
    return [item['clave'] for item in DOCUMENTOS_REPORTE_EXPEDIENTE]


def obtener_nombre_documento_por_clave(clave):
    for item in DOCUMENTOS_REPORTE_EXPEDIENTE:
        if item['clave'] == clave:
            return item['nombre']

    return clave


def normalizar_documentos_seleccionados(documentos_seleccionados):
    """
    Si no seleccionan documentos, se revisan todos los documentos del reporte.
    """

    documentos_validos = obtener_claves_documentos_reporte()

    if not documentos_seleccionados:
        return documentos_validos

    return [
        documento
        for documento in documentos_seleccionados
        if documento in documentos_validos
    ]


def obtener_estado_documental_trabajador(trabajador, documentos_requeridos=None):
    documentos_requeridos = normalizar_documentos_seleccionados(
        documentos_requeridos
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