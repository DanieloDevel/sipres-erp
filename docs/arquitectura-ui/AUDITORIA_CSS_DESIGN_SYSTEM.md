# Auditoría CSS y arquitectura de interfaz de SiPREs

**Fecha de inspección:** 2026-11-13  
**Rama:** `feat/finanzas`  
**HEAD:** `b19b3ede9b5a391a603278fa5c85661bd837b827`  
**Alcance:** análisis estático del worktree actual. No se ejecutaron pruebas visuales, no se inspeccionó ni modificó el laboratorio 8140 y no se aplicaron cambios a HTML, CSS, JavaScript, Docker o datos.

## 1. Resumen ejecutivo

SiPREs **sí tiene una base reutilizable para un Design System progresivo**, pero todavía no posee una única autoridad visual. La interfaz resulta de cuatro capas simultáneas:

1. Bootstrap 5.3.3 y Bootstrap Icons 1.11.3 desde CDN.
2. Tokens y estructura global (`variables.css`, layouts, WorkTabs, mensajes, loader).
3. Dos familias compartidas que se solapan: `.ui-*` (histórica) y `.sipres-*` (más reciente), ambas publicadas por `sipres-ui.css`.
4. Hojas de módulo y página que en algunos casos vuelven a definir botones, tablas, tarjetas, formularios, colores y overlays.

El inventario comprobado comprende **123 CSS / 24 544 líneas**, **94 JavaScript / 13 562 líneas** y **292 templates / 50 206 líneas**. Se localizaron 1 209 literales hexadecimales en 91 CSS, 249 funciones de color en 76 CSS, 452 usos de `!important` en 41 CSS, 32 gradientes en 11 CSS, 8 `backdrop-filter` en 6 CSS, 51 declaraciones `z-index` en 27 CSS, 81 atributos `style` en 18 templates y 6 bloques `<style>` (principalmente documentos imprimibles/PDF). Estas cifras describen ocurrencias, no equivalencias semánticas ni errores automáticos.

**Dictamen:** arquitectura **unificable sin reescritura total**, mediante compatibilidad hacia atrás y migración por familias. No conviene decidir todavía entre diseño plano, glassmorphism o híbrido: las capturas solicitadas deben resolver esa dirección. Antes de una migración visual hay que estabilizar la carga, el tema, las capas de componentes y la estrategia de overlays.

## 2. Estado real del frontend de SiPREs

### 2.1 Estado Git

Al iniciar la auditoría, `git status --short` no mostró modificaciones ni archivos sin seguimiento. El único cambio atribuible a esta tarea es este informe. No se cambió de rama ni se operó sobre Git.

### 2.2 Aplicaciones y módulos con interfaz

`INSTALLED_APPS` registra 15 aplicaciones propias en `config/settings.py:107-121`: Core, Accounts, Auditoría, Notificaciones, Catálogos, RRHH, Mi Espacio, Dirección, Sistema, Reglamento, Ventas, Proyectos, Almacén, Compras y Finanzas. Los templates de negocio encontrados se concentran en:

| Módulo de templates | Templates | CSS modular propio (archivos / líneas) | Observación |
|---|---:|---:|---|
| Recursos Humanos | 80 | 12 / 1 136 | Uso intensivo de `.ui-*`; hojas de páginas especializadas. |
| Almacén | 55 | 29 / 6 563 | Segundo subsistema visual más grande; mapas e inventario justifican estilos propios. |
| Ventas | 53 | 35 / 8 474 | Mayor superficie CSS; manifiesto modular y numerosas capas por página. |
| Dirección | 25 | 3 / 247 | Reutiliza además CSS de Compras y Ventas. |
| Compras | 20 | 1 / 35 (minificado por líneas) | Hoja compactada con dos capas visuales consecutivas. |
| Sistema | 15 | 2 / 28 | Predomina el sistema compartido `.ui-*`. |
| Proyectos | 13 | 10 / 2 644 | Varias pantallas operativas con hojas independientes. |
| Mi Espacio | 9 | 1 / 753 | Calendario y dashboard muy personalizados. |
| Accounts | 7 | 1 / 553 | Experiencia de autenticación deliberadamente diferenciada. |
| Reglamento | 5 | 1 / 352 | Hoja autocontenida y varios estilos inline en contenido. |
| Finanzas | 4 | 1 / 308 | Usa Bootstrap y una capa propia reciente. |

No existen aplicaciones o árboles de templates independientes llamados Mesa de Ayuda o Licitaciones en este worktree. Auditoría, Catálogos y Notificaciones son aplicaciones registradas, pero no presentan aquí un árbol de pantallas propio comparable; sus superficies llegan a través de otros módulos.

