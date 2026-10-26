# Folio unico de cotizacion para el piloto

La emision queda cerrada por defecto. Para autorizar el unico folio reservado:

```dotenv
COTIZACION_FOLIO_MODO=PILOTO_UNICO
COTIZACION_FOLIO_PILOTO_RESERVADO=09841
```

El backend asigna `GDS/XAL-09841` a la primera cotizacion base. Si el
consecutivo ya existe, cualquier nueva cotizacion base se rechaza sin avanzar a
`09842`. Las versiones autorizadas conservan el consecutivo y usan `-V2`,
`-V3`, etc.

No se debe reutilizar esta configuracion para SiPREs 1.0. Antes de produccion,
GDS debe confirmar nuevamente el ultimo folio manual y debe sustituirse esta
modalidad temporal por la politica definitiva.

Una vez creada la cotizacion real, el respaldo operativo debe incluir la base,
los archivos multimedia y las evidencias vinculadas antes de cualquier traslado
o cambio de entorno.
