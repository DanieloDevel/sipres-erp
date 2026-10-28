import json
import uuid
from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.almacen.models import AlmacenFisico, ProductoAlmacen, UnidadMedidaAlmacen

from .models import (
    CotizacionProveedor, PagoExternoCompra, PartidaCotizacionProveedor, PartidaSolicitudCompra,
    Proveedor, SolicitudCompra,
)
from apps.sistema.services.permisos_service import usuario_tiene_permiso


MAX_PARTIDAS_REABASTECIMIENTO = 100


class SolicitudPagoCompraForm(forms.Form):
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput)
    importe = forms.DecimalField(min_value=Decimal("0.01"), max_digits=16, decimal_places=2)
    beneficiario = forms.CharField(max_length=200)
    datos_bancarios_enmascarados = forms.CharField(required=False, max_length=250, help_text="Solo datos enmascarados; no capture credenciales ni códigos de autenticación.")
    concepto = forms.CharField(required=False, max_length=250)
    vencimiento = forms.DateTimeField(required=False, widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))
    instrucciones_documento = forms.FileField(required=False, help_text="PDF o imagen; no incluya credenciales bancarias.")

    def __init__(self, *args, saldo_disponible=None, **kwargs):
        super().__init__(*args, **kwargs)
        if saldo_disponible is not None:
            self.fields["importe"].max_value = saldo_disponible
            self.fields["importe"].widget.attrs["max"] = saldo_disponible
            if not self.is_bound:
                self.fields["importe"].initial = saldo_disponible
        for field in self.fields.values():
            if isinstance(field.widget, forms.HiddenInput):
                continue
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"

    def clean_datos_bancarios_enmascarados(self):
        valor = self.cleaned_data.get("datos_bancarios_enmascarados") or ""
        prohibidos = ("contraseña", "password", "token", "cvv", "nip", "código de autenticación", "codigo de autenticacion")
        if any(texto in valor.casefold() for texto in prohibidos):
            raise forms.ValidationError("No capture credenciales ni códigos de autenticación bancaria.")
        return valor


class PagoExternoCompraForm(forms.Form):
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput)
    estado = forms.ChoiceField(choices=PagoExternoCompra.Estado.choices)
    importe = forms.DecimalField(min_value=Decimal("0.01"), max_digits=16, decimal_places=2)
    fecha_pago = forms.DateTimeField(widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    referencia = forms.CharField(max_length=180)
    comprobante = forms.FileField()
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, saldo_disponible=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["clave_idempotencia"].initial = uuid.uuid4()
        if saldo_disponible is not None:
            self.fields["importe"].max_value = saldo_disponible
            self.fields["importe"].widget.attrs["max"] = saldo_disponible
            if not self.is_bound:
                self.fields["importe"].initial = saldo_disponible
        for field in self.fields.values():
            if isinstance(field.widget, forms.HiddenInput):
                continue
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"


class SolicitarAutorizacionCompraForm(forms.Form):
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput)
    observaciones = forms.CharField(required=False, max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))


