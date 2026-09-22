# Historial de desarrollo de SiPREs

## 2026-09-21 — Decisión técnica de Almacén trasladada a Proyectos

- El resultado de disponibilidad que emite Almacén dejó de ser resuelto por
  Ventas. Proyectos consulta cada partida, acepta o rechaza alternativas,
  determina faltantes orientados a compra y confirma formalmente el resultado.
- Ventas conserva exclusivamente su responsabilidad comercial y no tiene rutas
  ni permisos para guardar decisiones técnicas.
- La preparación queda bloqueada hasta el cierre formal de Proyectos. Una
  alternativa aceptada puede prepararse; una rechazada conserva el producto
  original como pendiente de compra.
- La reapertura previa al cierre invalida la decisión anterior. Después del
  cierre o de generar preparación, la corrección normal queda bloqueada.
- Se añadieron las migraciones `almacen.0022` y `ventas.0024` con operaciones
  `RenameField` para conservar registros históricos. También se corrigieron
  vistas, permisos, navegación, asistentes y textos sin mover templates ni
  renombrar clases CSS internas.
- Después de validarlas en bases efímeras, se creó el respaldo
  `db_sipres_pre_proyectos_decisiones_20260921.sql` y se aplicaron
  `ventas.0023`, `almacen.0022` y `ventas.0024` a la base de desarrollo.
- La auditoría anterior y posterior coincidió: 45 validaciones, 35 decisiones
  no pendientes, 34 decisiones con responsable y fecha, 11 requisiciones y
  seis cierres históricos. Los valores y responsables se conservaron bajo los
  nombres de Proyectos; no se inventaron traspasos para las 22 cotizaciones
  históricas.
- Verificación: 7 pruebas específicas del flujo, 64 pruebas conjuntas de Ventas
  y Almacén y 218 pruebas generales aprobadas. `manage.py check`, la comparación
  de migraciones y `git diff --check` quedaron limpios.

## 2026-09-21 — Traspaso operativo de Ventas a Proyectos

- Se conservó el circuito comercial existente: Ventas elabora, Dirección
  autoriza, Ventas envía al cliente y registra aceptación y pago.
- Después de ese circuito, Ventas ahora entrega formalmente la cotización a
  Proyectos, con responsable y fecha; el reintento no duplica el traspaso.
- Se retiró de Ventas la acción de generar directamente la requisición.
  Proyectos dispone de una bandeja de cotizaciones aprobadas y es quien genera
  y envía la requisición a Almacén.
- No se continuó el intento parcial de alternativas: primero se corrigió el
  propietario de la requisición. La resolución de alternativas por Proyectos
  corresponde al siguiente bloque.
- Verificación: 211 pruebas aprobadas con `config.settings_test`; `check`,
  comparación de migraciones y `git diff --check` limpios. La migración
  `ventas.0023` fue creada, pero no aplicada a la base actual.

## 2026-09-18 — Espera de compras protegida en el apartado

- Se detectó y cerró un desacuerdo entre interfaz y servicio: la pantalla no
  permitía apartar partidas `PENDIENTE_MATERIAL`, pero el servicio aceptaba un
  POST directo y podía utilizar stock que Ventas había decidido no usar.
- El servicio ahora bloquea ese apartado sin modificar inventario ni estado.
  Se añadieron pruebas del servicio y del endpoint con stock disponible.
- Verificación: 209 pruebas aprobadas con `config.settings_test`, `check` y
  `git diff --check` limpios. No se ejecutaron migraciones sobre la base actual.
- No se implementó recepción de compras ni aprobación técnica de Proyectos.
  Las alternativas siguen siendo decididas por Ventas en el flujo existente;
  aceptar una alternativa prepara únicamente la cantidad cubierta reportada.

## 2026-09-18 — Protección de transiciones de Ventas y Site Survey

- Ambas entradas de creación de cotizaciones validan expediente activo, no
  cerrado/cancelado, levantamiento validado con folio y cotizador vigente.
- Crear una cotización adicional no hace retroceder un expediente avanzado.
- Repetir la revisión de un Site Survey conserva su revisión y avance. Revisar
  uno nuevo o recibirlo por API no reinicia un expediente fuera del levantamiento
  ni sobrescribe sus responsables o referencia de levantamiento.
- Repetir la generación de una requisición existente conserva su estado,
  validaciones y el estado del expediente, sin reenviarla ni duplicarla.
- Se añadieron nueve pruebas de regresión. La suite completa aprobó 207 pruebas
  con `config.settings_test` (SQLite aislado); `check` y
  `makemigrations --check --dry-run` limpios. No se modificaron migraciones ni
  datos de la base actual. Este bloque no implica el cierre del flujo completo
  Proyectos–Ventas–Almacén.

## 2026-09-17 — Cuenta automática y primer acceso de trabajadores

- El alta de RRHH crea automáticamente un `User` activo, genera un username
  normalizado y único, produce una contraseña temporal segura y vincula de forma
  consistente al usuario, `PerfilUsuarioSistema` y `Trabajador`.
- El rol se obtiene de los mapeos `Area.area_sistema` y
  `Puesto.jerarquia_sistema`. La falta de un rol válido revierte toda el alta; un
  cambio posterior de área o puesto actualiza el perfil sin reemplazar usuario,
  username ni contraseña.
