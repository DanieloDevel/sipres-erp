"""Controles compartidos para administraciones fuera de Sistema."""

from apps.sistema.models import EventoOperativo
from apps.sistema.services import auditoria_admin_operativo  # registra políticas
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo


class AdminSoloLecturaOperativaMixin:
    """Impide evadir servicios transaccionales desde Django Admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return bool(obj is not None and request.method in ("GET", "HEAD", "OPTIONS"))

    def has_delete_permission(self, request, obj=None):
        return False


class AdminAuditableMixin:
    """Audita mantenimiento legítimo sin copiar valores privados del modelo."""

    def _atributos_seguros(self, obj):
        if hasattr(obj, "activo"):
            return {"activo": bool(obj.activo)}
        if hasattr(obj, "activa"):
            return {"activo": bool(obj.activa)}
        return {}

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def _registrar(self, request, *, accion, obj, antes=None, campos=(), etiqueta=None):
        registrar_evento_operativo(
            modulo=obj._meta.app_label.upper(),
            accion=accion,
            resultado=EventoOperativo.Resultado.EXITOSO,
            descripcion={
                "ADMIN_REGISTRO_CREADO": "Se creó un registro desde Django Admin.",
                "ADMIN_REGISTRO_EDITADO": "Se editó un registro desde Django Admin.",
                "ADMIN_REGISTRO_ELIMINADO": "Se eliminó un registro desde Django Admin.",
            }[accion],
            entidad_tipo=obj._meta.label,
            entidad_id=str(obj.pk or ""),
            entidad_etiqueta=str(etiqueta if etiqueta is not None else obj)[:300],
            actor=request.user,
            antes={"atributos": antes} if antes else {},
            despues=(
                {"atributos": self._atributos_seguros(obj)}
                if accion != "ADMIN_REGISTRO_ELIMINADO" and self._atributos_seguros(obj)
                else {}
            ),
            metadatos={
                "campos_modificados": sorted(str(campo) for campo in campos),
                "modelo": obj._meta.label,
            },
            origen=EventoOperativo.Origen.ADMIN,
        )

    def save_model(self, request, obj, form, change):
        anterior = None
        if change:
            original = obj.__class__._default_manager.get(pk=obj.pk)
            anterior = self._atributos_seguros(original)
        super().save_model(request, obj, form, change)
        if change and not form.changed_data:
            return
        self._registrar(
            request,
            accion="ADMIN_REGISTRO_EDITADO" if change else "ADMIN_REGISTRO_CREADO",
            obj=obj,
            antes=anterior,
            campos=form.changed_data,
        )

    def delete_model(self, request, obj):
        anterior = self._atributos_seguros(obj)
        pk = obj.pk
        etiqueta = str(obj)
        super().delete_model(request, obj)
        obj.pk = pk
        self._registrar(
            request,
            accion="ADMIN_REGISTRO_ELIMINADO",
            obj=obj,
            antes=anterior,
            campos=(),
            etiqueta=etiqueta,
        )
