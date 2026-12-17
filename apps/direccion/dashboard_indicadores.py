"""Consultas ejecutivas de solo lectura; los alcances se resuelven en servidor."""
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone
from apps.sistema.services.permisos_service import usuario_tiene_permiso

ZERO = Decimal('0.00')


def periodo_comercial(params, hoy):
    inicio, fin = hoy.replace(day=1), hoy
    if not params.get('com_inicio') and not params.get('com_fin'):
        return inicio, fin, ''
    try:
        a = date.fromisoformat(params.get('com_inicio', ''))
        b = date.fromisoformat(params.get('com_fin', ''))
        if a > b or b > hoy or (b-a).days > 366:
            raise ValueError
        return a, b, ''
    except (TypeError, ValueError):
        return inicio, fin, 'Periodo inválido. Se muestra el mes actual hasta hoy (máximo 367 días).'


def ultima_version(qs):
    # Determinar la versión activa más reciente ANTES de filtrar estado o fecha.
    # Los legados sin consecutivo se excluyen y se informan por separado.
    from apps.ventas.models import Cotizacion
    ultima = Cotizacion.objects.filter(activo=True, consecutivo=OuterRef('consecutivo')).order_by('-version', '-pk').values('pk')[:1]
    return qs.filter(activo=True, consecutivo__isnull=False, pk=Subquery(ultima))


def suma(qs, field):
    return qs.aggregate(n=Sum(field))['n'] or ZERO


def dinero(n):
    return f'${n:,.2f}'


# Las mismas claves y etiquetas se usan en Resumen, Comercial y Operación.
METRICAS = {
    'cotizaciones_activas': 'Cotizaciones (últimas versiones activas)',
    'importe_cotizado': 'Importe de cotizaciones',
    'cotizaciones_aceptadas': 'Cotizaciones aceptadas vigentes',
    'importe_aceptado': 'Importe de cotizaciones aceptadas',
    'cotizaciones_enviadas': 'Cotizaciones enviadas al cliente',
    'pagos_cotizaciones': 'Pagos de cotizaciones registrados',
    'prefacturas_creadas': 'Prefacturas creadas',
    'prefacturas_revision': 'Prefacturas listas para revisión',
    'prefacturas_incompletas': 'Prefacturas por completar',
    'licitaciones_abiertas': 'Expedientes de licitación abiertos',
    'licitaciones_cumplimiento': 'Licitaciones en cumplimiento',
    'licitaciones_fallo': 'Licitaciones en espera de fallo',
    'cfdi_licitaciones': 'CFDI de licitaciones registrados',
    'cfdi_importe': 'Importe de CFDI de licitaciones',
    'cobros_licitaciones': 'Cobros de licitaciones registrados',
    'saldo_licitaciones': 'Saldo por cobrar de licitaciones',
    'saldo_vencido_licitaciones': 'Saldo vencido de licitaciones',
    'servicios_visitas': 'Servicios con visitas registradas',
    'visitas_sin_programar': 'Visitas de servicio sin programar',
    'visitas_material': 'Visitas en espera de material',
    'visitas_listas': 'Visitas listas para entrega de material',
    'visitas_fecha_pasada': 'Visitas con fecha pasada sin entrega',
    'visitas_entregadas': 'Visitas con entrega de material',
    'compras_revision': 'Solicitudes de compra por revisar',
    'compras_revisadas': 'Solicitudes de compra revisadas',
    'ordenes_preparacion': 'Órdenes de compra en preparación',
    'ordenes_pago': 'Órdenes de compra con pago solicitado',
    'ordenes_seguimiento': 'Órdenes de compra en seguimiento',
    'articulos_activos': 'Artículos activos de Almacén',
    'articulos_minimo': 'Artículos en o por debajo del mínimo',
    'articulos_sin_disponibilidad': 'Artículos sin disponibilidad',
    'articulos_longitudinales': 'Artículos por longitud sin activar',
    'prestamos_herramientas': 'Préstamos de herramientas por devolver',
    'eventos_licitacion': 'Eventos de licitación programados',
    'presentaciones_licitacion': 'Presentaciones de propuestas próximas',
    'trabajadores_activos': 'Trabajadores activos',
}


