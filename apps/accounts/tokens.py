from django.contrib.auth.tokens import PasswordResetTokenGenerator


class TokenRecuperacionTrabajador(PasswordResetTokenGenerator):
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
