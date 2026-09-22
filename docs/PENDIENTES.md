# Pendientes vigentes de SiPREs

Fecha de actualización: 2026-09-21.

## Proyectos → Ventas → Almacén

- El circuito comercial y el traspaso formal Ventas → Proyectos están
  implementados. Proyectos genera la requisición operativa y es el único que
  decide técnicamente las alternativas de Almacén.
- Las migraciones `ventas.0023`, `almacen.0022` y `ventas.0024` ya fueron
  aplicadas a la base de desarrollo después de respaldar y comparar los datos
  de auditoría anteriores y posteriores, sin pérdida de registros.
- Falta una validación manual integral con usuarios reales de los tres módulos:
  producto exacto, parcial, alternativa aceptada, alternativa rechazada y falta
  total. Las pruebas automatizadas ya cubren permisos, cierre, preparación,
  idempotencia y reapertura.
- El siguiente bloque funcional es Compras: requisiciones originadas por
  faltantes de servicio y por reabastecimiento. Antes conviene completar una
  prueba manual integral del flujo recién migrado.

## Recursos Humanos: Infonavit

- Ya está implementado el control informativo de declaraciones, verificación en
  portal y avisos de retención, suspensión y modificación, con documento fuente,
  cuota, periodicidad, distribución quincenal, vigencia e historial.
- El calendario quincenal, las acciones manuales y las notificaciones preventivas
  están terminados. En cada servidor de producción debe programarse diariamente
  `python manage.py sincronizar_infonavit`; el dashboard también sincroniza como
  respaldo, pero no reemplaza esa tarea programada.
- Falta validar el flujo con RRHH usando un aviso real anonimizado y confirmar
  los nombres exactos que aparecen en el documento oficial.
- Queda para una actualización posterior la integración con nómina y los tipos
  de descuento porcentual, VSM o UMI. SiPREs no sustituirá Infonavit ni SUA.

## Recursos Humanos: organigrama oficial por empresa

- Pendiente implementar un documento PDF oficial por empresa; no se construirá
  por ahora un árbol dinámico, un `NodoOrganigrama` ni un CRUD de subordinación.
- RRHH deberá poder subir el primer PDF y reemplazar la versión vigente de cada
  empresa, conservando las validaciones documentales que correspondan.
- Mi Espacio deberá mostrar el botón `Ver organigrama` debajo de las acciones
  existentes y resolver automáticamente el PDF de la empresa del trabajador.
- Deben definirse el comportamiento cuando una empresa aún no tenga documento y
  el permiso exacto para cargar o reemplazar el archivo.

## Validación operativa no bloqueante

- Las hojas de firmas de memorándums ya están implementadas y verificadas con
  el membrete GDS. Conviene generar posteriormente un caso real de cada alcance
  y uno con plantilla OSFRA para confirmar la impresión física en los equipos
  de RH; esto no bloquea el flujo actual.
- El folio y la relación con días no laborables ya están implementados. Como
  validación operativa queda confirmar en un caso real si RH desea colocar el
  marcador `{{referencia}}` también en el cuerpo de sus plantillas actuales; las
  hojas de firmas, el listado y el detalle ya lo muestran siempre.
- La composición guiada del texto del memorándum ya está implementada. Queda
  como revisión manual no bloqueante comparar un DOCX real impreso contra la
  vista previa, especialmente con la plantilla OSFRA.

## Integración futura con el sistema técnico externo

SiPREs ya no solicita a Almacén el reporte técnico ni su evidencia. Almacén sólo
resuelve la recepción logística y Proyectos registra la definición operativa:
`REQUIERE_OTRA_VISITA` o `TRABAJO_CONCLUIDO`. El informe técnico detallado sigue
siendo responsabilidad del sistema externo del compañero.

Como integración posterior, el sistema externo podrá enviar mediante API:

- identificador inequívoco del expediente, visita, requisición o vale;
- fecha real de conclusión de la visita;
- resultado `REQUIERE_OTRA_VISITA` o `TRABAJO_CONCLUIDO`;
- resumen, evidencia y responsables del reporte técnico;
- identificador del evento para asegurar idempotencia.

