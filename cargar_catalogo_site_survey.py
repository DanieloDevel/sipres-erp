from decimal import Decimal

from django.utils import timezone

from apps.ventas.models import (
    ClaveSAT,
    UnidadSAT,
    ProductoCotizable,
    PrecioProductoCotizable,
)


def crear_clave_sat(clave, descripcion):
    obj, _ = ClaveSAT.objects.update_or_create(
        clave=clave,
        defaults={
            'descripcion': descripcion,
            'activo': True,
        }
    )
    return obj


def crear_unidad_sat(clave, descripcion):
    obj, _ = UnidadSAT.objects.update_or_create(
        clave=clave,
        defaults={
            'descripcion': descripcion,
            'activo': True,
        }
    )
    return obj


def crear_producto(data):
    clave_sat = ClaveSAT.objects.filter(clave=data['clave_sat']).first()
    unidad_sat = UnidadSAT.objects.filter(clave=data['unidad_sat']).first()

    producto, creado = ProductoCotizable.objects.update_or_create(
        codigo_interno=data['codigo_interno'],
        defaults={
            'nombre': data['nombre'],
            'descripcion_cotizacion': data['descripcion_cotizacion'],
            'descripcion_interna': data.get('descripcion_interna', ''),
            'tipo': data['tipo'],
            'unidad_cotizacion': data['unidad_cotizacion'],
            'clave_sat': clave_sat,
            'unidad_sat': unidad_sat,
            'marca': data.get('marca', ''),
            'modelo': data.get('modelo', ''),
            'medida': data.get('medida', ''),
            'peso': data.get('peso', ''),
            'especificaciones': data.get('especificaciones', ''),
            'mostrar_imagen_cotizacion': data.get('mostrar_imagen_cotizacion', True),
            'margen_predeterminado': Decimal('35.00'),
            'requiere_actualizacion_precio': True,
            'activo': True,
        }
    )

    PrecioProductoCotizable.objects.update_or_create(
        producto=producto,
        vigente=True,
        defaults={
            'costo': Decimal('0.00'),
            'precio_unitario': Decimal('0.00'),
            'moneda': PrecioProductoCotizable.Moneda.MXN,
            'proveedor_referencia': 'Pendiente de actualizar',
            'fecha_vigencia': timezone.localdate(),
            'observaciones': 'Carga inicial desde Site Survey. Pendiente capturar costo y precio real.',
            'activo': True,
        }
    )

    estado = 'creado' if creado else 'actualizado'
    print(f'{producto.codigo_interno} - {producto.nombre} ({estado})')


# =========================
# UNIDADES SAT BASE
# =========================

crear_unidad_sat('H87', 'Pieza')
crear_unidad_sat('MTR', 'Metro')
crear_unidad_sat('E48', 'Unidad de servicio')
crear_unidad_sat('ACT', 'Actividad')
crear_unidad_sat('XLT', 'Lote')


# =========================
# CLAVES SAT BASE
# =========================

crear_clave_sat('39122245', 'Interruptor magnético')
crear_clave_sat('26121634', 'Cable de comunicación / señal para alarma o control')
crear_clave_sat('39131714', 'Canaletas para cables')
crear_clave_sat('39131706', 'Conducto eléctrico')
crear_clave_sat('40183002', 'Tubería de plástico PVC')
crear_clave_sat('39121330', 'Caja de distribución eléctrica')
crear_clave_sat('31162906', 'Abrazaderas de manguera o tubo')
crear_clave_sat('31162800', 'Ferretería en general')
crear_clave_sat('31201500', 'Cinta adhesiva')
crear_clave_sat('31201600', 'Otros adhesivos y selladores')
crear_clave_sat('26121609', 'Cable de redes')
crear_clave_sat('43223309', 'Panel de conexión para redes / patch panel')
crear_clave_sat('43223300', 'Dispositivos y equipos para instalación de conectividad de redes y Datacom')
crear_clave_sat('43222612', 'Interruptores de red')
crear_clave_sat('45121501', 'Cámaras')
crear_clave_sat('43222600', 'Equipo de servicio de red')
crear_clave_sat('43201803', 'Unidades de disco duro')
crear_clave_sat('39121108', 'Accesorios del panel de control o distribución')
crear_clave_sat('72151605', 'Servicio de cableado para video, datos y voz')
crear_clave_sat('81111800', 'Servicios de sistemas y administración de componentes de sistemas')
crear_clave_sat('46171604', 'Sistemas de alarma')


# =========================
# PRODUCTOS DEL SITE SURVEY ACTUAL
# =========================