def card(clave, valor, nota, icono, color='azul', url=''):
    return dict(clave=clave, titulo=METRICAS[clave], valor=valor, nota=nota,
                icono=icono, color=color, url=url)


def grupo(titulo, alcance, ruta=None, tarjetas=None, filas=None, nota=''):
    return dict(titulo=titulo, alcance=alcance, url=reverse(ruta)+'?embed=1' if ruta else '', tarjetas=tarjetas or [], filas=filas or [], nota=nota)


def distribucion(qs, choices):
    conteos = dict(qs.order_by().values('estado').annotate(n=Count('pk')).values_list('estado','n'))
    total = sum(conteos.values())
    etiquetas = dict(choices)
    return [dict(etiqueta=etiquetas.get(k,k), cantidad=n, total=total) for k,n in sorted(conteos.items(),key=lambda item:(-item[1],item[0]))]


def comercial(user, params):
    if not usuario_tiene_permiso(user, 'DIRECCION', 'ver'):
        raise PermissionDenied
    from apps.ventas.models import Cotizacion, PagoCotizacion
    from apps.ventas.services.bandeja_cotizador import cotizaciones_alcance, es_jefatura_ventas
    from apps.finanzas.services.prefacturas import prefacturas_visibles_para
    from apps.finanzas.services.permisos_prefacturas import alcance_consulta_prefacturas, AlcanceConsultaPrefacturas
    from apps.licitaciones.models import ExpedienteLicitacion, FacturaExternaLicitacion, CobroLicitacion
    from apps.licitaciones.services.facturacion import acceso_finanzas_licitacion
    hoy = timezone.localdate()
    inicio, fin, aviso = periodo_comercial(params,hoy)
    grupos = []
    if usuario_tiene_permiso(user,'VENTAS','ver'):
        visibles = cotizaciones_alcance(user,Cotizacion.objects.all())
        vigentes = ultima_version(visibles)
        documentos = vigentes.filter(fecha__range=(inicio,fin))
        aceptadas = documentos.filter(estado='ACEPTADA')
        pagos = PagoCotizacion.objects.filter(cotizacion_id__in=visibles.order_by().values('pk'),fecha_pago__range=(inicio,fin))
        omitidas = visibles.filter(activo=True,consecutivo__isnull=True,fecha__range=(inicio,fin)).count()
        grupos.append(grupo('Ventas', 'Todas las series' if es_jefatura_ventas(user) else 'Series visibles según tu asignación', 'ventas:cotizaciones', [
            card('cotizaciones_activas',documentos.count(),'Fecha del documento · todos los estados','file-earmark-text'),
            card('importe_cotizado',dinero(suma(documentos.exclude(estado__in=['CANCELADA','RECHAZADA']),'total')),'MXN · excluye canceladas y rechazadas','cash-stack'),
            card('cotizaciones_aceptadas',aceptadas.count(),'Última versión activa aceptada · fecha del documento','check-circle','verde'),
            card('importe_aceptado',dinero(suma(aceptadas,'total')),'MXN · no equivale a CFDI emitidos','graph-up-arrow','verde'),
            card('cotizaciones_enviadas',vigentes.filter(estado='ENVIADA_CLIENTE').count(),'Estado enviada al cliente · todas las fechas','send','ambar'),
            card('pagos_cotizaciones',dinero(suma(pagos,'monto')),'MXN · fecha real de pago; excluye anticipos sin movimiento','wallet2','verde'),
        ], distribucion(documentos,Cotizacion.EstadoCotizacion.choices), f'{omitidas} documentos activos del periodo sin consecutivo excluidos. El saldo comercial consolidado y la tasa de aceptación histórica requieren conciliación de cadenas y fechas de aceptación.'))
    else:
        grupos.append(grupo('Ventas','Acceso no disponible',nota='Se requiere permiso de consulta de Ventas.'))
    if usuario_tiene_permiso(user,'FINANZAS','ver'):
        p = prefacturas_visibles_para(user)
        periodo = p.filter(creada_en__date__range=(inicio,fin))
        alcance = alcance_consulta_prefacturas(user)
        grupos.append(grupo('Prefacturación','Alcance documental de Finanzas: '+('global autorizado' if alcance == AlcanceConsultaPrefacturas.TODAS else 'propio y orígenes autorizados'),'finanzas:prefacturas',[
            card('prefacturas_creadas',periodo.count(),'Documentos preliminares del periodo','file-earmark-plus'),
            card('prefacturas_revision',p.filter(lista_revision=True).count(),'Situación actual','clipboard-check','verde'),
            card('prefacturas_incompletas',p.filter(lista_revision=False).count(),'Situación actual','pencil-square','ambar')],nota='Una prefactura no acredita emisión de CFDI ni ingreso. No se suma a las ventas.'))
    else:
        grupos.append(grupo('Prefacturación','Acceso no disponible',nota='Se requiere permiso de consulta de Finanzas.'))
    if usuario_tiene_permiso(user,'LICITACIONES','ver'):
        e = ExpedienteLicitacion.objects.all()
        abiertas=e.exclude(estado__in=['CERRADA','NO_PARTICIPA','CANCELADA'])
        grupos.append(grupo('Licitaciones','Todas las empresas · estado actual','licitaciones:index',[
            card('licitaciones_abiertas',abiertas.count(),'Excluye cerrados, cancelados y no participa','folder2-open'),
            card('licitaciones_cumplimiento',e.filter(estado='EN_CUMPLIMIENTO').count(),'Seguimiento contractual','clipboard-check','verde'),
            card('licitaciones_fallo',e.filter(estado='EN_ESPERA_FALLO').count(),'Situación actual','hourglass-split','ambar')],distribucion(e,ExpedienteLicitacion.Estado.choices)))
        if acceso_finanzas_licitacion(user):
            f=FacturaExternaLicitacion.objects.all()
            cobros=CobroLicitacion.objects.all()
            # Saldo a hoy: pagos por factura, sin multiplicar el importe del CFDI.
            saldo_q=f.filter(fecha__lte=hoy).annotate(recibido=Coalesce(Sum('cobros__importe',filter=Q(cobros__fecha__lte=hoy)),Value(ZERO,output_field=DecimalField(max_digits=18,decimal_places=2))))
            saldos=list(saldo_q.values_list('total','recibido','solicitud__fecha_limite'))
            pendiente=sum((max(total-rec,ZERO) for total,rec,_ in saldos),ZERO)
            vencido=sum((max(total-rec,ZERO) for total,rec,limite in saldos if limite<hoy),ZERO)
            grupos.append(grupo('Facturación externa de licitaciones','Registros de CFDI y cobros autorizados','licitaciones:index',[
                card('cfdi_licitaciones',f.filter(fecha__range=(inicio,fin)).count(),'Fecha del CFDI','receipt'),
                card('cfdi_importe',dinero(suma(f.filter(fecha__range=(inicio,fin)),'total')),'MXN · solo CFDI externos registrados','file-earmark-check','verde'),
                card('cobros_licitaciones',dinero(suma(cobros.filter(fecha__range=(inicio,fin)),'importe')),'MXN · fecha real de cobro','wallet2','verde'),
                card('saldo_licitaciones',dinero(pendiente),'MXN · al día de hoy','cash-stack','ambar'),
                dict(card('saldo_vencido_licitaciones',dinero(vencido),'MXN · según fecha límite contractual','calendar-x','rojo'), importe_num=vencido)],nota='No incluye facturación general de Ventas.'))
        else:
            grupos.append(grupo('Facturación externa de licitaciones','Acceso no disponible',nota='Se conserva la restricción fiscal específica de Licitaciones.'))
    else:
        grupos.append(grupo('Licitaciones','Acceso no disponible',nota='Se requiere permiso de consulta de Licitaciones.'))
    return dict(grupos_ejecutivos=grupos,com_inicio=inicio.isoformat(),com_fin=fin.isoformat(),aviso_periodo=aviso)


