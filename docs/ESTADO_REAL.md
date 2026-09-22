# Estado real de SiPREs

Fecha de corte: 2026-09-21.

## Fuentes canónicas

- Repositorio oficial: `/home/danielodev/Proyectos/sipres`.
- Base real de referencia: `db_sipres`, MariaDB 10.11.
- Los respaldos SQL no deben versionarse; `.gitignore` excluye `*.sql` y `*.dump`.
- La implementación observable en código y migraciones prevalece sobre documentos históricos.

## Estado por área

| Área | Estado real |
|---|---|
| Accounts | Login y logout funcionales; las cuentas generadas para trabajadores exigen sustituir la contraseña temporal en el primer acceso antes de abrir cualquier otra pantalla. |
| Sistema/Usuarios | CRUD, roles y permisos funcionales; matriz jerárquica normalizada, acciones sensibles protegidas con `autorizar` y sincronización bidireccional entre usuario, perfil y trabajador. |
| Dashboard general | Prototipo estático. |
| RRHH | Funcionalidad amplia; sus rutas activas exigen permisos jerárquicos y existen roles formales de jefe, operativo y auxiliar. Se retiraron duplicaciones, se unificó el motor de vacaciones con exclusión de festivos, quedó cerrado el flujo funcional de resguardos individuales y colectivos y el alta crea automáticamente la cuenta del trabajador. Persisten pendientes funcionales descritos en `PENDIENTES.md`; esto no implica que RRHH esté terminado. |
| Mi Espacio | Funcional; las intenciones abiertas de renuncia ya no se duplican. El acceso al organigrama oficial por empresa continúa pendiente. |
| Dirección | Funcional; el acceso y las bandejas de autorización usan permisos de módulo, sin la excepción temporal `staff/superuser`. |
| Ventas | Avanzado; conserva el circuito comercial hasta aceptación y condición de pago, y entrega formalmente la cotización aprobada a Proyectos. Ya no genera la requisición operativa ni decide sustituciones técnicas de Almacén. |
| Almacén | Validación, envío del resultado a Proyectos, reservas, vale, evidencias, entrega, devolución, cuarentena, incidencias y bajas formales funcionales. La preparación exige el cierre técnico de Proyectos. La conclusión técnica permanece provisional a la espera de una API externa. |
| Reglamento | Funcional. |
| Auditoría/Catálogos/Notificaciones | Apps base sin dominio propio; notificaciones reales viven en Sistema y SAT en Ventas. |
| Proyectos | Opera dentro de la app Ventas: recibe cotizaciones comercialmente aprobadas, genera la requisición y decide técnicamente los resultados y alternativas de Almacén. No existe todavía una app Django independiente. |
| Compras/Finanzas/Licitaciones/Mesa | Sin app Django funcional. |

## Base real

- El conteo histórico de 83 tablas correspondía al corte previo a los modelos
  de cierre y resguardo colectivo. No se conserva aquí una cifra fija que pueda
  quedar obsoleta con nuevas migraciones.
- El esquema local de desarrollo coincide con los modelos y migraciones
  existentes según la última validación con la base local. Las migraciones más
  recientes de este bloque son `recursos_humanos.0051` y `sistema.0008`.
- Migraciones aplicadas a la base de desarrollo al corte: Almacén `0022`, Ventas `0024`,
  RRHH `0051`, Reglamento `0005`, Sistema `0008` y Dirección `0002`.
- `ventas.0023` formaliza el traspaso a Proyectos. `almacen.0022` y
  `ventas.0024` trasladan la revisión técnica de Ventas a Proyectos mediante
  renombres que conservan los datos históricos. Las tres están aplicadas.
- `sistema.0006` formalizó `RRHH` como área de roles. La matriz base quedó:
  jefe `ver/crear/editar/autorizar/enviar`, operativo `ver/crear/editar` y
  auxiliar `ver/crear`; no se concede eliminación automáticamente.
