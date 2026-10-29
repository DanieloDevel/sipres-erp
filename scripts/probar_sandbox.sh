#!/usr/bin/env bash
# Ejecuta pruebas Django SOLO contra la base temporal del contenedor local.
set -euo pipefail
if (( $# < 1 )); then
  echo "Uso: bash scripts/probar_sandbox.sh apps.ventas.test_importar_site_survey" >&2
  exit 2
fi
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
ENV_FILE="$HOME/.cache/sipres-folios-tests/mariadb.env"
[[ -r "$ENV_FILE" ]] || { echo "Falta $ENV_FILE" >&2; exit 1; }
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a
export DJANGO_SETTINGS_MODULE=config.settings
export DB_HOST=127.0.0.1 DB_PORT=13307 DB_NAME=sipres_folios_ui_sandbox DB_USER=root
export DB_PASSWORD="$MARIADB_ROOT_PASSWORD"
export COTIZACION_FOLIO_MODO=DESHABILITADO
python - "$@" <<'PY'
import sys
import django
django.setup()
from django.db import connections
from django.test.utils import override_settings
from django.core.management import call_command

conn = connections['default']
db = conn.settings_dict
assert db['ENGINE'] == 'django.db.backends.mysql'
assert db['HOST'] == '127.0.0.1'
assert str(db['PORT']) == '13307'
assert db['NAME'] == 'sipres_folios_ui_sandbox'
name = conn.creation._get_test_db_name()
assert name == 'test_sipres_folios_ui_sandbox', name
with conn.cursor() as cursor:
    cursor.execute('SELECT DATABASE()')
    assert cursor.fetchone()[0] == 'sipres_folios_ui_sandbox'
    cursor.execute('SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME = %s', [name])
    assert cursor.fetchone()[0] == 0, f'La base TEST ya existe: {name}. No repetir sin revisar.'
print('Destino protegido:', db['HOST'], db['PORT'], 'base TEST:', name, flush=True)
with override_settings(COTIZACION_FOLIO_MODO='PRUEBAS_AUTOMATICO', COTIZACION_FOLIO_PERMITIR_MODO_PRUEBAS=True):
    call_command('test', *sys.argv[1:], verbosity=1, interactive=False)
PY
