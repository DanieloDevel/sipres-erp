"""Contexto aislado de correlación para auditoría operativa.

``ContextVar`` evita compartir datos entre requests concurrentes y también
permite que procesos automáticos establezcan un contexto explícito.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import uuid


@dataclass(frozen=True)
class ContextoAuditoria:
    correlacion_id: uuid.UUID
    origen: str
    usuario: object | None = None
    ruta: str = ""
    metodo: str = ""


_contexto_actual = ContextVar("sipres_contexto_auditoria", default=None)


def obtener_contexto_auditoria():
    return _contexto_actual.get()


def establecer_contexto_auditoria(contexto):
    return _contexto_actual.set(contexto)


def restablecer_contexto_auditoria(token):
    _contexto_actual.reset(token)


@contextmanager
def contexto_operativo(*, correlacion_id=None, origen="PROCESO", usuario=None,
                       ruta="", metodo=""):
    contexto = ContextoAuditoria(
        correlacion_id=correlacion_id or uuid.uuid4(),
        origen=origen,
        usuario=usuario,
        ruta=ruta,
        metodo=metodo,
    )
    token = establecer_contexto_auditoria(contexto)
    try:
        yield contexto
    finally:
        restablecer_contexto_auditoria(token)
