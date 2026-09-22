# Invariantes de Ventas y Almacén

Estas reglas son el contrato mínimo antes de ampliar la operación física de Almacén.

## Cierre comercial

- Ambas rutas de creación de cotizaciones exigen expediente activo y no terminal,
  Site Survey validado (bandera de pendiente desactivada y folio registrado) y
  cotizador responsable vigente.
- Una cotización adicional no reinicia el estado operativo del expediente.
- La recepción/revisión de Site Survey sólo actualiza el estado global durante
  el levantamiento; no debe hacer retroceder un expediente avanzado.
- Revisar nuevamente un Site Survey ya revisado conserva los datos de revisión.

- Guardar una decisión de Proyectos por partida no cierra la requisición.
- Proyectos es el único responsable de aceptar o rechazar técnicamente las
  alternativas propuestas por Almacén; Ventas no participa en esta decisión.
- El cierre ocurre cuando `proyectos_reviso_resultado_almacen=True`.
- Una partida exacta y suficiente puede normalizarse automáticamente como uso
  de existencia. Las alternativas y coberturas incompletas requieren una
  decisión explícita de Proyectos.
- Rechazar una alternativa conserva como necesidad de compra el producto
  solicitado originalmente; aceptar una alternativa permite preparar el
  producto alternativo y la cantidad cubierta que reportó Almacén.
- Almacén no puede generar la preparación antes del cierre formal de Proyectos.
- Después del cierre no se permite la reapertura normal de una validación.
- Reabrir una partida antes del cierre invalida su decisión técnica anterior y
  obliga a Proyectos a revisarla de nuevo.
- Si ya existe una preparación, cualquier corrección posterior debe tratarse como incidencia y no debe reescribir silenciosamente la orden original.

## Generación de requisiciones

- Ventas elabora la cotización; Dirección la autoriza internamente; Ventas la
  envía al cliente y registra su aceptación y condición de pago.
- Ventas no genera la requisición operativa. Cuando la cotización fue aceptada
  y el pago quedó habilitado, la entrega formalmente a Proyectos.
- Sólo Proyectos, con permiso de creación, puede generar la requisición y
  enviarla a Almacén. Un acceso directo sin el traspaso de Ventas se rechaza.
- El traspaso a Proyectos es idempotente y conserva quién y cuándo lo realizó.
- Una cotización sólo puede tener una requisición de material.
- Crear la requisición, copiar sus partidas, marcarla enviada y actualizar el expediente forman una operación atómica.
- Un error intermedio no debe conservar una requisición parcial.
- Repetir la acción no debe duplicar requisición ni partidas.
- Si la requisición ya existe, repetir su generación tampoco reinicia sus
  validaciones, su estado ni el estado del expediente.

## Existencias

Para cada existencia por producto y ubicación:

```text
cantidad_total >= 0
cantidad_reservada >= 0
cantidad_reservada <= cantidad_total
cantidad_disponible = cantidad_total - cantidad_reservada
```

- `cantidad_reservada` no se modifica desde el formulario ordinario ni desde Django Admin.
- Las reservas futuras deben ser la única vía operativa para modificarla.
- Una reserva debe tener cantidad mayor que cero.
- `stock_minimo` es un umbral de alerta; no reduce la cantidad disponible.

## Reserva

- Una partida `PENDIENTE_MATERIAL` no admite apartado de existencia actual,
  ni desde la interfaz ni mediante POST directo. Las decisiones de comprar todo
  o comprar solicitado no equivalen a autorizar el uso del stock existente.
- La recepción de compras y habilitación de estas partidas sigue pendiente de
  integración; no se libera la espera automáticamente por encontrar stock.
- Reservar no descuenta existencia física total.
- La reserva se asigna a una `ExistenciaAlmacen`, por lo tanto a una ubicación concreta.
- Crear o liberar reservas debe usar `transaction.atomic()` y `select_for_update()`.
- La suma solicitada no puede superar el pendiente del detalle ni la existencia disponible.
- Las operaciones deben ser idempotentes ante doble clic o reintento HTTP.
- La ubicación predeterminada del producto tiene prioridad y el faltante se distribuye de forma determinista entre las demás existencias activas.
- Si el stock no cubre el objetivo, se aparta lo disponible y la partida permanece `PARCIAL`.
- Liberar conserva el historial cambiando las reservas activas a `LIBERADA`; no elimina registros.
- Las preparaciones `LISTA_ENTREGA`, `ENTREGADA` o `CANCELADA` no admiten cambios ordinarios de reserva.

## Entrega

- Entregar consume reservas activas y descuenta `cantidad_total`.
- Los consumibles salen del inventario en la entrega y posteriormente se
  resuelven como utilizados en el servicio o regresados físicamente sin usar.
- Los productos `RETORNABLE` generan obligación de devolución.
- Una reserva no puede consumirse dos veces.
- El vale debe conservar productos, cantidades, ubicaciones, responsables, fecha y firmas.
- Imprimir o reimprimir el vale no descuenta inventario.
- Generar el vale congela partidas, cantidades e instaladores sin consumir reservas.
- Solo pueden utilizarse receptores vigentes del rol `Técnico`, identificado
  por área `Técnicos` y puesto `Operativo de área`.