- `sistema.0005` se aplicó el 2026-09-03 y añadió el permiso `puede_enviar`, conservando en Ventas el acceso de quienes ya podían editar.
- `almacen.0011` se aplicó el 2026-09-03 y añadió cinco restricciones de integridad para existencias y reservas.
- Respaldo previo al cambio: `/home/danielodev/Descargas/db_sipres_pre_migraciones_20260903_114818.sql`.
- SHA-256 del respaldo: `21e670a602b760b96e037e4cdce3a0db85be7590cd1fc4eadf90326aab7bc5d8`.
- `almacen.0013` se aplicó el 2026-09-03 y añadió estados del vale, instaladores y evidencias; conservó `VS-00000003` como entregado.
- `ventas.0021` se aplicó el 2026-09-03 y formalizó los instaladores asignados
  desde el Site Survey. El vale los copia automáticamente y Almacén ya no los elige.
- `almacen.0014` se aplicó el 2026-09-03 y habilitó devoluciones parciales,
  reintegro transaccional e idempotente y actualización de préstamos retornables.
- `almacen.0015` incorporó evidencia de regreso, cuarentena e incidencias.
- `almacen.0016` permite resolver consumibles utilizados en sitio sin regreso,
  reintegro de inventario ni incidencia.
- `almacen.0017` habilita resolución trazable de cuarentenas e incidencias y
  acciones operativas de reparación, reintegración, resolución o cancelación.
- `almacen.0018` implementa el expediente formal de baja: solicitud desde
  cuarentena, relación imprimible con fotografías, carga obligatoria del formato
  firmado y aplicación definitiva. La baja directa quedó bloqueada y el cierre
  no altera otra vez el inventario.
- `almacen.0019` separa el cierre de cada visita del cierre del servicio. El vale
  pasa a `VISITA_TERMINADA` cuando todas sus partidas fueron resueltas, sin cerrar
  el expediente comercial, que puede contener visitas posteriores.
- `almacen.0020` registra la conclusión técnica, los pendientes y la evidencia
  final de cada visita. Sólo permite cerrar el servicio cuando todas sus visitas
  y controles de Almacén están resueltos.
- Decisión posterior: la conclusión técnica no pertenece operativamente a
  SiPREs. La pantalla de `almacen.0020` se conserva sin ampliarla, pero queda
  pendiente sustituir su captura manual por datos recibidos desde la API del
  sistema responsable de las visitas.
- `almacen.0021` implementa correcciones autorizadas de devoluciones. Conserva
  la captura original, exige solicitante y autorizador distintos, registra el
  dictamen, realiza el contramovimiento y reabre la cantidad para recaptura.
- El sidebar de Almacén incluye el submódulo `Historial`, que reconstruye en
  lectura el kárdex operativo desde reservas, entregas, devoluciones, consumo,
  cuarentenas, incidencias, correcciones y bajas. Permite buscar y filtrar por
  movimiento, vale y periodo sin duplicar datos en otra tabla.
- El dashboard de Almacén calcula el estado operativo real y ofrece accesos
  directos para continuar preparación, reimprimir vale o registrar devolución.
- La pantalla de devolución muestra la imagen del material/herramienta usando
  la imagen de Almacén y, como respaldo, la imagen de catálogo o cotización.
- Respaldo previo: `/home/danielodev/Descargas/db_sipres_pre_vales_evidencia_20260903.sql` (`60b732a55f0048c926eb902af3417597e8f8159d3ca0c1cae9e6979ad42f3525`).
- En este esquema los instaladores corresponden al rol especial `Técnico`:
  área `Técnicos` + puesto `Operativo de área`.

## Prioridad vigente

1. Validar manualmente el circuito completo Proyectos → Almacén → Proyectos.
2. Diseñar requisiciones de compra por faltante de servicio y reabastecimiento.
3. Definir el contrato de la API externa de conclusiones antes de continuar ese flujo.

## Flujo real de Almacén implementado

