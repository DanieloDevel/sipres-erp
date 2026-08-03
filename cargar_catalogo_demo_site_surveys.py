import os
import django
from decimal import Decimal

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.apps import apps
from django.db import transaction
from django.utils import timezone

from apps.ventas.models import ProductoCotizable
from apps.almacen.models import (
    AlmacenFisico,
    CategoriaAlmacen,
    UnidadMedidaAlmacen,
    UbicacionAlmacen,
    ProductoAlmacen,
    ExistenciaAlmacen,
)


def filtrar_campos(modelo, data):
    campos = {field.name for field in modelo._meta.fields}
    return {key: value for key, value in data.items() if key in campos}


def completar_campos_requeridos(modelo, data):
    for field in modelo._meta.fields:
        if field.name in data:
            continue

        if field.primary_key or getattr(field, "auto_created", False):
            continue

        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue

        if field.has_default() or field.blank or field.null:
            continue

        tipo = field.get_internal_type()

        if tipo in ["CharField", "SlugField"]:
            if field.name in ["codigo", "clave", "abreviatura"]:
                data[field.name] = f"DEMO-{modelo.__name__.upper()}"
            else:
                data[field.name] = "DEMO"

        elif tipo == "TextField":
            data[field.name] = "Registro demo"

        elif tipo == "BooleanField":
            data[field.name] = True

        elif tipo in ["IntegerField", "PositiveIntegerField", "SmallIntegerField", "PositiveSmallIntegerField"]:
            data[field.name] = 0

        elif tipo == "DecimalField":
            data[field.name] = Decimal("0.00")

        elif tipo == "DateField":
            data[field.name] = timezone.localdate()

        elif tipo == "DateTimeField":
            data[field.name] = timezone.now()

    return data


def update_or_create_seguro(modelo, lookup, defaults):
    lookup = filtrar_campos(modelo, lookup)
    defaults = filtrar_campos(modelo, defaults)

    datos_creacion = {
        **lookup,
        **defaults,
    }

    datos_creacion = completar_campos_requeridos(
        modelo,
        datos_creacion,
    )

    defaults_finales = {
        campo: valor
        for campo, valor in datos_creacion.items()
        if campo not in lookup
    }

    obj, creado = modelo.objects.update_or_create(
        **lookup,
        defaults=defaults_finales,
    )

    return obj, creado

def modelo_tiene_campo(modelo, campo):
    return any(field.name == campo for field in modelo._meta.fields)


def update_or_create_catalogo(modelo, codigo, nombre, defaults, extra_lookup=None):
    lookup = {}

    if codigo and modelo_tiene_campo(modelo, "codigo"):
        lookup["codigo"] = codigo
    elif codigo and modelo_tiene_campo(modelo, "clave"):
        lookup["clave"] = codigo
    elif codigo and modelo_tiene_campo(modelo, "abreviatura"):
        lookup["abreviatura"] = codigo
    else:
        lookup["nombre"] = nombre

    if extra_lookup:
        for campo, valor in extra_lookup.items():
            if modelo_tiene_campo(modelo, campo):
                lookup[campo] = valor

    defaults = {
        **defaults,
        "nombre": nombre,
    }

    if codigo and modelo_tiene_campo(modelo, "codigo"):
        defaults["codigo"] = codigo

    if codigo and modelo_tiene_campo(modelo, "clave"):
        defaults["clave"] = codigo

    if codigo and modelo_tiene_campo(modelo, "abreviatura"):
        defaults["abreviatura"] = codigo

    return update_or_create_seguro(
        modelo,
        lookup,
        defaults,
    )
    
