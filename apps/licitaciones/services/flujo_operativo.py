# LIC-UX-LIC-19
"""Orientación de solo lectura a partir de los controles de negocio existentes.
No autoriza, crea ni modifica registros. Las operaciones conservan sus permisos.
"""
from django.urls import reverse
from django.core.exceptions import ValidationError
from apps.sistema.services.permisos_service import (
    usuario_tiene_permiso, obtener_perfil_usuario, roles_efectivos_perfil,
)
from .transferencia_economica import estado_economico
from .revision import preparar_revision
from .facturacion import acceso_finanzas_licitacion, preparar_partidas
from apps.finanzas.services.permisos_prefacturas import puede_crear_prefactura, puede_editar_prefactura
from apps.finanzas.services.prefacturas import prefacturas_visibles_para  # LIC-UX-LIC-20
from .logistica import filas as filas_logistica
from .pagos import importes


def orientar(e, actor, pagina=''):
    tareas=[]; hechos=[]
    def permiso(modulo, accion='ver'):
        return usuario_tiene_permiso(actor, modulo, 'ver') and usuario_tiene_permiso(actor, modulo, accion)
    lic=lambda accion='ver': permiso('LICITACIONES', accion)
    def direccion(accion='autorizar'):
        return (permiso('DIRECCION', 'autorizar') and permiso('DIRECCION', accion)
                and any(x.area=='DIRECCION' for x in roles_efectivos_perfil(obtener_perfil_usuario(actor))))
    def ruta(nombre, pk=None, externo=False, ancla=''):
        if externo:
            kwargs={'pk':pk} if pk is not None else {}
        else:
            kwargs={'uuid':e.uuid}
            if pk is not None: kwargs['pk']=pk
        return reverse(nombre,kwargs=kwargs)+('#'+ancla if ancla else '')
    def local(nombre, pk=None, ancla=''):
        return ruta('licitaciones:'+nombre, pk, ancla=ancla)
    def tarea(titulo, detalle, area, url, accion, disponible=True, espera=False, notas=None):
        tareas.append(dict(titulo=titulo,detalle=detalle,area=area,url=url,accion=accion,
                           disponible=bool(disponible),espera=bool(espera),notas=notas or []))
    def compra_url(a):return local('adquisicion_detalle',a.pk)
    def externa(nombre, pk, habilitada, alternativa):
        return ruta(nombre,pk,externo=True) if habilitada else alternativa
    estado=e.estado
    hechos.append('Expediente registrado')
    if estado in ('CERRADA','CANCELADA','NO_PARTICIPA'):
        hechos.append('Expediente concluido: consulta histórica')
    elif estado=='BORRADOR':
        tarea('Solicitar autorización de participación','Explica por qué conviene participar. Dirección debe aprobar antes de preparar la oferta.','Licitaciones',local('expediente_detalle',ancla='licHistorial'),'Solicitar autorización',lic('enviar'))
    elif estado=='PENDIENTE_AUTORIZACION':
        tarea('Esperar decisión de participación','La solicitud ya fue enviada. No vuelvas a registrarla.','Dirección',externa('direccion:autorizaciones_licitaciones',None,direccion(),local('expediente_detalle',ancla='licHistorial')),'Consultar solicitud',direccion(),True)
    elif estado=='EN_PREPARACION':
        hechos.append('Participación autorizada')
        eco=estado_economico(e)
        _, errores, _, _=preparar_revision(e)
        doc=[x for x in errores if x.startswith('Identifica al menos') or ': documento empresarial' in x or ': archivo no disponible' in x or ': falta cargar' in x]
        if doc:
            tarea('Completar documentación','Identifica requisitos de las bases y adjunta o reutiliza los documentos que falten.','Licitaciones',local('expediente_documentos'),'Abrir documentación',lic('editar'),notas=doc)
        else: hechos.append('Control documental obligatorio sin pendientes detectados')
        if eco['errores']:
            tarea('Completar investigación de mercado',f"{eco['seleccionadas']} de {eco['partidas']} partidas con oferta seleccionada. Registra partidas, agrega cotizaciones y elige ofertas vigentes.",'Licitaciones',local('expediente_mercado'),'Abrir investigación',lic('editar'),notas=eco['errores'])
        else:
            hechos.append('Investigación de mercado completa')
            if not eco['vigente']:
                tarea('Solicitar propuesta económica','Los costos están listos. En Investigación de mercado utiliza Enviar a Dirección.','Licitaciones',local('expediente_mercado'),'Enviar a Dirección',lic('enviar'))
            elif not eco['liberada']:
                tarea('Elaborar y liberar propuesta económica','La solicitud ya está registrada; Dirección debe guardar y liberar la versión. Puedes avanzar con la documentación.','Dirección',reverse('direccion:propuesta_economica_licitacion',kwargs={'uuid':e.uuid}) if direccion() else local('expediente_economia'),'Consultar propuesta',direccion(),True)
            else:
                hechos.append('Propuesta económica liberada')
                if not errores:
                    tarea('Enviar propuesta a revisión final','Revisa la versión definitiva y envíala a Dirección.','Licitaciones',local('expediente_revision'),'Abrir revisión final',lic('enviar'))
                elif not doc or any(x not in doc for x in errores):
                    tarea('Resolver requisitos de revisión final','La propuesta económica está liberada; consulta los controles pendientes antes de enviarla.','Licitaciones',local('expediente_revision'),'Consultar requisitos',lic('enviar'),notas=errores)
    elif estado=='EN_REVISION':
        hechos.extend(['Participación autorizada','Propuesta enviada a revisión final'])
        tarea('Esperar autorización final','Dirección debe resolver la versión enviada. Si la devuelve, aparecerán nuevamente las actividades de preparación.','Dirección',externa('direccion:revisiones_finales_licitaciones',None,direccion(),local('expediente_revision')),'Consultar revisión',direccion(),True)
    elif estado=='LISTA_PARA_PRESENTAR':
        hechos.append('Propuesta autorizada internamente')
        tarea('Registrar presentación oficial','Presenta la propuesta ante la dependencia y registra el acuse una vez que haya ocurrido.','Licitaciones',local('expediente_seguimiento',ancla='licPresentacionSeccion'),'Registrar presentación',lic('editar'))
    elif estado=='EN_ESPERA_FALLO':
        hechos.append('Presentación oficial registrada')
        tarea('Registrar fallo oficial','Cuando la dependencia publique el resultado, registra la adjudicación total, parcial o sin adjudicación y adjunta el documento.','Licitaciones',local('expediente_seguimiento',ancla='licFallo'),'Registrar fallo',lic('editar'))
    elif estado=='EN_CUMPLIMIENTO':
        from .cierre import evaluar
        d=evaluar(e)
        fallo=d['fallo']; contrato=d['contrato']; fiscal=d['fiscal']; sol=d['solicitud']
        checks={x['nombre']:x for x in d['checks']}
        if not d['adjudicada']:
            tarea('Revisar fallo registrado','No existe un fallo adjudicado utilizable. No se pueden generar compras ni entregas.','Licitaciones',local('expediente_seguimiento'),'Consultar fallo',False,True)
        else:
            hechos.append('Fallo adjudicado: '+fallo.get_resultado_display())
            compras=list(fallo.adquisiciones.select_related('logistica').prefetch_related('logistica__recepciones').order_by('pk'))
            if not compras:
                tarea('Generar adquisiciones','Recupera automáticamente las partidas adjudicadas y los proveedores de la investigación. No vuelvas a capturar los productos.','Licitaciones',local('expediente_adquisiciones',ancla='licGenerarAdq'),'Preparar adquisiciones',lic('editar'))
            else: hechos.append(f'{len(compras)} adquisiciones generadas')
            if not contrato:
                tarea('Registrar contrato oficial','Actividad paralela a las compras: adjunta el contrato firmado existente, no redactes otro. Registra únicamente sus datos nuevos y los plazos.','Licitaciones',local('expediente_cumplimiento',ancla='licContratoSeccion'),'Registrar contrato',lic('editar'))
            else:
                hechos.append('Contrato registrado')
                if not contrato.obligaciones_revisadas_en:  # LIC-UX-LIC-29
                    tarea('Revisar obligaciones del contrato','Confirma las obligaciones adicionales exigidas por el contrato o que no existen. Las entregas y la facturación pueden continuar según sus propios requisitos.','Licitaciones',local('expediente_cumplimiento',ancla='licObligacionesSeccion'),'Revisar obligaciones',lic('editar'))
                pendientes=[x for x in d['obligaciones'] if not x.cumplida_en]
                if pendientes:
                    tarea('Atender obligaciones contractuales',f'{len(pendientes)} obligaciones registradas pendientes. Consulta fechas y evidencias; no marques como cumplido lo que aún no ocurrió.','Licitaciones',local('expediente_cumplimiento',ancla='licObligacionesSeccion'),'Consultar obligaciones',lic('editar'),notas=[x.nombre for x in pendientes])
            for a in compras:
                prov=a.proveedor_nombre; url=compra_url(a); pagado,saldo=importes(a)
                if a.estado=='BORRADOR':
                    tarea('Revisar adquisición · '+prov,'Confirma disponibilidad, precio actual, IVA y evidencia de cotización. Guarda y solicita autorización de pago.','Licitaciones',url+'#licAdqForm','Revisar y solicitar pago',lic('editar') and lic('enviar'))
                elif a.estado=='PENDIENTE_PAGO':
                    tarea('Autorizar pago · '+prov,'La solicitud ya fue enviada. Dirección debe autorizar o devolverla.','Dirección',externa('direccion:adquisicion_licitacion_detalle',a.pk,direccion(),url),'Consultar autorización',direccion() and a.solicitado_por_id!=actor.pk,True)
                elif a.estado in ('PAGO_AUTORIZADO','PAGO_PARCIAL') and saldo>0:
                    tarea('Registrar pago · '+prov,f'Importe pendiente: {saldo:,.2f} {a.moneda}. Registrar únicamente transferencias realmente realizadas.','Dirección',externa('direccion:adquisicion_licitacion_detalle',a.pk,direccion(),url),'Consultar pago',direccion('registrar_pago'),True)
                log=getattr(a,'logistica',None)
                if not log: continue
                lf=filas_logistica(log)
                if any(x['pendiente']>0 for x in lf):
                    if log.estado_envio=='ESPERADO':
                        tarea('Confirmar envío o servicio · '+prov,'Confirma el envío directamente con el proveedor. Registra transportista, guía y llegada prevista, o identifica partidas sin recepción física. Almacén recibirá el aviso de Licitaciones.','Licitaciones',url+'#licFlujoLogistica','Registrar seguimiento',lic('editar'))  # LIC-UX-LIC-13
                    tarea('Recibir material · '+prov,'Almacén registra las cantidades realmente recibidas para esta licitación, sin ingresarlas al inventario general. Si aún no llegan, permanece pendiente.','Almacén',externa('almacen:paqueteria_licitacion',a.pk,permiso('ALMACEN'),url),'Consultar recepción',permiso('ALMACEN','preparar_material'),True)
                rec=list(log.recepciones.all())
                if any(not x.entregado_en and not x.solicitado_en for x in rec):
                    tarea('Solicitar liberación · '+prov,'Ya hay material en resguardo. Solicita su entrega en el apartado de recepción de esta adquisición.','Licitaciones',url+'#licFlujoLogistica','Solicitar entrega',lic('enviar'))
                if any(not x.entregado_en and x.solicitado_en for x in rec):
                    tarea('Liberar material · '+prov,'La entrega fue solicitada. Almacén debe confirmar la salida física al responsable.','Almacén',externa('almacen:paqueteria_licitacion',a.pk,permiso('ALMACEN'),url),'Consultar liberación',permiso('ALMACEN','entregar_material'),True)
            if checks['Pagos a proveedores']['ok']: hechos.append('Pagos a proveedores conciliados')
            if checks['Logística y resguardo']['ok']: hechos.append('Materiales liberados / servicios no físicos identificados')
            if contrato and any(x['disponible']>0 and x['pendiente']>0 for x in d['filas']):
                tarea('Registrar entrega a la dependencia','Hay cantidades liberadas disponibles. Registra lo realmente entregado y aceptado con su evidencia; puedes registrar entregas parciales.','Licitaciones',local('expediente_cumplimiento',ancla='licEntregasSeccion'),'Registrar entrega',lic('editar'))
            if checks['Entregas contractuales']['ok']: hechos.append('Entregas contractuales completas')
            elif contrato and not any(x['disponible']>0 and x['pendiente']>0 for x in d['filas']):
                tarea('Entrega contractual pendiente','Todavía no hay cantidades liberadas para registrar una nueva entrega, o falta evidencia. Revisa las adquisiciones y el detalle contractual.','Licitaciones / Almacén',local('expediente_cumplimiento',ancla='licEntregasSeccion'),'Consultar cantidades',False,True)
            if not sol and contrato and checks['Entregas contractuales']['ok']:
                try: preparar_partidas(fallo,contrato)
                except ValidationError as exc:
                    tarea('Revisar condiciones de facturación','La validación fiscal actual impide generar la solicitud. No se cambiarán automáticamente los importes oficiales.','Licitaciones / Finanzas',local('expediente_facturacion'),'Consultar motivo',False,True,exc.messages)
                else:
                    tarea('Facturar','Confirma los datos fiscales y el vencimiento; continúa directamente al facturador con los importes adjudicados.','Licitaciones',local('expediente_facturacion'),'Facturar',lic() and acceso_finanzas_licitacion(actor) and puede_crear_prefactura(actor))
            elif sol:
                hechos.append('Datos de facturación registrados')
                fin=acceso_finanzas_licitacion(actor)
                pf=sol.prefactura if sol.prefactura_id else None
                visible=bool(fin and pf and prefacturas_visibles_para(actor).filter(pk=pf.pk).exists())
                propio=bool(visible and pf.responsable_id==actor.pk and puede_editar_prefactura(actor))
                responsable=str(pf.responsable) if pf else ''
                if not pf:
                    listo=fin and puede_crear_prefactura(actor)
                    tarea('Preparar factura','Completa claves SAT y condiciones fiscales. No se necesita otra autorización.','Licitaciones',externa('finanzas:licitacion_preparar',sol.pk,listo,local('expediente_facturacion')),'Abrir facturador',listo,not listo)
                elif not fiscal['factura']:
                    if propio:
                        nombre='finanzas:licitacion_cobros' if pf.lista_revision else 'finanzas:prefactura_editar'
                        pk=sol.pk if pf.lista_revision else pf.pk
                        tarea('Registrar CFDI' if pf.lista_revision else 'Completar factura','Adjunta el XML timbrado externamente.' if pf.lista_revision else 'Completa los datos fiscales y guarda la versión para registrar su CFDI.','Licitaciones',ruta(nombre,pk,externo=True),'Registrar CFDI' if pf.lista_revision else 'Abrir facturador')
                    else:
                        tarea('Factura en preparación','Responsable del documento: '+responsable+'. No generes una segunda factura.','Licitaciones',externa('finanzas:licitacion_cobros',sol.pk,visible,local('expediente_facturacion')),'Consultar facturación',False,True)
                else:
                    hechos.append('CFDI registrado')
                    if fiscal['saldo']!=0 or fiscal['complementos_pendientes']:
                        tarea('Conciliar cobros y complementos',f"Saldo: {fiscal['saldo']:,.2f} {fallo.moneda}. Complementos pendientes: {fiscal['complementos_pendientes']}.",'Licitaciones',externa('finanzas:licitacion_cobros',sol.pk,visible,local('expediente_facturacion')),'Registrar / consultar cobros',propio,not propio)
                    else: hechos.append('Cobranza y complementos conciliados')
            if d['listo']:
                tarea('Formalizar cierre del expediente','Los controles existentes están completos. Confirma que las obligaciones aplicables fueron registradas y formaliza el cierre.','Licitaciones',local('expediente_cierre'),'Revisar y cerrar',lic('autorizar'))
            elif not tareas:
                tarea('Resolver controles de cierre','Consulta los requisitos pendientes y sus evidencias.','Licitaciones',local('expediente_cierre'),'Consultar pendientes',False,True, [x['detalle'] for x in d['checks'] if not x['ok']])
    # Primero las actividades ejecutables por el usuario; las dependencias externas no ocultan otras tareas.
    tareas.sort(key=lambda x:(not x['disponible'],x['espera']))
    return dict(principal=tareas[0] if tareas else None,otras=tareas[1:],hechos=hechos,folio=e.folio,estado=e.get_estado_display(),mesa=local('expediente_detalle'),pagina=pagina)
