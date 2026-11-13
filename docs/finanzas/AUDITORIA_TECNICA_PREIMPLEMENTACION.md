# SiPREs — Auditoría técnica preimplementación de Área Contable–Finanzas

**Fecha de auditoría:** 13 de noviembre de 2026  
**Alcance:** análisis estático del worktree actual; sin cambios funcionales, migraciones, acceso a bases ni ejecución de Docker.  
**Referencia inspeccionada:** rama `feat/finanzas`, commit `aa8a1c2225f5668170d4c02c5d8174ec6e572f03` (`feat(finanzas): integrar dashboard inicial y permisos`).  
**Convenciones:** **[CÓDIGO]** confirmado en el repositorio; **[DECISIÓN]** aprobado en `DECISIONES_FUNCIONALES.md`; **[INFERENCIA]** conclusión técnica derivada; **[PENDIENTE]** requiere validación adicional.

## 1. Resumen ejecutivo

### Dictamen

**LISTO CON CONDICIONES.** SiPREs tiene una base transversal útil para iniciar el catálogo de emisores y su configuración fiscal versionada (Fase 1.3A): aplicación independiente, RBAC efectivo por roles y permisos individuales, transacciones atómicas, patrones de idempotencia, auditoría transversal y navegación WorkTabs. No está listo todavía para construir de forma segura la prefacturación desde cotizaciones ni el timbrado.

Las condiciones que deben resolverse antes de esas fases son:

1. definir y persistir el linaje de partidas entre versiones comerciales, porque hoy cada versión copia filas con nuevas claves y no conserva equivalencia explícita;
2. versionar los datos fiscales del receptor: `ClienteFiscal` es un `OneToOne` mutable y no puede representar historia fiscal;
3. ampliar el RBAC con acciones fiscales explícitas y alcance por objeto (propio/todos), sin deducir facultades fiscales de `FINANZAS/ver`, de la jerarquía o del área;
4. definir custodia de CSD/credenciales y elegir PAC antes de almacenar secretos o timbrar;
5. verificar en una copia aislada de MariaDB el esquema y los roles realmente instalados, porque esta auditoría no consultó la base del laboratorio.

### Estado funcional actual

- **[CÓDIGO]** `apps/finanzas/` existe, está en `INSTALLED_APPS`, expone `/finanzas/`, protege el dashboard con `FINANZAS/ver`, integra WorkTabs y no tiene modelos persistentes (`config/settings.py:96-122`, `config/urls.py:24-40`, `apps/finanzas/models.py`, `apps/finanzas/views.py:12-30`).
- **[CÓDIGO]** existen ocho pruebas iniciales de acceso, renderizado, WorkTabs y ausencia de efectos comerciales (`apps/finanzas/tests/test_acceso.py:17-110`). No fueron ejecutadas en esta auditoría.
- **[DECISIÓN]** `docs/finanzas/DECISIONES_FUNCIONALES.md` contiene las decisiones DF-FIN-001 a 008.2 y 013 a 017 resumidas en el encargo. Su encabezado indica última actualización 12/11/2026.
- **[CÓDIGO/GIT]** el documento de decisiones está en un directorio no rastreado (`?? docs/finanzas/`); por tanto su contenido está presente, pero **no está versionado por Git** en el estado inspeccionado.
- **[PENDIENTE]** el laboratorio 8140 no se inspeccionó en ejecución. El Compose declara proyecto `sipres-api-finanzas-dev`, MariaDB 11.4, puerto local 8140 y volúmenes exclusivos, pero referencia la etiqueta de imagen `sipres-api-finanzas-dev-web:c04c3cc`, anterior al HEAD actual. No se puede afirmar qué imagen está corriendo sin inspeccionar Docker.

## 2. Estado real del repositorio

### Git y entorno

| Elemento | Resultado |
|---|---|
| Ruta | `/home/danielodev/Proyectos/sipres-api-finanzas` |
| Rama | `feat/finanzas` |
| HEAD | `aa8a1c2225f5668170d4c02c5d8174ec6e572f03` |
| Commit base citado históricamente | `c04c3cc9e19f8333118504d05d18806a3ffb45f9` |
| Diferencia desde base | 17 archivos; incorporación del esqueleto, dashboard, pruebas y navegación de Finanzas |
| Estado previo a esta auditoría | `?? docs/finanzas/` |
| Python del host | 3.12.3 |
| Django declarado | 6.0.4 (`requirements.txt:2`) |
| Django del host | no instalado en el intérprete del host; no se alteró el entorno |
| Backend de datos | `django.db.backends.mysql`, UTF-8 MB4 (`config/settings.py:167-178`) |
| Driver declarado | `mysqlclient==2.2.8` (`requirements.txt:8`) |

El HEAD esperado por el encargo anterior (`c04c3cc…`) cambió: el commit actual contiene exclusivamente el incremento que creó Finanzas y su interfaz. No se cambió de rama ni se descartaron cambios.

### Aplicaciones instaladas

**[CÓDIGO]** Hay 15 aplicaciones SiPREs registradas (`config/settings.py:106-121`):

| Aplicación | Responsabilidad observable | Relevancia para Finanzas |
|---|---|---|
| `core` | navegación, validadores, entrega de medios privados | navegación y futura descarga segura |
| `accounts` | autenticación y cambio de contraseña | autenticación institucional |
| `auditoria` | app registrada sin modelos propios | no confundir con `EventoOperativo` de Sistema |
| `notificaciones` | capa de presentación/servicios sin modelos propios | avisos fiscales futuros |
| `catalogos` | utilidades de catálogo sin modelos propios | posible reutilización de patrones |
| `recursos_humanos` | personas, áreas, puestos y documentos | identidad y jerarquía organizacional |
| `mi_espacio` | calendario y experiencia personal | bandejas personales futuras |
| `direccion` | empresas y configuración directiva | vínculo organizacional de emisores |
| `sistema` | RBAC, notificaciones, credenciales y auditoría | seguridad y trazabilidad |
| `reglamento` | inducción y reglamentos | sin dependencia fiscal directa |
| `ventas` | clientes, cotizaciones, pagos y expedientes | principal origen comercial |
| `proyectos` | flujo técnico basado principalmente en modelos de otras apps | evitar efectos al facturar |
| `almacen` | inventario, movimientos, entregas y paquetería | no debe ser afectado por CFDI |
| `compras` | adquisiciones, pagos externos y recepción | posible consulta contable posterior, fuera de la primera fase |
| `finanzas` | dashboard vacío y control de acceso inicial | dominio fiscal por construir |

