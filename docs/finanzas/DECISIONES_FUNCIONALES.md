# SiPREs — Decisiones funcionales de Área Contable–Finanzas

**Proyecto:** SiPREs (GDS)
**Módulo:** `apps/finanzas/`
**Rama de trabajo:** `feat/finanzas`
**Última actualización:** 13 de noviembre de 2026
**Documento:** Registro vivo de decisiones funcionales (levantamiento ampliado a nueve entrevistas)
**Estado general:** Definición funcional en curso; **no** habilita timbrado fiscal en producción.

> **Propósito.** Registrar las reglas acordadas por el responsable del proyecto, distinguir decisiones aprobadas de temas pendientes y evitar que el código incorpore autorizaciones, automatismos o restricciones que GDS no solicitó. Los formularios (nueve entrevistas recibidas al 12/11/2026) son antecedentes de análisis; no sustituyen este registro de decisiones posteriores.

## 1. Índice de decisiones

| ID | Asunto | Estado | Fecha |
|---|---|---|---|
| DF-FIN-001 | Proceso interno de cancelaciones | Definida funcionalmente; detalles fiscales pendientes | 2026-11-11 |
| DF-FIN-002 | Visibilidad de facturas y alcance de consulta | **Aprobada y ratificada 12/11/2026** | 2026-11-11 |
| DF-FIN-003 | Administración exclusiva de emisores fiscales | **Aprobada** | 2026-11-11 |
| DF-FIN-004 | Prefactura, envío, aceptación y timbrado | **Aprobada — opción A** | 2026-11-11 |
| DF-FIN-005 | Una cotización, varias facturas y genealogía de CFDI | **Aprobada — opción B** | 2026-11-11 |
| DF-FIN-005.1 | Aceptación para complementos de pago | **Aprobada — opción B** | 2026-11-11 |
| DF-FIN-006 | Facturación independiente directa | **Aprobada — opción A** | 2026-11-11 |
| DF-FIN-007 | Gestión compartida de datos fiscales del receptor | **Aprobada — opción A** | 2026-11-11 |
| DF-FIN-008 | Procedencia de los pagos: integración mixta | **Aprobada — opción B** | 2026-11-11 |
| DF-FIN-008.1 | Asignación manual asistida de pagos | **Aprobada — opción B** | 2026-11-11 |
| DF-FIN-008.2 | Sugerencia asistida de PUE o PPD | **Aprobada — opción A** | 2026-11-11 |
| DF-FIN-013 | Origen de conceptos de prefactura y normalización de descripciones | **Aprobada — distinción cotización / independiente** | 2026-11-11 |
| DF-FIN-014 | Facturación por etapas con partidas completas | **Aprobada — opción A** | 2026-11-11 |
| DF-FIN-015 | Reasignación de prefacturas pendientes por Jefatura de área | **Aprobada — reasignación permitida** | 2026-11-11 |
| DF-FIN-016 | Facturar exclusivamente desde cotización vigente de su cadena de versiones | **Aprobada — versión vigente y válida** | 2026-11-11 |
| DF-FIN-017 | IVA del 16 % en operaciones gravadas comprendidas en el alcance inicial | **Aprobada — alcance restringido** | 2026-11-11 |

## 2. Decisiones y criterios funcionales

### DF-FIN-001 — Cancelaciones

**Estado:** Definida funcionalmente; falta precisar excepciones y la integración SAT/PAC.

1. El **facturador** detecta el error y comunica a **Jefatura de Ventas** la necesidad de cancelar.
2. Jefatura revisa si procede **verbalmente y fuera de SiPREs**; el sistema **no** crea una bandeja de aprobación/rechazo de Jefatura.
3. El asunto se comunica a **Dirección**; Dirección instruye a la **Contadora designada** a realizar la cancelación.
4. **Solo la cuenta expresamente autorizada de la Contadora** puede ejecutar la acción de cancelación fiscal en SiPREs. Estar en Contabilidad o Dirección no concede por sí mismo esa capacidad.
5. SiPREs registra usuario ejecutor, fechas, motivo fiscal, UUID, resultado y acuse; distingue solicitud enviada, pendiente de aceptación y cancelación confirmada. Una pulsación de botón no equivale a una cancelación aceptada por el SAT.
6. Cuando corresponda sustitución, se conserva la factura original y la nueva con sus propios folios/UUID y la relación fiscal que resulte aplicable.

**No implementar:** autorizaciones digitales de Jefatura o Dirección ni cancelación general para todos los facturadores.

**Pendiente:** tratamiento de rechazos, sustitución, aceptación del receptor, cancelación de comprobantes relacionados, permisos de consulta de estados y actuaciones excepcionales.

### DF-FIN-002 — Visibilidad y consulta

**Estado:** Aprobada.

