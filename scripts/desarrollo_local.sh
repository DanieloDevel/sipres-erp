#!/usr/bin/env bash
# Instancia permanente y exclusivamente local de SiPREs; nunca reutiliza RC3/RC4.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$ROOT/compose.desarrollo.yaml"
ENV_FILE="${SIPRES_DEV_ENV_FILE:-$HOME/.config/sipres/desarrollo.env}"
BACKUP_DIR="${SIPRES_DEV_BACKUP_DIR:-$HOME/.local/share/sipres/desarrollo/backups}"
VOLUMEN_DB="sipres_desarrollo_local_db_data"
BASE_DB="sipres_desarrollo_local"
PROYECTO="sipres-desarrollo-local"
DOCKER=(docker)
COMPOSE=()

uso() {
  echo "Uso: bash scripts/desarrollo_local.sh {inventario|iniciar|estado|detener}" >&2
  exit 2
}

docker_disponible() {
  command -v docker >/dev/null || { echo "Falta Docker." >&2; exit 1; }
  if docker info >/dev/null 2>&1; then
    DOCKER=(docker)
  else
    command -v sudo >/dev/null || { echo "Sin acceso a Docker y sin sudo." >&2; exit 1; }
    echo "Se requiere sudo exclusivamente para Docker (el script sigue como usuario normal)."
    sudo -v || { echo "No se obtuvo autorización sudo." >&2; exit 1; }
    sudo docker info >/dev/null 2>&1 || { echo "Docker no está disponible con sudo." >&2; exit 1; }
    DOCKER=(sudo docker)
  fi
}

inventario() {
  docker_disponible
  "${DOCKER[@]}" ps -a --format '{{json .}}' | python3 -c '
import json, sys
protegidos = {
 "sipres-prueba-restauracion-20261023": "AUDITORIA RC3 - PROTEGIDO",
 "sipres-rc4-ensayo-migraciones": "AUDITORIA RC4 - PROTEGIDO",
 "sipres-folios-ui-db-temporal": "SANDBOX 13307 - PROTEGIDO",
}
for linea in sys.stdin:
    dato = json.loads(linea)
    nombre = dato.get("Names", "")
    clase = protegidos.get(nombre, "LOCAL EXISTENTE - REVISAR")
    if nombre.startswith("sipres-desarrollo-local-"):
        clase = "DESARROLLO PRINCIPAL"
    estado = dato.get("Status", "")
    puertos = dato.get("Ports", "-")
    print(f"{nombre:48} {estado:24} {puertos:34} {clase}")
'
  echo "Volúmenes sipres (inventario):"
  "${DOCKER[@]}" volume ls --format '{{.Name}}' | grep -E '^sipres' || true
}

crear_entorno_inicial() {
  [[ ! -e "$ENV_FILE" ]] || return 0
  umask 077
  mkdir -p "$(dirname "$ENV_FILE")"
  chmod 700 "$(dirname "$ENV_FILE")"
  python3 - "$ENV_FILE" <<'PY'
import os, secrets, sys
ruta = sys.argv[1]
valores = {
    "SIPRES_DEV_SECRET_KEY": secrets.token_urlsafe(64),
    "SIPRES_DEV_DB_PASSWORD": secrets.token_urlsafe(32),
    "SIPRES_DEV_ROOT_PASSWORD": secrets.token_urlsafe(32),
    "SIPRES_DEV_ADMIN_USERNAME": "admin.dev",
    "SIPRES_DEV_ADMIN_PASSWORD": secrets.token_urlsafe(24),
    "SIPRES_DEV_USER_PASSWORD": secrets.token_urlsafe(24),
}
fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as archivo:
    for clave, valor in valores.items():
        archivo.write(f"{clave}={valor}\n")
print("Credenciales locales NUEVAS creadas fuera del repositorio (archivo privado).")
print("Acceso: admin.dev; consulta la contraseña SOLO en tu Ubuntu, sin compartirla.")
PY
}

cargar_entorno() {
  [[ -r "$ENV_FILE" ]] || { echo "Falta el archivo privado $ENV_FILE." >&2; exit 1; }
  local permisos
  permisos="$(stat -c '%a' "$ENV_FILE")"
  [[ "$permisos" == "600" || "$permisos" == "400" ]] || {
    echo "Permisos inseguros en archivo privado: $permisos (requerido 600 o 400)." >&2
    exit 1
  }
  if grep -q 'REEMPLAZAR_' "$ENV_FILE"; then
    echo "El archivo privado contiene marcadores de ejemplo; no se inicia nada." >&2
    exit 1
  fi
  COMPOSE=("${DOCKER[@]}" compose --project-name "$PROYECTO" --env-file "$ENV_FILE" -f "$COMPOSE_FILE")
  "${COMPOSE[@]}" config -q
}

