# Instalar en la nube (PythonAnywhere)

> Solo si quieres dar acceso a varias personas o entrar desde cualquier sitio. Para usarla tú en tu ordenador, sigue el [manual de instalación](MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md).
>
> Al alojarla para otras personas pasas a ser el **titular del servicio y el responsable de sus datos**. Lee el [descargo de responsabilidad](../README.md#descargo-de-responsabilidad) y la lista [Antes de abrir al público](#antes-de-abrir-al-público).

Funciona en cuentas gratuitas y de pago. Diseño pensado para sus limitaciones: **sin procesos en segundo plano** (las tareas periódicas son *Scheduled tasks*), **sin WebSockets/SSE** (el MCP es HTTP sin estado) y con cierre de conexiones MySQL inactivas (`pool_recycle=280`).

## Instalación automática (recomendada)

Un solo bloque que se pega en la consola hace todo lo de los pasos 1 a 6:

1. En PythonAnywhere abre **Consoles → Bash**.
2. Copia **entero** el contenido de [`deploy/PEGAR_EN_PYTHONANYWHERE.txt`](../deploy/PEGAR_EN_PYTHONANYWHERE.txt), pégalo y pulsa Intro.
3. Responde a las preguntas: token de la API de PythonAnywhere (**Account → API token**), e-mail, nombre y contraseña del administrador, y opcionalmente el responsable del tratamiento (RGPD).

El instalador ([`deploy/instalar_pythonanywhere.sh`](../deploy/instalar_pythonanywhere.sh), comentado línea a línea) descarga la app, crea el entorno virtual, genera el `.env` con una clave aleatoria, crea la base de datos y el administrador, crea y configura la web app con la API de PythonAnywhere (virtualenv, WSGI, `/static/`, HTTPS obligatorio), programa la copia de seguridad diaria si la cuenta tiene tareas y comprueba que la web responde. Para **actualizar** la app más adelante:

```bash
bash ~/gestion-autonomos/deploy/instalar_pythonanywhere.sh
```

Vuelve a ejecutarse sin riesgo: no toca el `.env` (la clave secreta no cambia) ni los datos, hace una copia de la base de datos antes de migrarla y no duplica la web app, la tarea ni el administrador. Tras cambiar el instalador, regenera el bloque con `python deploy/generar_bloque_pegar.py` (un test comprueba que están sincronizados).

**Cuenta gratuita**: 512 MB de disco (la app ocupa unos 110 MB con su entorno), la web caduca al mes si no pulsas **Run until 1 month from today** en la pestaña Web, y las cuentas gratuitas creadas desde enero de 2026 no tienen tareas programadas: haz la copia con `flask --app wsgi db-backup` y descárgala desde **Files**.

Si prefieres hacerlo a mano, estos son los pasos equivalentes:

## 1. Clonar el repositorio
En PythonAnywhere abre una **Bash console**:
```bash
git clone https://github.com/myhousevpn/gestion-autonomos.git
cd gestion-autonomos
```

## 2. Entorno virtual y dependencias
```bash
mkvirtualenv --python=python3.12 gestion
pip install -r requirements.txt
```

## 3. Variables de entorno
```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(64))"
nano .env
```
Rellena como mínimo:
```ini
SECRET_KEY=<la clave generada>
FLASK_ENV=production
DATABASE_URL=sqlite:////home/TU_USUARIO/gestion-autonomos/instance/app.db
PUBLIC_BASE_URL=https://TU_USUARIO.pythonanywhere.com
# Titular del servicio: obligatorio para el aviso legal (art. 10 LSSI) y la política de privacidad (art. 13 RGPD)
OPERATOR_NAME=Tu nombre y apellidos o razón social
OPERATOR_NIF=Tu NIF
OPERATOR_ADDRESS=Calle, código postal y municipio
OPERATOR_EMAIL=correo de contacto
HOSTING_PROVIDER=PythonAnywhere (PythonAnywhere LLP, Reino Unido; grupo Anaconda, Inc., EE. UU.)
HOSTING_LOCATION=Unión Europea (Fráncfort, Alemania)
ALLOW_WEB_SETUP=0
```
`SECRET_KEY` tiene que ser propia y de al menos 32 caracteres: con la del ejemplo la app no arranca. `ALLOW_WEB_SETUP=0` evita que alguien se adelante a crear el administrador desde la web (lo creas tú en el paso 4). El resto de variables (delegado de protección de datos, datos registrales, plazos del registro de actividad, zona horaria…) están explicadas en `.env.example`.
Para **TicketBAI** (solo si hay usuarios en el País Vasco): `TICKETBAI_CERT_PEM` y `TICKETBAI_KEY_PEM` con la ruta del certificado de firma en PEM (si faltan se usan los de Verifactu). Si una Diputación cambia el hash de su política de firma, se puede sobrescribir con `TICKETBAI_POLICY_HASH_ARABA`, `..._BIZKAIA` o `..._GIPUZKOA`.
El productor del sistema de facturación que figura en la declaración responsable de Verifactu es el titular (`OPERATOR_*`), salvo que indiques otro con `VERIFACTU_PRODUCER_NAME`, `VERIFACTU_PRODUCER_NIF` y `VERIFACTU_PRODUCER_ADDRESS`. Fecha y lugar de la declaración: `VERIFACTU_DECLARATION_DATE` y `VERIFACTU_DECLARATION_PLACE`.
Con MySQL (pestaña *Databases*): `DATABASE_URL=mysql+mysqldb://TU_USUARIO:PASS@TU_USUARIO.mysql.pythonanywhere-services.com/TU_USUARIO$gestion` y descomenta `mysqlclient` en `requirements.txt`.

## 4. Base de datos y administrador
```bash
flask --app wsgi db upgrade
flask --app wsgi create-admin
flask --app wsgi check-production     # repasa configuración, base de datos y datos legales
```

## 5. Web app
Pestaña **Web → Add a new web app → Manual configuration** (misma versión de Python).
- **Virtualenv**: `/home/TU_USUARIO/.virtualenvs/gestion`
- **WSGI configuration file** (enlace en la pestaña Web): borra el contenido y deja:
  ```python
  import sys
  path = "/home/TU_USUARIO/gestion-autonomos"
  if path not in sys.path:
      sys.path.insert(0, path)
  from wsgi import application  # noqa
  ```
- **Static files**: URL `/static/` → Directory `/home/TU_USUARIO/gestion-autonomos/app/static`
- **Security**: activa **Force HTTPS**.
- Pulsa **Reload**.

## 6. Tareas programadas (opcional)
Pestaña **Tasks**:
| Tarea | Comando | Frecuencia |
|---|---|---|
| Recordatorios por e-mail | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi send-reminders` | Diaria |
| Remisión Verifactu | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi verifactu-send` | Cada hora (planes de pago) |
| Copia de la base de datos y de los documentos | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi db-backup --keep 14 --uploads` | Diaria |
| Plazo de conservación del registro de actividad | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi purge-audit` | Diaria (también se aplica sola al iniciar sesión) |
| Mantenimiento de SQLite | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi db-maintenance` | Semanal |

> En cuentas gratuitas, PythonAnywhere solo permite conexiones salientes a una lista blanca de dominios: el envío de correos SMTP y la remisión a la AEAT requieren normalmente un plan de pago. El resto de la app funciona igual.

## 7. Copias de seguridad
Con SQLite usa `flask --app wsgi db-backup`: hace una copia en caliente con la API de copia de SQLite (segura aunque haya usuarios conectados y con el modo WAL) en `instance/backups/` y conserva las 14 últimas (`--keep`). **No copies `app.db` a mano con la app en marcha**: en modo WAL los últimos cambios pueden estar todavía en `app.db-wal`. Con MySQL, usa `mysqldump`. Guarda también la carpeta `instance/uploads/`. Las facturas y los registros Verifactu deben conservarse **al menos 4 años**.

## 8. SQLite con varios usuarios a la vez
La app configura SQLite para trabajar con varios usuarios simultáneos:

| Ajuste | Qué hace |
|---|---|
| **WAL** (`journal_mode=WAL`) | Las lecturas no esperan a las escrituras ni al revés. Se activa solo si la base está en un **disco local**: al arrancar la app mira `/proc/mounts` y, si el directorio está en un sistema de ficheros de red (NFS, SMB, FUSE…), usa el diario clásico, porque WAL no es seguro ahí. |
| `busy_timeout` de 30 s | Si otra petición está guardando, se espera en vez de fallar. |
| `BEGIN IMMEDIATE` en POST/PUT/PATCH/DELETE | Cada petición que escribe reserva su turno al empezar: una transacción no puede quedarse a medias sin poder escribir. Las lecturas (GET) siguen siendo concurrentes. |
| `synchronous=NORMAL` (WAL) / `FULL` (clásico) | Durabilidad recomendada por SQLite para cada modo. |
| Aviso de «mucha actividad» | Si aun así la base sigue ocupada tras 30 s, la página GET se reintenta sola una vez y, en un formulario, se muestra un aviso (503) sin guardar nada a medias. |

Variables opcionales: `SQLITE_JOURNAL_MODE` (`auto` por defecto, `wal`, `delete` o `truncate`) y `SQLITE_BUSY_TIMEOUT_MS` (30000). `flask --app wsgi db-maintenance` muestra el modo activo y el motivo, comprueba la integridad, vuelca el WAL al fichero principal y optimiza. Al arrancar, el registro de la app indica el modo elegido.

SQLite admite una escritura cada vez: va sobrado para un autónomo, su gestor y algunos usuarios más. Para decenas de usuarios escribiendo a la vez, cambia `DATABASE_URL` a MySQL o PostgreSQL.

## Actualizar

Vuelve a ejecutar el instalador (`bash ~/gestion-autonomos/deploy/instalar_pythonanywhere.sh`) o, a mano:

```bash
cd ~/gestion-autonomos
git pull
workon gestion && pip install -r requirements.txt
flask --app wsgi db upgrade
```
y pulsa **Reload** en la pestaña Web.

## Antes de abrir al público

`flask --app wsgi check-production` comprueba lo que depende de la configuración (clave secreta, HTTPS, base de datos al día, datos del titular, copias, permisos del `.env`). Lo que sigue no se resuelve con código: es responsabilidad de quien aloja la aplicación.

**Datos legales**
- [ ] `OPERATOR_NAME`, `OPERATOR_NIF`, `OPERATOR_ADDRESS` y `OPERATOR_EMAIL` rellenos: aparecen en `/aviso-legal`, `/privacidad` y `/condiciones`. Si prestas el servicio como profesional colegiado, añade `OPERATOR_PROFESSIONAL`; indica el precio o la gratuidad con `OPERATOR_PRICING`.
- [ ] Lee los tres textos tal como quedan publicados y adáptalos a tu caso con tu asesor: son un punto de partida correcto, no un dictamen.
- [ ] `HOSTING_PROVIDER` y `HOSTING_LOCATION` reflejan dónde están los datos. En PythonAnywhere usa la región europea (`eu.pythonanywhere.com`) y firma su contrato de encargo del tratamiento (DPA).

**Protección de datos (RGPD)**
- [ ] Registro de actividades de tratamiento, como responsable de las cuentas y como encargado de los datos de los usuarios (art. 30).
- [ ] Valora si necesitas evaluación de impacto o delegado de protección de datos: se tratan datos de salud de trabajadores (bajas, discapacidad).
- [ ] Procedimiento de brechas de seguridad: 72 horas para notificar a la AEPD y aviso a los usuarios afectados.
- [ ] Cómo atiendes las solicitudes de baja y de derechos, con respuesta en un mes. Las bajas que los usuarios piden desde *Ajustes → Seguridad* aparecen en *Usuarios* y en `check-production`. Una cuenta con documentación sujeta a conservación legal se desactiva (datos bloqueados) y se elimina cuando vencen los plazos; el botón «Eliminar» de *Usuarios* ya lo comprueba.
- [ ] Si activas los recordatorios por correo, el proveedor de correo es otro encargado: firma su contrato.

**Copias y operación**
- [ ] Tarea diaria `db-backup --uploads` (base de datos y documentos subidos) y una copia periódica **fuera del servidor**, cifrada, de `instance/backups/` y del `.env`. Sin su `SECRET_KEY` (y `DATA_ENCRYPTION_KEY`, si la usas) no se recuperan los 2FA ni los datos cifrados de los trabajadores.
- [ ] Prueba a restaurar una copia antes de tener datos reales.
- [ ] Tras cada actualización: `flask --app wsgi db upgrade` y `flask --app wsgi check-production`.

**Verifactu y TicketBAI**
- [ ] Declaración responsable revisada, fechada y suscrita por el productor (`VERIFACTU_DECLARATION_DATE`, `VERIFACTU_DECLARATION_PLACE`), visible en *Ajustes → Verifactu*.
- [ ] Pruebas completas en la preproducción de la AEAT antes de permitir el entorno de producción. Autoriza en *Usuarios* (icono de la insignia) solo a quien te haya otorgado su apoderamiento o para quien actúes como colaborador social: sin esa autorización nadie puede pasar a producción ni remitir con el certificado de la instalación.
- [ ] La fecha de obligatoriedad (6 de octubre de 2028) viene del Real Decreto-ley 43/2026, pendiente de convalidación: si no se convalidara, vuelven las fechas anteriores (1 de enero y 1 de julio de 2027). Confírmalo.
- [ ] TicketBAI exige registrar el software en cada Diputación Foral y su licencia: sin ella, no lo ofrezcas a usuarios del País Vasco.

**Normativa que cambia**
- [ ] Los parámetros de 2027 que aún no están publicados (orden de cotización, tabla de autónomos) se aplican con los últimos valores y un aviso de «provisional». Cuando se publiquen, actualiza `app/labor/params.py` y `app/social/rules.py`.