- **Facturadores ordinarios:** consultan sus propias facturas (y documentos a su cargo), no el catálogo completo de documentos ajenos.
- **Jefatura de área, Dirección y Contabilidad:** pueden visualizar todas las facturas, sin restricción por facturador o emisor, conforme a sus roles/permiso de consulta.
- **Consulta ≠ facultad de modificar, timbrar o cancelar**: cada acción requiere permiso propio.
- El filtrado se aplica en **Django/servicios y endpoints**, no solamente ocultando botones o filtros en la interfaz.
- Conservar **creador original**, **facturador responsable actual** y el historial de reasignaciones. Las prefacturas reasignadas pasan a la bandeja operativa del nuevo responsable (DF-FIN-015); el creador original no conserva acceso operativo automático por el solo hecho de haberla creado.
- La visibilidad **no** modifica la regla de libre elección de cualquier RFC emisor activo por los facturadores autorizados.

**Ratificación del 12/11/2026 tras nueve entrevistas:** se mantiene exactamente la visibilidad por responsable. Los facturadores ordinarios **no** tendrán acceso a todas las facturas de su área por el solo hecho de pertenecer a ella, ni siquiera en Licitaciones. Las jefaturas de área **expresamente autorizadas**, Dirección y Contabilidad sí podrán consultar la totalidad de los documentos. La necesidad de continuidad operativa se atenderá mediante consulta de jefaturas y reasignación controlada de prefacturas pendientes (DF-FIN-015), sin ampliar el permiso de consulta de los facturadores ordinarios.

**Pendiente técnico:** verificar los nombres/códigos reales de roles y qué perfiles califican como «Jefatura de área» con consulta global.

### DF-FIN-003 — Catálogo multiemisor

**Estado:** Aprobada.

- **Solo el Ingeniero en su calidad de Dirección / Representante Legal** administra emisores: alta, edición y eliminación o desactivación. No extender esa facultad a toda Dirección ni a cualquier jefatura.
- Contabilidad, Jefatura de Ventas y facturadores pueden **consultar** emisores; aquellos que tengan permiso para facturar pueden **seleccionar cualquier emisor activo**, sin autorizaciones, justificaciones ni permisos individuales por RFC.
- Si existen documentos vinculados a un emisor, su baja debe ser **lógica**; el registro fiscal y sus instantáneas históricas se conservan.
- Cambiar datos maestros no altera CFDI ya emitidos.
- Registrar auditoría de altas, cambios y desactivaciones.

**Ratificación técnica y de diseño — 13 de noviembre de 2026:** la clave real confirmada en código es `DIRECCION_REPRESENTANTE_LEGAL`. La administración exige simultáneamente ese rol efectivo (principal o adicional legítimo) y la facultad granular explícita correspondiente. Cada emisor puede vincularse opcionalmente con una `Empresa`, y una empresa puede agrupar varios emisores sin convertir la identidad organizacional en identidad fiscal. Las configuraciones se editan únicamente en borrador, quedan inmutables al activarse y cualquier cambio posterior crea una versión nueva. No se precargan datos fiscales sin verificación documental.

**Pendiente posterior:** catálogo inicial y reglas de custodia de certificados/secretos. No forman parte de la Fase 1.3A.

### DF-FIN-004 — Prefactura, envío, aceptación y timbrado

**Estado:** Aprobada, **opción A: aceptación obligatoria antes de timbrar toda factura de ingreso**, incluso independiente o sustituta.

1. El facturador crea una **prefactura editable** desde una cotización o directamente.
2. SiPREs genera un **PDF de revisión**, identificado inequívocamente como **«PREFACTURA — DOCUMENTO NO FISCAL»**.
3. El usuario puede abrir **WhatsApp Web** con número y texto preparados, u **Outlook/correo** con destinatario, asunto y mensaje preparados. **No suponer envío automático ni adjuntos automáticos:** con enlaces convencionales el usuario adjunta el PDF manualmente. Una integración autenticada posterior podría cambiar esto.
4. Tras realizar el envío externo, el facturador pulsa **«Confirmar envío»**. SiPREs registra declaración manual de envío, fecha, usuario y canal; estado **«Esperando respuesta del cliente»**. Abrir el enlace no es prueba de entrega.
5. Al recibir conformidad por un canal externo, el facturador pulsa **«Aceptada por el cliente»**; se conserva quién lo registró, cuándo y por qué canal.
6. **No se puede timbrar una factura de ingreso sin aceptación vigente** y sin completar las validaciones fiscales y el permiso de timbrado. El timbrado tendrá confirmación reforzada.
7. Si se cambia materialmente RFC, receptor, emisor, conceptos, impuestos, importes u otros datos que alteren el documento aceptado, se **invalida la aceptación** y se solicita nueva aceptación de la versión corregida.
8. Conservar historial/versiones de la prefactura, de aceptación y envío. Un CFDI timbrado **no se edita**: se aplican, si corresponde, cancelación y sustitución.