productos = [
    {
        'codigo_interno': 'MAT-ALARMA-CONTACTO-MAG-SF2033',
        'nombre': 'Contacto magnético SF-2033',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '39122245',
        'unidad_sat': 'H87',
        'marca': 'SFIRE',
        'modelo': 'SF-2033',
        'descripcion_cotizacion': 'Suministro de contacto magnético para puerta y ventana, modelo SF-2033, marca SFIRE.',
        'especificaciones': 'Contacto magnético para sistema de alarma alámbrica en puertas y ventanas.',
    },
    {
        'codigo_interno': 'MAT-ALARMA-CABLE-2X18-AWG',
        'nombre': 'Cable 2x18 AWG para alarma',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'MTS',
        'clave_sat': '26121634',
        'unidad_sat': 'MTR',
        'modelo': '2114-5501/500',
        'descripcion_cotizacion': 'Suministro de cable 2x18 AWG para sistema de alarma alámbrica.',
        'especificaciones': 'Cable para conexión de dispositivos de alarma, sensores, contactos magnéticos y panel.',
    },
    {
        'codigo_interno': 'MAT-CAN-PVC-10X19-BLANCA',
        'nombre': 'Canaleta PVC 10x19 blanca',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '39131714',
        'unidad_sat': 'H87',
        'medida': '10x19 x 2.5 m',
        'descripcion_cotizacion': 'Suministro de canaleta PVC 10x19 x 2.5 m color blanco.',
        'especificaciones': 'Canaleta de PVC para conducción y protección de cableado.',
    },
    {
        'codigo_interno': 'MAT-POLIFLEX-3-4',
        'nombre': 'Poliflex 3/4',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'MTS',
        'clave_sat': '40183002',
        'unidad_sat': 'MTR',
        'medida': '3/4"',
        'descripcion_cotizacion': 'Suministro de poliflex de 3/4 para canalización de cableado.',
        'especificaciones': 'Tubería flexible de PVC para canalización.',
    },
    {
        'codigo_interno': 'MAT-REG-PVC-3-4-TAPA',
        'nombre': 'Registro PVC 3/4 con tapa',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '39121330',
        'unidad_sat': 'H87',
        'medida': '3/4"',
        'descripcion_cotizacion': 'Suministro de registro de PVC 3/4 con tapa.',
        'especificaciones': 'Caja/registro para canalización y protección de conexiones.',
    },
    {
        'codigo_interno': 'MAT-ABRAZADERA-OMEGA-3-4',
        'nombre': 'Abrazadera omega 3/4',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '31162906',
        'unidad_sat': 'H87',
        'medida': '3/4"',
        'descripcion_cotizacion': 'Suministro de abrazadera omega para tubería de 3/4.',
        'especificaciones': 'Abrazadera para fijación de poliflex, conduit o canalización.',
    },
    {
        'codigo_interno': 'MAT-MISC-ALARMA-LOTE',
        'nombre': 'Misceláneos para instalación de alarma',
        'tipo': ProductoCotizable.TipoConcepto.MISCELANEO,
        'unidad_cotizacion': 'LOTE',
        'clave_sat': '31162800',
        'unidad_sat': 'XLT',
        'descripcion_cotizacion': 'Suministro de lote de misceláneos para instalación: acrilastic, cinta de aislar, taquetes, pijas y silicón caliente.',
        'especificaciones': 'Consumibles y materiales menores de instalación.',
    },

    # =========================
    # PRODUCTOS DEL SITE SURVEY SISTEMA
    # =========================

    {
        'codigo_interno': 'MAT-RED-CABLE-UTP-CAT6',
        'nombre': 'Cable UTP Cat6',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'MTS',
        'clave_sat': '26121609',
        'unidad_sat': 'MTR',
        'modelo': 'Cat6',
        'descripcion_cotizacion': 'Suministro de cable UTP categoría 6 para instalación de red de datos.',
        'especificaciones': 'Cable UTP Cat6 para transmisión de voz y datos.',
    },
    {
        'codigo_interno': 'EQ-RED-PATCH-PANEL-24P-CAT6',
        'nombre': 'Patch panel 24 puertos Cat6',
        'tipo': ProductoCotizable.TipoConcepto.EQUIPO,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '43223309',
        'unidad_sat': 'H87',
        'modelo': '24 puertos Cat6',
        'descripcion_cotizacion': 'Suministro de patch panel categoría 6 de 24 puertos para red de datos.',
        'especificaciones': 'Panel de parcheo para administración de cableado estructurado.',
    },
    {
        'codigo_interno': 'MAT-RED-JACK-RJ45-CAT6',
        'nombre': 'Jack RJ45 Cat6',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '43223300',
        'unidad_sat': 'H87',
        'modelo': 'RJ45 Cat6',
        'descripcion_cotizacion': 'Suministro de jack RJ45 categoría 6 para punto de red.',
        'especificaciones': 'Conector hembra RJ45 para terminación de cableado estructurado.',
    },
    {
        'codigo_interno': 'MAT-CAN-PVC-2X1',
        'nombre': 'Canaleta PVC 2x1',
        'tipo': ProductoCotizable.TipoConcepto.MATERIAL,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '39131714',
        'unidad_sat': 'H87',
        'medida': '2x1',
        'descripcion_cotizacion': 'Suministro de canaleta PVC 2x1 para conducción de cableado.',
        'especificaciones': 'Canaleta plástica para organización y protección de cableado.',
    },
    {
        'codigo_interno': 'EQ-CCTV-CAMARA-IP-DOMO',
        'nombre': 'Cámara IP tipo domo',
        'tipo': ProductoCotizable.TipoConcepto.EQUIPO,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '45121501',
        'unidad_sat': 'H87',
        'descripcion_cotizacion': 'Suministro de cámara IP tipo domo para sistema de videovigilancia.',
        'especificaciones': 'Cámara IP tipo domo para CCTV / videovigilancia.',
    },
    {
        'codigo_interno': 'EQ-CCTV-NVR-8-CANALES',
        'nombre': 'NVR 8 canales',
        'tipo': ProductoCotizable.TipoConcepto.EQUIPO,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '43222600',
        'unidad_sat': 'H87',
        'modelo': '8 canales',
        'descripcion_cotizacion': 'Suministro de NVR de 8 canales para sistema de videovigilancia IP.',
        'especificaciones': 'Grabador de video en red para cámaras IP.',
    },
    {
        'codigo_interno': 'EQ-ENERGIA-UPS-1500VA',
        'nombre': 'UPS 1500VA',
        'tipo': ProductoCotizable.TipoConcepto.EQUIPO,
        'unidad_cotizacion': 'PZA',
        'clave_sat': '39121108',
        'unidad_sat': 'H87',
        'modelo': '1500VA',
        'descripcion_cotizacion': 'Suministro de UPS 1500VA para respaldo de energía de equipos de red o videovigilancia.',
        'especificaciones': 'Sistema de respaldo de energía para protección de equipos electrónicos.',
    },

    # =========================
    # SERVICIOS DEL SITE SURVEY
    # =========================

    {
        'codigo_interno': 'SERV-ALARMA-CONFIG-VISTA48LA',
        'nombre': 'Configuración y puesta en operación de sistema de alarma',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '46171604',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de configuración y puesta en operación de sistema de alarma alámbrica modelo VISTA-48LA, incluyendo verificación de continuidad del cableado existente, comprobación de sensores, contactos magnéticos, panel de alarma, sirena y protocolo de pruebas de funcionamiento.',
        'especificaciones': 'Servicio técnico especializado para sistema de alarma alámbrica.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-ALARMA-CONTACTOS-MAG',
        'nombre': 'Instalación y puesta en operación de contactos magnéticos',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '46171604',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de verificación, instalación y puesta en operación de contactos magnéticos en sistema de alarma alámbrica, incluyendo validación de cableado, fijación de dispositivos, conexión al sistema existente y pruebas de funcionalidad.',
        'especificaciones': 'Servicio técnico para integración de contactos magnéticos.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-ALARMA-TENDIDO-CABLEADO',
        'nombre': 'Tendido e instalación de cableado para contacto magnético',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '72151605',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de tendido e instalación de cableado para contacto magnético en sistema de alarma, contemplando canalización mediante poliflex de 3/4, suministro e instalación de cable 2x18 AWG, integración al sistema de alarma y pruebas básicas de continuidad.',
        'especificaciones': 'Servicio de cableado para sistema de alarma.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-CANALETA-ML',
        'nombre': 'Instalación de metro lineal de canaleta',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'ML',
        'clave_sat': '72151605',
        'unidad_sat': 'MTR',
        'descripcion_cotizacion': 'Servicio de instalación de metro lineal de canaleta 10x19 de PVC color blanco.',
        'especificaciones': 'Mano de obra para colocación de canaleta.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-RED-CABLEADO-ESTRUCTURADO',
        'nombre': 'Instalación de cableado estructurado',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '72151605',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de instalación de cableado estructurado, incluyendo tendido, organización, conexión y pruebas básicas de funcionamiento.',
        'especificaciones': 'Servicio para red de datos y voz.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-RED-CERTIFICACION-NODOS',
        'nombre': 'Certificación de nodos',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '72151605',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de certificación de nodos de red para validación de conectividad y desempeño del cableado estructurado.',
        'especificaciones': 'Pruebas y validación técnica de nodos de red.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-CCTV-MONTAJE-CAMARAS-IP',
        'nombre': 'Montaje y configuración de cámaras IP',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '81111800',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de montaje y configuración de cámaras IP para sistema de videovigilancia.',
        'especificaciones': 'Configuración técnica e integración de cámaras IP.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-CCTV-CONFIG-NVR',
        'nombre': 'Configuración de NVR',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '81111800',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de configuración de NVR para sistema de videovigilancia IP.',
        'especificaciones': 'Configuración de grabador de video en red.',
        'mostrar_imagen_cotizacion': False,
    },
    {
        'codigo_interno': 'SERV-RED-PRUEBAS-ENTREGA-TECNICA',
        'nombre': 'Pruebas de conectividad y entrega técnica',
        'tipo': ProductoCotizable.TipoConcepto.SERVICIO,
        'unidad_cotizacion': 'SERV',
        'clave_sat': '81111800',
        'unidad_sat': 'E48',
        'descripcion_cotizacion': 'Servicio de pruebas de conectividad, validación de funcionamiento y entrega técnica del sistema instalado.',
        'especificaciones': 'Pruebas finales y entrega técnica al cliente.',
        'mostrar_imagen_cotizacion': False,
    },
]


for item in productos:
    crear_producto(item)

print('')
print('Carga inicial de catálogo comercial terminada.')
print('Todos los productos quedaron con costo/precio 0.00 y requieren actualización de precio.')