```text
Cotización autorizada por Dirección, aceptada por el cliente y habilitada por pago
→ traspaso formal de Ventas a Proyectos
→ requisición operativa generada por Proyectos
→ validación de disponibilidad
→ resultado enviado por Almacén a Proyectos
→ decisión técnica y cierre formal de Proyectos
→ preparación física
→ reserva por ubicación
→ cierre de preparación
→ instaladores tomados del Site Survey
→ generación e impresión del vale sin descuento
→ fotografía del conjunto y herramientas
→ carga del vale firmado
→ confirmación de entrega y descuento
→ resolución del regreso por condición o consumo
→ reintegro, cuarentena o incidencia según corresponda
```

La generación, impresión y reimpresión del vale no modifican inventario. La
salida se registra únicamente al confirmar la entrega con evidencias completas.

## Fuera de alcance inmediato

- Crear nuevas apps de Compras o Finanzas.
- Refactorizar módulos cerrados de forma amplia.
- Cambiar la navegación por pestañas, `?embed=1` o `base_embed.html`.
- Importar respaldos SQL sobre una base sin procedimiento de respaldo y validación.

## Salario real y salario contractual (2026-09-08)

- El expediente del trabajador conserva `salario_real_diario` como dato interno
  y valida que sea mayor que cero.
- Dirección administra montos contractuales con vigencia, referencia,
  observaciones y estado activo. No se permiten periodos activos traslapados.
- Cada contrato nuevo obtiene el valor aplicable a su fecha de inicio y guarda
  una copia histórica; una modificación futura no altera el monto ya aplicado.
- El salario real no se entrega al generador del documento contractual.
- Dirección registró $315.04 diarios para la vigencia del 01/01/2026 al
  31/12/2026, conforme al dato proporcionado por el cliente. No existe todavía
  una vigencia 2027 y el flujo bloqueará contratos que comiencen ese año hasta
  que Dirección capture el nuevo valor aprobado.
- Los contratos anteriores se conservan sin inventar un monto: se muestran como
  históricos sin dato verificable y no pueden regenerarse hasta regularizarlos.

## Plantillas documentales OSFRA (2026-09-08)

- OSFRA cuenta con plantillas activas y predeterminadas para renuncia voluntaria,
  constancia laboral, solicitud de vacaciones, acta administrativa, contrato por
  un año y contrato de prueba de 30 días.
- Los archivos fuente permanecen intactos. Las versiones instaladas sustituyen
  los datos de ejemplo por marcadores, eliminan resaltados de revisión y conservan
  logotipos, encabezados, pies y redacción de origen.
- Los seis formatos se renderizaron página por página y se probaron con valores
  representativos; contratos y constancia también pasaron por `docxtpl`, el motor
  usado por SiPREs.
- Los datos variables se generan en mayúsculas y los marcadores configurados en
  negritas conservan ese estilo. El salario contractual se genera tanto en número
  como en letras.
- Verificación al cierre: 77 pruebas correctas, `manage.py check` sin errores y
  ninguna migración nueva detectada.
- El 2026-09-10 se instalaron como predeterminados los formatos definitivos con
  membrete entregados por el usuario. Las primeras conversiones OSFRA permanecen
  inactivas como historial; no fueron eliminadas.

## Resguardos de Recursos Humanos (2026-09-13)

- El flujo individual admite cierres parciales y sucesivos, separando resultado
  físico, causa, recepción física y responsabilidad. Contempla devolución, fin
  de vida por uso, daño y extravío, con evidencias según la condición.
- Las cantidades resueltas nunca pueden superar lo entregado. Un resguardo
  individual pasa a `CERRADO` cuando todas sus partidas quedan resueltas.
- Los resguardos colectivos admiten grupos por área, grupos personalizados y
  personal externo, con modalidad de uso compartido o asignación individual.
- En uso compartido existe un artículo común para el grupo. En asignación
  individual, el colectivo funciona como lote administrativo: cada participante
  conserva cantidad, identificador, talla, color, marca, modelo, serie,
  descripción y fotografía propias.