### 2.3 Configuración de assets

- Templates de proyecto: `config/settings.py:145-149` (`templates/`, además de `APP_DIRS`).
- `STATIC_URL` y `STATICFILES_DIRS`: `config/settings.py:216-219`.
- Hay `STATIC_ROOT` diferenciados para Docker curado, desarrollo, servidor y limpio (`config/settings_docker_*.py`).
- Bootstrap e iconos se descargan desde CDN tanto en el documento padre como dentro de cada iframe (`templates/base/base.html:11-15,88`; `templates/base/base_embed.html:13-14,50`). Esto es funcional por el aislamiento del iframe, aunque depende de disponibilidad de CDN y duplica parseo por documento.

## 3. Inventario de archivos CSS, JavaScript y templates relevantes

### 3.1 Capas globales

| Capa | Archivos | Función |
|---|---|---|
| Tokens | `static/css/base/variables.css` | Paleta, superficies, texto, bordes, radios, sombra y dimensiones del shell. |
| Shell | `base/layout.css`, `base/sidebar.css`, `base/topbar.css` | Grid principal, navegación lateral y encabezado. |
| WorkTabs | `base/workspace.css`, `base/workspace-breadcrumbs.css` | Pestañas, paneles, iframe y breadcrumbs. |
| Embebido | `base/embed.css` | Fondo, padding y primitivas de las vistas en iframe. |
| Componentes | `components/sipres-ui.css` + 12 archivos `components/ui/*.css` | Manifiesto de layouts, botones, datos, formularios, feedback, modal, dashboard y responsive. |
| Operación | `components/operational-surfaces.css` | Importa de nuevo Compras y Paquetería al final de la cascada embebida. |
| Feedback | `base/global_messages.css`, `base/loader.css` | Mensajes Django/iframe y overlay de carga institucional. |
| Legacy vacío | `static/css/main.css` | Cargado globalmente, pero tiene 0 líneas. |

### 3.2 JavaScript transversal

- Navegación y persistencia: `navigation-context.js`, `workspace-tabs.js`, `embed-navigation.js`, `sidebar-menu.js`, `workspace-breadcrumbs.js`.
- Mensajes y confirmaciones: `global_messages.js`, `sipres-modal.js`.
- Procesamiento: `loader.js`.
- Topbar/notificaciones: `topbar_notifications.js`.
- Limpieza de sesión cliente: `logout_cleanup.js`.

### 3.3 Orden efectivo de carga

**Documento padre:** `base.html:18-30` carga tokens → layout/sidebar/topbar/mensajes/workspace/dashboard → `main.css` vacío → loader → `sipres-ui.css` → CSS de la vista.

**Iframe:** `base_embed.html:16-23` carga tokens → embed/mensajes/loader → `sipres-ui.css` → CSS de la vista → `operational-surfaces.css`. La última capa vuelve a importar Compras y Paquetería (`operational-surfaces.css:1-10`), por lo que estas dos superficies tienen prioridad especial frente a `extra_css`.

Hay **115 templates que referencian `sipres-ui.css`**: los dos layouts base y 113 templates consumidores. Esos 113 consumidores lo vuelven a declarar aunque `base_embed.html:20` ya lo carga; por ejemplo, `recursos_humanos/trabajadores/index.html:18-21` y `sistema/usuarios/index.html:6-9`. Es una duplicación efectiva de inclusión/CSSOM, aunque la transferencia pueda resolverse desde caché.

## 4. Estilos globales ya disponibles

### 4.1 Identidad real

La fuente actual es `variables.css:1-104`:

- Primario real: `#0f61ff`, no `#0F62FF` exacto.
- Marino: `#001d6c`.
- Alternativo: `#201dfd`, no `#211DFE` exacto.
- Fondo: `#f8fafc`; superficie: `#ffffff`; texto: `#0f172a`.
- Semánticos: success, warning, danger e info con variantes soft.
- Radios: tarjeta 14 px, campo 8 px, botón 9 px, modal 16 px.
- Sombra base: `0 8px 24px rgba(15,23,42,.055)`.

La misma hoja conserva alias históricos (`--color-brand-*`, `--bg-*`, `--text-*`, `--primary`) y otra familia semántica (`--color-*`). Esto facilita compatibilidad, pero hoy permite que distintos módulos hablen dialectos distintos del mismo sistema.

### 4.2 Componentes compartidos comprobados

