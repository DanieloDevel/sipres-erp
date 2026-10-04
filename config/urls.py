from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect

from config import settings
from django.conf.urls.static import static
from apps.ventas import api_views as ventas_api_views


def inicio(request):
    return redirect("mi_espacio:index")


urlpatterns = [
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
    path(
        "api/site-surveys/recibir/",
        ventas_api_views.recibir_site_survey_api,
        name="api_recibir_site_survey",
    ),
    # Se conserva por si después quieres entrar manualmente al dashboard,
    # pero ya no será la pantalla inicial.
    path("dashboard/", include("apps.dashboard.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