- La contraseña temporal se muestra una sola vez en la pantalla de credenciales.
  `ForzarCambioPasswordMiddleware` obliga a sustituirla durante el primer acceso
  y bloquea las demás pantallas hasta completar el cambio.
- El CRUD manual de usuarios de Sistema sincroniza ambos lados de la relación al
  vincular, reasignar o desvincular trabajadores, filtra candidatos ocupados y
  valida nuevamente los conflictos en servidor.
- `recursos_humanos.0050` añadió los mapeos; `recursos_humanos.0051` normalizó
  valores históricos; `sistema.0008` incorporó la bandera de cambio obligatorio
  y completó los códigos de Cocina y Soporte técnico.
- Verificación reproducida: 127 pruebas conjuntas de Recursos Humanos, Accounts
  y Sistema aprobadas, `manage.py check` limpio y ninguna migración nueva
  detectada.
- El organigrama no se implementó en este bloque. Se acordó dejar pendiente una
  solución simple de PDF oficial por empresa, cargado por RRHH y visible desde
  Mi Espacio, sin árbol dinámico.

## 2026-09-15 — Cierre técnico de alertas Infonavit

- `recursos_humanos.0049` incorporó el calendario quincenal de descuentos para
  los días 15 y último día natural del mes, con confirmación, omisión y
  cancelación históricas.
- Las alertas se escalan de próxima a hoy y vencida, con tres días naturales de
  anticipación. Confirmar, omitir o cancelar retira inmediatamente la
  notificación correspondiente.
- Se añadió `sincronizar_infonavit`, comando idempotente que permite ejecutar la
  sincronización diariamente fuera del dashboard.
- `sistema.0007` garantiza en base de datos una sola notificación por módulo,
  modelo e identificador, incluso ante solicitudes concurrentes.
- El modelo de parcialidades rechaza estados resueltos sin responsable y fecha,
  pendientes con metadatos de gestión y omisiones sin motivo.
- Verificación: ambas migraciones aplicadas, sincronización real sin alertas
  prematuras, `manage.py check`, `git diff --check` y 109 pruebas aprobadas.

## 2026-09-15 — Primera versión operativa de Infonavit

- La migración `recursos_humanos.0048` creó expedientes de crédito y un historial
  de avisos de retención, suspensión y modificación sin eliminar los campos
  compatibles del trabajador.
- Marcar crédito Infonavit en el alta o edición abre una declaración pendiente
  de corroboración. La verificación en portal exige permiso `RRHH.autorizar` y
  conserva fecha y usuario responsable.
- Los avisos guardan documento fuente, cuota, periodicidad, distribución y
  descuento quincenal informativo. Un aviso nuevo sustituye al vigente sin
  borrarlo; una suspensión limpia el descuento actual pero conserva el historial.
- Los documentos de aviso se incorporan a la descarga ZIP del expediente sin
  duplicar el archivo.
- Se habilitaron bandeja, filtros, detalle, descarga y formularios desde el
  módulo `Prestaciones y descuentos` del sidebar.
- Verificación: migración aplicada, `manage.py check`, JavaScript válido y 98
  pruebas conjuntas aprobadas con la configuración aislada de pruebas.

## 2026-09-15 — Navegación jerárquica de Recursos Humanos

- El menú de RRHH se organizó según la jerarquía supermódulo, módulo y
  submódulo, sin cambiar las URLs ni los permisos de las pantallas existentes.
- Se añadieron módulos plegables para `Personal y expedientes`, `Documentos
  laborales`, `Control y configuración` y `Prestaciones y descuentos`.
- El estado abierto/cerrado de cada grupo se conserva en el navegador para
  reducir clics repetitivos. Dashboard y asistencia diaria permanecen como
  accesos rápidos.
- `Infonavit` se muestra como próxima fase, sin ruta ni comportamiento ficticio.
- Verificación: JavaScript válido, 19 accesos de RRHH únicos y `manage.py check`
  sin errores.

## 2026-09-14 — Resguardos colectivos integrados con bajas laborales

- La validación previa a confirmar una baja dejó de consultar únicamente
  resguardos personales y ahora incluye participaciones activas en colectivos.
- La baja se bloquea hasta registrar la salida del trabajador del colectivo; la
  interfaz identifica por separado pendientes individuales y colectivos y
  enlaza las acciones correspondientes.
- Se añadió una prueba de bloqueo y liberación después de la salida del grupo.
- Con autorización del usuario se eliminaron las 23 intenciones de renuncia de
  prueba existentes. No se alteraron trabajadores, renuncias ni bajas.
- Verificación: 52 pruebas de Recursos Humanos aprobadas y `manage.py check`
  sin errores.

## 2026-09-14 — Relación formal entre renuncia y baja

- `recursos_humanos.0043` incorporó `BajaTrabajador.renuncia_origen` como una
  relación uno a uno opcional y protegida.
- Las bajas creadas o reutilizadas al recibir una renuncia firmada conservan
  exactamente su documento de origen. Se bloquean relaciones con otro trabajador
  y una baja ya vinculada no puede apropiarse desde otra renuncia.
- La bandeja de renuncias dejó de asociar bajas por simple coincidencia del
  trabajador; el detalle de baja muestra si su origen es una renuncia formal o
  un registro manual/histórico.
