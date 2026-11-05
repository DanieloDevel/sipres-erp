from django import forms

from apps.recursos_humanos.models import Trabajador
from apps.compras.models import OrdenCompra

from .services.recepcion_fisica import (
    clasificacion_pedido_esperado,
    obtener_almacen_receptor_paqueteria,
)

from .models import (
    ContenidoReabastecimientoPaquete,
    PaqueteAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
)


class PaqueteRecepcionForm(forms.ModelForm):
    evidencia_caja = forms.FileField(required=True)
    evidencia_etiqueta = forms.FileField(required=True)
    evidencia_contenido = forms.FileField(required=True)

    class Meta:
        model = PaqueteAlmacen
        fields = [
            "orden_compra_esperada", "clasificacion", "ubicacion_resguardo",
            "trabajador_destinatario", "descripcion_contenido", "observaciones",
        ]
        widgets = {
            "descripcion_contenido": forms.Textarea(attrs={"rows": 3}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ordenes = (OrdenCompra.objects.filter(confirmacion_proveedor__pedido_confirmado=True)
                   .exclude(estado=OrdenCompra.Estado.CANCELADA)
                   .select_related("proveedor", "confirmacion_proveedor")
                   .order_by("-creada_en"))
        self.fields["orden_compra_esperada"].queryset = ordenes
        self.fields["orden_compra_esperada"].required = False
        self.fields["orden_compra_esperada"].label = "Pedido esperado de Compras"
        self.fields["orden_compra_esperada"].empty_label = "Paquete no anunciado / sin orden de Compras"
        self.fields["orden_compra_esperada"].label_from_instance = (
            lambda orden: f"{orden.folio} · {orden.proveedor.nombre}"
        )
        self.almacen_receptor_fijo = obtener_almacen_receptor_paqueteria()
        if self.almacen_receptor_fijo is not None:
            # El campo no existe en el POST; el servidor fija el FK antes de
            # que Django valide el modelo (ModelForm._post_clean).
            self.instance.almacen_receptor = self.almacen_receptor_fijo
        self.fields["ubicacion_resguardo"].queryset = UbicacionAlmacen.objects.filter(
            activo=True, almacen_id=getattr(self.almacen_receptor_fijo, "pk", None),
        ).select_related("almacen").order_by("nombre")
        self.fields["ubicacion_resguardo"].required = False
        self.fields["trabajador_destinatario"].queryset = Trabajador.objects.filter(
            activo=True,
        ).select_related("empresa", "area").order_by("apellido_paterno", "nombre")
        self.fields["trabajador_destinatario"].required = False
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs["class"] = "sipres-select"
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs["class"] = "sipres-textarea"
            elif isinstance(field.widget, forms.ClearableFileInput):
                field.widget.attrs.update({"class": "sipres-input", "accept": "image/jpeg,image/png,image/webp"})

    def clean(self):
        datos = super().clean()
        if self.almacen_receptor_fijo is None:
            self.add_error(None, "No está disponible GDS – Almacén Principal para recibir paquetería. Contacta al administrador.")
        orden = datos.get("orden_compra_esperada")
        if orden is not None:
            if not (datos.get("descripcion_contenido") or "").strip():
                datos["descripcion_contenido"] = ", ".join(
                    f"{partida.cantidad:g} {partida.unidad} · {partida.descripcion}"
                    for partida in orden.partidas.all()
                )
            if datos.get("clasificacion") == PaqueteAlmacen.Clasificacion.TRABAJADOR:
                self.add_error("clasificacion", "Una orden esperada de Compras no se registra como compra para trabajador.")
            else:
                # El POST no determina la finalidad de una orden de Compras.
                datos["clasificacion"] = clasificacion_pedido_esperado(orden)
            if datos.get("trabajador_destinatario") is not None:
                self.add_error("trabajador_destinatario", "El destinatario de Compras se determina en su destino comercial, no en la recepción física.")
        return datos


class PaqueteIdentificacionForm(forms.ModelForm):
    class Meta:
        model = PaqueteAlmacen
        fields = [
            "clasificacion", "trabajador_destinatario",
            "ubicacion_resguardo", "descripcion_contenido", "observaciones",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trabajador_destinatario"].queryset = Trabajador.objects.filter(activo=True)
        self.fields["trabajador_destinatario"].required = False
        # Nunca se modifica el almacén histórico al editar identificación.
        self.fields["ubicacion_resguardo"].queryset = UbicacionAlmacen.objects.filter(
            activo=True, almacen_id=self.instance.almacen_receptor_id,
        ).select_related("almacen")
        self.fields["ubicacion_resguardo"].required = False
        for field in self.fields.values():
            field.widget.attrs["class"] = "sipres-textarea" if isinstance(field.widget, forms.Textarea) else "sipres-select"


class ContenidoReabastecimientoForm(forms.ModelForm):
    class Meta:
        model = ContenidoReabastecimientoPaquete
        fields = ["producto", "cantidad", "ubicacion_destino"]
        widgets = {
            "producto": forms.Select(attrs={"class": "sipres-select"}),
            "cantidad": forms.NumberInput(attrs={"class": "sipres-input", "min": "0.01", "step": "0.01"}),
            "ubicacion_destino": forms.Select(attrs={"class": "sipres-select"}),
        }

    def __init__(self, *args, paquete=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.paquete = paquete
        self.fields["producto"].queryset = ProductoAlmacen.objects.filter(activo=True).order_by("nombre")
        ubicaciones = UbicacionAlmacen.objects.filter(activo=True, almacen__activo=True)
        if paquete:
            ubicaciones = ubicaciones.filter(almacen=paquete.almacen_receptor)
        self.fields["ubicacion_destino"].queryset = ubicaciones.select_related("almacen").order_by("nombre")


class EntregaPaqueteForm(forms.Form):
    recibido_por_nombre = forms.CharField(max_length=255, widget=forms.TextInput(attrs={"class": "sipres-input"}))
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "sipres-textarea", "rows": 2}))


class EvidenciaPaqueteForm(forms.Form):
    tipo = forms.ChoiceField(choices=(("CAJA", "Caja"), ("ETIQUETA", "Etiqueta"), ("CONTENIDO", "Contenido")), widget=forms.Select(attrs={"class": "sipres-select"}))
    archivo = forms.FileField(widget=forms.ClearableFileInput(attrs={"class": "sipres-input", "accept": "image/jpeg,image/png,image/webp"}))
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "sipres-textarea", "rows": 2}))
