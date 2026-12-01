# Folios de cotización — motor central permanente

El piloto de folio único fue retirado. Toda cotización base nueva obtiene su
folio mediante `asignar_folio_cotizacion()` y el registro central formado por
`SerieFolioCotizacion` y `RegistroFolioCotizacion`.

## Requisitos de operación

- Debe existir una serie activa, conciliada y confirmada administrativamente.
- El siguiente consecutivo debe ser posterior al corte histórico protegido.
- La asignación bloquea la fila de la serie dentro de una transacción.
- Las reservas para Excel y las cotizaciones de SiPREs consumen la misma
  secuencia y nunca reutilizan cancelaciones ni huecos históricos.
- Si existe más de una serie operativa, `COTIZACION_FOLIO_SERIE_CLAVE`
  selecciona inequívocamente la que corresponde a la instalación.

La conciliación se realiza desde **Ventas → Control de folios → Conciliar
serie**. No es un interruptor de emisión: registra y protege el corte
histórico que debe comprobarse contra la fuente institucional antes de
confirmarlo.

No se debe crear una serie ni escoger prefijo, ancho o consecutivo sin validar
primero la libreta, Excel u otra fuente institucional vigente.
