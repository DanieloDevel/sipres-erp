"""Middleware de contexto; no crea eventos por navegar o consultar."""

import uuid

from apps.sistema.auditoria_contexto import (
    ContextoAuditoria,
    establecer_contexto_auditoria,
    restablecer_contexto_auditoria,
)


class ContextoAuditoriaMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ruta = request.path or ""
        if ruta.startswith("/admin/"):
            origen = "ADMIN"
        elif ruta.startswith("/api/") or "/api/" in ruta:
            origen = "API"
        else:
            origen = "WEB"
        contexto = ContextoAuditoria(
            correlacion_id=uuid.uuid4(),
            origen=origen,
            usuario=request.user if request.user.is_authenticated else None,
            ruta=ruta[:500],
            metodo=(request.method or "")[:10],
        )
        token = establecer_contexto_auditoria(contexto)
        request.contexto_auditoria = contexto
        try:
            response = self.get_response(request)
            response["X-Correlation-ID"] = str(contexto.correlacion_id)
            return response
        finally:
            restablecer_contexto_auditoria(token)
