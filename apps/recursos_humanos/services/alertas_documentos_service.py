from calendar import monthrange

from django.urls import reverse
from django.utils import timezone

from apps.recursos_humanos.models import DocumentoTrabajador
from apps.sistema.models import NotificacionSistema


TIPOS_DOCUMENTOS_MONITOREADOS = {
    DocumentoTrabajador.TipoDocumento.INE,
    DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO,
    DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
    DocumentoTrabajador.TipoDocumento.EXAMEN_MEDICO,
}


def sumar_meses(fecha, meses):
    mes_total = fecha.month - 1 + meses
    anio = fecha.year + mes_total // 12
    mes = mes_total % 12 + 1
    dia = min(
        fecha.day,
        monthrange(anio, mes)[1],
    )

    return fecha.replace(
        year=anio,
        month=mes,
        day=dia,
    )


def obtener_fecha_limite_documento(documento):
    if documento.tipo_documento in {
        DocumentoTrabajador.TipoDocumento.INE,
        DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
    }:
        return documento.fecha_vencimiento

    if (
        documento.tipo_documento
        == DocumentoTrabajador.TipoDocumento.COMPROBANTE_DOMICILIO
    ):
        if not documento.fecha_documento:
            return None

        return sumar_meses(
            documento.fecha_documento,
            6,
        )

    if (
        documento.tipo_documento
        == DocumentoTrabajador.TipoDocumento.EXAMEN_MEDICO
    ):
        if not documento.fecha_documento:
            return None

        return sumar_meses(
            documento.fecha_documento,
            12,
        )

    return None


def obtener_etapa_alerta(fecha_limite, fecha_referencia=None):
    if not fecha_limite:
        return None

    fecha_referencia = (
        fecha_referencia
        or timezone.localdate()
    )

    dias_restantes = (
        fecha_limite - fecha_referencia
    ).days

    if dias_restantes < 0:
        return 'VENCIDO'

    if dias_restantes <= 7:
        return '7D'

    if dias_restantes <= 30:
        return '30D'

    if dias_restantes <= 60:
        return '60D'

    return None


def obtener_tipo_notificacion(etapa):
    if etapa == 'VENCIDO':
        return NotificacionSistema.TipoNotificacion.ALERTA

    if etapa == '7D':
        return NotificacionSistema.TipoNotificacion.ALERTA

    if etapa == '30D':
        return NotificacionSistema.TipoNotificacion.ADVERTENCIA

    return NotificacionSistema.TipoNotificacion.INFO


def obtener_nombre_documento(documento):
    return documento.get_tipo_documento_display()


def documento_usa_vencimiento_real(documento):
    return documento.tipo_documento in {
        DocumentoTrabajador.TipoDocumento.INE,
        DocumentoTrabajador.TipoDocumento.LICENCIA_CONDUCIR,
    }


def desactivar_alertas_documento(documento_id):
    return NotificacionSistema.objects.filter(
        referencia_modelo__startswith='DocumentoTrabajador:',
        referencia_id=documento_id,
        activo=True,
    ).update(
        activo=False,
    )


def desactivar_etapas_anteriores(
    documento,
    referencia_actual,
):
    return NotificacionSistema.objects.filter(
        referencia_modelo__startswith=(
            f'DocumentoTrabajador:'
            f'{documento.tipo_documento}:'
        ),
        referencia_id=documento.id,
        activo=True,
    ).exclude(
        referencia_modelo=referencia_actual,
    ).update(
        activo=False,
    )


def construir_mensaje_rrhh(
    documento,
    fecha_limite,
    etapa,
):
    trabajador = documento.trabajador
    nombre_documento = obtener_nombre_documento(
        documento
    )
    fecha_texto = fecha_limite.strftime(
        '%d/%m/%Y'
    )

    if etapa == 'VENCIDO':
        if documento_usa_vencimiento_real(documento):
            return (
                f'El documento {nombre_documento} de '
                f'{trabajador.nombre_completo} venció el '
                f'{fecha_texto}. Se requiere actualización.'
            )

        return (
            f'El documento {nombre_documento} de '
            f'{trabajador.nombre_completo} debió renovarse '
            f'el {fecha_texto}.'
        )

    if documento_usa_vencimiento_real(documento):
        return (
            f'El documento {nombre_documento} de '
            f'{trabajador.nombre_completo} vence el '
            f'{fecha_texto}.'
        )

    return (
        f'El documento {nombre_documento} de '
        f'{trabajador.nombre_completo} debe renovarse '
        f'el {fecha_texto}.'
    )


