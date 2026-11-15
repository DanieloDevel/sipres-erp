# Especificación SiPREs UI 2.0

**Estado:** Fase UI-1 implementada para revisión, sin aprobación visual final\
**Rama:** `feat/finanzas`\
**Referencia inspeccionada:** `414a7af93c2f820c9397b9512c8ceebb75ac922e`\
**Alcance:** shell global y fundamentos compatibles del Design System

## 1. Identidad visual aprobada

SiPREs adopta una interfaz institucional minimalista, plana y funcional. El azul
institucional conserva su papel de acento; las superficies ordinarias usan blancos
y neutros, con bordes discretos y sombras reservadas para capas flotantes. El shell
no usa blur, glassmorphism ni gradientes decorativos.

La densidad debe permitir trabajo prolongado en un ERP: títulos jerárquicos,
controles reconocibles, estados visibles, foco de teclado y espacio suficiente sin
convertir cada pantalla en una colección de tarjetas sobredimensionadas.

## 2. Decisiones de diseño

- **DV-001 — Estilo general:** plano, limpio, institucional y con contraste útil.
- **DV-002 — Tablas:** el listado aprobado de trabajadores de RRHH será la referencia
  para el futuro componente global. No se modificó durante UI-1.
- **DV-003 — Botones:** se conservarán variantes primario, secundario, outline,
  peligro, icono, deshabilitado y cargando. Su migración completa queda fuera de UI-1.
- **DV-004 — Encabezados:** se definirá un patrón compartido de módulo, título,
  descripción y acciones en la siguiente fase de componentes.
- **DV-005 — Branding:** el sidebar conserva el activo gráfico y muestra solo
  `SiPREs`; el topbar deja de repetir el nombre largo del producto.
- **DV-006 — WorkTabs:** el contenedor existente se integra en el topbar. Se mantienen
  IDs, eventos, persistencia, iframes y APIs públicas.
- **DV-007 — Breadcrumbs:** existe una sola barra en el documento padre, debajo del
  topbar y antes del panel activo. Su contenido continúa derivándose del contexto de
  navegación validado.
- **DV-008 — Mensajes:** errores y advertencias de Django que requieren lectura usan
  el modal institucional; éxito e información usan feedback discreto; los errores de
  campo siguen perteneciendo al formulario.
- **DV-009 — Notificaciones:** badge integrado, `99+`, panel accesible y una sola
  animación breve cuando se detecta una novedad. El movimiento reducido la desactiva.
- **DV-010 — API visual canónica:** para desarrollos nuevos se recomienda `.sipres-*`.
  Las clases `.ui-*` se conservan como compatibilidad y no se renombran en masa.
- **DV-011 — Tema y capas:** `data-bs-theme` es el atributo canónico; durante la
  transición se sincronizan `data-theme` y `body.theme-dark`. Las capas nuevas usan
  tokens semánticos de z-index.

## 3. Tokens utilizados

La autoridad continúa en `static/css/base/variables.css`. UI-1 añade:

- Espaciado: `--sipres-space-1` a `--sipres-space-6`.
- Controles: `--sipres-control-sm`, `-md`, `-lg` y alias `-height-*`.
- Superficies: `--sipres-surface-canvas`, `-muted`, `-hover`.
- Bordes y acento: `--sipres-border-strong`, `--sipres-primary-subtle`,
  `--sipres-primary-border`.
- Radios: `--sipres-radius-sm`, `-md`, `-pill`.
- Foco: ancho, color y separación institucionales.
- Movimiento: transición rápida y normal.
- Capas: contenido, sticky, dropdown, overlay, sidebar, modal, toast y loader.

Los tokens oscuros cubren el shell y los componentes globales tocados. No implican
que todos los CSS de dominio hayan sido migrados.

## 4. Componentes globales y responsabilidades

| Componente | Autoridad | Responsabilidad |
|---|---|---|
| Shell | `base.html`, `layout.css` | Rejilla, topbar, sidebar y área de trabajo. |
| WorkTabs | `workspace-tabs.js`, `workspace.css` | Pestañas, iframe, estado profundo y teclado. |
| Contexto | `navigation-context.js` | Contrato seguro entre padre e iframe. |
| Breadcrumbs | `workspace-breadcrumbs.js/css` | Jerarquía de la pestaña activa. |
| Tema | `theme-sync.js` | Contrato claro/oscuro y propagación a iframes. |
| Notificaciones | `topbar_notifications.js`, `topbar.css` | Consulta, lectura, contador y apertura de destino. |
| Mensajes | `global_messages.js/css` | Clasificación modal o feedback discreto. |
| Modal | `sipres-modal.js`, `sipres_modal.html`, `ui/modal.css` | Confirmación e información bloqueante. |
| Loader | `loader.js`, `loader.css` | Único overlay global; no se añadió otro sistema. |

## 5. Cambios estructurales del shell

El topbar se distribuye como `menú móvil | WorkTabs | acciones globales | usuario |
salida`. WorkTabs dispone de una región flexible con scroll horizontal propio; las
acciones globales no se encogen ni salen del viewport. En móvil el usuario y la
salida del topbar se ocultan, pero la salida continúa disponible en el sidebar.

El sidebar mantiene su ancho compacto en escritorio. El logo se presenta sobre el
texto `SiPREs`; en móvil el branding se alinea con la navegación expandida. El botón
de menú sincroniza `aria-expanded` y su etiqueta accesible.

## 6. WorkTabs y breadcrumbs

