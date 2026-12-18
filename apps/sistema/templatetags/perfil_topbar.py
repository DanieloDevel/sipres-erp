from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def informacion_perfil_topbar(context):
    usuario = context["request"].user
    if not usuario.is_authenticated:
        return {}
    perfil = getattr(usuario, "perfil_sistema", None)
    persona = getattr(usuario, "persona_operativa", None)
    trabajador = (getattr(perfil, "trabajador", None)
                  or getattr(usuario, "trabajador_profile", None)
                  or getattr(persona, "trabajador", None))
    externo = getattr(usuario, "personal_externo", None) or getattr(persona, "personal_externo", None)
    expediente = trabajador or externo
    rol = getattr(perfil, "rol", None)
    empresa = getattr(perfil, "empresa", None) or getattr(expediente, "empresa", None)
    area = getattr(perfil, "area", None) or getattr(expediente, "area", None)
    puesto = getattr(expediente, "puesto", None)
    return {
        "nombre": usuario.get_full_name() or getattr(expediente, "nombre_completo", "") or usuario.username,
        "usuario": usuario.username,
        "correo": usuario.email,
        "tipo": "Trabajador" if trabajador else "Personal externo" if externo else "Cuenta administrativa",
        "rol": "Administrador del sistema" if usuario.is_superuser else (rol.nombre if rol else "Sin rol institucional asignado"),
        "empresa": getattr(empresa, "nombre_comercial", ""),
        "area": getattr(area, "nombre", ""),
        "puesto": getattr(puesto, "nombre", ""),
        "activo": bool(usuario.is_active and (not perfil or perfil.activo)),
    }
