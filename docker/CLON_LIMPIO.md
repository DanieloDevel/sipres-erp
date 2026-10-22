# Laboratorio `sipres_docker_limpio`

Este procedimiento nunca usa `db_sipres(1).sql`. El único origen permitido es
la base viva `sipres_docker`; el único destino es una instancia MariaDB separada
con base `sipres_docker_limpio`.

## Preparación privada

Copiar `docker/limpio.env.example` fuera del repositorio y sustituir los tres
valores. La `SECRET_KEY` debe ser nueva: no afecta hashes de contraseñas ni datos
de modelos, pero invalida sesiones, enlaces firmados y contextos temporales
creados con la clave anterior. No se encontraron campos cifrados con la clave de
Django. El entorno limpio usa cookies diferentes y desactiva correo, API de Site
Survey, Gemini y enlaces externos.

```bash
export SIPRES_ORIGEN_ENV_FILE=/ruta/privada/origen.env
export SIPRES_LIMPIO_ENV_FILE=/ruta/privada/limpio.env
bash docker/clonar_laboratorio_limpio.sh validar
bash docker/clonar_laboratorio_limpio.sh plan
```

`validar` solo renderiza las composiciones; no crea contenedores o volúmenes.

## Baseline de solo lectura

```bash
docker compose -p sipres-laboratorio exec web python manage.py \
  inventariar_clon_docker --validar \
  --salida-json /tmp/baseline_sipres_docker.json \
  --settings=config.settings_docker
```

Copiar el baseline y el informe CCTV a un directorio privado. No contienen
contraseñas ni datos personales; usan conteos y huellas SHA-256.

## Creación futura (requiere autorización)

```bash
docker compose --env-file /ruta/privada/limpio.env \
  -f compose.limpio.yaml -p sipres-limpio up -d db_limpio
```

No se incluye `migrate` en Compose. El esquema llegará exclusivamente mediante
la restauración autorizada del clon.

## Respaldo futuro del origen

Con el archivo destino inexistente y en un directorio privado:

```bash
bash docker/clonar_laboratorio_limpio.sh respaldar \
  --salida /ruta/privada/sipres_docker.sql \
  --confirmar RESPALDAR_SIPRES_DOCKER
```

El dump usa una transacción consistente, no imprime credenciales, escribe
primero un archivo parcial y genera `sipres_docker.sql.sha256`. Para una ventana
totalmente congelada se debe detener el acceso web al origen después de avisar a
los usuarios; el script deliberadamente no cambia por sí solo el estado del
laboratorio original.

## Restauración futura

Solo funciona si `db_limpio` ya está iniciado y la base destino no contiene
tablas:

```bash
bash docker/clonar_laboratorio_limpio.sh restaurar \
  --archivo /ruta/privada/sipres_docker.sql \
  --sha256 SHA256_VERIFICADO \
  --confirmar RESTAURAR_SOLO_EN_SIPRES_DOCKER_LIMPIO
```

Después de restaurar, antes de iniciar Django:

```bash
docker compose --env-file /ruta/privada/limpio.env \
  -f compose.limpio.yaml -p sipres-limpio run --rm web_limpio \
  python manage.py inventariar_clon_docker --validar \
  --baseline-json /ruta/privada/baseline_sipres_docker.json \
  --settings=config.settings_docker_limpio

docker compose --env-file /ruta/privada/limpio.env \
  -f compose.limpio.yaml -p sipres-limpio run --rm web_limpio \
  python manage.py auditar_limpieza_cctv_docker --dry-run \
  --settings=config.settings_docker_limpio
```

La herramienta de limpieza no forma parte de esta etapa. No debe diseñarse su
modo `--aplicar` hasta aprobar el informe real del clon.

## Medios

El volumen `sipres_docker_limpio_media` nace vacío y nunca monta el volumen del
origen. Después de depurar la base se generará una lista de `FileField`
conservados y se copiarán únicamente esos archivos, comprobando tamaño y hash.
No se debe copiar todo el volumen ni borrar archivos originales.

## Recuperación

El origen nunca se restaura ni se modifica. Ante cualquier fallo se detiene el
proyecto `sipres-limpio`, se conserva el informe y se descartan únicamente sus
volúmenes tras una autorización destructiva separada. Una nueva restauración se
realiza desde el dump cuya suma SHA-256 fue verificada.
