# SiPREs — instrucciones breves para Codex

- ERP Django / MariaDB. Trabajar solamente en el repositorio local y en el alcance de la solicitud.
- Antes de editar: consultar `git status --short` y leer `docs/CODEX_ESTADO.md` para recuperar el contexto. Verificar contra el código cualquier detalle relevante que pueda haber cambiado.
- Exploración selectiva: usar `rg -n` y leer solo archivos/funciones implicados. No recorrer todo el repositorio ni releer modelos o vistas completos salvo necesidad justificada.
- Preservar cambios existentes sin commit; no sobrescribir trabajos de otras etapas.
- No modificar ni conectar Nephos, datos institucionales, respaldos, otros contenedores o series GDS/XAL sin autorización explícita.
- No ejecutar migraciones, importaciones de datos, escrituras en bases persistentes, commits ni push sin autorización.
- Crear y ajustar pruebas automatizadas cuando corresponda, pero no ejecutar suites largas por defecto: entregar los comandos para que el usuario las ejecute en sandbox. Solo ejecutar verificaciones estáticas ligeras (`git diff --check`, `python -m compileall`, `manage.py check` si se autoriza el entorno) cuando sean relevantes.
- En cada tarea: realizar un cambio acotado, informar archivos tocados, riesgos y comandos exactos de verificación. Evitar investigaciones repetidas y prompts extensos.
- Si se necesita más contexto, pedir específicamente el archivo/documento relevante; no asumir que el resumen sustituye la lectura del código para cambios delicados.

## Política de pruebas y consumo de tokens

- Codex se encarga principalmente de implementar código.
- Puede crear o modificar pruebas automatizadas.
- NO debe ejecutar pruebas, regresiones, pytest,
  manage.py test ni comandos equivalentes.
- NO debe ejecutar servidores ni levantar contenedores.
- El usuario ejecutará las pruebas manualmente.
- Al finalizar, Codex debe entregar los comandos
  necesarios para validar los cambios.
- Solo ejecutará pruebas si el usuario lo autoriza
  expresamente en la solicitud actual.
- Las instrucciones de no ejecutar pruebas tienen
  prioridad sobre cualquier rutina habitual de
  validación del agente.