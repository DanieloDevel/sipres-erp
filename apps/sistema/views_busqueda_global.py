"""Búsqueda transversal de solo lectura; cada proveedor conserva su alcance."""
import re
from django.db.models import Q, Case, When, Value, IntegerField, CharField
from django.db.models.functions import Cast, Concat, Coalesce
from django.http import JsonResponse
from django.urls import reverse, resolve, Resolver404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from apps.almacen.services.acceso_submodulos import (
    usuario_es_consulta_transversal_almacen, ruta_almacen_permitida_para_consulta,
)

LIMIT = 6
# No se indexan archivos, contraseñas, datos fiscales ni campos privados de RRHH.
MODULES = (
    ('VENTAS','Ventas','ventas:index','bi-cash-coin','clientes cotizaciones comercial servicios'),
    ('PROYECTOS','Proyectos','proyectos:index','bi-kanban','requisiciones servicios visitas'),
    ('ALMACEN','Almacén','almacen:index','bi-box-seam','inventario productos materiales stock'),
    ('COMPRAS','Compras','compras:index','bi-cart','adquisiciones proveedores ordenes'),
    ('FINANZAS','Finanzas','finanzas:index','bi-calculator','facturacion prefacturas'),
    ('LICITACIONES','Licitaciones','licitaciones:index','bi-file-earmark-text','expedientes concursos'),
    ('RRHH','Recursos Humanos','recursos_humanos:rh_dashboard','bi-people','rrhh personal trabajadores'),
    ('DIRECCION','Dirección','direccion:index','bi-building','empresas autorizaciones'),
    ('SISTEMA','Sistema','sistema:dashboard','bi-gear','configuracion roles permisos'),
)

def norm(text):
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold()) if not unicodedata.combining(c))

def response(data, status=200):
    return JsonResponse(data, status=status, json_dumps_params={'ensure_ascii': False})

def result(key, label, detail, route, icon, **kwargs):
    return dict(id=key, title=str(label or '')[:180], detail=str(detail or '')[:180],
                url=reverse(route, kwargs=kwargs), icon=icon)

def matching(qs, fields, terms, exact=()):
    for term in terms:
        test=Q()
        for f in fields:
            test |= Q(**{f+'__icontains':term})
        qs=qs.filter(test)
    if exact:
        predicate=Q()
        for f in exact:
            predicate |= Q(**{f+'__iexact':' '.join(terms)})
        qs=qs.annotate(_gs_rank=Case(When(predicate,then=Value(0)),default=Value(1),output_field=IntegerField())).order_by('_gs_rank','pk')
    else:
        qs=qs.order_by('pk')
    return list(qs[:LIMIT+1])