def visitas_abiertas():
    from apps.almacen.models import PreparacionServicioAlmacen
    return PreparacionServicioAlmacen.objects.filter(requisicion__cotizacion__fecha_envio_proyectos__isnull=False).exclude(estado='CANCELADA').exclude(requisicion__expediente__estado__in=['CERRADO','CANCELADO'])


def eventos_programados(hoy):
    from apps.licitaciones.models import ExpedienteLicitacion, EventoLicitacion
    abiertas = ExpedienteLicitacion.objects.exclude(estado__in=['CERRADA','NO_PARTICIPA','CANCELADA'])
    return EventoLicitacion.objects.filter(expediente__in=abiertas, estado='PROGRAMADO', fecha__date__range=(hoy,hoy+timedelta(days=30)))


def operacion(user):
    if not usuario_tiene_permiso(user, 'DIRECCION', 'ver'):
        raise PermissionDenied
    from apps.almacen.models import PreparacionServicioAlmacen, ProductoAlmacen, AlmacenFisico, PrestamoHerramientaAlmacen
    from apps.compras.models import SolicitudCompra, OrdenCompra
    hoy = timezone.localdate()
    grupos=[]
    # Esta misma selección global está autorizada en Dirección/programación.
    visitas=visitas_abiertas()
    pendientes=visitas.exclude(estado='ENTREGADA')
    grupos.append(grupo('Programación y preparación de servicios','Dirección · visitas de expedientes abiertos','direccion:programacion_servicios',[
        card('servicios_visitas',visitas.values('requisicion__expediente_id').order_by().distinct().count(),'Expedientes abiertos distintos con visitas','briefcase'),
        card('visitas_sin_programar',pendientes.filter(fecha_programada__isnull=True).count(),'Sin fecha asignada y sin entrega','calendar-plus','ambar'),
        card('visitas_material',pendientes.filter(estado='ESPERANDO_MATERIAL').count(),'Visitas en ese estado','box-seam','ambar'),
        card('visitas_listas',pendientes.filter(estado='LISTA_ENTREGA').count(),'Material preparado para entrega','clipboard-check','verde'),
        card('visitas_fecha_pasada',pendientes.filter(fecha_programada__lt=hoy).count(),'Alerta de programación, no retraso contractual','calendar-x','rojo'),
        card('visitas_entregadas',visitas.filter(estado='ENTREGADA').count(),'Entrega registrada · no equivale a cierre técnico','check-circle','verde')],distribucion(visitas,PreparacionServicioAlmacen.Estado.choices),nota='Las visitas no equivalen a proyectos. Se usan estados de preparación y programación, no se presume conclusión técnica.'))
    if usuario_tiene_permiso(user,'COMPRAS','ver'):
        s=SolicitudCompra.objects.filter(activo=True)
        o=OrdenCompra.objects.all()
        grupos.append(grupo('Compras','Todas las solicitudes activas · estado actual','compras:solicitudes',[
            card('compras_revision',s.filter(estado__in=['RECIBIDA','REVISION_PARCIAL']).count(),'Recibidas o revisión parcial','clipboard','ambar'),
            card('compras_revisadas',s.filter(estado='REVISADA').count(),'No implica compra terminada','check-circle','verde'),
            card('ordenes_preparacion',o.filter(estado='PREPARACION').count(),'Estado de la orden','cart'),
            card('ordenes_pago',o.filter(estado='PAGO_SOLICITADO').count(),'No es total de autorizaciones','wallet2','ambar'),
            card('ordenes_seguimiento',o.filter(estado='EN_SEGUIMIENTO').count(),'Estado de la orden; no implica recepción pendiente','truck')],distribucion(s,SolicitudCompra.Estado.choices)))
    else:
        grupos.append(grupo('Compras','Acceso no disponible',nota='Se requiere permiso de consulta de Compras.'))
    if usuario_tiene_permiso(user,'ALMACEN','ver'):
        productos=ProductoAlmacen.objects.filter(activo=True)
        reg=productos.filter(modalidad_inventario='LONGITUDINAL',control_longitudinal=False)
        operativos=productos.exclude(pk__in=reg.order_by().values('pk'))
        q=Q(existencias__activo=True,existencias__ubicacion__activo=True,existencias__ubicacion__almacen__activo=True,existencias__ubicacion__almacen__empresa__in=AlmacenFisico.Empresa.values)
        stock=operativos.annotate(disponible=Coalesce(Sum('existencias__cantidad_disponible',filter=q),Value(ZERO,output_field=DecimalField(max_digits=18,decimal_places=2))))
        grupos.append(grupo('Almacén','Catálogo activo · existencias operativas de todas las empresas','almacen:productos',[
            card('articulos_activos',productos.count(),'Catálogo físico','box-seam'),
            card('articulos_minimo',stock.filter(stock_minimo__gt=0,disponible__lte=F('stock_minimo')).count(),'Solo con mínimo positivo configurado; disponibilidad neta','exclamation-triangle','rojo'),
            card('articulos_sin_disponibilidad',stock.filter(disponible__lte=0).count(),'Disponibilidad neta cero o menor · excluye longitud sin activar','box','ambar'),
            card('articulos_longitudinales',reg.count(),'Control físico por longitud pendiente de activar','rulers','ambar'),
            card('prestamos_herramientas',prestamos_herramientas_pendientes().count(),'Registros de material retornable sin devolución total; no necesariamente vencidos','arrow-return-left','morado',url=url_seccion('operacion', detalle='prestamos-herramientas')+'#de-prestamos')],nota='Se reutiliza el agregado de disponibilidad del catálogo, que descuenta reservas. No suma metros con piezas.'))
    else:
        grupos.append(grupo('Almacén','Acceso no disponible',nota='Se requiere permiso de consulta de Almacén.'))
    if usuario_tiene_permiso(user,'LICITACIONES','ver'):
        eventos=eventos_programados(hoy)
        grupos.append(grupo('Licitaciones · próximos eventos','Próximos 30 días · expedientes abiertos','licitaciones:index',[
            card('eventos_licitacion',eventos.count(),'Desde hoy hasta dentro de 30 días','calendar-event'),
            card('presentaciones_licitacion',eventos.filter(tipo='PRESENTACION').count(),'Eventos registrados, no fechas inferidas','file-earmark-text','ambar')]))
    return dict(grupos_ejecutivos=grupos,fecha_operacion=hoy)