### Migraciones observables en código

| Aplicación | Última migración | Cantidad de archivos numerados |
|---|---:|---:|
| Dirección | `0004_salariominimogeneral.py` | 4 |
| Sistema | `0021_lecturanotificacionsistema.py` | 21 |
| Compras | `0015_ordenes_desde_adjudicacion.py` | 15 |
| Almacén | `0041_precision_milesimas_inventario.py` | 41 |
| Recursos Humanos | `0072_resguardos_persona_operativa.py` | 72 |
| Ventas | `0037_permiso_gestion_site_surveys.py` | 37 |
| Finanzas | ninguna | 0 |

**[PENDIENTE]** estos son archivos del repositorio, no migraciones aplicadas. No se ejecutó `showmigrations`, `migrate --plan` ni se consultó `django_migrations`.

### Documentación funcional

`docs/finanzas/DECISIONES_FUNCIONALES.md` es sustancialmente completo respecto de las decisiones suministradas. Distingue decisiones aprobadas de pendientes y deja expresamente abiertos PAC/CSD, retenciones, excepciones PUE/PPD, anticipos fiscales, series, reportes y definición exacta de jefaturas/contadora. La discrepancia técnica es que el documento no está rastreado por Git; además DF-FIN-016 describe una cadena padre-hijas que no coincide literalmente con el mecanismo de versiones estándar del código (véase sección 5).

## 3. Inventario de dependencias relevantes

### Dependencias que sí pueden reutilizarse

1. **RBAC institucional:** roles principal/adicionales e individuales se combinan en `PerfilUsuarioSistema.tiene_permiso` y `permisos_service` (`apps/sistema/models.py:134-253`, `apps/sistema/services/permisos_service.py:9-17,20-160`).
2. **Auditoría:** `EventoOperativo` ofrece actor, snapshots, correlación, referencias y clave de deduplicación única; el servicio exige contratos de campos y bloquea claves sensibles (`apps/sistema/models.py:553-642`, `apps/sistema/services/auditoria_operativa.py:1-13,39-87,97-135,235-248`).
3. **Transacciones:** Ventas y Compras usan `transaction.atomic`, `select_for_update`, claves idempotentes y restricciones únicas. Son patrones reutilizables, no servicios fiscales listos.
4. **Navegación:** `build_navigation_context` sanea URLs y prepara breadcrumbs; `navigation-context.js` valida origen, fuente, URLs y estado V2 (`apps/core/navigation.py:4-57`, `static/js/base/navigation-context.js:1-154`).
5. **Cliente y origen comercial:** `Cliente`, `ExpedienteServicio`, `Cotizacion`, `CotizacionDetalle` y `PagoCotizacion` pueden referenciarse mediante `PROTECT` y copiarse a snapshots fiscales.

### Dependencias que requieren adaptación

1. **Datos fiscales del cliente:** `ClienteFiscal` no tiene versiones, vigencias ni auditoría de cambio.
2. **Archivos privados:** la lista cerrada solo permite Almacén, RRHH y un campo de Ventas; no admite XML/PDF/acuses fiscales (`apps/core/media_protegida.py:15-41`).
3. **Permisos:** el RBAC solo conoce seis acciones genéricas y algunas acciones granulares no fiscales (`apps/sistema/models.py:87-123,199-224,259-294`).
4. **Auditoría:** cada acción fiscal deberá registrar su política propia; no se pueden enviar payloads PAC, llaves o certificados al JSON de eventos.
5. **Notificaciones:** existe soporte `FINANZAS` como destino (`apps/sistema/models.py:309-325`), pero no hay eventos fiscales definidos.

### Dependencias que Finanzas no debe invocar

- `apps.ventas.services.pagos.registrar_pago_cotizacion`: crea un pago comercial, actualiza control de anticipo, evalúa activación y audita (`apps/ventas/services/pagos.py:84-240`).
- `apps.ventas.services.activacion_operativa.evaluar_activacion_por_pago`: puede crear solicitudes, cambiar expediente, enviar requisición a Proyectos y notificar Dirección/Proyectos (`apps/ventas/services/activacion_operativa.py:90-149,152-225`).
- servicios de reservas, requisiciones, inventario o recepción de Almacén.

Finanzas necesita adaptadores de **consulta** de Ventas y servicios fiscales propios. Timbrar, emitir un complemento o asignar un pago fiscal nunca debe registrar de nuevo el pago comercial.

## 4. Modelos y relaciones existentes

### Cliente y receptor comercial

**`Cliente`** (`apps/ventas/models.py:21-65`)

- datos comerciales: nombre, tipo, teléfono, correo, observaciones, activo y timestamps;
- índices en nombre, tipo y activo;
- no contiene identidad fiscal ni restricción de nombre único.

**`ClienteFiscal`** (`apps/ventas/models.py:146-229`)

- `OneToOneField` a `Cliente`, `CASCADE`, related name `datos_fiscales`;
- RFC, razón social, régimen, CP fiscal, domicilio, correo y constancia;
- índices en RFC y activo, pero RFC no es único;
- el `save` solo normaliza el RFC a mayúsculas y espacios;
- no conserva versiones, vigencias, autor, motivo, hash documental ni uso CFDI.

**Consecuencia:** es fuente editable para preparar un receptor, pero no evidencia histórica suficiente para un CFDI. Debe mantenerse para compatibilidad comercial y proyectarse a una versión fiscal/snapshot inmutable en Finanzas.

### Empresa

`Empresa` contiene nombre comercial, razón social, RFC opcional no único, domicilio fiscal, representante, estado activo y organigrama (`apps/direccion/models.py:21-95`). Es identidad organizacional, no configuración fiscal completa: carece de régimen fiscal, CP estructurado, nombre fiscal versionado, certificados, series, entorno PAC y vigencias. Debe relacionarse opcionalmente con `EmisorFiscal`, no convertirse directamente en el agregado fiscal.

