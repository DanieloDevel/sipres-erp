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

            ('COMPRAS', 'JEFE_AREA'),
            ('COMPRAS', 'OPERATIVO_AREA'),
            ('COMPRAS', 'AUXILIAR_AREA'),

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
                clave=RolSistema.clave_institucional(area, jerarquia),
                defaults={
                    'nombre': nombre,
                    'area': area,
                    'jerarquia': jerarquia,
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
                'url_name': 'compras:index',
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
                'url_name': 'licitaciones:index',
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

        # Decisión institucional definitiva: el dashboard global no forma
        # parte de SiPREs. El borrado cascada afecta solo permisos del catálogo.
        ModuloSistema.objects.filter(clave='DASHBOARD').delete()

        self.crear_permisos_base()

        self.stdout.write(
            self.style.SUCCESS('Sistema base cargado correctamente.')
        )

    def crear_permisos_base(self):
        # Este inicializador administra solo los roles institucionales. Los
        # especializados conservan su matriz explícita independiente.
        roles = RolSistema.objects.filter(
            activo=True, clave__startswith='INSTITUCIONAL_',
        )
        modulos = ModuloSistema.objects.filter(activo=True)

        modulo_por_area = {
            RolSistema.AreaSistema.ALMACENISTA: 'ALMACEN',
            RolSistema.AreaSistema.VENTAS: 'VENTAS',
            RolSistema.AreaSistema.PROYECTOS: 'PROYECTOS',
            RolSistema.AreaSistema.COMPRAS: 'COMPRAS',
            RolSistema.AreaSistema.CONTADURIA: 'FINANZAS',
            RolSistema.AreaSistema.MESA_AYUDA: 'MESA_AYUDA',
            RolSistema.AreaSistema.DIRECCION: 'DIRECCION',
            RolSistema.AreaSistema.LICITACIONES: 'LICITACIONES',
            RolSistema.AreaSistema.RRHH: 'RRHH',
        }

        campos = (
            'puede_ver', 'puede_crear', 'puede_editar', 'puede_eliminar',
            'puede_autorizar', 'puede_enviar', 'puede_registrar_entrada_manual',
            'puede_registrar_pago',
            'puede_administrar_folios',
            'puede_administrar_emisores',
            'puede_administrar_configuracion_fiscal',
            'puede_crear_prefactura', 'puede_editar_prefactura',
            'puede_consultar_todas_prefacturas', 'puede_reasignar_prefactura',
            'puede_confirmar_envio_prefactura',
            'puede_registrar_aceptacion_prefactura',
            'puede_ver_logs_operativos', 'puede_preparar_material',
            'puede_entregar_material', 'puede_conciliar_devolucion',
            'puede_ajustar_inventario', 'puede_trasladar_inventario',
            'puede_resolver_incidencias', 'puede_administrar_catalogos',
        )
        for rol in roles:
            for modulo in modulos:
                permiso, _ = PermisoRolModulo.objects.get_or_create(rol=rol, modulo=modulo)
                for campo in campos:
                    setattr(permiso, campo, False)
                if modulo.clave == 'MI_ESPACIO':
                    permiso.puede_ver = True
                propio = modulo.clave == modulo_por_area.get(rol.area)
                if propio:
                    permiso.puede_ver = True
                    permiso.puede_crear = True
                    permiso.puede_editar = rol.jerarquia != RolSistema.Jerarquia.AUXILIAR_AREA
                    permiso.puede_autorizar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                    permiso.puede_enviar = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                # Política institucional de Finanzas: todas las jerarquías de
                # Ventas preparan y editan sus propios borradores. Las reglas
                # de propiedad, estado y elegibilidad siguen en los servicios
                # de prefacturación; no se derivan facultades fiscales extra.
                if (
                    rol.area in (RolSistema.AreaSistema.VENTAS, RolSistema.AreaSistema.LICITACIONES)  # LIC-UX-LIC-20
                    and modulo.clave == 'FINANZAS'
                ):
                    permiso.puede_ver = True
                    permiso.puede_crear_prefactura = True
                    permiso.puede_editar_prefactura = True
                if rol.area == RolSistema.AreaSistema.TECNICOS and modulo.clave == 'CENTRO_REPORTES':
                    permiso.puede_ver = True
                if rol.area == RolSistema.AreaSistema.CHOFERES and modulo.clave == 'PARQUE_VEHICULAR':
                    permiso.puede_ver = True
                if rol.area == RolSistema.AreaSistema.ALMACENISTA and modulo.clave == 'ALMACEN':
                    permiso.puede_crear = False
                    permiso.puede_editar = False
                    es_jefe = rol.jerarquia == RolSistema.Jerarquia.JEFE_AREA
                    es_operativo = rol.jerarquia == RolSistema.Jerarquia.OPERATIVO_AREA
                    permiso.puede_preparar_material = es_jefe or es_operativo
                    permiso.puede_entregar_material = es_jefe or es_operativo
                    permiso.puede_conciliar_devolucion = es_jefe or es_operativo
                    permiso.puede_ajustar_inventario = es_jefe
                    permiso.puede_trasladar_inventario = es_jefe
                    permiso.puede_resolver_incidencias = es_jefe
                    permiso.puede_administrar_catalogos = es_jefe
                permiso.save(update_fields=campos)