# Resumen: usa exactamente los resultados de las secciones detalladas, sin
# convertir importes de cotización, pagos y CFDI en una suma de "ingresos".
def url_seccion(seccion, **params):
    from urllib.parse import urlencode
    return reverse('direccion:dashboard_ejecutivo') + '?' + urlencode(
        dict(embed=1, seccion=seccion, **params))


def fila_resumen(titulo, cantidad, nota, url, icono, color='azul'):
    return dict(titulo=titulo, cantidad=cantidad, nota=nota, url=url,
                icono=icono, color=color)


def tarjetas_seleccionadas(grupos, especificaciones):
    """Selecciona únicamente métricas presentes en contextos ya autorizados."""
    indice = {k['clave']: k for g in grupos for k in g['tarjetas']}
    resultado = []
    for clave, url, nota in especificaciones:
        k = indice.get(clave)
        if k is not None:
            resultado.append(dict(k, url=k.get('url') or url, nota=nota or k['nota']))
    return resultado


def autorizaciones_resumen(user):
    # Las bandejas de Dirección exigen autorizar, no solo ver.
    if not (usuario_tiene_permiso(user, 'DIRECCION', 'ver') and
            usuario_tiene_permiso(user, 'DIRECCION', 'autorizar')):
        return None
    from apps.recursos_humanos.models import SolicitudVacaciones
    from apps.ventas.models import Cotizacion, SolicitudInicioOperacion
    from apps.proyectos.models import AutorizacionFacturacionPostoperativa
    from apps.proyectos.services.cierre_postoperativo import candidatos_autorizacion_direccion
    from apps.compras.models import (ValidacionAlcanceCompra, PresentacionCandidatosCompra,
                                     AdjudicacionCompra, SolicitudAutorizacionCompra)
    from apps.licitaciones.models import (AutorizacionParticipacionLicitacion, RevisionFinalLicitacion,
                                          AdquisicionLicitacion)
    from apps.licitaciones.services.permisos import exigir_direccion, exigir_permiso
    pendientes = []

    def agregar(titulo, cantidad, ruta, icono, nota='', estado=None):
        url = reverse(ruta) + '?embed=1'
        if estado:
            from urllib.parse import urlencode
            url += '&' + urlencode({'estado': estado})
        pendientes.append(fila_resumen(titulo, cantidad, nota, url, icono,
                                       'ambar' if cantidad else 'gris'))

    agregar('Solicitudes de vacaciones', SolicitudVacaciones.objects.filter(
        estado=SolicitudVacaciones.EstadoSolicitud.SOLICITADA, activo=True).count(),
        'direccion:autorizaciones_vacaciones', 'calendar-check', 'Solicitudes activas')
    agregar('Cotizaciones por autorizar', Cotizacion.objects.filter(
        estado=Cotizacion.EstadoCotizacion.EN_REVISION_DIRECCION, activo=True).count(),
        'direccion:autorizaciones_cotizaciones', 'file-earmark-check',
        'En revisión de Dirección', 'EN_REVISION_DIRECCION')
    candidatos = candidatos_autorizacion_direccion()
    estado = AutorizacionFacturacionPostoperativa.Estado
    agregar('Cierres técnicos y autorizaciones de facturación', sum(
        1 for item in candidatos if item.estado_cierre_tecnico == estado.PENDIENTE
        or (item.estado_cierre_tecnico == estado.APROBADA and item.estado_direccion == estado.PENDIENTE)),
        'direccion:autorizaciones_facturacion', 'clipboard-check', 'Candidatos con decisión pendiente')
    agregar('Solicitudes de inicio sin anticipo completo', SolicitudInicioOperacion.objects.filter(
        estado=SolicitudInicioOperacion.Estado.PENDIENTE).count(),
        'direccion:anticipos_operacion', 'wallet2', 'Excepciones solicitadas')
    agregar('Validaciones de alcance de compra', ValidacionAlcanceCompra.objects.filter(
        estado=ValidacionAlcanceCompra.Estado.PENDIENTE).count(),
        'direccion:validaciones_alcance_compras', 'list-check', 'Validaciones pendientes', 'PENDIENTE')
    agregar('Selección de proveedores (compras)', PresentacionCandidatosCompra.objects.filter(
        estado=PresentacionCandidatosCompra.Estado.PRESENTADA,
        validacion_alcance__estado=ValidacionAlcanceCompra.Estado.AUTORIZADA).filter(
            Q(adjudicacion__isnull=True) | Q(adjudicacion__estado=AdjudicacionCompra.Estado.EN_PREPARACION)).count(),
        'direccion:presentaciones_candidatos', 'person-check', 'Presentaciones sin decisión final', 'PRESENTADA')
    agregar('Solicitudes de autorización de compra', SolicitudAutorizacionCompra.objects.filter(
        estado=SolicitudAutorizacionCompra.Estado.PENDIENTE).count(),
        'direccion:autorizaciones_compras', 'cart-check', 'Solicitudes pendientes', 'PENDIENTE')

    try:
        exigir_permiso(user, 'autorizar', 'DIRECCION')
    except PermissionDenied:
        pass
    else:
        agregar('Autorizaciones de participación en licitaciones', AutorizacionParticipacionLicitacion.objects.filter(
            estado=AutorizacionParticipacionLicitacion.Estado.PENDIENTE).count(),
            'direccion:autorizaciones_licitaciones', 'folder-check', 'Solicitudes pendientes')
    # Estas bandejas además exigen pertenecer institucionalmente a Dirección.
    try:
        exigir_direccion(user)
    except PermissionDenied:
        pass
    else:
        agregar('Revisiones finales de licitaciones', RevisionFinalLicitacion.objects.filter(
            estado='PENDIENTE').count(), 'direccion:revisiones_finales_licitaciones',
            'file-earmark-check', 'Revisiones pendientes')
        agregar('Adquisiciones de licitación por pagar', AdquisicionLicitacion.objects.filter(
            estado='PENDIENTE_PAGO').count(), 'direccion:adquisiciones_licitaciones',
            'cash-stack', 'Adquisiciones pendientes de pago')
    # No sumar flujos heterogéneos: pueden referirse al mismo expediente.
    return sorted(pendientes, key=lambda fila: (not bool(fila['cantidad']), fila['titulo']))