### Expediente, cotización y detalle

`ExpedienteServicio` relaciona cliente con contacto, dirección de servicio, responsables, Site Survey y estado; cliente usa `PROTECT` (`apps/ventas/models.py:680-810`). Es un origen comercial útil, no un expediente fiscal.

`Cotizacion` (`apps/ventas/models.py:917-1304`):

- folio único, consecutivo, versión y restricción única `(consecutivo, version)`;
- cliente y expediente con `PROTECT`;
- membrete GDS/OSFRA es identidad gráfica, no emisor fiscal (`:975-1010`);
- condición de pago comercial, IVA global editable y totales comerciales (`:1012-1049,1261-1304`);
- estados hasta aceptada/rechazada/cancelada (`:941-951`);
- no tiene moneda, tipo de cambio, uso CFDI, objeto de impuesto, método/forma SAT, retenciones o emisor fiscal.

`CotizacionDetalle` (`apps/ventas/models.py:1793-1908`):

- FK a cotización con `CASCADE` y producto opcional con `SET_NULL`;
- descripción original, descripción final, claves/unidades SAT textuales, cantidad, unidad, precios e importe;
- no existe `UniqueConstraint(cotizacion, partida)` ni identificador de linaje entre versiones;
- las claves SAT existentes son datos comerciales asistidos, no validación fiscal suficiente.

### Anticipos y pagos

`ControlAnticipoCotizacion` es `OneToOne` a la cotización con `CASCADE`; mantiene porcentaje/monto requerido, monto recibido, estado y últimos metadatos de pago (`apps/ventas/models.py:2159-2264`). `PagoCotizacion` es el detalle confirmado con FK `PROTECT`, monto, fecha, forma, referencia y actor (`:2267-2293`). No tiene estado de reverso, moneda, cuenta, conciliación ni clave idempotente propia.

El servicio compensa pagos históricos sin fila individual usando `max(sum(PagoCotizacion), control.monto_recibido)` (`apps/ventas/services/activacion_operativa.py:26-37`). Por ello puede existir saldo histórico no desglosable para un complemento fiscal.

### Compras

Compras ya modela órdenes, solicitudes y pagos externos con `PROTECT`, moneda y claves idempotentes (`apps/compras/models.py:1306-1437`). Son egresos/adquisiciones, no pagos de receptores ni CFDI de ingreso. Pueden alimentar reportes contables futuros, pero no deben reutilizarse como pagos fiscales de Ventas.

### Usuarios y permisos

- `RolSistema`: clave única, área y jerarquía (`apps/sistema/models.py:11-64`).
- `PerfilUsuarioSistema`: usuario uno a uno; rol principal `PROTECT`; roles adicionales M2M; trabajador `SET_NULL`; empresa/área `PROTECT` (`:134-185`).
- `PermisoRolModulo` y `PermisoUsuarioModulo`: una fila única por rol/módulo o perfil/módulo (`:87-128,259-303`). Las concesiones son aditivas; no hay denegación explícita.
- la clave técnica del rol es exactamente `DIRECCION_REPRESENTANTE_LEGAL`, pero su jerarquía definida es `OPERATIVO_AREA`, no `JEFE_AREA` (`apps/sistema/management/commands/preparar_roles_direccion_gds.py:21-29`).

### Auditoría

`EventoOperativo` es un registro transversal insert-only con deduplicación única. `save()` exige `force_insert`; `delete()` está bloqueado. La propia documentación advierte que SQL directo o `QuerySet.update()` eluden esa protección (`apps/sistema/models.py:553-559,610-642`). Los historiales fiscales críticos deben combinar modelo de dominio inmutable y evento transversal.

## 5. Hallazgos técnicos numerados

### H-01 — El versionado estándar no usa una relación padre-hija persistente (crítico)

**[CÓDIGO]** al crear una versión, la vista agrupa por `consecutivo`, exige que sea la última y rechazada, incrementa `version` y asigna a la nueva fila `cotizacion_original=cotizacion_original.cotizacion_original` (`apps/ventas/views.py:6849-6933`). Para una cotización normal cuyo campo es nulo, sus versiones continúan con ese campo nulo. La FK `cotizacion_original` sirve a cotizaciones adicionales, según su related name `cotizaciones_adicionales` (`apps/ventas/models.py:985-991`).

**[CONTRADICCIÓN]** DF-FIN-016 habla de cadena padre-hijas. La regla funcional es válida, pero la topología técnica real es `(consecutivo, version)` para versiones estándar y una FK con otra semántica para adicionales.

### H-02 — No existe equivalencia de partidas entre versiones (crítico)

**[CÓDIGO]** cada versión copia las partidas a filas nuevas (`apps/ventas/views.py:6935-6961`). Conserva número, producto y texto, pero no la PK origen. Número, descripción, producto o importe pueden cambiar y no constituyen una identidad segura. No hay una restricción única por partida ni un UUID de linaje (`apps/ventas/models.py:1793-1908`).

**[IMPACTO]** no puede garantizarse DF-FIN-014/016 ni impedir facturación duplicada transversal inventando una comparación textual. Se requiere una decisión y migración comercial/fiscal aditiva antes de prefacturar desde cotizaciones versionadas.

### H-03 — El selector existente de cotización “vigente” no equivale a facturable (alto)

`_resolver_cotizacion_vigente` reconoce explícitamente que no hay FK de sustitución ni marca de vigencia; elige la activa no terminal más reciente y, si no, la rechazada más reciente (`apps/ventas/services/seguimiento_servicios_service.py:188-230`). Puede devolver borradores o revisiones. Finanzas necesita un servicio propio de elegibilidad que exija la versión comercial vigente, activa y `ACEPTADA`, sin modificar el helper operativo.

### H-04 — Los pagos permanecen ligados a la versión donde se registraron (alto)

