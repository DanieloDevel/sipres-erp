#apps sistema views.py
from datetime import datetime, time, timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from apps.core.navigation import safe_navigation_url
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
import uuid

from apps.sistema.decorators import (
    acceso_logs_operativos_required,
    auditar_errores_administrativos,
    permiso_modulo_required,
)
from apps.sistema.models import (
    RolSistema,
    ModuloSistema,
    EventoOperativo,
    PermisoRolModulo,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
)
from django.contrib.auth import get_user_model

from apps.sistema.forms import (
    AsignacionRolesAdicionalesForm,
    UsuarioSistemaCreateForm,
    UsuarioSistemaUpdateForm,
    UsuarioSistemaPasswordForm,
)
from apps.recursos_humanos.models import Trabajador
User = get_user_model()
from apps.sistema.services.permisos_service import (
    obtener_accesos_efectivos_usuario,
    resumen_permisos_roles,
    roles_efectivos_perfil,
)
from apps.sistema.services.permisos_service import (
    permisos_roles_efectivos,
    usuario_puede_ver_logs_operativos,
    usuario_tiene_permiso,
)
from apps.sistema.services.flujo_notificaciones_service import clave_evento_flujo
from apps.sistema.services.seguridad_cuentas import (
    exigir_superusuario, exigir_gestion_cuenta, exigir_alta_o_edicion,
)
from apps.sistema.services.auditoria_operativa import registrar_evento_operativo
from apps.sistema.services.auditoria_administrativa import (
    clasificar_cambio_permisos,
    modulos_con_cambio,
    snapshot_permisos,
    snapshot_usuario,
)

FACULTADES_ALMACEN = (
    'puede_preparar_material', 'puede_entregar_material',
    'puede_conciliar_devolucion', 'puede_ajustar_inventario',
    'puede_trasladar_inventario', 'puede_resolver_incidencias',
    'puede_administrar_catalogos',
)

FACULTADES_PREFACTURACION = (
    'puede_crear_prefactura', 'puede_editar_prefactura',
    'puede_consultar_todas_prefacturas', 'puede_reasignar_prefactura',
    'puede_confirmar_envio_prefactura',
    'puede_registrar_aceptacion_prefactura',
)

from .models import NotificacionSistema

@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def sistema_dashboard(request):
    total_roles = RolSistema.objects.count()
    roles_activos = RolSistema.objects.filter(activo=True).count()
    total_modulos = ModuloSistema.objects.count()
    modulos_activos = ModuloSistema.objects.filter(activo=True).count()
    total_perfiles = PerfilUsuarioSistema.objects.count()
    perfiles_activos = PerfilUsuarioSistema.objects.filter(activo=True).count()

    roles_recientes = RolSistema.objects.filter(activo=True).order_by('area', 'jerarquia', 'nombre')[:8]
    modulos = ModuloSistema.objects.filter(activo=True).order_by('orden', 'nombre')

    return render(request, 'sistema/dashboard.html', {
        'total_roles': total_roles,
        'roles_activos': roles_activos,
        'total_modulos': total_modulos,
        'modulos_activos': modulos_activos,
        'total_perfiles': total_perfiles,
        'perfiles_activos': perfiles_activos,
        'roles_recientes': roles_recientes,
        'modulos': modulos,
    })


@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def roles_index(request):
    roles = RolSistema.objects.prefetch_related(
        'permisos_modulo',
        'permisos_modulo__modulo'
    ).filter(
        activo=True
    ).order_by('area', 'jerarquia', 'nombre')

    return render(request, 'sistema/roles/index.html', {
        'roles': roles,
    })


@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def asignar_roles_index(request):
    termino = (request.GET.get('q') or '').strip()
    perfiles = PerfilUsuarioSistema.objects.select_related(
        'usuario', 'rol', 'trabajador', 'trabajador__area', 'empresa', 'area',
        'usuario__personal_externo', 'usuario__persona_operativa',
    ).prefetch_related('roles_adicionales').order_by(
        'usuario__first_name', 'usuario__last_name', 'usuario__username'
    )
    if termino:
        perfiles = perfiles.filter(
            Q(usuario__username__icontains=termino)
            | Q(usuario__first_name__icontains=termino)
            | Q(usuario__last_name__icontains=termino)
            | Q(area__nombre__icontains=termino)
            | Q(trabajador__area__nombre__icontains=termino)
            | Q(rol__nombre__icontains=termino)
            | Q(roles_adicionales__nombre__icontains=termino)
        ).distinct()

    trabajadores_sin_usuario = Trabajador.objects.select_related(
        'empresa', 'area', 'puesto'
    ).filter(usuario__isnull=True, perfil_sistema__isnull=True).order_by(
        'apellido_paterno', 'apellido_materno', 'nombre'
    )
    usuarios_sin_perfil = User.objects.filter(perfil_sistema__isnull=True).order_by(
        'username'
    )
    return render(request, 'sistema/roles/asignacion_index.html', {
        'perfiles': perfiles,
        'trabajadores_sin_usuario': trabajadores_sin_usuario,
        'usuarios_sin_perfil': usuarios_sin_perfil,
        'termino': termino,
    })


@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def asignar_roles_detail(request, pk):
    perfil = get_object_or_404(
        PerfilUsuarioSistema.objects.select_related(
            'usuario', 'rol', 'trabajador', 'empresa', 'area',
            'usuario__personal_externo', 'usuario__persona_operativa',
        ).prefetch_related('roles_adicionales'),
        pk=pk,
    )
    form = AsignacionRolesAdicionalesForm(perfil=perfil)
    return render(request, 'sistema/roles/asignacion_form.html', {
        'perfil': perfil,
        'usuario_obj': perfil.usuario,
        'form': form,
        'accesos_efectivos': obtener_accesos_efectivos_usuario(perfil.usuario),
        'roles_efectivos': roles_efectivos_perfil(perfil),
    })