def asistencia_resumen():
    from apps.recursos_humanos.models import Trabajador, AsistenciaDiaria, ImportacionAsistencia
    activos = Trabajador.objects.filter(activo=True).count()
    ultima = ImportacionAsistencia.objects.filter(
        periodo_inicio__isnull=False, periodo_fin__isnull=False,
    ).order_by('-periodo_fin', '-fecha_importacion', '-pk').first()
    if ultima:
        inicio, fin = ultima.periodo_inicio, ultima.periodo_fin
        registros = dict(AsistenciaDiaria.objects.filter(fecha__range=(inicio, fin))
                         .order_by().values('estado').annotate(n=Count('pk'))
                         .values_list('estado', 'n'))
        correcciones = sum(registros.get(e, 0) for e in
                           ('SIN_TRABAJADOR', 'SIN_HORARIO', 'ERROR', 'DUPLICADO'))
        incidencias = sum(registros.get(e, 0) for e in (
            'FALTA', 'RETARDO', 'SALIDA_ANTICIPADA', 'RETARDO_Y_SALIDA_ANTICIPADA',
            'REGISTRO_INCOMPLETO', 'SIN_TRABAJADOR', 'SIN_HORARIO', 'ERROR'))
        return dict(activos=activos, inicio=inicio, fin=fin, registros=sum(registros.values()),
                    completas=registros.get('COMPLETA', 0), incidencias=incidencias,
                    por_revisar=correcciones,
                    url=url_seccion('capital-humano', fecha_inicio=inicio.isoformat(), fecha_fin=fin.isoformat()))
    return dict(activos=activos, inicio=None, fin=None, registros=None, completas=None,
                incidencias=None, por_revisar=None, url=url_seccion('capital-humano'))