comprobar_recursos() {
  # Si existen recursos con los nombres elegidos, deben pertenecer a este Compose.
  local v etiqueta red servicio
  for v in sipres_desarrollo_local_db_data sipres_desarrollo_local_media sipres_desarrollo_local_static; do
    if "${DOCKER[@]}" volume inspect "$v" >/dev/null 2>&1; then
      etiqueta="$("${DOCKER[@]}" volume inspect -f '{{index .Labels "com.docker.compose.project"}}' "$v")"
      [[ "$etiqueta" == "$PROYECTO" ]] || {
        echo "BLOQUEADO: volumen preexistente de origen desconocido: $v" >&2; exit 1;
      }
    fi
  done
  red="sipres_desarrollo_local_red"
  if "${DOCKER[@]}" network inspect "$red" >/dev/null 2>&1; then
    etiqueta="$("${DOCKER[@]}" network inspect -f '{{index .Labels "com.docker.compose.project"}}' "$red")"
    [[ "$etiqueta" == "$PROYECTO" ]] || {
      echo "BLOQUEADO: red existente de origen desconocido: $red" >&2; exit 1;
    }
  fi
  # Rechaza contenedores ajenos camuflados dentro del proyecto.
  while IFS= read -r servicio; do
    [[ -z "$servicio" || "$servicio" == "db_desarrollo" || "$servicio" == "web_desarrollo" || "$servicio" == "nginx_desarrollo" ]] || {
      echo "BLOQUEADO: servicio desconocido en el proyecto local: $servicio" >&2; exit 1;
    }
  done < <("${DOCKER[@]}" ps -a --filter "label=com.docker.compose.project=$PROYECTO" --format '{{.Label "com.docker.compose.service"}}')
}

esperar_db() {
  local contenedor saludable
  contenedor="$("${COMPOSE[@]}" ps -q db_desarrollo)"
  [[ -n "$contenedor" ]] || { echo "Falta contenedor de base de desarrollo." >&2; exit 1; }
  for _ in $(seq 1 60); do
    saludable="$("${DOCKER[@]}" inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}' "$contenedor")"
    [[ "$saludable" == "healthy" ]] && return 0
    [[ "$saludable" == "unhealthy" ]] && break
    sleep 2
  done
  echo "La base no alcanzó estado saludable. No se ejecutaron migraciones." >&2
  exit 1
}

validar_db() {
  local contenedor volumen base imagen proyecto
  contenedor="$("${COMPOSE[@]}" ps -q db_desarrollo)"
  [[ -n "$contenedor" ]] || { echo "No se localizó db_desarrollo." >&2; exit 1; }
  imagen="$("${DOCKER[@]}" inspect -f '{{.Config.Image}}' "$contenedor")"
  proyecto="$("${DOCKER[@]}" inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$contenedor")"
  [[ "$imagen" == "mariadb:11.4" && "$proyecto" == "$PROYECTO" ]] || {
    echo "BLOQUEADO: identidad de MariaDB no esperada." >&2; exit 1;
  }
  volumen="$("${DOCKER[@]}" inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}' "$contenedor")"
  [[ "$volumen" == "$VOLUMEN_DB" ]] || {
    echo "BLOQUEADO: volumen inesperado para desarrollo: $volumen." >&2; exit 1;
  }
  if [[ -n "$("${DOCKER[@]}" port "$contenedor" 3306/tcp 2>/dev/null || true)" ]]; then
    echo "BLOQUEADO: MariaDB de desarrollo no debe publicar puertos." >&2; exit 1
  fi
  base="$("${COMPOSE[@]}" exec -T db_desarrollo sh -ec \
    'exec env MYSQL_PWD="$MARIADB_PASSWORD" mariadb --batch --skip-column-names -u"$MARIADB_USER" "$MARIADB_DATABASE" -e "SELECT DATABASE()"' \
    2>/dev/null)"
  [[ "$base" == "$BASE_DB" ]] || {
    echo "BLOQUEADO: conexión SQL ajena a $BASE_DB." >&2; exit 1;
  }
}

