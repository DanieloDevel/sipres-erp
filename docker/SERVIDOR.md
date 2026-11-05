# Despliegue remoto de SiPREs curado

Esta composición es independiente de `sipres-laboratorio` y `sipres-limpio`.
Usa exclusivamente la base `sipres_docker_curado`, tres volúmenes con prefijo
`sipres_servidor_` y publica Nginx solo en `127.0.0.1:8100`.

## 1. Preparar el servidor

```bash
git clone --branch release/sipres-nephos-20261105 \
  https://github.com/DanieloDevel/sipres-erp.git /opt/sipres
cd /opt/sipres

sudo install -d -m 700 /etc/sipres
sudo cp docker/servidor.env.example /etc/sipres/servidor.env
sudo chmod 600 /etc/sipres/servidor.env
sudoedit /etc/sipres/servidor.env
```

Generar tres secretos distintos. No copiar valores de `.env`, del laboratorio
ni del respaldo. Una forma adecuada para cada contraseña es:

```bash
openssl rand -base64 48
```

La `SECRET_KEY` usada al crear el respaldo debe conservarse si existen datos
firmados que deban seguir siendo válidos. Cambiarla invalida sesiones y tokens
firmados, pero no hashes de contraseñas.

Validar sin construir ni iniciar servicios:

```bash
docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor config --quiet
```

La salida renderizada contiene secretos; no usar `docker compose config` sin
`--quiet` en terminales grabadas o archivos de soporte.

## 2. Verificar respaldos

Trabajar desde un directorio privado, por ejemplo `/var/backups/sipres`, y
comprobar las sumas recibidas:

```bash
cd /var/backups/sipres
sha256sum -c sipres_nephos_definitivo_20261105.sql.sha256
```

El SQL debe corresponder a `sipres_docker_curado`. Antes de restaurarlo,
rechazar volcados que intenten crear o seleccionar otra base:

```bash
grep -nE '^(CREATE DATABASE|USE )' sipres_nephos_definitivo_20261105.sql
```

Si aparece una base diferente, detener el procedimiento. No editar el respaldo
sin generar una nueva suma SHA-256 y documentar el cambio.

## 3. Crear exclusivamente MariaDB y restaurar

Estas órdenes pertenecen a la fase autorizada de despliegue; no se ejecutan al
validar esta configuración.

```bash
cd /opt/sipres
docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor up -d db_servidor

docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor exec -T db_servidor \
  sh -eu -c 'test "$MARIADB_DATABASE" = sipres_docker_curado; \
    mariadb -u"$MARIADB_USER" -p"$MARIADB_PASSWORD" -Nse \
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()" \
    "$MARIADB_DATABASE"'
```

El resultado debe ser `0`. Solo entonces restaurar:

```bash
docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor exec -T db_servidor \
  sh -eu -c 'test "$MARIADB_DATABASE" = sipres_docker_curado; \
    exec mariadb -u"$MARIADB_USER" -p"$MARIADB_PASSWORD" "$MARIADB_DATABASE"' \
  < /var/backups/sipres/sipres_nephos_definitivo_20261105.sql
```

No ejecutar `transferir_institucional_curado`, importadores de trabajadores ni
importadores de Almacén: esos datos ya forman parte del respaldo.

## 4. Restaurar medios privados, solo si se entregó un archivo independiente

El paquete de liberación 2026-11-05 se validó a partir de SQL y Excel; esos
archivos no incluyen el contenido binario de `MEDIA_ROOT`. No crear medios
ficticios ni reutilizar un archivo histórico sin validarlo por separado. Si se
entrega un `media_curado.tar.gz` autorizado, aplicar estas comprobaciones:

Primero comprobar que el archivo no contiene rutas absolutas ni `..`:

```bash
tar -tzf /var/backups/sipres/media_curado.tar.gz | \
  awk '$0 ~ /^\// || $0 ~ /(^|\/)\.\.(\/|$)/ {malo=1} END {exit malo}'
```

El siguiente comando supone que el archivo fue creado con el contenido del
directorio de medios relativo a `.`. Extrae únicamente en el volumen nuevo:

```bash
docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor run --rm --no-deps \
  --user root -v /var/backups/sipres:/restore:ro web_servidor \
  sh -eu -c 'tar --no-same-owner -xzf /restore/media_curado.tar.gz \
    -C /app/media-servidor; chown -R sipres:sipres /app/media-servidor'
```

Los medios no se montan en Nginx ni se exponen como directorio público.

## 5. Validar Django antes de iniciar

```bash
docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor run --rm web_servidor \
  python manage.py check --deploy --settings=config.settings_docker_servidor

docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor run --rm web_servidor \
  python manage.py migrate --check --settings=config.settings_docker_servidor
```

`migrate --check` no modifica la base. Si reporta migraciones pendientes,
detenerse, respaldar la base restaurada y revisar el plan antes de autorizar
`migrate`. Nunca se ejecutan migraciones automáticamente al arrancar.

## 6. Iniciar y acceder por túnel SSH

```bash
docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor up -d web_servidor nginx_servidor

docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor ps

curl --fail --show-error --head http://127.0.0.1:8100/accounts/login/
```

Desde el equipo del operador:

```bash
ssh -N -L 8100:127.0.0.1:8100 USUARIO@SERVIDOR
```

Abrir `http://127.0.0.1:8100/`, iniciar sesión con una cuenta ya existente y
comprobar Mi Espacio. No crear usuarios ni restablecer contraseñas como parte
de la restauración.

## Recuperación

Ante un fallo, detener solo este proyecto sin eliminar volúmenes:

```bash
docker compose --env-file /etc/sipres/servidor.env \
  -f compose.servidor.yaml -p sipres-servidor stop
```

Conservar los logs, las sumas SHA-256 y los tres volúmenes. No ejecutar
`down -v`. La restauración se repite únicamente en una base vacía nueva o tras
una autorización expresa de reemplazo; nunca sobre los laboratorios locales.