def agenda_resumen(user, hoy):
    from datetime import time
    fin = hoy + timedelta(days=30)
    # Los dos orígenes emplean los filtros de la pestaña Operación; no se infieren fechas.
    visitas = visitas_abiertas().exclude(estado='ENTREGADA').filter(fecha_programada__range=(hoy, fin))
    eventos = eventos_programados(hoy) if usuario_tiene_permiso(user, 'LICITACIONES', 'ver') else None
    agenda = []
    total = visitas.count() + (eventos.count() if eventos is not None else 0)
    for v in visitas.select_related('requisicion__cotizacion').order_by('fecha_programada', 'hora_programada', 'pk')[:8]:
        agenda.append(dict(fecha=v.fecha_programada, hora=v.hora_programada, titulo=f'Visita {v.numero_visita}',
                           nota=v.requisicion.cotizacion.folio or 'Servicio sin folio',
                           estado=v.get_estado_display(), origen='Servicios', icono='calendar-week',
                           url=reverse('direccion:programacion_servicios') + '?embed=1'))
    if eventos is not None:
        for e in eventos.select_related('expediente').order_by('fecha', 'pk')[:8]:
            momento = timezone.localtime(e.fecha) if timezone.is_aware(e.fecha) else e.fecha
            agenda.append(dict(fecha=momento.date(), hora=momento.time(), titulo=e.titulo or e.get_tipo_display(),
                               nota=e.expediente.folio, estado=e.get_estado_display(), origen='Licitaciones',
                               icono='calendar-event', url=reverse('licitaciones:expediente_agenda', args=[e.expediente.uuid])+'?embed=1'))
    agenda.sort(key=lambda a: (a['fecha'], a['hora'] or time.min))
    return dict(filas=agenda[:8], total=total, fin=fin)