def buscar(user, query, category=''):
    if not user or not user.is_authenticated or not user.is_active:
        return []
    terms=query.split()[:6]
    allowed={m[0] for m in MODULES if usuario_tiene_permiso(user,m[0],'ver')}
    # SIPRES-SEC-01: mismo alcance que el middleware de Almacén.
    transversal = ('ALMACEN' in allowed and usuario_es_consulta_transversal_almacen(user))
    def almacen_visible(nombre_ruta):
        return 'ALMACEN' in allowed and (
            not transversal or ruta_almacen_permitida_para_consulta(nombre_ruta)
        )
    def destino_almacen_visible(item):
        # Defensa adicional para futuras categorías: nunca enviar un destino
        # de Almacén no autorizado, aunque un proveedor olvide su filtro previo.
        try:
            match = resolve(item['url'])
        except Resolver404:
            return False
        return match.namespace == 'almacen' and almacen_visible(match.url_name)
    groups=[]
    def add(label, key, rows):
        if key not in allowed or (category and category != key):
            return
        if key == 'ALMACEN':
            rows = [row for row in rows if destino_almacen_visible(row)]
        if rows:
            groups.append(dict(label=label, category=key, items=rows[:LIMIT], more=len(rows)>LIMIT))
    def enabled(key):
        return key in allowed and (not category or category==key)
    shortcuts=[]
    for key,title,route,icon,aliases in MODULES:
        if enabled(key) and (not query or all(norm(t) in norm(title+' '+aliases) for t in terms)):
            if key == 'ALMACEN' and transversal:
                route = 'almacen:requisiciones_pendientes'
                if not almacen_visible('requisiciones_pendientes'):
                    continue
            shortcuts.append(result('mod-'+key,title,'Abrir módulo',route,icon))
    if shortcuts:
        groups.append(dict(label='Accesos rápidos',category='MODULOS',items=shortcuts,more=False))
    if len(query)<2:
        return groups
    if enabled('VENTAS'):
        from apps.ventas.models import Cliente, ProductoCotizable, ExpedienteServicio, Cotizacion
        from apps.ventas.services.bandeja_cotizador import cotizaciones_alcance, es_jefatura_ventas
        add('Clientes','VENTAS',[result('cliente-'+str(o.pk),o.nombre_comercial,'Cliente · Ventas','ventas:cliente_detail','bi-person',pk=o.pk) for o in matching(Cliente.objects.filter(activo=True),('nombre_comercial',),terms,('nombre_comercial',))])
        add('Catálogo comercial','VENTAS',[result('comercial-'+str(o.pk),o.nombre,o.codigo_interno,'ventas:producto_detail','bi-tag',pk=o.pk) for o in matching(ProductoCotizable.objects.filter(activo=True),('nombre','codigo_interno','marca','modelo'),terms,('codigo_interno','nombre'))])
        qs=ExpedienteServicio.objects.filter(activo=True).select_related('cliente')
        if not (es_jefatura_ventas(user) or 'PROYECTOS' in allowed or 'DIRECCION' in allowed):
            qs=qs.filter(Q(cotizador_responsable=user)|Q(pk__in=Cotizacion.objects.filter(creada_por=user,activo=True).values('expediente_id')))
        add('Expedientes de servicio','VENTAS',[result('servicio-'+str(o.pk),o.folio,(o.cliente.nombre_comercial if o.cliente_id else '')+' · '+(o.descripcion_solicitud or ''),'ventas:expediente_detail','bi-folder',pk=o.pk) for o in matching(qs,('folio','cliente__nombre_comercial','descripcion_solicitud'),terms,('folio',))])
        qs=cotizaciones_alcance(user,Cotizacion.objects.filter(activo=True).select_related('cliente'))
        add('Cotizaciones','VENTAS',[result('cotizacion-'+str(o.pk),o.folio,(o.cliente.nombre_comercial if o.cliente_id else '')+' · '+(o.asunto or ''),'ventas:cotizacion_detail','bi-file-earmark-text',pk=o.pk) for o in matching(qs,('folio','asunto','cliente__nombre_comercial'),terms,('folio',))])
    if enabled('PROYECTOS'):
        from apps.ventas.models import RequisicionMaterialVenta
        add('Requisiciones de proyectos','PROYECTOS',[result('requisicion-'+str(o.pk),o.folio,o.cliente.nombre_comercial,'proyectos:requisicion_detail','bi-kanban',pk=o.pk) for o in matching(RequisicionMaterialVenta.objects.filter(activo=True).select_related('cliente'),('folio','cliente__nombre_comercial','cotizacion__folio'),terms,('folio',))])
    if enabled('ALMACEN'):
        from apps.almacen.models import ProductoAlmacen, PaqueteAlmacen
        if almacen_visible('producto_detail'):
            add('Inventario de Almacén','ALMACEN',[result('almacen-'+str(o.pk),o.nombre,o.codigo,'almacen:producto_detail','bi-box-seam',pk=o.pk) for o in matching(ProductoAlmacen.objects.filter(activo=True),('nombre','codigo','sku','codigo_barras','marca','modelo','numero_parte'),terms,('codigo','sku','codigo_barras'))])
        if almacen_visible('paqueteria_detalle'):
            add('Paquetería','ALMACEN',[result('paquete-'+str(o.pk),o.folio,o.get_estado_display(),'almacen:paqueteria_detalle','bi-box',pk=o.pk) for o in matching(PaqueteAlmacen.objects.all(),('folio',),terms,('folio',))])
    if enabled('COMPRAS'):
        from apps.compras.models import SolicitudCompra, OrdenCompra
        add('Solicitudes de compra','COMPRAS',[result('compra-'+str(o.pk),o.folio,o.get_estado_display(),'compras:solicitud_detalle','bi-cart',pk=o.pk) for o in matching(SolicitudCompra.objects.filter(activo=True),('folio',),terms,('folio',))])
        add('Órdenes de compra','COMPRAS',[result('orden-'+str(o.pk),o.folio,o.proveedor.nombre,'compras:orden_detalle','bi-bag-check',pk=o.pk) for o in matching(OrdenCompra.objects.select_related('proveedor'),('folio','proveedor__nombre','referencia_proveedor'),terms,('folio',))])
    if enabled('FINANZAS'):
        from apps.finanzas.services.prefacturas import prefacturas_visibles_para
        # La misma consulta de la vista de detalle. No consultar snapshots fiscales.
        qs=prefacturas_visibles_para(user).annotate(_gs_uuid=Cast('uuid',output_field=CharField())).select_related('expediente__cliente')
        # Identificador corto PF-XXXXXXXX o UUID sin prefijo.
        fterms=[t[3:] if t.upper().startswith('PF-') else t for t in terms]
        if all(fterms):
            add('Prefacturas','FINANZAS',[result('pf-'+str(o.pk),o.identificador_corto,o.get_estado_display(),'finanzas:prefactura_detalle','bi-receipt',pk=o.pk) for o in matching(qs,('_gs_uuid','expediente__cotizacion__folio','expediente__cliente__nombre_comercial'),fterms)])
    if enabled('LICITACIONES'):
        from apps.licitaciones.models import ExpedienteLicitacion
        add('Expedientes de licitación','LICITACIONES',[result('lic-'+str(o.uuid),o.folio,o.objeto,'licitaciones:expediente_detalle','bi-file-earmark-text',uuid=o.uuid) for o in matching(ExpedienteLicitacion.objects.all(),('folio','numero_procedimiento','objeto','dependencia__nombre'),terms,('folio','numero_procedimiento'))])
    if enabled('RRHH'):
        from apps.recursos_humanos.models import Trabajador
        add('Trabajadores','RRHH',[result('trabajador-'+str(o.pk),o.nombre_completo,'Expediente de personal','recursos_humanos:trabajador_detail','bi-person-badge',pk=o.pk) for o in matching(Trabajador.objects.filter(activo=True).annotate(_gs_nombre=Concat('nombre',Value(' '),'apellido_paterno',Value(' '),Coalesce('apellido_materno',Value('')),output_field=CharField())),('nombre','apellido_paterno','apellido_materno'),terms,('_gs_nombre',))])
    if enabled('DIRECCION'):
        from apps.direccion.models import Empresa
        add('Empresas institucionales','DIRECCION',[result('empresa-'+str(o.pk),o.nombre_comercial,'Empresa · Dirección','direccion:empresa_detail','bi-building',pk=o.pk) for o in matching(Empresa.objects.filter(activa=True),('nombre_comercial','razon_social'),terms,('nombre_comercial',))])
    related_search(user, terms, enabled, add, almacen_visible)
    return rank_groups(groups, query)