Antes de integrar se necesita acordar contrato JSON, autenticación, archivos,
idempotencia, reintentos, correcciones y el mecanismo con el que Proyectos dará
luz verde al sistema externo. Esta integración no bloquea las visitas sucesivas.

## Trabajo de Almacén ya implementado

- Reserva transaccional por existencia y ubicación.
- Preparación, cierre y vale de salida con instaladores del Site Survey.
- Impresión/reimpresión sin afectar inventario.
- Evidencia del material entregado, herramientas y vale firmado.
- Descuento único al confirmar la entrega.
- Devoluciones parciales y condiciones `BUENO`, `DANADO`, `INCOMPLETO`,
  `PERDIDO` y `CONSUMIDO`.
- Fotografías de regreso y comparación con la salida.
- Cuarentena e incidencias trazables.
- Reparación, reintegración y expediente formal de baja con autorización firmada.
- Separación entre visita logística terminada y servicio completo cerrado.

## Siguiente trabajo propio de Almacén

1. Ejecutar pruebas manuales completas con datos reales para las cinco
   condiciones y una baja firmada, verificando existencias antes y después.
2. Añadir exportación y filtros especializados a la consulta histórica de
   devoluciones, cuarentenas, incidencias y bajas.
3. Refinar permisos de Almacén en capacidades todavía más específicas si el
   cliente necesita separar entrega, devolución y captura entre distintos puestos.
4. Integrar faltantes validados con Compras cuando se inicie ese módulo.

## Reglas pendientes para la integración externa

- Acordar con el sistema de Site Survey cómo SiPREs enviará la solicitud inicial.
  Por ahora el expediente muestra el folio que debe devolverse como
  `expediente_sipres_folio`; la recepción y vinculación automática ya funcionan.

- Una visita técnica no se cerrará en SiPREs por inferencia del estado del
  material; la API externa comunicará su resultado.
- Almacén sólo termina su parte logística cuando todas las partidas del vale
  tengan un destino documentado.
- Recibir `TRABAJO_CONCLUIDO` no cerrará el servicio si existen visitas,
  devoluciones, cuarentenas o incidencias abiertas.
- Un evento repetido de la API no debe duplicar conclusiones ni estados.
- Una corrección externa debe conservar el evento anterior y su auditoría.

## Deuda técnica controlada

- Continuar dividiendo las vistas extensas de RRHH y Almacén en servicios;
  las funciones duplicadas de constancias y resguardos ya fueron retiradas.
- Ampliar las pruebas del motor unificado de vacaciones para cubrir autorización,
  cancelación, horarios reales, cruces con incapacidades y reprocesamiento de
  asistencia. Saldo, antigüedad y exclusión de festivos ya tienen una sola
  fuente de verdad.
- El seguimiento de reincorporación posterior a incapacidad ya está
  implementado. Si RH registra que la persona no regresó, la acción laboral
  posterior permanece deliberadamente manual hasta que Dirección y RH definan
  su procedimiento formal.
- La corrección visual del rango de vacaciones en Mi espacio está terminada y
  cubierta por pruebas. Queda únicamente validación manual adicional cuando se
  disponga de una sesión de navegador local con datos aprobados visibles.