- Los instaladores proceden del Site Survey; Almacén no puede reemplazarlos
  mediante el vale. Una asignación por nombre que no coincida inequívocamente
  con RH bloquea la generación hasta ser vinculada.
- La confirmación de entrega debe exigir el vale firmado y evidencia fotográfica del material entregado.
- Si existen retornables también se exige una fotografía de las herramientas y su condición.
- El formato impreso reutiliza la plantilla histórica: la columna `Cantidad Cotizada` pasa a `Imagen` y la última columna se normaliza como `Observaciones / condición de salida`.

## Devolución

- Solo un vale con estado `ENTREGADO` admite devoluciones.
- Una devolución puede ser parcial y nunca puede superar la cantidad pendiente.
- La cantidad recibida en buen estado se reintegra a la existencia de origen.
- Registrar una devolución actualiza el préstamo cuando el producto es retornable.
- La misma clave de idempotencia no puede reintegrar inventario dos veces.
- La pantalla muestra entregado, devuelto, pendiente e imagen de referencia.
- `BUENO` reintegra inventario; `DANADO` e `INCOMPLETO` regresan físicamente a
  cuarentena sin quedar disponibles; `PERDIDO` sólo aplica a retornables y abre
  una incidencia sin registrar regreso físico.
- `CONSUMIDO` sólo aplica a consumibles utilizados en el servicio: resuelve la
  cantidad sin reintegrar inventario, exigir evidencia o generar incidencia.
- La cantidad físicamente regresada no incluye material consumido ni perdido.
- Una devolución física exige fotografía general; daño e incompleto exigen
  además observación y evidencia individual.

## Navegación operativa

- Las tarjetas de Almacén deben derivar sus acciones del estado real de la preparación y el vale.
- Una preparación existente se abre directamente; nunca debe pedirse iniciarla nuevamente.
- Un vale existente habilita reimpresión directa.
- Una entrega confirmada habilita devolución directa.
- Los accesos rápidos no omiten validaciones ni cambian estados; únicamente evitan pantallas intermedias.

## Visita logística y definición operativa

- Resolver todas las partidas del vale termina la visita logística de Almacén,
  pero no termina por sí mismo el servicio.
- Almacén no captura reportes técnicos ni decide si el trabajo quedó concluido.
- El reporte técnico y sus evidencias pertenecen al sistema externo responsable
  de las visitas.
- Cuando Almacén termina de recibir sobrantes y herramientas, Proyectos define
  en SiPREs si se requiere otra visita o si el trabajo quedó concluido.
- `REQUIERE_OTRA_VISITA` habilita a Proyectos para solicitar los materiales o
  herramientas de la visita siguiente. `TRABAJO_CONCLUIDO` cierra el servicio.
- El expediente únicamente puede cerrarse sin visitas logísticas pendientes,
  cuarentenas pendientes ni incidencias abiertas.

## Correcciones de devolución

- Una devolución confirmada no se edita ni elimina.
- Toda corrección requiere motivo, solicitante y un autorizador diferente.
- Autorizar crea un contramovimiento equivalente y marca la captura original
  como anulada; después la cantidad vuelve a quedar pendiente de recepción.
- No se permite revertir stock que ya fue reservado o utilizado nuevamente.
- Una cuarentena reintegrada o dada de baja exige un procedimiento extraordinario
  y no puede corregirse por la vía ordinaria.

## Historial de movimientos

- El historial es de sólo lectura y se deriva de los registros operativos
  canónicos; no crea una segunda contabilidad de inventario.
- Una anulación no oculta el movimiento original: deben mostrarse tanto la
  captura inicial como la solicitud, autorización y reversa correspondiente.
- Cada evento debe conservar producto, cantidad, fecha, documento, ubicación,
  responsable y motivo cuando esos datos existan en su fuente.

## Orden de implementación

1. Servicio de reserva/liberación con bloqueo de filas: implementado.
2. Pruebas de competencia por stock, atomicidad e idempotencia: implementadas.
3. Endpoint POST para apartado físico: implementado.
4. Integración del checkbox con el endpoint y desglose por ubicación: implementada.
5. Cierre de preparación: implementado.
6. Entrega, vale y evidencias: implementado como flujo único.
7. Devolución por condición, consumo, cuarentena, pérdida y evidencia
   fotográfica de regreso: implementada.
8. Resolución de cuarentenas, incidencias y bajas autorizadas: implementada.
9. Conclusión técnica: prototipo pausado; pendiente integración con API externa.
# Visitas sucesivas

- Una revisita pertenece al mismo expediente, cotización base y requisición.
- Una requisición puede tener muchas preparaciones; una preparación pertenece a
  una sola visita y genera como máximo un vale.
- Sólo puede abrirse la visita N+1 si la visita N está logísticamente terminada
  y su conclusión es `REQUIERE_OTRA_VISITA`.
- La revisita no requiere autorización de Ventas ni Dirección.
- Las reservas nunca se reutilizan entre visitas.
- Los consumibles extra afectan el consumo real; las herramientas retornables
  generan préstamo y deben resolverse mediante devolución o incidencia.
