# SiPREs — contexto operativo breve

Actualizado: 29-10-2026.

IMPORTANTE: confirmar siempre el estado real con Git y el código
antes de implementar. Este documento resume el contexto, pero
no sustituye la revisión de los archivos involucrados.

## Git y entregables

Rama:
fix/ventas-cotizadores-roles-adicionales

Commits relevantes:

- f1f5b07: elegibilidad de cotizadores.
- d9518a2: Etapa 1 del registro híbrido.
- 22f94d6: Etapa 2A, administración de reservas de folios.
- ec741fd: conciliación de series y protección del corte histórico.
- 9360390: vinculación manual de Site Survey con expedientes.
- 203c909: representación dinámica de folios y versiones.

Las tres últimas funcionalidades están registradas en commits
independientes y fueron verificadas en árboles Git aislados.

No realizar push, despliegues ni migraciones sin autorización.

## Arquitectura esencial

Registro y conciliación de folios:
- apps/ventas/models.py
- apps/ventas/services/folios_cotizacion.py
- apps/ventas/views_folios.py
- apps/ventas/forms_folios.py
- apps/ventas/test_folios_registro.py
- apps/ventas/test_folios_ui.py

Representación de folios:
- apps/ventas/models.py
- apps/ventas/views.py
- apps/ventas/test_folio_representacion.py
- templates/ventas/

Auditoría:
- apps/sistema/services/auditoria_ventas.py

Site Survey:
- apps/ventas/forms.py
- apps/ventas/views.py
- apps/ventas/api_views.py
- apps/ventas/services/site_survey_ingestion.py
- apps/ventas/test_importar_site_survey.py
- templates/ventas/site_surveys/
- static/js/modules/ventas/cotizaciones/importar_site_survey.js

Conservar idempotencia, validación de referencias,
confirmación de vinculación y revisión obligatoria antes de cotizar.

## Laboratorio local

Contenedor:
sipres-folios-ui-db-temporal

MariaDB:
127.0.0.1:13307

Base persistente de laboratorio:
sipres_folios_ui_sandbox

Credenciales privadas:
~/.cache/sipres-folios-tests/mariadb.env

No mostrar ni incorporar credenciales al repositorio.

Serie ficticia:
LAB_XAL

Corte histórico protegido:
10000

Estado de laboratorio comprobado durante las pruebas manuales:

- LAB/XAL-10001: reservado para Excel.
- LAB/XAL-10002: cotización SiPREs con versiones V1, V2 y V3.
- LAB/XAL-10003: cancelado en Excel.
- LAB/XAL-10004: siguiente consecutivo esperado en aquel momento.

Los datos del laboratorio pueden cambiar; volver a consultarlos
antes de realizar nuevas operaciones.

Expediente utilizado en pruebas:
EXP-2026-00001

Se probó la importación de un Site Survey JSON sin referencia
a SiPREs, su vinculación manual confirmada, revisión y
creación de cotización.

La serie institucional GDS/XAL no debe utilizarse
sin la conciliación y autorización correspondientes.

## Verificaciones realizadas

Commit ec741fd:
29 pruebas aisladas aprobadas.

Commit 9360390:
16 pruebas aisladas aprobadas.

Commit 203c909:
50 pruebas aisladas aprobadas.

Las pruebas se ejecutaron utilizando copias aisladas
obtenidas del índice de Git y una base temporal de Django.

Script disponible:

bash scripts/probar_sandbox.sh apps.ventas.test_importar_site_survey

El usuario ejecuta las pruebas manualmente.
Codex no debe ejecutar pruebas ni levantar contenedores,
salvo autorización expresa.

No ejecutar suites especiales de cuentas de trabajadores
o preparación de usuarios GDS sin configuración específica.

## Restricciones operativas

- No modificar ni conectar Nephos sin autorización.
- No modificar datos institucionales ni respaldos.
- No activar la serie GDS/XAL.
- No ejecutar migraciones sobre bases persistentes sin autorización.
- No hacer push ni desplegar automáticamente.
- Preservar siempre los cambios locales existentes.
- Mantener los cambios acotados a la solicitud actual.

## Próximo trabajo

El desarrollo de conciliación, vinculación Site Survey
y representación de folios está registrado localmente.

Antes de nuevas tareas:

1. Revisar git status --short.
2. Consultar los commits recientes.
3. Confirmar el estado funcional y la configuración del laboratorio.
4. Definir el alcance concreto del siguiente cambio.
5. Validar exclusivamente en sandbox.