`PagoCotizacion.cotizacion` es una FK directa. La copia de versión no migra pagos ni controles. **[INFERENCIA]** un pago de una versión anterior no aparece automáticamente en la hija. Cualquier herencia o conciliación entre versiones exige política funcional, no una suma implícita.

### H-05 — Registrar pagos comerciales activa procesos operativos (crítico)

`registrar_pago_cotizacion` bloquea filas, crea el pago, actualiza anticipo y llama a `evaluar_activacion_por_pago` dentro de la transacción (`apps/ventas/services/pagos.py:84-218`). La activación puede generar requisición, cambiar expediente y notificar (`apps/ventas/services/activacion_operativa.py:90-149`). Finanzas debe consultar pagos, nunca reutilizar ese comando para crear una aplicación fiscal.

### H-06 — Hay idempotencia útil, pero acoplada a la auditoría de Ventas (medio)

La clave de solicitud se normaliza a UUID; la deduplicación se guarda en `EventoOperativo`, recupera el `pago_id` y compara el payload (`apps/ventas/services/pagos.py:42-48,110-154`). Es un patrón válido, pero una operación fiscal debe tener su propia restricción de negocio e idempotencia; no depender solo de que exista un evento JSON.

### H-07 — `ClienteFiscal` no satisface versionado ni snapshot (crítico)

El registro único mutable contradice la necesidad de que todos los facturadores actualicen datos compartidos conservando historia (DF-FIN-007). Un CFDI emitido nunca debe consultar dinámicamente esos campos para reconstruir su receptor.

### H-08 — La aceptación comercial existente no es aceptación de prefactura (alto)

`cotizacion_cliente_acepta` cambia `ENVIADA_CLIENTE` a `ACEPTADA`, crea el control de anticipo y cambia el expediente (`apps/ventas/views.py:6311-6374`). DF-FIN-004 exige aceptación de la prefactura y su invalidación por cambios materiales. Debe existir un registro fiscal separado; no se debe volver a llamar esta vista/servicio.

### H-09 — IVA comercial y fiscal tienen reglas distintas (alto)

Ventas admite cualquier porcentaje no negativo y recalcula IVA global (`apps/ventas/models.py:1026-1045,1261-1304`). DF-FIN-017 limita inicialmente el dominio fiscal ordinario a 16 % y ordena bloquear otros tratamientos hasta validarlos. Finanzas debe validar su propio catálogo/tasa y copiar importes; no modificar Ventas ni asumir que todo IVA comercial es timbrable.

### H-10 — El membrete no identifica al emisor fiscal (alto)

`Cotizacion.membrete` solo distingue GDS/OSFRA y declara que es identidad gráfica (`apps/ventas/models.py:975-1010`). DF-FIN-003 permite al facturador elegir libremente cualquier emisor activo. El origen comercial puede sugerir, nunca imponer.

### H-11 — El RBAC actual no distingue acciones fiscales (alto)

`FINANZAS/ver` es el único identificador usado por la app (`apps/finanzas/permissions.py:1-4`). Las acciones fiscales solicitadas no existen en los dos modelos de permisos ni en el mapeo del servicio. Reutilizar `crear/editar/autorizar` para todo produciría sobreautorización.

### H-12 — La jerarquía no debe determinar por sí sola privilegios fiscales (alto)

Los roles solo distinguen área y tres jerarquías. DF-FIN-002 habla de jefaturas **autorizadas**, no de todas las jefaturas. DF-FIN-001 exige una contadora designada. Se necesitan facultades explícitas y filtros por objeto. La clave de Representante Legal sí está declarada, pero su presencia real en la base no fue verificada.

### H-13 — Los archivos fiscales requieren una política privada nueva (alto)

La descarga privada actual usa una lista cerrada de modelos/campos y permiso de módulo (`apps/core/media_protegida.py:15-41,75-99`). XML, PDF, acuses y CSF no deben servirse por `MEDIA_URL` abierto ni por un simple `FINANZAS/ver`; se necesita autorización por documento y alcance propio/todos.

### H-14 — No existe almacenamiento seguro de CSD o credenciales PAC (crítico para timbrado; no para 1.3A)

No se encontraron modelos CFDI/PAC/timbrado ni un almacén de secretos de aplicación. `EventoOperativo` rechaza claves sensibles. Hasta definir custodio, rotación, cifrado/KMS o secretos externos, los certificados y contraseñas no deben persistirse en campos ordinarios ni en auditoría.

### H-15 — La base de navegación y dashboard es adecuada, pero todavía neutra (bajo)

El dashboard es GET-only, sanea el contexto y no consulta datos fiscales (`apps/finanzas/views.py:12-30`). La plantilla tiene indicadores neutros, filtros deshabilitados, tabla vacía, responsive y estilos oscuros (`templates/finanzas/index.html:14-142`, `static/css/modules/finanzas/finanzas.css:1-299`). Es una base válida para un flujo guiado.

### H-16 — Estado de laboratorio no demostrado (medio)

El Compose externo está aislado por nombre, redes y volúmenes, pero la etiqueta declarada corresponde al commit base `c04c3cc`, mientras el repositorio está en `aa8a1c2`. No se ejecutó Docker por restricción. La correspondencia entre código, imagen y migraciones permanece pendiente.

### H-17 — La documentación funcional no está versionada (alto de gobierno)

Las decisiones están completas para el alcance recibido, pero el directorio completo es no rastreado. Una migración fiscal no debe aprobarse hasta incorporar el documento al control de cambios mediante un proceso autorizado.

## 6. Reconstrucción de versiones y facturación

### Respuestas a las ocho preguntas obligatorias