@login_required
@permiso_modulo_required('SISTEMA', 'autorizar')
@require_POST
@auditar_errores_administrativos('ASIGNAR_ROLES_ADICIONALES')
def asignar_roles_update(request, pk):
    exigir_superusuario(request.user)
    with transaction.atomic():
        perfil = get_object_or_404(
            PerfilUsuarioSistema.objects.select_for_update().select_related(
                'usuario', 'rol'
            ).prefetch_related('roles_adicionales'),
            pk=pk,
        )
        exigir_gestion_cuenta(request.user, perfil.usuario)
        form = AsignacionRolesAdicionalesForm(request.POST, perfil=perfil)
        if not perfil.usuario.is_active or not perfil.activo:
            form.add_error(
                None,
                'No se pueden modificar roles de una cuenta o perfil inactivo.',
            )
        if form.is_valid():
            anteriores = {
                rol.pk: rol for rol in perfil.roles_adicionales.all()
            }
            nuevos = {rol.pk: rol for rol in form.cleaned_data['roles_adicionales']}
            perfil.roles_adicionales.set(nuevos.values())
            antes_claves = sorted(rol.clave for rol in anteriores.values())
            despues_claves = sorted(rol.clave for rol in nuevos.values())
            base = dict(
                modulo='SISTEMA', resultado=EventoOperativo.Resultado.EXITOSO,
                entidad_tipo='auth.User', entidad_id=perfil.usuario_id,
                entidad_etiqueta=perfil.usuario.username, actor=request.user,
                antes={'roles': antes_claves}, despues={'roles': despues_claves},
                origen='WEB',
            )
            for rol_id in sorted(set(nuevos) - set(anteriores)):
                rol = nuevos[rol_id]
                registrar_evento_operativo(
                    **base, accion='ROL_ADICIONAL_ASIGNADO',
                    descripcion='Se asignó un rol institucional adicional.',
                    referencias={'usuario_id': perfil.usuario_id, 'rol_id': rol.pk},
                    metadatos={'operacion': 'ASIGNAR'},
                )
            for rol_id in sorted(set(anteriores) - set(nuevos)):
                rol = anteriores[rol_id]
                registrar_evento_operativo(
                    **base, accion='ROL_ADICIONAL_RETIRADO',
                    descripcion='Se retiró un rol institucional adicional.',
                    referencias={'usuario_id': perfil.usuario_id, 'rol_id': rol.pk},
                    metadatos={'operacion': 'RETIRAR'},
                )
            return redirect(f'/sistema/asignar-roles/{perfil.pk}/?embed=1')

    return render(request, 'sistema/roles/asignacion_form.html', {
        'perfil': perfil,
        'usuario_obj': perfil.usuario,
        'form': form,
        'accesos_efectivos': obtener_accesos_efectivos_usuario(perfil.usuario),
        'roles_efectivos': roles_efectivos_perfil(perfil),
    }, status=400)


@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def rol_detail(request, pk):
    rol = get_object_or_404(
        RolSistema.objects.prefetch_related(
            'permisos_modulo',
            'permisos_modulo__modulo'
        ),
        pk=pk
    )

    permisos = PermisoRolModulo.objects.select_related(
        'modulo'
    ).filter(
        rol=rol
    ).order_by('modulo__orden', 'modulo__nombre')

    return render(request, 'sistema/roles/detail.html', {
        'rol': rol,
        'permisos': permisos,
    })


@login_required
@permiso_modulo_required('SISTEMA', 'autorizar')
@auditar_errores_administrativos('MODIFICAR_PERMISOS_ROL')
def rol_permisos_update(request, pk):
    exigir_superusuario(request.user)
    rol = get_object_or_404(RolSistema, pk=pk)

    permisos = PermisoRolModulo.objects.select_related(
        'modulo'
    ).filter(
        rol=rol
    ).order_by('modulo__orden', 'modulo__nombre')

    if request.method == 'POST':
        with transaction.atomic():
            rol = RolSistema.objects.select_for_update().get(pk=pk)
            permisos = list(PermisoRolModulo.objects.select_for_update().select_related(
                'modulo'
            ).filter(rol=rol).order_by('modulo__orden', 'modulo__nombre'))
            antes = snapshot_permisos(permisos)
            solicita_cambio_logs = False

            for permiso in permisos:
                prefix = f'permiso_{permiso.id}'
                nuevo_logs = (
                    permiso.modulo.clave == 'SISTEMA'
                    and request.POST.get(f'{prefix}_ver_logs_operativos') == 'on'
                )
                solicita_cambio_logs |= permiso.puede_ver_logs_operativos != nuevo_logs
            if solicita_cambio_logs and not usuario_puede_ver_logs_operativos(request.user):
                from django.core.exceptions import PermissionDenied
                raise PermissionDenied(
                    'No puede conceder o revocar acceso a logs operativos.'
                )

            for permiso in permisos:
                prefix = f'permiso_{permiso.id}'

                permiso.puede_ver = request.POST.get(f'{prefix}_ver') == 'on'
                permiso.puede_crear = request.POST.get(f'{prefix}_crear') == 'on'
                permiso.puede_editar = request.POST.get(f'{prefix}_editar') == 'on'
                permiso.puede_eliminar = request.POST.get(f'{prefix}_eliminar') == 'on'
                permiso.puede_autorizar = request.POST.get(f'{prefix}_autorizar') == 'on'
                permiso.puede_enviar = request.POST.get(f'{prefix}_enviar') == 'on'
                permiso.puede_registrar_pago = permiso.modulo.clave == 'DIRECCION' and request.POST.get(f'{prefix}_registrar_pago') == 'on'
                permiso.puede_administrar_folios = permiso.modulo.clave == 'VENTAS' and request.POST.get(f'{prefix}_administrar_folios') == 'on'
                permiso.puede_administrar_emisores = permiso.modulo.clave == 'FINANZAS' and request.POST.get(f'{prefix}_administrar_emisores') == 'on'
                permiso.puede_administrar_configuracion_fiscal = permiso.modulo.clave == 'FINANZAS' and request.POST.get(f'{prefix}_administrar_configuracion_fiscal') == 'on'
                for campo in FACULTADES_PREFACTURACION:
                    setattr(
                        permiso, campo,
                        permiso.modulo.clave == 'FINANZAS'
                        and request.POST.get(
                            f'{prefix}_{campo.removeprefix("puede_")}'
                        ) == 'on',
                    )
                permiso.puede_registrar_entrada_manual = (
                    permiso.modulo.clave == 'ALMACEN'
                    and request.POST.get(f'{prefix}_registrar_entrada_manual') == 'on'
                )
                permiso.puede_ver_logs_operativos = (
                    permiso.modulo.clave == 'SISTEMA'
                    and request.POST.get(f'{prefix}_ver_logs_operativos') == 'on'
                )
                for campo in FACULTADES_ALMACEN:
                    setattr(
                        permiso, campo,
                        permiso.modulo.clave == 'ALMACEN'
                        and request.POST.get(f'{prefix}_{campo[7:]}') == 'on',
                    )

                permiso.puede_ver = permiso.puede_ver or any(
                    getattr(permiso, campo) for campo in FACULTADES_ALMACEN
                ) or permiso.puede_administrar_folios or permiso.puede_administrar_emisores or permiso.puede_administrar_configuracion_fiscal or any(
                    getattr(permiso, campo) for campo in FACULTADES_PREFACTURACION
                )

                permiso.save()

            despues = snapshot_permisos(permisos)
            cambios = modulos_con_cambio(antes, despues)
            if cambios:
                registrar_evento_operativo(
                    modulo='SISTEMA', accion='PERMISOS_ROL_MODIFICADOS',
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion=f'Se modificaron permisos del rol {rol.nombre}.',
                    entidad_tipo='sistema.RolSistema', entidad_id=rol.pk,
                    entidad_etiqueta=rol.nombre, actor=request.user,
                    antes={'permisos': antes}, despues={'permisos': despues},
                    referencias={'rol_id': rol.pk},
                    metadatos={'modulos_modificados': cambios}, origen='WEB',
                )

        return redirect(f'/sistema/roles/{rol.id}/?embed=1')

    return render(request, 'sistema/roles/permisos_form.html', {
        'rol': rol,
        'permisos': permisos,
    })
    
