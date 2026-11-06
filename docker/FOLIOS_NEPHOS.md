# Activación controlada del registro central de folios en Nephos

## Diagnóstico

La pantalla muestra **Conciliar serie** cuando el usuario tiene
`VENTAS/administrar_folios`. El botón **Reservar para Excel** requiere además
que `consultar_disponibilidad()` confirme una configuración operativa.

Para ello deben cumplirse simultáneamente:

- `COTIZACION_FOLIO_MODO=REGISTRO_CONCILIADO`;
- `COTIZACION_FOLIO_SERIE_CLAVE` identifica exactamente una serie;
- la serie está activa, conciliada y confirmada;
- existe un corte histórico y el siguiente consecutivo es mayor al corte;
- están aplicadas `sistema.0020`, `ventas.0034` y `ventas.0035`.

La composición de servidor anterior no transmitía
`COTIZACION_FOLIO_SERIE_CLAVE` al contenedor. Aunque la variable existiera en
`/etc/sipres/servidor.env`, Django la recibía vacía y ocultaba la reserva.

## Corrección previa del ancho numérico

`SerieFolioCotizacion.formar_folio()` usa un ancho mínimo con relleno de ceros.
Por tanto, ancho `5` y consecutivo `9841` producen `GDS/XAL-09841`; ancho `4`
produce `GDS/XAL-9841`. El ancho forma parte de la identidad inmutable de una
serie conciliada, por lo que no debe corregirse con SQL directo ni mediante la
pantalla ordinaria.

El comando `corregir_ancho_serie_folios` ofrece una excepción controlada:

- exige que el modo siga `DESHABILITADO`;
- bloquea la fila de la serie;
- exige el ancho vigente esperado y una confirmación literal;
- bloquea si ya existe cualquier registro central o si el siguiente folio
  colisiona con una cotización;
- conserva cotizaciones y expedientes históricos sin reescribirlos;
- registra `FOLIO_SERIE_FORMATO_CORREGIDO` en la auditoría operativa.

Primero debe ejecutarse sin `--aplicar`. Para `GDS/XAL`, la salida esperada es
`SIGUIENTE_ACTUAL=GDS/XAL-09841`, `SIGUIENTE_PROPUESTO=GDS/XAL-9841`, cero
registros centrales y cero conflictos.

## Preflight sin escritura

Con la VPN activa y el checkout actualizado, pero antes de recrear servicios:

```bash
cd /opt/sipres
bash scripts/preflight_folios_nephos.sh
```

El script no migra ni modifica datos. Bloquea si proyecto, base, volumen,
migraciones o serie no coinciden.

## Respaldo obligatorio

Antes de cualquier actualización, conservar fuera de `/opt/sipres`:

- dump consistente de MariaDB con `--single-transaction --quick --routines
  --triggers --events --hex-blob`;
- SHA-256 del dump;
- ID de la imagen web anterior;
- ID del contenedor y nombre del volumen MariaDB;
- commit y configuración Compose anterior, sin copiar secretos al reporte.

El respaldo debe verificarse como archivo no vacío y con `sha256sum -c`. No
restaurarlo automáticamente sobre la base activa.

## Actualización mínima

1. Confirmar una ventana sin capturas activas.
2. Actualizar únicamente el checkout a la revisión autorizada.
3. Construir la imagen nueva y etiquetar antes la imagen web vigente para una
   recuperación exclusivamente web.
4. Con el modo todavía deshabilitado, diagnosticar y corregir el ancho mediante
   el comando protegido, usando el ID de un usuario activo con
   `VENTAS/administrar_folios`.
5. En `/etc/sipres/servidor.env`, configurar exactamente:
   `COTIZACION_FOLIO_MODO=REGISTRO_CONCILIADO` y
   `COTIZACION_FOLIO_SERIE_CLAVE=GDS/XAL`.
6. Ejecutar `docker compose ... config --quiet` y el preflight. Este verifica
   también los valores efectivos dentro de `web_servidor` y ancho `4`.
7. Ejecutar `showmigrations` y `migrate --plan`. Si las tres migraciones ya
   están aplicadas, no ejecutar `migrate`.
8. Sustituir exclusivamente `web_servidor`; no recrear `db_servidor` ni sus
   volúmenes. El arranque ejecuta `collectstatic` sobre el volumen del servidor.
9. Comprobar `/accounts/login/`, autenticación, Control de folios, disponibilidad
   y acceso al formulario de reserva. No reservar un folio como prueba de humo.

## Recuperación

Si falla la web, detener solo `web_servidor`, restaurar la imagen y la
configuración anteriores y recrear únicamente ese servicio. No ejecutar
`down -v`, no migrar hacia atrás y no restaurar SQL automáticamente.

