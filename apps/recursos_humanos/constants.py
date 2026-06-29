from apps.recursos_humanos.models import DocumentoTrabajador


DOCUMENTOS_EXPEDIENTE = [
    {
        'clave': DocumentoTrabajador.TipoDocumento.INE,
        'nombre': 'INE',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Identificación oficial vigente.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.CURP,
        'nombre': 'CURP',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Clave Única de Registro de Población.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.RFC,
        'nombre': 'RFC',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Registro Federal de Contribuyentes.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.NSS,
        'nombre': 'Número de Seguridad Social',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Número de afiliación al IMSS.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO,
        'nombre': 'Comprobante de domicilio',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Recibo o comprobante de domicilio actualizado.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.ACTA_NACIMIENTO,
        'nombre': 'Acta de nacimiento',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Documento oficial de nacimiento.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.COMPROBANTE_ESTUDIOS,
        'nombre': 'Comprobante de estudios',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Certificado, constancia o comprobante académico.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
        'nombre': 'Licencia de conducir',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Licencia de conducir vigente, cuando aplique.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.INFONAVIT,
        'nombre': 'Documento INFONAVIT',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Documento o constancia relacionada con INFONAVIT.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.IMSS,
        'nombre': 'Documento IMSS',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Alta, constancia o documento relacionado con IMSS.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.EXAMEN_MEDICO,
        'nombre': 'Examen médico',
        'requerido': True,
        'grupo': 'obligatorio',
        'descripcion': 'Examen médico del trabajador.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.CARTILLA_MILITAR,
        'nombre': 'Cartilla militar',
        'requerido': False,
        'grupo': 'opcional',
        'descripcion': 'Documento opcional, no cuenta para expediente incompleto.',
    },
    {
        'clave': DocumentoTrabajador.TipoDocumento.OTRO,
        'nombre': 'Otro documento',
        'requerido': False,
        'grupo': 'opcional',
        'descripcion': 'Documento adicional del expediente.',
    },
]


def obtener_documentos_expediente():
    return DOCUMENTOS_EXPEDIENTE


def obtener_documentos_obligatorios_expediente():
    return [
        documento
        for documento in DOCUMENTOS_EXPEDIENTE
        if documento['requerido']
    ]


def obtener_documentos_opcionales_expediente():
    return [
        documento
        for documento in DOCUMENTOS_EXPEDIENTE
        if not documento['requerido']
    ]


def obtener_claves_documentos_obligatorios():
    return [
        documento['clave']
        for documento in obtener_documentos_obligatorios_expediente()
    ]


def obtener_nombre_documento(clave):
    for documento in DOCUMENTOS_EXPEDIENTE:
        if documento['clave'] == clave:
            return documento['nombre']

    return clave