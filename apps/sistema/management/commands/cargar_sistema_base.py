from django.core.management.base import BaseCommand

from apps.sistema.models import RolSistema, ModuloSistema, PermisoRolModulo


class Command(BaseCommand):
    help = 'Carga roles, módulos y permisos base del sistema SiPREs.'

    def handle(self, *args, **options):
        roles_base = [
            ('ALMACENISTA', 'JEFE_AREA'),
            ('ALMACENISTA', 'OPERATIVO_AREA'),
            ('ALMACENISTA', 'AUXILIAR_AREA'),

            ('VENTAS', 'JEFE_AREA'),
            ('VENTAS', 'OPERATIVO_AREA'),
            ('VENTAS', 'AUXILIAR_AREA'),

            ('PROYECTOS', 'JEFE_AREA'),
            ('PROYECTOS', 'OPERATIVO_AREA'),
            ('PROYECTOS', 'AUXILIAR_AREA'),

            ('CONTADURIA', 'JEFE_AREA'),
            ('CONTADURIA', 'OPERATIVO_AREA'),
            ('CONTADURIA', 'AUXILIAR_AREA'),

            ('MESA_AYUDA', 'JEFE_AREA'),
            ('MESA_AYUDA', 'OPERATIVO_AREA'),
            ('MESA_AYUDA', 'AUXILIAR_AREA'),

            ('DIRECCION', 'JEFE_AREA'),
            ('DIRECCION', 'OPERATIVO_AREA'),
            ('DIRECCION', 'AUXILIAR_AREA'),

            ('LICITACIONES', 'JEFE_AREA'),
            ('LICITACIONES', 'OPERATIVO_AREA'),
            ('LICITACIONES', 'AUXILIAR_AREA'),

            ('RRHH', 'JEFE_AREA'),
            ('RRHH', 'OPERATIVO_AREA'),
            ('RRHH', 'AUXILIAR_AREA'),
            
            ('TECNICOS', 'OPERATIVO_AREA'),
            ('TECNICOS', 'JEFE_AREA'),
            ('TECNICOS', 'AUXILIAR_AREA'),
            ('CHOFERES', 'OPERATIVO_AREA'),
            ('CHOFERES', 'JEFE_AREA'),
            ('CHOFERES', 'AUXILIAR_AREA'),
        ]

        for area, jerarquia in roles_base:
            area_label = RolSistema.AreaSistema(area).label
            jerarquia_label = RolSistema.Jerarquia(jerarquia).label

            if area == 'TECNICOS' and jerarquia == 'OPERATIVO_AREA':
                nombre = 'Técnico'
            elif area == 'CHOFERES' and jerarquia == 'OPERATIVO_AREA':
                nombre = 'Chofer'
            else:
                nombre = f'{area_label} - {jerarquia_label}'

            rol, creado = RolSistema.objects.get_or_create(
                area=area,
                jerarquia=jerarquia,
                defaults={
                    'nombre': nombre,
                    'activo': True,
                }
            )

            if not creado and rol.nombre != nombre:
                rol.nombre = nombre
                rol.save(update_fields=['nombre'])

            self.stdout.write(
                self.style.SUCCESS(f'Rol verificado: {rol.nombre}')
            )

        modulos_base = [
            {
                'clave': 'DASHBOARD',
                'nombre': 'Dashboard',
                'icono': 'bi bi-grid-1x2-fill',
                'url_name': 'dashboard:index',
                'orden': 1,
            },
            {
                'clave': 'MI_ESPACIO',
                'nombre': 'Mi espacio',
                'icono': 'bi bi-person-circle',
                'url_name': 'mi_espacio:index',
                'orden': 2,
            },
            {
                'clave': 'DIRECCION',
                'nombre': 'Dirección',
                'icono': 'bi bi-building-check',
                'url_name': 'direccion:index',
                'orden': 3,
            },
            {
                'clave': 'VENTAS',
                'nombre': 'Ventas',
                'icono': 'bi bi-cash-coin',
                'url_name': '',
                'orden': 4,
            },
            {
                'clave': 'PROYECTOS',
                'nombre': 'Proyectos',
                'icono': 'bi bi-kanban',
                'url_name': '',
                'orden': 5,
            },
            {
                'clave': 'ALMACEN',
                'nombre': 'Almacén',
                'icono': 'bi bi-box-seam',
                'url_name': '',
                'orden': 6,
            },
            {
                'clave': 'CENTRO_REPORTES',
                'nombre': 'Centro de Reportes',
                'icono': 'bi bi-clipboard-data',
                'url_name': '',
                'orden': 55,
            },
            {
                'clave': 'PARQUE_VEHICULAR',
                'nombre': 'Parque Vehicular',
                'icono': 'bi bi-truck',
                'url_name': '',
                'orden': 56,
            },
            {
                'clave': 'COMPRAS',
                'nombre': 'Compras',
                'icono': 'bi bi-cart-check',
                'url_name': '',
                'orden': 7,
            },
            {
                'clave': 'FINANZAS',
                'nombre': 'Finanzas',
                'icono': 'bi bi-wallet2',
                'url_name': '',
                'orden': 8,
            },
            {
                'clave': 'RRHH',
                'nombre': 'Recursos Humanos',
                'icono': 'bi bi-person-badge',
                'url_name': 'recursos_humanos:rh_dashboard',
                'orden': 9,
            },
            {
                'clave': 'MESA_AYUDA',
                'nombre': 'Mesa de ayuda',
                'icono': 'bi bi-headset',
                'url_name': '',
                'orden': 10,
            },
            {
                'clave': 'LICITACIONES',
                'nombre': 'Licitaciones',
                'icono': 'bi bi-file-earmark-text',
                'url_name': '',
                'orden': 11,
            },
            {
                'clave': 'SISTEMA',
                'nombre': 'Sistema',
                'icono': 'bi bi-gear-fill',
                'url_name': 'sistema:dashboard',
                'orden': 12,
            },
        ]

        for data in modulos_base:
            modulo, creado = ModuloSistema.objects.update_or_create(
                clave=data['clave'],
                defaults=data
            )

            self.stdout.write(
                self.style.SUCCESS(f'Módulo verificado: {modulo.nombre}')
            )

        self.crear_permisos_base()

        self.stdout.write(
            self.style.SUCCESS('Sistema base cargado correctamente.')
        )

    def crear_permisos_base(self):
        roles = RolSistema.objects.filter(activo=True)
        modulos = ModuloSistema.objects.filter(activo=True)

        modulo_por_area = {
            RolSistema.AreaSistema.ALMACENISTA: 'ALMACEN',
            RolSistema.AreaSistema.VENTAS: 'VENTAS',
            RolSistema.AreaSistema.PROYECTOS: 'PROYECTOS',
            RolSistema.AreaSistema.CONTADURIA: 'FINANZAS',
            RolSistema.AreaSistema.MESA_AYUDA: 'MESA_AYUDA',
            RolSistema.AreaSistema.DIRECCION: 'DIRECCION',
            RolSistema.AreaSistema.LICITACIONES: 'LICITACIONES',
            RolSistema.AreaSistema.RRHH: 'RRHH',
        }

        for rol in roles:
            for modulo in modulos:
                permiso, creado = PermisoRolModulo.objects.get_or_create(
                    rol=rol,
                    modulo=modulo
                )

                # Dashboard y Mi espacio visibles para todos.
                if modulo.clave in ['DASHBOARD', 'MI_ESPACIO']:
                    permiso.puede_ver = True

                # Jerarquía común dentro del módulo propio. No toca accesos
                # cruzados ni excepciones individuales configuradas a usuarios.
                if modulo.clave == modulo_por_area.get(rol.area):
                    permiso.puede_ver = True
                    permiso.puede_crear = True
                    permiso.puede_editar = rol.jerarquia in (
                        RolSistema.Jerarquia.OPERATIVO_AREA,
                        RolSistema.Jerarquia.JEFE_AREA,
                    )
                    permiso.puede_autorizar = (
                        rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                    )
                    permiso.puede_enviar = (
                        rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                    )

                # Dirección para área Dirección.
                if rol.area == RolSistema.AreaSistema.DIRECCION:
                    if modulo.clave in ['DIRECCION']:
                        permiso.puede_ver = True
                    if modulo.clave == 'DIRECCION':
                        permiso.puede_crear = True
                        permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                        permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                        permiso.puede_enviar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Contaduría solo con Finanzas por defecto.
                # Si una contadora necesita acceso a RRHH, se asigna por permiso individual de usuario.
                if rol.area == RolSistema.AreaSistema.CONTADURIA:
                    if modulo.clave == 'FINANZAS':
                        permiso.puede_ver = True
                        permiso.puede_crear = True
                        permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                        permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Almacén.
                if rol.area == RolSistema.AreaSistema.ALMACENISTA:
                    if modulo.clave in ['ALMACEN']:
                        permiso.puede_ver = True
                        permiso.puede_crear = True
                        permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                        permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Ventas.
                if rol.area == RolSistema.AreaSistema.VENTAS:
                    if modulo.clave in ['VENTAS']:
                        permiso.puede_ver = True
                        permiso.puede_crear = True
                        permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                        permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                        permiso.puede_enviar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Proyectos.
                if rol.area == RolSistema.AreaSistema.PROYECTOS:
                    if modulo.clave in ['PROYECTOS']:
                        permiso.puede_ver = True
                        permiso.puede_crear = True
                        permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                        permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Mesa de ayuda.
                if rol.area == RolSistema.AreaSistema.MESA_AYUDA:
                    if modulo.clave in ['MESA_AYUDA']:
                        permiso.puede_ver = True
                        permiso.puede_crear = True
                        permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                        permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Licitaciones.
                if rol.area == RolSistema.AreaSistema.LICITACIONES:
                    if modulo.clave in ['LICITACIONES']:
                        permiso.puede_ver = True
                        permiso.puede_crear = True
                        permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                        permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Recursos Humanos.
                if rol.area == RolSistema.AreaSistema.RRHH and modulo.clave == 'RRHH':
                    permiso.puede_ver = True
                    permiso.puede_crear = True
                    permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                    permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                    permiso.puede_enviar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA

                # Sistema solo para Dirección - Jefe de área por defecto.
                if (
                    rol.area == RolSistema.AreaSistema.DIRECCION and
                    rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA and
                    modulo.clave == 'SISTEMA'
                ):
                    permiso.puede_ver = True
                    permiso.puede_crear = True
                    permiso.puede_editar = True
                    permiso.puede_eliminar = True
                    permiso.puede_autorizar = True
                    permiso.puede_enviar = True
                    
                    
                    # Accesos externos.
                    # Centro de Reportes y Parque Vehicular quedan apagados por defecto.
                    # Se asignan de forma individual a técnicos y choferes desde Sistema → Usuarios → Permisos.
                    if modulo.clave in ['CENTRO_REPORTES', 'PARQUE_VEHICULAR']:
                        pass
                    
                # Técnicos.
                if rol.area == RolSistema.AreaSistema.TECNICOS:
                    if modulo.clave == 'CENTRO_REPORTES':
                        permiso.puede_ver = True

                # Choferes.
                if rol.area == RolSistema.AreaSistema.CHOFERES:
                    if modulo.clave == 'PARQUE_VEHICULAR':
                        permiso.puede_ver = True



                permiso.save()