def resumen(user):
    if not usuario_tiene_permiso(user, 'DIRECCION', 'ver'):
        raise PermissionDenied
    hoy = timezone.localdate()
    # Periodo comercial fijo: mes actual. Las consultas de situación actual y el
    # último periodo de asistencias NO heredan ese filtro.
    comercial_ctx = comercial(user, {})
    operacion_ctx = operacion(user)
    grupos = comercial_ctx['grupos_ejecutivos'] + operacion_ctx['grupos_ejecutivos']
    com, op, rh_url = url_seccion('comercial'), url_seccion('operacion'), url_seccion('capital-humano')
    capital = asistencia_resumen()
    kpis = tarjetas_seleccionadas(grupos, (
        ('importe_aceptado', com, 'MXN · cotizaciones del mes, no facturación'),
        ('pagos_cotizaciones', com, 'MXN · pagos realizados en el mes'),
        ('cotizaciones_aceptadas', com, 'Cotizaciones del mes · estado actual'),
        ('servicios_visitas', op, ''),
        ('licitaciones_abiertas', com, ''),
    ))
    kpis.append(dict(card('trabajadores_activos', capital['activos'], 'Plantilla actual', 'people'), url=rh_url))
    alertas = []
    for k in tarjetas_seleccionadas(grupos, (
        ('visitas_fecha_pasada', reverse('direccion:programacion_servicios')+'?embed=1', 'Visitas con fecha anterior a hoy y sin entrega'),
        ('visitas_sin_programar', reverse('direccion:programacion_servicios')+'?embed=1', ''),
        ('visitas_material', reverse('direccion:programacion_servicios')+'?embed=1', ''),
        ('compras_revision', reverse('compras:solicitudes')+'?embed=1', ''),
        ('articulos_minimo', reverse('almacen:productos')+'?embed=1', ''),
        ('articulos_longitudinales', reverse('almacen:productos')+'?embed=1', ''),
        ('articulos_sin_disponibilidad', reverse('almacen:productos')+'?embed=1', ''),
        ('prestamos_herramientas', op, 'Material retornable sin devolución total; no necesariamente vencido'),
        ('prefacturas_incompletas', reverse('finanzas:index')+'?embed=1', 'Documentos preliminares pendientes de completar'),
    )):
        if isinstance(k['valor'], int) and k['valor'] > 0:
            alertas.append(fila_resumen(k['titulo'], k['valor'], k['nota'], k['url'], k['icono'], k['color']))
    # Conservar el importe como Decimal hasta decidir si existe una alerta.
    # Este dato solo está presente con el permiso fiscal específico.
    for k in tarjetas_seleccionadas(grupos, (
        ('saldo_vencido_licitaciones', com, ''),
    )):
        if k.get('importe_num', ZERO) > ZERO:
            alertas.append(fila_resumen(k['titulo'], k['valor'],
                                        k['nota'], k['url'], k['icono'], 'rojo'))
    if capital['por_revisar']:
        alertas.append(fila_resumen('Registros de asistencia por corregir', capital['por_revisar'],
                                    'Sin trabajador, sin horario, error o duplicado · último periodo importado',
                                    capital['url'], 'person-exclamation', 'rojo'))
    alertas.sort(key=lambda a: (a['color'] != 'rojo', a['color'] != 'ambar'))
    return dict(resumen_fecha=hoy, resumen_mes_inicio=hoy.replace(day=1), resumen_kpis=kpis,
                resumen_alertas=alertas, resumen_autorizaciones=autorizaciones_resumen(user),
                resumen_agenda=agenda_resumen(user, hoy), resumen_capital=capital)