def construir_mensaje_trabajador(
    documento,
    fecha_limite,
    etapa,
):
    nombre_documento = obtener_nombre_documento(
        documento
    )
    fecha_texto = fecha_limite.strftime(
        '%d/%m/%Y'
    )

    if etapa == 'VENCIDO':
        if documento_usa_vencimiento_real(documento):
            return (
                f'Tu documento {nombre_documento} venció '
                f'el {fecha_texto}. Acude a Recursos Humanos '
                f'para actualizarlo.'
            )

        return (
            f'Tu documento {nombre_documento} requiere '
            f'renovación desde el {fecha_texto}. '
            f'Acude a Recursos Humanos.'
        )

    if documento_usa_vencimiento_real(documento):
        return (
            f'Tu documento {nombre_documento} vence el '
            f'{fecha_texto}. Acude a Recursos Humanos '
            f'para entregar la renovación.'
        )

    return (
        f'Tu documento {nombre_documento} debe renovarse '
        f'el {fecha_texto}. Acude a Recursos Humanos '
        f'para actualizarlo.'
    )


def sincronizar_alerta_documento(
    documento,
    fecha_referencia=None,
):
    fecha_limite = obtener_fecha_limite_documento(
        documento
    )

    etapa = obtener_etapa_alerta(
        fecha_limite,
        fecha_referencia=fecha_referencia,
    )

    if not etapa:
        desactivar_alertas_documento(
            documento.id
        )
        return 0

    referencia_modelo = (
        f'DocumentoTrabajador:'
        f'{documento.tipo_documento}:'
        f'{etapa}'
    )

    desactivar_etapas_anteriores(
        documento,
        referencia_modelo,
    )

    trabajador = documento.trabajador

    url_expediente = (
        reverse(
            'recursos_humanos:expediente_detail',
            args=[trabajador.id],
        )
        + '?embed=1'
    )

    tipo_notificacion = obtener_tipo_notificacion(
        etapa
    )

    if etapa == 'VENCIDO':
        titulo_rrhh = 'Documento vencido'
        titulo_trabajador = 'Documento vencido'
    else:
        titulo_rrhh = 'Documento próximo a vencer'
        titulo_trabajador = (
            'Documento próximo a vencer'
        )

    creadas = 0

    _, creada_rrhh = (
        NotificacionSistema.objects.update_or_create(
            modulo_destino=(
                NotificacionSistema.ModuloDestino.RRHH
            ),
            referencia_modelo=referencia_modelo,
            referencia_id=documento.id,
            defaults={
                'titulo': titulo_rrhh,
                'mensaje': construir_mensaje_rrhh(
                    documento,
                    fecha_limite,
                    etapa,
                ),
                'tipo': tipo_notificacion,
                'modulo_origen': 'Recursos Humanos',
                'usuario_destino': None,
                'url_destino': url_expediente,
                'tab_id': (
                    f'rh-expediente-'
                    f'{trabajador.id}'
                ),
                'tab_title': (
                    f'Expediente - '
                    f'{trabajador.nombre_completo}'
                ),
                'tab_icon': 'bi-folder2-open',
                'activo': True,
            },
        )
    )

    if creada_rrhh:
        creadas += 1

    usuario = trabajador.usuario

    if (
        usuario
        and usuario.is_active
    ):
        _, creada_trabajador = (
            NotificacionSistema.objects.update_or_create(
                modulo_destino=(
                    NotificacionSistema.ModuloDestino.GENERAL
                ),
                referencia_modelo=referencia_modelo,
                referencia_id=documento.id,
                defaults={
                    'titulo': titulo_trabajador,
                    'mensaje': construir_mensaje_trabajador(
                        documento,
                        fecha_limite,
                        etapa,
                    ),
                    'tipo': tipo_notificacion,
                    'modulo_origen': (
                        'Recursos Humanos'
                    ),
                    'usuario_destino': usuario,
                    'url_destino': None,
                    'tab_id': None,
                    'tab_title': None,
                    'tab_icon': (
                        'bi-file-earmark-text'
                    ),
                    'activo': True,
                },
            )
        )

        if creada_trabajador:
            creadas += 1

    return creadas


def sincronizar_alertas_documentos(
    fecha_referencia=None,
):
    documentos = (
        DocumentoTrabajador.objects
        .filter(
            activo=True,
            tipo_documento__in=(
                TIPOS_DOCUMENTOS_MONITOREADOS
            ),
        )
        .select_related(
            'trabajador',
            'trabajador__usuario',
        )
    )

    ids_documentos_activos = set(
        documentos.values_list(
            'id',
            flat=True,
        )
    )

    alertas_existentes = (
        NotificacionSistema.objects
        .filter(
            referencia_modelo__startswith=(
                'DocumentoTrabajador:'
            ),
            activo=True,
        )
    )

    for notificacion in alertas_existentes:
        if (
            notificacion.referencia_id
            not in ids_documentos_activos
        ):
            notificacion.activo = False
            notificacion.save(
                update_fields=[
                    'activo',
                    'actualizado_en',
                ]
            )

    total_creadas = 0

    for documento in documentos:
        total_creadas += sincronizar_alerta_documento(
            documento,
            fecha_referencia=fecha_referencia,
        )

    return {
        'documentos_revisados': documentos.count(),
        'notificaciones_creadas': total_creadas,
    }