- Las tres bajas históricas existentes se conservaron sin relación automática.
- La migración quedó aplicada en la base local. Verificación: 53 pruebas de
  Recursos Humanos aprobadas y `manage.py check` sin errores.

## 2026-09-14 — Seguimiento y control de intenciones de renuncia

- Se añadió una pantalla operativa para que Dirección marque una intención como
  contactada, autorizada para recepción por RRHH o descartada, y capture
  observaciones.
- `CONTACTADO` conserva abierto el mismo proceso; `DESCARTADO` lo concluye y
  exige indicar el motivo. Ambas transiciones registran responsable y fecha.
- La búsqueda de una intención abierta se realiza por trabajador, sin depender
  de que conserve el mismo usuario del sistema.
- La creación bloquea transaccionalmente al trabajador y el modelo rechaza una
  segunda intención pendiente/contactada, evitando nuevos duplicados por los
  caminos ordinarios del sistema.
- Registrar el seguimiento requiere `DIRECCION.editar`; dar luz verde a RRHH
  exige además `DIRECCION.autorizar`.

## 2026-09-14 — Luz verde de Dirección para recibir la renuncia

- Se aclaró que el empleado puede generar e imprimir libremente su renuncia
  personal sin membrete. Este hecho no confirma su decisión ni autoriza a RRHH.
- Generar el documento dejó de convertir automáticamente la intención.
- `recursos_humanos.0044` añadió `AUTORIZADO_RECEPCION_RH`. Al seleccionarlo,
  Dirección notifica a RRHH y habilita la carga del documento firmado.
- Tanto la vista como el servicio impiden recibir la renuncia o preparar la baja
  si Dirección todavía no dio luz verde.
- Al recibirla, la intención pasa a `CONVERTIDO_RENUNCIA` y continúa la baja con
  validación de resguardos.
- Si Dirección descarta el proceso, las renuncias generadas asociadas quedan
  canceladas dentro del flujo, sin eliminar sus archivos históricos.
- Migración aplicada en la base local. Verificación: 57 pruebas de Recursos
  Humanos aprobadas y `manage.py check` sin errores.

## 2026-09-14 — Cancelación trazable de bajas y desistimientos

- `recursos_humanos.0045` añadió alcance y motivo de cancelación a las bajas.
- La corrección administrativa cancela sólo el registro erróneo, conserva la
  renuncia como recibida y permite a RRHH preparar una nueva baja corregida.
- La relación con la renuncia pasó de uno a uno a varios intentos históricos de
  baja por una renuncia, sin perder el origen exacto de cada registro.
- El desistimiento cancela la baja y la renuncia, descarta la intención con su
  motivo y no modifica el estado activo del trabajador ni de su usuario.
- La corrección requiere `RRHH.editar`; cancelar todo el proceso requiere
  `DIRECCION.autorizar`.
- La interfaz muestra alcance y motivo en bajas canceladas y ofrece la acción
  “Preparar baja corregida” cuando ya no existe otra baja vigente.
- Migración aplicada en la base local. Verificación: 59 pruebas de Recursos
  Humanos aprobadas, plantillas compiladas y `manage.py check` sin errores.

## 2026-09-14 — Validación robusta de documentos de renuncia y baja

- Expediente, renuncia firmada y baja validan extensión, límite de 15 MB y
  contenido real de PDF, DOC, DOCX, JPG/JPEG y PNG.
- Se rechazan archivos vacíos, dañados o renombrados con una extensión falsa.
- La firma no puede ser futura ni anterior a la renuncia. La baja no puede
  preceder al ingreso o a su renuncia de origen y no se confirma sin documento.
- La carga de la renuncia y preparación de baja se ejecutan transaccionalmente.
- Verificación: 68 pruebas de Recursos Humanos aprobadas y `manage.py check`
  sin errores.

## 2026-09-14 — Expediente histórico posterior a la baja

- El expediente de un trabajador inactivo, dado de baja o finiquitado se
  identifica claramente como histórico y oculta las acciones operativas.
- El backend bloquea nuevas cargas documentales y nuevos resguardos sobre un
  expediente histórico, incluso si se intenta acceder directamente a la URL.
- La descarga ZIP dejó de limitarse a documentos personales. Ahora incorpora,
  cuando existen, contratos, renuncias, bajas, resguardos individuales, actas,
  constancias, comprobantes de incapacidad y documentos de vacaciones.
- Los archivos se organizan por carpetas y se acompañan de un índice que señala
  también registros cuyo archivo ya no esté disponible en almacenamiento.
- Verificación: 70 pruebas de Recursos Humanos aprobadas y `manage.py check`
  sin errores. No se requirió migración.

## 2026-09-14 — Seguimiento posterior a incapacidades

- `recursos_humanos.0046` incorpora el resultado de reincorporación, fecha
  verificada, observaciones, responsable y fecha de confirmación.
- Al día siguiente de terminar una incapacidad registrada, si el trabajador
  continúa activo, el dashboard de RH muestra una alerta pendiente.
- RH confirma si la persona se reincorporó o no. Un resultado negativo exige
  describir el seguimiento, pero no genera sanciones ni bajas automáticas.