1. **¿Cómo se relacionan padre e hijas?** Las versiones estándar se relacionan por `consecutivo` y `version`; no por `cotizacion_original`. Esa FK representa principalmente cotizaciones adicionales.
2. **¿Cuál es vigente?** No hay marca autoritativa. El servicio de seguimiento usa la activa no terminal más reciente por fecha/versión/PK, con fallback a rechazada. La vista de copia usa la mayor versión del mismo consecutivo.
3. **¿Está autorizada para facturación?** No existe un concepto técnico fiscal. Comercialmente `ACEPTADA` demuestra aceptación de cotización, pero Finanzas debe además comprobar versión vigente, activo, no cancelada/rechazada, partidas disponibles y aceptación de prefactura.
4. **¿Se duplican partidas?** Sí, se crean filas nuevas por versión. No es duplicidad accidental comercial, pero sí impide identidad transversal.
5. **¿Cómo se identifican equivalentes?** No existe evidencia suficiente. No es seguro usar solo `partida`, producto o texto.
6. **¿Qué ocurre con pagos anteriores?** permanecen asociados a la PK de la cotización anterior; no se transfieren.
7. **¿Qué validaciones se necesitan?** linaje persistente de concepto, bloqueo de la cadena, elegibilidad de versión, reclamo único por partida completa, exclusión de prefacturas sustituidas/canceladas, y revalidación antes de timbrar.
8. **¿Cómo conservar historia sin modificar Ventas?** Finanzas puede guardar snapshots y referencias `PROTECT`, pero impedir duplicidad **entre versiones** requiere o bien un identificador estable agregado en Ventas mediante migración aditiva, o un mapeo explícito revisado y persistido en Finanzas. No se recomienda inferirlo automáticamente.

### Contrato de lectura recomendado

Crear en una fase posterior un adaptador `finanzas.services.origenes_ventas` con consultas de solo lectura:

- `obtener_cotizacion_facturable(pk, usuario)`;
- `listar_partidas_disponibles(cadena)`;
- `obtener_snapshot_cliente_y_cotizacion`;
- `listar_pagos_comerciales_confirmados`.

El adaptador debe devolver DTOs inmutables y no exponer métodos de escritura de Ventas. Debe bloquear de nuevo las filas relevantes al confirmar/timbrar, no solo al mostrar el formulario.

## 7. Pagos e integración sin efectos operativos

### Arquitectura propuesta

1. **Pago de Ventas:** referencia de solo lectura a `PagoCotizacion`, `on_delete=PROTECT`, con snapshot de monto/fecha/forma/referencia. No duplicar el pago.
2. **Pago independiente:** modelo propio `PagoFinanzas` para operaciones sin cotización, con idempotencia, estado y auditoría fiscal; no llama a Ventas.
3. **Aplicación fiscal:** `AplicacionPagoFiscal` asigna una fuente de pago a uno o varios comprobantes, con suma protegida por bloqueos y restricciones. Debe existir exactamente una fuente (Ventas o Finanzas).
4. **Legado:** el monto existente únicamente en `ControlAnticipoCotizacion.monto_recibido` no puede producir automáticamente un complemento detallado. Requiere conciliación/documentación manual antes de aplicación fiscal.
5. **PUE/PPD:** servicio de sugerencia separado; el usuario confirma y un validador fiscal bloquea incoherencias. No actualizar la condición comercial de la cotización.

### Controles transaccionales

- `transaction.atomic` en toda aplicación/desaplicación;
- `select_for_update` sobre pago fuente, comprobantes y aplicaciones activas;
- clave idempotente única + hash de payload; misma clave/datos devuelve resultado, misma clave/datos distintos produce conflicto;
- restricciones `CheckConstraint` de montos positivos y origen exclusivo;
- saldo calculado dentro de la transacción;
- ningún efecto sobre expediente, requisiciones, reservas o inventario.

## 8. Arquitectura fiscal recomendada

### Modelos indispensables

#### `EmisorFiscal` — Fase 1.3A

- responsabilidad: catálogo estable de RFC emisores seleccionables;
- relación opcional 1:N mediante `ForeignKey(PROTECT)` con `direccion.Empresa`;
- campos: UUID, RFC normalizado único, nombre fiscal, tipo persona, activo, orden, creado/actualizado por y timestamps;
- no almacenar CSD, clave privada ni contraseña;
- inactivar, no eliminar, si tiene configuración/documentos.

#### `ConfiguracionFiscalEmisor` — Fase 1.3A

- configuración versionada: emisor `PROTECT`, versión, régimen, CP expedición, nombre fiscal, vigencia inicio/fin, estado borrador/vigente/retirada, actor y timestamps;
- `UniqueConstraint(emisor, version)`; índices `(emisor, estado)` y vigencias;
- una sola configuración vigente por emisor, garantizada por servicio atómico con bloqueo del emisor. No depender exclusivamente de una restricción condicional no portable;
- versiones usadas por documentos quedan inmutables.

#### `PerfilFiscalClienteVersion` — antes de prefacturas

- versión inmutable de los datos compartidos de `ClienteFiscal`;
- referencia `PROTECT` a Cliente y opcional a ClienteFiscal fuente;
- RFC, razón social, régimen, CP, correo/uso CFDI cuando corresponda, vigencia, autor y huella;
- evita modificar CFDI históricos y satisface DF-FIN-007.

#### `ExpedienteFacturacion` — fase de prefacturas

- agregado documental/genealógico para una operación de cliente;
- origen cotización o independiente; cliente opcional para público general según decisión futura;
- no sustituye `ExpedienteServicio`;
- agrupa prefacturas, comprobantes y genealogía visual.

#### `Prefactura`

- UUID/folio interno, expediente, origen, cotización opcional `PROTECT`, emisor/configuración `PROTECT`, receptor versión y snapshot, responsable, creador, moneda/tipo de cambio, método/forma sugeridos y confirmados, totales, estado, versión de contenido y hash;
- aceptación separada con versión/hash aceptado, medio, fecha, actor y confirmación manual;
- cambios materiales incrementan versión e invalidan aceptación.

#### `PrefacturaConcepto` y `PrefacturaConceptoImpuesto`

- conceptos snapshot; referencia opcional `PROTECT` a `CotizacionDetalle`;
- cantidad inmutable para origen cotización y solo partida completa;
- impuestos como filas tipadas, no porcentaje arbitrario; inicialmente solo traslado IVA 16 % para casos admitidos;
- restricción única por prefactura/orden y control de cobertura de partida.

#### `ComprobanteFiscal`

- posterior al adaptador PAC;
- UUID fiscal, tipo I/E/P, emisor/receptor/conceptos snapshot, sellos/cadenas/fechas/estado SAT, folio/serie y hash;
- inmutable tras timbrado; las transiciones viven en modelos de operación/historial.

