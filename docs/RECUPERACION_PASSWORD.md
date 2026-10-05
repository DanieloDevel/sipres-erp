# Recuperación de contraseña de trabajadores

Desde el login, “Olvidé mi contraseña” solicita el correo vigente de Trabajador.
No depende de que User.email esté sincronizado. Solo admite un trabajador vigente
vinculado a un usuario activo por correo; los correos compartidos entre cuentas
vigentes deben aclararse con RH. Los ingresos históricos inactivos no bloquean la
recuperación del usuario nuevo cuando conservan el mismo correo.
Excluye usuarios, perfiles y trabajadores inactivos, bajas y finiquitados.
La respuesta no revela si el correo existe. No se envían contraseñas.

Los enlaces expiran en 30 minutos y se invalidan al cambiar la contraseña,
el correo del trabajador o su estado. Tras restablecer, se elimina la obligación
de cambiar la contraseña temporal y se solicita iniciar sesión nuevamente.
Hay límite de un intento por correo por minuto y diez por IP cada 15 minutos.
En producción debe configurarse caché compartida y límite en el proxy; la caché
local por proceso no coordina estos límites entre varios procesos.

## Gmail: configuración pendiente del remitente

Configurar localmente en `.env` (no versionar ni compartir credenciales):

```dotenv
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_USE_SSL=False
EMAIL_HOST_USER=cuenta-remitente@gmail.com
EMAIL_HOST_PASSWORD=CONTRASENA_DE_APLICACION
DEFAULT_FROM_EMAIL=SiPREs <cuenta-remitente@gmail.com>
```

Usar una contraseña de aplicación, no la contraseña personal. Google exige
verificación en dos pasos y la disponibilidad depende de las políticas de la cuenta:
https://support.google.com/mail/answer/185833

Sin SMTP configurado, el backend de consola imprime el correo en la terminal del
servidor y NO lo entrega. Esos enlaces son secretos: no compartir los logs.
Reiniciar el servidor tras configurar variables. Probar luego con una cuenta propia
autorizada; todavía no se ha comprobado entrega real a Gmail.

Los enlaces usan el host validado de la petición: abrir SiPREs mediante una dirección
alcanzable desde el dispositivo del trabajador. `127.0.0.1` solo funciona en la misma
computadora. En producción usar HTTPS, ALLOWED_HOSTS restringidos y configuración
correcta del proxy. No confiar cabeceras reenviadas desde clientes externos.

No habilitar el backend de consola en producción. Revisar errores de envío en el
servidor sin mostrar al solicitante información sobre la existencia de cuentas.
