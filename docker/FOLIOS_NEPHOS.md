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
3. En `/etc/sipres/servidor.env`, configurar el modo conciliado y la clave
   exacta previamente consultada; no adivinarla.
4. Ejecutar `docker compose ... config --quiet` y el preflight.
5. Construir una imagen nueva con etiqueta única y conservar la anterior.
6. Ejecutar `showmigrations` y `migrate --plan`. Si las tres migraciones ya
   están aplicadas, no ejecutar `migrate`.
7. Sustituir exclusivamente `web_servidor`; no recrear `db_servidor` ni sus
   volúmenes. El arranque ejecuta `collectstatic` sobre el volumen del servidor.
8. Comprobar `/accounts/login/`, autenticación, Control de folios, disponibilidad
   y acceso al formulario de reserva. No reservar un folio como prueba de humo.

## Recuperación

Si falla la web, detener solo `web_servidor`, restaurar la imagen y la
configuración anteriores y recrear únicamente ese servicio. No ejecutar
`down -v`, no migrar hacia atrás y no restaurar SQL automáticamente.

Si se hubiera aplicado una migración antes del fallo, registrar que el esquema
ya cambió y detener la recuperación automática para una revisión específica.
