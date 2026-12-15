"""Reutiliza la matriz institucional; no asigna ni modifica permisos."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from apps.sistema.services.permisos_service import (
    obtener_perfil_usuario, roles_efectivos_perfil, usuario_tiene_permiso,
)


def usuario_vigente(usuario):
    if not getattr(usuario, "is_authenticated", False) or not usuario.pk:
        raise PermissionDenied("Se requiere un usuario autenticado.")
    vigente = get_user_model().objects.filter(pk=usuario.pk, is_active=True).first()
    if vigente is None:
        raise PermissionDenied("El usuario no está activo.")
    return vigente


def exigir_permiso(usuario, accion, modulo="LICITACIONES"):
    vigente = usuario_vigente(usuario)
    if not (usuario_tiene_permiso(vigente, modulo, "ver") and
            usuario_tiene_permiso(vigente, modulo, accion)):
        raise PermissionDenied("No tiene permiso para esta operación.")
    return vigente


def exigir_direccion(usuario):
    vigente = exigir_permiso(usuario, "autorizar", "DIRECCION")
    # Una decisión institucional no se deduce solamente del acceso técnico.
    if not any(rol.area == "DIRECCION" for rol in
               roles_efectivos_perfil(obtener_perfil_usuario(vigente))):
        raise PermissionDenied("La resolución corresponde a Dirección.")
    return vigente


def validar_responsable(responsable_id):
    if responsable_id is None:
        return None
    responsable = get_user_model().objects.filter(pk=responsable_id, is_active=True).first()
    if not responsable or not usuario_tiene_permiso(responsable, "LICITACIONES", "ver"):
        from django.core.exceptions import ValidationError
        raise ValidationError({"responsable": "Seleccione un usuario con acceso a Licitaciones."})
    return responsable