**Excepción específica aprobada:** DF-FIN-005.1 para CFDI tipo P. No hay excepción de aceptación para facturas de ingreso inmediatas o independientes.

### DF-FIN-005 — Facturas múltiples, padre/hijas y genealogía

**Estado:** Aprobada, opción B, con árbol de documentos.

- Una **cotización puede originar varias facturas de ingreso** por etapas o necesidades comerciales válidas, sujetas a control de importes y duplicidades. Cuando provengan de cotización, las etapas solo incluyen **partidas completas**, nunca fracciones de la cantidad de una partida (DF-FIN-014).
- La interfaz permite consultar un **expediente/árbol de comprobantes**, parecido a las versiones de cotizaciones: documento principal, documentos por etapa, complementos de pago, cancelaciones y sustitutas.
- La genealogía **visual/operativa** y las **relaciones fiscales SAT** son conceptos diferentes. No representar todas las relaciones con un único campo rígido `factura_padre`: un complemento tipo P puede vincular varias facturas, y las sustituciones tienen reglas fiscales específicas.
- Cada CFDI conserva **tipo, serie, folio, UUID, estado, XML y acuses propios**; una factura cancelada sigue visible en el historial.
- Sustituir una factura crea **un nuevo comprobante**, no modifica XML, UUID ni folio del original.
- Los controles de importes deben distinguir facturas vigentes, canceladas/sustituidas y complementos tipo P para no **sumar un pago como nueva venta** ni duplicar ingresos.

**Pendiente técnico-fiscal:** confirmar reglas exactas de sustitución, motivos de cancelación, CFDI relacionados y casos de múltiples pagos/comprobantes.

### DF-FIN-005.1 — Aceptación de complementos de pago

**Estado:** Aprobada, opción B.

- Para timbrar un **CFDI tipo P**, no se solicita nueva aceptación **comercial** del cliente: se toma como antecedente la aceptación registrada de la(s) factura(s) de ingreso a las que se refiere.
- Antes de timbrar se verifica el **pago realmente recibido**, su fecha, importe, moneda, método/forma y los datos fiscales aplicables.
- Si el complemento relaciona varias facturas, se verifican todas las relaciones y sus estados.
- Los complementos no registran nuevamente pagos comerciales ni disparan acciones de Ventas, Dirección, Proyectos o Almacén.

### DF-FIN-006 — Facturación independiente

**Estado:** Aprobada, opción A.

- **Cualquier facturador autorizado** puede crear una prefactura independiente **sin cotización** y **sin justificar su ausencia**.
- Selecciona un emisor fiscal activo, registra receptor, conceptos e importes.
- Se aplican las mismas validaciones fiscales, reglas de trazabilidad y **aceptación obligatoria previa al timbrado de facturas de ingreso**.
- **No crear cotizaciones ficticias** ni restringir esta modalidad a un grupo especial de facturadores.

### DF-FIN-007 — Datos fiscales compartidos de clientes

**Estado:** Aprobada, opción A.

- **Todos los facturadores autorizados** pueden registrar y actualizar datos fiscales de clientes: RFC, razón social, régimen, código postal y demás información requerida.
- La información corregida está disponible para los demás facturadores; conservar **historial auditable** de autor, fecha y cambios.
- **Reutilizar** `Cliente` y `ClienteFiscal` de Ventas; evitar un segundo catálogo duplicado de receptores. Las extensiones/versiones fiscales se diseñarán de modo compatible con los modelos existentes.
- Cada prefactura/CFDI conserva su **instantánea fiscal** correspondiente; editar datos maestros no modifica CFDI timbrados.
- Modificar datos materiales de una prefactura previamente aceptada invalida esa aceptación conforme a DF-FIN-004.
- Validar datos fiscales obligatorios en el servidor antes de timbrar.

### DF-FIN-008 — Fuente de pagos: integración mixta

**Estado:** Aprobada, opción B.

- Para facturas **vinculadas a cotizaciones**, Finanzas **consulta/reutiliza** pagos registrados en **Ventas** (`PagoCotizacion` o la fuente comercial que corresponda), sin crear otra vez el mismo pago comercial.
- Para facturas **independientes**, Finanzas permite **registrar pagos propios** de ese ámbito.
- Conservar origen único del movimiento, importe, fecha, actor y conciliación con los documentos fiscales.
- Emitir un CFDI, registrar un pago fiscal o generar un complemento **no** ejecuta de nuevo acciones comerciales de registro de pago ni activa programación de servicios, reservas de almacén o procesos de Proyectos/Dirección.
- El uso fiscal de un registro comercial exige comprobaciones propias: un anticipo comercial no determina por sí solo la figura fiscal correspondiente.

