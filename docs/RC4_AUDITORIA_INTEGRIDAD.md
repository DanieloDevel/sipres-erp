# Auditoría local de integridad RC3 → RC4

La herramienta `scripts/auditar_integridad_rc3_rc4.py` compara exclusivamente:

- RC3: `sipres-prueba-restauracion-20261023`.
- RC4: `sipres-rc4-ensayo-migraciones`.
- Base en ambos contenedores: `sipres_docker_curado`.
- Puerto publicado RC4: `127.0.0.1:13308`.

No acepta otros nombres. Verifica que los volúmenes MariaDB sean distintos,
abre transacciones consistentes `READ ONLY` y nunca incluye valores de filas en
el informe. Las claves primarias se representan mediante SHA-256.

## Prevalidación

Obtener los nombres exactos de los dos volúmenes, sin imprimir variables de
entorno ni credenciales:

```bash
docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}' \
  sipres-prueba-restauracion-20261023
docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}' \
  sipres-rc4-ensayo-migraciones
```

La salida del informe debe ser un archivo inexistente dentro de un directorio
privado. No ejecutar el script Python con `sudo` ni pasar contraseñas en la
línea de comandos. Si el usuario de Ubuntu no puede leer el socket Docker,
realizar antes `sudo -v` interactivamente: el auditor reintentará **únicamente**
`sudo -n docker inspect` y fallará si la autorización no está disponible.
No modifica la configuración de permisos del socket ni ejecuta otros comandos Docker.

## Ejecución de solo lectura

Desde el entorno Python del proyecto, con `mysqlclient` disponible:

```bash
python scripts/auditar_integridad_rc3_rc4.py \
  --origen-volumen NOMBRE_EXACTO_VOLUMEN_RC3 \
  --destino-volumen NOMBRE_EXACTO_VOLUMEN_RC4 \
  --salida ~/.local/share/sipres/rc4-ensayo-migraciones/rc4_integridad_contenido.json \
  --confirmar AUDITAR_RC3_RC4_SOLO_LECTURA
```

El programa intenta utilizar las credenciales locales ya contenidas en cada
contenedor, sin mostrarlas. Si el contenedor no las conserva, pueden definirse
privadamente para el proceso mediante:

- `SIPRES_RC4_AUDIT_USER_ORIGEN`
- `SIPRES_RC4_AUDIT_PASSWORD_ORIGEN`
- `SIPRES_RC4_AUDIT_USER_DESTINO`
- `SIPRES_RC4_AUDIT_PASSWORD_DESTINO`

No guardar esas variables en el repositorio ni en el informe.

El resultado `APROBADO` exige simultáneamente:

- las 139 tablas RC3 presentes y las 31 tablas RC4 esperadas;
- todas las filas RC3 presentes con el mismo SHA-256 sobre columnas comunes;
- solamente el cambio documentado de `COMPRAS.url_name` y `actualizado_en`;
- exactamente 31 content types, 124 permisos Django, 16 migraciones, tres
  roles de Compras y tres permisos de rol nuevos;
- tablas nuevas todavía vacías;
- cero referencias foráneas huérfanas en RC3 y RC4.

Ante una identidad, volumen, puerto, esquema, inserción o fila inesperados, la
herramienta termina con `BLOQUEADO` y no intenta reparar nada.
