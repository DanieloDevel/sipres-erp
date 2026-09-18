# Observaciones funcionales de Recursos Humanos

Fecha de actualización: 2026-09-17.

Este documento aterriza las observaciones proporcionadas por el usuario. No
declara implementada una función por el solo hecho de aparecer aquí.

## Flujo laboral y control de duplicados

- Un trabajador nuevo debe iniciar sin historial laboral interno previo.
- Evitar duplicados de trabajadores, documentos, intenciones de renuncia,
  renuncias y bajas.
- ~~Al crear un trabajador debe prepararse automáticamente su usuario del
  sistema.~~ Implementado con username normalizado y único, contraseña temporal,
  cuenta activa, rol derivado de área/puesto y cambio obligatorio en el primer
  acceso.
- La renuncia recibida por RRHH debe preparar una única baja; la baja definitiva
  sólo se confirma en su fecha efectiva y después de resolver resguardos.

Estado actual: se evita crear una intención cada vez que se abre Mi Espacio; al
cargar la renuncia firmada se prepara una sola baja sin desactivar todavía al
trabajador. Confirmar la baja desactiva trabajador y usuario. El alta de un
trabajador nuevo fuerza el estado `REGISTRADO`, activo y sin fecha de baja; crea
la cuenta en la misma transacción y muestra las credenciales temporales una sola
vez. Al editar área o puesto se actualiza el rol del mismo usuario.

## Expediente del trabajador

- Validar que cada documento realmente se cargue desde el submódulo Expedientes.
- Añadir descarga conjunta de la documentación de un trabajador, idealmente ZIP
  con índice, sin confundirla con la impresión de sus datos personales.
- Permitir foto del trabajador.
- Evitar versiones activas duplicadas de cada documento y conservar historial de
  reemplazos.
- Precargar en formularios todos los datos que ya existan en la base.

Estado actual: implementados la validación de extensión, contenido y tamaño;
reemplazo transaccional que deja una sola versión activa por tipo; foto del
trabajador; y descarga ZIP de documentos activos con índice. La precarga de
formularios continúa como mejora transversal pendiente.

## Directorio y reportes

- Exportar a Excel la lista completa de trabajadores respetando los filtros y
  evitando exponer datos sensibles sin autorización.
- Incorporar filtros de sexo, empresa, área, puesto y estado laboral.
- Desde Trabajadores debe existir un acceso visible a la lista de empleados dados
  de baja o que ya no laboran en la empresa.
- Cambiar el nombre del área `Contaduría` a `Área contable`, después de revisar
  dependencias basadas en texto y los datos reales.

Estado actual: implementados filtros de búsqueda, sexo, empresa, área, puesto y
estado; apartado separado de bajas; y exportación Excel de la lista filtrada sin
salario, CURP, RFC, NSS ni otros datos fiscales sensibles.

## Salarios y contratos

- Separar salario real diario del salario utilizado en el contrato.
- El salario mínimo contractual no debe quedar fijo en código ni en plantillas.
- Dirección administrará valores con vigencia por fecha y, si corresponde, zona
  o empresa; los contratos conservarán el valor aplicado como dato histórico.
- El tratamiento legal, fiscal y de privacidad de ambos importes debe ser
  validado por el cliente y sus asesores; el sistema no presupone esa validez.

Estado actual: implementado mediante Dirección `0002` y RRHH `0033`. El salario
real queda en el expediente interno; los contratos nuevos toman y congelan la
configuración aplicable a su fecha de inicio. No se cargó un monto inicial y los
contratos previos se marcan sin dato verificable en vez de copiarles
artificialmente el salario real. Se registraron $315.04 diarios para 2026 con
base en la indicación del cliente; 2027 permanece sin configuración.

## Documentos y plantillas

- Los documentos generados deben presentar los valores en mayúsculas y, donde la
  plantilla lo requiera, en negritas. La normalización debe hacerse al generar el
  documento, sin destruir necesariamente la escritura original almacenada.
- Las plantillas pertenecen obligatoriamente a una empresa. Los generadores de
  contratos, constancias, vacaciones, actas, renuncias, resguardos,
  memorándums y cartas de recomendación ya seleccionan por empresa y bloquean
  cruces GDS/OSFRA.