- Página, header, toolbar, cards y grids: `components/ui/layout.css`.
- Botones: `.sipres-btn*` y `.ui-btn-*` en `buttons.css:1-116`.
- Formularios: `.sipres-form*` y `.ui-form-*` en `forms.css:1-151`.
- Tablas/badges: `.sipres-table*` y `.ui-table*` en `data-display.css:1-165`.
- Estados vacíos: `empty-states.css`.
- Alertas/feedback: `feedback.css:1-112` y mensajes globales.
- Modal global: `templates/components/sipres_modal.html`, `sipres-modal.js`, `ui/modal.css`.
- Detalles, disclosure y dashboards: archivos homónimos del manifiesto.
- Imagen de material reutilizable: `templates/components/referencia_visual_material.html` y su CSS.

El manifiesto `sipres-ui.css:1-19` documenta explícitamente una migración gradual de `.rh-*`/`.ui-*`, lo que confirma que la coexistencia es intencional, pero aún incompleta.

## 5. Componentes reutilizables existentes

| Familia | Reutilizable ahora | Duplicaciones observadas |
|---|---|---|
| Botones | `.sipres-btn*`, con foco, disabled y tamaños | `.ui-btn-*`, `.btn-primary-sipres`, Bootstrap `.btn*` y botones específicos por módulo. |
| Formularios | `.sipres-form`, grid, field, label, help, error | `.ui-form-*`, Bootstrap puro y reglas propias de Compras, Finanzas, Paquetería, Ventas y Almacén. |
| Tablas | `.sipres-table*` y `.ui-table*` | Bootstrap `.table`, `almacen-ui-table`, tablas de autorización y documentos. |
| Cards | `.sipres-card*`, `.ui-card*`, dashboard cards | `compras-card`, `finanzas-card`, `proyectos-card`, inventory cards y cards de cotizador. |
| Badges | `.sipres-badge*`, `.ui-badge` | Bootstrap `text-bg-*`, estados de cotización, compras, almacén y workflows. |
| Headers | `sipres-page-header`, `ui-header` | Headers hero corporativos en Compras/Paquetería, header ligero en Finanzas y variantes de Ventas. |
| Feedback | Mensajes globales + `.sipres-alert*` | Bootstrap alerts y cajas de warning propias. |
| Loading | `window.SiPREsLoader` + overlay institucional | Overlays de RRHH y Dirección, spinners y estados de botón específicos. |
| Confirmación | `window.SiPREsModal` + modal compartido | Múltiples modales Bootstrap de dominio, correctamente necesarios en varios casos; algunos confirmatorios podrían converger. |

## 6. Estilos hardcodeados y duplicados

### 6.1 Métricas verificadas

| Patrón | Ocurrencias | Archivos |
|---|---:|---:|
| Hexadecimal CSS | 1 209 | 91 |
| `rgb/rgba/hsl/hsla` | 249 | 76 |
| `!important` | 452 | 41 |
| Gradientes | 32 | 11 |
| `backdrop-filter` | 8 | 6 |
| `z-index` | 51 | 27 |
| Width/height rígidos en px | 900 | 113 |
| `style="..."` en HTML | 81 | 18 templates |
| `<style>` en HTML | 6 | 6 templates |

No todos deben centralizarse. Dimensiones de imágenes, mapas, thumbnails y documentos imprimibles pueden ser legítimamente específicas. Sí son candidatos a token los colores semánticos repetidos, alturas de controles, radios, sombras, capas de overlay y espaciados de página/card.

### 6.2 Duplicaciones demostradas

- `static/css/modules/ventas/pages/resultados_almacen_index.css` y `static/css/modules/proyectos/resultados_almacen_index.css` son byte a byte idénticos (mismo SHA-256 `5efab058...`). Es deuda técnica comprobada.
- `base/topbar.css` contiene el panel de notificaciones, mientras `layout/topbar.css` contiene otra implementación de indicador/contador; este último no aparece referenciado por templates. No debe eliminarse hasta revisar consumidores indirectos/builds históricos.
- `main.css` se carga en `base.html:26` pero está vacío.
- Compras define una base visual en `compras.css:1-9` y una “Capa corporativa 2026” que vuelve a estilizar los mismos componentes en `:11-35`.
- El sistema de botones, tablas y formularios está duplicado dentro de la propia capa común (`.ui-*` y `.sipres-*`).

### 6.3 Inline legítimo y riesgoso

Los 38 `style=` de `templates/almacen/partials/modal_mapa_rack.html` representan coordenadas dinámicas (`--x`, `--y`, `--w`, `--h`): son un caso específico legítimo, sujeto a validación de valores. Los bloques `<style>` de PDFs/impresos son aislados y no deben migrarse automáticamente al Design System web. En cambio, estilos de dashboards, reglamento y formularios HTML ordinarios deben revisarse durante la migración.

