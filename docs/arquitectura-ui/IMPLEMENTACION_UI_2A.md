# SiPREs UI 2.0 — Implementación UI-2A

**Fecha:** 2026-11-14\
**Rama:** `feat/finanzas`\
**Referencia inicial:** `414a7af93c2f820c9397b9512c8ceebb75ac922e`\
**Estado:** código preparado para revisión; sin pruebas, construcción ni despliegue ejecutados

## 1. Alcance implementado

UI-2A consolida espaciado, botones y encabezados institucionales sobre la API
canónica `.sipres-*`. No modifica navegación, URLs, permisos, formularios, datos ni
servicios. Las clases `.ui-*` continúan disponibles como compatibilidad.

Las vistas piloto intervenidas son:

1. Finanzas.
2. Trabajadores de Recursos Humanos.
3. Dashboard Ejecutivo de Dirección.
4. Checklist de inducción.
5. Mi Espacio.

## 2. Componentes compartidos

### Botones

`static/css/components/ui/buttons.css` conserva `.ui-btn-*` y amplía `.sipres-btn`
con variantes institucionales:

- `sipres-btn-primary`: acción principal azul.
- `sipres-btn-secondary`: acción habitual sobre superficie neutra.
- `sipres-btn-outline`: acción institucional con borde azul.
- `sipres-btn-ghost` y el alias histórico `sipres-btn-tertiary`.
- `sipres-btn-icon`.
- `sipres-btn-table-action`.
- `sipres-btn-sm`.
- estado de carga mediante `aria-busy="true"` o `is-loading`.

Se normalizaron altura, padding, bordes, foco, disabled, iconos y movimiento
reducido. Se retiraron elevación y desplazamiento decorativos del botón principal.

### Encabezados y toolbars

`static/css/components/ui/layout.css` incorpora:

- `sipres-page-eyebrow`.
- `sipres-page-header` y sus elementos ya existentes.
- jerarquía uniforme para título, descripción y acciones.
- `sipres-toolbar` y `sipres-toolbar__group` para barras de herramientas futuras.

No se introdujo una tercera familia de componentes.

## 3. Compatibilidad `.ui-*`, `.sipres-*` y Bootstrap

- `.sipres-*` es la API recomendada para desarrollos nuevos.
- `.ui-btn-primary`, `.ui-btn-secondary` y `.ui-btn-light` permanecen operativas y
  reciben estados institucionales coherentes.
- Bootstrap continúa administrando grid, modales y componentes de terceros.
- No se cambiaron elementos `<a>` por `<button>` ni viceversa.
- No se cambiaron selectores utilizados por JavaScript.

## 4. Espaciado

Los cambios del shell son deliberadamente pequeños:

- topbar: incremento efectivo de 2 px en padding lateral;
- agrupaciones del topbar: incremento de 2 px;
- WorkTabs: incremento de 1 px en padding y 2 px entre pestañas;
- breadcrumbs: incremento de 2 px en altura y padding lateral.

En las vistas piloto los incrementos se mantienen entre 1 y 3 px respecto a los
valores anteriores cuando existe equivalencia directa. No se alteraron las
dimensiones de la tabla de Trabajadores.

## 5. Vistas intervenidas

### Finanzas

- Encabezado convertido al patrón institucional.
- `Consultar emisores fiscales` usa la variante outline.
- Indicadores, filtros y bandeja se separan mediante el gap común de página.
- El fondo decorativo radial fue sustituido por una superficie plana.
- El CSS de emisores comparte una nueva clave de versión, sin cambiar sus flujos.

### Trabajadores

- Encabezado con módulo, título, descripción y toolbar institucional.
- Acciones secundarias, exportación y `Nuevo trabajador` tienen jerarquía explícita.
- El modal de filtros conserva método, campos, URLs y comportamiento.
- Tabla, columnas, badges, ordenamiento y acciones por fila permanecen sin cambios.

### Dashboard Ejecutivo

- Encabezado y acciones migrados a componentes institucionales.
- Filtro principal usa el botón primario canónico.
- Se acotaron márgenes negativos de filas Bootstrap, anchos mínimos y canvas al
  contenedor del dashboard para que las tablas, y no la página completa, sean las
  propietarias del scroll horizontal.
- No se modificaron indicadores, cálculos ni gráficas.

### Checklist de inducción

- Encabezado institucional y botón secundario `Actualizar`.
- `Crear checklist` conserva jerarquía primaria.
- `Abrir` utiliza una acción outline compacta.
- Se añadieron separaciones acotadas entre campos, tarjetas e indicaciones.
- Se conserva el layout funcional de dos columnas y todas las acciones documentales.

### Mi Espacio

- `Evento personal` usa el botón primario institucional en ambos tipos de cuenta.
- La toolbar de FullCalendar diferencia acciones neutras de la vista activa.
- Se ajustaron espacios entre paneles, encabezado del calendario y controles.
- En móvil, el encabezado del calendario apila de forma segura el botón principal.
- No se modificó el JavaScript ni la configuración del calendario.

## 6. Tema

Se confirmó por lectura que `theme-sync.js` ya conserva una preferencia explícita y
usa `light` como valor predeterminado. UI-2A no modifica el controlador ni desarrolla
variantes oscuras nuevas.

## 7. Caché de assets

Las hojas compartidas y de las cinco vistas utilizan la clave
`v=20261114.1` (`calendario.css` usa `v=13`). El manifiesto `sipres-ui.css` versiona
sus imports de layout y botones para evitar conservar componentes anteriores en
caché después de una activación autorizada.

## 8. Riesgos y validación pendiente

No se ejecutaron pruebas, Django, Docker, navegador, `collectstatic` ni comandos de
validación por restricción expresa de la tarea. Queda pendiente comprobar:

- render de templates y resolución de archivos estáticos;
- toolbars con combinaciones reales de permisos;
- ancho del dashboard con datos y gráficas reales;
- FullCalendar en escritorio y móvil;
- foco, loading y disabled en navegador;
- ausencia de regresiones visuales en consumidores heredados `.ui-*`;
- comportamiento de WorkTabs y breadcrumbs tras la actualización de caché.

No se modificaron modelos, migraciones, vistas Python, permisos, datos ni APIs.