@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def usuarios_index(request):
    usuarios = User.objects.select_related(
        'perfil_sistema',
        'perfil_sistema__rol',
        'perfil_sistema__trabajador',
    ).prefetch_related('perfil_sistema__roles_adicionales').order_by('username')

    return render(request, 'sistema/usuarios/index.html', {
        'usuarios': usuarios,
    })


@login_required
@permiso_modulo_required('SISTEMA', 'crear')
@auditar_errores_administrativos('CREAR_USUARIO')
def usuario_create(request):
    if request.method == 'POST':
        form = UsuarioSistemaCreateForm(request.POST)

        if form.is_valid():
            with transaction.atomic():
                exigir_alta_o_edicion(request.user, form.cleaned_data)
                usuario = form.save()
                estado = snapshot_usuario(usuario)
                registrar_evento_operativo(
                    modulo='SISTEMA', accion='USUARIO_CREADO',
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion=f'Se creó la cuenta {usuario.username}.',
                    entidad_tipo='auth.User', entidad_id=usuario.pk,
                    entidad_etiqueta=usuario.username, actor=request.user,
                    despues={'estado': estado},
                    referencias={
                        'usuario_id': usuario.pk,
                        'rol_id': estado['rol_id'],
                    }, origen='WEB',
                )
            return redirect(f'/sistema/usuarios/{usuario.id}/?embed=1')
    else:
        form = UsuarioSistemaCreateForm()

    return render(request, 'sistema/usuarios/form.html', {
        'form': form,
        'titulo': 'Nuevo usuario',
        'modo': 'crear',
    })


@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def usuario_detail(request, pk):
    usuario = get_object_or_404(
        User.objects.select_related(
            'perfil_sistema',
            'perfil_sistema__rol',
            'perfil_sistema__trabajador',
        ).prefetch_related('perfil_sistema__roles_adicionales'),
        pk=pk
    )

    perfil = getattr(usuario, 'perfil_sistema', None)

    permisos_individuales = []

    if perfil:
        permisos_individuales = PermisoUsuarioModulo.objects.select_related(
            'modulo'
        ).filter(
            perfil=perfil
        ).order_by('modulo__orden', 'modulo__nombre')

    accesos_efectivos = obtener_accesos_efectivos_usuario(usuario)

    return render(request, 'sistema/usuarios/detail.html', {
        'usuario_obj': usuario,
        'perfil': perfil,
        'permisos_individuales': permisos_individuales,
        'accesos_efectivos': accesos_efectivos,
    })