## 7. Colores, fondos, blur y tipografía

### 7.1 Tendencia mayoritaria

La mayoría de vistas recientes usa sistema tipográfico nativo (`system-ui`, `Segoe UI`), superficies blancas, fondo gris azulado, texto slate y azul institucional. Los títulos suelen estar entre 1.6 y 2.1 rem, peso 800. Las cards usan radios de 12–18 px y sombra suave.

### 7.2 Desviaciones relevantes

- Compras y Paquetería usan headers hero en gradiente azul y decoración circular (`compras.css:11-35`, `paqueteria.css:3-18`).
- Finanzas usa encabezado ligero sin banner, documentado como decisión para no duplicar WorkTabs (`finanzas.css:17-55`).
- Ventas contiene experiencias muy especializadas y paletas locales; `autorizacion_cotizacion.css:1-6` crea tokens privados `--auth-*` y otra escala azul.
- Inventario usa un teal hardcodeado `#0f8faf` en encabezados (`almacen/components/inventory_ui.css:24`), separado de la paleta institucional.
- Mi Espacio (`calendario.css`) y trazabilidad de expedientes contienen decenas de colores directos.
- Glass/blur no es dominante: se concentra en autenticación, loader, sidebar y dos loaders especializados. Por tanto, el frontend actual es **híbrido**, no un sistema glass uniforme.

No debe concluirse aún cuál de estas expresiones será la definitiva. Las capturas deben aclarar si los hero de Compras/Paquetería son referencia o excepción.

## 8. Auditoría de loaders

### 8.1 Sistema global

El overlay está presente tanto en padre como en iframe (`base.html:103-112`, `base_embed.html:58-67`). `loader.js:1-133` ofrece una API tokenizada (`show`, `hide`, `reset`), demora por defecto de 250 ms, `aria-busy`, prevención de doble submit, deshabilitación diferida de submitters y reset en `pageshow`. `loader.css:46-53` atiende `prefers-reduced-motion` ocultando GIF y quitando blur.

### 8.2 Duplicaciones y riesgos

- RRHH mantiene `asistencias_loader.js/css`, crea dinámicamente otro overlay con el mismo GIF y escucha atributos parcialmente distintos.
- Dirección mantiene `excel_download_loader.js/css` con otro overlay de `z-index:999999`.
- Ventas usa spinners locales para búsquedas SAT, validaciones, imágenes y guardado. Estos son estados locales válidos, pero no comparten un contrato de botón/loading.
- `loader.js` necesita que quien invoque manualmente la API llame `hide(token)`; no posee timeout de seguridad. Para navegaciones ordinarias, `pageshow` recupera; para AJAX defectuoso un overlay podría quedar activo.
- El padre y cada iframe pueden presentar overlays independientes. Un loader del iframe queda limitado visualmente al panel; esto es correcto para operación local, pero debe documentarse para evitar dos overlays simultáneos.
- Loader, mensajes globales y loaders especializados comparten `z-index:999999`, sin escala de capas definida.

### 8.3 Estrategia futura

Conservar `SiPREsLoader` como autoridad; documentar tres modos: navegación/formulario (overlay), operación AJAX de bloque (overlay tokenizado) y acción local (spinner de botón/componente). Adaptar RRHH y Dirección gradualmente a la API, añadir contrato de finalización/abort y un token global de z-index. No crear un cuarto sistema.

## 9. Auditoría de modales globales

El componente global existe y es funcional:

- HTML semántico Bootstrap: `sipres_modal.html:1-71`.
- Variantes, input requerido, editor, callbacks y protección de doble confirmación: `sipres-modal.js:4-242`.
- Presentación: `ui/modal.css:1-56`.

El repositorio también contiene modales legítimos de dominio: edición de cotización, SAT, imágenes, eventos, filtros, documentos, productos y preparación. No son duplicados automáticos del confirmador. Hay además un modal de mapa de racks no Bootstrap, necesario por su lienzo especializado. La futura integración debe normalizar superficie/header/footer/foco, sin reemplazar sus flujos.

Riesgos:

- El modal global se incluye tanto en padre como en cada iframe; esto es necesario para acciones locales, pero cada documento mantiene su propia instancia.
- `ui/modal.css:11` usa fondo claro directo y no define variante oscura.
- Algunos templates aplican `.sipres-modal` a `.modal-content` en vez del contenedor, lo cual cambia la semántica del selector (ej. `ventas/cotizaciones/detail.html:1940-1944`).
- El mapa de racks usa `z-index:2100`; otros modales/overlays operan con 1024–999999. Hace falta una escala formal.