- Se soportan movimientos parciales, reposiciones históricas sin reactivar la
  asignación anterior, salida y reincorporación de participantes y cierre global
  explícito del colectivo.
- Existen cuatro plantillas predeterminadas independientes: GDS compartido, GDS
  individual, OSFRA compartido y OSFRA individual. La selección se realiza por
  empresa y modalidad.
- La generación individual vincula las características con cada receptor y
  compone las fotografías sin modificar los archivos fuente entregados.
- Las migraciones `0034` a `0042` formalizan cierres, colectivos, movimientos,
  reposiciones, modalidad y separación de plantillas. Están aplicadas en la base
  local utilizada durante el desarrollo.
- Verificación final: 51 pruebas de Recursos Humanos aprobadas y
  `manage.py check` sin incidencias.

## Renuncias y bajas: primer refuerzo (2026-09-14)

- La confirmación de una baja revisa tanto los resguardos individuales como las
  participaciones activas en resguardos colectivos.
- Una participación colectiva activa bloquea la baja hasta que se registre la
  salida del participante. La pantalla muestra por separado ambos tipos de
  pendiente y ofrece accesos al colectivo y a la operación de salida.
- Se eliminaron 23 intenciones de renuncia identificadas por el usuario como
  datos exclusivamente de prueba. No se eliminaron trabajadores, renuncias ni
  bajas laborales.
- Verificación: 52 pruebas de Recursos Humanos aprobadas y `manage.py check`
  sin incidencias.
- `recursos_humanos.0043` añadió la relación uno a uno opcional entre una baja
  y la renuncia que la originó. Las nuevas bajas preparadas desde una renuncia
  se vinculan automáticamente y se rechazan cruces entre trabajadores.
- Las tres bajas históricas existentes permanecen explícitamente sin vínculo,
  porque no existe evidencia suficiente para asociarlas automáticamente.
- La consulta de renuncias dejó de inferir bajas por trabajador y utiliza la
  relación formal. Verificación posterior: 53 pruebas aprobadas.
- Dirección registra el seguimiento de una intención abierta como `CONTACTADO`,
  `AUTORIZADO_RECEPCION_RH` o `DESCARTADO`. El descarte exige una justificación
  y las acciones conservan responsable y fecha de atención.
- Mientras una intención esté pendiente o contactada se reutiliza el mismo
  registro aunque cambie el usuario asociado al trabajador. El servicio bloquea
  al trabajador durante la consulta/creación y el modelo rechaza duplicados
  abiertos en operaciones ordinarias.
- Verificación posterior del flujo: 56 pruebas de Recursos Humanos aprobadas.
- El trabajador puede generar e imprimir su documento personal sin membrete
  antes de la decisión de Dirección; generar el archivo no constituye una
  autorización ni cambia el estado de la intención.
- Sólo una persona con `DIRECCION.autorizar` puede dar luz verde. Esto notifica a
  RRHH y habilita la recepción/carga del documento firmado. Sin esa autorización
  el backend y la interfaz bloquean el inicio de la baja.
- `recursos_humanos.0044` formalizó el nuevo estado. Verificación final de esta
  fase: 57 pruebas aprobadas y `manage.py check` sin incidencias.
- `recursos_humanos.0045` separó dos alcances de cancelación: corrección
  administrativa y desistimiento de la renuncia. Ambos exigen motivo y conservan
  responsable, fecha y documentos históricos.
- Una corrección cancela únicamente el intento de baja y permite que RRHH prepare
  otro registro enlazado con la misma renuncia. Por ello una renuncia puede tener
  varias bajas históricas, aunque sólo una puede permanecer vigente.
- Un desistimiento cancela baja y renuncia, descarta la intención y conserva
  activos al trabajador y su usuario. Esta acción exige autorización de Dirección.
- Verificación posterior: 59 pruebas de Recursos Humanos aprobadas.
- Los documentos de expediente, renuncia firmada y baja se validan por tamaño,
  extensión y contenido real; se rechazan archivos falsos o dañados.
