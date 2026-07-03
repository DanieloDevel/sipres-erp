from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect

from apps.sistema.decorators import permiso_modulo_required
from apps.sistema.models import (
    RolSistema,
    ModuloSistema,
    PermisoRolModulo,
    PerfilUsuarioSistema,
    PermisoUsuarioModulo,
    ModuloSistema,
)
from django.contrib.auth import get_user_model

from apps.sistema.forms import (
    UsuarioSistemaCreateForm,
    UsuarioSistemaUpdateForm,
    UsuarioSistemaPasswordForm,
)
User = get_user_model()
from apps.sistema.services.permisos_service import obtener_accesos_efectivos_usuario

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone

from .models import NotificacionSistema

from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

@login_required
@permiso_modulo_required('SISTEMA', 'ver')
def sistema_dashboard(request):
    total_roles = RolSistema.objects.count()
    roles_activos = RolSistema.objects.filter(activo=True).count()
    total_modulos = ModuloSistema.objects.count()
    modulos_activos = ModuloSistema.objects.filter(activo=True).count()
    total_perfiles = PerfilUsuarioSistema.objects.count()
    perfiles_activos = PerfilUsuarioSistema.objects.filter(activo=True).count()

    roles_recientes = RolSistema.objects.filter(activo=True).order_by('area', 'jerarquia')[:8]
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
    ).order_by('area', 'jerarquia')

    return render(request, 'sistema/roles/index.html', {
        'roles': roles,
    })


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
@permiso_modulo_required('SISTEMA', 'editar')
def rol_permisos_update(request, pk):
    rol = get_object_or_404(RolSistema, pk=pk)

    permisos = PermisoRolModulo.objects.select_related(
        'modulo'
    ).filter(
        rol=rol
    ).order_by('modulo__orden', 'modulo__nombre')

    if request.method == 'POST':
        for permiso in permisos:
            prefix = f'permiso_{permiso.id}'

            permiso.puede_ver = request.POST.get(f'{prefix}_ver') == 'on'
            permiso.puede_crear = request.POST.get(f'{prefix}_crear') == 'on'
            permiso.puede_editar = request.POST.get(f'{prefix}_editar') == 'on'
            permiso.puede_eliminar = request.POST.get(f'{prefix}_eliminar') == 'on'
            permiso.puede_autorizar = request.POST.get(f'{prefix}_autorizar') == 'on'

            permiso.save()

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
    ).order_by('username')

    return render(request, 'sistema/usuarios/index.html', {
        'usuarios': usuarios,
    })


@login_required
@permiso_modulo_required('SISTEMA', 'crear')
def usuario_create(request):
    if request.method == 'POST':
        form = UsuarioSistemaCreateForm(request.POST)

        if form.is_valid():
            usuario = form.save()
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
        ),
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
def usuario_update(request, pk):
    usuario = get_object_or_404(User, pk=pk)

    if request.method == 'POST':
        form = UsuarioSistemaUpdateForm(request.POST, instance=usuario)

        if form.is_valid():
            usuario = form.save()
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
@permiso_modulo_required('SISTEMA', 'editar')
def usuario_password_update(request, pk):
    usuario = get_object_or_404(User, pk=pk)

    if request.method == 'POST':
        form = UsuarioSistemaPasswordForm(request.POST)

        if form.is_valid():
            usuario.set_password(form.cleaned_data['password1'])
            usuario.save(update_fields=['password'])

            return redirect(f'/sistema/usuarios/{usuario.id}/?embed=1')
    else:
        form = UsuarioSistemaPasswordForm()

    return render(request, 'sistema/usuarios/password.html', {
        'form': form,
        'usuario_obj': usuario,
        'titulo': 'Cambiar contraseña',
    })


@login_required
@permiso_modulo_required('SISTEMA', 'editar')
def usuario_toggle_activo(request, pk):
    usuario = get_object_or_404(User, pk=pk)

    if request.method == 'POST':
        if usuario != request.user:
            usuario.is_active = not usuario.is_active
            usuario.save(update_fields=['is_active'])

            perfil = getattr(usuario, 'perfil_sistema', None)
            if perfil:
                perfil.activo = usuario.is_active
                perfil.save(update_fields=['activo', 'actualizado_en'])

    return redirect('/sistema/usuarios/?embed=1')

