"""Catálogo canónico, sin persistencia, para el RBAC unificado.

RBAC-01 conserva las columnas existentes como fuente de concesiones.  Este
módulo solamente les proporciona identificadores estables y metadatos para
que el evaluador nuevo no dependa de listas dispersas por cada consumidor.
"""

from dataclasses import dataclass
from enum import Enum
import re


class SensibilidadAccion(str, Enum):
    ORDINARIA = "ORDINARIA"
    ADMINISTRATIVA = "ADMINISTRATIVA"
    SENSIBLE = "SENSIBLE"
    CRITICA_INSTITUCIONAL = "CRITICA_INSTITUCIONAL"


class EstadoFuncionalAccion(str, Enum):
    ACTIVA = "ACTIVA"
    PREPARADA = "PREPARADA"


class MecanismoConcesion(str, Enum):
    MATRIZ = "MATRIZ"
    DJANGO_O_JEFATURA_VENTAS = "DJANGO_O_JEFATURA_VENTAS"
    MATRIZ_O_DIRECCION_LOGS = "MATRIZ_O_DIRECCION_LOGS"


@dataclass(frozen=True, slots=True)
class AccionCanonica:
    clave: str
    modulo: str
    recurso: str
    operacion: str
    accion_heredada: str | None
    sensibilidad: SensibilidadAccion = SensibilidadAccion.ORDINARIA
    estado_funcional: EstadoFuncionalAccion = EstadoFuncionalAccion.ACTIVA
    prerrequisitos: tuple[str, ...] = ()
    politicas: tuple[str, ...] = ()
    mecanismo: MecanismoConcesion = MecanismoConcesion.MATRIZ
    permiso_django: str | None = None
    adaptaciones_pendientes: tuple[str, ...] = ()

    @property
    def campo_heredado(self):
        if self.accion_heredada is None:
            return None
        return campo_permiso_heredado(self.accion_heredada)


# Esta es la única relación canónica acción heredada -> columna. El servicio
# legado la consume también, sin cambiar su API ni su precedencia actual.
MAPA_ACCIONES_HEREDADAS = {
    "ver": "puede_ver",
    "crear": "puede_crear",
    "editar": "puede_editar",
    "eliminar": "puede_eliminar",
    "autorizar": "puede_autorizar",
    "enviar": "puede_enviar",
    "registrar_entrada_manual": "puede_registrar_entrada_manual",
    "ver_logs_operativos": "puede_ver_logs_operativos",
    "preparar_material": "puede_preparar_material",
    "entregar_material": "puede_entregar_material",
    "conciliar_devolucion": "puede_conciliar_devolucion",
    "ajustar_inventario": "puede_ajustar_inventario",
    "trasladar_inventario": "puede_trasladar_inventario",
    "resolver_incidencias": "puede_resolver_incidencias",
    "administrar_catalogos": "puede_administrar_catalogos",
    "registrar_pago": "puede_registrar_pago",
    "administrar_folios": "puede_administrar_folios",
    "administrar_emisores": "puede_administrar_emisores",
    "administrar_configuracion_fiscal": "puede_administrar_configuracion_fiscal",
    "crear_prefactura": "puede_crear_prefactura",
    "editar_prefactura": "puede_editar_prefactura",
    "consultar_todas_prefacturas": "puede_consultar_todas_prefacturas",
    "reasignar_prefactura": "puede_reasignar_prefactura",
    "confirmar_envio_prefactura": "puede_confirmar_envio_prefactura",
    "registrar_aceptacion_prefactura": "puede_registrar_aceptacion_prefactura",
}

CAMPOS_PERMISO_HEREDADOS = tuple(MAPA_ACCIONES_HEREDADAS.values())

OPERACIONES_GENERALES = {
    "VER": "ver",
    "CREAR": "crear",
    "EDITAR": "editar",
    "ELIMINAR": "eliminar",
    "AUTORIZAR": "autorizar",
    "ENVIAR": "enviar",
}

P_REPRESENTANTE_LEGAL = "FINANZAS_REPRESENTANTE_LEGAL"
P_FACTURADOR_VENTAS = "FINANZAS_FACTURADOR_VENTAS"
P_CONSULTA_GLOBAL_PREFACTURA = "FINANZAS_CONSULTA_GLOBAL_PREFACTURA"
P_EDICION_PREFACTURA = "FINANZAS_EDICION_BORRADOR_RESPONSABLE"
P_REASIGNACION_PREFACTURA = "FINANZAS_REASIGNACION_JEFATURA_COMPETENTE"