def crear_almacen_base():
    almacen, _ = update_or_create_catalogo(
        AlmacenFisico,
        "ALM-DEMO",
        "Almacén demo Site Survey",
        {
            "descripcion": "Almacén de prueba para flujo Site Survey, Ventas y Almacén.",
            "activo": True,
        },
    )

    categorias = {}

    for codigo, nombre in [
        ("CCTV", "CCTV / Videovigilancia"),
        ("REDES", "Redes y cableado"),
        ("RACK", "Rack y telecomunicaciones"),
        ("CANALIZACION", "Canalización"),
        ("ENERGIA", "Energía y respaldo"),
        ("ALARMA", "Alarma vecinal"),
        ("FERRETERIA", "Ferretería e instalación"),
    ]:
        categoria, _ = update_or_create_catalogo(
            CategoriaAlmacen,
            codigo,
            nombre,
            {
                "descripcion": f"Categoría demo: {nombre}",
                "activo": True,
            },
        )
        categorias[codigo] = categoria

    unidades = {}

    for codigo, nombre in [
        ("PZA", "Pieza"),
        ("M", "Metro"),
        ("ML", "Metro lineal"),
        ("BOBINA", "Bobina"),
        ("CAJA", "Caja"),
        ("KIT", "Kit"),
        ("LOTE", "Lote"),
        ("SERV", "Servicio"),
    ]:
        unidad, _ = update_or_create_catalogo(
            UnidadMedidaAlmacen,
            codigo,
            nombre,
            {
                "abreviatura": codigo,
                "activo": True,
            },
        )
        unidades[codigo] = unidad

    ubicacion, _ = update_or_create_catalogo(
        UbicacionAlmacen,
        "DEMO-A1",
        "Rack demo A1",
        {
            "almacen": almacen,
            "descripcion": "Ubicación demo para productos de Site Survey.",
            "activo": True,
        },
        extra_lookup={
            "almacen": almacen,
        },
    )

    return almacen, categorias, unidades, ubicacion