- Una incapacidad vigente no puede confirmarse anticipadamente. Al cancelarla,
  la reincorporación pasa a `NO_APLICA`; si se cambia su periodo, la verificación
  anterior se reinicia para evitar conservar una conclusión inválida.
- Verificación: 74 pruebas de Recursos Humanos aprobadas, `manage.py check`
  limpio y migración aplicada en la base local.

## 2026-09-14 — Calendario de vacaciones en Mi espacio

- Se confirmó que el API publica el final de vacaciones con la convención
  exclusiva de FullCalendar: un periodo del 14 al 17 termina técnicamente el 18,
  de modo que el día 17 permanece incluido visualmente.
- Se retiraron las alturas fijas y el recorte de eventos que podían ocultar la
  barra azul cuando coincidía con festivos, cumpleaños u otros eventos.
- El calendario prioriza visualmente vacaciones y permite que las filas crezcan
  tanto en escritorio como en tablet y móvil.
- Se incrementó la versión de los recursos a `v=11` para invalidar caché.
- Verificación conjunta: 76 pruebas de Mi espacio y Recursos Humanos aprobadas.

## 2026-09-14 — Hojas de firmas para memorándums

- La generación de memorándums añade automáticamente hojas de constancia de
  notificación con el mismo membrete y pie de la plantilla seleccionada.
- Los firmantes se obtienen de los trabajadores activos según el alcance del
  memorándum: empresa, área, trabajador individual o todo el personal.
- Cada hoja incluye referencia, asunto, fecha, nombre, área y espacio para
  firma. Se pagina en bloques de hasta 15 personas para no invadir los logos ni
  el pie institucional.
- Se realizó verificación visual con la plantilla GDS y la verificación conjunta
  terminó con 78 pruebas aprobadas.
- `recursos_humanos.0047` añadió el folio persistente e inmutable de memorándum
  y la relación explícita uno a uno con un día no laborable.
- El folio sigue el formato `MEM-AÑO-ID`; los registros históricos se numeraron
  sin modificar sus archivos emitidos. El único memorándum existente recibió
  `MEM-2026-0001` y no quedaron registros sin folio.
- Al elegir un día no laborable activo, el formulario precarga sus fechas y el
  backend vuelve a imponerlas al guardar, valida la empresa, calcula la fecha de
  reincorporación y publica el folio en la referencia del calendario.
- El marcador `{{referencia}}` queda disponible para las plantillas Word y el
  folio también aparece en el listado, detalle y hojas de firmas.
- Verificación conjunta final: 81 pruebas aprobadas, `manage.py check` limpio y
  migración `0047` aplicada en la base local.
- El formulario dejó de presentar el contenido variable como un campo aislado:
  ahora muestra una composición tipo documento con lugar, fecha, empresa,
  destinatario, representante, periodo, texto institucional y firma.
- RH captura únicamente la decisión, motivo o indicación dentro del cuerpo
  visible. El periodo y la reincorporación se muestran alrededor y también se
  componen en el DOCX, evitando que el usuario repita texto preescrito.
- La vista previa reacciona a empresa, destinatario, área, trabajador y fechas;
  al seleccionar un día no laborable también anticipa la siguiente fecha hábil.
  Verificación conjunta de esa fase: 82 pruebas aprobadas.
- Los campos de alcance del memorándum ahora son contextuales: empresa se
  muestra para empresa, área o todo el personal; área sólo para alcance de área;
  y trabajador sólo para destinatario individual. En este último caso la
  empresa se infiere de la ficha laboral y no se solicita de nuevo.
- El backend elimina relaciones ocultas que ya no correspondan al cambiar el
  tipo de destinatario, evitando conservar simultáneamente área y trabajador.
- El destinatario dejó de repetirse dentro del cuerpo: permanece una sola vez
  antes de `PRESENTE`. El generador también distingue las plantillas que ya
  incluyen `{{periodo_memorandum}}` de aquellas que esperan el periodo dentro de
  `{{contenido}}`, por lo que la fecha no se duplica.
- Verificación con la plantilla Word real y verificación conjunta actual:
  85 pruebas aprobadas.
- El campo `asunto` se presenta al usuario como `Título o motivo del
  memorándum`. Al seleccionar un día no laborable, su nombre se propone
  automáticamente si el campo todavía está vacío, pero permanece editable.
- El asunto se imprime en mayúsculas debajo de `PRESENTE`. Si una plantilla ya
  incorpora `{{asunto}}`, el generador respeta ese marcador y no agrega una
  segunda línea.
- La vista guiada refleja el asunto mientras se escribe y las hojas de firmas
  continúan utilizándolo como identificación. La revisión renderizada confirmó
  que el membrete, cuerpo, firma y pie permanecen en una sola primera página.
- Se normalizó la puntuación de lugar y fecha para evitar combinaciones como
  `Xalapa, Ver.;`. Verificación conjunta actual: 86 pruebas aprobadas.

## 2026-09-13 — Cierre funcional de resguardos de Recursos Humanos

- Se completó el cierre de resguardos individuales con recepciones parciales y
  sucesivas, cantidades pendientes y transición automática a `CERRADO`.