class DecisionAutorizacionCompraForm(forms.Form):
    decision = forms.ChoiceField(choices=(
        ("AUTORIZAR", "Autorizar gasto presentado"),
        ("RECHAZAR", "Rechazar"),
        ("DEVOLVER", "Devolver para ajustes"),
    ))
    observaciones = forms.CharField(required=False, max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["decision"].widget.attrs["class"] = "form-select"
        self.fields["observaciones"].widget.attrs["class"] = "form-control"

    def clean(self):
        datos = super().clean()
        if datos.get("decision") in {"RECHAZAR", "DEVOLVER"} and not (datos.get("observaciones") or "").strip():
            self.add_error("observaciones", "Indica el motivo de la decisión.")
        return datos


class DelegacionAutorizacionCompraForm(forms.Form):
    delegado = forms.ModelChoiceField(queryset=get_user_model().objects.none())
    alcance = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 2}))
    vence_en = forms.DateTimeField(required=False, widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    monto_limite = forms.DecimalField(required=False, min_value=0, max_digits=16, decimal_places=2)
    moneda_limite = forms.CharField(required=False, min_length=3, max_length=3)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        candidatos = [
            usuario.pk for usuario in get_user_model().objects.filter(is_active=True)
            if usuario_tiene_permiso(usuario, "COMPRAS", "autorizar")
        ]
        self.fields["delegado"].queryset = get_user_model().objects.filter(pk__in=candidatos).order_by("first_name", "last_name", "username")
        for campo in self.fields.values():
            campo.widget.attrs["class"] = "form-select" if isinstance(campo.widget, forms.Select) else "form-control"

    def clean(self):
        datos = super().clean()
        if datos.get("vence_en") and datos["vence_en"] <= timezone.now():
            self.add_error("vence_en", "El vencimiento debe ser posterior al momento actual.")
        if datos.get("monto_limite") is not None and not (datos.get("moneda_limite") or "").strip():
            self.add_error("moneda_limite", "Indica la moneda del límite.")
        datos["moneda_limite"] = (datos.get("moneda_limite") or "").strip().upper()
        return datos


class SolicitudReabastecimientoForm(forms.Form):
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput)
    partidas_json = forms.CharField(widget=forms.HiddenInput)
    almacen = forms.ModelChoiceField(queryset=AlmacenFisico.objects.none())
    motivo = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=1000)
    prioridad = forms.ChoiceField(choices=SolicitudCompra.Prioridad.choices)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["almacen"].queryset = AlmacenFisico.objects.filter(activo=True).order_by("empresa", "nombre")
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs["class"] = "form-select"
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs["class"] = "form-control"
            else:
                field.widget.attrs["class"] = "form-control"

    def clean_partidas_json(self):
        valor = self.cleaned_data["partidas_json"]
        try:
            datos = json.loads(valor)
        except (TypeError, ValueError, json.JSONDecodeError):
            raise forms.ValidationError("No fue posible leer las partidas. Revísalas e intenta nuevamente.")
        if not isinstance(datos, list) or not datos:
            raise forms.ValidationError("Agrega al menos una partida a la solicitud.")
        if len(datos) > MAX_PARTIDAS_REABASTECIMIENTO:
            raise forms.ValidationError(f"La solicitud admite hasta {MAX_PARTIDAS_REABASTECIMIENTO} partidas.")

        ids_producto, ids_unidad, normalizadas = [], [], []
        for indice, partida in enumerate(datos, start=1):
            if not isinstance(partida, dict):
                raise forms.ValidationError(f"La partida {indice} no tiene una estructura válida.")
            producto_id = partida.get("producto_id")
            unidad_id = partida.get("unidad_id")
            descripcion = " ".join(str(partida.get("descripcion") or "").split())
            try:
                cantidad = Decimal(str(partida.get("cantidad")))
            except (InvalidOperation, TypeError, ValueError):
                raise forms.ValidationError(f"La cantidad de la partida {indice} no es válida.")
            if cantidad <= 0:
                raise forms.ValidationError(f"La cantidad de la partida {indice} debe ser mayor que cero.")
            if producto_id:
                try:
                    producto_id = int(producto_id)
                except (TypeError, ValueError):
                    raise forms.ValidationError(f"El producto de la partida {indice} no es válido.")
                ids_producto.append(producto_id)
            else:
                if not descripcion:
                    raise forms.ValidationError(f"Describe el material no catalogado de la partida {indice}.")
                try:
                    unidad_id = int(unidad_id)
                except (TypeError, ValueError):
                    raise forms.ValidationError(f"Selecciona la unidad de la partida {indice}.")
                ids_unidad.append(unidad_id)
            normalizadas.append({
                "producto_id": producto_id, "unidad_id": unidad_id,
                "descripcion": descripcion, "cantidad": cantidad,
                "observaciones": " ".join(str(partida.get("observaciones") or "").split()),
                "orden": indice,
            })
        if len(ids_producto) != len(set(ids_producto)):
            raise forms.ValidationError("Un producto catalogado no puede repetirse en la misma solicitud.")
        productos = {p.pk: p for p in ProductoAlmacen.objects.filter(pk__in=ids_producto, activo=True).select_related("unidad")}
        if len(productos) != len(ids_producto):
            raise forms.ValidationError("Una o más partidas contienen productos inexistentes o inactivos.")
        unidades = {u.pk: u for u in UnidadMedidaAlmacen.objects.filter(pk__in=ids_unidad, activo=True)}
        if len(unidades) != len(set(ids_unidad)):
            raise forms.ValidationError("Una o más partidas contienen unidades inexistentes o inactivas.")
        for partida in normalizadas:
            if partida["producto_id"]:
                partida["producto"] = productos[partida["producto_id"]]
                partida["unidad"] = partida["producto"].unidad
                partida["descripcion"] = partida["descripcion"] or partida["producto"].nombre
            else:
                partida["producto"] = None
                partida["unidad"] = unidades[partida["unidad_id"]]
        return normalizadas


