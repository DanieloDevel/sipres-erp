from django.shortcuts import redirect, render
from django.utils.deprecation import MiddlewareMixin

from apps.almacen.services.acceso_submodulos import (
    ruta_almacen_permitida_para_consulta,
    usuario_es_consulta_transversal_almacen,
)


class AccesoSubmodulosAlmacenMiddleware(MiddlewareMixin):
    """Acota ALMACEN/ver transversal sin reducir funciones operativas legítimas."""

    METODOS_LECTURA = frozenset({"GET", "HEAD", "OPTIONS"})

    def process_view(self, request, view_func, view_args, view_kwargs):
        resolver = request.resolver_match
        if (
            resolver
            and resolver.namespace == "almacen"
            and usuario_es_consulta_transversal_almacen(request.user)
        ):
            if resolver.url_name == "index" and request.method in self.METODOS_LECTURA:
                destino = redirect("almacen:requisiciones_pendientes")
                if request.GET.get("embed") == "1":
                    destino["Location"] += "?embed=1"
                return destino
            permitido = (
                request.method in self.METODOS_LECTURA
                and ruta_almacen_permitida_para_consulta(resolver.url_name)
            )
            if not permitido:
                return render(request, "sistema/acceso_denegado.html", status=403)
        return None