- Se distinguieron artículos retornables y de desgaste por uso. El resultado
  físico, la causa, la recepción física y la responsabilidad se almacenan como
  conceptos independientes; el sistema no atribuye culpabilidad automáticamente.
- Se incorporaron resguardos colectivos por área, grupo personalizado o personal
  externo, con modalidades de uso compartido y asignación individual.
- El colectivo individual quedó definido como un lote administrativo de
  resguardos personales. Cada participante conserva su cantidad, etiqueta,
  talla, color, marca, modelo, serie, descripción y evidencia fotográfica.
- La cantidad total del lote individual se sincroniza con las asignaciones y el
  servidor rechaza diferencias antes de persistir. Los errores se presentan en
  el formulario sin generar registros parciales ni páginas de depuración.
- Se implementaron devoluciones, fin de vida, daños, extravíos, movimientos
  parciales, reposiciones enlazadas con el registro histórico, salida y
  reincorporación de participantes y cierre colectivo explícito.
- Se separaron cuatro tipos documentales y sus plantillas predeterminadas: GDS y
  OSFRA para uso compartido e individual. La selección es automática por empresa
  y modalidad.
- La generación DOCX preserva proporciones de las fotografías, compone el
  mosaico individual y relaciona las características con cada participante.
- Las migraciones `recursos_humanos.0034` a `0042` quedaron aplicadas en la base
  local de desarrollo.
- Verificación de cierre: 51 pruebas de Recursos Humanos aprobadas y
  `manage.py check` sin errores.

## 2026-09-08 — Separación de salario real y contractual

- Se renombró el dato del trabajador a salario real diario y quedó limitado al
  expediente interno de RRHH.
- Dirección puede administrar valores contractuales por vigencia sin periodos
  activos traslapados.
- Cada contrato nuevo conserva la configuración y una copia del monto aplicado;
  el salario real no se expone al generador documental.
- No se infirieron montos para contratos anteriores y se bloqueó su regeneración
  cuando no existe un dato contractual verificable.
- Se aplicaron `direccion.0002` y `recursos_humanos.0033` en la base local.
- Se registró la primera vigencia: $315.04 diarios del 01/01/2026 al
  31/12/2026, como dato proporcionado por el cliente. No se creó vigencia 2027.
- Verificación: 66 pruebas aprobadas y `manage.py check` sin incidencias.

Fecha de actualización: 2026-09-08.

## Estabilización inicial de Recursos Humanos

- Se alinearon las operaciones documentales con la jerarquía de permisos:
  consultar y descargar exige `ver`, crear exige `crear`, modificar, generar y
  cargar firmados exige `editar`, y cancelar documentos o confirmar una baja
  definitiva exige `autorizar`.
- Los botones principales de memorándums, cartas de recomendación, actas y bajas
  ahora respetan las mismas capacidades que el servidor.
- Se retiraron las definiciones duplicadas de constancias y resguardos que
  Python reemplazaba silenciosamente al cargar `views.py`.
- Se eliminaron las declaraciones repetidas de `archivo_firmado` y
  `fecha_firma` en `ContratoTrabajador`, conservando exactamente los campos que
  ya utilizaba Django; el cambio no genera migración.
- Se retiró `apps/recursos_humanos/urls copy.py`, copia obsoleta sin referencias.
- Verificación: `manage.py check`, compilación de las 57 plantillas de RRHH,
  resolución de rutas y `makemigrations --check --dry-run` correctos.
- Se unificó el cálculo de vacaciones: dashboard, captura y validación consumen
  ahora el mismo resumen de periodo, antigüedad, días utilizados y saldo.
- Los festivos y días no laborables configurados no consumen vacaciones y
  tampoco pueden ser fecha de reintegro. Se añadieron pruebas con el festivo del
  16 de septiembre dentro y después del rango solicitado.
- Se corrigió el estado inexistente `AUTORIZADA` usado por el formulario; el
  estado canónico vigente es `APROBADA`. Se conserva lectura histórica de los
  valores anteriores mientras se revisan los datos reales.
- El cálculo de aniversarios contempla ingresos registrados el 29 de febrero.
- Se consolidó el inicio del flujo de renuncia: entrar repetidamente a Mi Espacio
  ya no crea intenciones duplicadas y una renuncia existente reutiliza su
  intención original.
- Al cargar la renuncia firmada, RRHH la marca como recibida y prepara una sola
  baja laboral. El trabajador permanece activo hasta que la jefatura confirme la
  baja, no existan resguardos pendientes y llegue la fecha efectiva.
- Las observaciones funcionales entregadas para RRHH quedaron clasificadas en
  `docs/OBSERVACIONES_RRHH.md` con su estado y dependencias.

## Normalización de permisos por jerarquía

- `sistema.0006` añadió `RRHH` como área formal y se crearon sus tres roles.
- La matriz por módulo propio quedó definida como: jefe gestiona y autoriza,
  operativo captura y edita la operación, y auxiliar consulta y captura.
- El permiso `eliminar` no se concede de forma automática a las jefaturas.
- Las autorizaciones de Dirección dejaron de depender de `is_staff`.
- Todas las rutas activas de trabajadores, expedientes, plantillas, contratos,
  resguardos, constancias, nómina, IMSS/Infonavit y reportes de RRHH quedaron
  protegidas por `ver`, `crear` o `editar`, según la acción.
