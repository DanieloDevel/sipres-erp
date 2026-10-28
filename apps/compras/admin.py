from django.contrib import admin
from apps.sistema.admin_mixins import AdminSoloLecturaOperativaMixin

from .models import (
    ComparativoCompra, CotizacionProveedor, DestinoSolicitudCompra,
    DocumentoCotizacionProveedor, HistorialCotizacionProveedor, HistorialSeleccionCompra,
    DelegacionAutorizacionCompra, EvidenciaAutorizacionCompra, HistorialAutorizacionCompra,
    ConfirmacionProveedorCompra, EnvioOrdenCompra, HistorialAdquisicionCompra,
    PartidaCotizacionProveedor, PartidaSolicitudCompra, Proveedor,
    OrdenCompra, PagoExternoCompra, PartidaEnvioOrdenCompra, PartidaOrdenCompra,
    SeleccionPropuestaCompra, SolicitudAutorizacionCompra, SolicitudCompra, SolicitudPagoCompra,
)


class PartidaInline(admin.TabularInline):
    model = PartidaSolicitudCompra
    extra = 0
    can_delete = False
    readonly_fields = (
        "orden", "validacion_origen", "producto", "descripcion_snapshot", "unidad_snapshot",
        "cantidad_solicitada", "existencia_disponible_snapshot", "estado_revision",
        "revision_observaciones", "revisada_por", "fecha_revision",
    )


@admin.register(SolicitudCompra)
class SolicitudCompraAdmin(AdminSoloLecturaOperativaMixin, admin.ModelAdmin):
    list_display = ("folio", "origen", "estado", "prioridad", "solicitada_por", "creado_en")
    list_filter = ("origen", "estado", "prioridad")
    search_fields = ("folio", "motivo", "requisicion_origen__folio")
    readonly_fields = ("uuid", "folio", "creado_en", "actualizado_en")
    inlines = (PartidaInline,)


@admin.register(PartidaSolicitudCompra)
class PartidaSolicitudCompraAdmin(AdminSoloLecturaOperativaMixin, admin.ModelAdmin):
    list_display = ("solicitud", "orden", "descripcion_snapshot", "cantidad_solicitada", "unidad_snapshot", "estado_revision")
    readonly_fields = ("creado_en", "fecha_revision")


@admin.register(DestinoSolicitudCompra)
class DestinoSolicitudCompraAdmin(AdminSoloLecturaOperativaMixin, admin.ModelAdmin):
    list_display = ("partida", "tipo", "cantidad_asignada", "almacen_destino", "detalle_requisicion")
    readonly_fields = ("creado_en",)


for modelo in (
    Proveedor, CotizacionProveedor, PartidaCotizacionProveedor,
    DocumentoCotizacionProveedor, ComparativoCompra,
    SeleccionPropuestaCompra, HistorialSeleccionCompra, HistorialCotizacionProveedor,
    SolicitudAutorizacionCompra, EvidenciaAutorizacionCompra,
    DelegacionAutorizacionCompra, HistorialAutorizacionCompra,
    OrdenCompra, PartidaOrdenCompra, SolicitudPagoCompra, PagoExternoCompra,
    ConfirmacionProveedorCompra, EnvioOrdenCompra, PartidaEnvioOrdenCompra,
    HistorialAdquisicionCompra,
):
    admin.site.register(modelo, type(
        f"{modelo.__name__}Admin", (AdminSoloLecturaOperativaMixin, admin.ModelAdmin), {}
    ))