## 10. WorkTabs e iframes

### 10.1 Arquitectura real

- Padre: `base.html:39-71`; WorkTabs y breadcrumbs viven sobre `workspaceBody`.
- Paneles dinámicos: `workspace-tabs.js:151-245` crea botón, panel e iframe.
- Contexto y URL profunda: sessionStorage V2 en `workspace-tabs.js:73-93`; mensajes confiables y validación same-origin/fuente en `:281-389`; normalización/sanitización en `navigation-context.js:4-154`.
- Iframe: `base_embed.html`, publica título/contexto con `embed-navigation.js:17-100`.
- Mi Espacio se renderiza en el padre sin iframe; los demás módulos usan aislamiento documental.

### 10.2 Consecuencias para el Design System

Las variables y componentes deben cargarse explícitamente en **ambos** layouts; una clase definida solo en el padre no cruza al iframe. El patrón actual ya lo hace con `variables.css`, loader y `sipres-ui.css`, por lo que es una base correcta. Los componentes especializados deben seguir cargándose por página para no inflar todos los iframes.

### 10.3 Problemas comprobados

- `base_embed.html` no incluye un `<meta name="viewport">`; solo 4 templates de todo el repositorio declaran uno y Finanzas lo inyecta localmente (`finanzas/index.html:9-12`). Esto compromete la previsibilidad responsive de la mayoría de vistas embebidas.
- En móvil, `workspace.css:128-207` fija/oculta overflow y después `:247-267` lo cambia a `visible !important`; son reglas contradictorias que requieren prueba real de scroll.
- `workspace.css` concentra 54 `!important`, principalmente en responsive, lo que encarece futuras extensiones.
- `operational-surfaces.css` se carga después del CSS de vista para forzar Compras/Paquetería; es una excepción de cascada explícita, no una arquitectura generalizable.

## 11. Modo claro y oscuro

### 11.1 Evidencia

Se encontraron selectores oscuros con **tres mecanismos distintos**:

- `[data-bs-theme="dark"]`: Compras, Paquetería, Finanzas, RRHH y una pantalla de Ventas.
- `html[data-theme="dark"]` y `body.theme-dark`: solo breadcrumbs.
- `@media (prefers-color-scheme: dark)`: catálogo de productos.

No se encontró JavaScript global que establezca/persista `data-bs-theme`, `data-theme` o `theme-dark`, ni una clave de tema en `localStorage`. `localStorage` se usa para sidebar, notificaciones, catálogo y limpieza de logout, no para tema. Por tanto, la promesa de modo oscuro es **parcial y no centralizada** en el código inspeccionado.

### 11.2 Impacto

Muchos componentes comunes fijan superficies claras (`embed.css:40-45`, `ui/modal.css:8-13`, `topbar.css:111-168`, `data-display.css:97-122`). Aunque Bootstrap cambie sus variables, esos valores permanecen claros. No puede declararse compatibilidad oscura transversal sin una prueba y un controlador de tema únicos.

## 12. Matriz de consistencia visual por módulo

| Módulo | Diseño predominante | Componentes/carga | Oscuro | Duplicación/deuda | Riesgo de refactor |
|---|---|---|---|---|---|
| Mi Espacio | Dashboard/calendario propio, plano con sombras | Bootstrap + `calendario.css` | No comprobado | Muchos colores locales; modales propios | Alto por densidad e interacción. |
| Sistema | `.ui-*` institucional | `sipres-ui` + `sistema.css` | No comprobado | Recarga `sipres-ui`; spinner adicional en roles | Medio. |
| Dirección | Mezcla `.ui-*`, Ventas y Compras | Varias hojas cruzadas | Parcial vía CSS importado | Dependencia visual inter-módulo | Alto. |
| Ventas | Sistema modular propio y muchas capas de página | `ventas.css` + hasta 10 hojas en detalle | Puntual | Mayor volumen, 116 `!important` solo en preview | Muy alto. |
| Proyectos | Cards operativas claras y hojas por flujo | Global + hojas específicas | No comprobado | Comparte/copias CSS de Ventas | Alto. |
| Almacén | Mezcla institucional, inventario y mapas | `almacen.css` + 28 hojas | Solo productos/paquetería parcial | Teal propio, componentes muy especializados | Muy alto. |
| Compras | Bootstrap + capa corporativa hero | `compras.css`, además recargado al final | Parcial explícito | Dos capas en una hoja; minificación manual | Alto. |
| Finanzas | Bootstrap + dashboard ligero | `finanzas.css` | Parcial explícito | Reimplementa tabla/card/filtros | Medio (superficie aún pequeña). |
| RRHH | `.ui-*` compartido + páginas densas | `sipres-ui`, `recursos_humanos.css` | Parcial en hover | Recarga global; loader propio | Alto. |
| Reglamento | UI propia autocontenida | `checklist_induccion.css` | No comprobado | Colores/superficies directos | Medio-alto. |
| Accounts | Glass/gradientes y animación | `auth.css` | No comprobado | Experiencia distinta, en parte legítima | Medio; tratar aparte. |