No se creó un segundo workspace. `#workspaceTabs` fue movido al topbar, conservando
su ID y consumidores. Las pestañas dinámicas mantienen `data-tab-id`, URLs profundas,
contexto, eventos y paneles existentes.

Mejoras de UI-1:

- Roles `tablist`, `tab` y `tabpanel`.
- `aria-selected`, `aria-controls` y título del iframe.
- Flechas, Inicio y Fin para recorrer pestañas.
- Suprimir o Retroceso para cerrar una pestaña que no sea Mi Espacio.
- La pestaña activada entra en la zona visible del scroll horizontal.
- Breadcrumbs se renderiza una sola vez debajo del topbar; no se duplica dentro del
  iframe. Sus enlaces siguen navegando el iframe activo mediante la API existente.

## 7. Diseño de notificaciones

La campana tiene dos estados: sin pendientes y con badge. El texto accesible expresa
el conteo; el badge visual queda oculto para lector de pantalla. El panel mantiene el
flujo actual de lectura individual y navegación por WorkTabs.

Al abrir o cerrar se sincronizan `hidden` y `aria-expanded`. Escape cierra el panel y
devuelve el foco. Una falla de red no reemplaza artificialmente el último conteo por
cero. La animación solo se activa ante una notificación nueva posterior a la primera
carga y se deshabilita con `prefers-reduced-motion`.

## 8. Mensajes y modal institucional

Los mensajes recibidos desde iframes se aceptan únicamente cuando coinciden origen y
`event.source` con un iframe registrado en el workspace. Su contenido se inserta con
`textContent`.

- `error` y mensajes marcados como `modal`, `blocking`, `bloqueante` o
  `requires-action`: cola del modal compartido, sin autocierre.
- `warning` no bloqueante, `success` e `info`: feedback flotante discreto con
  autocierre.
- Validación de formularios: permanece inline y fuera de este canal.

El modal acepta ahora una descripción y una lista de detalles opcionales, sin cambiar
las confirmaciones existentes. Bootstrap conserva foco, Escape y backdrop.

## 9. Loader global

`window.SiPREsLoader` continúa siendo la única autoridad. UI-1 solo ajusta su capa,
superficie y movimiento: se eliminó el blur del overlay, se usan tokens del tema y el
loader queda por encima de toast/modal según la escala documentada. Los loaders
especializados de RRHH y Dirección permanecen como deuda y no se tocaron.

## 10. Compatibilidad con CSS existente

No se eliminaron clases `.ui-*`, imports, hojas de módulo ni `!important` heredados.
Las reglas del shell tienen scope por componente y mantienen selectores históricos.
La API recomendada para código nuevo es `.sipres-*`; los consumidores `.ui-*` se
migrarán únicamente con pruebas visuales y funcionales del módulo correspondiente.

El Design System se carga explícitamente tanto en padre como en iframe, porque el CSS
no atraviesa el límite documental del iframe.

## 11. Hallazgos atendidos de la auditoría

- **CSS-001:** contrato de tema y propagación padre/iframe, limitado al shell.
- **CSS-004:** viewport centralizado en `base_embed.html`.
- **CSS-006:** escala semántica de capas y migración del shell/modal/toast/loader.
- **CSS-008:** WorkTabs dispone de overflow horizontal aislado y body estable.
- **CSS-013:** modal usa superficies temáticas.
- **CSS-014/CSS-019:** campana y mensajes respetan movimiento reducido.
- **CSS-015:** foco visible global y navegación de pestañas por teclado.
- **CSS-016:** clasificación explícita de mensajes globales.

Permanecen abiertos CSS-002, 003, 005, 007, 009–012, 017, 018 y 020, además de la
migración completa de tema de cada módulo. El cierre visual de CSS-008 y CSS-020
requiere navegador y capturas en resoluciones objetivo.

## 12. Guía para desarrollos nuevos

1. Extender `base.html` o `base_embed.html`; no duplicar shell ni assets compartidos.
2. Usar tokens `--sipres-*`, no colores, sombras o z-index nuevos sin semántica.
3. Usar `.sipres-btn`, `.sipres-form`, `.sipres-field` y variantes existentes.
4. Publicar contexto de navegación en lugar de renderizar otra barra de breadcrumbs.
5. Usar `SiPREsModal` para confirmaciones o avisos bloqueantes.
6. Usar `SiPREsLoader` para esperas globales; un spinner local solo para una región.
7. Conservar validación de campo junto al control.
8. Probar siempre documento completo e iframe, claro/oscuro, teclado y móvil.

## 13. Pendientes y siguiente fase

Antes de migrar módulos debe hacerse revisión visual real del shell con una, cinco y
diez pestañas; títulos largos; breadcrumbs largos; campana vacía y llena; modal;
loader; sidebar móvil; claro y oscuro.

La siguiente fase recomendada es **UI-2 — componentes institucionales**:

1. Consolidar botones `.sipres-*` y alias `.ui-*`.
2. Extraer el patrón de encabezado de página.
3. Convertir la tabla aprobada de trabajadores en componente global documentado.
4. Normalizar campos, badges y estados vacíos.
5. Migrar un módulo piloto antes de intervenir el resto del ERP.

## 14. Reversión

UI-1 no contiene migraciones ni datos. La reversión consiste exclusivamente en
restaurar los archivos listados en el diff de esta fase y retirar `theme-sync.js`, el
test estático y esta especificación. No se debe restaurar una base de datos ni tocar
volúmenes para revertir estos cambios.
