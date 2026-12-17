import re
import secrets
import string
import unicodedata

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q

from apps.sistema.models import PerfilUsuarioSistema, RolSistema, PermisoRolModulo, PermisoUsuarioModulo
from apps.sistema.services.rbac_catalogo import MAPA_ACCIONES_HEREDADAS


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

def validar_edicion_propia_trabajador(actor, anterior, propuesto):
    """Impide cambiar la autoridad propia mediante la edición laboral.

    Se llama antes de guardar y dentro de la transacción de edición, con el
    expediente previo bloqueado. La sincronización de terceros no cambia.
    """
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied("Cuenta no autorizada.")
    perfil = PerfilUsuarioSistema.objects.select_for_update().filter(usuario_id=actor.pk).first()
    if anterior.usuario_id != actor.pk and not (perfil and perfil.trabajador_id == anterior.pk):
        return
    campos = ("area_id", "puesto_id", "empresa_id", "activo", "estado_laboral", "fecha_baja")
    if any(getattr(anterior, campo) != getattr(propuesto, campo) for campo in campos):
        raise PermissionDenied("Los cambios de adscripción o estado propios requieren otro administrador autorizado.")
    if anterior.usuario_id == actor.pk:
        # Incluso si el formulario no cambia la adscripción, una divergencia
        # previa entre el expediente y el perfil no puede elevar al propio actor.
        rol = obtener_rol_trabajador(propuesto)
        if not perfil or perfil.rol_id != rol.pk or perfil.activo != propuesto.activo or perfil.trabajador_id != anterior.pk:
            raise PermissionDenied("La sincronización de autoridad propia requiere otro administrador autorizado.")


def _filtro_facultades_administrativas():
    # Misma frontera que SEC-03: SISTEMA más allá de la consulta.
    # Incluye concesiones inactivas para no dejar autoridad latente.
    filtro = Q(pk__in=[])
    for accion, campo in MAPA_ACCIONES_HEREDADAS.items():
        if accion != "ver":
            filtro |= Q(**{campo: True})
    return filtro


def _roles_administrativos(ids):
    return PermisoRolModulo.objects.filter(
        _filtro_facultades_administrativas(), rol_id__in=ids, modulo__clave="SISTEMA"
    ).exists()


def validar_autoridad_administrativa_trabajador(actor, propuesto, *, anterior=None):
    """Evita conceder o alterar autoridad técnica por la vía de RRHH.

    El alta y la edición laborales ordinarias conservan sus permisos actuales.
    Se invoca en la transacción de la vista antes de persistir datos.
    """
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied("Cuenta no autorizada.")
    if actor.is_superuser:
        return
    mensaje = "Los cambios de autoridad administrativa requieren un superusuario autorizado."
    if anterior is None:
        if _roles_administrativos([obtener_rol_trabajador(propuesto).pk]):
            raise PermissionDenied(mensaje)
        return

    perfiles = list(PerfilUsuarioSistema.objects.select_for_update().filter(
        Q(trabajador_id=anterior.pk) | Q(usuario_id=anterior.usuario_id)
    ))
    ids_usuarios = {p.usuario_id for p in perfiles}
    if anterior.usuario_id:
        ids_usuarios.add(anterior.usuario_id)
    if not ids_usuarios:
        return
    usuarios = list(User.objects.select_for_update().filter(pk__in=ids_usuarios))
    # El correo laboral es el destino efectivo de recuperación de contraseña.
    # No permitir que un editor de RRHH redirija la recuperación de otra cuenta.
    correo_anterior = (anterior.correo or "").strip().casefold()
    correo_propuesto = (propuesto.correo or "").strip().casefold()
    if correo_anterior != correo_propuesto and ids_usuarios != {actor.pk}:
        raise PermissionDenied("El cambio del correo de recuperación de otra cuenta requiere un superusuario autorizado.")
    protegido = any(u.is_superuser or u.is_staff or u.groups.exists() or u.user_permissions.exists() for u in usuarios)
    for perfil in perfiles:
        roles = [perfil.rol_id, *perfil.roles_adicionales.values_list("pk", flat=True)]
        protegido |= _roles_administrativos(roles) or PermisoUsuarioModulo.objects.filter(
            _filtro_facultades_administrativas(), perfil=perfil, modulo__clave="SISTEMA"
        ).exists()
    campos = ("area_id", "puesto_id", "empresa_id", "activo", "estado_laboral", "fecha_baja")
    cambio = any(getattr(anterior, campo) != getattr(propuesto, campo) for campo in campos)
    cambio |= (anterior.correo or "") != (propuesto.correo or "")
    if anterior.usuario_id:
        rol = obtener_rol_trabajador(propuesto)
        perfil = next((p for p in perfiles if p.usuario_id == anterior.usuario_id), None)
        sincronizacion = not perfil or perfil.rol_id != rol.pk or perfil.activo != propuesto.activo or perfil.trabajador_id != anterior.pk
        cambio |= sincronizacion
        if _roles_administrativos([rol.pk]) and sincronizacion:
            raise PermissionDenied(mensaje)
    if protegido and cambio:
        raise PermissionDenied(mensaje)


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