## 13. Hallazgos numerados y priorizados

| ID | Prioridad | Categoría / evidencia | Impacto | Recomendación | Certeza |
|---|---|---|---|---|---|
| CSS-001 | Crítica | **Tema fragmentado.** Tres selectores oscuros y ningún controlador global localizado; `workspace-breadcrumbs.css:58-63`, `productos_index.css:140`, `compras.css:33-35`. | Componentes claros dentro de tema oscuro; experiencia no determinista entre padre/iframe. | Definir contrato de tema único y propagación al iframe antes de migrar colores. | Alta. |
| CSS-002 | Alta | **Doble API compartida.** `.ui-btn-*` y `.sipres-btn*` conviven en `ui/buttons.css:1-116`; patrón equivalente en forms/data. | Cada módulo elige otra altura, radio, estados y nomenclatura. | Elegir API canónica después de capturas y mantener alias de compatibilidad durante la migración. | Alta. |
| CSS-003 | Alta | **Carga duplicada.** `base_embed.html:20` carga `sipres-ui.css` y 113 templates consumidores lo vuelven a declarar; ej. RRHH `trabajadores/index.html:18-21`. | CSSOM/cascada duplicada, mantenimiento confuso y riesgo de distinto orden. | Retirar referencias locales solo tras una prueba de consumidores; el layout debe ser la autoridad. | Alta. |
| CSS-004 | Alta | **Responsive embebido incompleto.** Falta viewport en `base_embed.html:6-14`; solo cuatro templates lo incluyen. | Escala y breakpoints inconsistentes en móvil/iframe. | Incorporar viewport al layout en una fase aprobada y retirar parches locales. | Alta. |
| CSS-005 | Alta | **Cascada excepcional de Compras/Paquetería.** `base_embed.html:22-23`, `operational-surfaces.css:1-10`. | La hoja de vista puede ser anulada por una recarga posterior; patrón difícil de razonar. | Versionar assets en despliegue y devolver el orden a base → componente → módulo → página. | Alta. |
| CSS-006 | Alta | **Escala de overlays ausente.** 51 `z-index`; loader/mensajes/RRHH/Dirección usan 999999; mapa 2100; sidebar 9999/10060. | Colisiones de modal, toast, drawer y loader, especialmente entre contextos. | Crear tokens de capas y matriz padre/iframe/modal/overlay/toast. | Alta. |
| CSS-007 | Alta | **Loader paralelo.** Global `loader.js`, RRHH `asistencias_loader.js` y Dirección `excel_download_loader.js`. | UX distinta y riesgo de overlays simultáneos o persistentes. | Adaptar los especializados a `SiPREsLoader`; conservar spinners locales para AJAX. | Alta. |
| CSS-008 | Alta | **Responsive WorkTabs contradictorio.** `workspace.css:128-207` usa overflow oculto/fijo; `:247-267` fuerza visible. | Scroll doble, clipping o altura incorrecta en móvil; requiere navegador. | Resolver con pruebas padre+iframe en tamaños objetivo, no añadiendo más `!important`. | Alta. |
| CSS-009 | Media-alta | **Hardcodes extensos.** 1 209 hex en 91 CSS; trazabilidad Ventas 63, Mi Espacio 57, RRHH expedientes 51. | Oscuro/branding y semánticos divergen. | Migrar primero colores semánticos/superficies repetidos; conservar geometría de dominio. | Alta. |
| CSS-010 | Media-alta | **Deuda de especificidad.** 452 `!important`; principales: `ventas/preview.css` 116, `sidebar.css` 62, `ui/responsive.css` 51, `workspace.css` 54. | Cambios globales impredecibles y regresiones. | Definir capas y scopes; reducir solo al migrar cada consumidor. | Alta. |
| CSS-011 | Media | **Duplicado exacto.** CSS de resultados de Almacén copiado en Ventas y Proyectos (SHA idéntico). | Correcciones divergentes futuras. | Extraer a componente compartido tras confirmar ambos templates. | Alta. |
| CSS-012 | Media | **Identidad de inventario separada.** `inventory_ui.css:24` usa teal `#0f8faf`. | Almacén no coincide con primario global. | Validar visualmente si es código semántico o legado antes de tokenizar. | Alta. |
| CSS-013 | Media | **Modal global claro.** `ui/modal.css:1-14` fija superficie/encabezado claros. | Incompatibilidad con dark; los modales locales no comparten acabado. | Añadir tokens de modal y guía de integración, sin sustituir modales funcionales. | Alta. |
| CSS-014 | Media | **Animación reducida parcial.** Solo loader, Compras y Finanzas declaran `prefers-reduced-motion`. | Usuarios sensibles siguen recibiendo animaciones en auth, mapas, mensajes y Ventas. | Token/mixin de movimiento y fallback global prudente. | Alta. |
| CSS-015 | Media | **Foco no homogéneo.** `.sipres-btn` tiene `focus-visible`, pero search/forms usan `outline:none/0` (`ui/search.css:27`, `ui/forms.css:116-123`) y no todos los icon buttons tienen reemplazo visible. | Riesgo de navegación por teclado deficiente. | Inventario visual de foco y criterio WCAG antes de refactor. | Alta. |
| CSS-016 | Media | **Feedback duplicado.** Mensajes globales, `.sipres-alert`, `.ui-warning-box` y Bootstrap alerts. | Semántica visual distinta y anuncios accesibles inconsistentes. | Definir cuándo usar toast global, alert persistente y validación inline. | Alta. |
| CSS-017 | Media | **Topbar legado.** `css/layout/topbar.css` no aparece referenciado; `base/topbar.css` implementa el mismo dominio. | Riesgo de editar el archivo equivocado. | Marcar como candidato obsoleto; no borrar hasta comprobar builds/consumidores externos. | Media-alta. |
| CSS-018 | Baja | **Asset vacío.** `main.css` tiene 0 líneas y se carga en `base.html:26`. | Ruido y request/entrada de manifiesto innecesaria. | Retirar en una fase de limpieza validada. | Alta. |
| CSS-019 | Media | **Mensajes animados sin reducción.** `global_messages.css:28-38,124-134`. | Movimiento no controlado por preferencia. | Desactivar animación con media query y conservar anuncio accesible. | Alta. |
| CSS-020 | Pendiente | **Contraste real.** Hay combinaciones directas y transparencias, pero no se midieron contra fondos renderizados. | Posibles incumplimientos WCAG. | Medir en navegador con estados claro/oscuro y datos reales; no inferir aprobación desde CSS. | Media. |