conteo_tablas() {
  "${COMPOSE[@]}" exec -T db_desarrollo sh -ec \
    'exec env MYSQL_PWD="$MARIADB_PASSWORD" mariadb --batch --skip-column-names -u"$MARIADB_USER" "$MARIADB_DATABASE" -e "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"' \
    2>/dev/null
}

respaldar() {
  umask 077
  mkdir -p "$BACKUP_DIR"
  local marca parcial destino
  marca="$(date +%Y%m%d_%H%M%S)"
  parcial="$BACKUP_DIR/sipres_desarrollo_local_${marca}.sql.part"
  destino="$BACKUP_DIR/sipres_desarrollo_local_${marca}.sql"
  [[ ! -e "$destino" && ! -e "$parcial" ]] || { echo "El respaldo ya existe." >&2; exit 1; }
  "${COMPOSE[@]}" exec -T db_desarrollo sh -ec \
    'exec env MYSQL_PWD="$MARIADB_PASSWORD" mariadb-dump --single-transaction --quick --skip-lock-tables -u"$MARIADB_USER" "$MARIADB_DATABASE"' \
    > "$parcial"
  [[ -s "$parcial" ]] || { echo "El respaldo quedó vacío." >&2; exit 1; }
  mv "$parcial" "$destino"
  (cd "$BACKUP_DIR" && sha256sum "$(basename "$destino")" > "$(basename "$destino").sha256")
  (cd "$BACKUP_DIR" && sha256sum --check --status "$(basename "$destino").sha256")
  echo "Respaldo previo local verificado (no compartir): $destino"
}

iniciar() {
  docker_disponible
  crear_entorno_inicial
  cargar_entorno
  comprobar_recursos

  # Utilizamos un Dockerfile propio y un .dockerignore específico de desarrollo.
  [[ -f "$ROOT/docker/Dockerfile.desarrollo" && -f "$ROOT/docker/Dockerfile.desarrollo.dockerignore" ]] || {
    echo "BLOQUEADO: faltan protecciones del contexto Docker de desarrollo." >&2; exit 1;
  }

  "${COMPOSE[@]}" build web_desarrollo
  "${COMPOSE[@]}" up -d db_desarrollo
  esperar_db
  validar_db

  local tablas plan inicial
  tablas="$(conteo_tablas)"
  inicial=0
  (( tablas == 0 )) && inicial=1
  plan="$(mktemp)"
  trap "rm -f -- '$plan'" EXIT
  "${COMPOSE[@]}" run --rm web_desarrollo python manage.py showmigrations --plan > "$plan"
  if grep -q '\[ \]' "$plan"; then
    if (( tablas > 0 )); then respaldar; fi
    "${COMPOSE[@]}" run --rm web_desarrollo python manage.py migrate --noinput
  fi

  # Solo sembramos datos ficticios automáticamente en una BD inicialmente vacía.
  if (( inicial == 1 )); then
    "${COMPOSE[@]}" run --rm web_desarrollo python manage.py cargar_sistema_base
    "${COMPOSE[@]}" run --rm web_desarrollo python manage.py preparar_desarrollo_local
  else
    echo "Se conserva contenido preexistente de desarrollo; no se reescriben usuarios/catálogos."
  fi
  "${COMPOSE[@]}" up -d web_desarrollo nginx_desarrollo

  local codigo
  for _ in $(seq 1 30); do
    codigo="$(curl -s --max-time 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:8110/ || true)"
    case "$codigo" in
      200|301|302|303|307|308) echo "SiPREs desarrollo: http://127.0.0.1:8110/"; return 0 ;;
    esac
    sleep 1
  done
  echo "Servicios iniciados; verificar logs y ruta principal. HTTP: $codigo" >&2
  echo "bash scripts/desarrollo_local.sh estado" >&2
  exit 1
}

estado() {
  docker_disponible
  cargar_entorno
  "${COMPOSE[@]}" ps
}

detener() {
  docker_disponible
  cargar_entorno
  comprobar_recursos
  "${COMPOSE[@]}" stop nginx_desarrollo web_desarrollo db_desarrollo
  echo "Únicamente servicios de desarrollo detenidos; volúmenes conservados."
}

case "${1:-}" in
  inventario) inventario ;;
  iniciar) iniciar ;;
  estado) estado ;;
  detener) detener ;;
  *) uso ;;
esac
