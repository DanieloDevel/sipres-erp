# Auditoría global de adopción SiPREs UI 2.0

**Fecha:** 2026-11-14\
**Rama:** `feat/finanzas`\
**HEAD observado:** `414a7af93c2f820c9397b9512c8ceebb75ac922e`\
**Alcance:** análisis estático del worktree, incluidos cambios sin commit de UI-1, UI-2A y UI-2B.

## 1. Resumen ejecutivo

El frontend es progresivamente unificable sin reescritura. La autoridad visual ya existe en tokens, layouts y componentes `.sipres-*`, pero convive con `.ui-*`, Bootstrap, estilos propios de módulo y estilos especializados. El problema principal no es que las pantallas carezcan de diseño, sino que encabezados, botones, tablas, filtros y superficies tienen varias autoridades simultáneas.

Inventario actual:

- 292 templates HTML; 260 contienen `{% extends %}` y se consideran pantallas/layouts de entrada para esta matriz.
- 125 hojas CSS después de incorporar la capa UI-2C acotada.
- 95 archivos JavaScript.
- 115 templates referencian `sipres-ui.css`: los dos layouts base y 113 inclusiones adicionales.
- 16 templates conservan atributos `style`; seis contienen bloques `<style>`.
- 491 ocurrencias de `!important` en 45 CSS. Una proporción relevante pertenece a impresión/PDF, responsive heredado y utilidades, por lo que no debe eliminarse en bloque.
- 30 usos de gradientes. Los decorativos se concentran en autenticación, Compras, Paquetería y algunas superficies heredadas.

La clasificación de adopción es estática: describe estructura y CSS, no aprobación visual en navegador.

| Estado | Pantallas | Criterio |
|---|---:|---|
| Adoptada | 20 | Usa el patrón UI 2.0 aprobado o fue incluida en UI-2C. |
| Parcialmente adoptada | 222 | Tiene estructura compartida o módulo coherente, pero conserva componentes locales/Bootstrap. |
| Pendiente de unificación | 10 | No presenta una autoridad compartida suficiente o mantiene una composición claramente anterior. |
| Excepción visual justificada | 8 | Autenticación, impresión/documento o puente técnico con necesidades propias. |
| **Total de entradas** | **260** | No incluye parciales/includes sin `{% extends %}`. |

Los 32 HTML restantes son layouts, parciales, componentes o documentos incluidos por esas entradas. No se contabilizan como pantallas independientes: su adopción se evalúa con cada consumidor. Entre ellos están el modal institucional, parciales de mapas de racks, bloques de cotización y layouts base. Los estilos inline geométricos del mapa se conservan como excepción justificada.

## 2. Arquitectura real de carga

### Documento padre

`templates/base/base.html` carga tokens, shell, WorkTabs, feedback, loader y `sipres-ui.css`; el CSS particular se agrega después mediante `extra_css`.

### Documento embebido

`templates/base/base_embed.html` carga:

1. Bootstrap e iconos.
2. `variables.css`, `embed.css`, mensajes y loader.
3. `sipres-ui.css`.
4. `extra_css` de la vista.
5. `operational-surfaces.css` como última capa.

La última capa importa Compras y Paquetería. Antes de UI-2C, `compras.css` anulaba cualquier ajuste declarado en el `extra_css` de una vista. UI-2C conserva la compatibilidad e importa después `modules/compras/ui2c.css`, limitado a `.compras-ui2c`. No se cambió el orden general del layout.

### Autoridad visual recomendada

- Tokens: `static/css/base/variables.css`.
- Estructura: `static/css/components/ui/layout.css`.
- Botones: `static/css/components/ui/buttons.css`.
- Formularios: `static/css/components/ui/forms.css`.
- Tablas y badges: `static/css/components/ui/data-display.css`.
- Estados vacíos: `static/css/components/ui/empty-states.css`.
- Manifiesto estable: `static/css/components/sipres-ui.css`.

`.sipres-*` es la API para desarrollos nuevos. `.ui-*` sigue siendo una capa compatible, no una anomalía que deba eliminarse automáticamente.

## 3. Matriz por módulo