## 14. Propuesta de arquitectura del Design System

Esta es una arquitectura conceptual, no una decisión visual final:

```text
static/css/
  tokens/
    primitive.css        # paleta, escalas, tipografía, spacing, radios
    semantic.css         # surface/text/border/action/status
    themes.css           # claro/oscuro bajo un solo atributo
    layers.css           # z-index, motion, control heights
  foundations/
    reset.css
    typography.css
    focus.css
    bootstrap-bridge.css
  components/
    buttons.css
    forms.css
    tables.css
    cards.css
    badges.css
    alerts.css
    empty-states.css
    modal.css
    loader.css
    page-header.css
    navigation.css
  layouts/
    shell.css
    embed.css
    workspace.css
    dashboard.css
    list.css
    detail.css
    form.css
  modules/
    ...solo especializaciones de dominio...
```

Principios:

1. Una API pública canónica, con alias temporales para `.ui-*` y `.sipres-*`.
2. Bootstrap como infraestructura, no como tercer lenguaje visual sin puente.
3. Tokens semánticos separados de primitivas; los módulos consumen semánticos.
4. Mismo paquete de tokens/componentes en padre e iframe; CSS especializado bajo demanda.
5. Componentes Django compartidos para header, toolbar, tabla vacía y acciones, sin imponer un motor frontend.
6. Mapas, calendarios, PDFs, timelines, editores y visualizaciones permanecen específicos.
7. Asset versioning por pipeline/deploy, no mediante “última capa” que reimporte módulos.

## 15. Estrategia progresiva de refactorización

### Etapa A — Auditoría actual

Este documento. No hay cambios visuales ni funcionales.

### Etapa B — Diagnóstico mediante capturas

Comparar código y render real en padre/iframe, claro/oscuro, escritorio/móvil. Determinar qué superficies son referencia y cuáles deuda.

### Etapa C — Definición visual

Aprobar: paleta exacta, densidad, superficie plana/blur/híbrida, tipografía, radio, sombra, altura de control, tablas, headers, loaders, foco y tema.

### Etapa D — Componentes globales

Primero tokens/tema/capas; después botones, campos, cards, tablas, badges, alerts y loader. Mantener compatibilidad y pruebas visuales.

### Etapa E — Migración progresiva