### DF-FIN-008.1 — Asignación de pagos a facturas

**Estado:** **Aprobada, opción B, 11 de noviembre de 2026.**

- **Asignación manual asistida**: el facturador selecciona un pago existente y decide a qué factura(s) y por qué importe(s) aplicarlo.
- El sistema muestra **pagos disponibles, importes previamente aplicados, saldos y límites**, independientemente de si la fuente original es Ventas o Finanzas.
- Un pago puede distribuirse entre varias facturas cuando corresponda; la suma asignada no debe superar el importe disponible y la aplicación no debe superar el saldo válido de cada factura.
- Deben impedirse **asignaciones duplicadas**, sobreaplicación y carreras de concurrencia entre facturadores. Se registra la trazabilidad de cada asignación, reversión y ajuste.
- La asignación **no es automática** ni está reservada exclusivamente a Contabilidad.
- Una asignación fiscal no altera retrospectivamente el pago comercial original ni vuelve a detonar procesos operativos.
- Antes de timbrar un complemento de pago, validar lo realmente cobrado y los datos fiscales de todas las facturas relacionadas.

### DF-FIN-008.2 — Selección asistida de método de pago PUE / PPD

**Estado:** **Aprobada, opción A, 11 de noviembre de 2026.**

- SiPREs **sugiere** PUE o PPD al preparar una factura de ingreso, según los pagos registrados y **las condiciones de cobro acordadas** con el cliente; presenta el motivo de la sugerencia de forma comprensible.
- El **facturador confirma expresamente** el método antes del timbrado; no se asigna de modo silencioso ni se fuerza automáticamente a partir de un solo dato.
- Las **validaciones fiscales del servidor** verifican la coherencia del método, la forma de pago y el estado de los cobros, con bloqueo de combinaciones inválidas. La confirmación humana no anula requisitos fiscales.
- **PPD** incluye tanto cobro posterior en una sola exhibición como pago en parcialidades; los pagos posteriores se documentarán mediante los CFDI tipo P que correspondan, de acuerdo con su regulación.
- **PUE** no implica emitir complementos tipo P para la misma operación documentada como pagada; cualquier facilidad normativa para pago posterior en el mismo mes exige controles y tratamiento específico antes de habilitarla.
- Nunca inferir que un **anticipo comercial** de Ventas constituye automáticamente un anticipo fiscal ni utilizarlo por sí solo para seleccionar PUE/PPD; el tratamiento de anticipos queda pendiente para **DF-FIN-008.3**.
- Se respeta la integración mixta y asignación manual asistida de **DF-FIN-008** y **DF-FIN-008.1**. Seleccionar PUE/PPD **no registra pagos comerciales ni detona** procesos de Ventas, Dirección, Proyectos o Almacén.

**Pendiente de diseño fiscal detallado (no aprobado aún):** supuestos y controles de facilidad de pago en el mismo mes, fechas/forma de cobro efectivo, regularización por incumplimiento y tratamiento de pagos recibidos antes de la emisión. Verificar regulación y casos reales con Contabilidad antes de implementar timbrado.

### DF-FIN-013 — Origen de conceptos, importación y normalización de descripciones

**Estado:** **Aprobada, 11 de noviembre de 2026**. Corrige la propuesta inicial de copiar/pegar para todos los orígenes. La decisión expresa del responsable es **importar directamente las partidas de SiPREs cuando existe cotización**; pegar textos de proveedores es una opción propia de **facturación independiente**.

**A. Prefacturas vinculadas a una cotización de SiPREs**

1. Se generan **a partir de las partidas que ya contiene la cotización**, sin pedir al facturador copiar descripciones desde páginas de proveedores, Word, PDF o Excel.
2. Se importa una **instantánea** del origen: identificador de cotización y de partida, orden, `nombre_concepto`, `descripcion`, `clave_sat`, `unidad_sat`, `unidad`, `cantidad`, `precio_unitario`, `importe` y los demás datos comerciales aplicables que realmente existan. No utilizar `costo_unitario` como precio de venta.
3. La descripción se **copia literalmente desde la cotización**. No se altera, reescribe, resume ni normaliza silenciosamente la partida original. El facturador no tiene que volver a capturarla.
4. Como una cotización puede originar varias facturas, la interfaz permitirá **seleccionar exclusivamente partidas completas**, con toda su cantidad original, sin dividirlas entre facturas (DF-FIN-014). No modificar la cotización fuente. Controlar partidas e importes ya facturados, así como versiones sustituidas/canceladas.
5. Si un dato importado incumple reglas del CFDI (descripción incompatible, clave SAT incompleta, unidad no válida, tratamiento de impuestos pendiente), **detener la emisión y señalar el campo**. La corrección fiscal, si procede, se realiza **sobre la prefactura mediante acción explícita y auditable**, conservando el texto comercial original; nunca actualizar de forma encubierta la cotización. Si cambia lo aceptado por el cliente, invalidar la aceptación según DF-FIN-004.
6. La validación fiscal incluye objeto de impuesto y cálculo por concepto: **los importes, IVA, retenciones u otros impuestos de la cotización no se convierten automáticamente en reglas fiscales definitivas** sin revisión.