| Módulo | Templates / entradas | CSS principal | Adopción | Hallazgo confirmado | Prioridad |
|---|---:|---|---|---|---|
| Accounts | 7 / 4 | `modules/accounts/accounts.css` | Excepción | Flujo de autenticación deliberadamente independiente; debe compartir tokens sin parecer una pantalla operativa. | Baja |
| Mi Espacio | 9 / 9 | `modules/mi_espacio/calendario.css` | 1 adoptada, 8 parciales | Inicio aprobado; solicitudes y renuncias continúan sobre `.ui-*`. | Media |
| Dirección | 25 / 25 | `modules/direccion/direccion.css` y CSS de dominios | 1 adoptada, 24 parciales | Dashboard aprobado; autorizaciones heredan estilos de Compras/Ventas y necesitan migración por flujo. | Media |
| Sistema | 15 / 14 | `modules/sistema/*` + `.ui-*` | 14 parciales | Tablas y formularios son coherentes, pero encabezados y acciones no usan una jerarquía única. | Media |
| Reglamento | 5 / 5 | `checklist_induccion.css`, `reglamento_interno.css` | 5 adoptadas | Lote UI-2B aprobado; no intervenir salvo regresión. | Referencia |
| RRHH | 80 / 79 | `modules/recursos_humanos/*` | 2 adoptadas, 77 parciales | Trabajadores es referencia; el resto reutiliza `.ui-*` y bases RH con variaciones locales. | Media |
| Ventas | 53 / 45 | 35 hojas de página/módulo | 40 parciales, 3 pendientes, 2 excepciones | Mayor superficie y riesgo; cotizaciones, Site Surveys y documentos requieren lotes separados. | Alta |
| Proyectos | 13 / 12 | 10 hojas modulares | 10 parciales, 2 pendientes | Resultados de Almacén duplica CSS de Ventas; visitas mantienen composición propia. | Media |
| Almacén | 55 / 45 | 29 hojas modulares | 4 adoptadas, 35 parciales, 5 pendientes, 1 excepción | Varias familias de tablas/headers; mapas y operación física justifican estilos especializados. | Alta |
| Compras | 20 / 18 | `compras.css` + capa final | 3 adoptadas, 14 parciales, 1 excepción | La hoja compactada contiene dos capas y gradientes; la cascada final tenía autoridad excesiva. | Alta |
| Finanzas | 4 / 4 | `modules/finanzas/finanzas.css` | 4 adoptadas | UI-2A y Fase 1.3A ya usan patrón institucional. | Referencia |

## 4. Inventario de adopción por familias de pantallas

### Adoptadas (20)

- Mi Espacio: `mi_espacio/index.html`.
- Dirección: `direccion/dashboard/ejecutivo.html`.
- Reglamento: las cinco pantallas de Checklist y Reglamento Interno.
- RRHH: `trabajadores/index.html` y `trabajadores/form.html`.
- Finanzas: dashboard y tres pantallas de emisores.
- UI-2C Almacén: panel principal, productos, existencias y ubicaciones.
- UI-2C Compras: panel principal, solicitudes y comparativo.

### Pendientes de unificación (10)

- Ventas: `adicionales_index.html`, `seguimiento/index.html`, `site_surveys/sugerencias_cotizacion.html`.
- Proyectos: `adicionales_index.html`, `visitas/preparar_siguiente.html`.
- Almacén: `requisiciones_pendientes.html`, `devoluciones/registrar.html`, `preparaciones/material_urgente.html`, `visitas/conclusion.html`, `visitas/preparar_siguiente.html`.

Esta lista no implica que las pantallas sean inutilizables; indica que no se comprobó un patrón compartido suficiente en su template principal.

### Excepciones justificadas (8)

- Cuatro pantallas de recuperación de Accounts.
- `ventas/cotizaciones/preview.html`: documento/impresión.
- `ventas/cotizaciones/envio/abrir_correo.html`: puente hacia cliente de correo.
- `almacen/solicitudes_compra/documento.html`: documento imprimible.
- `compras/solicitudes/documento.html`: documento imprimible.

Las 222 entradas restantes se clasifican como parciales. Deben migrarse por familias, no por reemplazo global de clases.

Por tanto, la matriz es exhaustiva para las 260 entradas: las 20 rutas adoptadas, diez pendientes y ocho excepciones están enumeradas; toda entrada no listada individualmente pertenece al conteo parcial de su módulo en la tabla anterior.

## 5. Problemas confirmados

### UIA-001 — Inclusión redundante del manifiesto compartido

**Evidencia:** 115 templates referencian `sipres-ui.css`; dos son layouts base y 113 vuelven a incluirlo.\
**Impacto:** duplica reglas en el CSSOM, complica el orden efectivo y hace difícil razonar sobre caché.\
**Acción:** retirar por lotes solo después de confirmar que cada consumidor extiende un layout que lo carga.

### UIA-002 — Autoridad final especial de Compras/Paquetería

**Evidencia:** `base_embed.html` carga `operational-surfaces.css` después de `extra_css`; la hoja importa ambos módulos.\
**Impacto:** una vista no puede ajustar su propio CSS si el selector del import final empata o supera su especificidad.\
**Acción UI-2C:** capa `.compras-ui2c` posterior y acotada.\
**Pendiente:** eliminar la doble carga cuando todas las pantallas afectadas tengan versión de assets y cascada verificadas.

### UIA-003 — Compras contiene dos diseños en una hoja compactada

**Evidencia:** `compras.css` define primero superficies neutras y después una “Capa corporativa 2026” con hero, gradientes, decoración y sombras.\
**Impacto:** difícil mantenimiento y reglas globales sobre todas las pantallas del módulo.\
**Acción:** conservar para compatibilidad; migrar pantallas mediante scopes y finalmente separar base, componentes y páginas.

### UIA-004 — Varias familias de tablas de Almacén