- Resolver cuarentenas e incidencias, cerrar un servicio, aprobar correcciones
  y aplicar una baja definitiva requieren `ALMACEN.autorizar`.
- Cambiar permisos de roles/usuarios, contraseñas o estado de una cuenta exige
  `SISTEMA.autorizar`.
- Se añadió una etiqueta reutilizable de plantillas que consulta la misma fuente
  de permisos que el servidor. Los controles críticos de Almacén, Dirección y
  Sistema se ocultan cuando el usuario no puede ejecutar la acción.
- Se agregaron pruebas de la matriz; la suite conjunta aprobó 44 pruebas.

## Inicio guiado del servicio desde Ventas

- El dashboard de Ventas inicia el asistente preguntando si es un cliente nuevo.
- Al guardar un cliente desde el asistente se abre el expediente con el cliente
  preseleccionado.
- El expediente pregunta si todavía requiere Site Survey y ya no se marca listo
  para cotizar mientras el levantamiento esté pendiente.
- El folio del expediente funciona como referencia de integración. El sistema
  externo puede enviarlo en `expediente_sipres_folio` (o el alias compatible
  `solicitud_sipres_folio`) y la API vincula automáticamente Site Survey,
  cliente y expediente.
- Al recibirlo, el expediente queda `SITE_SURVEY_EN_PROCESO`; al revisarlo pasa
  a `LISTO_PARA_COTIZAR` y entonces se habilita la cotización.
- Se corrigió la conversión de coordenadas decimales de la API, que había quedado
  inalcanzable después de incorporar la lista de instaladores.
- El alta guiada exige y crea en una sola transacción el cliente, su contacto
  principal y su dirección principal de servicio.
- Ningún expediente puede guardarse si el cliente carece de al menos un contacto
  activo o una dirección activa de tipo servicio; además exige seleccionar ambos
  registros para el trabajo concreto.
- El responsable de Ventas dejó de ser elegible: se asigna automáticamente al
  único usuario activo con rol `Ventas - Jefe de área`.
- `ventas.0022` separa `cotizador_responsable`, seleccionable únicamente entre
  usuarios activos no jefes de Ventas. La cotización se bloquea hasta asignarlo.
- Si la API recibe un `personal.cotizador_nombre` con coincidencia exacta, asigna
  automáticamente al cotizador en el expediente.

## Expediente formal para bajas de Almacén

- Se añadieron `BajaAlmacen` y `BajaAlmacenDetalle` mediante la migración
  `almacen.0018`, aplicada correctamente en la base real.
- Se sustituyó la baja directa de cuarentena por el flujo: solicitar, generar
  relación, imprimir, obtener firmas, cargar el formato y aplicar la baja.
- El formato imprimible conserva los logotipos GDS/BITS y las columnas de
  cantidad, descripción, motivo y fotografía de evidencia.
- La aplicación definitiva cierra la cuarentena y la incidencia relacionada sin
  sumar ni restar stock nuevamente.
- Se añadió la bandeja de bajas al panel y se bloquean resoluciones paralelas
  cuando una cuarentena ya pertenece a un expediente.

## Correcciones autorizadas de devoluciones

- `almacen.0021` añadió solicitudes trazables para corregir devoluciones físicas
  y reportes de pérdida.
- La persona solicitante no puede autorizar su propia corrección.
- El registro original nunca se elimina: queda marcado como anulado con fecha,
  motivo, dictamen y responsables.
- Al autorizar se revierte, según el caso, la entrada a existencias, el préstamo,
  la cuarentena y la incidencia, y se reabre la cantidad para recaptura.
- Se bloquea la corrección si la existencia ya fue comprometida, la cuarentena
  fue reintegrada o dada de baja, o la visita ya tiene conclusión técnica.
- La cancelación directa por error desde Incidencias fue sustituida por este
  expediente de autorización.
- Verificación: 33 pruebas de Almacén y 40 pruebas generales aprobadas.

## Historial de movimientos de Almacén

- Se añadió `Historial` como submódulo independiente en el sidebar de Almacén.
- El kárdex se construye desde los registros canónicos existentes y no duplica
  movimientos en una tabla adicional.
- Integra reservas, liberaciones, entregas, devoluciones, consumos, cuarentenas,
  incidencias, resoluciones, correcciones autorizadas y bajas definitivas.
- Muestra fecha, movimiento, producto, cantidad, vale, requisición, ubicación,
  responsable y detalle.
- Incluye búsqueda general, filtros por tipo, vale y rango de fechas, además de
  paginación de sólo lectura.
- Se validó contra la base real, reconstruyendo correctamente 32 eventos
  históricos existentes al momento de la prueba.

## Separación entre visita y servicio

> Estado acordado: la conclusión técnica implementada en `almacen.0020` queda
> provisional y pausada. Esos datos serán capturados por el sistema de otro
> equipo y SiPREs deberá recibirlos mediante API para habilitar las acciones de
> Almacén. La pantalla actual se conserva, pero no se seguirá ampliando como
> fuente principal.

- `almacen.0019` añadió al vale de salida el estado `VISITA_TERMINADA`, la fecha
  de cierre y el usuario que recibió la última devolución.
- Una visita se cierra sólo cuando todas las partidas entregadas tienen un
  destino documentado: devolución, consumo, cuarentena o pérdida.