- La recepción de renuncias valida la cronología de la firma. La confirmación
  de bajas exige documento formal y fechas coherentes con ingreso y renuncia.
- Verificación actual: 68 pruebas de Recursos Humanos aprobadas y
  `manage.py check` sin incidencias.
- Al confirmar una baja, el expediente permanece disponible como histórico de
  solo consulta. Se bloquean nuevas cargas y asignaciones de resguardo, pero se
  conserva el acceso a toda la trazabilidad existente.
- El ZIP integral incluye documentos personales, contratos, renuncias, bajas,
  resguardos individuales, actas, constancias, incapacidades y vacaciones.
- Verificación posterior: 70 pruebas de Recursos Humanos aprobadas.
- Las incapacidades vencidas de trabajadores activos generan una alerta de
  verificación. RH registra reincorporación o ausencia, con fecha, observaciones
  y usuario responsable, sin que SiPREs determine automáticamente una sanción.
- La migración vigente de Recursos Humanos es `0046`; verificación actual:
  74 pruebas aprobadas y `manage.py check` sin incidencias.
- El calendario personal muestra completo el rango aprobado de vacaciones,
  incluido su último día, y ya no recorta la barra al coincidir con otros
  eventos. Verificación conjunta actual: 76 pruebas aprobadas.
- La generación de memorándums incorpora hojas de firmas con nombre, área y
  espacio para firma de cada trabajador activo comprendido por el destinatario.
  El membrete y el pie provienen de la misma plantilla empresarial y se repiten
  en cada página; no requiere una plantilla separada para el anexo.
- Verificación visual realizada con la plantilla GDS y verificación conjunta
  previa: 78 pruebas aprobadas.
- Los memorándums tienen folio persistente `MEM-AÑO-ID` y pueden vincularse de
  forma explícita con un día no laborable. El periodo se precarga y valida desde
  ese registro, y el calendario recibe automáticamente la referencia formal.
- La migración vigente de Recursos Humanos es `0047`; está aplicada en la base
  local.
- La captura de memorándums muestra el texto institucional completo alrededor
  del único campo variable. La generación añade automáticamente el periodo y la
  fecha de reincorporación, de modo que RH no necesita duplicarlos en su texto.
- Los selectores del alcance son condicionales y el destinatario se imprime una
  sola vez. Para un trabajador específico la empresa se obtiene de su registro;
  los campos que no corresponden al alcance elegido se limpian en el backend.
- El generador evita repetir el periodo tanto en plantillas que ya contienen su
  marcador como en las que sólo contienen el texto variable.
- El título o motivo se imprime como `ASUNTO` debajo de `PRESENTE`, se muestra en
  la composición guiada y puede precargarse desde el día no laborable. Las
  plantillas que ya declaren `{{asunto}}` no reciben una línea duplicada.
- Verificación conjunta actual: 86 pruebas aprobadas.
- La navegación lateral de RRHH ya está agrupada en cuatro módulos plegables:
  personal y expedientes, documentos laborales, control y configuración, y
  prestaciones y descuentos. Las URLs y permisos previos no cambiaron.
- Infonavit ya tiene una primera versión operativa dentro de prestaciones y
  descuentos. La declaración nace desde el trabajador, requiere verificación
  explícita en el portal y después admite avisos históricos con documento,
  cuota, periodicidad y descuento quincenal informativo.
- SiPREs no aplica descuentos ni sustituye Infonavit, SUA o nómina. La migración
  vigente de Recursos Humanos es `0049` y está aplicada en la base local.
- El calendario de descuentos está vigente mediante `recursos_humanos.0049` y
  las referencias únicas de notificación mediante `sistema.0007`. El comando
  idempotente `python manage.py sincronizar_infonavit` queda disponible para su
  programación diaria en el ambiente donde se despliegue SiPREs.
- Confirmaciones, omisiones y cancelaciones desactivan su alerta inmediatamente;
  el dashboard conserva una sincronización adicional como mecanismo de respaldo.