Si se hubiera aplicado una migración antes del fallo, registrar que el esquema
ya cambió y detener la recuperación automática para una revisión específica.

## Comandos preparados (no ejecutados)

### Laptop

Validación local antes de publicar una revisión autorizada:

```bash
cd "$HOME/Proyectos/sipres-desarrollo"
git switch codex/nephos-folios-excel
git merge-base --is-ancestor a11a137 HEAD
git status --short
git diff --check
bash -n scripts/preflight_folios_nephos.sh
/home/danielodev/Proyectos/sipres/venv/bin/python manage.py check --settings=config.settings_test
/home/danielodev/Proyectos/sipres/venv/bin/python manage.py makemigrations --check --dry-run --settings=config.settings_test
/home/danielodev/Proyectos/sipres/venv/bin/python manage.py test \
  apps.ventas.test_folios_registro \
  apps.ventas.test_folios_ui \
  apps.ventas.test_folios_piloto \
  apps.ventas.test_folio_representacion \
  apps.sistema.test_permiso_administrar_folios \
  --settings=config.settings_test
```

Commit y publicación requieren autorización separada:

```bash
git add \
  compose.servidor.yaml docker/servidor.env.example docker/FOLIOS_NEPHOS.md \
  scripts/preflight_folios_nephos.sh \
  apps/sistema/services/auditoria_ventas.py \
  apps/ventas/services/folios_cotizacion.py \
  apps/ventas/management/commands/corregir_ancho_serie_folios.py \
  apps/ventas/test_folios_registro.py
git commit -m "fix(ventas): preparar registro conciliado de folios en Nephos"
git push -u origin codex/nephos-folios-excel
```

### Nephos

La secuencia siguiente se ejecutará únicamente tras aprobar el commit exacto.
No contiene `migrate`, no recrea MariaDB y no reserva folios.

```bash
set -Eeuo pipefail
cd /opt/sipres
ENV_FILE=/etc/sipres/servidor.env
MARCA="$(date +%Y%m%d_%H%M%S)"
AUTORIZADO_COMMIT="REEMPLAZAR_POR_HASH_APROBADO"
RESPALDO_DIR=/var/backups/sipres/folios
DC=(sudo docker compose --env-file "$ENV_FILE" -f compose.servidor.yaml -p sipres-servidor)

OLD_COMMIT="$(git rev-parse HEAD)"
OLD_WEB_IMAGE_ID="$(sudo docker inspect -f '{{.Image}}' sipres-servidor-web_servidor-1)"
OLD_WEB_IMAGE_REF="$(sudo docker inspect -f '{{.Config.Image}}' sipres-servidor-web_servidor-1)"
DB_ID_ANTES="$(sudo docker inspect -f '{{.Id}}' sipres-servidor-db_servidor-1)"
DB_VOL_ANTES="$(sudo docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}' sipres-servidor-db_servidor-1)"
test "$DB_VOL_ANTES" = sipres_servidor_db_data
test -z "$(git status --porcelain)"

sudo install -d -m 700 -o "$(id -un)" -g "$(id -gn)" "$RESPALDO_DIR"
DUMP="$RESPALDO_DIR/sipres_pre_folios_$MARCA.sql"
umask 077
"${DC[@]}" exec -T db_servidor sh -c \
  'exec env MYSQL_PWD="$MARIADB_PASSWORD" mariadb-dump --single-transaction --quick --skip-lock-tables --routines --triggers --events --hex-blob -u"$MARIADB_USER" "$MARIADB_DATABASE"' \
  > "$DUMP.part"
test -s "$DUMP.part"
grep -q 'CREATE TABLE `ventas_seriefoliocotizacion`' "$DUMP.part"
mv "$DUMP.part" "$DUMP"
(cd "$RESPALDO_DIR" && sha256sum "$(basename "$DUMP")" > "$(basename "$DUMP").sha256")
(cd "$RESPALDO_DIR" && sha256sum --check "$(basename "$DUMP").sha256")
printf 'commit_anterior=%s\nimagen_web_id_anterior=%s\nimagen_web_ref_anterior=%s\ncontenedor_db=%s\nvolumen_db=%s\n' \
  "$OLD_COMMIT" "$OLD_WEB_IMAGE_ID" "$OLD_WEB_IMAGE_REF" "$DB_ID_ANTES" "$DB_VOL_ANTES" \
  | sudo tee "$RESPALDO_DIR/sipres_pre_folios_$MARCA.meta" >/dev/null

# Solo después de verificar el respaldo se modifica checkout o imágenes.
git fetch origin codex/nephos-folios-excel
test "$(git rev-parse "$AUTORIZADO_COMMIT^{commit}")" = "$AUTORIZADO_COMMIT"
git checkout --detach "$AUTORIZADO_COMMIT"

OLD_WEB_BACKUP_REF="sipres-servidor-web_servidor:pre-folios-$MARCA"
sudo docker image tag "$OLD_WEB_IMAGE_ID" "$OLD_WEB_BACKUP_REF"
test "$(sudo docker image inspect -f '{{.Id}}' "$OLD_WEB_BACKUP_REF")" = "$OLD_WEB_IMAGE_ID"
"${DC[@]}" build web_servidor

"${DC[@]}" run --rm --no-deps web_servidor \
  python manage.py showmigrations sistema ventas --settings=config.settings_docker_servidor
PLAN="$("${DC[@]}" run --rm --no-deps web_servidor \
  python manage.py migrate --plan --settings=config.settings_docker_servidor)"
printf '%s\n' "$PLAN"
grep -q 'No planned migration operations' <<<"$PLAN"

"${DC[@]}" run --rm --no-deps web_servidor \
  python manage.py corregir_ancho_serie_folios \
  --settings=config.settings_docker_servidor \
  --serie 'GDS/XAL' --ancho-actual 5 --ancho-nuevo 4
```