#### `RelacionComprobanteFiscal`

- relación fiscal SAT tipada entre comprobantes, separada de genealogía visual;
- restricción única `(origen, relacionado, tipo_relacion)` y prohibición de ciclos/autorelación.

#### `OperacionTimbrado` e `HistorialEstadoFiscal`

- necesarios al integrar PAC: intento, clave idempotente, hash de solicitud, proveedor, estado, códigos, timestamps y correlación;
- nunca guardar CSD, contraseña o payload XML sensible en `EventoOperativo`;
- respuesta/documentos se guardan en almacenamiento privado con checksum.

#### `AplicacionPagoFiscal` y `PagoFinanzas`

- necesarios para DF-FIN-008/008.1;
- se posponen hasta después de facturas de ingreso y decisiones de complementos;
- fuente exclusiva Ventas/Finanzas, asignaciones parciales controladas y auditoría.

### Modelos que conviene posponer

- `SolicitudCancelacionCFDI`: DF-FIN-001 prohíbe un flujo digital de aprobaciones internas. Solo se necesita una operación fiscal de cancelación ejecutada por la contadora y trazabilidad PAC/SAT cuando se implemente.
- `ConfiguracionPAC`: posponer hasta elegir proveedor. Diseñar interfaz/adaptador, no un esquema acoplado prematuramente.
- CFDI E/P, retenciones, público general y notas de crédito: preparar extensibilidad, no habilitar hasta cerrar requisitos fiscales.

### Secretos

Los metadatos no secretos del PAC pueden vivir en DB. Credenciales, contraseñas y claves privadas deben inyectarse mediante un gestor de secretos/volúmenes cifrados con ACL, referencias opacas y rotación. El certificado público puede versionarse; la llave privada no debe estar en Git, auditoría, logs ni snapshots.

## 9. Matriz de permisos

| Acción | Permiso propuesto | Alcance/condición |
|---|---|---|
| Entrar al módulo y ver propios | `FINANZAS/ver` | documentos cuyo responsable sea el usuario |
| Ver todos | `FINANZAS/ver_todos_documentos_fiscales` | jefaturas expresamente autorizadas, Dirección y Contabilidad; no concede edición |
| Crear prefactura | `FINANZAS/crear_prefactura` | facturador autorizado |
| Editar borrador propio | `FINANZAS/editar_prefactura` | responsable actual, estado editable |
| Reasignar | `FINANZAS/reasignar_prefactura` | jefatura autorizada; destino debe ser facturador; conservar historial |
| Timbrar | `FINANZAS/timbrar_cfdi` | aceptación vigente y validaciones fiscales |
| Descargar XML/PDF | `FINANZAS/descargar_documento_fiscal` | además aplicar alcance propio/todos al objeto |
| Administrar emisores | `FINANZAS/administrar_emisores` | además exigir rol efectivo exacto `DIRECCION_REPRESENTANTE_LEGAL` |
| Configuración fiscal | `FINANZAS/administrar_configuracion_fiscal` | separar de selección libre de emisor |
| Cancelar | `FINANZAS/cancelar_cfdi` | concesión individual a la contadora designada; no por área/jerarquía |
| Reportes | `FINANZAS/ver_reportes_fiscales` | según alcance aprobado posteriormente |

### Estrategia RBAC

**[PROPUESTA]** ampliar aditivamente `PermisoRolModulo` y `PermisoUsuarioModulo` con acciones fiscales y mapearlas en un servicio único. Es consistente con el repositorio, pero implica migración de Sistema y aumenta columnas. Una tabla normalizada de acciones sería más flexible, pero es un rediseño transversal de mayor riesgo; no se justifica en 1.3A.

Los servicios, vistas, API y descargas deben repetir la autorización. Las consultas deben filtrar por objeto, no descargar todo y ocultarlo en plantilla. Ser superusuario conserva administración técnica, pero las pruebas deben verificar su comportamiento explícito.

## 10. Riesgos clasificados

| ID | Criticidad | Riesgo | Impacto | Mitigación |
|---|---|---|---|---|
| R-01 | Crítico | sin linaje de partidas entre versiones | doble facturación o bloqueo incorrecto | decisión y modelo de linaje antes de prefacturas desde cotización |
| R-02 | Crítico | receptor fiscal mutable y sin versiones | CFDI histórico reconstruido con datos nuevos | versión + snapshot inmutable |
| R-03 | Crítico | reutilizar registro de pago de Ventas | activación de servicios, requisiciones y notificaciones | adaptador read-only y pagos fiscales propios |
| R-04 | Crítico | custodia CSD/PAC indefinida | exposición de llaves o timbrado no controlado | no almacenar secretos en 1.3A; cerrar arquitectura de secretos |
| R-05 | Alto | permisos fiscales ausentes | sobreautorización por `ver/crear/autorizar` | acciones explícitas, alcance por objeto y pruebas negativas |
| R-06 | Alto | aceptación de cotización confundida con prefactura | timbrado sin aprobación del contenido fiscal | aceptación versionada/hash fiscal independiente |
| R-07 | Alto | IVA comercial arbitrario | CFDI fiscalmente incorrecto | validador fiscal cerrado a casos admitidos |
| R-08 | Alto | pagos históricos agregados sin detalle | complemento no sustentable | conciliación manual y bloqueo hasta evidencia |
| R-09 | Alto | decisiones funcionales fuera de Git | implementación contra requisitos no controlados | versionar por proceso autorizado antes de migraciones fiscales |
| R-10 | Alto | descarga privada basada solo en módulo | fuga de XML/PDF de terceros | autorización por documento y alcance propio/todos |
| R-11 | Medio | imagen 8140 puede ser anterior al HEAD | validación visual sobre código distinto | reconciliar hash/imagen antes de pruebas de implementación |
| R-12 | Medio | no se verificó esquema MariaDB aplicado | migraciones incompatibles o roles faltantes | clon temporal y `showmigrations` en fase autorizada |
| R-13 | Medio | RFC no único en ClienteFiscal | receptores duplicados/ambiguos | reglas de versión y normalización, sin cambiar silenciosamente Ventas |
| R-14 | Bajo | CSS usa `:has()` | degradación en navegadores antiguos | matriz de navegadores y fallback si GDS lo requiere |