## Cuentas automáticas de trabajadores (2026-09-17)

- El alta de un trabajador en RRHH crea su cuenta dentro de la misma transacción.
  El formulario no permite seleccionar manualmente un usuario y la vista fuerza
  el estado laboral inicial `REGISTRADO`, activo y sin fecha de baja.
- El nombre de usuario se compone con el primer nombre y el apellido paterno,
  normalizados sin acentos ni caracteres especiales. Los duplicados reciben un
  consecutivo a partir de `2`.
- Se genera una contraseña temporal aleatoria de al menos 12 caracteres, con
  minúscula, mayúscula, número y carácter especial. Django almacena únicamente
  su hash; el valor temporal se entrega una sola vez en la pantalla posterior al
  alta, que permite copiarlo o imprimirlo.
- La creación enlaza de forma consistente `Trabajador.usuario`,
  `PerfilUsuarioSistema.trabajador` y el `User`. Una cuenta existente bloquea un
  segundo alta de usuario para el mismo trabajador.
- El rol activo se resuelve mediante `Area.area_sistema` y
  `Puesto.jerarquia_sistema`. Si falta el mapeo o la combinación no tiene un rol
  válido, la transacción completa se revierte. Al editar área o puesto se conserva
  el mismo usuario, username y contraseña, y sólo se sincronizan rol y estado del
  perfil.
- El CRUD manual de Sistema también mantiene ambas relaciones: puede vincular,
  reasignar o desvincular un trabajador, excluye candidatos ocupados y vuelve a
  validar la integridad ante un POST manipulado.
- `PerfilUsuarioSistema.debe_cambiar_password` obliga a las cuentas automáticas a
  definir una contraseña personal en el primer acceso. El middleware permite
  únicamente esa pantalla, cierre de sesión y recursos estáticos/media hasta
  concluir el cambio; después conserva la sesión y desactiva la contraseña
  temporal.
- `recursos_humanos.0050`, `recursos_humanos.0051` y `sistema.0008` formalizan
  los mapeos, normalizan datos históricos, agregan Cocina/Soporte técnico y crean
  la bandera del primer acceso. No deben reescribirse porque ya forman parte del
  historial de migraciones.
- Verificación reproducida el 2026-09-17 con configuración aislada: 127 pruebas
  de Recursos Humanos, Accounts y Sistema aprobadas; `manage.py check` sin
  incidencias y `makemigrations --check --dry-run` sin cambios detectados.

## Organigrama

- No existe todavía implementación en modelos, vistas, URLs ni plantillas.
- El alcance acordado ya no es un árbol dinámico ni un CRUD jerárquico. Cada
  empresa tendrá un PDF oficial que RRHH podrá subir o reemplazar; desde Mi
  Espacio, el botón `Ver organigrama` deberá mostrar el PDF correspondiente a la
  empresa del trabajador.
# Actualización: visitas sucesivas del mismo servicio

- Una requisición operativa admite múltiples preparaciones numeradas sin crear
  otro expediente, Site Survey, cotización o requisición.
- Cada preparación representa una visita y conserva un único vale de salida.
- `REQUIERE_OTRA_VISITA` habilita a Proyectos para solicitar consumibles o
  herramientas adicionales; Almacén recibe la nueva preparación y ejecuta el
  flujo normal de reserva, vale, entrega y devolución.
- Almacén termina su responsabilidad al resolver la devolución de la visita.
  Proyectos registra después la definición operativa, sin capturar en SiPREs el
  reporte técnico ni su evidencia. Si marca `TRABAJO_CONCLUIDO`, el servicio se
  cierra; si marca `REQUIERE_OTRA_VISITA`, se habilita la preparación siguiente.
- Los consumibles adicionales se guardan con origen `EXTRA` y las herramientas
  retornables con origen `HERRAMIENTA`. El vale conserva ese origen como
  snapshot para calcular posteriormente el consumo extra visible para Ventas.
- La migración aplicada es `almacen.0023_visitas_sucesivas`.