- Los seis DOCX recibidos de OSFRA se conservaron como documentos fuente y ya
  fueron convertidos, revisados y cargados como plantillas predeterminadas de
  OSFRA. No sustituyen ni modifican las plantillas GDS.
- La redacción jurídica de contratos, renuncia y acta se conservó del material
  entregado; antes de uso definitivo corresponde una revisión legal del cliente.
- Los memorándums dirigidos a varias personas deben anexar hojas de notificación
  con nombre, área y espacio de firma para cada trabajador.
- ~~Definir y precargar la referencia del memorándum al crear un día no laborable
  o relacionar ambos registros explícitamente.~~ Implementado con folio
  persistente y vínculo uno a uno: el memorándum toma el periodo del calendario
  y el día no laborable recibe automáticamente su referencia.

## Resguardos y bajas

- ~~Permitir cerrar resguardos como devueltos, cancelados, dañados o extraviados
  con evidencia y responsable.~~ Implementado con cierres parciales, causa,
  recepción física y responsabilidad separadas.
- Una baja laboral no puede confirmarse mientras exista un resguardo pendiente.
- Desde el detalle de la baja debe poder abrirse directamente cada resguardo.

Estado actual: concluido el núcleo funcional de resguardos. Los individuales
permiten devoluciones sucesivas, fin de vida por uso, daño y extravío. Los
colectivos soportan uso compartido y lotes de asignaciones individuales por
participante, evidencias, documentos por empresa/modalidad, firmado, activación,
movimientos, reposiciones, salida/reincorporación y cierre explícito. La baja
laboral continúa bloqueada mientras exista cualquier resguardo pendiente.

## Actas administrativas

- Los testigos permitidos serán Fabiola Preza y Anabell Coria.
- Antes de fijarlos por nombre se deben identificar sus registros reales y una
  regla estable —puesto, usuario o configuración— para evitar depender de texto.

## Vacaciones, servicios e incapacidades

- No autorizar vacaciones cuando el trabajador tenga un servicio programado en
  esas fechas, ni programar un servicio sobre vacaciones aprobadas.
- Esta validación queda pendiente de la API o modelo canónico del sistema externo
  que programa servicios.
- Corregir el evento visual de vacaciones en Mi Espacio para que cubra todo el
  intervalo solicitado; revisar especialmente la fecha final exclusiva exigida
  por FullCalendar.
- Al terminar una incapacidad debe generarse una alerta de reincorporación. RRHH
  confirmará si el trabajador regresó; falta definir las acciones cuando no se
  reincorpora y cómo conciliarlo con la importación semanal de asistencias.

## INFONAVIT y organigramas

- ~~Crear un submódulo INFONAVIT.~~ Su primera versión informativa está cerrada:
  declaración, verificación, avisos, calendario quincenal, gestión manual y
  alertas. La conexión futura con nómina y modalidades no confirmadas permanece
  fuera de esta primera versión.
- Incorporar un PDF oficial de organigrama por empresa. RRHH podrá subirlo o
  reemplazarlo y cada trabajador lo consultará desde Mi Espacio. Se descartó por
  ahora construir un árbol dinámico general/por área.

## Orden propuesto

1. Consolidar los puntos restantes de renuncias y bajas. El flujo de resguardos
   quedó cerrado el 2026-09-13.
2. ~~Validar expedientes, duplicados, foto y descarga conjunta.~~ Implementado.
3. ~~Filtros, apartado de bajas y exportación de trabajadores.~~ Implementado.
4. Configuración salarial vigente; la selección de plantillas por empresa ya
   está implementada.
5. ~~Convertir los seis documentos fuente OSFRA en plantillas y normalizar la
   presentación documental.~~ Implementado.
6. Memorándums con acuse colectivo y relación con días no laborables.
7. ~~Primera versión de INFONAVIT e incapacidades/reincorporación.~~ Implementada;
   quedan únicamente ampliaciones futuras ya descritas en `PENDIENTES.md`.
8. Integración de agenda externa y organigrama PDF por empresa.
