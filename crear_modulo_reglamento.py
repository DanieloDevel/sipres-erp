from django.db.models import Max

from apps.sistema.models import (
    ModuloSistema,
    RolSistema,
    PermisoRolModulo,
)


clave_modulo = 'REGLAMENTO'

ultimo_orden = ModuloSistema.objects.aggregate(
    max_orden=Max('orden')
)['max_orden'] or 0

modulo, creado = ModuloSistema.objects.get_or_create(
    clave=clave_modulo,
    defaults={
        'nombre': 'Reglamento',
        'icono': 'bi bi-journal-bookmark',
        'url_name': 'reglamento:reglamento_interno',
        'orden': ultimo_orden + 10,
        'activo': True,
    }
)

if not creado:
    modulo.nombre = 'Reglamento'
    modulo.icono = 'bi bi-journal-bookmark'
    modulo.url_name = 'reglamento:reglamento_interno'
    modulo.activo = True
    modulo.save(update_fields=[
        'nombre',
        'icono',
        'url_name',
        'activo',
        'actualizado_en',
    ])

print('')
print('Módulo Reglamento:', 'CREADO' if creado else 'ACTUALIZADO')
print(f'ID: {modulo.id}')
print(f'Clave: {modulo.clave}')
print(f'Nombre: {modulo.nombre}')
print('')

roles = RolSistema.objects.filter(activo=True).order_by('area', 'jerarquia')

creados = 0
existentes = 0

for rol in roles:
    permiso, permiso_creado = PermisoRolModulo.objects.get_or_create(
        rol=rol,
        modulo=modulo,
        defaults={
            'puede_ver': False,
            'puede_crear': False,
            'puede_editar': False,
            'puede_eliminar': False,
            'puede_autorizar': False,
        }
    )

    if permiso_creado:
        creados += 1
    else:
        existentes += 1

print('Permisos base por rol:')
print(f'Creados: {creados}')
print(f'Ya existentes: {existentes}')
print('')
print('Listo. Ahora ya debe aparecer Reglamento en accesos adicionales.')