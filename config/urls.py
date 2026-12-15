from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect

from config import settings
from django.conf.urls.static import static
from apps.ventas import api_views as ventas_api_views
from apps.core.media_protegida import servir_archivo_privado


def inicio(request):
    return redirect("mi_espacio:index")


urlpatterns = [
    # MEDIA_ROOT permanece privado: Nginx reenvía /media/ a esta vista y
    # nunca usa alias. Solo se abren campos permitidos aún referenciados.
    path("media/<path:nombre>", servir_archivo_privado, name="media_privado"),
    path(
        "archivos-protegidos/<str:modulo>/<path:nombre>",
        servir_archivo_privado,
        name="archivo_privado",
    ),
    path("", inicio, name="inicio"),
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("mi-espacio/", include("apps.mi_espacio.urls")),
    path("recursos-humanos/", include("apps.recursos_humanos.urls")),
    path("direccion/", include("apps.direccion.urls")),
    path("sistema/", include("apps.sistema.urls")),
    path("reglamento/", include("apps.reglamento.urls")),
    path("ventas/", include("apps.ventas.urls")),
    path("proyectos/", include("apps.proyectos.urls")),
    path("almacen/", include("apps.almacen.urls")),
    path("compras/", include("apps.compras.urls")),
    path("finanzas/", include("apps.finanzas.urls")),
    path("licitaciones/", include("apps.licitaciones.urls")),
    path(
        "api/site-surveys/recibir/",
        ventas_api_views.recibir_site_survey_api,
        name="api_recibir_site_survey",
    ),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