**Evidencia:** `inventory_ui.css`, `productos_index.css`, `existencias_index.css` y `ubicaciones_index.css` definen encabezados y densidades diferentes; Existencias/Ubicaciones usaban teal `#0f8faf`.\
**Impacto:** listados del mismo dominio se perciben como productos diferentes.\
**Acción UI-2C:** cuatro vistas usan el encabezado y tabla institucional; no se tocaron mapas ni flujos operativos.

### UIA-005 — Botones Bootstrap y locales conviven con `.sipres-btn`

**Evidencia:** la mayoría de módulos contiene `.btn*`; RRHH usa `.ui-btn-*`; fases recientes usan `.sipres-btn*`.\
**Impacto:** áreas interactivas, foco, padding y jerarquía variables.\
**Acción:** migración de acciones principales y puente scoped para acciones densas de Comparativo.

### UIA-006 — Estados vacíos con alturas y semántica variables

**Evidencia:** `.ui-empty` exige 220 px; Compras y Almacén tenían celdas con `py-4/py-5` o texto plano.\
**Impacto:** desperdicio vertical y feedback inconsistente.\
**Acción UI-2C:** estados compactos con icono, título y ayuda en las siete pantallas.

### UIA-007 — Uso de `!important` no homogéneo

**Evidencia:** 491 ocurrencias en 45 hojas. `ventas/preview.css` usa muchas para impresión, mientras Compras las usa también para layout web.\
**Impacto:** eliminar en masa rompería impresión; mantenerlo sin clasificación bloquea refactorizaciones.\
**Acción:** inventariar por contexto: impresión, responsive, utilidad, conflicto de cascada o deuda.

### UIA-008 — Inline styles legítimos y ordinarios comparten inventario

**Evidencia:** `almacen/partials/modal_mapa_rack.html` usa custom properties inline para geometría física.\
**Impacto:** una limpieza automática destruiría posicionamiento.\
**Acción:** conservar mapas, documentos y geometría; migrar solo inline ordinario de pantallas web.

### UIA-009 — Responsive depende de tablas propietarias del scroll

**Evidencia:** numerosas tablas usan `table-responsive`, pero algunos CSS asignan anchos mínimos al contenedor/página.\
**Impacto:** riesgo de scroll horizontal global a 1024/768/375 px.\
**Acción UI-2C:** `sipres-table-wrap`, `min-width` solo en la tabla compleja y grids con breakpoints.

### UIA-010 — Componentes especializados deben permanecer fuera de la normalización masiva

**Evidencia:** mapas de racks, FullCalendar, documentos de cotización, PDF/impresión y editores tienen contratos propios.\
**Impacto:** aplicar headers/tablas/botones globales sin scope puede alterar medidas y salida impresa.\
**Acción:** tratarlos como excepciones o lotes dedicados.

## 6. Cambios de UI-2C derivados de la auditoría

Las siete pantallas adoptan:

- `.sipres-page`, `.sipres-page-header`, eyebrow, título, subtítulo y acciones;
- botones `.sipres-btn-*` en acciones principales y de tabla;
- tablas con `.sipres-table` y scroll limitado al wrapper;
- filtros compactos sobre superficies planas;
- estados vacíos compactos y semánticos;
- tokens existentes para color, borde, radio, sombra y foco.

No se modificaron vistas Python, modelos, formularios, servicios, permisos, rutas, IDs, nombres de campos ni JavaScript.

## 7. Riesgos no resueltos

1. La carga doble de `compras.css` permanece por compatibilidad histórica.
2. Las acciones densas del comparativo conservan markup Bootstrap; UI-2C las normaliza mediante un puente scoped.
3. La accesibilidad y overflow solo se evaluaron estáticamente; requieren navegador.
4. Los textos e importes largos del comparativo pueden exigir ajustes después de probar datos reales.
5. No se evaluó modo oscuro; está expresamente pospuesto.
6. Retirar las 113 inclusiones redundantes necesita una regresión por módulo.

## 8. Lotes posteriores propuestos

### UI-2D — Almacén y Compras restantes

Migrar por familias: catálogos y fichas; solicitudes/requisiciones; movimientos/entradas; incidencias/bajas; proveedores/cotizaciones; autorizaciones/órdenes. Mapas y documentos permanecen excepciones.

### UI-2E — Ventas

Separar en clientes/catálogos, expedientes, Site Surveys, cotizaciones operativas y documentos/preview. No intervenir las 35 hojas simultáneamente.

### UI-2F — Proyectos, Dirección, Sistema y RRHH

Usar Trabajadores y Dashboard Ejecutivo como referencias; migrar listados antes de formularios y detalles.

### UI-2G — Consolidación

Retirar inclusiones redundantes verificadas, consolidar duplicados exactos, dividir hojas compactadas y reducir `!important` web sin tocar impresión.

### Fase final — Modo oscuro

Unificar mecanismos de tema solo después de aprobar completamente la apariencia clara.

## 9. Verificación pendiente

No se ejecutaron pruebas, Django, Docker, navegador, validadores, migraciones ni despliegues. La clasificación y los cambios requieren revisión visual a 1440, 1200, 1024, 768 y 375 px, con datos reales y combinaciones de permisos.
