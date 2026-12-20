# Instalación local (personal) con Claude Desktop

> ¿Eres el usuario y quieres los pasos sin tecnicismos? Lee el **[manual paso a paso](MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md)**. Esta es la guía técnica.

Gestión Autónomos se puede usar de dos formas:

| | **En tu ordenador (local)** | **En la nube (PythonAnywhere)** |
|---|---|---|
| Para quién | Una persona, en su propio ordenador | Varias personas o acceso desde cualquier sitio |
| Dónde están los datos | En tu ordenador | En el servidor |
| Claude | Claude Desktop con **acceso completo**: la app, tus carpetas, el navegador | Cualquier cliente MCP con un token (sin acceso a tu ordenador) |
| Actualizaciones | Solas, al encender el ordenador y cada día | `deploy/instalar_pythonanywhere.sh` |
| Avisos de plazos | Notificación del sistema y Claude te lo propone al abrirlo | Correo (opcional) |
| Instalación | [Extensión de Claude Desktop](#a-desde-claude-desktop-recomendado) o [un script](#b-desde-la-terminal) | [README → Despliegue en PythonAnywhere](../README.md#despliegue-en-pythonanywhere) |

Esta guía es la de la instalación local.

---

## A. Desde Claude Desktop (recomendado)

1. **Instala la extensión**: descarga [`local/dist/gestion-autonomos.mcpb`](../local/dist/gestion-autonomos.mcpb) y haz doble clic (o en Claude Desktop: *Configuración → Extensiones → Configuración avanzada → Instalar extensión…*).
2. **Pon el token de GitHub**: el repositorio es privado. En la pantalla de la extensión, en *Token de GitHub (solo lectura)*, pega un token *fine-grained* creado en GitHub → *Settings → Developer settings → Fine-grained tokens* con acceso **solo** al repositorio `gestion-autonomos` y el permiso **Contents: Read-only**. GitHub solo deja crear estos tokens al propietario del repositorio (o a miembros de su organización): si el repositorio no es tuyo, pídeselo a su propietario. El resto de opciones (carpeta, puerto, días de aviso) pueden quedarse como están.
3. **Díselo a Claude**: abre una conversación y escribe *«Instala Gestión Autónomos»* (o elige el prompt *Instalar Gestión Autónomos en este ordenador* en el botón **+**).

Claude comprueba el equipo, te cuenta qué va a instalar y, con tu «sí», lo instala en segundo plano mientras te va diciendo cómo va (3-6 minutos). Lo único que puede pedirte el sistema:

- **Windows**: si falta git o Python, Windows pregunta *«¿Quieres permitir que esta aplicación haga cambios?»* → **Sí**.
- **macOS**: si falta git, aparece la ventana de Apple para instalar las *herramientas de línea de comandos* → **Instalar**.
- **Linux**: si falta git, instálalo con tu gestor de paquetes (`sudo apt install git`).

Al terminar se abre el navegador en **http://127.0.0.1:8710/setup** con tu nombre y e-mail ya escritos (Claude te los pregunta antes de instalar): pones tu contraseña, pulsas **Crear mi cuenta**, inicias sesión y escaneas el QR del doble factor con el móvil. Si las herramientas de la app no aparecen enseguida en Claude, cierra y vuelve a abrir Claude Desktop.

## B. Desde la terminal

Descarga el instalador de GitHub (estando identificado en la web, porque el repositorio es privado) o clona el repositorio, y ejecútalo:

```bash
# macOS y Linux
bash instalar.sh                       # o, dentro de una copia del repositorio: bash local/instalar.sh
```
```powershell
# Windows (PowerShell, sin permisos de administrador)
powershell -ExecutionPolicy Bypass -File instalar.ps1
```

Te pide el token de GitHub (no se ve al escribirlo) y hace lo mismo que la extensión. Además añade el servidor MCP a la configuración de Claude Desktop (`claude_desktop_config.json`, con copia `.bak`): reinicia Claude Desktop al terminar.

**Linux**: Claude Desktop solo tiene versión oficial para macOS y Windows. En Linux la app, las actualizaciones y los avisos funcionan igual; para hablar con Claude conecta el MCP local a **Claude Code** (o a cualquier cliente MCP por stdio):

```bash
claude mcp add gestion-autonomos -- ~/gestion-autonomos/.venv/bin/python ~/gestion-autonomos/local/mcp_local.py
```

Variables opcionales (también para instalaciones sin preguntas): `GA_DIR` (carpeta, por defecto `~/gestion-autonomos`), `GA_GITHUB_TOKEN`, `GA_RAMA`, `GA_PUERTO` (8710), `GA_DIAS_AVISO` (2), `GA_NO_INTERACTIVO=1`, `GA_NO_ABRIR=1`, `GA_NOMBRE` y `GA_EMAIL` (para dejar el alta rellena).

---

## Primeros pasos con Claude: tu perfil fiscal

Escribe *«Empieza con Gestión Autónomos»* o elige el prompt **Empezar** (botón **+** → Gestión Autónomos). Claude:

1. Comprueba la instalación y, si no tienes cuenta, te abre el alta en la web local (la contraseña la escribes tú en la web, nunca en el chat).
2. Te hace una **entrevista** en bloques cortos: si eres autónomo, empresa (SL…), autónomo societario o no autónomo; a qué te dedicas y desde cuándo; comunidad autónoma; si facturas a empresas o particulares; retenciones; régimen de IRPF; IVA exento; trabajadores, profesionales, local alquilado; operaciones con la UE o fuera; clientes o proveedores de más de 3.005,06 €…
3. Te pregunta **qué modelos crees que tienes que presentar**, guarda tu perfil y los compara con los que te tocan de verdad (`comparar_modelos`): cuáles coinciden, cuáles te faltan y cuáles no te tocan, con el motivo de cada uno.
4. Te dice qué tienes que hacer ahora, configura los avisos y te ofrece registrar ya tus facturas y gastos desde tus carpetas.

## Lo que Claude puede hacer en local

Todo lo de la app (más de 150 herramientas: facturas, presupuestos, gastos, modelos, contabilidad, inmuebles, Seguridad Social, nóminas, Verifactu…) y, además, lo que solo tiene sentido en tu ordenador:

| Herramienta | Qué hace |
|---|---|
| `estado_instalacion` | Cuenta, versión, actualizaciones, web local, arranque automático y siguiente paso |
| `abrir_aplicacion` | Abre la web local en tu navegador (también el alta con tus datos ya escritos) |
| `avisos_pendientes` | Lo que vence en los próximos días, con la propuesta de hacerlo por ti |
| `configurar_avisos` | Días de antelación, hora, actualizaciones automáticas, abrir la web al encender, carpeta de documentos |
| `comparar_modelos` | Los modelos que crees que te tocan frente a los de tu perfil |
| `buscar_archivos` | Facturas (PDF e imágenes) en Descargas, Escritorio, Documentos o cualquier carpeta |
| `leer_archivo` | El texto de un PDF, la imagen de un ticket, o un csv/xlsx/xml |
| `ruta_archivo` | En **todas** las herramientas que adjuntan un fichero: se pasa la ruta en lugar del Base64 |
| `preparar_presentacion_aeat` | Guarda el fichero oficial del modelo en tu carpeta, la abre y, con tu permiso, abre la Sede |
| `abrir_en_el_ordenador` | Abre un fichero, una carpeta o un enlace https |
| `actualizar_aplicacion` | Busca e instala la última versión desde GitHub |
| `copia_de_seguridad`, `exportar_todos_mis_datos` | Copia de la base de datos y ZIP con todos tus datos y documentos |
| `restablecer_2fa` | Si pierdes el móvil (te pide confirmación) |
| `certificado_verifactu` | Estado del certificado de Verifactu (titular, NIF, caducidad, qué falta para producción); abre la página donde lo subes o lo quita de este ordenador |

Lo que descarga Claude (PDF de facturas, nóminas, ficheros de la AEAT, justificantes) se guarda en **Documentos/Gestión Autónomos** y te devuelve la ruta.

## Avisos: «el 303 vence en 2 días»

- Cada día, a partir de la hora elegida (las 9 por defecto, o al encender el ordenador si ya ha pasado), el ordenador mira qué modelos vencen en los próximos **2 días** (configurable) o han vencido sin presentar, y lo urgente de *Lo que te toca*. Si hay algo nuevo salta un **aviso del sistema**: *«Modelo 303 (4.º trimestre 2026): vence en 2 días. Pulsa para abrir la app, o dile a Claude: «Revisa mis avisos».»* **Al pulsarlo se abre la app** en el navegador (en Inicio, con lo que te toca):
  - **Windows**: notificación normal; al pulsarla se abre la app.
  - **macOS**: una ventanita con el botón **Abrir la app** (macOS no deja que la notificación de un programa sin firmar abra un enlace: al pulsarla se abriría el Editor de Scripts). Se cierra sola a los 30 minutos.
  - **Linux**: notificación con el botón **Abrir la app** (con `notify-send` de libnotify reciente; con uno antiguo, notificación normal).
- Al abrir cualquier conversación, Claude llama a `avisos_pendientes` y te lo propone: *«El 303 vence el lunes. ¿Quieres que busque en Descargas las facturas que falten, las suba y te prepare el modelo?»*. También tienes el prompt **Revisar mis avisos**.
- Para cambiarlo: dile a Claude *«avísame 5 días antes a las 8»* (`configurar_avisos`) o edita `~/.gestion-autonomos/config.json`.

## Presentar en la AEAT con el mínimo esfuerzo

Con el prompt **Presentar un modelo** o pidiéndoselo a Claude:

1. Claude repasa contigo que estén todas las facturas y gastos del periodo (puede buscarlas en tus carpetas y registrarlas).
2. `preparar_presentacion_aeat` calcula el modelo, guarda el **fichero oficial** (formato BOE) en *Documentos/Gestión Autónomos/AEAT/…*, te enseña el resultado y las casillas que hay que comprobar.
3. Eliges cómo hacerlo:
   - **Guiada**: Claude abre la Sede en tu navegador; tú entras con Cl@ve, certificado o DNIe y él te dice en cada pantalla dónde hacer clic («Importar», qué fichero elegir, «Validar declaración»…).
   - **Con el navegador de Claude** (Claude in Chrome): tú inicias sesión y Claude hace los clics en tu navegador.
4. En los dos casos: **tú te identificas** (Claude nunca escribe claves ni elige tu certificado), Claude **para** si algo no cuadra, te enseña el resumen y espera tu **«sí»** antes de *Firmar y enviar* (queda registrado con `autorizar_envio_aeat`), y no elige la forma de pago por ti.
5. Descargas el justificante y Claude lo guarda en la app (`marcar_modelo_presentado` con `ruta_archivo`).

## Verifactu: el certificado electrónico

Para que los registros de Verifactu lleguen a la AEAT, la app necesita tu certificado electrónico (`.pfx` o `.p12`):

1. Dile a Claude *«configura mi certificado de Verifactu»* (`certificado_verifactu`) o ve a *Ajustes → Verifactu → Certificado* en la web local.
2. En esa página eliges el fichero y escribes su contraseña. **La contraseña solo se escribe ahí**, nunca en el chat; Claude no la ve. La app comprueba la contraseña, que tenga la clave privada y que no haya caducado, y te avisa si el NIF no es el de tu perfil.
3. Se guarda en `instance/verifactu/` (carpeta 700, ficheros 600), fuera de las copias de seguridad y de la exportación de datos. Claude no puede leer esos ficheros con `leer_archivo`.

Con el certificado puesto, cada factura emitida o anulada se envía sola a la AEAT; si no hay conexión, la web local lo reintenta cada minuto mientras está en marcha, respetando la espera entre envíos que marca la AEAT. `estado_verifactu` dice qué registros están aceptados, rechazados o pendientes y el último error de envío; un registro rechazado o aceptado con errores se corrige con `subsanar_verifactu` (si el error es de la factura, con una rectificativa). Los avisos diarios te recuerdan 30 días antes que el certificado caduca.

> El entorno de **producción** de Verifactu exige, además, los datos del productor del sistema (`VERIFACTU_PRODUCER_NAME`, `VERIFACTU_PRODUCER_NIF`, `VERIFACTU_PRODUCER_ADDRESS` en `.env`). Sin ellos solo se puede usar el entorno de pruebas.

---

## Qué se instala y dónde

| Qué | Dónde |
|---|---|
| La aplicación (código) | `~/gestion-autonomos` (o la carpeta elegida) |
| Tus datos: base de datos, documentos, copias | `~/gestion-autonomos/instance/` |
| Configuración de la app (clave secreta) | `~/gestion-autonomos/.env` |
| Certificado de Verifactu (si lo subes; permisos 600) | `~/gestion-autonomos/instance/verifactu/` |
| Configuración local: puerto, avisos, actualizaciones | `~/.gestion-autonomos/config.json` |
| Token de GitHub (permisos 600) | `~/.gestion-autonomos/credenciales.json` |
| Registros | `~/.gestion-autonomos/logs/` (`instalacion.log`, `gestor.log`, `servidor.log`, `salida.log`) |
| Ficheros que descarga Claude | `Documentos/Gestión Autónomos/` |

**Arranque automático** (al iniciar sesión): un único proceso, `local/gestor.py arrancar`, que busca actualizaciones, arranca la web local (waitress, solo en `127.0.0.1`), la vuelve a levantar si se cae, lanza los avisos una vez al día y vuelve a buscar actualizaciones cada 24 horas.

- **Windows**: `Gestion Autonomos.vbs` en la carpeta *Inicio* (sin ventana, sin permisos de administrador).
- **macOS**: LaunchAgent `~/Library/LaunchAgents/es.gestionautonomos.local.plist`.
- **Linux**: servicio de usuario `~/.config/systemd/user/gestion-autonomos.service` más `~/.config/autostart/gestion-autonomos-abrir.desktop`, que abre la web (el servicio arranca sin pantalla); o solo `~/.config/autostart/gestion-autonomos.desktop` si no hay systemd de usuario.

**La web se abre sola en el navegador al encender el ordenador** (en cuanto responde, tras la posible actualización; la portada lleva al inicio de sesión). Solo una vez por inicio de sesión: no al reiniciarse tras una actualización, ni justo después de instalar (el instalador ya la ha abierto), ni si el gestor se cae y el sistema lo relanza. Para que no se abra: dile a Claude *«no abras la app al encender el ordenador»* (`configurar_avisos`, `abrir_al_iniciar=false`) o pon `"abrir_al_iniciar": false` en `~/.gestion-autonomos/config.json`. Tras cada actualización (una vez por versión) el gestor rehace los ficheros de arranque de esta instalación que estén puestos, así que una instalación antigua lo tiene desde el siguiente inicio de sesión; no vuelve a poner los que hayas quitado ni activa los que hayas desactivado en tu escritorio.

**Actualizaciones**: compara la versión instalada con la de GitHub; si hay una nueva hace una copia de la base de datos, descarga el código, instala las dependencias nuevas, aplica las migraciones y reinicia la web. Si algo falla, **vuelve a la versión anterior** y la web sigue funcionando. No toca `instance/` ni `.env`. **Nunca pisa trabajo local**: solo avanza si la carpeta está en la rama configurada (`main`), sin cambios a mano y sin commits que no estén en GitHub; si no, no actualiza y lo dice (`gestor.py estado`, o Claude). Repetir el instalador sigue las mismas reglas.

## Seguridad

- La web solo escucha en `127.0.0.1` y solo atiende a las direcciones `127.0.0.1` y `localhost`: no es accesible desde otros equipos de tu red ni desde una página de Internet que intente usarla con otro nombre (*DNS rebinding*).
- El **doble factor (2FA) sigue siendo obligatorio** para entrar en la web. Claude Desktop no lo necesita porque corre en tu propio ordenador, como tu usuario (igual que cualquier programa tuyo que puede leer tus ficheros).
- El token de GitHub es de **solo lectura** y solo para este repositorio; se guarda con permisos 600. Si lo cambias en los ajustes de la extensión, se guarda para las actualizaciones automáticas la próxima vez que se abra Claude Desktop; sin la extensión, vuelve a ejecutar el instalador con `GA_GITHUB_TOKEN`. Las órdenes de git lo reciben por variables de entorno, no en la línea de órdenes.
- En local no hay un tercero que trate tus datos: no se piden las condiciones de uso del servicio en la nube ni los datos del titular.
- Claude pide tu «sí» antes de emitir, anular o borrar, y antes de enviar nada a la AEAT. Tus claves de la AEAT no pasan nunca por Claude ni por la app; la contraseña del certificado de Verifactu la escribes solo en la web local y no se guarda (se guarda el certificado ya abierto, con permisos 600).
- Las herramientas que abren algo en tu ordenador solo abren carpetas, documentos (PDF, imágenes, hojas de cálculo…) y enlaces `https://` o de la web local; nunca programas ni accesos directos.

## Mantenimiento

```bash
python local/gestor.py estado          # versión, actualizaciones, web, arranque automático (JSON)
python local/gestor.py actualizar      # --comprobar para solo mirar
python local/gestor.py avisos          # --notificar para lanzar la notificación
python local/gestor.py abrir /modelos  # abre la web (la arranca si hace falta)
python local/gestor.py parar
python local/gestor.py desinstalar     # quita el arranque automático y la entrada de Claude Desktop; NO borra tus datos
```
(con el Python del entorno: `.venv/bin/python` en macOS/Linux, `.venv\Scripts\python.exe` en Windows).

## Problemas frecuentes

| Problema | Solución |
|---|---|
| «No se pudo descargar el repositorio» | Falta el token de GitHub o no tiene acceso al repositorio (Contents: Read-only). |
| Las herramientas de la app no salen en Claude tras instalar | Cierra y abre Claude Desktop. |
| «El puerto lo usa otra aplicación» | Cambia `puerto` en `~/.gestion-autonomos/config.json` (y en la extensión) y reinicia el ordenador o ejecuta `gestor.py parar` y `gestor.py abrir`. |
| No salen los avisos | Windows: activa las notificaciones de *Windows PowerShell* (Configuración → Sistema → Notificaciones). Linux: instala `libnotify` (`notify-send`). macOS: el aviso es una ventanita, no necesita permisos. Claude te los dice igualmente al abrirlo. |
| «No actualizo para no perder…» | La carpeta de la app está en otra rama, tiene cambios a mano o commits propios. Vuelve a `main` sin cambios (`git status`) o, si es una copia de desarrollo, actualízala tú con git. |
| Una actualización ha fallado | Sigues en la versión anterior. Mira `~/.gestion-autonomos/logs/gestor.log` y pídele a Claude `actualizar_aplicacion` cuando esté resuelto. |
