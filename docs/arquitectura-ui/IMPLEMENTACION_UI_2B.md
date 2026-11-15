# SiPREs UI 2.0 — Implementación UI-2B

**Fecha:** 2026-11-14\
**Rama inspeccionada:** `feat/finanzas`\
**Referencia inicial:** `414a7af93c2f820c9397b9512c8ceebb75ac922e`\
**Estado:** código preparado para revisión; no se ejecutaron pruebas, Django,
Docker, migraciones, navegador ni despliegue.

## 1. Alcance

UI-2B contiene dos grupos separados:

1. Ajustes visuales acotados al Dashboard Ejecutivo, Mi Espacio, Checklist de
   inducción y Reglamento Interno.
2. Integración funcional entre el registro persistente de inducción y el alta
   formal ya existente de trabajadores en RRHH.

No se modificaron Finanzas, Ventas, Compras, Almacén, cálculos ejecutivos,
eventos del calendario, documentos históricos, permisos ni APIs externas.

## 2. Archivos modificados o creados

### Funcionalidad

- `apps/reglamento/forms.py`
- `apps/reglamento/views.py`
- `apps/reglamento/services/checklist_induccion_service.py`
- `apps/recursos_humanos/views.py`
- `apps/reglamento/tests.py`
- `apps/recursos_humanos/tests.py`

### Templates

- `templates/reglamento/checklist_induccion/index.html`
- `templates/reglamento/checklist_induccion/detail.html`
- `templates/reglamento/reglamento_interno/index.html`
- `templates/reglamento/reglamento_interno/form.html`
- `templates/reglamento/reglamento_interno/detail.html`
- `templates/recursos_humanos/trabajadores/index.html`
- `templates/recursos_humanos/trabajadores/form.html`
- `templates/direccion/dashboard/ejecutivo.html`
- `templates/mi_espacio/index.html`

### CSS

- `static/css/modules/direccion/direccion.css`
- `static/css/modules/mi_espacio/calendario.css`
- `static/css/modules/reglamento/checklist_induccion.css`
- `static/css/modules/reglamento/reglamento_interno.css` (nuevo)
- `static/css/modules/recursos_humanos/recursos_humanos.css`

## 3. Cambios visuales

### Dashboard Ejecutivo

Los ocho KPI comparten una sola cuadrícula. En escritorio ancho se presentan
cuatro por fila; debajo de 1200 px pasan a dos y en móvil a una columna. El
padding, icono y espacios internos se compactaron de forma acotada. Se conservan
las etiquetas, cifras y descripciones completas. Los cambios están limitados por
`.direccion-dashboard-kpis`, por lo que no alteran otros dashboards.

### Mi Espacio

El contenedor exterior recibe exactamente 3 px adicionales por lado respecto a
cada valor previo, incluidos sus dos breakpoints existentes. La agenda
`listWeek` de FullCalendar se estiliza únicamente bajo `#miEspacioCalendar`: días,
filas, horas, eventos, estados vacíos, hover y foco usan superficies y tokens
institucionales. No se modificó `calendario.js` ni la generación de eventos.

### Checklist de inducción

El formulario muestra un flujo de cinco etapas, reduce el peso de las
indicaciones y separa la captura, la realización de actividades y la evidencia.
La empresa se presenta como información institucional, no como campo editable.
Las acciones del detalle usan botones `.sipres-*`.

### Reglamento Interno

Listado, formulario y detalle adoptan encabezado, botones, superficies y estado
vacío institucionales. El panel vacío es compacto. Los estilos inline ordinarios
del detalle se sustituyeron por la hoja modular
`reglamento_interno.css`. Importación, historial, descarga y visualización
conservan sus URLs y comportamiento.

## 4. Estructura reutilizable

- `.sipres-page`, `.sipres-page-header`, `.sipres-page-title`,
  `.sipres-page-subtitle` y `.sipres-page-actions` continúan como API canónica.