Orden sugerido:

1. Layouts base, viewport, tema, z-index y carga de assets.
2. Finanzas (superficie pequeña y nueva) como piloto.
3. Sistema y RRHH (alto uso de `.ui-*`) para validar alias.
4. Compras y Paquetería (capa corporativa explícita) eliminando la excepción de carga.
5. Proyectos y Dirección, por dependencias cruzadas.
6. Almacén, separando componentes comunes de mapas/inventario.
7. Ventas por subflujos, nunca como cambio monolítico.
8. Mi Espacio, Accounts, impresos/PDF al final y con criterios propios.

### Etapa F — Regresión visual y funcional

Matriz de navegadores/tamaños, padre e iframe, WorkTabs, sidebar, permisos, foco, overlays, modales, mensajes, loaders, tablas densas, estados vacíos y temas. No eliminar CSS legado hasta demostrar ausencia de consumidores.

## 16. Riesgos y dependencias

- La migración de CSS puede afectar elementos funcionales identificados por clases; antes de renombrar, buscar selectores en JS.
- Los iframes requieren distribución duplicada de recursos, no herencia desde el padre.
- Las hojas de Ventas y Almacén contienen geometría de negocio que no debe confundirse con estilo genérico.
- PDFs/impresos tienen ciclo y medio distintos; no deben heredar indiscriminadamente el CSS web.
- `:has()` se usa en superficies recientes; confirmar navegadores institucionales.
- CDN es una dependencia de ejecución. Su disponibilidad/caché debe evaluarse, pero queda fuera de esta auditoría estática.
- No se midió CSS coverage, tiempo de estilo, layout shift ni contraste en navegador. Cualquier conclusión de rendimiento visual sigue pendiente.

## 17. Recomendaciones para revisar las capturas posteriores

Capturar cada pantalla en 1440×900, 1024×768 y aproximadamente 390×844 cuando sea viable; registrar si está en padre o iframe y el tema. Prioridad:

1. Shell completo: login, Mi Espacio, sidebar abierto, topbar/notificaciones, diez WorkTabs y breadcrumbs largos.
2. Sistema: `/sistema/usuarios/`, `/sistema/roles/` y un formulario de permisos.
3. Ventas: `/ventas/cotizaciones/`, detalle de una cotización, formulario, autorización, expedientes, Site Surveys y control de folios.
4. Dirección: `/direccion/autorizaciones/`, detalle económico y dashboard ejecutivo.
5. Proyectos: revisión de cotización, programación de visita y resultados de Almacén.
6. Almacén: `/almacen/productos/`, detalle/formulario, requisiciones pendientes, orden de preparación, mapa de racks y `/almacen/paqueteria/` con detalle.
7. Compras: dashboard, solicitudes, captura de propuesta, comparativo, adjudicación, orden y pago.
8. Finanzas: `/finanzas/`, `/finanzas/emisores/`, detalle y formulario de configuración.
9. RRHH: dashboard, trabajadores, expediente, asistencias, vacaciones y un modal de filtros.
10. Reglamento: checklist de inducción y detalle.
11. Estados transversales: vacío, error de validación, 403, alerta, mensaje global, modal global, loader global, spinner local, disabled y tabla con overflow.
12. Modo oscuro, si existe una vía real de activación en la interfaz; si no existe, documentar esa ausencia en vez de forzar atributos por consola como evidencia de usuario.

## 18. Decisiones visuales que debe aprobar el usuario

1. Paleta exacta aprobada (`#0f61ff/#201dfd` actuales frente a referencias históricas).
2. Superficie plana, glass o híbrida, y dónde se permiten blur/gradientes.
3. Densidad: compacta ERP frente a cards amplias.
4. API visual canónica y período de compatibilidad `.ui-*`/`.sipres-*`.
5. Header estándar: ligero o hero; excepciones por módulo.
6. Tabla estándar: encabezado neutro o marino; densidad y acciones.
7. Radio, sombra y elevación aprobados.
8. Política y controlador de modo oscuro.
9. Jerarquía de loaders, mensajes y modales.
10. Tratamiento de Accounts, PDFs, mapas, calendario y otras experiencias especializadas.

---

### Cierre de auditoría

La unificación es técnicamente viable sin reescribir SiPREs: ya existen tokens, un manifiesto compartido, layouts centralizados, componentes globales, WorkTabs con protocolo seguro y un loader/modal reutilizables. El trabajo debe concentrarse en **hacer una sola autoridad de esas piezas**, no en crear otra biblioteca paralela. La decisión visual definitiva queda deliberadamente pendiente de las capturas y aprobación del propietario.
