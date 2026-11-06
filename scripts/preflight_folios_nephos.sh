#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="${SIPRES_ROOT:-/opt/sipres}"
ENV_FILE="${SIPRES_ENV_FILE:-/etc/sipres/servidor.env}"
PROJECT="sipres-servidor"
COMPOSE_FILE="$ROOT/compose.servidor.yaml"

die() { printf 'BLOQUEADO: %s\n' "$*" >&2; exit 1; }

[[ -d "$ROOT/.git" ]] || die "No existe el repositorio esperado en $ROOT."
[[ -r "$ENV_FILE" ]] || die "No se puede leer $ENV_FILE."
[[ -f "$COMPOSE_FILE" ]] || die "No existe compose.servidor.yaml."

real_root="$(cd "$ROOT" && git rev-parse --show-toplevel)"
[[ "$(readlink -f "$real_root")" == "$(readlink -f "$ROOT")" ]] \
  || die "La raíz Git no coincide con $ROOT."

if docker version >/dev/null 2>&1; then
  DOCKER=(docker)
else
  sudo -v || die "No fue posible autorizar Docker mediante sudo."
  DOCKER=(sudo docker)
  "${DOCKER[@]}" version >/dev/null 2>&1 || die "Docker no está disponible."
fi

DC=("${DOCKER[@]}" compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" -p "$PROJECT")
"${DC[@]}" config --quiet

valor_env() {
  local clave="$1"
  awk -F= -v clave="$clave" '
    $0 !~ /^[[:space:]]*#/ && $1 == clave {
      sub(/^[^=]*=/, ""); valor=$0
    }
    END { print valor }
  ' "$ENV_FILE"
}

modo="$(valor_env COTIZACION_FOLIO_MODO)"
serie="$(valor_env COTIZACION_FOLIO_SERIE_CLAVE)"
[[ "$modo" == "REGISTRO_CONCILIADO" ]] \
  || die "COTIZACION_FOLIO_MODO debe ser REGISTRO_CONCILIADO."
[[ -n "$serie" ]] || die "COTIZACION_FOLIO_SERIE_CLAVE está vacía."

db_id="$("${DOCKER[@]}" inspect -f '{{.Id}}' sipres-servidor-db_servidor-1)"
db_image="$("${DOCKER[@]}" inspect -f '{{.Image}}' sipres-servidor-db_servidor-1)"
db_mount="$("${DOCKER[@]}" inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}' sipres-servidor-db_servidor-1)"
[[ -n "$db_id" && -n "$db_image" && "$db_mount" == "sipres_servidor_db_data" ]] \
  || die "La identidad o el volumen de MariaDB no coincide."

printf 'Repositorio: %s\n' "$(cd "$ROOT" && git rev-parse HEAD)"
printf 'MariaDB: contenedor=%s imagen=%s volumen=%s\n' "${db_id:0:12}" "$db_image" "$db_mount"
printf 'Configuración de folios: modo=%s serie=%s\n' "$modo" "$serie"

migraciones="$("${DC[@]}" run --rm --no-deps web_servidor \
  python manage.py showmigrations sistema ventas --settings=config.settings_docker_servidor)"
for nombre in \
  0020_permisorolmodulo_puede_administrar_folios_and_more \
  0034_seriefoliocotizacion_registrofoliocotizacion_and_more \
  0035_serie_folio_corte_conciliado
do
  grep -Eq "^[[:space:]]*\[X\][[:space:]]+$nombre$" <<<"$migraciones" \
    || die "La migración $nombre no figura como aplicada."
done
printf '%s\n' "$migraciones" \
  | awk '/0020_permisorolmodulo_puede_administrar_folios/ || /0034_seriefoliocotizacion/ || /0035_serie_folio_corte_conciliado/'

"${DC[@]}" run --rm --no-deps web_servidor \
  python manage.py shell --settings=config.settings_docker_servidor -c \
  'from django.conf import settings; from apps.ventas.models import SerieFolioCotizacion as S; clave=settings.COTIZACION_FOLIO_SERIE_CLAVE; filas=list(S.objects.filter(clave=clave).values("clave","activa","conciliada","confirmacion_administrativa","ultimo_consecutivo_protegido","siguiente_consecutivo")); print(f"SERIES_COINCIDENTES={len(filas)}"); print(filas); ok=len(filas)==1 and filas[0]["activa"] and filas[0]["conciliada"] and filas[0]["confirmacion_administrativa"] and filas[0]["ultimo_consecutivo_protegido"] is not None and filas[0]["siguiente_consecutivo"] > filas[0]["ultimo_consecutivo_protegido"]; raise SystemExit(0 if ok else 3)' \
  || die "No se pudo consultar la serie configurada."

printf 'PREFLIGHT_SOLO_LECTURA_OK\n'
