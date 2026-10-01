# Reingresos de trabajadores

Un reingreso crea otro Trabajador y otro User mediante el alta habitual de RH.
No reactiva registros anteriores ni copia relaciones documentales u operativas.
El expediente nuevo enlaza al anterior por `ingreso_anterior` (PROTECT).

## Identidad y restricciones

- CURP y RFC se normalizan y detectan coincidencias de historial.
- Solo son históricos elegibles los registros inactivos en BAJA o FINIQUITADO.
- Un registro vigente (incluso REGISTRADO o inactivo sin baja formal) bloquea otra alta.
- Una coincidencia parcial de CURP/RFC requiere aclaración de RH; no se fusiona.
- RH debe confirmar el aviso de historial antes de continuar.
- El nuevo ingreso no puede ser anterior a la fecha de baja del ingreso enlazado.
- ID biométrico conserva su unicidad global: asignar otro identificador para evitar
  mezclar asistencias. No se liberan ni modifican los identificadores históricos.
- NSS no era único; no se añadió ni retiró una restricción sobre él. La identidad
  primaria de este flujo es CURP/RFC. Los nombres no se usan como clave única.

La migración 0055 sustituye la unicidad global de CURP/RFC por columnas generadas
`curp_vigente` y `rfc_vigente`, únicas y calculadas por la base de datos. Devuelven
NULL solo para históricos cerrados e inactivos. Esto permite múltiples históricos
y protege contra dos altas simultáneas también en MariaDB, sin índices parciales.
Se conservan índices de búsqueda sobre los campos originales.

La cuenta nueva recibe username con sufijo si el anterior existe, contraseña
temporal y cambio obligatorio en primer acceso. No se copia la contraseña anterior.
La recuperación de correo considera solo registros/cuentas vigentes, permitiendo
que un histórico y un reingreso compartan correo sin recuperar la cuenta anterior.

La migración no modifica usuarios, estados ni documentos existentes. Una reversión
después de registrar reingresos no puede restablecer unicidad global sin resolver
primero los duplicados históricos: no borrar esos registros para revertirla.

## Verificación

169 pruebas de Recursos Humanos, Accounts y Sistema aprobadas en MariaDB.
Incluyen reingreso tras baja/finiquito, confirmación de historial, expediente vacío,
conservación del registro y contraseña anteriores, rechazo de duplicados también
en inserciones directas, bloqueo de reactivación y recuperación para la cuenta nueva.