## 11. Contradicciones entre código y decisiones aprobadas

| Decisión | Código actual | Resolución requerida |
|---|---|---|
| DF-FIN-016 cadena padre-hijas | versiones estándar por consecutivo; FK tiene semántica de adicional | nombrar “cadena por consecutivo” o crear linaje explícito sin reinterpretar FK |
| DF-FIN-014 partidas completas entre versiones | partidas copiadas sin identidad estable | modelo/migración de linaje o conciliación explícita |
| DF-FIN-007 historia fiscal | ClienteFiscal único y mutable | versiones fiscales + snapshot |
| DF-FIN-004 aceptación de prefactura | solo aceptación de cotización con efectos operativos | aceptación fiscal independiente, versionada |
| DF-FIN-017 IVA 16 % restringido | porcentaje comercial libre | validación fiscal separada |
| DF-FIN-002 propio/todos | no existen documentos ni permisos de alcance | ownership + permiso global explícito |
| DF-FIN-001 solo contadora cancela | no hay designación técnica ni permiso fiscal | concesión individual explícita; sin workflow interno |
| DF-FIN-003 Representante Legal | clave declarada; existencia DB no verificada | servicio exige clave exacta y permiso; prueba con roles adicionales |

## 12. Riesgos de migración y despliegue

1. Crear Finanzas con FKs `PROTECT` evita borrar fuentes históricas, pero puede bloquear depuraciones legítimas; debe documentarse.
2. Añadir permisos a ambos modelos RBAC requiere migración sincronizada y actualización de formularios/servicios; un campo omitido en cualquiera produce divergencia.
3. La unicidad RFC debe evaluarse contra datos reales antes de imponerla; no añadir `unique=True` a `Empresa.rfc` o `ClienteFiscal.rfc` sin auditoría.
4. Versiones fiscales iniciales no deben fabricarse automáticamente con datos incompletos. Una migración de datos debe separar “pendiente de validar” de “vigente”.
5. Restricciones condicionales y checks deben probarse en MariaDB 11.4, no solo SQLite.
6. Archivos XML/PDF requieren volumen privado, copias de seguridad y restauración verificada; no confiar únicamente en hashes.
7. La imagen actual del Compose del laboratorio está etiquetada con el commit base; antes de migrar debe construirse una imagen identificable y comprobar su correspondencia con el código auditado.

## 13. Pruebas existentes y faltantes

### Existentes

Ocho pruebas de Finanzas cubren resolución de URL, redirección anónima, 403, acceso autorizado, superusuario, métodos permitidos, sidebar/WorkTabs y ausencia de invocación a pagos/activación (`apps/finanzas/tests/test_acceso.py:42-110`). Existen pruebas maduras en Ventas/Compras para bloqueos, idempotencia y concurrencia que sirven como referencia.

### Faltantes antes de 1.3A

- permisos exactos de Representante Legal con rol principal y adicional;
- usuario Dirección genérico no administra emisores;
- usuarios con `FINANZAS/ver` no administran emisores;
- versionado de configuración, una vigente por emisor, concurrencia e inmutabilidad;
- RFC normalizado, duplicados y compatibilidad MariaDB;
- desactivación sin borrar referencias;
- auditoría obligatoria y sin secretos;
- filtros por propio/todos y ataques de IDOR (para fases documentales);
- descargas privadas, cabeceras y archivos ajenos;
- idempotencia de timbrado y respuestas PAC (posterior);
- cadena de cotizaciones, partidas equivalentes y doble facturación (antes de prefacturas);
- pagos históricos, aplicaciones múltiples y concurrencia (posterior).

### Validación realizada en esta auditoría

Solo inspección estática, Git y versiones del host. No se ejecutaron tests, `manage.py check`, `makemigrations`, migraciones, Docker ni consultas DB, en cumplimiento de `AGENTS.md` y las restricciones del encargo. El host no tiene Django instalado; la versión 6.0.4 solo se confirmó en requisitos.

## 14. Plan de implementación por fases

### Fase 1.3A — Emisores fiscales y configuración versionada

- crear modelos `EmisorFiscal` y `ConfiguracionFiscalEmisor`;
- añadir permisos fiscales mínimos para consultar y administrar emisores/configuración;
- servicio de alta/versionado/inactivación atómico;
- vistas/formularios/listados sin CSD ni PAC;
- auditoría específica y pruebas MariaDB aisladas.

**Aceptación:** solo el rol efectivo exacto de Representante Legal con facultad correspondiente administra; todo facturador autorizado puede consultar emisores activos para futura selección; no hay permisos por RFC; configuraciones usadas son inmutables; no se almacenan secretos.

### Fase 1.3B — Receptor fiscal versionado

- `PerfilFiscalClienteVersion`, edición compartida autorizada, historia y snapshot;
- migración asistida desde ClienteFiscal sin declarar automáticamente válidos registros incompletos.

### Fase 1.3C — Expediente y prefactura independiente

- agregado, estados, responsable, conceptos e impuestos limitados;
- aceptación versionada y PDF de revisión;
- empezar por independiente para no depender del linaje comercial.

### Fase 1.3D — Integración con cotizaciones

- resolver linaje de partidas;
- adaptador read-only de Ventas;
- elegibilidad de versión y selección de partidas completas;
- prevención de duplicados entre versiones.

### Fase 1.3E — Seguridad documental y comunicación

- almacenamiento/descarga privada; mensajes preparados para WhatsApp/Outlook; confirmación manual; sin envío automático no aprobado.

### Fase 1.3F — Comprobante y PAC

- solo tras elegir PAC y custodia de CSD;
- operaciones idempotentes, comprobante inmutable, XML/PDF, estados SAT y recuperación.

### Fase 1.3G — Pagos, PUE/PPD y complementos

- adaptador de pagos de Ventas, pagos independientes, aplicaciones, sugerencias y CFDI P;
- conciliación del legado sin desatar efectos operativos.

