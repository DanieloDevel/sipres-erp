# SiPREs — candidato de datos para Nephos 2026-11-05

Esta liberación parte del respaldo institucional del 22 de octubre y del Excel
autorizado de Almacén Principal. El SQL y el Excel son privados y están
excluidos de Git.

## Flujo reproducible

1. Restaurar el SQL de origen en una MariaDB 11.4 aislada.
2. Ejecutar `python manage.py migrate --noinput` con el código de esta rama.
3. Validar y aplicar la depuración antes de cargar inventario:

   ```bash
   python manage.py depurar_base_nephos --validar
   python manage.py depurar_base_nephos \
     --aplicar --confirmar DEPURAR_COPIA_INSTITUCIONAL_NEPHOS
   ```

4. Validar el Excel por su SHA-256 y cargarlo con un superusuario institucional
   ya existente:

   ```bash
   python manage.py importar_inventario_inicial_nephos \
     --archivo /ruta/privada/inventario.xlsx \
     --sha256 SHA256_AUTORIZADO --validar

   python manage.py importar_inventario_inicial_nephos \
     --archivo /ruta/privada/inventario.xlsx \
     --sha256 SHA256_AUTORIZADO --actor USUARIO_EXISTENTE \
     --aplicar --confirmar IMPORTAR_INVENTARIO_INICIAL_NEPHOS_716
   ```

Los comandos de escritura se niegan fuera de
`config.settings_docker_servidor`, `db_limpio` y
`sipres_docker_curado`. La excepción de laboratorio exige simultáneamente una
base efímera bajo `/tmp`, un socket efímero y una variable explícita.

## Resultado local comprobado

- 183 tablas y 214 migraciones.
- 25 usuarios, 19 trabajadores, 23 perfiles, 39 roles y 490 asignaciones de
  permisos por rol.
- 716 fichas de producto, 709 existencias y 709 movimientos iniciales.
- Siete fichas sin saldo, identificadas por el texto del Excel; no tienen
  movimiento ni cantidad inventada.
- 410 ubicaciones después de crear seis referencias declaradas por el Excel.
- Cero sesiones, cotizaciones, compras u operaciones históricas de esos
  módulos.
- 480 relaciones de clave foránea comprobadas, sin referencias huérfanas.

El saldo `0.163 kg` se conserva mediante precisión de milésimas en existencia
y movimientos. La migración `almacen.0041` es aditiva respecto de la
`almacen.0040` local.

## Respaldo y recuperación

El dump final debe generarse con `--single-transaction --quick --routines
--triggers --events --hex-blob`, guardarse fuera del repositorio con permisos
`0600` y acompañarse de SHA-256. Antes de sustituir una instalación existente,
respaldar su SQL, registrar imagen y volúmenes, y detener solamente el proyecto
SiPREs. No usar `docker compose down -v`.

La recuperación no es una migración inversa: se conserva la instalación
anterior detenida y se restaura su respaldo en un volumen nuevo tras una
decisión explícita. Consultar `docker/SERVIDOR.md` para el arranque cerrado y
las comprobaciones de salud.
