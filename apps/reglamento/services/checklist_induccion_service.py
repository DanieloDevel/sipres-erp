from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.direccion.models import Empresa
from apps.sistema.services.auditoria_rrhh import registrar_evento_rrhh

from apps.reglamento.models import ChecklistInduccion, ChecklistInduccionDetalle


CHECKLIST_INDUCCION_ITEMS = [
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'recorrido_areas',
        'descripcion': 'Recorrido de áreas: realizar un recorrido completo por todas las áreas de la oficina.',
        'orden': 1,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'ubicacion_vehiculos',
        'descripcion': 'Ubicación de vehículos: indicar las zonas designadas para estacionamiento y las reglas asociadas.',
        'orden': 2,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'llaves_vehiculos',
        'descripcion': 'Llaves de vehículos: mostrar el lugar donde se guardan las llaves de vehículos de la empresa.',
        'orden': 3,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'accesos_edificio',
        'descripcion': 'Accesos al edificio: explicar cómo acceder al edificio para administrativos y técnicos.',
        'orden': 4,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'chequeo_biometrico',
        'descripcion': 'Chequeo biométrico: ubicar los checadores biométricos y explicar su uso.',
        'orden': 5,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'restriccion_accesos',
        'descripcion': 'Restricción de accesos: detallar las restricciones de acceso a diferentes áreas según el tipo de personal.',
        'orden': 6,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'jornada_trabajo',
        'descripcion': 'Jornada de trabajo: explicar el horario de trabajo estándar y cualquier flexibilidad.',
        'orden': 7,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'registro_entrada_salida',
        'descripcion': 'Registro de entrada y salida: indicar cómo registrar la entrada y salida diaria.',
        'orden': 8,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'entradas_salidas_personales',
        'descripcion': 'Entradas y salidas personales: explicar el proceso para registrar salidas personales u oficiales durante la jornada.',
        'orden': 9,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'horario_entrada',
        'descripcion': 'Horario de entrada: informar que el horario de entrada es a las 09:00 A.M. y que con 2 retardos a la semana se descuenta 1 día.',
        'orden': 10,
    },
    {
        'seccion': '1. Recorrido y Accesos',
        'clave': 'horarios_comida_desayuno',
        'descripcion': 'Horarios de comida y desayuno: informar sobre los horarios establecidos para comidas.',
        'orden': 11,
    },
    {
        'seccion': '2. Políticas de Consumo y Limpieza',
        'clave': 'consumo_espacio_trabajo',
        'descripcion': 'Consumo en el espacio de trabajo: explicar la política sobre bebidas, snacks y dulces en el área de trabajo.',
        'orden': 12,
    },
    {
        'seccion': '2. Políticas de Consumo y Limpieza',
        'clave': 'respeto_senaletica',
        'descripcion': 'Respeto a la señalética: informar sobre la importancia de respetar la señalética, especialmente en áreas de limpieza.',
        'orden': 13,
    },
    {
        'seccion': '2. Políticas de Consumo y Limpieza',
        'clave': 'apagar_equipos',
        'descripcion': 'Apagar equipos: instruir sobre la obligación de apagar luces y verificar el apagado de equipos cuando aplique.',
        'orden': 14,
    },
    {
        'seccion': '2. Políticas de Consumo y Limpieza',
        'clave': 'orden_limpieza',
        'descripcion': 'Orden y limpieza: explicar las normas para mantener el orden y la limpieza en las instalaciones.',
        'orden': 15,
    },
    {
        'seccion': '2. Políticas de Consumo y Limpieza',
        'clave': 'normas_basura',
        'descripcion': 'Normas de basura: informar sobre el uso adecuado de los contenedores de basura y reciclaje.',
        'orden': 16,
    },
    {
        'seccion': '2. Políticas de Consumo y Limpieza',
        'clave': 'mantenimiento_areas_comunes',
        'descripcion': 'Mantenimiento de áreas comunes: detallar las responsabilidades relacionadas con el mantenimiento de áreas comunes.',
        'orden': 17,
    },
]


def obtener_empresa_induccion_gds():
    """Resuelve la entidad institucional de GDS sin confiar en el navegador.

    El nombre puede ajustarse por configuración, pero la resolución siempre exige
    una única empresa activa del catálogo organizacional existente.
    """
    nombre_configurado = str(
        getattr(settings, 'CHECKLIST_INDUCCION_EMPRESA_NOMBRE', 'GDS')
    ).strip()
    nombres_admitidos = {
        nombre_configurado,
        'GDS',
        'Grupo Desarrollador de Sistemas',
    }
    nombres_admitidos.discard('')

    filtro = Q()
    for nombre in nombres_admitidos:
        filtro |= Q(nombre_comercial__iexact=nombre)

    empresas = list(
        Empresa.objects.filter(filtro, activa=True).order_by('pk')[:2]
    )
    if not empresas:
        raise ValidationError(
            'No se encontró la empresa activa de GDS en el catálogo institucional. '
            'Solicita a Dirección revisar el registro antes de crear la inducción.'
        )
    if len(empresas) > 1:
        raise ValidationError(
            'Hay más de una empresa activa que podría representar a GDS. '
            'Dirección debe conservar una identificación institucional inequívoca.'
        )
    return empresas[0]


@transaction.atomic
def crear_detalles_checklist_induccion(checklist):
    """
    Crea las casillas predeterminadas para un checklist de inducción.
    Si ya existen, actualiza texto/sección/orden sin borrar marcas existentes.
    """
    for item in CHECKLIST_INDUCCION_ITEMS:
        detalle, creado = ChecklistInduccionDetalle.objects.get_or_create(
            checklist=checklist,
            clave=item['clave'],
            defaults={
                'seccion': item['seccion'],
                'descripcion': item['descripcion'],
                'orden': item['orden'],
                'marcado': False,
            }
        )

        if not creado:
            detalle.seccion = item['seccion']
            detalle.descripcion = item['descripcion']
            detalle.orden = item['orden']
            detalle.save(update_fields=['seccion', 'descripcion', 'orden'])

    return checklist.detalles.count()


@transaction.atomic
def crear_checklist_induccion(
    nombre_persona,
    empresa_texto,
    area_texto='',
    puesto_texto='',
    fecha_induccion=None,
    usuario=None,
    observaciones='',
    trabajador=None,
):
    """
    Crea un checklist de inducción sin exigir que la persona exista como trabajador.
    Si después se requiere, puede vincularse a un trabajador registrado.
    """
    checklist = ChecklistInduccion.objects.create(
        trabajador=trabajador,
        nombre_persona=nombre_persona,
        empresa_texto=empresa_texto,
        area_texto=area_texto,
        puesto_texto=puesto_texto,
        fecha_induccion=fecha_induccion,
        registrado_por=usuario,
        observaciones=observaciones,
    )

    crear_detalles_checklist_induccion(checklist)

    registrar_evento_rrhh(
        accion="CHECKLIST_INDUCCION_CREADO",
        descripcion="Se creó un checklist de inducción.",
        entidad_tipo="ChecklistInduccion", entidad_id=checklist.pk,
        entidad_etiqueta=f"Checklist {checklist.pk}", actor=usuario,
        despues={"estado": checklist.estado},
        referencias={"checklist_id": checklist.pk,
                     "trabajador_id": checklist.trabajador_id},
        metadatos={"canal": "REGLAMENTO"}, modulo="REGLAMENTO",
        clave_deduplicacion=f"reglamento:checklist:{checklist.pk}:creado",
    )

    return checklist