### Fase 1.3H — Egresos, relaciones y cancelaciones

- CFDI E, sustituciones, relaciones SAT, cancelación exclusiva de contadora y genealogía visual.

## 15. Archivos que será necesario crear o modificar

### Fase 1.3A

**Crear:**

- `apps/finanzas/migrations/0001_initial.py`
- `apps/finanzas/services/emisores.py`
- `apps/finanzas/services/auditoria.py`
- `apps/finanzas/tests/test_emisores.py`
- templates parciales/listado/formularios de emisores
- CSS/JS solo si el flujo lo requiere.

**Modificar:**

- `apps/finanzas/models.py`, `forms.py`, `views.py`, `urls.py`, `permissions.py`, `admin.py`;
- `apps/sistema/models.py` y `apps/sistema/services/permisos_service.py` si se aprueban acciones granulares;
- formularios/vistas de administración de permisos para no dejar campos inaccesibles;
- migraciones de Sistema para las nuevas acciones;
- sidebar solo para subruta autorizada, sin rediseño global;
- documentación funcional y técnica mediante un cambio versionado autorizado.

### Fases posteriores

- nuevos servicios de origen Ventas, snapshots, prefacturas, aceptación, documentos, PAC, pagos y cancelación dentro de `apps/finanzas/`;
- posible migración aditiva en Ventas para linaje estable de partidas, **solo después de aprobar el diseño**;
- extensión cerrada de `apps/core/media_protegida.py` o servicio específico de documentos fiscales con autorización por objeto.

## 16. Primer paquete recomendado: Fase 1.3A

### Modelos mínimos

**`EmisorFiscal`**

- `id` bigint y `uuid` único;
- `empresa` opcional mediante `ForeignKey(PROTECT)` con `direccion.Empresa` (relación 1:N);
- `rfc` normalizado, único y validado (12/13 caracteres conforme tipo);
- `nombre_fiscal`, `tipo_persona`, `activo`, `orden`;
- `creado_por`, `actualizado_por` con `SET_NULL`; timestamps;
- `PROTECT` desde configuraciones y documentos; no borrado físico desde UI.

**`ConfiguracionFiscalEmisor`**

- emisor `PROTECT`, versión positiva, estado;
- régimen fiscal, CP expedición, nombre fiscal efectivo;
- vigencias, observaciones no sensibles, actor/timestamps;
- unique emisor/versión, checks de vigencias y servicio de única vigente;
- sin campos PAC, CSD, contraseña o llave privada.

### Permisos y servicios

- `ver_emisores` para facturadores que deben elegir activos;
- `administrar_emisores` y `administrar_configuracion_fiscal` con defensa doble: permiso efectivo + rol exacto `DIRECCION_REPRESENTANTE_LEGAL`;
- servicio `crear_emisor`, `crear_version_configuracion`, `activar_version`, `inactivar_emisor` con `atomic/select_for_update` y auditoría obligatoria;
- ninguna autorización por emisor y ninguna asociación usuario-RFC.

### Orden de ejecución

1. aprobar preguntas bloqueantes de 1.3A;
2. versionar `DECISIONES_FUNCIONALES.md`;
3. auditar datos reales de `Empresa.rfc` en copia aislada;
4. crear modelos y migraciones aditivas;
5. ampliar RBAC y administración;
6. servicios/auditoría;
7. interfaz;
8. pruebas unitarias, permisos, concurrencia y MariaDB 11.4;
9. `check`, `makemigrations --check`, plan de migración en clon;
10. revisión antes de tocar laboratorio persistente.

### Riesgos específicos

- RFC duplicados/incompletos en Empresa;
- confundir empresa organizacional con emisor;
- otorgar administración por jerarquía o Dirección genérica;
- almacenar anticipadamente secretos;
- permitir editar una configuración ya usada.

## 17. Decisiones pendientes que realmente bloquean

### Estado de decisiones Fase 1.3A

1. **RESUELTO:** Una `Empresa` puede asociarse con varios emisores mediante `ForeignKey(PROTECT)` opcional. Cada `EmisorFiscal` conserva un RFC único e independiente.
2. **PENDIENTE OPERATIVO:** Validar los datos fiscales reales de cada emisor y las claves SAT aplicables antes de utilizarlos. No bloquea la implementación técnica de Fase 1.3A.
3. **RESUELTO:** La administración exige simultáneamente el rol efectivo `DIRECCION_REPRESENTANTE_LEGAL` y el permiso fiscal granular correspondiente.
4. **RESUELTO:** Los borradores pueden editarse; una configuración activada es inmutable y las correcciones posteriores requieren una nueva versión.

### No bloquean Fase 1.3A, pero sí fases posteriores

- identidad estable de partidas entre versiones;
- política de pagos heredados sin detalle;
- retenciones/exenciones/tasas distintas;
- catálogo de usos CFDI, formas/métodos y público general;
- PAC, CSD, series/folios y custodia;
- jefaturas concretas con consulta global/reasignación;
- identidad de la contadora con permiso de cancelar;
- alcance de cancelaciones, CFDI E/P y sustituciones.

## 18. Conclusión

SiPREs tiene fundamentos suficientes para comenzar **únicamente** la Fase 1.3A. La independencia de `apps/finanzas`, el RBAC, la auditoría y los patrones transaccionales reducen el riesgo. No obstante, reutilizar directamente `ClienteFiscal`, el versionado de cotizaciones o el registro de pagos produciría incumplimientos de historia, duplicidad o efectos operativos.

La secuencia segura es: catálogo/configuración versionada de emisores sin secretos; receptor fiscal versionado; prefactura independiente; resolución explícita del linaje comercial; y solo después integración con cotizaciones, PAC y pagos. Ninguna decisión pendiente debe convertirse en una regla implícita.

---

### Trazabilidad de la auditoría

No se modificaron modelos, vistas, servicios, plantillas, permisos, migraciones, bases, Docker ni dependencias. El único archivo creado por esta auditoría es este informe Markdown autorizado. No se ejecutaron pruebas ni comandos de escritura sobre datos.
