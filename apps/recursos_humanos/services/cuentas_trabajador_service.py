import re
import secrets
import string
import unicodedata

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.sistema.models import PerfilUsuarioSistema, RolSistema


User = get_user_model()


def _normalizar_fragmento_username(valor):
    valor = unicodedata.normalize(
        "NFKD",
        valor or "",
    )

    valor = valor.encode(
        "ascii",
        "ignore",
    ).decode("ascii")

    valor = valor.lower().strip()

    return re.sub(
        r"[^a-z0-9]",
        "",
        valor,
    )


def generar_username_trabajador(trabajador):
    primer_nombre = (
        (trabajador.nombre or "")
        .strip()
        .split()[0]
        if trabajador.nombre
        else ""
    )

    apellido = (
        (trabajador.apellido_paterno or "")
        .strip()
        .split()[0]
        if trabajador.apellido_paterno
        else ""
    )

    nombre_normalizado = _normalizar_fragmento_username(
        primer_nombre
    )

    apellido_normalizado = _normalizar_fragmento_username(
        apellido
    )

    if not nombre_normalizado or not apellido_normalizado:
        raise ValidationError(
            "No fue posible generar el usuario. "
            "El trabajador debe tener nombre y apellido paterno válidos."
        )

    base = (
        f"{nombre_normalizado}."
        f"{apellido_normalizado}"
    )

    username = base
    consecutivo = 2

    while User.objects.filter(
        username=username
    ).exists():
        username = (
            f"{base}{consecutivo}"
        )
        consecutivo += 1

    return username


def generar_password_temporal(longitud=14):
    if longitud < 12:
        longitud = 12

    minusculas = string.ascii_lowercase
    mayusculas = string.ascii_uppercase
    numeros = string.digits
    especiales = "!@#$%&*?"

    caracteres = (
        minusculas
        + mayusculas
        + numeros
        + especiales
    )

    password = [
        secrets.choice(minusculas),
        secrets.choice(mayusculas),
        secrets.choice(numeros),
        secrets.choice(especiales),
    ]

    password.extend(
        secrets.choice(caracteres)
        for _ in range(longitud - 4)
    )

    secrets.SystemRandom().shuffle(password)

    return "".join(password)


def obtener_rol_trabajador(trabajador):
    if not trabajador.area_id:
        raise ValidationError(
            "El trabajador no tiene un área asignada."
        )

    if not trabajador.puesto_id:
        raise ValidationError(
            "El trabajador no tiene un puesto asignado."
        )

    area_sistema = trabajador.area.area_sistema
    jerarquia_sistema = (
        trabajador.puesto.jerarquia_sistema
    )

    if not area_sistema:
        raise ValidationError(
            f'El área "{trabajador.area.nombre}" '
            "no tiene configurada su equivalencia "
            "con un área de SiPREs."
        )

    if not jerarquia_sistema:
        raise ValidationError(
            f'El puesto "{trabajador.puesto.nombre}" '
            "no tiene configurada su jerarquía "
            "en SiPREs."
        )

    rol = (
        RolSistema.objects
        .filter(
            clave=RolSistema.clave_institucional(area_sistema, jerarquia_sistema),
            activo=True,
        )
        .first()
    )

    if not rol:
        raise ValidationError(
            "No existe un rol activo para la combinación "
            f'"{trabajador.area.nombre}" / '
            f'"{trabajador.puesto.nombre}". '
            "Configure el rol del sistema antes de continuar."
        )

    return rol