**B. Prefacturas independientes**

1. Se permite **captura libre o copiar/pegar descripciones directamente de páginas web de proveedores**; no se exige construir una cotización ni crear previamente un producto de catálogo.
2. SiPREs tendrá una acción **«Revisar descripción para CFDI»** que detecte caracteres no permitidos, controles o espacios invisibles y proponga correcciones con **vista previa original → propuesta** y aceptación expresa del facturador.
3. **Preservar información técnica**: modelos, marcas, medidas, números, barras `/`, signo `+`, acentos y caracteres válidos. No convertir indiscriminadamente a ASCII ni inventar especificaciones. Evitar cambios automáticos que alteren el sentido técnico.
4. Cuando el esquema fiscal rechace un texto, el sistema debe mostrar el error comprensible y permitir corregirlo; repetir la validación **en Django** antes del timbrado. Guardar texto de origen y texto finalmente aceptado si hubo ajustes.
5. Una **biblioteca reutilizable de conceptos** puede agregarse posteriormente, pero será opcional y no bloqueará la captura libre. Recuperar un concepto previo no exime de verificar clave SAT, unidad e impuestos.

**C. Reglas comunes**

- La aceptación comercial del cliente corresponde **a la versión exacta de prefactura enviada**. Cambios fiscales o de conceptos materiales requieren nueva aceptación; no reaprovechar una aceptación anterior indiscriminadamente.
- Un PDF de prefactura debe reflejar la descripción fiscal propuesta y distinguirse claramente de un CFDI timbrado.
- No intentar timbrar hasta completar validación fiscal y autorización funcional definidas en DF-FIN-004 y DF-FIN-008.2.

**Pendiente puntual:** DF-FIN-017 (cálculo de impuestos por concepto). La fuente de las partidas se rige por **DF-FIN-016**: solo la cotización vigente y comercialmente válida de su cadena. Para DF-FIN-014 quedan por diseñar descuentos y ajustes fiscales sin contradecir la prohibición de dividir partidas. Estos aspectos no bloquean el primer incremento del catálogo de emisores.

### DF-FIN-014 — Facturación por etapas solo con partidas completas

**Estado:** **Aprobada, opción A, 11 de noviembre de 2026.**

1. Una cotización aceptada puede generar **varias facturas**, agrupando diferentes **partidas completas** en cada una.
2. Una partida de cotización se selecciona **entera o no se selecciona**. Se conserva **toda la cantidad y descripción comercial original**; no se permite dividir una misma partida entre dos facturas. Por ejemplo, si la partida incluye **10 switches**, se facturan los diez juntos o ninguno, no cuatro ahora y seis después.
3. Pueden combinarse varias partidas completas en una factura y dejarse otras partidas sin facturar para un comprobante posterior, con seguimiento del avance por partida.
4. Si se requiere facturar una cantidad diferente a la cotizada, **no se permitirá alterar silenciosamente la cantidad importada** ni crear fracciones de esa partida; corresponderá ajustar la documentación comercial de origen conforme a DF-FIN-016 (versión vigente y válida).
5. SiPREs mantendrá la relación entre **cotización, versión, partida de origen, prefactura y CFDI**; los controles de servidor evitarán que una misma partida origine múltiples facturas de ingreso efectivas por error, también bajo concurrencia.
6. La cancelación de una factura no borra su historia ni habilita automáticamente una nueva factura de la misma partida: debe distinguirse el **estado fiscal confirmado**, las operaciones pendientes y las **facturas sustitutas** para no duplicar ingreso o liberar indebidamente partidas.
7. Las facturas independientes no tienen partidas de cotización que consumir; se rigen por DF-FIN-006 y DF-FIN-013.
8. Se conserva el precio de venta y la descripción de la partida como fuente comercial; los **impuestos y ajustes** requieren validación fiscal específica antes de timbrar (DF-FIN-017).

**Pendiente de precisión, sin revertir la opción A:** distribución de descuentos generales de la cotización y manejo de ajustes comerciales. La versión origen y el control entre versiones se rigen por DF-FIN-016.

### DF-FIN-015 — Responsables y reasignación de prefacturas

**Estado:** **Aprobada — 11 de noviembre de 2026.**

