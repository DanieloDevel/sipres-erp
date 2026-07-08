from datetime import date, timedelta

from apps.recursos_humanos.models import DiaNoLaborable


ANIO_INICIO = 2026
ANIO_FIN = 2035


def primer_lunes(anio, mes):
    fecha = date(anio, mes, 1)

    while fecha.weekday() != 0:
        fecha += timedelta(days=1)

    return fecha


def tercer_lunes(anio, mes):
    fecha = primer_lunes(anio, mes)
    return fecha + timedelta(days=14)


def agregar_festivo(nombre, fecha):
    festivo = DiaNoLaborable.objects.filter(
        tipo='FESTIVO_OFICIAL',
        fecha_inicio=fecha,
        fecha_fin=fecha,
        empresa__isnull=True,
    ).first()

    if festivo:
        festivo.nombre = nombre
        festivo.referencia = 'Artículo 74 de la Ley Federal del Trabajo'
        festivo.observaciones = 'Día de descanso obligatorio oficial en México.'
        festivo.activo = True
        festivo.save(update_fields=[
            'nombre',
            'referencia',
            'observaciones',
            'activo',
            'actualizado_en',
        ])

        return 'actualizado', festivo

    festivo = DiaNoLaborable.objects.create(
        nombre=nombre,
        tipo='FESTIVO_OFICIAL',
        fecha_inicio=fecha,
        fecha_fin=fecha,
        empresa=None,
        referencia='Artículo 74 de la Ley Federal del Trabajo',
        observaciones='Día de descanso obligatorio oficial en México.',
        activo=True,
    )

    return 'creado', festivo


festivos_creados = 0
festivos_actualizados = 0

for anio in range(ANIO_INICIO, ANIO_FIN + 1):
    festivos = [
        ('Año Nuevo', date(anio, 1, 1)),
        ('Conmemoración de la Constitución Mexicana', primer_lunes(anio, 2)),
        ('Natalicio de Benito Juárez', tercer_lunes(anio, 3)),
        ('Día del Trabajo', date(anio, 5, 1)),
        ('Independencia de México', date(anio, 9, 16)),
        ('Revolución Mexicana', tercer_lunes(anio, 11)),
        ('Navidad', date(anio, 12, 25)),
    ]

    if anio == 2030:
        festivos.append((
            'Transmisión del Poder Ejecutivo Federal',
            date(anio, 10, 1)
        ))

    for nombre, fecha_festivo in festivos:
        accion, festivo = agregar_festivo(nombre, fecha_festivo)

        if accion == 'creado':
            festivos_creados += 1
        else:
            festivos_actualizados += 1

        print(f'{accion.upper()}: {festivo.nombre} - {festivo.fecha_inicio.strftime("%d/%m/%Y")}')


print('')
print('Carga finalizada.')
print(f'Creados: {festivos_creados}')
print(f'Actualizados: {festivos_actualizados}')
print(f'Periodo: {ANIO_INICIO} - {ANIO_FIN}')