El diagnóstico debe mostrar cero registros, cero cotizaciones desde el siguiente
consecutivo y cero conflictos. Después se identifica explícitamente el ID de un
usuario activo que ya tenga `VENTAS/administrar_folios`; no se concede ningún
permiso durante este procedimiento:

```bash
"${DC[@]}" run --rm --no-deps web_servidor \
  python manage.py shell --settings=config.settings_docker_servidor -c \
  'from django.contrib.auth import get_user_model; from apps.sistema.services.permisos_service import usuario_tiene_permiso; print([u.pk for u in get_user_model().objects.filter(is_active=True) if usuario_tiene_permiso(u,"VENTAS","administrar_folios")])'
AUDITOR_USER_ID=REEMPLAZAR_POR_ID_REVISADO
"${DC[@]}" run --rm --no-deps web_servidor \
  python manage.py corregir_ancho_serie_folios \
  --settings=config.settings_docker_servidor \
  --serie 'GDS/XAL' --ancho-actual 5 --ancho-nuevo 4 \
  --usuario-id "$AUDITOR_USER_ID" \
  --motivo 'Corrección previa a activación: la libreta institucional usa cuatro dígitos.' \
  --confirmar 'GDS/XAL:5->4' --aplicar
```

Se conserva una copia protegida de la configuración y se editan solo las dos
variables de folios:

```bash
sudo cp -a "$ENV_FILE" "$ENV_FILE.pre-folios-$MARCA"
sudoedit "$ENV_FILE"
# COTIZACION_FOLIO_MODO=REGISTRO_CONCILIADO
# COTIZACION_FOLIO_SERIE_CLAVE=GDS/XAL

SIPRES_FOLIO_ANCHO_ESPERADO=4 bash scripts/preflight_folios_nephos.sh
"${DC[@]}" up -d --no-deps --force-recreate web_servidor

test "$(sudo docker inspect -f '{{.Id}}' sipres-servidor-db_servidor-1)" = "$DB_ID_ANTES"
test "$(sudo docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}' sipres-servidor-db_servidor-1)" = "$DB_VOL_ANTES"
"${DC[@]}" exec -T web_servidor python manage.py check --settings=config.settings_docker_servidor
curl --fail --silent --show-error --max-time 15 http://127.0.0.1:8100/accounts/login/ >/dev/null
"${DC[@]}" exec -T web_servidor python manage.py shell --settings=config.settings_docker_servidor -c \
  'from apps.ventas.services.folios_cotizacion import consultar_disponibilidad; d=consultar_disponibilidad(); print({k:d.get(k) for k in ("disponible","serie","siguiente_estimado","motivo")})'
```

Si la web falla, se restaura primero la configuración previa y exclusivamente
la imagen web; la base no se restaura ni se revierte automáticamente:

```bash
sudo cp -a "$ENV_FILE.pre-folios-$MARCA" "$ENV_FILE"
sudo docker image tag "$OLD_WEB_BACKUP_REF" "$OLD_WEB_IMAGE_REF"
test "$(sudo docker image inspect -f '{{.Id}}' "$OLD_WEB_IMAGE_REF")" = "$OLD_WEB_IMAGE_ID"
"${DC[@]}" up -d --no-deps --force-recreate web_servidor
test "$(sudo docker inspect -f '{{.Image}}' sipres-servidor-web_servidor-1)" = "$OLD_WEB_IMAGE_ID"
```

La corrección auditada del ancho puede permanecer en `4` mientras el modo esté
deshabilitado. Cualquier reversión de datos se revisa por separado; nunca se
ejecuta automáticamente ni se restaura el dump sobre la base activa.