- `.sipres-btn-*` se usa en acciones nuevas y migradas.
- `.ui-card`, `.ui-table`, `.ui-empty` y formularios `.ui-*` se conservan como
  compatibilidad durante la migración progresiva.
- No se introdujo una tercera familia de componentes.

## 5. Diagnóstico funcional del Checklist

El módulo ya tenía persistencia suficiente:

- `ChecklistInduccion` conserva persona, snapshots de empresa/área/puesto,
  fecha, estado, autor, evidencia Word y documento firmado.
- Su FK nullable `trabajador` ya permite vincular el alta posterior.
- `ChecklistInduccionDetalle` conserva las actividades y avance.
- El servicio Word consume las propiedades `*_mostrada`, por lo que los
  documentos históricos permanecen compatibles.
- El acceso a la inducción usa `REGLAMENTO/ver`, `crear` y `editar`; el alta de
  trabajador usa `RRHH/crear`.

## 6. Modelos y relaciones reutilizadas

- `direccion.Empresa`: resolución interna de la empresa activa GDS.
- `recursos_humanos.Area`: desplegable de registros activos.
- `recursos_humanos.Puesto`: desplegable de registros activos.
- `recursos_humanos.Trabajador`: alta formal y relación ya existente desde el
  checklist.
- `reglamento.ChecklistInduccion.trabajador`: vínculo final, sin tabla paralela.
- `sistema.EventoOperativo`: se reutiliza a través de
  `registrar_evento_rrhh`.

## 7. Flujo Inducción → RRHH

1. Un usuario con `REGLAMENTO/crear` captura nombre, área, puesto, fecha y
   observaciones.
2. El servidor resuelve una única empresa GDS activa; el navegador no envía la
   empresa.
3. El checklist conserva snapshots de los catálogos para proteger el documento
   histórico.
4. Un usuario con `RRHH/crear` encuentra los checklists no vinculados en la
   bandeja compacta del listado de trabajadores o desde el detalle de inducción.
5. `trabajador_create` precarga, de forma editable, el nombre y únicamente las
   coincidencias inequívocas de empresa, área y puesto. La fecha de inducción
   se muestra como referencia, pero no se copia a la fecha laboral de ingreso.
6. RRHH completa todos los campos y ejecuta las validaciones existentes.
7. Dentro de la misma transacción del alta, `select_for_update()` bloquea solo
   la fila de `ChecklistInduccion`, sin arrastrar sus relaciones anulables; se
   vuelve a validar estado, actividad y vínculo antes de crear el trabajador.
8. Un reintento sobre la misma inducción redirige al trabajador ya vinculado y
   no crea una segunda alta.

La referencia de inducción forma parte del contrato de la operación: en POST,
el identificador oculto debe coincidir con el de la URL GET. Una omisión,
alteración o sustitución se rechaza como error de formulario y no cambia de
manera silenciosa la inducción seleccionada.

La separación heurística del nombre completo solo es una ayuda editable. El
formulario advierte que RRHH debe confirmar nombres y apellidos antes de guardar.

## 8. Permisos

- Realizar/consultar inducción: permisos vigentes de `REGLAMENTO`.
- Mostrar la acción y bandeja de alta: `RRHH/crear`.
- Ejecutar el alta: el endpoint existente continúa protegido por
  `@permiso_modulo_required("RRHH", "crear")`.
- Consultar el trabajador vinculado: `RRHH/ver`.

No se crearon permisos ni asignaciones automáticas.

## 9. Modificaciones funcionales

- Empresa retirada del formulario visible y resuelta contra `Empresa` activa.
- Área y puesto convertidos a `ModelChoiceField` con catálogos activos reales.
- Fecha inicial conservada mediante `timezone.localdate`.
- Bandeja de inducciones pendientes añadida al listado de trabajadores para
  usuarios autorizados.