1. La **Jefatura de área autorizada** puede **reasignar una prefactura pendiente y todavía no timbrada** a otro trabajador que tenga permiso vigente de facturador. La reasignación permite continuar el trabajo cuando el responsable se ausenta, cambia de área o ya no puede atenderla.
2. La reasignación **no exige que la Jefatura edite la prefactura ni le concede permiso para timbrar o cancelar**. Ver todas las facturas tampoco equivale a poder reasignarlas: usar un permiso explícito del lado servidor.
3. Registrar un **historial inalterable** con responsable anterior, nuevo responsable, Jefatura que realizó el cambio, fecha y motivo o comentario opcional. Conservar siempre al **creador original**.
4. Tras reasignarla, la prefactura se muestra en la **bandeja del nuevo facturador responsable**, quien podrá continuar las operaciones para las que ya tenga permiso. El creador original no conserva facultad operativa automática sobre el documento, salvo que tenga un permiso independiente de consulta global.
5. **Reasignar no borra ni reinicia** el historial, versiones, envíos ni aceptación del cliente. La aceptación solo se invalida si después se cambian materialmente los datos aceptados, conforme a DF-FIN-004.
6. **No reasignar ni editar CFDI ya timbrados**: estos conservan quién los emitió, su UUID y sus documentos fiscales. Las cancelaciones y sustituciones siguen el procedimiento de DF-FIN-001.
7. Deben comprobarse **roles efectivos y permisos vigentes** antes de habilitar esta operación en Django; no concederla indiscriminadamente a todos los usuarios que puedan consultar todas las facturas.

**Pendiente técnico:** verificar los roles exactos que califican como «Jefatura de área autorizada», el permiso de reasignación y su alcance organizacional (por ejemplo, misma área o ámbito global) contra la estructura de roles real de SiPREs.

### DF-FIN-016 — Facturar únicamente la cotización vigente de su cadena de versiones

**Estado:** **Aprobada — 11 de noviembre de 2026.**

1. Para crear una prefactura desde Ventas, SiPREs debe identificar la **cotización vigente y comercialmente autorizada para facturación** dentro de su genealogía (cotización padre e hijas). No basta con elegir la de número mayor: debe comprobarse el estado real de la versión.
2. Si la cotización padre fue **cancelada o sustituida** y tiene una hija que es la versión vigente y válida, **se factura la hija**, nunca la padre cancelada. Si existen más descendientes, se toma la versión vigente válida de la cadena.
3. Si no hay ninguna versión vigente habilitada comercialmente para facturar, **no se crea prefactura desde esa cadena**. Las versiones canceladas, rechazadas, sustituidas o que todavía no estén autorizadas para facturar no pueden seleccionarse como origen de nuevas prefacturas.
4. La prefactura almacena una **instantánea** de la cotización vigente usada al crearla, y los identificadores de **cadena comercial, versión y partidas originales**. Los cambios posteriores en Ventas no sobrescriben automáticamente sus datos.
5. **Antes de timbrar** se comprueba de nuevo la vigencia del origen. Si se canceló o sustituyó la cotización usada por otra versión, una prefactura todavía no timbrada se **bloquea para emisión y queda pendiente de actualizar o regenerar** desde la nueva versión vigente; los datos y la aceptación anterior no se trasladan automáticamente. Debe volver a revisarse con el cliente conforme a DF-FIN-004.
6. Los **CFDI ya timbrados** desde una versión anterior conservan su origen, XML, UUID y estado: el cambio de versión comercial **no los cancela ni modifica automáticamente**. Una cancelación fiscal sigue DF-FIN-001.
7. Como una cadena de cotizaciones puede mantener **partidas equivalentes en distintas versiones**, se debe controlar el importe y las partidas **efectivamente facturadas a lo largo de toda la cadena**, no solo por ID de versión. No permitir duplicar una venta porque la misma partida se trasladó de padre a hija; los casos en que el contenido cambió requieren conciliación o revisión explícita.
8. La importación sigue DF-FIN-013 y DF-FIN-014: **descripciones y cantidades completas** de la versión vigente, sin dividir partidas ni alterar silenciosamente la cotización.

**Ejemplo:** `COT-100` (padre cancelada) → `COT-100-V2` (hija vigente y autorizada). Las nuevas prefacturas se generan exclusivamente desde `COT-100-V2`. Las facturas ya emitidas desde `COT-100`, si existieran, se conservan en el expediente; no se facturan de nuevo sus conceptos por el simple cambio de versión.

**Pendiente técnico (no modifica la decisión):** auditar en el código los estados reales y vínculos padre-hija de `Cotizacion`, y definir la conciliación de partidas modificadas entre versiones cuando ya existan CFDI emitidos.

