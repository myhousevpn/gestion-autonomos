<img src="app/static/img/logo-192.png" alt="Logotipo de Gestión Autónomos" width="96" align="right">

# Gestión Autónomos

**Lleva tus facturas, tus gastos y tus impuestos de autónomo hablando con Claude.** Es una aplicación gratuita y de código abierto para autónomos y pequeñas empresas en España. Se instala en tu ordenador, se conecta sola a Claude Desktop y prepara los borradores de tus modelos de la Agencia Tributaria (AEAT).

[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE) ![macOS, Windows y Linux](https://img.shields.io/badge/macOS%20·%20Windows%20·%20Linux-compatible-success) ![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab)

> [!WARNING]
> **Úsala bajo tu responsabilidad.** Se ofrece «tal cual», sin garantía de ningún tipo. No es asesoramiento fiscal, contable, laboral ni jurídico, y no tiene relación con la AEAT. Puede contener errores: **revisa siempre los resultados antes de presentar nada**. Al instalarla o usarla aceptas el [descargo de responsabilidad](#descargo-de-responsabilidad).

| Inicio | Modelo 303 | Cuadro de mando |
|---|---|---|
| ![Pantalla de inicio](docs/img/inicio.png) | ![Borrador del modelo 303](docs/img/modelo303.png) | ![Gráficos de ingresos y gastos](docs/img/dashboards.png) |

*Datos ficticios.*

## Índice

- [Instalación](#instalación): [Mac](#mac) · [Windows](#windows) · [Linux](#linux) · [¿Qué pasa con Claude?](#qué-pasa-con-claude)
- [Primeros pasos](#primeros-pasos)
- [Qué puede hacer](#qué-puede-hacer)
- [Tus datos y tu privacidad](#tus-datos-y-tu-privacidad)
- [Actualizar, reparar y desinstalar](#actualizar-reparar-y-desinstalar)
- [Si algo falla](#si-algo-falla)
- [Qué no hace y qué debes revisar](#qué-no-hace-y-qué-debes-revisar)
- [Toda la documentación](#toda-la-documentación)
- [Para desarrolladores](#para-desarrolladores)
- [Descargo de responsabilidad](#descargo-de-responsabilidad)
- [Licencia](#licencia)

---

## Instalación

Copia **una línea**, pégala en la terminal y pulsa Intro. Tarda entre 3 y 6 minutos. No necesitas saber programar ni tener cuenta de GitHub.

📖 **¿Prefieres ir paso a paso, con todo explicado?** Sigue el [manual de instalación y primeros pasos](docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md).

**Antes de empezar**, ten a mano el móvil con una app de códigos (Google Authenticator, Microsoft Authenticator, Authy o 1Password): la usarás para proteger tu cuenta.

### Mac

1. Abre la **Terminal**: pulsa `⌘ + espacio`, escribe `Terminal` y pulsa Intro.
2. Copia esta línea, pégala con `⌘ + V` y pulsa Intro:

```bash
curl -fsSL https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/instalar.sh -o /tmp/instalar-ga.sh && bash /tmp/instalar-ga.sh
```

3. Si macOS pide instalar las *herramientas de línea de comandos*, pulsa **Instalar** y espera: la instalación sigue sola.

### Windows

1. Abre **PowerShell**: pulsa la tecla Windows, escribe `PowerShell` y pulsa Intro. No hace falta abrirlo como administrador.
2. Copia esta línea, pégala con `Ctrl + V` y pulsa Intro:

```powershell
irm https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/instalar.ps1 -OutFile "$env:TEMP\instalar-ga.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\instalar-ga.ps1"
```

3. Si Windows pregunta *«¿Quieres permitir que esta aplicación haga cambios?»*, pulsa **Sí**: está instalando git o Python.

> Pégala en **PowerShell**, no en el «Símbolo del sistema» (cmd): allí no funciona.

### Linux

La misma línea que en Mac. Necesitas `git` (`sudo apt install git`). Claude Desktop para Linux está en beta (Ubuntu y Debian); en otras distribuciones, usa [Claude Code](docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md#linux-y-claude-code).

### Qué hace el instalador

1. Comprueba si tienes git y Python y, si faltan, los instala.
2. Descarga la aplicación en la carpeta `gestion-autonomos` de tu usuario.
3. Instala sus componentes en esa misma carpeta, sin tocar otros programas.
4. Prepara tu base de datos y la web local, que solo se abre desde tu ordenador: `http://127.0.0.1:8710`.
5. Hace que arranque al iniciar sesión, para actualizarse y avisarte de los plazos.
6. **La conecta a Claude Desktop** y abre el navegador para que crees tu cuenta.

Puedes leer los instaladores antes de ejecutarlos: [`instalar.sh`](local/instalar.sh) (Mac y Linux) e [`instalar.ps1`](local/instalar.ps1) (Windows).

### ¿Qué pasa con Claude?

La conexión (un servidor «MCP») **se configura sola**. No tienes que editar ningún fichero:

| Tu caso | Qué ocurre | Qué haces tú |
|---|---|---|
| **Tienes Claude Desktop abierto** | El instalador te pregunta si lo reinicia. Al volver a abrirse, ya tiene la aplicación. | Pulsa Intro para aceptar. |
| **Lo tienes cerrado** | La aplicación queda conectada. | Ábrelo cuando quieras. |
| **Aún no lo tienes** | La conexión queda preparada. | Instálalo desde [claude.com/download](https://claude.com/download) e inicia sesión. Si no ves la aplicación, espera una hora o reinicia el ordenador (se conecta sola) y vuelve a abrir Claude. |
| **Usas Claude Code** | No se conecta sola. | Ejecuta [un comando](docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md#linux-y-claude-code). |

**Para comprobarlo**, escribe a Claude: *«¿Cómo está la instalación de Gestión Autónomos?»*. Si te responde con la versión y la dirección de la web, está conectada.

<details>
<summary><strong>Otra forma: instalarla desde Claude, sin terminal</strong></summary>

1. Descarga la extensión [`gestion-autonomos.mcpb`](https://github.com/myhousevpn/gestion-autonomos/raw/main/local/dist/gestion-autonomos.mcpb).
2. En Claude Desktop, abre **Configuración → Extensiones → Configuración avanzada → Instalar extensión…** y elige el fichero. En las versiones recientes, *Extensiones* está dentro de **Configuración → Aplicación de escritorio**.
3. Escribe a Claude: *«Instala Gestión Autónomos»*.

Usa **una sola** de las dos formas: con las dos, las herramientas salen repetidas en Claude.
</details>

---

## Primeros pasos

1. **Crea tu cuenta** en la página que se abre al terminar: nombre, e-mail y una contraseña de al menos 12 caracteres, con mayúsculas, minúsculas y números.
2. **Activa el doble factor**: escanea el código QR con la app de tu móvil y guarda los códigos de recuperación.
3. **Abre Claude Desktop** y escribe: **«Empieza con Gestión Autónomos»**. Te hará unas preguntas sobre tu actividad y te dirá qué modelos te tocan y cuándo.

A partir de ahí, pídele lo que necesites:

| Quieres… | Escribe a Claude |
|---|---|
| Saber qué te toca | *«¿Qué tengo pendiente con Hacienda?»* |
| Registrar gastos | *«Busca en Descargas las facturas de este trimestre y regístralas»* |
| Facturar | *«Hazle una factura a Acme de 1.200 € más IVA por el proyecto web»* |
| Controlar cobros | *«¿Qué facturas tengo sin cobrar?»* |
| Preparar un modelo | *«Prepárame el 303 del cuarto trimestre»* |
| Guardar una copia | *«Haz una copia de seguridad»* |

También puedes hacerlo todo desde la web, sin Claude: [manual de usuario](docs/MANUAL_USUARIO.md).

---

## Qué puede hacer

- **Facturas y presupuestos**: numeración correlativa, PDF con tu logo, rectificativas, control de cobros.
- **Gastos**: sube el PDF o la foto del tiquet y clasifica qué parte es deducible.
- **Modelos de la AEAT**: calcula 303, 130, 131, 111, 115, 390, 190, 180, 347, 349 y otros, y genera el fichero oficial de los más habituales para importarlo en la Sede.
- **Avisos de plazos**: una notificación en el ordenador antes de cada vencimiento y un calendario que puedes exportar.
- **Presentación acompañada**: Claude te guía en la Sede. **Tú te identificas y das el «sí» antes de enviar.**
- **Seguridad Social, nóminas y contabilidad**: cuota de autónomos, trabajadores, contratos, nóminas y Plan General Contable de pymes.
- **Alquileres**: inquilinos, contratos, histórico de rentas, gastos y amortización para la Renta.
- **Varias sociedades en una cuenta**: lo tuyo y tus sociedades o comunidades de bienes, cada una con sus facturas y modelos por separado.
- **Casos especiales**: Canarias (IGIC), Ceuta y Melilla (IPSI), País Vasco (TicketBAI), Navarra, ventas a la UE (OSS), bienes en el extranjero, pequeñas sociedades y comunidades de bienes (modelo 184).
- **Verifactu**: registros encadenados y código QR, si decides activarlo.

Detalle completo en [Funcionalidades](docs/FUNCIONALIDADES.md). Las normas en las que se basa están en [Fuentes oficiales](docs/FUENTES_OFICIALES.md).

---

## Tus datos y tu privacidad

- **Se guardan en tu ordenador**, en `gestion-autonomos/instance`. El autor del proyecto no los recibe ni puede verlos.
- **Lo que Claude consulta sale de tu ordenador.** Para responderte, las facturas, los ficheros y los datos que lee se envían a Anthropic como parte de la conversación y se rigen por sus condiciones y por la configuración de tu cuenta. Si no quieres enviar algo, trabaja con ello desde la web.
- **Claude tiene acceso amplio**: puede buscar y leer ficheros en tus carpetas, y crear o cambiar datos de la aplicación. Lee lo que te pide confirmar antes de aceptar.
- **La web solo se abre desde tu ordenador** y pide contraseña y doble factor. Protege también tu sesión de usuario: quien la use puede llegar a los ficheros.
- **Tus claves de la AEAT no pasan por la aplicación.** No escribas contraseñas en el chat.
- **Haz copias.** Guarda fuera del ordenador la carpeta `instance` y el fichero `.env`. **Sin el `.env` no se recuperan** los datos cifrados de los trabajadores (IBAN, afiliación…) y hay que volver a configurar el doble factor.

---

## Actualizar, reparar y desinstalar

**Actualizar.** Se actualiza sola desde este repositorio al iniciar sesión y cada 24 horas. Antes hace una copia de tus datos y, si algo falla, vuelve a la versión anterior. Si prefieres decidir tú cuándo, dile a Claude *«desactiva las actualizaciones automáticas»*.

**Reparar.** Vuelve a pegar la línea de instalación. Es seguro: no borra tus datos.

**Desinstalar.** Este comando quita el arranque automático y la conexión con Claude, pero conserva tus datos:

```bash
# Mac y Linux
~/gestion-autonomos/.venv/bin/python ~/gestion-autonomos/local/gestor.py desinstalar
```

```powershell
# Windows (PowerShell)
& "$HOME\gestion-autonomos\.venv\Scripts\python.exe" "$HOME\gestion-autonomos\local\gestor.py" desinstalar
```

Para borrarlo todo, elimina después las carpetas `gestion-autonomos` y `.gestion-autonomos` de tu usuario. **Ahí están tus facturas**: guarda antes una copia, porque la ley te obliga a conservarlas varios años.

---

## Si algo falla

| Qué pasa | Qué hacer |
|---|---|
| Claude no ve la aplicación | Cierra Claude Desktop **del todo** y ábrelo. En Mac, `⌘ + Q`. En Windows, clic derecho en su icono junto al reloj → *Salir*. Si sigue igual, vuelve a pegar la línea de instalación. |
| La instalación se cortó | Vuelve a pegar la línea: continúa donde haga falta. |
| La web no se abre | Dile a Claude *«Ábreme la aplicación»* o entra en `http://127.0.0.1:8710`. |
| «El puerto lo usa otra aplicación» | Está explicado en el [manual](docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md#problemas-frecuentes). |
| He perdido el móvil | Entra con un código de recuperación o dile a Claude *«restablece mi doble factor»*. |
| Otro error | Mira el registro en `.gestion-autonomos/logs/instalacion.log`, en la carpeta de tu usuario. |

¿No lo resuelves? Abre una [incidencia](https://github.com/myhousevpn/gestion-autonomos/issues) con tu sistema operativo y el mensaje de error. **Son públicas: no pongas NIF, facturas, claves ni datos reales.** Las respuestas son voluntarias y no hay un servicio de soporte.

---

## Qué no hace y qué debes revisar

- **No presenta nada por su cuenta.** Prepara borradores y ficheros; los presentas tú en la Sede.
- **Solo sabe lo que registras.** Si falta una factura o está mal clasificada, el resultado estará mal.
- **La normativa cambia.** Los formularios y los tipos se revisan casi cada año, y algunos parámetros pueden ir marcados como provisionales. Contrasta el borrador con el formulario oficial.
- **No todos los modelos generan fichero.** Para los de sociedades, 184, 420, 425, IPSI, 369, 720 y 721 da las cifras y las copias tú. Consulta [qué cubre cada modelo](docs/MODELOS.md).
- **Verifactu es opcional y no se puede desactivar durante el ejercicio.** Lee [la guía](docs/VERIFACTU.md) antes de activarlo.
- **Claude puede equivocarse** al leer un tiquet o interpretar una norma. Revisa lo que registra.

Si tu situación es compleja o tienes dudas, consulta a un asesor fiscal.

---

## Toda la documentación

| Documento | Para qué |
|---|---|
| [Manual de instalación y primeros pasos](docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md) | Instalarla y empezar, paso a paso |
| [Manual de usuario](docs/MANUAL_USUARIO.md) | Todas las pantallas de la web |
| [Funcionalidades](docs/FUNCIONALIDADES.md) | Todo lo que hace, en detalle |
| [Modelos](docs/MODELOS.md) · [Verifactu](docs/VERIFACTU.md) · [Fuentes oficiales](docs/FUENTES_OFICIALES.md) | Cálculos, casillas y normativa |
| [Instalación local: guía técnica](docs/INSTALACION_LOCAL.md) | Carpetas, arranque, opciones y mantenimiento |
| [Instalar en la nube](docs/DESPLIEGUE_PYTHONANYWHERE.md) | Para varias personas, en PythonAnywhere |
| [Seguridad](docs/SEGURIDAD.md) | Cómo se protegen las cuentas y los datos |
| [Servidor MCP](docs/MCP.md) | Herramientas y conexión con otros asistentes |

---

## Para desarrolladores

Python 3.10+, Flask 3, SQLAlchemy 2 y SQLite (admite MySQL). Bootstrap, Chart.js e Inter van incluidos, sin CDN.

```bash
git clone https://github.com/myhousevpn/gestion-autonomos.git
cd gestion-autonomos
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(64))"   # pega el resultado en SECRET_KEY
# En .env, para trabajar sin HTTPS:  FLASK_ENV=development

flask --app wsgi db upgrade                      # crea las tablas
flask --app wsgi run                             # http://127.0.0.1:5000
```

La primera vez, la web te lleva a `/setup` para crear el administrador. Para probar con datos ficticios: `flask --app wsgi seed-demo tu@email.es`.

```
gestion-autonomos/
├── app/            # la aplicación: facturas, modelos (fiscal/), Verifactu, contabilidad, nóminas (labor/), MCP…
├── local/          # instalación local: instaladores, gestor.py, MCP de Claude Desktop y extensión
├── deploy/         # instalador de PythonAnywhere
├── docs/           # manuales
├── migrations/     # esquema de la base de datos (Alembic)
├── tests/  uat/    # tests y pruebas de aceptación
└── wsgi.py         # punto de entrada
```

**Tests**: `python -m pytest -q` (más de 400). Comprueban, entre otras cosas, la huella de Verifactu contra los ejemplos oficiales de la AEAT, los ficheros de los modelos posición a posición, las nóminas, el aislamiento entre usuarios y la instalación local. Las **pruebas de aceptación** recorren la aplicación con un navegador: `bash uat/build_all.sh <resultados> <documentos>` (necesita `uat/requirements.txt`, Graphviz y Node).

**Seguridad**: contraseñas con Argon2id, doble factor obligatorio, datos sensibles cifrados, CSRF, límite de intentos y auditoría. Detalle en [Seguridad](docs/SEGURIDAD.md).

**Colaborar**: abre una incidencia antes de un cambio grande, añade tests e indica la norma oficial si tocas un cálculo. Si cambias la extensión o los instaladores, ejecuta `python local/construir_extension.py`; si cambias el de PythonAnywhere, `python deploy/generar_bloque_pegar.py`. Lo que llega a `main` se instala solo en los ordenadores de quienes usan la aplicación.

---

## Descargo de responsabilidad

**Léelo antes de instalar o usar la aplicación. Si no estás de acuerdo, no la uses.** «El autor» incluye al titular del repositorio y a cualquier persona que haya colaborado en él.

1. **Sin garantías.** El software y su documentación se ofrecen gratis, «tal cual» y «según disponibilidad», sin garantía expresa ni implícita de que sean exactos, estén completos o actualizados, funcionen sin errores o sirvan para un fin concreto.
2. **No es asesoramiento.** Nada de lo que muestran la aplicación, su documentación o un asistente de IA conectado a ella es asesoramiento fiscal, contable, laboral, financiero o jurídico. No crea ninguna relación profesional ni sustituye a un asesor cualificado.
3. **Tú respondes de lo que presentas.** Los modelos, ficheros, facturas, nóminas, asientos, plazos y avisos son borradores y ayudas. Eres el único responsable de comprobarlos, de presentar y pagar en plazo y de cumplir tus obligaciones, aunque un cálculo sea erróneo o un aviso falte o llegue tarde.
4. **Inteligencia artificial.** Claude y otros asistentes son servicios de terceros. Pueden equivocarse, inventar información o hacer algo distinto de lo que esperabas. Eres responsable de los permisos que les das, de los datos que compartes con ellos y de revisar y autorizar lo que hacen en tu nombre.
5. **Proyecto independiente.** No está afiliado a la AEAT, la Seguridad Social, las haciendas forales o autonómicas, Anthropic, GitHub ni PythonAnywhere, ni cuenta con su aprobación o respaldo. Los nombres y marcas pertenecen a sus titulares y se citan solo para identificarlos.
6. **Verifactu y TicketBAI.** El proyecto se publica como código fuente. No incluye una declaración responsable suscrita por el autor, ni certificados, ni alta en ningún registro de software. Quien lo activa, lo distribuye o lo ofrece a otras personas debe comprobar que cumple la normativa y asumir las obligaciones que le correspondan.
7. **Datos, seguridad y copias.** Eres responsable de proteger tu equipo, tus claves y tus certificados, de hacer copias de seguridad y de conservar la documentación durante los plazos legales. El autor no aloja tus datos ni tiene acceso a ellos, y no puede recuperarlos.
8. **Si la ofreces a terceros.** Quien la aloja o la usa para prestar un servicio es el único responsable de ese servicio, incluidos la protección de datos, los textos legales y la atención a sus usuarios.
9. **Actualizaciones y servicios externos.** Las actualizaciones automáticas pueden cambiar el funcionamiento o introducir errores. La aplicación depende de servicios ajenos que pueden cambiar o dejar de funcionar. El autor no está obligado a mantenerla, corregirla ni dar soporte.
10. **Limitación de responsabilidad.** En la máxima medida que permita la ley, el autor no responde de ningún daño o perjuicio, directo o indirecto, derivado del uso de la aplicación o de la imposibilidad de usarla. Esto incluye sanciones, recargos, intereses, cuotas pagadas de más o de menos, pérdida de datos, de beneficios o de negocio, y reclamaciones de terceros.

Nada de lo anterior excluye o limita una responsabilidad que, por ley, no se pueda excluir o limitar. Si alguna cláusula no fuera válida, las demás se mantienen.

---

## Licencia

[MIT](LICENSE): puedes usar, copiar, modificar y distribuir el código, también con fines comerciales, si conservas el aviso de copyright y la licencia. Las bibliotecas incluidas en `app/static/vendor` mantienen las suyas, que están en sus carpetas.