@login_required
@permiso_modulo_required('SISTEMA', 'editar')
@auditar_errores_administrativos('EDITAR_USUARIO')
def usuario_update(request, pk):
    usuario = get_object_or_404(User.objects.select_related(
        'perfil_sistema', 'perfil_sistema__rol', 'perfil_sistema__trabajador'
    ), pk=pk)

    exigir_gestion_cuenta(request.user, usuario)
    if request.method == 'POST':
        with transaction.atomic():
            usuario = User.objects.select_for_update().select_related(
                'perfil_sistema', 'perfil_sistema__rol', 'perfil_sistema__trabajador'
            ).get(pk=pk)
            exigir_gestion_cuenta(request.user, usuario)
            antes = snapshot_usuario(usuario)
            form = UsuarioSistemaUpdateForm(request.POST, instance=usuario)

            if form.is_valid() and form.has_changed():
                exigir_alta_o_edicion(request.user, form.cleaned_data, usuario)
                campos = sorted(set(form.changed_data) - {
                    'rol', 'is_active', 'perfil_activo', 'tipo_persona',
                    'empresa', 'area', 'trabajador', 'personal_externo',
                    'debe_cambiar_password',
                })
                usuario = form.save()
                usuario = User.objects.select_related(
                    'perfil_sistema', 'perfil_sistema__rol', 'perfil_sistema__trabajador'
                ).get(pk=usuario.pk)
                despues = snapshot_usuario(usuario)
                base = dict(
                    modulo='SISTEMA', resultado=EventoOperativo.Resultado.EXITOSO,
                    entidad_tipo='auth.User', entidad_id=usuario.pk,
                    entidad_etiqueta=usuario.username, actor=request.user,
                    referencias={
                        'usuario_id': usuario.pk,
                        'rol_id': despues['rol_id'],
                    }, origen='WEB',
                )
                if antes['rol_id'] != despues['rol_id']:
                    accion = 'ROL_CAMBIADO' if antes['rol_id'] else 'ROL_ASIGNADO'
                    registrar_evento_operativo(
                        **base, accion=accion,
                        descripcion=f'Se cambió el rol de {usuario.username}.',
                        antes={'estado': antes}, despues={'estado': despues},
                        metadatos={'campos_modificados': ['rol']},
                    )
                if antes['activo'] != despues['activo']:
                    accion = 'USUARIO_ACTIVADO' if despues['activo'] else 'USUARIO_DESACTIVADO'
                    registrar_evento_operativo(
                        **base, accion=accion,
                        descripcion=f'Se {"activó" if despues["activo"] else "desactivó"} la cuenta {usuario.username}.',
                        antes={'estado': antes}, despues={'estado': despues},
                        metadatos={'campos_modificados': ['is_active']},
                    )
                cambios_perfil = (
                    ('perfil_activo', 'perfil_activo'),
                    ('trabajador_id', 'trabajador'),
                    ('personal_externo_id', 'personal_externo'),
                    ('empresa_id', 'empresa'),
                    ('area_id', 'area'),
                    ('cambio_credencial_pendiente', 'cambio_credencial_pendiente'),
                )
                if campos or any(antes[clave] != despues[clave] for clave, _ in cambios_perfil):
                    campos += [campo for campo, cambio in (
                        (etiqueta, antes[clave] != despues[clave])
                        for clave, etiqueta in cambios_perfil
                    ) if cambio]
                    registrar_evento_operativo(
                        **base, accion='USUARIO_EDITADO',
                        descripcion=f'Se editó la cuenta {usuario.username}.',
                        antes={'estado': antes}, despues={'estado': despues},
                        metadatos={'campos_modificados': sorted(set(campos))},
                    )
                return redirect(f'/sistema/usuarios/{usuario.id}/?embed=1')
            if form.is_valid():
                return redirect(f'/sistema/usuarios/{usuario.id}/?embed=1')
    else:
        form = UsuarioSistemaUpdateForm(instance=usuario)

    return render(request, 'sistema/usuarios/form.html', {
        'form': form,
        'usuario_obj': usuario,
        'titulo': 'Editar usuario',
        'modo': 'editar',
    })