# SIPRES-SEC-01: búsqueda relacional y destinos de consulta.
def term_filter(fields, terms):
    condition = Q()
    for term in terms:
        alternatives = Q()
        for field in fields:
            alternatives |= Q(**{field + '__icontains': term})
        condition &= alternatives
    return condition


def related_search(user, terms, enabled, add, almacen_visible):
    from apps.recursos_humanos.models import Trabajador, PersonaOperativa, PersonalExterno
    from apps.almacen.models import (PreparacionServicioAlmacen, ParticipacionServicioAlmacen,
        ValeSalidaAlmacen, ValeSalidaAlmacenInstalador, EntregaInternaAlmacen,
        PaqueteAlmacen, UbicacionAlmacen, UnidadLongitudinalAlmacen)
    from apps.ventas.models import RequisicionMaterialVenta
    name_fields = ('nombre', 'apellido_paterno', 'apellido_materno')
    # No se muestran expedientes de RRHH desde estas subconsultas. Solo se usan
    # las identidades para localizar relaciones operativas autorizadas.
    workers = Trabajador.objects.filter(term_filter(name_fields, terms)).order_by()
    externals = PersonalExterno.objects.filter(term_filter(name_fields, terms)).order_by()
    people = PersonaOperativa.objects.filter(Q(trabajador_id__in=workers.values('pk')) |
        Q(personal_externo_id__in=externals.values('pk'))).order_by()
    user_ids = workers.exclude(usuario_id=None).values('usuario_id')
    person_links = (Q(instaladores_programados__in=workers.values('pk')) |
        Q(participantes_adicionales__in=workers.values('pk')) |
        Q(instaladores_operativos__in=people.values('pk')) |
        Q(participantes_operativos__in=people.values('pk')) |
        Q(participaciones_personal__in=ParticipacionServicioAlmacen.objects.exclude(estado='CANCELADA').filter(
            Q(trabajador_id__in=workers.values('pk')) | Q(persona_operativa_id__in=people.values('pk'))).values('pk')))
    vale_people = ValeSalidaAlmacenInstalador.objects.filter(
        Q(trabajador_id__in=workers.values('pk')) | Q(persona_operativa_id__in=people.values('pk')) |
        term_filter(('nombre_snapshot',), terms)).order_by()
    vale_matches = ValeSalidaAlmacen.objects.none().values('preparacion_id')
    if almacen_visible('preparacion_servicio'):
        vale_matches = ValeSalidaAlmacen.objects.filter(
            term_filter(('folio', 'recibido_por_nombre'), terms) |
            Q(instaladores__in=vale_people.values('pk')) | Q(receptor_persona_id__in=people.values('pk'))
        ).order_by().values('preparacion_id')
    visit_fields = ('requisicion__folio', 'requisicion__cotizacion__folio',
        'requisicion__expediente__folio', 'requisicion__cliente__nombre_comercial',
        'requisicion__cotizacion__asunto')
    def visits(qs):
        return qs.filter(term_filter(visit_fields, terms) | person_links |
            Q(pk__in=vale_matches)).distinct().select_related('requisicion__cliente', 'requisicion__cotizacion')
    if enabled('VENTAS'):
        from apps.ventas.models import Cotizacion, CotizacionDetalle, ExpedienteServicio, SiteSurveyEntrada
        from apps.ventas.services.bandeja_cotizador import cotizaciones_alcance, es_jefatura_ventas, puede_gestionar_site_surveys
        scope=ExpedienteServicio.objects.filter(activo=True)
        if not (es_jefatura_ventas(user) or usuario_tiene_permiso(user,'PROYECTOS','ver') or usuario_tiene_permiso(user,'DIRECCION','ver')):
            scope=scope.filter(Q(cotizador_responsable=user)|Q(pk__in=Cotizacion.objects.filter(creada_por=user,activo=True).values('expediente_id')))
        cq=cotizaciones_alcance(user,Cotizacion.objects.filter(activo=True))
        parts=CotizacionDetalle.objects.filter(activo=True).filter(term_filter(('nombre_concepto','descripcion','producto_cotizable__nombre'),terms)).order_by()
        qs=cq.filter(Q(creada_por_id__in=user_ids)|Q(expediente__cotizador_responsable_id__in=user_ids)|
            Q(expediente__responsable_ventas_id__in=user_ids)|Q(pk__in=parts.values('cotizacion_id'))|
            term_filter(('expediente__folio',),terms)).select_related('cliente')
        add('Cotizaciones relacionadas','VENTAS',[result('cotizacion-'+str(o.pk),o.folio,
            f'{o.cliente.nombre_comercial} · {o.asunto}', 'ventas:cotizacion_detail','bi-file-earmark-text',pk=o.pk) for o in qs.order_by('-pk')[:LIMIT+1]])
        qs=scope.filter(Q(responsable_ventas_id__in=user_ids)|Q(cotizador_responsable_id__in=user_ids)|
            Q(pk__in=cq.filter(term_filter(('folio',),terms)).order_by().values('expediente_id'))).select_related('cliente')
        add('Expedientes vinculados','VENTAS',[result('servicio-'+str(o.pk),o.folio,o.cliente.nombre_comercial,
            'ventas:expediente_detail','bi-folder',pk=o.pk) for o in qs.order_by('-pk')[:LIMIT+1]])
        qs=SiteSurveyEntrada.objects.filter(activo=True)
        if not (es_jefatura_ventas(user) or puede_gestionar_site_surveys(user)):
            # Igual que proteger_site_survey_trabajo: PROYECTOS/DIRECCION no
            # amplían la consulta del levantamiento de un cotizador.
            own=ExpedienteServicio.objects.filter(Q(cotizador_responsable=user)|Q(pk__in=Cotizacion.objects.filter(creada_por=user,activo=True).values('expediente_id')))
            qs=qs.filter(Q(expediente_id__in=own.values('pk'))|Q(expediente__isnull=True,cotizador_asignado=user))
        add('Levantamientos (Site Survey)','VENTAS',[result('survey-'+str(o.pk),o.folio_externo,o.titulo_proyecto,
            'ventas:site_survey_detail','bi-clipboard-data',pk=o.pk) for o in matching(qs,('folio_externo','titulo_proyecto','cliente_nombre','tecnico_nombre','proyectista'),terms,('folio_externo',))])
    if enabled('PROYECTOS'):
        base = PreparacionServicioAlmacen.objects.filter(requisicion__activo=True,
            requisicion__expediente__isnull=False,
            requisicion__cotizacion__fecha_envio_proyectos__isnull=False,
            fecha_programada__isnull=False)
        qs = visits(base).order_by('-fecha_programada', '-pk')
        add('Visitas y servicios vinculados', 'PROYECTOS', [result('visita-'+str(o.pk),
            f'{o.requisicion.folio} · Visita {o.numero_visita}',
            f'{o.requisicion.cliente.nombre_comercial} · {o.requisicion.cotizacion.asunto}',
            'proyectos:consultar_programacion', 'bi-calendar-event', requisicion_pk=o.requisicion_id, pk=o.pk)
            for o in qs[:LIMIT+1]])
        # El detalle de requisición permite consulta a Proyectos; no se usa
        # esta relación para ampliar la bandeja restringida de Ventas.
        qs = RequisicionMaterialVenta.objects.filter(activo=True, pk__in=visits(base).order_by().values('requisicion_id')).select_related('cliente')
        add('Servicios relacionados con visitas', 'PROYECTOS', [result('requisicion-'+str(o.pk),o.folio,
            o.cliente.nombre_comercial,'proyectos:requisicion_detail','bi-kanban',pk=o.pk)
            for o in qs.order_by('-pk')[:LIMIT+1]])
    if enabled('ALMACEN'):
        if almacen_visible('preparacion_servicio'):
            base = PreparacionServicioAlmacen.objects.filter(requisicion__activo=True).exclude(requisicion__estado='GENERADA').filter(
                Q(numero_visita=1)|Q(fecha_solicitud__isnull=False))
            qs = visits(base).order_by('-pk')
            add('Preparaciones y servicios de Almacén','ALMACEN',[result('preparacion-'+str(o.pk),
                f'{o.requisicion.folio} · Visita {o.numero_visita}',o.requisicion.cliente.nombre_comercial,
                'almacen:preparacion_servicio','bi-box-seam',pk=o.pk) for o in qs[:LIMIT+1]])
            # La ruta de impresión del vale registra un evento y puede cambiar su
            # estado. Se enlaza a la preparación autorizada, no a la impresión.
            qs=ValeSalidaAlmacen.objects.filter(preparacion__in=base.order_by().values('pk')).filter(
                term_filter(('folio','recibido_por_nombre','preparacion__requisicion__folio',
                    'preparacion__requisicion__cotizacion__folio'),terms) |
                Q(instaladores__in=vale_people.values('pk')) | Q(receptor_persona_id__in=people.values('pk'))
            ).distinct().select_related('preparacion__requisicion__cliente')
            add('Vales de salida (consulta de preparación)','ALMACEN',[result('vale-'+str(o.pk),o.folio,
                f'{o.preparacion.requisicion.cliente.nombre_comercial} · {o.get_estado_display()}',
                'almacen:preparacion_servicio','bi-receipt',pk=o.preparacion_id) for o in qs.order_by('-pk')[:LIMIT+1]])
        if almacen_visible('entrega_interna_detalle'):
            qs=EntregaInternaAlmacen.objects.filter(term_filter(('folio',),terms)|Q(trabajador_id__in=workers.values('pk'))).select_related('trabajador')
            add('Entregas internas','ALMACEN',[result('entrega-'+str(o.pk),o.folio,o.trabajador.nombre_completo,
                'almacen:entrega_interna_detalle','bi-box-arrow-right',pk=o.pk) for o in qs.order_by('-pk')[:LIMIT+1]])
        if almacen_visible('paqueteria_detalle'):
            qs=PaqueteAlmacen.objects.filter(term_filter(('folio','descripcion_contenido','orden_compra_esperada__folio'),terms)|
                Q(trabajador_destinatario_id__in=workers.values('pk')))
            add('Paquetería relacionada','ALMACEN',[result('paquete-'+str(o.pk),o.folio,o.get_estado_display(),
                'almacen:paqueteria_detalle','bi-box',pk=o.pk) for o in qs.order_by('-pk')[:LIMIT+1]])
        if almacen_visible('ubicacion_detail'):
            add('Ubicaciones físicas','ALMACEN',[result('ubicacion-'+str(o.pk),o.nombre,o.codigo,
                'almacen:ubicacion_detail','bi-geo-alt',pk=o.pk) for o in matching(UbicacionAlmacen.objects.filter(activo=True),('nombre','codigo','rack'),terms,('codigo','nombre'))])
        if almacen_visible('unidad_longitudinal_detalle'):
            qs=UnidadLongitudinalAlmacen.objects.select_related('existencia__producto','plan_preparatorio__producto')
            add('Bobinas y tramos individuales','ALMACEN',[result('unidad-'+str(o.codigo),o.identificador,o.producto.nombre,
                'almacen:unidad_longitudinal_detalle','bi-rulers',pk=o.producto.pk,codigo=o.codigo) for o in matching(qs,('identificador',),terms,('identificador',))])
    if enabled('COMPRAS'):
        from apps.compras.models import SolicitudCompra, CotizacionProveedor, OrdenCompra, EnvioOrdenCompra
        qs=SolicitudCompra.objects.filter(activo=True).filter(term_filter(('requisicion_origen__folio',
            'requisicion_origen__cotizacion__folio','requisicion_origen__cliente__nombre_comercial'),terms)|Q(solicitada_por_id__in=user_ids))
        add('Compras vinculadas a servicios','COMPRAS',[result('compra-'+str(o.pk),o.folio,o.get_estado_display(),
            'compras:solicitud_detalle','bi-cart',pk=o.pk) for o in qs.order_by('-pk')[:LIMIT+1]])
        qs=CotizacionProveedor.objects.select_related('proveedor','solicitud')
        add('Cotizaciones de proveedores','COMPRAS',[result('oferta-'+str(o.pk),o.referencia or o.solicitud.folio,o.proveedor.nombre,
            'compras:cotizacion_detalle','bi-file-earmark-text',pk=o.pk) for o in matching(qs,('referencia','proveedor__nombre','solicitud__folio'),terms,('referencia',))])
        qs=EnvioOrdenCompra.objects.filter(term_filter(('guia','orden__folio'),terms)).exclude(guia='').select_related('orden')
        add('Guías de envío de Compras','COMPRAS',[result('guia-'+str(o.pk),o.guia,
            f'{o.orden.folio} · {o.paqueteria}', 'compras:orden_detalle','bi-truck',pk=o.orden_id) for o in qs.order_by('-pk')[:LIMIT+1]])
    if enabled('LICITACIONES'):
        from apps.licitaciones.models import ExpedienteLicitacion
        qs=ExpedienteLicitacion.objects.filter(Q(responsable_id__in=user_ids)|term_filter(('dependencia__siglas',),terms))
        add('Licitaciones relacionadas','LICITACIONES',[result('lic-'+str(o.uuid),o.folio,o.objeto,
            'licitaciones:expediente_detalle','bi-folder',uuid=o.uuid) for o in qs.order_by('-pk')[:LIMIT+1]])


        # Modelos incorporados por LIC-UX-LIC-30/31; si no están instalados,
        # se omiten estos proveedores, sin impedir el resto de la búsqueda.
        from django.apps import apps
        try:
            Guarantee=apps.get_model('licitaciones','GarantiaLicitacion')
            Series=apps.get_model('licitaciones','SerieRecepcionLicitacion')
        except LookupError:
            Guarantee=Series=None
        if Guarantee is not None:
            series=Series.objects.filter(term_filter(('serie','normalizada'),terms)).order_by()
            qs=Guarantee.objects.filter(sustituida_por__isnull=True).filter(
                term_filter(('nombre','emisor','contrato__numero','contrato__expediente__folio'),terms)|
                Q(series__in=series.values('pk'))).distinct().select_related('contrato__expediente')
            add('Garantías documentadas','LICITACIONES',[result('garantia-'+str(o.pk),o.nombre,
                f'{o.contrato.expediente.folio} · {o.get_tipo_display()}',
                'licitaciones:garantia_historial','bi-shield-check',pk=o.pk) for o in qs.order_by('-pk')[:LIMIT+1]])
            qs=series.select_related('recepcion__logistica__adquisicion__fallo__expediente')
            add('Equipos identificados por serie','LICITACIONES',[result('serie-'+str(o.pk),o.serie,
                f'{o.recepcion.logistica.adquisicion.fallo.expediente.folio} · Equipo recibido',
                'licitaciones:expediente_detalle','bi-upc-scan',uuid=o.recepcion.logistica.adquisicion.fallo.expediente.uuid)
                for o in qs.order_by('-pk')[:LIMIT+1]])