PRODUCTOS_DEMO = [
    {
        "codigo": "CCTV-DOMO-DAHUA-4MP",
        "nombre": "Cámara IP domo Dahua 4MP",
        "descripcion": "Cámara IP tipo domo Dahua de 4 megapíxeles para videovigilancia.",
        "tipo_ventas": "EQUIPO",
        "categoria": "CCTV",
        "unidad": "PZA",
        "marca": "DAHUA",
        "modelo": "DH-IPC-HDW3449QM-S-IL",
        "costo": Decimal("1850.00"),
        "stock": Decimal("12.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CCTV-BULLET-DAHUA-2MP",
        "nombre": "Cámara IP bullet Dahua 2MP",
        "descripcion": "Cámara IP tipo bullet Dahua de 2 megapíxeles con lente de 2.8 mm.",
        "tipo_ventas": "EQUIPO",
        "categoria": "CCTV",
        "unidad": "PZA",
        "marca": "DAHUA",
        "modelo": "DH-IPC-HFW3249E-S-IL",
        "costo": Decimal("1650.00"),
        "stock": Decimal("8.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CCTV-BULLET-DAHUA-4MP",
        "nombre": "Cámara IP bullet Dahua 4MP",
        "descripcion": "Cámara IP tipo bullet Dahua de 4 megapíxeles para exterior.",
        "tipo_ventas": "EQUIPO",
        "categoria": "CCTV",
        "unidad": "PZA",
        "marca": "DAHUA",
        "modelo": "DH-IPC-HFW1431S1-A-S6",
        "costo": Decimal("1450.00"),
        "stock": Decimal("10.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CCTV-NVR-DAHUA-8CH",
        "nombre": "NVR Dahua 8 canales",
        "descripcion": "Grabador de video en red Dahua para sistema CCTV de hasta 8 canales.",
        "tipo_ventas": "EQUIPO",
        "categoria": "CCTV",
        "unidad": "PZA",
        "marca": "DAHUA",
        "modelo": "NVR-8CH",
        "costo": Decimal("3200.00"),
        "stock": Decimal("3.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CCTV-NVR-DAHUA-64CH",
        "nombre": "NVR Dahua 64 canales",
        "descripcion": "NVR Dahua 64 canales IP 8K para sistema de videovigilancia de alta capacidad.",
        "tipo_ventas": "EQUIPO",
        "categoria": "CCTV",
        "unidad": "PZA",
        "marca": "DAHUA",
        "modelo": "DHI-NVR5864-EI2",
        "costo": Decimal("24500.00"),
        "stock": Decimal("1.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CCTV-HDD-WD-PURPLE-8TB",
        "nombre": "Disco duro WD Purple 8TB",
        "descripcion": "Disco duro Western Digital Purple Pro de 8TB para videovigilancia.",
        "tipo_ventas": "EQUIPO",
        "categoria": "CCTV",
        "unidad": "PZA",
        "marca": "WESTERN DIGITAL",
        "modelo": "WD8002PURP",
        "costo": Decimal("4950.00"),
        "stock": Decimal("6.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "RED-CABLE-UTP-CAT6",
        "nombre": "Cable UTP Cat6 interior gris",
        "descripcion": "Cable UTP categoría 6 para instalación interior, bobina de 305 metros.",
        "tipo_ventas": "MATERIAL",
        "categoria": "REDES",
        "unidad": "BOBINA",
        "marca": "BELDEN",
        "modelo": "2412 008A1000",
        "costo": Decimal("4100.00"),
        "stock": Decimal("5.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "RED-PLUG-RJ45-CAT6",
        "nombre": "Plug RJ45 Cat6",
        "descripcion": "Plug RJ45 categoría 6 para cable UTP multifilar.",
        "tipo_ventas": "MATERIAL",
        "categoria": "REDES",
        "unidad": "CAJA",
        "marca": "INTELLINET",
        "modelo": "502344",
        "costo": Decimal("580.00"),
        "stock": Decimal("9.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "RED-PATCH-PANEL-CAT6-48P",
        "nombre": "Patch panel Cat6 48 puertos",
        "descripcion": "Patch panel Cat6 de 48 puertos para rack de telecomunicaciones.",
        "tipo_ventas": "EQUIPO",
        "categoria": "REDES",
        "unidad": "PZA",
        "marca": "BELDEN",
        "modelo": "AX103255",
        "costo": Decimal("7200.00"),
        "stock": Decimal("2.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "RED-SWITCH-POE-48P",
        "nombre": "Switch PoE 48 puertos",
        "descripcion": "Switch gigabit PoE+ administrable de 48 puertos para CCTV y red.",
        "tipo_ventas": "EQUIPO",
        "categoria": "REDES",
        "unidad": "PZA",
        "marca": "GRANDSTREAM",
        "modelo": "GWN7806P",
        "costo": Decimal("18800.00"),
        "stock": Decimal("1.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "RACK-45U-2POSTES",
        "nombre": "Rack de 2 postes 45U",
        "descripcion": "Rack estándar de 19 pulgadas, 45 unidades, fabricado en acero.",
        "tipo_ventas": "EQUIPO",
        "categoria": "RACK",
        "unidad": "PZA",
        "marca": "LINKEDPRO BY EPCOM",
        "modelo": "EIRL-5545",
        "costo": Decimal("6800.00"),
        "stock": Decimal("1.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "RACK-ORG-CABLES-2U",
        "nombre": "Organizador de cables 2U",
        "descripcion": "Organizador de cables para rack de 19 pulgadas con tapa plástica de 2U.",
        "tipo_ventas": "MATERIAL",
        "categoria": "RACK",
        "unidad": "PZA",
        "marca": "INTELLINET",
        "modelo": "16845",
        "costo": Decimal("650.00"),
        "stock": Decimal("4.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "RACK-PDU-6CONTACTOS",
        "nombre": "PDU rack 6 contactos",
        "descripcion": "Multicontacto horizontal PDU de 6 contactos para rack 19 pulgadas.",
        "tipo_ventas": "EQUIPO",
        "categoria": "ENERGIA",
        "unidad": "PZA",
        "marca": "LINKEDPRO BY EPCOM",
        "modelo": "HTCM1U6C",
        "costo": Decimal("1250.00"),
        "stock": Decimal("2.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "ENERGIA-NOBREAK-1500VA",
        "nombre": "No break 1500VA",
        "descripcion": "No break línea interactiva de 1500VA para respaldo de equipo de telecomunicaciones.",
        "tipo_ventas": "EQUIPO",
        "categoria": "ENERGIA",
        "unidad": "PZA",
        "marca": "TRIPP LITE BY EATON",
        "modelo": "SMART1500LCD",
        "costo": Decimal("5900.00"),
        "stock": Decimal("2.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CAN-CHAROLA-MALLA-66-150",
        "nombre": "Charola tipo malla 66/150 mm",
        "descripcion": "Charola tipo malla con acabado electro zinc para canalización de cableado.",
        "tipo_ventas": "MATERIAL",
        "categoria": "CANALIZACION",
        "unidad": "PZA",
        "marca": "CHAROFIL",
        "modelo": "MG-50-432EZ",
        "costo": Decimal("430.00"),
        "stock": Decimal("30.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CAN-TUBO-GALV-34",
        "nombre": "Tubo galvanizado pared delgada 3/4",
        "descripcion": "Tubo galvanizado pared delgada de 3/4 de pulgada para canalización.",
        "tipo_ventas": "MATERIAL",
        "categoria": "CANALIZACION",
        "unidad": "PZA",
        "marca": "GENÉRICO",
        "modelo": "TUBO-34",
        "costo": Decimal("115.00"),
        "stock": Decimal("80.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "CAN-REGISTRO-GALV-34",
        "nombre": "Registro galvanizado con tapa 3/4",
        "descripcion": "Registro galvanizado con tapa para canalización de 3/4 de pulgada.",
        "tipo_ventas": "MATERIAL",
        "categoria": "CANALIZACION",
        "unidad": "PZA",
        "marca": "GENÉRICO",
        "modelo": "REG-34",
        "costo": Decimal("85.00"),
        "stock": Decimal("60.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "FER-TAQUETE-EXP-38",
        "nombre": "Taquete expansor tipo Z 3/8",
        "descripcion": "Taquete expansor tipo Z de 3/8 x 2 pulgadas con tornillo.",
        "tipo_ventas": "MATERIAL",
        "categoria": "FERRETERIA",
        "unidad": "PZA",
        "marca": "ANCLO",
        "modelo": "ANC-Z-38T",
        "costo": Decimal("18.00"),
        "stock": Decimal("200.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "FER-MISCELANEOS-INST",
        "nombre": "Lote de misceláneos de instalación",
        "descripcion": "Lote de taquetes, cinchos, velcro, etiquetas, silicón y consumibles menores.",
        "tipo_ventas": "MATERIAL",
        "categoria": "FERRETERIA",
        "unidad": "LOTE",
        "marca": "GENÉRICO",
        "modelo": "MISC-INST",
        "costo": Decimal("850.00"),
        "stock": Decimal("5.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "ALM-ALARMA-VECINAL-SOLAR",
        "nombre": "Alarma vecinal solar WiFi/RF",
        "descripcion": "Alarma vecinal WiFi/RF con sonidos programables, sirena, estrobo y respaldo solar.",
        "tipo_ventas": "EQUIPO",
        "categoria": "ALARMA",
        "unidad": "PZA",
        "marca": "GENÉRICO",
        "modelo": "ALARMA-WIFI-RF-SOLAR",
        "costo": Decimal("7800.00"),
        "stock": Decimal("3.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "ALM-SIRENA-ESTROBO",
        "nombre": "Sirena con estrobo",
        "descripcion": "Sirena con estrobo integrado de alta visibilidad para sistema de alarma vecinal.",
        "tipo_ventas": "EQUIPO",
        "categoria": "ALARMA",
        "unidad": "PZA",
        "marca": "GENÉRICO",
        "modelo": "SIRENA-ESTROBO",
        "costo": Decimal("950.00"),
        "stock": Decimal("6.00"),
        "relacionar_almacen": True,
    },
    {
        "codigo": "ALM-PANEL-SOLAR-50W",
        "nombre": "Panel solar 50W",
        "descripcion": "Panel solar de 50W para respaldo energético de sistema de alarma vecinal.",
        "tipo_ventas": "EQUIPO",
        "categoria": "ENERGIA",
        "unidad": "PZA",
        "marca": "GENÉRICO",
        "modelo": "SOLAR-50W",
        "costo": Decimal("1450.00"),
        "stock": Decimal("5.00"),
        "relacionar_almacen": True,
    },
]


SERVICIOS_DEMO = [
    {
        "codigo": "SERV-INST-CAMARA-IP",
        "nombre": "Instalación de cámara IP",
        "descripcion": "Instalación física de cámara IP en muro, plafón o estructura, con fijación, orientación y pruebas básicas.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("450.00"),
    },
    {
        "codigo": "SERV-CONFIG-CAMARA-IP",
        "nombre": "Configuración de cámara IP",
        "descripcion": "Configuración de cámara IP, direccionamiento, enfoque, ángulo de visión y prueba funcional.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("350.00"),
    },
    {
        "codigo": "SERV-INST-NVR",
        "nombre": "Instalación y configuración de NVR",
        "descripcion": "Instalación, configuración y pruebas de grabador NVR para sistema CCTV.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("1200.00"),
    },
    {
        "codigo": "SERV-NODO-RED-CCTV",
        "nombre": "Instalación de nodo de red para CCTV",
        "descripcion": "Cableado, remate, etiquetado y prueba de nodo de red para cámara de CCTV.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("650.00"),
    },
    {
        "codigo": "SERV-CABLEADO-CAT6",
        "nombre": "Cableado estructurado Cat6",
        "descripcion": "Instalación de cableado UTP Cat6, remate en conectores, etiquetado y prueba.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("580.00"),
    },
    {
        "codigo": "SERV-INST-RACK",
        "nombre": "Instalación de rack y equipos",
        "descripcion": "Instalación de rack, organización de cableado y montaje de equipos de telecomunicaciones.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("1800.00"),
    },
    {
        "codigo": "SERV-TUBERIA-GALV",
        "nombre": "Instalación de tubería galvanizada",
        "descripcion": "Instalación de tubería galvanizada pared delgada, cortes, fijación y registros.",
        "tipo_ventas": "SERVICIO",
        "unidad": "ML",
        "costo": Decimal("95.00"),
    },
    {
        "codigo": "SERV-CHAROLA-MALLA",
        "nombre": "Instalación de charola tipo malla",
        "descripcion": "Instalación de charola tipo malla con cortes, fijación con varilla y nivelación.",
        "tipo_ventas": "SERVICIO",
        "unidad": "ML",
        "costo": Decimal("120.00"),
    },
    {
        "codigo": "SERV-PATCH-CORD",
        "nombre": "Elaboración de patch cord Cat6",
        "descripcion": "Elaboración de patch cord con cable UTP Cat6 y conectores RJ45.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("65.00"),
    },
    {
        "codigo": "SERV-INST-SIRENA-ESTROBO",
        "nombre": "Instalación de sirena con estrobo",
        "descripcion": "Instalación de sirena con estrobo para sistema de alarma vecinal.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("750.00"),
    },
    {
        "codigo": "SERV-CONFIG-ALARMA-VECINAL",
        "nombre": "Configuración de alarma vecinal",
        "descripcion": "Configuración inicial, pruebas de sonidos y activación de alarma vecinal.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("900.00"),
    },
    {
        "codigo": "SERV-CAPACITACION",
        "nombre": "Capacitación de uso del sistema",
        "descripcion": "Capacitación básica al usuario final sobre operación del sistema instalado.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("950.00"),
    },
    {
        "codigo": "SERV-PUESTA-MARCHA",
        "nombre": "Puesta en marcha y pruebas de funcionalidad",
        "descripcion": "Puesta en marcha, validación general y pruebas de funcionalidad del sistema.",
        "tipo_ventas": "SERVICIO",
        "unidad": "SERV",
        "costo": Decimal("1100.00"),
    },
]


def obtener_tipo_ventas(valor):
    try:
        return getattr(ProductoCotizable.TipoConcepto, valor)
    except AttributeError:
        return valor


def crear_precio_producto_si_existe(producto, costo):
    try:
        PrecioProductoCotizable = apps.get_model("ventas", "PrecioProductoCotizable")
    except LookupError:
        return False

    campos = {field.name for field in PrecioProductoCotizable._meta.fields}

    filtro = {}

    if "producto" in campos:
        filtro["producto"] = producto
    elif "producto_cotizable" in campos:
        filtro["producto_cotizable"] = producto
    else:
        return False

    existente = PrecioProductoCotizable.objects.filter(**filtro).first()

    data = dict(filtro)

    if "costo" in campos:
        data["costo"] = costo
    elif "costo_unitario" in campos:
        data["costo_unitario"] = costo
    elif "precio_compra" in campos:
        data["precio_compra"] = costo

    if "fecha_inicio" in campos:
        data["fecha_inicio"] = timezone.localdate()

    if "fecha" in campos:
        data["fecha"] = timezone.localdate()

    if "vigente" in campos:
        data["vigente"] = True

    if "activo" in campos:
        data["activo"] = True

    if "observaciones" in campos:
        data["observaciones"] = "Precio demo cargado para pruebas de Site Survey."

    data = completar_campos_requeridos(PrecioProductoCotizable, filtrar_campos(PrecioProductoCotizable, data))

    if existente:
        for campo, valor in data.items():
            setattr(existente, campo, valor)
        existente.save()
    else:
        PrecioProductoCotizable.objects.create(**data)

    return True


def crear_producto_almacen(item, categorias, unidades, ubicacion):
    categoria = categorias[item["categoria"]]
    unidad = unidades[item["unidad"]]

    producto, creado = update_or_create_seguro(
        ProductoAlmacen,
        {"codigo": item["codigo"]},
        {
            "sku": item["codigo"],
            "codigo_barras": "",
            "nombre": item["nombre"],
            "descripcion": item["descripcion"],
            "marca": item["marca"],
            "modelo": item["modelo"],
            "numero_parte": item["modelo"],
            "categoria": categoria,
            "unidad": unidad,
            "ubicacion_predeterminada": ubicacion,
            "stock_minimo": Decimal("1.00"),
            "requiere_caducidad": False,
            "requiere_numero_serie": False,
            "activo": True,
        },
    )

    existencia, _ = update_or_create_seguro(
        ExistenciaAlmacen,
        {
            "producto": producto,
            "ubicacion": ubicacion,
        },
        {
            "cantidad_total": item["stock"],
            "cantidad_reservada": Decimal("0.00"),
            "cantidad_disponible": item["stock"],
            "activo": True,
        },
    )

    return producto, creado


def crear_producto_cotizable(item, producto_almacen=None):
    defaults = {
        "nombre": item["nombre"],
        "descripcion_cotizacion": item["descripcion"],
        "descripcion_interna": "Producto demo cargado para pruebas del flujo Site Survey.",
        "tipo": obtener_tipo_ventas(item["tipo_ventas"]),
        "unidad_cotizacion": item["unidad"],
        "marca": item.get("marca", ""),
        "modelo": item.get("modelo", ""),
        "medida": "",
        "peso": "",
        "especificaciones": item["descripcion"],
        "mostrar_imagen_cotizacion": True,
        "margen_predeterminado": Decimal("35.00"),
        "requiere_actualizacion_precio": False,
        "activo": True,
    }

    if producto_almacen:
        defaults["producto_almacen_relacionado"] = producto_almacen

    producto, creado = update_or_create_seguro(
        ProductoCotizable,
        {"codigo_interno": item["codigo"]},
        defaults,
    )

    crear_precio_producto_si_existe(producto, item["costo"])

    return producto, creado


@transaction.atomic
def cargar_catalogo_demo():
    almacen, categorias, unidades, ubicacion = crear_almacen_base()

    creados_almacen = 0
    creados_ventas = 0
    actualizados_ventas = 0
    creados_servicios = 0
    actualizados_servicios = 0

    for item in PRODUCTOS_DEMO:
        producto_almacen = None

        if item.get("relacionar_almacen"):
            producto_almacen, creado_almacen = crear_producto_almacen(
                item,
                categorias,
                unidades,
                ubicacion,
            )

            if creado_almacen:
                creados_almacen += 1

        producto_ventas, creado_ventas = crear_producto_cotizable(
            item,
            producto_almacen=producto_almacen,
        )

        if creado_ventas:
            creados_ventas += 1
        else:
            actualizados_ventas += 1

    for item in SERVICIOS_DEMO:
        producto, creado = crear_producto_cotizable(
            {
                **item,
                "categoria": "SERVICIOS",
                "marca": "",
                "modelo": "",
                "stock": Decimal("0.00"),
                "relacionar_almacen": False,
            },
            producto_almacen=None,
        )

        if creado:
            creados_servicios += 1
        else:
            actualizados_servicios += 1

    print("")
    print("Catálogo demo cargado correctamente.")
    print("-----------------------------------")
    print(f"Productos de almacén creados: {creados_almacen}")
    print(f"Productos cotizables creados: {creados_ventas}")
    print(f"Productos cotizables actualizados: {actualizados_ventas}")
    print(f"Servicios creados: {creados_servicios}")
    print(f"Servicios actualizados: {actualizados_servicios}")
    print("")
    print("Ya puedes probar sugerencias desde Site Survey.")


if __name__ == "__main__":
    cargar_catalogo_demo()