### DF-FIN-017 — IVA del 16 % para el alcance inicial de Finanzas

**Estado:** **Aprobada — 11 de noviembre de 2026.** El responsable del proyecto decidió mantener el IVA al **16 %** para la facturación ordinaria de GDS contemplada en esta primera implementación.

1. Para las **partidas gravadas con la tasa general de IVA** que estén dentro del alcance inicial, SiPREs calculará **IVA trasladado al 16 %** y no ofrecerá al facturador un campo libre para elegir otros porcentajes de IVA.
2. Se calcularán y validarán importes e impuestos **por concepto**, según el esquema CFDI, utilizando aritmética decimal y reglas de redondeo aplicables; después se comprobarán subtotales, descuentos, IVA y total. No basta con multiplicar ciegamente cualquier total comercial por 1.16.
3. Si la prefactura procede de una cotización vigente de Ventas, se conservarán sus **cantidades, precios, descripciones y descuentos comerciales** según DF-FIN-013 y DF-FIN-014; se verificará si los importes capturados incluyen o no IVA, para **no sumarlo dos veces** ni alterar la cotización sin autorización.
4. **Límite legal obligatorio:** la tasa general del 16 % no debe imponerse sobre una operación que legalmente corresponda a **tasa 0 %, exenta o no objeto de IVA**, ni sobre una operación que requiera un tratamiento fiscal distinto. Esos supuestos quedan **fuera de la automatización inicial** y deben **bloquearse para timbrado con esta configuración** y remitirse a validación de Contabilidad antes de ampliar el alcance; nunca fabricar un CFDI incorrecto solo para respetar el valor fijo de la interfaz.
5. El tratamiento de **retenciones de IVA/ISR**, cuando legalmente correspondan según emisor, receptor y operación, **no queda aprobado ni descartado** por esta decisión. Debe concretarse antes de habilitar timbrado real de emisores y operaciones que las requieran.
6. En facturación independiente se aplica el mismo criterio de IVA general del 16 % para conceptos ordinarios gravados y se valida el objeto de impuesto. No se inferirá automáticamente que cualquier texto copiado desde un proveedor es gravado al 16 %.

**Límites pendientes:** auditar descuentos, inclusión/exclusión del IVA en los precios comerciales, redondeos y escenarios con retenciones; contrastar con la Contadora antes de timbrado real. Esta decisión determina el **alcance de la primera versión**, no altera la legislación del SAT.

## 3. Invariantes de arquitectura y seguridad

1. **Facturación concurrente:** evitar timbrados duplicados de la misma prefactura mediante idempotencia, validaciones transaccionales y manejo de resultados inciertos del PAC.
2. **Separación fiscal/comercial:** no llamar los flujos de registro de pagos comerciales de Ventas como efecto secundario de emitir/cancelar CFDI o crear complementos.
3. **Histórico inmutable:** conservar instantáneas del emisor, receptor, conceptos, impuestos y CFDI emitidos, con XML, UUID y acuses originales.
4. **Emisores:** facturadores autorizados eligen **libremente cualquier emisor activo**. Permiso para administrar el catálogo es independiente.
5. **Seguridad de credenciales:** certificados CSD, claves y secretos PAC no deben exponerse en repositorio, logs, HTML ni campos sin protección.
6. **Permisos en backend:** restricciones de consulta, administración y cancelación deben verificarse del lado servidor, además de la interfaz.
7. **Ambientes:** desarrollar y migrar primero en laboratorio aislado **8140**; no modificar bases ni servicios operativos de otros laboratorios o producción sin procedimiento específico.

## 4. Decisiones aún pendientes de aterrizar