@login_required
@permiso_modulo_required('SISTEMA', 'editar')
def usuario_permisos_update(request, pk):
    usuario = get_object_or_404(User, pk=pk)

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
        for permiso in permisos_individuales:
            prefix = f'permiso_{permiso.id}'

            permiso.puede_crear = request.POST.get(f'{prefix}_crear') == 'on'
            permiso.puede_editar = request.POST.get(f'{prefix}_editar') == 'on'
            permiso.puede_eliminar = request.POST.get(f'{prefix}_eliminar') == 'on'
            permiso.puede_autorizar = request.POST.get(f'{prefix}_autorizar') == 'on'

            permiso.puede_ver = (
                request.POST.get(f'{prefix}_ver') == 'on'
                or permiso.puede_crear
                or permiso.puede_editar
                or permiso.puede_eliminar
                or permiso.puede_autorizar
            )

            permiso.save()

        return redirect(f'/sistema/usuarios/{usuario.id}/?embed=1')

    permisos = []

    for permiso in permisos_individuales:
        permiso_rol = None

        if perfil.rol:
            permiso_rol = PermisoRolModulo.objects.filter(
                rol=perfil.rol,
                modulo=permiso.modulo
            ).first()

        permisos.append({
            'permiso': permiso,
            'permiso_rol': permiso_rol,
            'rol_puede_ver': permiso_rol.puede_ver if permiso_rol else False,
            'rol_puede_crear': permiso_rol.puede_crear if permiso_rol else False,
            'rol_puede_editar': permiso_rol.puede_editar if permiso_rol else False,
            'rol_puede_eliminar': permiso_rol.puede_eliminar if permiso_rol else False,
            'rol_puede_autorizar': permiso_rol.puede_autorizar if permiso_rol else False,
        })

    return render(request, 'sistema/usuarios/permisos_form.html', {
        'usuario_obj': usuario,
        'perfil': perfil,
        'permisos': permisos,
    })
    
@login_required
def notificaciones_sistema(request):
    usuario = request.user

    if usuario.is_superuser:
        notificaciones_queryset = NotificacionSistema.objects.filter(
            activo=True,
            leida=False
        )
    else:
        perfil = getattr(usuario, 'perfil_sistema', None)

        modulo_destino = None

        if perfil:
            modulo_texto = str(
                getattr(perfil, 'modulo', '')
                or getattr(perfil, 'area', '')
                or getattr(perfil, 'rol', '')
                or ''
            ).upper()

            if 'DIRECCION' in modulo_texto or 'DIRECCIÓN' in modulo_texto:
                modulo_destino = NotificacionSistema.ModuloDestino.DIRECCION
            elif 'RRHH' in modulo_texto or 'RECURSOS HUMANOS' in modulo_texto:
                modulo_destino = NotificacionSistema.ModuloDestino.RRHH
            elif 'VENTAS' in modulo_texto:
                modulo_destino = NotificacionSistema.ModuloDestino.VENTAS
            elif 'ALMACEN' in modulo_texto or 'ALMACÉN' in modulo_texto:
                modulo_destino = NotificacionSistema.ModuloDestino.ALMACEN
            elif 'COMPRAS' in modulo_texto:
                modulo_destino = NotificacionSistema.ModuloDestino.COMPRAS
            elif 'PROYECTOS' in modulo_texto:
                modulo_destino = NotificacionSistema.ModuloDestino.PROYECTOS
            elif 'FINANZAS' in modulo_texto:
                modulo_destino = NotificacionSistema.ModuloDestino.FINANZAS

        notificaciones_queryset = NotificacionSistema.objects.filter(
            activo=True,
            leida=False
        ).filter(
            usuario_destino=usuario
        )

        if modulo_destino:
            notificaciones_queryset = NotificacionSistema.objects.filter(
                activo=True,
                leida=False
            ).filter(
                usuario_destino=usuario
            ) | NotificacionSistema.objects.filter(
                activo=True,
                leida=False,
                usuario_destino__isnull=True,
                modulo_destino=modulo_destino
            )

    notificaciones_queryset = notificaciones_queryset.order_by(
        '-creado_en',
        '-id'
    ).distinct()

    total_pendientes = notificaciones_queryset.count()

    notificaciones = []

    for notificacion in notificaciones_queryset[:8]:
        notificaciones.append({
            'id': notificacion.id,
            'titulo': notificacion.titulo,
            'mensaje': notificacion.mensaje,
            'tipo': notificacion.tipo,
            'modulo_origen': notificacion.modulo_origen or '',
            'modulo_destino': notificacion.modulo_destino,
            'fecha': timezone.localtime(notificacion.creado_en).strftime('%d/%m/%Y %H:%M'),
            'url_destino': notificacion.url_destino or '',
            'tab_id': notificacion.tab_id or '',
            'tab_title': notificacion.tab_title or '',
            'tab_icon': notificacion.tab_icon or '',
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
        NotificacionSistema,
        pk=pk,
        activo=True,
        leida=False
    )

    notificacion.marcar_como_leida()

    return JsonResponse({
        'ok': True,
        'mensaje': 'Notificación marcada como vista.'
    })