class RevisionPartidaSolicitudForm(forms.Form):
    decision = forms.ChoiceField(choices=PartidaSolicitudCompra.EstadoRevision.choices)
    observaciones = forms.CharField(required=False, max_length=1000, widget=forms.Textarea(attrs={"rows": 2}))

    def clean(self):
        datos = super().clean()
        if datos.get("decision") == PartidaSolicitudCompra.EstadoRevision.NO_PROCEDE and not (datos.get("observaciones") or "").strip():
            self.add_error("observaciones", "Indica el motivo por el que la partida no procede.")
        return datos


class FiltroSolicitudesEnviadasForm(forms.Form):
    q = forms.CharField(required=False, max_length=120)
    estado = forms.ChoiceField(
        required=False, choices=(("", "Todos"), *SolicitudCompra.Estado.choices),
    )
    fecha_desde = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    fecha_hasta = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"

    def clean(self):
        datos = super().clean()
        if datos.get("fecha_desde") and datos.get("fecha_hasta") and datos["fecha_desde"] > datos["fecha_hasta"]:
            raise forms.ValidationError("La fecha inicial no puede ser posterior a la fecha final.")
        datos["busqueda"] = (datos.pop("q", "") or "").strip()
        return datos


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = (
            "nombre", "rfc", "contacto", "telefono", "correo", "direccion",
            "sitio_web", "numero_cliente", "observaciones", "activo",
        )
        widgets = {"direccion": forms.Textarea(attrs={"rows": 2}), "observaciones": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-check-input"
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs["class"] = "form-select"
            else:
                field.widget.attrs["class"] = "form-control"

    def clean_observaciones(self):
        valor = self.cleaned_data.get("observaciones") or ""
        normalizado = valor.casefold()
        if any(texto in normalizado for texto in ("contraseña", "password", "clave de acceso", "token de acceso", "cvv", "nip bancario")):
            raise forms.ValidationError("No registres credenciales ni datos bancarios sensibles en observaciones.")
        return valor


class CotizacionProveedorForm(forms.ModelForm):
    clave_idempotencia = forms.UUIDField(widget=forms.HiddenInput)
    version_edicion = forms.IntegerField(required=False, widget=forms.HiddenInput)
    partidas_json = forms.CharField(widget=forms.HiddenInput)
    documento = forms.FileField(required=False, help_text="PDF, JPG, PNG o WEBP; máximo 15 MB.")

    class Meta:
        model = CotizacionProveedor
        fields = (
            "proveedor", "referencia", "fecha_cotizacion", "vigencia_hasta", "modalidad",
            "moneda", "tratamiento_iva", "tasa_iva", "descuento", "costo_envio",
            "tratamiento_iva_envio", "otros_costos", "tratamiento_iva_otros",
            "costos_adicionales_confirmados", "tiempo_entrega",
            "modalidad_entrega", "lugar_entrega", "observaciones", "condiciones_comerciales",
        )
        widgets = {
            "fecha_cotizacion": forms.DateInput(attrs={"type": "date"}),
            "vigencia_hasta": forms.DateInput(attrs={"type": "date"}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
            "condiciones_comerciales": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, solicitud=None, **kwargs):
        self.solicitud = solicitud
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["clave_idempotencia"].initial = uuid.uuid4()
            if self.instance and self.instance.pk:
                self.fields["version_edicion"].initial = self.instance.version_edicion
        self.fields["proveedor"].queryset = Proveedor.objects.filter(activo=True).order_by("nombre")
        self.fields["tiempo_entrega"].label = "Plazo general de la propuesta"
        self.fields["costos_adicionales_confirmados"].label = "Confirmo que los costos registrados están completos y vigentes"
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-check-input"
            else:
                field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"

    def clean_partidas_json(self):
        try:
            datos = json.loads(self.cleaned_data["partidas_json"])
        except (TypeError, ValueError, json.JSONDecodeError):
            raise forms.ValidationError("No fue posible leer las partidas ofertadas.")
        if not isinstance(datos, list) or not datos:
            raise forms.ValidationError("Selecciona al menos una partida que proceda.")
        ids = []
        normalizadas = []
        for item in datos:
            try:
                partida_id = int(item.get("partida_id"))
                cantidad = Decimal(str(item.get("cantidad")))
                precio = Decimal(str(item.get("precio_unitario")))
            except (TypeError, ValueError, InvalidOperation):
                raise forms.ValidationError("Una partida contiene cantidades o precios inválidos.")
            if cantidad <= 0 or precio < 0:
                raise forms.ValidationError("Las cantidades deben ser positivas y los precios no negativos.")
            ids.append(partida_id)
            normalizadas.append({
                "partida_id": partida_id, "cantidad": cantidad, "precio_unitario": precio,
                "descripcion": " ".join(str(item.get("descripcion") or "").split())[:500],
                "disponible": item.get("disponible", True) is True,
                "tiempo_entrega": " ".join(str(item.get("tiempo_entrega") or "").split()),
                "observaciones": " ".join(str(item.get("observaciones") or "").split()),
                "es_alternativa": item.get("es_alternativa", False) is True,
            })
        if len(ids) != len(set(ids)):
            raise forms.ValidationError("Una partida no puede repetirse en la propuesta.")
        partidas = {p.pk: p for p in PartidaSolicitudCompra.objects.filter(
            pk__in=ids, solicitud=self.solicitud,
            estado_revision=PartidaSolicitudCompra.EstadoRevision.PROCEDE,
        )}
        if len(partidas) != len(ids):
            raise forms.ValidationError("Solo pueden cotizarse partidas de esta solicitud que proceden.")
        for item in normalizadas:
            item["partida"] = partidas[item["partida_id"]]
            if item["cantidad"] > item["partida"].cantidad_solicitada:
                raise forms.ValidationError("Una cantidad ofertada excede la solicitada.")
            item["descripcion"] = item["descripcion"] or item["partida"].descripcion_snapshot
        return normalizadas

    def clean_documento(self):
        from .models import validar_documento_cotizacion_proveedor
        return validar_documento_cotizacion_proveedor(self.cleaned_data.get("documento"))


class SeleccionPropuestaForm(forms.Form):
    oferta_id = forms.IntegerField()
    cantidad = forms.DecimalField(min_value=Decimal("0.01"), max_digits=12, decimal_places=2)
    justificacion = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 2}))


class ValidacionAlternativaForm(forms.Form):
    decision = forms.ChoiceField(choices=(("APROBADA", "Aprobar alternativa"), ("RECHAZADA", "Rechazar alternativa")))
    observaciones = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 2}))
