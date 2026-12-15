from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.direccion.models import Empresa
from apps.sistema.models import ModuloSistema
from apps.sistema.services.permisos_service import usuario_tiene_permiso
from .forms import DependenciaForm, ConfiguracionEmpresaForm
from .models import ConfiguracionEmpresaLicitacion, DependenciaLicitacion, ExpedienteLicitacion
from .services.permisos import exigir_permiso


def puede(usuario, accion):
    return usuario_tiene_permiso(usuario, "LICITACIONES", accion)


def contexto_dashboard():
    expedientes = ExpedienteLicitacion.objects.all()
    conteos = dict(expedientes.order_by().values_list("estado").annotate(total=Count("pk")))
    estados = [{"nombre": etiqueta, "total": conteos.get(clave, 0)}
               for clave, etiqueta in ExpedienteLicitacion.Estado.choices]
    return {
        "total_expedientes": sum(conteos.values()),
        "pendientes": conteos.get(ExpedienteLicitacion.Estado.PENDIENTE_AUTORIZACION, 0),
        "en_preparacion": conteos.get(ExpedienteLicitacion.Estado.EN_PREPARACION, 0),
        "dependencias_activas": DependenciaLicitacion.objects.filter(activa=True).count(),
        "empresas_habilitadas": ConfiguracionEmpresaLicitacion.objects.filter(habilitada=True, empresa__activa=True).count(),
        "estados": estados,
        "recientes": expedientes.select_related("empresa", "dependencia")[:8],
    }


@login_required
@require_safe
def index(request):
    exigir_permiso(request.user, "ver")
    return render(request, "licitaciones/index.html", contexto_dashboard())


@login_required
@require_safe
def dependencias(request):
    exigir_permiso(request.user, "ver")
    registros = list(DependenciaLicitacion.objects.all())
    return render(request, "licitaciones/dependencias.html", {
        "dependencias": registros,
        "activas": sum(d.activa for d in registros),
        "puede_crear": puede(request.user, "crear"),
        "puede_editar": puede(request.user, "editar"),
    })


@login_required
@require_http_methods(["GET", "POST"])
def dependencia_form(request, pk=None):
    actor = exigir_permiso(request.user, "crear" if pk is None else "editar")
    instancia = get_object_or_404(DependenciaLicitacion, pk=pk) if pk is not None else None
    form = DependenciaForm(request.POST if request.method == "POST" else None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        dependencia = form.save(commit=False)
        if instancia is None:
            dependencia.creado_por = actor
        dependencia.save()
        messages.success(request, "Dependencia guardada correctamente.")
        return redirect("licitaciones:dependencias")
    return render(request, "licitaciones/dependencia_form.html", {"form": form, "instancia": instancia})


@login_required
@require_safe
def empresas(request):
    exigir_permiso(request.user, "ver")
    configuraciones = {c.empresa_id: c for c in ConfiguracionEmpresaLicitacion.objects.all()}
    filas = [{"empresa": e, "config": configuraciones.get(e.pk)} for e in Empresa.objects.all()]
    return render(request, "licitaciones/empresas.html", {
        "filas": filas, "puede_configurar": puede(request.user, "administrar_catalogos"),
    })


def guardar_configuracion(*, actor, empresa_id, datos):
    # Serializar cambios de configuración y generación de folios con el mismo bloqueo institucional.
    with transaction.atomic():
        ModuloSistema.objects.select_for_update().get(clave="LICITACIONES", activo=True)
        empresa = get_object_or_404(Empresa.objects.select_for_update(), pk=empresa_id)
        config = ConfiguracionEmpresaLicitacion.objects.select_for_update().filter(empresa=empresa).first()
        if config is None:
            config = ConfiguracionEmpresaLicitacion(empresa=empresa)
        config.habilitada = datos["habilitada"]
        config.predeterminada = datos["predeterminada"]
        config.observaciones = datos["observaciones"]
        config.actualizado_por = actor
        # Si se cambia la predeterminada, retirar la anterior dentro de la misma transacción.
        if config.predeterminada:
            from django.utils import timezone
            ConfiguracionEmpresaLicitacion.objects.filter(predeterminada=True).exclude(pk=config.pk).update(
                predeterminada=False, actualizado_por=actor, actualizado_en=timezone.now())
        config.full_clean()
        config.save()


@login_required
@require_POST
def empresa_configurar(request, pk):
    actor = exigir_permiso(request.user, "administrar_catalogos")
    form = ConfiguracionEmpresaForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(str(e) for errores in form.errors.values() for e in errores))
        return redirect("licitaciones:empresas")
    try:
        guardar_configuracion(actor=actor, empresa_id=pk, datos=form.cleaned_data)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Configuración empresarial guardada.")
    return redirect("licitaciones:empresas")