- Completar los puntos restantes del flujo intención de renuncia → renuncia
  recibida → baja laboral y expediente. La desactivación de trabajador y usuario
  ya ocurre exclusivamente al confirmar la baja y el sistema bloquea la
  confirmación mientras existan resguardos pendientes. El cierre operativo de
  resguardos individuales y colectivos ya está implementado; desde el
  2026-09-14 la validación de baja también incluye participaciones colectivas.
  La migración `recursos_humanos.0043` ya vincula formalmente las nuevas bajas
  con su renuncia de origen. El seguimiento de intenciones `PENDIENTE` →
  `CONTACTADO`/`AUTORIZADO_RECEPCION_RH`/`DESCARTADO`, bajo control de Dirección,
  y la prevención de nuevos duplicados también están implementados. El empleado
  conserva la generación libre de su documento personal, pero RRHH no puede
  recibirlo sin luz verde. La cancelación ya distingue corrección administrativa
  y desistimiento completo, conservando historial. La validación documental ya
  comprueba tamaño, contenido real, integridad básica y coherencia cronológica;
  queda continuar con los demás procesos laborales relacionados.
  El expediente posterior a la baja ya opera como histórico de consulta y su
  ZIP integra los principales documentos laborales. Los resguardos colectivos
  se consultan desde su propio historial para evitar incluir en un expediente
  personal documentos que también contienen información de otros participantes.
- La configuración salarial vigente ya está implementada y se registraron
  $315.04 diarios del 01/01/2026 al 31/12/2026 conforme al dato proporcionado
  por el cliente. Para 2027 deberá crearse una nueva vigencia cuando se publique
  y apruebe el monto; sólo si corresponde se regularizará el dato contractual de
  contratos históricos. La infraestructura de plantillas por empresa ya está
  aplicada. Los seis documentos fuente OSFRA ya fueron convertidos, probados y
  registrados como plantillas predeterminadas de su empresa.
- Las fases de expediente/directorio RRHH ya incluyen foto, validación y
  versionado documental, ZIP, filtros, bajas y exportación Excel. La migración
  `recursos_humanos.0031` ya fue aplicada en la base real local; deberá aplicarse
  también en cualquier otro ambiente de despliegue.
- Existen dos documentos históricos de Ana Laura Vargas asociados antes de la
  separación a plantillas GDS: contrato `15` y constancia `11`. Se conservaron
  sin alteración por trazabilidad. El backend bloquea su regeneración con la
  plantilla cruzada; las plantillas OSFRA ya existen, pero la reasignación de
  esos registros históricos debe decidirse y ejecutarse explícitamente.
- El organigrama permanece pendiente con alcance simplificado: PDF oficial por
  empresa, administrado por RRHH y consultado desde Mi Espacio. Se descartó por
  ahora el árbol dinámico general/por área.
- Extraer el cálculo del asistente de Almacén a un servicio reutilizable.
- Sustituir reglas basadas en nombres de área/puesto por capacidades funcionales.
- Añadir alcance por objeto/área cuando existan datos que un operativo pueda
  editar sólo si le fueron asignados; hoy el control principal es por módulo.
- Extender gradualmente el ocultamiento de botones a pantallas heredadas que
  aún mezclan numerosas acciones en una sola plantilla; el servidor ya bloquea
  las rutas y los controles críticos actuales ya respetan la capacidad efectiva.
- Mantener sincronizados documentos y migraciones aplicadas.

## Recursos Humanos: resguardos cerrados funcionalmente

No queda una fase principal de programación pendiente en este submódulo. Desde
el 2026-09-13 están implementados:

- cierres individuales parciales y totales;
- control de devolución, desgaste, daño y extravío con evidencias;
- colectivos por área, grupo personalizado o personal externo;
- modalidad compartida y asignación individual por lote;
- características y fotografía propias por participante;
- generación y selección automática de plantillas GDS/OSFRA por modalidad;
- firmado, activación, movimientos, reposiciones, salida/reincorporación y
  cierre explícito;
- bloqueo de bajas laborales cuando existe un pendiente.

Las solicitudes posteriores sobre reportes, nuevos formatos o integraciones se
considerarán mejoras nuevas y no faltantes del flujo actualmente aprobado.
# Pendientes posteriores a visitas sucesivas

- Diseñar en Ventas la consulta/notificación formal del consumo extra acumulado
  por servicio. La trazabilidad ya existe en los detalles históricos de cada
  vale, pero todavía no hay cobro ni recotización automática.
- Integrar la conclusión técnica proveniente del sistema externo cuando esté
  disponible; la captura manual actual continúa como mecanismo provisional.
- Compras permanece fuera de este bloque.