@transaction.atomic
def crear_cuenta_trabajador(trabajador):
    trabajador_original = trabajador

    trabajador = (
        trabajador.__class__.objects
        .select_for_update()
        .select_related(
            "area",
            "puesto",
        )
        .get(pk=trabajador.pk)
    )

    if trabajador.usuario_id:
        raise ValidationError(
            "Este trabajador ya tiene una cuenta de SiPREs vinculada."
        )

    perfil_existente = (
        PerfilUsuarioSistema.objects
        .filter(trabajador=trabajador)
        .select_related("usuario")
        .first()
    )

    if perfil_existente:
        raise ValidationError(
            "Este trabajador ya está vinculado a un perfil "
            "de usuario del sistema."
        )

    rol = obtener_rol_trabajador(
        trabajador
    )

    username = generar_username_trabajador(
        trabajador
    )

    password_temporal = (
        generar_password_temporal()
    )

    apellidos = " ".join(
        parte
        for parte in [
            trabajador.apellido_paterno,
            trabajador.apellido_materno,
        ]
        if parte
    )

    usuario = User(
        username=username,
        first_name=trabajador.nombre,
        last_name=apellidos,
        email=trabajador.correo or "",
        is_active=True,
        is_staff=False,
        is_superuser=False,
    )

    usuario.set_password(
        password_temporal
    )

    usuario.save()

    perfil = PerfilUsuarioSistema.objects.create(
        usuario=usuario,
        rol=rol,
        trabajador=trabajador,
        activo=True,
        debe_cambiar_password=True,
    )

    trabajador.usuario = usuario

    trabajador.save(
        update_fields=[
            "usuario",
            "actualizado_en",
        ]
    )
    # Mantener sincronizada también la instancia que recibió
    # el servicio para evitar que un save posterior vuelva
    # a escribir usuario=None.
    trabajador_original.usuario = usuario

    from apps.sistema.models import EventoOperativo
    from apps.sistema.services.auditoria_administrativa import snapshot_usuario
    from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
    estado = snapshot_usuario(usuario)
    registrar_evento_operativo(
        modulo='SISTEMA', accion='USUARIO_CREADO',
        resultado=EventoOperativo.Resultado.EXITOSO,
        descripcion=f'Se creó la cuenta {usuario.username} desde Recursos Humanos.',
        entidad_tipo='auth.User', entidad_id=usuario.pk,
        entidad_etiqueta=usuario.username,
        despues={'estado': estado},
        referencias={'usuario_id': usuario.pk, 'rol_id': rol.pk},
        origen=None,
    )

    return {
        "usuario": usuario,
        "perfil": perfil,
        "username": username,
        "password_temporal": password_temporal,
        "rol": rol,
    }

@transaction.atomic
def actualizar_rol_cuenta_trabajador(trabajador):
    """
    Sincroniza el RolSistema del usuario cuando cambia
    el área o puesto del trabajador.

    No crea una cuenta nueva.
    Si el trabajador todavía no tiene usuario, no hace nada.
    """

    trabajador = (
        trabajador.__class__.objects
        .select_for_update()
        .select_related(
            "area",
            "puesto",
            "usuario",
        )
        .get(pk=trabajador.pk)
    )

    if not trabajador.usuario_id:
        return None

    rol = obtener_rol_trabajador(
        trabajador
    )

    perfil = (
        PerfilUsuarioSistema.objects
        .select_for_update()
        .filter(
            usuario=trabajador.usuario
        )
        .first()
    )

    if not perfil:
        raise ValidationError(
            "El trabajador tiene un usuario vinculado, "
            "pero ese usuario no cuenta con un perfil del sistema."
        )

    if (
        perfil.trabajador_id
        and perfil.trabajador_id != trabajador.pk
    ):
        raise ValidationError(
            "El perfil del usuario está vinculado "
            "a otro trabajador."
        )

    rol_anterior_id = perfil.rol_id
    activo_anterior = perfil.activo
    from apps.sistema.services.auditoria_administrativa import snapshot_usuario
    estado_anterior = snapshot_usuario(trabajador.usuario)

    perfil.trabajador = trabajador
    perfil.rol = rol
    perfil.activo = trabajador.activo

    perfil.save(
        update_fields=[
            "trabajador",
            "rol",
            "activo",
            "actualizado_en",
        ]
    )

    if rol_anterior_id != rol.pk or activo_anterior != perfil.activo:
        from apps.sistema.models import EventoOperativo
        from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
        estado_posterior = snapshot_usuario(trabajador.usuario)
        if rol_anterior_id != rol.pk:
            registrar_evento_operativo(
                modulo='SISTEMA', accion='ROL_CAMBIADO',
                resultado=EventoOperativo.Resultado.EXITOSO,
                descripcion=f'Se sincronizó el rol de {trabajador.usuario.username} desde Recursos Humanos.',
                entidad_tipo='auth.User', entidad_id=trabajador.usuario_id,
                entidad_etiqueta=trabajador.usuario.username,
                antes={'estado': estado_anterior},
                despues={'estado': estado_posterior},
                referencias={'usuario_id': trabajador.usuario_id, 'rol_id': rol.pk},
                metadatos={'campos_modificados': ['rol']}, origen=None,
            )
        if activo_anterior != perfil.activo:
            accion = 'USUARIO_ACTIVADO' if perfil.activo else 'USUARIO_DESACTIVADO'
            registrar_evento_operativo(
                modulo='SISTEMA', accion=accion,
                resultado=EventoOperativo.Resultado.EXITOSO,
                descripcion=f'Se sincronizó el estado de {trabajador.usuario.username} desde Recursos Humanos.',
                entidad_tipo='auth.User', entidad_id=trabajador.usuario_id,
                entidad_etiqueta=trabajador.usuario.username,
                antes={'estado': estado_anterior},
                despues={'estado': estado_posterior},
                referencias={'usuario_id': trabajador.usuario_id, 'rol_id': rol.pk},
                metadatos={'campos_modificados': ['perfil_activo']}, origen=None,
            )

    return rol
