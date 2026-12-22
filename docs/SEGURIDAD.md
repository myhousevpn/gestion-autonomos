# Seguridad

Cómo protege la aplicación las cuentas y los datos. Ninguna medida es infalible: lee también el [descargo de responsabilidad](../README.md#descargo-de-responsabilidad) y [qué datos salen de tu ordenador](../README.md#tus-datos-y-tu-privacidad).

- Contraseñas con **Argon2id** (rehash automático si cambian los parámetros); política: ≥ 12 caracteres, mayúsculas, minúsculas y números.
- **2FA obligatorio**: la sesión solo se crea después del TOTP; los códigos no se pueden reutilizar; secreto cifrado en reposo.
- Sesiones `Secure`, `HttpOnly`, `SameSite=Lax`, caducidad 8 h, regeneración en el login, `session_protection="strong"`.
- **CSRF** en todos los formularios (Flask-WTF); el endpoint MCP usa tokens Bearer (hash SHA-256 en BD).
- **Rate limiting** (10/min en login y 2FA, 120/min en MCP) + **bloqueo** de cuenta 15 min tras 8 fallos.
- **Subidas**: tipo real por *magic bytes* (PDF, PNG, JPG, WEBP), nombre aleatorio, fuera de `/static`, servidas solo al propietario.
- Cabeceras: CSP sin orígenes externos, HSTS, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Cache-Control: no-store`.
- **Auditoría** de accesos y acciones sensibles (*Usuarios → Auditoría*): el administrador ve el detalle de los eventos de seguridad y solo el tipo y la fecha de las operaciones de negocio de otros usuarios. Las IP se borran al año y los eventos a los cinco años.
- **Sesiones revocables**: cerrar sesión, cambiar la contraseña o un restablecimiento del administrador invalidan todas las sesiones abiertas de ese usuario.
- **Administración con 2FA**: crear, desactivar, restablecer o eliminar cuentas exige que el administrador confirme su código 2FA (válido 10 minutos).
- **Datos sensibles cifrados en reposo** (afiliación, IBAN, discapacidad, NIF del cónyuge, hijos y ascendientes, y notas de los trabajadores) con `DATA_ENCRYPTION_KEY` o, si no se define, una clave derivada de `SECRET_KEY`.
- **Tokens del asistente de IA**: de solo lectura y con caducidad por defecto (90 días), revocables, con sus consultas anotadas en el registro de actividad (por titular, si llevas sociedades); se revocan al restablecer la contraseña.
- **Facturas inalterables**: numeración sin repeticiones, PDF archivado al emitir y registros Verifactu/TicketBAI que no se pueden modificar ni borrar.
- `SECRET_KEY` propia y de al menos 32 caracteres (la app no arranca con la del ejemplo); `flask --app wsgi check-production` repasa el resto.
- **Instalación local** (`LOCAL_MODE`): la web solo escucha en `127.0.0.1` y va por http, así que la cookie no lleva `Secure` ni se envía HSTS; el 2FA sigue siendo obligatorio en la web. El MCP local no usa tokens: corre como tu usuario en tu ordenador. La app se descarga y se actualiza desde el repositorio público, sin token.