- Precarga y vínculo transaccional al alta formal de RRHH.
- Rechazo controlado de inducciones canceladas, inactivas, inexistentes o ya
  vinculadas.
- Resolución no arbitraria de catálogos: cero o múltiples coincidencias quedan
  sin seleccionar y producen una advertencia para RRHH.
- Auditoría con la acción existente `CHECKLIST_INDUCCION_ACTUALIZADO` y clave de
  deduplicación específica.

La configuración opcional `CHECKLIST_INDUCCION_EMPRESA_NOMBRE` puede señalar el
nombre comercial institucional; su valor predeterminado es `GDS`. La resolución
también reconoce el nombre histórico completo y falla de forma controlada si no
encuentra una única entidad activa.

## 10. Migraciones

**No hay cambios de modelos ni migraciones nuevas.** La integración reutiliza el
FK `ChecklistInduccion.trabajador` ya existente. Antes de desplegar debe
confirmarse con `makemigrations --check --dry-run` que el entorno tampoco detecta
derivas ajenas a este lote.

## 11. Compatibilidad histórica

- No se eliminan `empresa_texto`, `area_texto` ni `puesto_texto`.
- Los documentos Word anteriores siguen leyendo los mismos snapshots.
- Los checklists ya vinculados muestran su trabajador y no vuelven a ofrecer
  otra alta.
- Abrir “Nuevo trabajador” sin `induccion` mantiene el flujo original.
- Las validaciones de identidad, reingreso, cuenta, rol, Infonavit y auditoría de
  RRHH permanecen en el endpoint original.

## 12. Riesgos

1. El catálogo debe contener una única empresa activa identificable como GDS.
2. El nombre de la inducción no está normalizado en campos separados; RRHH debe
   verificar la precarga.
3. Área y puesto son catálogos independientes en el modelo actual; no existe una
   relación institucional área–puesto que pueda filtrarse sin inventarla.
4. La bandeja puede crecer; paginación/filtros quedan fuera de este lote.
5. La validación visual de FullCalendar y de la cuadrícula KPI sigue pendiente.
6. El bloqueo concurrente depende de la transacción del backend; las pruebas
   deben ejecutarse también en MariaDB, no considerarse equivalentes a SQLite.

## 13. Pruebas pendientes

Se prepararon o ajustaron regresiones para:

- creación con catálogos y empresa resuelta internamente;
- bloqueo cuando GDS no está inequívocamente configurada;
- visibilidad de “Registrar trabajador” según `RRHH/crear`;
- precarga, vínculo e idempotencia de alta desde inducción;
- inducciones canceladas, inactivas y ya vinculadas;
- discrepancias entre los identificadores GET y POST;
- reversión del trabajador y del vínculo ante fallos transaccionales;
- independencia entre fecha de inducción y fecha laboral de ingreso;
- alta normal sin referencia de inducción.

No fueron ejecutadas por restricción expresa de la tarea.

## 14. Validación manual sugerida

1. Confirmar catálogos activos GDS, Área y Puesto.
2. Crear una inducción y comprobar que Empresa no sea editable.
3. Verificar fecha local inicial y desplegables.
4. Completar puntos, generar Word y revisar snapshots.
5. Ingresar con un usuario sin `RRHH/crear` y confirmar ausencia de la acción.
6. Ingresar con RRHH autorizado, abrir la precarga y corregir los datos que
   correspondan.
7. Confirmar el alta, el vínculo y que el reintento no duplique trabajadores.
8. Revisar Dashboard, Mi Espacio Agenda y Reglamento en escritorio y móvil.

## 15. Reversión

La reversión es exclusivamente de código: retirar los cambios listados en este
documento y el nuevo CSS modular. No requiere revertir migraciones. Si ya se
hubieran creado vínculos en datos mediante una activación posterior, no deben
eliminarse mediante SQL manual; su tratamiento requeriría una operación funcional
auditada y queda fuera de UI-2B.
