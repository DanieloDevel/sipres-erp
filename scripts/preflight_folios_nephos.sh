#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="${SIPRES_ROOT:-/opt/sipres}"
ENV_FILE="${SIPRES_ENV_FILE:-/etc/sipres/servidor.env}"
PROJECT="sipres-servidor"
COMPOSE_FILE="$ROOT/compose.servidor.yaml"
ANCHO_ESPERADO="${SIPRES_FOLIO_ANCHO_ESPERADO:-4}"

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

read -r compose_modo compose_serie < <(
  "${DC[@]}" config --format json \
    | python3 -c 'import json,sys; e=json.load(sys.stdin)["services"]["web_servidor"]["environment"]; print(e.get("COTIZACION_FOLIO_MODO", ""), e.get("COTIZACION_FOLIO_SERIE_CLAVE", ""))'
)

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
[[ "$compose_modo" == "$modo" && "$compose_serie" == "$serie" ]] \
  || die "Compose no transmite exactamente la configuración de folios esperada."
[[ "$ANCHO_ESPERADO" =~ ^[1-9][0-9]*$ ]] \
  || die "SIPRES_FOLIO_ANCHO_ESPERADO no es válido."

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
  'from django.conf import settings; from django.db.models import Max,Q; from apps.ventas.models import Cotizacion as C, RegistroFolioCotizacion as R, SerieFolioCotizacion as S; clave=settings.COTIZACION_FOLIO_SERIE_CLAVE; esperado=int('"$ANCHO_ESPERADO"'); series=list(S.objects.filter(clave=clave)); print(f"SERIES_COINCIDENTES={len(series)}"); s=series[0] if len(series)==1 else None; formado=s.formar_folio(s.siguiente_consecutivo) if s else ""; inconsistentes=R.objects.filter(serie_folio=s).exclude(folio__startswith=s.prefijo).count() if s else -1; conflicto=C.objects.filter(Q(consecutivo=s.siguiente_consecutivo)|Q(folio=formado)).count() if s else -1; maximo=C.objects.filter(version=1).aggregate(v=Max("consecutivo"))["v"] or 0; print({"clave": getattr(s,"clave",None), "ancho_numerico": getattr(s,"ancho_numerico",None), "corte": getattr(s,"ultimo_consecutivo_protegido",None), "siguiente": getattr(s,"siguiente_consecutivo",None), "siguiente_folio": formado, "maximo_cotizacion_base": maximo, "registros_centrales": R.objects.filter(serie_folio=s).count() if s else -1, "registros_prefijo_inconsistente": inconsistentes, "conflictos_siguiente": conflicto}); ok=bool(s and s.activa and s.conciliada and s.confirmacion_administrativa and s.ultimo_consecutivo_protegido is not None and s.siguiente_consecutivo>s.ultimo_consecutivo_protegido and s.ancho_numerico==esperado and inconsistentes==0 and conflicto==0 and maximo<s.siguiente_consecutivo); raise SystemExit(0 if ok else 3)' \
  || die "No se pudo consultar la serie configurada."

printf 'PREFLIGHT_SOLO_LECTURA_OK\n'