def rank_groups(groups, query):
    """Prioriza folios/nombres exactos; elimina resultados idénticos sin cambiar permisos."""
    needle=norm(query)
    def rank(item):
        title=norm(item['title'])
        return 0 if title==needle else 1 if title.startswith(needle) else 2
    for g in groups:
        g['items'].sort(key=rank)
    groups.sort(key=lambda g:min((rank(i) for i in g['items']),default=3))
    seen=set()
    for g in groups:
        new=[]
        for item in g['items']:
            if item['id'] not in seen:
                seen.add(item['id']);new.append(item)
        g['items']=new
    return [g for g in groups if g['items']]


@never_cache
@require_GET
def busqueda_global(request):
    user=request.user
    if not user.is_authenticated or not user.is_active:
        return response({'error':'Inicia sesión para buscar.'},401)
    query=' '.join(request.GET.get('q','')[:100].split())
    category=request.GET.get('area','')
    if category and category not in {m[0] for m in MODULES}:
        return response({'error':'Área no válida.'},400)
    if len(query.split())>6:
        return response({'error':'Utiliza hasta seis palabras.'},400)
    areas=[{'key':m[0],'label':m[1]} for m in MODULES if usuario_tiene_permiso(user,m[0],'ver')]
    return response({'groups':buscar(user,query,category),'areas':areas})
