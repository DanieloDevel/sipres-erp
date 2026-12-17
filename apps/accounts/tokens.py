from django.contrib.auth.tokens import PasswordResetTokenGenerator


def usuarios_elegibles_recuperacion(email):
    from apps.recursos_humanos.models import Trabajador

    trabajadores = list(Trabajador.objects.select_related(
        "usuario", "usuario__perfil_sistema"
    ).filter(correo__iexact=email.strip(), usuario__isnull=False,
             activo=True, usuario__is_active=True).exclude(
                 estado_laboral__in=["BAJA", "FINIQUITADO"]
             )[:2])
    # Un correo compartido requiere aclarar la identidad con RH.
    if len(trabajadores) != 1:
        return []
    trabajador = trabajadores[0]
    usuario = trabajador.usuario
    perfil = getattr(usuario, "perfil_sistema", None)
    if (not trabajador.activo or trabajador.estado_laboral in ("BAJA", "FINIQUITADO")
            or not usuario.is_active or usuario.is_staff or usuario.is_superuser
            or not usuario.has_usable_password()
            or (perfil and not perfil.activo)):
        return []
    return [usuario]


class TokenRecuperacionTrabajador(PasswordResetTokenGenerator):
    def check_token(self, user, token):
        # La autorización debe seguir vigente al consumir el enlace, no solo al emitirlo.
        if not super().check_token(user, token):
            return False
        trabajador = getattr(user, "trabajador_profile", None)
        if not trabajador or not trabajador.correo:
            return False
        candidatos = usuarios_elegibles_recuperacion(trabajador.correo)
        return len(candidatos) == 1 and candidatos[0].pk == user.pk

    def _make_hash_value(self, user, timestamp):
        trabajador = getattr(user, "trabajador_profile", None)
        perfil = getattr(user, "perfil_sistema", None)
        datos = (
            trabajador.correo, trabajador.activo, trabajador.estado_laboral
        ) if trabajador else ()
        return super()._make_hash_value(user, timestamp) + repr(
            (datos, user.is_active, perfil.activo if perfil else None)
        )


token_recuperacion = TokenRecuperacionTrabajador()