@login_required
@permiso_modulo_required('SISTEMA', 'autorizar')
@auditar_errores_administrativos('RESTABLECER_PASSWORD')
def usuario_password_update(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    exigir_gestion_cuenta(request.user, usuario)

    if request.method == 'POST':
        form = UsuarioSistemaPasswordForm(request.POST, usuario=usuario)

        if form.is_valid():
            with transaction.atomic():
                usuario = User.objects.select_for_update().get(pk=pk)
                exigir_gestion_cuenta(request.user, usuario)
                form = UsuarioSistemaPasswordForm(request.POST, usuario=usuario)
                if not form.is_valid():
                    return render(request, 'sistema/usuarios/password.html', {
                        'form': form, 'usuario_obj': usuario, 'titulo': 'Cambiar contraseña',
                    }, status=400)
                usuario.set_password(form.cleaned_data['password1'])
                usuario.save(update_fields=['password'])
                perfil, _ = PerfilUsuarioSistema.objects.get_or_create(usuario=usuario)
                perfil.debe_cambiar_password = True
                perfil.save(update_fields=['debe_cambiar_password', 'actualizado_en'])
                registrar_evento_operativo(
                    modulo='SISTEMA', accion='PASSWORD_RESTABLECIDA_ADMIN',
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion=f'Se restableció la contraseña de {usuario.username}.',
                    entidad_tipo='auth.User', entidad_id=usuario.pk,
                    entidad_etiqueta=usuario.username, actor=request.user,
                    referencias={'usuario_id': usuario.pk}, origen='WEB',
                )

            return redirect(f'/sistema/usuarios/{usuario.id}/?embed=1')
    else:
        form = UsuarioSistemaPasswordForm(usuario=usuario)

    return render(request, 'sistema/usuarios/password.html', {
        'form': form,
        'usuario_obj': usuario,
        'titulo': 'Cambiar contraseña',
    })


@login_required
@permiso_modulo_required('SISTEMA', 'autorizar')
@auditar_errores_administrativos('CAMBIAR_ESTADO_USUARIO')
def usuario_toggle_activo(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    exigir_gestion_cuenta(request.user, usuario)

    if request.method == 'POST':
        if usuario != request.user:
            with transaction.atomic():
                usuario = User.objects.select_for_update().select_related(
                    'perfil_sistema', 'perfil_sistema__rol', 'perfil_sistema__trabajador'
                ).get(pk=pk)
                exigir_gestion_cuenta(request.user, usuario)
                antes = snapshot_usuario(usuario)
                usuario.is_active = not usuario.is_active
                usuario.save(update_fields=['is_active'])

                perfil = getattr(usuario, 'perfil_sistema', None)
                if perfil:
                    perfil.activo = usuario.is_active
                    perfil.save(update_fields=['activo', 'actualizado_en'])
                despues = snapshot_usuario(usuario)
                accion = 'USUARIO_ACTIVADO' if usuario.is_active else 'USUARIO_DESACTIVADO'
                registrar_evento_operativo(
                    modulo='SISTEMA', accion=accion,
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion=f'Se {"activó" if usuario.is_active else "desactivó"} la cuenta {usuario.username}.',
                    entidad_tipo='auth.User', entidad_id=usuario.pk,
                    entidad_etiqueta=usuario.username, actor=request.user,
                    antes={'estado': antes}, despues={'estado': despues},
                    referencias={
                        'usuario_id': usuario.pk,
                        'rol_id': despues['rol_id'],
                    }, metadatos={'campos_modificados': ['is_active']}, origen='WEB',
                )

    return redirect('/sistema/usuarios/?embed=1')

@login_required
@permiso_modulo_required('SISTEMA', 'autorizar')
@auditar_errores_administrativos('MODIFICAR_PERMISOS_USUARIO')
def usuario_permisos_update(request, pk):
    exigir_superusuario(request.user)
    usuario = get_object_or_404(User, pk=pk)
    exigir_gestion_cuenta(request.user, usuario)

    perfil, creado = PerfilUsuarioSistema.objects.get_or_create(
        usuario=usuario,
        defaults={
            'activo': True,
        }
    )

    modulos = ModuloSistema.objects.filter(
        activo=True
    ).order_by('orden', 'nombre')

    permisos_individuales = []

    for modulo in modulos:
        permiso, creado_permiso = PermisoUsuarioModulo.objects.get_or_create(
            perfil=perfil,
            modulo=modulo
        )
        permisos_individuales.append(permiso)

    if request.method == 'POST':
        with transaction.atomic():
            perfil = PerfilUsuarioSistema.objects.select_for_update().get(pk=perfil.pk)
            permisos_individuales = list(PermisoUsuarioModulo.objects.select_for_update().select_related(
                'modulo'
            ).filter(perfil=perfil).order_by('modulo__orden', 'modulo__nombre'))
            antes = snapshot_permisos(permisos_individuales)
            solicita_cambio_logs = any(
                permiso.modulo.clave == 'SISTEMA'
                and permiso.puede_ver_logs_operativos != (
                    request.POST.get(f'permiso_{permiso.id}_ver_logs_operativos') == 'on'
                ) for permiso in permisos_individuales
            )
            if solicita_cambio_logs and not usuario_puede_ver_logs_operativos(request.user):
                from django.core.exceptions import PermissionDenied
                raise PermissionDenied(
                    'No puede conceder o revocar acceso a logs operativos.'
                )

            for permiso in permisos_individuales:
                prefix = f'permiso_{permiso.id}'

                permiso.puede_crear = request.POST.get(f'{prefix}_crear') == 'on'
                permiso.puede_editar = request.POST.get(f'{prefix}_editar') == 'on'
                permiso.puede_eliminar = request.POST.get(f'{prefix}_eliminar') == 'on'
                permiso.puede_autorizar = request.POST.get(f'{prefix}_autorizar') == 'on'
                permiso.puede_enviar = request.POST.get(f'{prefix}_enviar') == 'on'
                permiso.puede_registrar_pago = permiso.modulo.clave == 'DIRECCION' and request.POST.get(f'{prefix}_registrar_pago') == 'on'
                permiso.puede_administrar_folios = permiso.modulo.clave == 'VENTAS' and request.POST.get(f'{prefix}_administrar_folios') == 'on'
                permiso.puede_administrar_emisores = permiso.modulo.clave == 'FINANZAS' and request.POST.get(f'{prefix}_administrar_emisores') == 'on'
                permiso.puede_administrar_configuracion_fiscal = permiso.modulo.clave == 'FINANZAS' and request.POST.get(f'{prefix}_administrar_configuracion_fiscal') == 'on'
                for campo in FACULTADES_PREFACTURACION:
                    setattr(
                        permiso, campo,
                        permiso.modulo.clave == 'FINANZAS'
                        and request.POST.get(
                            f'{prefix}_{campo.removeprefix("puede_")}'
                        ) == 'on',
                    )
                permiso.puede_registrar_entrada_manual = (
                    permiso.modulo.clave == 'ALMACEN'
                    and request.POST.get(f'{prefix}_registrar_entrada_manual') == 'on'
                )
                permiso.puede_ver_logs_operativos = (
                    permiso.modulo.clave == 'SISTEMA'
                    and request.POST.get(f'{prefix}_ver_logs_operativos') == 'on'
                )
                for campo in FACULTADES_ALMACEN:
                    setattr(
                        permiso, campo,
                        permiso.modulo.clave == 'ALMACEN'
                        and request.POST.get(f'{prefix}_{campo[7:]}') == 'on',
                    )

                permiso.puede_ver = (
                    request.POST.get(f'{prefix}_ver') == 'on'
                    or permiso.puede_crear
                    or permiso.puede_editar
                    or permiso.puede_eliminar
                    or permiso.puede_autorizar
                    or permiso.puede_enviar
                    or permiso.puede_registrar_entrada_manual
                    or permiso.puede_ver_logs_operativos
                    or permiso.puede_registrar_pago
                    or permiso.puede_administrar_folios
                    or permiso.puede_administrar_emisores
                    or permiso.puede_administrar_configuracion_fiscal
                    or any(
                        getattr(permiso, campo)
                        for campo in FACULTADES_PREFACTURACION
                    )
                    or any(getattr(permiso, campo) for campo in FACULTADES_ALMACEN)
                )

                permiso.save()

            despues = snapshot_permisos(permisos_individuales)
            cambios = modulos_con_cambio(antes, despues)
            if cambios:
                accion = clasificar_cambio_permisos(antes, despues)
                registrar_evento_operativo(
                    modulo='SISTEMA', accion=accion,
                    resultado=EventoOperativo.Resultado.EXITOSO,
                    descripcion=f'Se modificaron permisos adicionales de {usuario.username}.',
                    entidad_tipo='auth.User', entidad_id=usuario.pk,
                    entidad_etiqueta=usuario.username, actor=request.user,
                    antes={'permisos': antes}, despues={'permisos': despues},
                    referencias={
                        'usuario_id': usuario.pk,
                        'rol_id': perfil.rol_id,
                    }, metadatos={'modulos_modificados': cambios}, origen='WEB',
                )

        return redirect(f'/sistema/usuarios/{usuario.id}/?embed=1')

    permisos = []

    for permiso in permisos_individuales:
        resumen_roles = resumen_permisos_roles(perfil, permiso.modulo)

        item = {
            'permiso': permiso,
            'permiso_rol': bool(resumen_roles['roles']),
            'roles_origen': resumen_roles['roles'],
            'rol_puede_ver': resumen_roles['puede_ver'],
            'rol_puede_crear': resumen_roles['puede_crear'],
            'rol_puede_editar': resumen_roles['puede_editar'],
            'rol_puede_eliminar': resumen_roles['puede_eliminar'],
            'rol_puede_autorizar': resumen_roles['puede_autorizar'],
            'rol_puede_enviar': resumen_roles['puede_enviar'],
            'rol_puede_registrar_entrada_manual': resumen_roles['puede_registrar_entrada_manual'],
            'rol_puede_registrar_pago': resumen_roles['puede_registrar_pago'],
            'rol_puede_ver_logs_operativos': resumen_roles['puede_ver_logs_operativos'],
            'rol_puede_administrar_folios': resumen_roles['puede_administrar_folios'],
            'rol_puede_administrar_emisores': resumen_roles['puede_administrar_emisores'],
            'rol_puede_administrar_configuracion_fiscal': resumen_roles['puede_administrar_configuracion_fiscal'],
        }
        for campo in FACULTADES_PREFACTURACION:
            item[f'rol_{campo}'] = resumen_roles[campo]
        for campo in FACULTADES_ALMACEN:
            item[f'rol_{campo}'] = resumen_roles[campo]
        permisos.append(item)

    return render(request, 'sistema/usuarios/permisos_form.html', {
        'usuario_obj': usuario,
        'perfil': perfil,
        'permisos': permisos,
    })
    
def normalizar_texto_notificaciones(texto):
    texto = str(texto or '').upper().strip()

    reemplazos = {
        'Á': 'A',
        'É': 'E',
        'Í': 'I',
        'Ó': 'O',
        'Ú': 'U',
        'Ñ': 'N',
    }

    for original, reemplazo in reemplazos.items():
        texto = texto.replace(original, reemplazo)

    return texto

def obtener_texto_modulo_notificacion(modulo):
    if not modulo:
        return ''

    partes = []

    for campo in ['codigo', 'clave', 'nombre', 'slug']:
        if hasattr(modulo, campo):
            valor = getattr(modulo, campo)

            if valor:
                partes.append(str(valor))

    partes.append(str(modulo))

    return normalizar_texto_notificaciones(' '.join(partes))

def convertir_modulo_sistema_a_destino(modulo):
    texto = obtener_texto_modulo_notificacion(modulo)

    if 'DIRECCION' in texto:
        return NotificacionSistema.ModuloDestino.DIRECCION

    if 'RRHH' in texto or 'RECURSOS HUMANOS' in texto:
        return NotificacionSistema.ModuloDestino.RRHH

    if 'VENTAS' in texto:
        return NotificacionSistema.ModuloDestino.VENTAS

    if 'ALMACEN' in texto:
        return NotificacionSistema.ModuloDestino.ALMACEN

    if 'COMPRAS' in texto:
        return NotificacionSistema.ModuloDestino.COMPRAS

    if 'PROYECTOS' in texto:
        return NotificacionSistema.ModuloDestino.PROYECTOS

    if 'FINANZAS' in texto:
        return NotificacionSistema.ModuloDestino.FINANZAS

    return None

def obtener_modulos_destino_usuario(usuario):
    destinos = set()

    if not usuario or not usuario.is_authenticated:
        return destinos

    if usuario.is_superuser:
        return {
            NotificacionSistema.ModuloDestino.DIRECCION,
            NotificacionSistema.ModuloDestino.RRHH,
            NotificacionSistema.ModuloDestino.VENTAS,
            NotificacionSistema.ModuloDestino.ALMACEN,
            NotificacionSistema.ModuloDestino.COMPRAS,
            NotificacionSistema.ModuloDestino.PROYECTOS,
            NotificacionSistema.ModuloDestino.FINANZAS,
            NotificacionSistema.ModuloDestino.GENERAL,
        }

    perfil = getattr(usuario, 'perfil_sistema', None)

    if not perfil or not perfil.activo:
        return destinos

    # Considerar también roles adicionales efectivos y módulos activos.
    permisos_rol = permisos_roles_efectivos(perfil).filter(
        Q(puede_ver=True) |
        Q(puede_crear=True) |
        Q(puede_editar=True) |
        Q(puede_eliminar=True) |
        Q(puede_autorizar=True) |
        Q(puede_enviar=True) |
        Q(puede_registrar_entrada_manual=True)
    )

    permisos_usuario = PermisoUsuarioModulo.objects.select_related(
        'modulo'
    ).filter(
        perfil=perfil,
        modulo__activo=True,
    ).filter(
        Q(puede_ver=True) |
        Q(puede_crear=True) |
        Q(puede_editar=True) |
        Q(puede_eliminar=True) |
        Q(puede_autorizar=True) |
        Q(puede_enviar=True) |
        Q(puede_registrar_entrada_manual=True)
    )

    for permiso in list(permisos_rol) + list(permisos_usuario):
        destino = convertir_modulo_sistema_a_destino(permiso.modulo)

        if destino:
            destinos.add(destino)

    destinos.add(NotificacionSistema.ModuloDestino.GENERAL)

    return destinos

# Las notificaciones de revisión requieren la misma facultad que las
# pantallas de aprobación; pertenecer al área no es suficiente.
EVENTOS_REVISION_COTIZACION = (
    ("COTIZACION_REVISION_VENTAS", NotificacionSistema.ModuloDestino.VENTAS),
    ("COTIZACION_REVISION_PROYECTOS", NotificacionSistema.ModuloDestino.PROYECTOS),
    ("COTIZACION_REVISION_DIRECCION", NotificacionSistema.ModuloDestino.DIRECCION),
)

# Avisos operativos compartidos: ver el módulo no convierte al usuario en
# responsable de ejecutar la tarea. La URL y la visibilidad exigen la misma
# facultad que protege la operación de backend.
EVENTOS_OPERATIVOS_POR_FACULTAD = (
    ("REQUISICION_ENVIADA_ALMACEN", "ALMACEN", "preparar_material"),
    ("DECISION_PROYECTOS_CONFIRMADA", "ALMACEN", "preparar_material"),
    ("SERVICIO_ACTIVADO_POR_PAGO", "PROYECTOS", "crear"),
)


def usuario_jefatura_ventas_con_facultad(usuario, accion):
    """Un aviso exclusivo de Jefatura requiere rol efectivo y facultad operativa.

    Tener acceso al módulo, o incluso un permiso individual, no convierte a un
    cotizador operativo/auxiliar en destinatario de una tarea de Jefatura.
    """
    if not usuario_tiene_permiso(usuario, "VENTAS", accion):
        return False
    perfil = getattr(usuario, "perfil_sistema", None)
    return any(
        rol.area == RolSistema.AreaSistema.VENTAS
        and rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
        for rol in roles_efectivos_perfil(perfil)
    )


def usuario_destinatario_revision_cotizacion(usuario, modulo):
    if modulo == NotificacionSistema.ModuloDestino.VENTAS:
        return usuario_jefatura_ventas_con_facultad(usuario, "autorizar")
    return usuario_tiene_permiso(usuario, modulo, "autorizar")


def obtener_notificaciones_visibles_usuario(usuario):
    base = NotificacionSistema.objects.filter(activo=True, leida=False)

    if not usuario or not usuario.is_authenticated or not usuario.is_active:
        return base.none()
    if usuario.is_superuser:
        # Conserva supervisión de avisos compartidos, pero una notificación
        # personal solo puede ser leída por su destinatario.
        visibles = base.filter(
            Q(usuario_destino=usuario) | Q(usuario_destino__isnull=True)
        )
    else:
        modulos_destino = obtener_modulos_destino_usuario(usuario)
        visibles = base.filter(
            Q(usuario_destino=usuario) |
            Q(usuario_destino__isnull=True, modulo_destino__in=modulos_destino)
        )

    # Las lecturas compartidas son independientes. El campo histórico `leida`
    # sigue ocultando avisos antiguos que ya habían sido cerrados globalmente.
    visibles = visibles.exclude(lecturas__usuario=usuario)
    # LIC-BUG-NOTIF-REVISION-01
    from apps.licitaciones.services.revision import filtrar_avisos_revision_final
    visibles = filtrar_avisos_revision_final(visibles, usuario)
    # LIC-BUG-NOTIF-PARTICIPACION-01
    from apps.licitaciones.services.autorizaciones import filtrar_avisos_participacion
    visibles = filtrar_avisos_participacion(visibles, usuario)
    # LIC-BUG-NOTIF-PARTICIPACION-02
    from apps.licitaciones.services.autorizaciones import filtrar_avisos_resolucion_participacion
    visibles = filtrar_avisos_resolucion_participacion(visibles, usuario)
    # LIC-UX-LIC-33: no mostrar avisos privados de garantías si se revoca el acceso.
    if not usuario_tiene_permiso(usuario, 'LICITACIONES', 'ver'):
        visibles = visibles.exclude(referencia_modelo__startswith='LIC_GAR_')

    # La visibilidad administrativa no convierte al superusuario en receptor
    # operativo. Los filtros siguientes determinan destinatarios ordinarios y
    # requieren perfiles/roles institucionales, por lo que no deben recortar
    # la consulta de auditoría.
    if usuario.is_superuser:
        return visibles

    # Aplicar también a avisos ya existentes, sin alterar ni borrar registros.
    # Incluye el caso donde un destinatario explícito carece de autorización.
    for evento, modulo in EVENTOS_REVISION_COTIZACION:
        if not usuario_destinatario_revision_cotizacion(usuario, modulo):
            visibles = visibles.exclude(
                referencia_modelo=clave_evento_flujo(evento),
                modulo_destino=modulo,
            )

    # Una autorización final de Dirección genera un aviso para enviar al
    # cliente (COTIZACION_APROBADA). Esa tarea es de Jefatura de Ventas y
    # requiere VENTAS/enviar, no solo VENTAS/ver. Filtra también avisos previos
    # y destinatarios individuales incorrectos sin alterar registros.
    if not usuario_jefatura_ventas_con_facultad(usuario, "enviar"):
        visibles = visibles.exclude(
            referencia_modelo=clave_evento_flujo("COTIZACION_APROBADA"),
            modulo_destino=NotificacionSistema.ModuloDestino.VENTAS,
        )

    for evento, modulo, accion in EVENTOS_OPERATIVOS_POR_FACULTAD:
        if not usuario_tiene_permiso(usuario, modulo, accion):
            visibles = visibles.exclude(
                referencia_modelo=clave_evento_flujo(evento),
                modulo_destino=modulo,
            )

    # Los avisos individuales de adquisiciones requieren facultad vigente.
    from apps.licitaciones.services.permisos import exigir_direccion
    from django.core.exceptions import PermissionDenied
    try:
        exigir_direccion(usuario)
    except PermissionDenied:
        visibles = visibles.exclude(modulo_destino='DIRECCION', referencia_modelo__startswith='LIC_ADQ_AUT_')

    # La solicitud económica es una tarea para quienes pueden autorizar, no
    # para cualquier cuenta con consulta general de Dirección.
    if not usuario_tiene_permiso(usuario, "DIRECCION", "autorizar"):
        visibles = visibles.exclude(
            referencia_modelo="compras.SolicitudAutorizacionCompra",
            modulo_destino=NotificacionSistema.ModuloDestino.DIRECCION,
            usuario_destino__isnull=True,
        )
    return visibles

@login_required
def notificaciones_sistema(request):
    # LIC-UX-LIC-33: sincronización bajo demanda de la campana existente.
    from apps.licitaciones.services.avisos_garantias import sincronizar
    from django.db import DatabaseError
    try:
        sincronizar(request.user)
    except DatabaseError:
        import logging
        logging.getLogger(__name__).exception('No fue posible actualizar avisos de garantías')
    notificaciones_queryset = obtener_notificaciones_visibles_usuario(
        request.user
    ).order_by(
        '-creado_en',
        '-id'
    ).distinct()

    total_pendientes = notificaciones_queryset.count()

    notificaciones = []

    for notificacion in notificaciones_queryset[:8]:
        notificaciones.append({
            'id': notificacion.id,
            'clave_visualizacion': (
                f'{notificacion.id}:'
                f'{timezone.localtime(notificacion.actualizado_en).isoformat()}'
            ),
            'titulo': notificacion.titulo,
            'mensaje': notificacion.mensaje,
            'tipo': notificacion.tipo,
            'modulo_origen': notificacion.modulo_origen or '',
            'modulo_destino': notificacion.modulo_destino,
            'fecha': timezone.localtime(notificacion.creado_en).strftime('%d/%m/%Y %H:%M'),
            'url_destino': safe_navigation_url(notificacion.url_destino),
            'tab_id': notificacion.tab_id or '',
            'tab_title': notificacion.tab_title or '',
            'tab_icon': notificacion.tab_icon or '',
            'solo_auditoria': bool(
                request.user.is_superuser
                and notificacion.usuario_destino_id != request.user.pk
            ),
        })

    return JsonResponse({
        'total_pendientes': total_pendientes,
        'hay_pendientes': total_pendientes > 0,
        'notificaciones': notificaciones,
    })
    
@login_required
@require_POST
def notificacion_marcar_vista(request, pk):
    notificacion = get_object_or_404(
        obtener_notificaciones_visibles_usuario(request.user),
        pk=pk,
    )

    # En avisos compartidos, incluso la lectura administrativa se registra
    # únicamente para el usuario actual. No consume ni cierra la tarea de los
    # destinatarios operativos.
    notificacion.marcar_como_leida_por(request.user)

    return JsonResponse({
        'ok': True,
        'mensaje': 'Notificación marcada como vista.'
    })


def _valor_evento_legible(valor):
    if valor is None:
        return '—'
    if isinstance(valor, bool):
        return 'Sí' if valor else 'No'
    if isinstance(valor, dict):
        if not valor:
            return 'Sin datos'
        return ' · '.join(
            f'{clave.replace("_", " ").title()}: {_valor_evento_legible(item)}'
            for clave, item in valor.items()
        )
    if isinstance(valor, list):
        return ', '.join(_valor_evento_legible(item) for item in valor) or 'Sin datos'
    return str(valor)


def _filas_evento(datos):
    return [
        {
            'campo': str(clave).replace('_', ' ').title(),
            'valor': _valor_evento_legible(valor),
        }
        for clave, valor in (datos or {}).items()
    ]


@login_required
@acceso_logs_operativos_required
def logs_operativos_index(request):
    eventos = EventoOperativo.objects.select_related('actor_usuario').all()
    filtros = {
        'fecha_desde': request.GET.get('fecha_desde', '').strip(),
        'fecha_hasta': request.GET.get('fecha_hasta', '').strip(),
        'modulo': request.GET.get('modulo', '').strip().upper(),
        'accion': request.GET.get('accion', '').strip().upper(),
        'resultado': request.GET.get('resultado', '').strip().upper(),
        'actor': request.GET.get('actor', '').strip(),
        'origen': request.GET.get('origen', '').strip().upper(),
        'expediente': request.GET.get('expediente', '').strip(),
        'entidad_tipo': request.GET.get('entidad_tipo', '').strip(),
        'entidad_id': request.GET.get('entidad_id', '').strip(),
        'documento': request.GET.get('documento', '').strip(),
        'correlacion': request.GET.get('correlacion', '').strip(),
    }
    fecha_desde = parse_date(filtros['fecha_desde'])
    fecha_hasta = parse_date(filtros['fecha_hasta'])
    if fecha_desde:
        inicio_local = timezone.make_aware(
            datetime.combine(fecha_desde, time.min), timezone.get_current_timezone()
        )
        eventos = eventos.filter(ocurrido_en__gte=inicio_local)
    if fecha_hasta:
        fin_local_exclusivo = timezone.make_aware(
            datetime.combine(fecha_hasta + timedelta(days=1), time.min),
            timezone.get_current_timezone(),
        )
        eventos = eventos.filter(ocurrido_en__lt=fin_local_exclusivo)
    for campo in ('modulo', 'accion', 'resultado', 'origen'):
        if filtros[campo]:
            eventos = eventos.filter(**{campo: filtros[campo]})
    if filtros['actor']:
        eventos = eventos.filter(
            Q(actor_username_snapshot__icontains=filtros['actor'])
            | Q(actor_nombre_snapshot__icontains=filtros['actor'])
        )
    if filtros['expediente'].isdigit():
        eventos = eventos.filter(expediente_id=int(filtros['expediente']))
    elif filtros['expediente']:
        eventos = eventos.none()
    if filtros['entidad_tipo']:
        eventos = eventos.filter(entidad_tipo__icontains=filtros['entidad_tipo'])
    if filtros['entidad_id']:
        eventos = eventos.filter(entidad_id=filtros['entidad_id'])
    if filtros['documento']:
        eventos = eventos.filter(documento_referencia__icontains=filtros['documento'])
    if filtros['correlacion']:
        try:
            eventos = eventos.filter(correlacion_id=uuid.UUID(filtros['correlacion']))
        except ValueError:
            eventos = eventos.none()

    query = request.GET.copy()
    query.pop('page', None)
    pagina = Paginator(eventos.order_by('-ocurrido_en', '-pk'), 50).get_page(
        request.GET.get('page')
    )
    return render(request, 'sistema/logs_operativos_index.html', {
        'pagina': pagina,
        'filtros': filtros,
        'query_paginacion': query.urlencode(),
        'modulos': EventoOperativo.objects.order_by('modulo').values_list(
            'modulo', flat=True
        ).distinct(),
        'acciones': EventoOperativo.objects.order_by('accion').values_list(
            'accion', flat=True
        ).distinct(),
        'resultados': EventoOperativo.Resultado.choices,
        'origenes': EventoOperativo.Origen.choices,
    })


@login_required
@acceso_logs_operativos_required
def logs_operativos_detail(request, pk):
    evento = get_object_or_404(
        EventoOperativo.objects.select_related('actor_usuario', 'evento_padre'),
        pk=pk,
    )
    correlacionados = (
        EventoOperativo.objects.filter(correlacion_id=evento.correlacion_id)
        .exclude(pk=evento.pk)
        .order_by('ocurrido_en', 'pk')[:100]
    )
    return render(request, 'sistema/logs_operativos_detail.html', {
        'evento': evento,
        'antes_filas': _filas_evento(evento.antes),
        'despues_filas': _filas_evento(evento.despues),
        'referencias_filas': _filas_evento(evento.referencias),
        'metadatos_filas': _filas_evento(evento.metadatos),
        'correlacionados': correlacionados,
    })