def prestamos_herramientas_pendientes():
    from apps.almacen.models import PrestamoHerramientaAlmacen
    return PrestamoHerramientaAlmacen.objects.filter(
        estado__in=[PrestamoHerramientaAlmacen.Estado.PRESTADO,
                    PrestamoHerramientaAlmacen.Estado.DEVOLUCION_PARCIAL])


def detalle_prestamos_herramientas(user, params):
    if not (usuario_tiene_permiso(user, 'DIRECCION', 'ver') and
            usuario_tiene_permiso(user, 'ALMACEN', 'ver')):
        raise PermissionDenied
    from django.core.paginator import Paginator
    consulta = prestamos_herramientas_pendientes().select_related(
        'detalle_vale__vale').order_by('-fecha_prestamo', '-pk')
    pagina = Paginator(consulta, 25).get_page(params.get('pagina_prestamos'))
    puede_conciliar = usuario_tiene_permiso(user, 'ALMACEN', 'conciliar_devolucion')
    filas = []
    for p in pagina:
        d = p.detalle_vale
        filas.append(dict(vale=d.vale.folio, producto=d.producto_nombre, codigo=d.producto_codigo,
                          unidad=d.unidad, prestada=p.cantidad_prestada, devuelta=p.cantidad_devuelta,
                          pendiente=p.cantidad_prestada-p.cantidad_devuelta, fecha=p.fecha_prestamo,
                          estado=p.get_estado_display(),
                          url=(reverse('almacen:registrar_devolucion', args=[d.vale_id])+'?embed=1'
                               if puede_conciliar else '')))
    def link(n):
        return url_seccion('operacion', detalle='prestamos-herramientas', pagina_prestamos=n)+'#de-prestamos'
    return dict(detalle_prestamos=dict(filas=filas, total=pagina.paginator.count,
                pagina=pagina.number, paginas=pagina.paginator.num_pages,
                anterior=link(pagina.previous_page_number()) if pagina.has_previous() else '',
                siguiente=link(pagina.next_page_number()) if pagina.has_next() else ''))
