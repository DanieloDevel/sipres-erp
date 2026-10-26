import json
from decimal import Decimal, InvalidOperation

from django import forms

from apps.almacen.models import AlmacenFisico, ProductoAlmacen, UnidadMedidaAlmacen

from .models import PartidaSolicitudCompra, SolicitudCompra


MAX_PARTIDAS_REABASTECIMIENTO = 100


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