def _accion(
    clave,
    modulo,
    recurso,
    operacion,
    heredada,
    *,
    sensibilidad=SensibilidadAccion.ORDINARIA,
    estado=EstadoFuncionalAccion.ACTIVA,
    prerrequisitos=(),
    politicas=(),
    mecanismo=MecanismoConcesion.MATRIZ,
    permiso_django=None,
    pendientes=(),
):
    return AccionCanonica(
        clave=clave,
        modulo=modulo,
        recurso=recurso,
        operacion=operacion,
        accion_heredada=heredada,
        sensibilidad=sensibilidad,
        estado_funcional=estado,
        prerrequisitos=tuple(prerrequisitos),
        politicas=tuple(politicas),
        mecanismo=mecanismo,
        permiso_django=permiso_django,
        adaptaciones_pendientes=tuple(pendientes),
    )


VER_FINANZAS = "FINANZAS.MODULO.VER"

ACCIONES_ESPECIFICAS = {
    item.clave: item
    for item in (
        _accion(
            "SISTEMA.LOG_OPERATIVO.VER", "SISTEMA", "LOG_OPERATIVO", "VER",
            "ver_logs_operativos", sensibilidad=SensibilidadAccion.SENSIBLE,
            mecanismo=MecanismoConcesion.MATRIZ_O_DIRECCION_LOGS,
        ),
        _accion(
            "ALMACEN.INVENTARIO.REGISTRAR_ENTRADA_MANUAL", "ALMACEN",
            "INVENTARIO", "REGISTRAR_ENTRADA_MANUAL", "registrar_entrada_manual",
            sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "ALMACEN.MATERIAL.PREPARAR", "ALMACEN", "MATERIAL", "PREPARAR",
            "preparar_material",
            pendientes=("ALMACEN_RUTA_CONSULTA_TRANSVERSAL",),
        ),
        _accion(
            "ALMACEN.MATERIAL.ENTREGAR", "ALMACEN", "MATERIAL", "ENTREGAR",
            "entregar_material", sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "ALMACEN.DEVOLUCION.CONCILIAR", "ALMACEN", "DEVOLUCION", "CONCILIAR",
            "conciliar_devolucion", sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "ALMACEN.INVENTARIO.AJUSTAR", "ALMACEN", "INVENTARIO", "AJUSTAR",
            "ajustar_inventario", sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "ALMACEN.INVENTARIO.TRASLADAR", "ALMACEN", "INVENTARIO", "TRASLADAR",
            "trasladar_inventario", sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "ALMACEN.INCIDENCIA.RESOLVER", "ALMACEN", "INCIDENCIA", "RESOLVER",
            "resolver_incidencias", sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "ALMACEN.CATALOGO.ADMINISTRAR", "ALMACEN", "CATALOGO", "ADMINISTRAR",
            "administrar_catalogos", sensibilidad=SensibilidadAccion.ADMINISTRATIVA,
        ),
        _accion(
            "DIRECCION.PAGO.REGISTRAR", "DIRECCION", "PAGO", "REGISTRAR",
            "registrar_pago", sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "VENTAS.FOLIO.ADMINISTRAR", "VENTAS", "FOLIO", "ADMINISTRAR",
            "administrar_folios", sensibilidad=SensibilidadAccion.SENSIBLE,
        ),
        _accion(
            "VENTAS.SITE_SURVEY.GESTIONAR", "VENTAS", "SITE_SURVEY", "GESTIONAR",
            None, sensibilidad=SensibilidadAccion.SENSIBLE,
            mecanismo=MecanismoConcesion.DJANGO_O_JEFATURA_VENTAS,
            permiso_django="ventas.gestionar_site_surveys",
        ),
        _accion(
            "FINANZAS.EMISOR.ADMINISTRAR", "FINANZAS", "EMISOR", "ADMINISTRAR",
            "administrar_emisores",
            sensibilidad=SensibilidadAccion.CRITICA_INSTITUCIONAL,
            prerrequisitos=(VER_FINANZAS,), politicas=(P_REPRESENTANTE_LEGAL,),
        ),
        _accion(
            "FINANZAS.CONFIGURACION_FISCAL.ADMINISTRAR", "FINANZAS",
            "CONFIGURACION_FISCAL", "ADMINISTRAR",
            "administrar_configuracion_fiscal",
            sensibilidad=SensibilidadAccion.CRITICA_INSTITUCIONAL,
            prerrequisitos=(VER_FINANZAS,), politicas=(P_REPRESENTANTE_LEGAL,),
        ),
        _accion(
            "FINANZAS.PREFACTURA.CREAR", "FINANZAS", "PREFACTURA", "CREAR",
            "crear_prefactura", sensibilidad=SensibilidadAccion.SENSIBLE,
            prerrequisitos=(VER_FINANZAS,), politicas=(P_FACTURADOR_VENTAS,),
        ),
        _accion(
            "FINANZAS.PREFACTURA.EDITAR", "FINANZAS", "PREFACTURA", "EDITAR",
            "editar_prefactura", sensibilidad=SensibilidadAccion.SENSIBLE,
            prerrequisitos=(VER_FINANZAS,),
            politicas=(P_FACTURADOR_VENTAS, P_EDICION_PREFACTURA,),
        ),
        _accion(
            "FINANZAS.PREFACTURA.CONSULTAR_GLOBAL", "FINANZAS", "PREFACTURA",
            "CONSULTAR_GLOBAL", "consultar_todas_prefacturas",
            sensibilidad=SensibilidadAccion.SENSIBLE,
            prerrequisitos=(VER_FINANZAS,), politicas=(P_CONSULTA_GLOBAL_PREFACTURA,),
        ),
        _accion(
            "FINANZAS.PREFACTURA.REASIGNAR", "FINANZAS", "PREFACTURA", "REASIGNAR",
            "reasignar_prefactura", sensibilidad=SensibilidadAccion.SENSIBLE,
            estado=EstadoFuncionalAccion.PREPARADA,
            prerrequisitos=(VER_FINANZAS,), politicas=(P_REASIGNACION_PREFACTURA,),
        ),
        _accion(
            "FINANZAS.PREFACTURA.CONFIRMAR_ENVIO", "FINANZAS", "PREFACTURA",
            "CONFIRMAR_ENVIO", "confirmar_envio_prefactura",
            sensibilidad=SensibilidadAccion.SENSIBLE,
            estado=EstadoFuncionalAccion.PREPARADA,
            prerrequisitos=(VER_FINANZAS,), politicas=(P_FACTURADOR_VENTAS,),
        ),
        _accion(
            "FINANZAS.PREFACTURA.REGISTRAR_ACEPTACION", "FINANZAS", "PREFACTURA",
            "REGISTRAR_ACEPTACION", "registrar_aceptacion_prefactura",
            sensibilidad=SensibilidadAccion.SENSIBLE,
            estado=EstadoFuncionalAccion.PREPARADA,
            prerrequisitos=(VER_FINANZAS,), politicas=(P_FACTURADOR_VENTAS,),
        ),
    )
}

