# Implementación SiPREs UI 2.0 — UI-2C

**Fecha:** 2026-11-14\
**Rama:** `feat/finanzas`\
**Estado:** código preparado; sin pruebas, Django, Docker, navegador ni despliegue ejecutados.

## 1. Alcance

UI-2C migra únicamente siete pantallas:

1. Panel principal de Almacén.
2. Productos/Inventario.
3. Existencias.
4. Ubicaciones.
5. Panel principal de Compras.
6. Solicitudes de Compra.
7. Comparativo de proveedores.

No se cambiaron datos, reglas, rutas, filtros, permisos, cálculos, formularios ni JavaScript.

## 2. Arquitectura aplicada

- `.sipres-*` continúa como API canónica.
- Las clases históricas de cada módulo se conservan para no romper consumidores.
- Almacén integra componentes compartidos y mantiene CSS por página.
- Compras usa el scope `.compras-ui2c`; `ui2c.css` se importa después de `compras.css` mediante `operational-surfaces.css`.
- La capa nueva no selecciona pantallas de Compras que no tengan `.compras-ui2c`.
- No se agregaron tokens: se reutilizaron superficies, texto, bordes, radios, foco, acento y sombras existentes.

## 3. Cambios por pantalla

### Almacén — Panel principal

- Encabezado migrado al patrón institucional.
- Tarjetas operativas compactadas sin elevarse ni usar sombra decorativa.
- Espacios y panel inferior reducidos de forma acotada.
- Se conservan enlaces, contadores, asistente y layout responsive existente.

### Almacén — Productos

- Encabezado y acciones institucionales.
- Filtro compacto con controles intactos.
- Tabla con cabecera azul institucional y densidad aprobada.
- Acciones `Ver` y `Editar` usan botones compartidos.
- Estado vacío y paginación normalizados.
- Fotografías, mapa de rack, loader y permisos permanecen intactos.

### Almacén — Existencias

- Encabezado, acción principal, filtros y tabla unificados.
- Resumen de posiciones conserva su advertencia de unidades incompatibles.
- Se eliminó visualmente la cabecera teal a favor del token institucional.
- IDs y atributos `data-*` usados por `existencias_index.js` no cambiaron.

### Almacén — Ubicaciones

- Encabezado, filtros, tabla, acciones y estado vacío unificados.
- Se conservan selects, parámetros GET, modal de mapa y geometría física.
- No se modificaron formularios ni detalle de ubicación.

### Compras — Panel principal

- Hero con gradiente sustituido por encabezado plano dentro del scope UI-2C.
- KPI reducidos a tarjetas compactas sin decoración circular.
- Solicitudes recientes adopta tabla y estado vacío institucionales.

### Compras — Solicitudes

- Encabezado plano.
- Barra de filtros en grid responsive, conservando `q`, `origen` y `estado`.
- Tabla y acciones de fila institucionales.
- Paginación compacta sin cambiar parámetros.

### Compras — Comparativo

- Encabezado institucional con estado separado y contexto funcional.
- Tabla compleja conserva todos sus campos, formularios, importes y decisiones.
- Estado vacío por partida normalizado.
- Cards, alertas y acciones Bootstrap densas reciben un puente visual acotado.
- La tabla mantiene scroll interno y ancho mínimo para no truncar información económica.

## 4. CSS utilizado

### Compartido

- `components/ui/layout.css`
- `components/ui/buttons.css`
- `components/ui/forms.css`
- `components/ui/data-display.css`
- `components/ui/empty-states.css`

### Almacén

- `modules/almacen/almacen.css`
- `modules/almacen/pages/index.css`
- `modules/almacen/components/inventory_ui.css`
- `modules/almacen/pages/productos_index.css`
- `modules/almacen/pages/existencias_index.css`
- `modules/almacen/pages/ubicaciones_index.css`

### Compras

- `modules/compras/compras.css` permanece como compatibilidad.
- `modules/compras/ui2c.css` contiene solo overrides bajo `.compras-ui2c`.
- `components/operational-surfaces.css` importa UI-2C después de la hoja heredada.

## 5. Compatibilidad

- Los layouts padre/iframe no cambiaron salvo la versión de caché de `operational-surfaces.css`.
- WorkTabs, breadcrumbs, loader, modal y tema mantienen sus contratos.
- No se retiraron `.ui-*`, Bootstrap ni CSS de módulo.
- Los mapas de rack y documentos imprimibles no se modificaron.
- Las pantallas aprobadas de RRHH, Dashboard Ejecutivo, Mi Espacio, Checklist y Reglamento no fueron tocadas.
- La corrección de fecha automática del Checklist y sus pruebas permanecen en el worktree.

## 6. Riesgos y revisión pendiente

1. La doble importación histórica de Compras sigue presente; UI-2C resuelve prioridad sin eliminarla todavía.
2. El comparativo necesita revisión con textos largos, múltiples monedas y muchas ofertas.
3. Los filtros de Ubicaciones deben revisarse especialmente a 1200/1024 px.
4. Los botones del parcial de mapa de racks conservan estilo especializado.
5. No se validó el resultado en modo oscuro.
6. No se ejecutó ninguna prueba o comprobación de sintaxis por restricción expresa.

## 7. Procedimiento de reversión

La reversión es solo de código:

1. Retirar `modules/compras/ui2c.css` y su import en `operational-surfaces.css`.
2. Restaurar las siete plantillas y cuatro CSS de página listados en el diff UI-2C.
3. Restaurar la clave de versión anterior de `operational-surfaces.css` en `base_embed.html`.

No requiere migraciones, restauración de base ni cambios de datos. Debe hacerse sobre el diff selectivo de UI-2C, nunca mediante `git reset`, `clean` o restauración masiva, porque el worktree contiene cambios legítimos anteriores.

## 8. Validación manual requerida

- Encabezados y acciones a 1440/1200/1024/768/375 px.
- Tablas con datos vacíos, habituales y textos largos.
- Scroll exclusivamente dentro del wrapper de tabla.
- Filtros GET y limpieza.
- Permisos que ocultan acciones.
- Mapas de rack, loaders y navegación embebida.
- Comparativo con candidatos, alternativas, evidencias y estados económicos.
- Teclado, foco, contraste y lector de pantalla en estados vacíos.