- Una devolución parcial conserva la tarjeta como `Visita en campo`.
- Cerrar la visita no cambia el estado del expediente de servicio; el mismo
  expediente puede originar posteriormente nuevas cotizaciones, requisiciones,
  preparaciones, vales y visitas.
- Los vales históricos se reconocen en pantalla por sus cantidades resueltas,
  sin reclasificarlos masivamente en la base de datos.
- `almacen.0020` añadió la conclusión técnica de la visita con dos resultados:
  `REQUIERE_OTRA_VISITA` y `TRABAJO_CONCLUIDO`.
- Si requiere otra visita, los pendientes son obligatorios y se ofrece crear una
  nueva cotización dentro del mismo expediente; ésta seguirá después su flujo
  normal hasta producir una nueva requisición y un nuevo vale.
- Si el trabajo concluyó, la evidencia final es obligatoria. El cierre completo
  del servicio exige que todas las visitas estén concluidas y que no existan
  materiales pendientes, cuarentenas o incidencias abiertas.

## Normalización inicial

- Se confirmó como repositorio oficial `/home/danielodev/Proyectos/sipres`.
- Se tomó `db_sipres` como base real y se evitó utilizar esquemas SQL de otros proyectos.
- Se añadió configuración de pruebas aislada y cobertura para los cambios críticos.
- Se incorporó el permiso explícito `puede_enviar` mediante `sistema.0005`.
- Se reforzaron existencias y reservas mediante restricciones de base en `almacen.0011`.

## Reservas y preparación

- Se implementó reserva por existencia y ubicación física.
- La ubicación predeterminada tiene prioridad y el faltante se distribuye de forma determinista.
- Se soportan reservas completas y parciales, liberación con historial e idempotencia.
- La preparación solo puede cerrarse cuando todas las partidas operativas están completamente apartadas.
- El cierre deja la preparación en `LISTA_ENTREGA` sin descontar inventario.

## Entrega y vale de salida

- Se integró el trabajo adelantado que creó vale, detalles históricos y préstamos retornables (`almacen.0012`).
- Se separó generación del vale de la confirmación de entrega.
- Generar, imprimir o reimprimir no descuenta existencias.
- La confirmación consume reservas, descuenta inventario una vez y crea préstamos retornables.
- Se añadieron estados del vale, instaladores y evidencias en `almacen.0013`.
- El vale histórico `VS-00000003` se conservó como entregado.
- Se exige fotografía del material en conjunto y vale firmado.
- Si existen retornables también se exige evidencia de herramientas y condición de salida.

## Formato impreso

- Se reutilizó la plantilla histórica de Almacén en tamaño carta.
- Se integraron los logos `logo_gds.png` a la izquierda y `logo_bits.png` a la derecha.
- La columna `Cantidad Cotizada` se sustituyó por `Imagen`.
- La última columna quedó como `Observaciones / condición de salida`.
- Se conservaron cantidad entregada y cantidad regresada.
- Se añadieron espacios de firma para Almacén e instaladores.
- Se corrigió el salto que producía una segunda hoja vacía.
- La imagen usa primero `ProductoAlmacen.imagen` y después la imagen de catálogo/manual de cotización.

## Instaladores desde Site Survey

- Se confirmó que un instalador corresponde al rol `Técnico`: área `Técnicos` y puesto `Operativo de área`.
- La API acepta `personal.instaladores` y conserva compatibilidad con `personal.tecnico_nombre`.
- Las asignaciones se relacionan formalmente con trabajadores mediante `ventas.0021`.
- La coincidencia por nombre solo se acepta cuando es exacta e inequívoca.
- Los nombres no resueltos quedan pendientes de vinculación con RH.
- Ventas puede conciliar una asignación pendiente desde el detalle del Site Survey.
- Almacén ya no selecciona instaladores; el vale copia los asignados al servicio.

## Devoluciones y asistente de Almacén

- `almacen.0014` añadió devoluciones y sus detalles.
- Se permiten devoluciones parciales de material revisado en buen estado.
- La cantidad aceptada se reintegra a la existencia de origen.
- Los préstamos retornables pasan a devolución parcial o devuelto.
- La operación usa transacción, bloqueo de filas y clave de idempotencia.
- La pantalla muestra imagen, entregado, devuelto, pendiente y cantidad a recibir.
- El dashboard y las tarjetas ahora ofrecen acciones según el estado real:
  continuar preparación, generar vale, completar evidencias, reimprimir o registrar devolución.
- Se corrigió una etiqueta Django mal formada en el asistente de Almacén.
- `almacen.0015` añadió evidencia de regreso, cuarentena e incidencias para
  material dañado, incompleto o perdido.
- `almacen.0016` añadió `CONSUMIDO` para cerrar materiales utilizados en sitio
  sin reintegrarlos al inventario ni generar una incidencia.
- `almacen.0017` añadió responsable y dictamen de resolución. El dashboard ya
  ofrece bandejas de cuarentena e incidencias: reparación conserva el material
  fuera del stock, reintegración suma una sola vez y baja no aumenta inventario.
- Los consumibles pueden regresar sin usar (`BUENO`) o quedar resueltos como
  utilizados; `PERDIDO` continúa reservado para herramientas retornables.