| ID tentativo | Tema | Preguntas pendientes | Bloquea |
|---|---|---|---|
| DF-FIN-014 (detalle) | Descuentos y ajustes en partidas completas | Aprobado: no se permiten cantidades parciales. Pendiente: cómo distribuir descuentos de cotización y cómo documentar ajustes sin alterar la cantidad original. | Cálculos de prefactura |
| DF-FIN-015 (detalle técnico) | Alcance de Jefaturas para reasignar | Reasignación aprobada. Falta confirmar qué jefaturas reciben el permiso y si solo reasignan documentos de su área o de todo Finanzas. | Configuración de permisos |
| DF-FIN-016 (detalle técnico) | Conciliación entre versiones de cotización | Aprobado: solo versión vigente y válida; pendiente mapear estados y partidas transferidas/cambiadas con facturas anteriores. | Integridad de prefacturas |
| DF-FIN-017 (detalle) | Integración de IVA del 16 % | Tasa inicial aprobada para conceptos gravados. Pendiente: descuentos, precios con/sin IVA, retenciones cuando correspondan, redondeos y bloqueo de operaciones excluidas del alcance. | Cálculo fiscal y timbrado |
| DF-FIN-008.2 (detalle) | PUE / PPD: supuestos excepcionales | Confirmar casos de pago en el mismo mes, regularizaciones y validaciones concretas | Timbrado real |
| DF-FIN-008.3 | Anticipos comerciales y fiscales | Identificar escenarios reales con Contabilidad; anticipo ≠ parcialidad automáticamente | Automatización fiscal |
| DF-FIN-009 | Otros tipos de documentos | CFDI E, notas de crédito, arrendamiento, remisiones y su aceptación/operación | Ampliación de documentos |
| DF-FIN-010 | Series, folios y continuidad Aspel | Secuencias por RFC/tipo, folios concurrentes, separación de folio interno y UUID | Timbrado |
| DF-FIN-011 | PAC y CSD | Identificar proveedor real, contrato, API, pruebas, custodio y rotación | Timbrado real |
| DF-FIN-012 | Reportes e históricos | Alcance de exportaciones, consulta/importación de XML de Aspel | Reportes/migración histórica |
| Técnico | Roles/autoría posterior | Confirmar jefaturas con consulta global y cambios de facturador responsable | RBAC de prefacturas |
| Técnico | Estado de cancelación | Tratamiento de rechazos SAT, respuestas del receptor y sustitución | Cancelación fiscal |

> **Regla de gobierno:** ninguna fila pendiente debe asumirse como aprobada. Antes de incorporar una regla nueva al código, documentar la opción elegida, restricciones, excepciones y fecha de aprobación.

## 5. Estado de implementación (separado de las decisiones)

- **Implementado:** aplicación Django `apps/finanzas/`, permisos iniciales, dashboard integrado con WorkTabs y diseño operativo; validación visual en el laboratorio `8140`.
- **Pruebas conocidas:** ocho pruebas automatizadas aprobadas **antes del último rediseño visual**. No marcar por esto como terminadas las pruebas integrales del módulo fiscal.
- **No implementado todavía:** modelos fiscales definitivos, migraciones, asignación de pagos, prefacturación operativa, integración PAC y timbrado de CFDI.

## 6. Historial de actualizaciones

| Fecha | Cambio |
|---|---|
| 2026-11-11 | Registro inicial consolidado de DF-FIN-001 a DF-FIN-008.1 a partir de las decisiones expresas de la conversación. |
| 2026-11-11 | DF-FIN-008.1 opción B aprobada: asignación manual asistida de pagos. |
| 2026-11-11 | DF-FIN-008.2 opción A aprobada: sugerencia asistida PUE/PPD, confirmación del facturador y validaciones fiscales obligatorias; pendiente desarrollar supuestos excepcionales. |
| 2026-11-11 | DF-FIN-013 aprobada: desde cotización, importar partidas textuales sin recaptura; independiente, captura libre desde proveedores con revisión de texto. En ese momento se incorporaron DF-FIN-014 a 017 como decisiones pendientes. |
| 2026-11-11 | DF-FIN-014 opción A aprobada posteriormente: facturación por etapas solo con partidas completas de cotización, sin división de cantidades; persistir origen, evitar doble facturación y respetar cancelaciones/sustituciones. |
| 2026-11-11 | DF-FIN-015 aprobada: Jefatura de área autorizada puede reasignar prefacturas pendientes no timbradas a otro facturador autorizado, conservando autoría e historial; no adquiere por ello facultad de edición, timbrado o cancelación. |
| 2026-11-11 | DF-FIN-016 aprobada: facturar únicamente desde la cotización vigente y válida de la cadena padre-hijas; no permitir padre cancelada, bloquear timbrado de prefacturas desactualizadas, respetar CFDI históricos y evitar duplicidad entre versiones. |
| 2026-11-11 | DF-FIN-017 aprobada: IVA general fijo del 16 % para conceptos gravados del alcance inicial; sin selector libre de tasas, sin forzar 16 % en operaciones que exijan otro tratamiento fiscal; pendientes retenciones y conciliación de importes. |
| 2026-11-12 | DF-FIN-002 **ratificada** tras ampliar el levantamiento a nueve entrevistas: el facturador sigue consultando solamente las facturas propias; las jefaturas expresamente autorizadas, Dirección y Contabilidad mantienen consulta global. No se habilita consulta por área para facturadores ordinarios. |
| 2026-11-13 | DF-FIN-003 ratificada para Fase 1.3A: relación organizacional opcional muchos-a-uno desde emisores hacia `Empresa`, RFC único, configuración versionada e inmutable tras activación y defensa doble por rol efectivo exacto más facultad granular. |

**Mantenimiento:** editar este mismo documento en nuevos ciclos, preservar identificadores y registrar correcciones de decisiones sin reescribir silenciosamente su historial.
