from django import forms

from apps.recursos_humanos.models import Trabajador
from apps.compras.models import OrdenCompra

from .services.recepcion_fisica import (
    clasificacion_pedido_esperado,
    contexto_pedido_esperado,
    ubicacion_habitual_stock,
    obtener_almacen_receptor_paqueteria,
)

from .models import (
    ContenidoReabastecimientoPaquete,
    PaqueteAlmacen,
    ProductoAlmacen,
    UbicacionAlmacen,
)


class PaqueteRecepcionForm(forms.ModelForm):
    evidencia_caja = forms.FileField(required=True, label="Caja")
    evidencia_etiqueta = forms.FileField(required=True, label="Etiqueta")
    evidencia_contenido = forms.FileField(required=True, label="Contenido")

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

    def __init__(self, *args, orden_contextual=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.orden_contextual = orden_contextual
        self.contexto_pedido = None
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
                field.widget.attrs.update({"class": "sipres-input", "accept": "image/*"})

        if orden_contextual is not None:
            self.contexto_pedido = contexto_pedido_esperado(orden_contextual)
            self.initial.update({
                "orden_compra_esperada": orden_contextual.pk,
                "clasificacion": clasificacion_pedido_esperado(orden_contextual),
                "ubicacion_resguardo": None,
                "trabajador_destinatario": getattr(self.contexto_pedido["destinatario"], "pk", None),
                "descripcion_contenido": ", ".join(
                    f"{p.cantidad:g} {p.unidad} · {p.descripcion}" for p in orden_contextual.partidas.all()
                ),
            })
            # La orden se obtiene de la URL contextual también en POST.
            for nombre in ("orden_compra_esperada", "clasificacion", "ubicacion_resguardo",
                           "trabajador_destinatario", "descripcion_contenido"):
                self.fields[nombre].disabled = True
        else:
            self.fields["clasificacion"].choices = [
                (v, etiqueta) for v, etiqueta in self.fields["clasificacion"].choices
                if v not in {PaqueteAlmacen.Clasificacion.MIXTO, PaqueteAlmacen.Clasificacion.SERVICIO}
            ]

    def clean(self):
        datos = super().clean()
        if self.almacen_receptor_fijo is None:
            self.add_error(None, "No está disponible GDS – Almacén Principal para recibir paquetería. Contacta al administrador.")
        orden = datos.get("orden_compra_esperada")
        if self.orden_contextual is not None:
            enviada = self.data.get("orden_compra_esperada")
            if enviada not in (None, "", str(self.orden_contextual.pk), self.orden_contextual.pk):
                self.add_error(None, "La orden enviada no coincide con el pedido de esta recepción.")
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
            contexto = self.contexto_pedido or contexto_pedido_esperado(orden)
            datos["trabajador_destinatario"] = contexto["destinatario"]
            if datos.get("clasificacion") == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
                datos["ubicacion_resguardo"] = None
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
        if self.instance.orden_compra_esperada_id:
            for nombre in ("clasificacion", "trabajador_destinatario", "descripcion_contenido"):
                self.fields[nombre].disabled = True
            if self.instance.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
                self.fields["ubicacion_resguardo"].disabled = True
        else:
            self.fields["clasificacion"].choices = [
                (v, etiqueta) for v, etiqueta in self.fields["clasificacion"].choices
                if v != PaqueteAlmacen.Clasificacion.MIXTO or self.instance.clasificacion == v
            ]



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

        self.ubicaciones_automaticas = {}
        if paquete and paquete.orden_compra_esperada_id and paquete.clasificacion == PaqueteAlmacen.Clasificacion.REABASTECIMIENTO:
            # Solo automatizamos una ubicación conocida del almacén receptor.
            # Un destino en otro almacén requiere el flujo protegido existente.
            for fila in contexto_pedido_esperado(paquete.orden_compra_esperada)["filas"]:
                partida = fila["partida"]
                ubicacion = fila["ubicacion"]
                if partida.producto_id and ubicacion and ubicacion.almacen_id == paquete.almacen_receptor_id:
                    self.ubicaciones_automaticas[str(partida.producto_id)] = {
                        "id": ubicacion.pk, "etiqueta": ubicacion.etiqueta_completa,
                    }
            self.fields["ubicacion_destino"].required = False

    def clean(self):
        datos = super().clean()
        producto = datos.get("producto")
        if producto and self.paquete:
            sugerida = self.ubicaciones_automaticas.get(str(producto.pk))
            if sugerida:
                # El dato del POST nunca prevalece sobre una ubicación inequívoca.
                ubicacion = self.fields["ubicacion_destino"].queryset.filter(pk=sugerida["id"]).first()
                if ubicacion:
                    datos["ubicacion_destino"] = ubicacion
        if not datos.get("ubicacion_destino"):
            self.add_error("ubicacion_destino", "Define una ubicación válida antes de identificar el contenido.")
        return datos


class EntregaPaqueteForm(forms.Form):
    recibido_por_nombre = forms.CharField(max_length=255, widget=forms.TextInput(attrs={"class": "sipres-input"}))
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "sipres-textarea", "rows": 2}))


class EvidenciaPaqueteForm(forms.Form):
    tipo = forms.ChoiceField(choices=(("CAJA", "Caja"), ("ETIQUETA", "Etiqueta"), ("CONTENIDO", "Contenido")), widget=forms.Select(attrs={"class": "sipres-select"}))
    archivo = forms.FileField(widget=forms.ClearableFileInput(attrs={"class": "sipres-input", "accept": "image/*"}))
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "sipres-textarea", "rows": 2}))
