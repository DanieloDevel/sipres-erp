# Folios comerciales en servidor

La emisión de folios es una capacidad permanente de SiPREs. No existe una
variable para suspenderla. El motor usa `SerieFolioCotizacion`,
`RegistroFolioCotizacion`, transacciones atómicas y bloqueo de fila.

## Configuración

`COTIZACION_FOLIO_SERIE_CLAVE` es opcional cuando hay exactamente una serie
activa, conciliada y confirmada. Si la instalación opera más de una serie,
debe contener la clave exacta de la serie que utilizará la web.

La clave, el prefijo, el ancho y el corte se obtienen de la conciliación
institucional de cada instalación; no deben copiarse de un ejemplo.

## Preflight de solo lectura

Antes de sustituir una web, ejecutar `scripts/preflight_folios_nephos.sh`.
El script comprueba que Compose transmite la selección opcional, que existe
exactamente una serie resoluble, que no invade el corte y que no hay conflictos
con cotizaciones ni registros centrales. No crea series ni reserva folios.

## Inicialización administrativa

1. Respaldar la base y verificar el respaldo.
2. Inventariar folios históricos en SiPREs, Excel y la libreta institucional.
3. Acceder con permiso `VENTAS/administrar_folios` a **Control de folios**.
4. Abrir **Conciliar serie** e ingresar la identidad y el corte comprobados.
5. Ejecutar primero el diagnóstico y después confirmar la conciliación.
6. Volver a ejecutar el preflight antes de crear una cotización real.

Una base sin serie preparada rechaza la asignación por integridad. Esto no es
un modo de bloqueo: evita inventar o duplicar folios.

## Recuperación

La recuperación de la web consiste en restaurar exactamente la imagen previa.
No se deben revertir a ciegas registros, consecutivos ni migraciones de folios.