- Se corrigieron los accesos a la orden de preparación y el regreso desde el
  vale impreso hacia la captura de evidencias.

## Verificación

- Suite general aprobada: 40 pruebas.
- Suite específica de Almacén aprobada: 33 pruebas.
- `manage.py check` sin errores.
- Migraciones vigentes en la base real: Sistema `0005`, Ventas `0021` y Almacén `0021`.

## Expedientes y directorio de Recursos Humanos (2026-09-08)

- `recursos_humanos.0031` incorpora la fotografía opcional del trabajador.
- Las cargas documentales aceptan PDF, Word, JPG o PNG, rechazan archivos
  vacíos y limitan cada archivo a 15 MB.
- Los documentos base se reemplazan transaccionalmente: sólo queda una versión
  activa por trabajador y tipo, conservando las anteriores como historial.
- El expediente permite descargar todos sus documentos activos en ZIP, con un
  índice que identifica los archivos incluidos o ausentes del almacenamiento.
- Trabajadores incluye filtros del servidor por texto, sexo, empresa, área,
  puesto y estado, además de una consulta separada para bajas.
- Se agregó exportación Excel de la lista filtrada; excluye salarios e
  identificadores fiscales para reducir exposición innecesaria.
- Un alta nueva siempre inicia activa, con estado `REGISTRADO` y sin fecha de
  baja; esos controles sólo se muestran durante la edición.
- La migración `recursos_humanos.0031` quedó aplicada en la base real local.

## Separación de plantillas GDS y OSFRA (2026-09-08)

- `recursos_humanos.0032` hizo obligatoria la empresa de cada plantilla y asignó
  las nueve plantillas existentes a GDS.
- Cada generador documental busca ahora una plantilla activa del tipo requerido
  y de la empresa correspondiente; una plantilla explícita de otra empresa se
  rechaza.
- La plantilla predeterminada se controla por combinación empresa/tipo, no de
  manera global.
- Contratos, constancias y resguardos dejaron de insertar datos GDS fijos y usan
  razón social, RFC, domicilio, lugar de firma y representante registrados en
  Dirección. Vacaciones usa también el representante de la empresa.
- El catálogo muestra y filtra por empresa. El formulario exige seleccionar la
  empresa propietaria de la plantilla.
- Los seis DOCX fuente de OSFRA se conservaron sin modificación y se convirtieron
  en plantillas independientes para renuncia voluntaria, constancia laboral,
  vacaciones, acta administrativa, contrato anual y contrato de prueba de 30 días.
- Las seis plantillas OSFRA quedaron activas y predeterminadas para su combinación
  empresa/tipo. Se eliminaron datos personales y resaltados del ejemplo, se
  validaron sus marcadores y se probaron con los generadores reales.
- Contratos, constancias, renuncias y actas normalizan en mayúsculas los valores
  insertados. Los reemplazos directos conservan el formato del marcador cuando
  Word no lo ha dividido entre varios runs.
- El salario contractual también se expresa automáticamente en letras; para
  $315.04 genera `TRESCIENTOS QUINCE PESOS 04/100 M.N.`.
- El 2026-09-10 se recibieron los seis formatos definitivos elaborados por el
  usuario. Se normalizaron sus marcadores, se corrigió el marcador CURP del
  contrato de prueba y se evitó una segunda hoja vacía en el acta con datos
  largos. Las nuevas versiones quedaron predeterminadas; las anteriores se
  desactivaron sin borrar sus registros ni archivos.
- Se detectaron y conservaron dos asociaciones históricas previas incompatibles:
  contrato `15` y constancia `11`, ambos de OSFRA pero generados con plantilla
  GDS. No se alteraron documentos ya emitidos.

## Respaldos relevantes

- `db_sipres_pre_migraciones_20260903_114818.sql`
- `db_sipres_pre_vales_evidencia_20260903.sql`
- `db_sipres_pre_instaladores_sitesurvey_20260903.sql`
- `db_sipres_pre_devoluciones_20260903.sql`

Los respaldos permanecen fuera del repositorio en `/home/danielodev/Descargas/`.
# Visitas sucesivas dentro del mismo servicio

- Se reemplazó la relación única requisición-preparación por preparaciones
  numeradas por visita, conservando todos los registros históricos como visita 1.
- Se mantuvo una relación uno-a-uno entre preparación y vale.
- Proyectos puede preparar la siguiente visita después de una conclusión
  `REQUIERE_OTRA_VISITA`, sin volver por Ventas ni crear otro Site Survey,
  expediente, cotización o requisición.
- Cada visita genera reservas, vale, evidencias y devoluciones independientes.
- La clasificación existente `COTIZACION`, `EXTRA` y `HERRAMIENTA` conserva la
  trazabilidad frente al material originalmente previsto.
- Migración: `almacen.0023_visitas_sucesivas`.
- Se separó el cierre logístico de Almacén de la definición operativa de
  Proyectos. Después de recibir sobrantes y herramientas, Almacén queda en espera;
  Proyectos decide si requiere otra visita o si el servicio concluyó.
- Se retiró de SiPREs la obligación de capturar reporte técnico y evidencia final;
  dichos datos pertenecen al sistema externo responsable de la operación.