_PATRON_GENERAL = re.compile(
    r"^(?P<modulo>[A-Z][A-Z0-9_]{1,79})\.MODULO\."
    r"(?P<operacion>VER|CREAR|EDITAR|ELIMINAR|AUTORIZAR|ENVIAR)$"
)


def campo_permiso_heredado(accion_heredada):
    return MAPA_ACCIONES_HEREDADAS.get(str(accion_heredada or "").strip().lower())


def clave_accion_general(modulo, operacion):
    return f"{str(modulo).strip().upper()}.MODULO.{str(operacion).strip().upper()}"


def obtener_accion_canonica(clave):
    clave_normalizada = str(clave or "").strip().upper()
    especifica = ACCIONES_ESPECIFICAS.get(clave_normalizada)
    if especifica:
        return especifica
    coincidencia = _PATRON_GENERAL.fullmatch(clave_normalizada)
    if not coincidencia:
        return None
    modulo = coincidencia.group("modulo")
    operacion = coincidencia.group("operacion")
    return AccionCanonica(
        clave=clave_normalizada,
        modulo=modulo,
        recurso="MODULO",
        operacion=operacion,
        accion_heredada=OPERACIONES_GENERALES[operacion],
    )


def acciones_especificas():
    return tuple(ACCIONES_ESPECIFICAS.values())
