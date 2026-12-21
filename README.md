<img src="app/static/img/logo-192.png" alt="Logotipo de Gestión Autónomos" width="96" align="right">

# Gestión Autónomos (Flask)

Aplicación web para la **gestión fiscal completa de autónomos y pequeñas sociedades (microempresas) en España**: facturación, gastos, modelos de la AEAT, calendario de plazos, dashboards, Verifactu y servidor MCP para conectar asistentes de IA. Segura (2FA obligatorio), multiusuario y 100 % responsive. Se instala de dos formas: **en tu ordenador con Claude Desktop** (instalación personal: Claude la instala desde la conversación, se actualiza sola y te avisa de los plazos) o **en la nube** (PythonAnywhere).

> ⚠️ La app **facilita** el día a día fiscal y prepara **borradores**: los modelos se presentan en la Sede electrónica de la AEAT, por el usuario o por su asistente de IA en su navegador y con su OK (la app da la guía, el fichero y guarda el justificante).

| Inicio | Modelo 303 | Dashboards |
|---|---|---|
| ![Inicio](docs/img/inicio.png) | ![Modelo 303](docs/img/modelo303.png) | ![Dashboards](docs/img/dashboards.png) |

---

## Índice

1. [Funcionalidades](#funcionalidades)
2. [Tecnología y estructura](#tecnología-y-estructura)
3. [Instalación local (con Claude Desktop)](#instalación-local) · [manual paso a paso](docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md) · [guía técnica](docs/INSTALACION_LOCAL.md)
4. [Despliegue en PythonAnywhere](#despliegue-en-pythonanywhere)
5. [Configuración del 2FA (usuarios)](#configuración-del-2fa-usuarios)
6. [Verifactu](#verifactu)
7. [Servidor MCP (Claude, ChatGPT…)](#servidor-mcp-claude-chatgpt)
8. [Modelos AEAT: alcance y limitaciones](#modelos-aeat-alcance-y-limitaciones)
   · [Manual de usuario](docs/MANUAL_USUARIO.md)
9. [Seguridad](#seguridad)
10. [Tests](#tests)
11. [Pruebas de aceptación (UAT)](#pruebas-de-aceptación-uat)
12. [Actualizar la aplicación](#actualizar-la-aplicación)
13. [Antes de abrir al público](#antes-de-abrir-al-público)

---

## Funcionalidades

**Seguridad y usuarios**
- Login con **contraseña (Argon2id) + 2FA TOTP obligatorio** (Google Authenticator, Authy, Microsoft Authenticator, 1Password…). Sin 2FA no se accede a nada.
- 10 **códigos de recuperación** de un solo uso.
- Usuarios ilimitados con **roles** `admin` / `usuario`; cada usuario ve solo sus datos.
- CSRF en todos los formularios, **rate limiting** en login/2FA/MCP, bloqueo temporal tras intentos fallidos, protección anti-reutilización de códigos TOTP, cabeceras de seguridad (CSP, HSTS…), registro de auditoría.

**Facturación**
- Facturas emitidas con **series** y **numeración correlativa** (por año), control de cronología, IVA por línea (21/10/4/5/2/0 %), recargo de equivalencia, **retención IRPF**, operaciones interiores, intracomunitarias, exportaciones, ISP y exentas.
- Una factura emitida es **inalterable**: se anula o se emite una **rectificativa** (R1-R5) con un clic.
- **PDF** profesional con tu logo y colores (se archiva automáticamente una copia).
- **Facturas recibidas (gastos)** con categoría, % deducible, bienes de inversión y subida del PDF o foto (desde el móvil abre la cámara).
- **Cobrada / no cobrada** explícita: botón Sí/No en cada fila del listado, aviso con lo pendiente de cobro y lo vencido, y filtro «No cobradas / Vencidas / Cobradas».
- **Presupuestos**: numeración propia (P2026-0001), validez, condiciones, PDF para el cliente, estados enviado / aceptado / rechazado / caducado / facturado y tasa de aceptación. Al aceptarlo se genera la factura con las mismas líneas (en borrador o emitida al momento) y esa factura es la que va al 303, al 130 y a los libros; el presupuesto no tiene efectos fiscales.
- **Biblioteca de documentos** y **visor global**: cualquier factura física se abre en un visor modal desde el listado, el detalle, los dashboards o los modelos.

**Verifactu** — estructura completa ya implementada y **activable con un solo botón** en Ajustes:
huella SHA-256 encadenada (validada con los vectores oficiales de la AEAT), registros de alta y anulación **inalterables a nivel de base de datos**, QR tributario y leyenda «VERI*FACTU» en el PDF, XML `RegistroAlta`/`RegistroAnulacion`, verificación de integridad de la cadena y remisión SOAP opcional con certificado.

**Modelos AEAT**: 303, 390, 130, 131, 100, 111, 190, 115, 180, 349, 347 y 036; para comunidades de bienes, 184; para sociedades, 200 (Impuesto sobre Sociedades), 202 (pagos fraccionados, modalidades de cuota y de base), 123, 193 y 232; **369** (ventanilla única), **720** y **721** (bienes y criptomonedas en el extranjero). Fuera de la AEAT: **420 y 425** (IGIC, Agencia Tributaria Canaria) e **IPSI** (Ceuta y Melilla).
Para cada uno: explicación pedagógica (qué es, quién, cuándo, cómo, consejos), **cálculo automático de casillas** a partir de tus facturas, **fichero en el formato oficial de la AEAT** (formato BOE, listo para «Importar» en el formulario o para «Presentación mediante fichero») en 303, 130, 131, 111, 115, 390, 190, 180, 347 y 349 (diseños verificados campo a campo con los ficheros oficiales, incluidos los de 2026), borrador en **PDF/CSV/JSON**, botón **«Abrir en la AEAT»** y **«Marcar como presentado»** con fecha, CSV y justificante. **Libros registro unificados de IVA e IRPF** en el formato electrónico común de la AEAT, listos para **importar en Renta WEB** (rendimientos de la actividad y retenciones de la declaración anual), en el formulario del 130 y en Pre303.

**Cumplimiento normativo**: validación del contenido obligatorio de las facturas (RD 1619/2012: NIF y domicilio del destinatario, límite de simplificadas, serie específica de rectificativas, menciones de exención/ISP), inalterabilidad de facturas emitidas, **declaración responsable** Verifactu, página de **privacidad** (RGPD/LOPDGDD, solo cookie técnica), **exportación completa de datos** (portabilidad) y supresión de usuarios respetando la conservación legal.

**Calendario y Ayuda**
- Calendario mensual + lista anual con los **plazos oficiales** de los modelos que te aplican (ajuste a día hábil por fines de semana y festivos nacionales, fin de domiciliación), estado de cada uno y **exportación .ics** para Google/Outlook/Apple.
- Pestaña **Ayuda**: cuándo se presenta cada modelo, obligaciones con Hacienda y Seguridad Social, estimación directa vs. módulos, cómo facturar bien, Verifactu y recordatorios, con **filtro por comunidad autónoma** (IGIC en Canarias, IPSI en Ceuta/Melilla, haciendas forales, impuestos turísticos, etc.).

**Dashboards**: ingresos vs. gastos vs. beneficio, gastos por categoría, principales clientes/proveedores; filtros por fechas (con rangos rápidos), tipo, contacto, categoría, operación, estado y agrupación (día/mes/trimestre/año). **Clic en una barra → facturas de ese periodo → clic → factura física.**

**Personalización**: logo, color de las facturas y presupuestos en PDF y pie de factura por usuario.

**Estética**: portada pública con botón «Iniciar sesión» y tema único inspirado en gastopublico.es (cabecera y menú en negro translúcido con filete dorado, amarillo para lo activo, azul para las acciones, tarjetas blancas redondeadas, fuente Inter). Hoja `app/static/css/theme.css`.

**Canarias, Ceuta y Melilla**: facturas con **IGIC** (tipos del Decreto Legislativo 1/2025: 0, 1, 3, 5, 7, 9,5, 15 y 20 %) o **IPSI** (Ley 8/1991 y ordenanzas de Ceuta y Melilla), régimen especial del pequeño empresario canario (REPEP, 50.000 € desde 2026, mención «Exención franquicia fiscal»), borradores del **420** (con compensación encadenada entre trimestres), **425** e IPSI trimestral con sus plazos (domiciliación incluida), Verifactu con los códigos de impuesto 02/03, IPSI no deducible como gasto, y en Ceuta y Melilla la bonificación del 60 % en el 130 (8 %) y en la retención (6 %).

**Ventanilla única de la UE (OSS)**: ventas a distancia y servicios electrónicos a particulares de otros países de la UE con el **IVA del país del cliente** (tipos generales 2026 de la TEDB de la Comisión Europea), control del umbral de 10.000 € (art. 73 LIVA), bloqueo si el cliente es empresa o no hay alta, factura sin retención con la mención del régimen de la Unión, **modelo 369** por país y tipo con correcciones, casillas 123 del 303 y 126 del 390, y Verifactu/TicketBAI con clave 17 y calificación N2.

**Bienes en el extranjero (720 y 721)**: cuentas, valores, fondos, seguros, inmuebles y criptomonedas custodiadas fuera de España con las claves, subclaves y condiciones oficiales; valor a 31 de diciembre y saldo medio del 4T; regla de los 50.000 € por bloque, nueva declaración si crece más de 20.000 € y bajas obligatorias (arts. 42 bis, 42 ter, 42 quater y 54 bis RGAT); borrador con origen A/M/C listo para copiar en el formulario de la Sede; avisos en el calendario y en «Lo que te toca».

**Varias sociedades en una cuenta**: el mismo usuario lleva lo suyo como persona y todas sus sociedades y **comunidades de bienes**, cada una con su NIF, series, facturas, modelos, inmuebles, personal y contabilidad aislados. Comunidades en atribución de rentas: comuneros con porcentaje y fechas, **modelo 184** y la parte de cada comunero en su 130 y su Renta. Un selector en el menú cambia de titular y cada formulario queda ligado al titular con el que se abrió.

**Inquilinos e histórico de precios**: ficha de cada inquilino, actualizaciones de renta con fecha y motivo, fianzas, historial por inmueble con los periodos vacíos y mensualidades generadas con la renta vigente cada día.

**Inmuebles en alquiler** (rendimientos del capital inmobiliario en la Renta): inmuebles con referencia catastral y % de titularidad, contratos, mensualidades automáticas, gastos clasificados según el art. 13 RIRPF con su factura, límite de intereses y reparaciones con arrastre de 4 años, amortización (3 % sin suelo, mejoras, muebles al 10 %) por días alquilados, **reducción por alquiler de vivienda** según la fecha del contrato (60 %; 90/70/60/50 %; y la escala del RDL 29/2026 para contratos desde el 01-12-2026, con prórroga tácita), rendimiento mínimo entre parientes, imputación de rentas de días vacíos, retenciones y **ficha para Renta WEB** (pantalla y CSV). Guía de gastos deducibles integrada.

**Mi perfil y obligaciones (bio fiscal)**: el usuario indica si es autónomo persona física, **empresa** (sociedad: SL, SA, cooperativa…), autónomo societario o no autónomo y, si lo es, describe su actividad (tipo profesional/empresarial/minorista/agraria, clientes, régimen de IRPF) y responde unas preguntas de sí o no (exención del 130 por el 70 % de retenciones, actividad exenta de IVA, trabajadores, profesionales con retención, local alquilado, UE, fuera de la UE, 347). La app deriva los regímenes y los modelos que debe presentar (calendario, modelos y Ajustes), explica el motivo de cada uno y de los que no le tocan, y avisa de situaciones especiales (territorios forales, Canarias, Ceuta y Melilla, régimen agrario).

**Empresas y microempresas**: tipos del Impuesto sobre Sociedades por tamaño y año (microempresa 19/21 % en 2026 y 17/20 % desde 2027; reducida dimensión 23 % en 2026 bajando hasta el 20 %; 25 %; nueva creación 15 %), estimación del 200 desde las facturas y los datos contables que se añaden, 202 en sus dos modalidades (18 % de la cuota o 5/7 del tipo sobre la base), obligaciones del Registro Mercantil (formular, legalizar libros, junta y depósito) en el calendario y el .ics, tamaño para cuentas abreviadas, PGC de microempresas y auditoría, e IAE. Incorpora el **Real Decreto-ley 43/2026** para autónomos (difícil justificación del 10 %/3.000 € en 2026, 130 al 19 % y exención para rendimientos bajos desde 2027).

**Mis gastos (finanzas personales)**: cualquier gasto, personal o de trabajo, con etiqueta fiscal (deducible de la actividad, del alquiler, deducción en la Renta, no deducible o sin clasificar), % deducible, motivo y autor de la clasificación (usuario o asistente de IA). Sugerencias por categoría y guía de deducibilidad (suministros 30 % de la parte afecta, dietas con límites del art. 9 RIRPF, vehículo, seguros de salud, atenciones a clientes…), paso a factura recibida o a gasto de inmueble con un clic, panel con gráficos, filtros, etiquetas y CSV.

**Seguridad Social**: perfil RETA, cuotas previstas con las tablas de 2026 (Orden PJC/297/2026: 15 tramos, 31,50 %, base máxima 5.101,20 €, tarifa plana 88,64 €), fecha de cargo, pagos con justificante que se registran solos como gasto deducible (G45), regularización estimada por tramo, ventanas de cambio de base, eventos en el calendario y página de **trámites** con la Seguridad Social, Hacienda y otros organismos.

**Contabilidad (PGC de pymes)**: libro diario por partida doble con asientos automáticos de facturas, cobros, pagos y modelos presentados; plantillas sencillas (capital, préstamos, nóminas, seguros sociales, dividendos, reparto del resultado…) y asientos libres; plan de cuentas con subcuentas; mayor, sumas y saldos, balance y pérdidas y ganancias con las casillas del modelo 200; liquidación del IVA, amortización (tabla del art. 12 LIS), Impuesto sobre Sociedades, cierre y apertura; cuadre automático con 303, 111, 115, 123 y 200; exportación a Excel, PDF y CSV. El 200 y el 202 por base se calculan desde la contabilidad cuando se lleva en la app.

**Trámites con enlaces**: cada obligación del perfil explicada muy fácil (qué es, cuándo, pasos y qué necesitas) con el botón a la web oficial donde se hace (Sede de la AEAT, Import@ss, Sistema RED, Registradores, FNMT, DEHú).

**Presentar en la AEAT (en directo)**: cada modelo tiene una guía para presentarlo uno mismo o con el asistente de IA en el navegador del usuario: enlace temporal al fichero oficial, página de la Sede, pasos con los botones de la AEAT («Importar», «Validar declaración», «Firmar y enviar», «Conforme»), casillas que hay que comprobar, forma de pago y enlace para subir el justificante. El usuario se identifica él mismo y da el OK antes de enviar (queda registrado). La app no guarda certificados ni claves.

**Personal y nóminas**: trabajadores con los datos del modelo 145, contratos (indefinido, fijo discontinuo, temporal por producción, sustitución, formación en alternancia y práctica profesional, con su código SEPE y las validaciones del Estatuto: SMI, jornada, causa y duración, prueba, vacaciones) y su PDF; **nóminas** con las bases y tipos oficiales (Orden PJC/297/2026: grupos, bases mínimas/máximas, MEI, solidaridad, horas extra, contratos cortos; 2027 provisional con el SMI de 1.286 €) y el **algoritmo oficial de retenciones de la AEAT** 2026 y 2027 (con la reducción REDUSMI del RDL 38/2026 y regularización); bajas médicas (incapacidad temporal común o profesional, días a cargo de la empresa, pago delegado compensado en los seguros sociales y complemento del convenio); recibo de salarios en PDF (Orden ESS/2098/2014); seguros sociales del mes; registro de jornada con CSV; **finiquito** e indemnización (12/20/33 días con topes, exención) con su documento; certificado de retenciones. Las nóminas confirmadas alimentan solas la contabilidad, el **111** y el **190** (clave A con los datos adicionales del 145 y L.05 para indemnizaciones exentas).

**País Vasco y Navarra**: territorio fiscal en el perfil; **TicketBAI** completo en Álava, Bizkaia y Gipuzkoa (XML 1.2, firma XAdES-EPES con la política de cada Diputación, encadenamiento, identificador TBAI con CRC-8, QR en la factura, anulaciones, ficheros inalterables, envío REST o por LROE 140/240); en Navarra, registro encadenado interno hasta que se publique NaTicket; modelos, calendario orientativo y pago fraccionado forales. En territorio foral no se generan registros Verifactu.

**Fuentes oficiales**: repositorio de más de 100 normas y documentos oficiales (BOE, AEAT, Seguridad Social, SEPE, Haciendas Forales, Agencia Tributaria Canaria, Ciudades de Ceuta y Melilla, Comisión Europea) con su enlace, fecha, ámbito y qué toma la app de cada uno; página `/fuentes`, «Base legal» al pie de las pantallas, herramienta MCP `fuentes_oficiales` y [`docs/FUENTES_OFICIALES.md`](docs/FUENTES_OFICIALES.md) (se regenera con `flask --app app fuentes-md`).

**Instalación local con Claude Desktop**: extensión `.mcpb` o script (Windows, macOS y Linux) que instala la app en el ordenador del usuario desde la propia conversación, con actualizaciones automáticas desde GitHub al encender, avisos de plazos como notificación del sistema, entrevista fiscal guiada por Claude y un MCP local con acceso completo (carpetas, navegador, ficheros de la AEAT). Ver [`docs/INSTALACION_LOCAL.md`](docs/INSTALACION_LOCAL.md).

**MCP**: servidor integrado (Streamable HTTP) con **paridad completa con la web**: presupuestos, facturas, cobros, contactos, documentos, modelos y ficheros AEAT, libros registro, calendario, gastos, inmuebles, Seguridad Social, ajustes y Verifactu. El usuario puede llevar su fiscalidad entera hablando con Claude, Grok o ChatGPT sin abrir la app.

---

## Tecnología y estructura

- **Python 3.10+**, Flask 3, SQLAlchemy 2, Flask-Login, Flask-WTF (CSRF), Flask-Limiter, Flask-Migrate.
- argon2-cffi, pyotp, cryptography (Fernet), ReportLab (PDF), qrcode.
- Bootstrap 5.3, Bootstrap Icons, Chart.js 4 y fuente Inter **empaquetados en `app/static/vendor`** (sin CDN: funciona con CSP estricta).
- SQLite por defecto; MySQL soportado (recomendado en planes de pago de PythonAnywhere).
- En local: waitress como servidor web y una extensión de Claude Desktop (MCPB, Node sin dependencias).

```
gestion-autonomos/
├── wsgi.py                  # Punto de entrada WSGI (PythonAnywhere)
├── mcp_stdio_bridge.py      # Puente MCP stdio → HTTP (Claude Desktop con la app en la nube)
├── local/                   # Instalación local: instalar.sh/.ps1, gestor.py (arranque, actualizaciones, avisos),
│                            #   mcp_local.py (MCP de Claude Desktop con acceso completo), claude-extension/ y dist/*.mcpb
├── requirements.txt  .env.example  migrations/
├── app/
│   ├── __init__.py          # create_app(): extensiones, blueprints, seguridad
│   ├── config.py  extensions.py  models.py  security.py  utils.py  stats.py  pdf.py  cli.py
│   ├── auth/       # login + 2FA + códigos de recuperación
│   ├── admin/      # usuarios, roles, auditoría
│   ├── main/       # inicio
│   ├── holders/    # sociedades y comunidades de bienes de la cuenta (reglas en tenancy.py)
│   ├── rentals/    # inmuebles, inquilinos, contratos e histórico de rentas
│   ├── contacts/   # clientes y proveedores
│   ├── invoices/   # facturas (services.py = reglas de negocio)
│   ├── documents/  # almacenamiento seguro + visor
│   ├── verifactu/  # service.py (huella, QR, XML), sender.py (remisión)
│   ├── fiscal/     # catalog.py, calculators.py, calendar.py, ccaa.py, routes.py
│   ├── dashboard/  settings/  mcp/
│   ├── templates/  static/
└── tests/
```

---

## Instalación local

<img src="docs/img/local-alta.png" alt="Alta de la cuenta en la instalación local" width="300" align="right">

La app en tu ordenador, solo para ti, llevada desde **Claude Desktop**. **Manual paso a paso para el usuario** (instalación en Windows, macOS o Linux, alta, entrevista fiscal y presentación en la AEAT): [`docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md`](docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md). Guía técnica: [`docs/INSTALACION_LOCAL.md`](docs/INSTALACION_LOCAL.md).

| | En tu ordenador (local) | En la nube (PythonAnywhere) |
|---|---|---|
| Para quién | Una persona, en su ordenador | Varios usuarios o acceso desde cualquier sitio |
| Datos | En tu ordenador | En el servidor |
| Asistente de IA | Claude Desktop con acceso completo (app, carpetas, navegador) | Cualquier cliente MCP con un token |
| Actualizaciones | Solas desde GitHub, al encender y cada 24 h | Instalador de PythonAnywhere |
| Avisos de plazos | Notificación del sistema y Claude te lo propone | Correo (opcional) |

**Con la extensión de Claude Desktop (recomendado)**

1. Instala [`local/dist/gestion-autonomos.mcpb`](local/dist/gestion-autonomos.mcpb) (doble clic) y pon en sus ajustes un **token de GitHub de solo lectura** (el repositorio es privado: *fine-grained*, solo `gestion-autonomos`, *Contents: Read-only*).
2. Dile a Claude *«Instala Gestión Autónomos»*. Comprueba el equipo, te dice qué va a instalar, te pide tu nombre y e-mail y, con tu «sí», instala lo que falte (git y Python; Windows o macOS te piden permiso), descarga la app, la configura y abre el navegador para que crees tu cuenta (nombre y e-mail ya escritos; la contraseña y el 2FA los pones tú en la web).
3. Dile *«Empieza con Gestión Autónomos»*: Claude te entrevista sobre tu situación fiscal, te pregunta qué modelos crees que te tocan, lo compara con tu perfil y te dice qué tienes que hacer.

**Con un script** (sin la extensión): `bash local/instalar.sh` en macOS y Linux, `powershell -ExecutionPolicy Bypass -File local\instalar.ps1` en Windows. Hacen lo mismo y añaden el MCP a la configuración de Claude Desktop. En Linux, donde Claude Desktop no tiene versión oficial, conéctalo a Claude Code: `claude mcp add gestion-autonomos -- ~/gestion-autonomos/.venv/bin/python ~/gestion-autonomos/local/mcp_local.py`.

**Qué queda funcionando**

- **Web local** en http://127.0.0.1:8710, que solo responde en tu ordenador.
- **Arranque automático** al iniciar sesión (systemd de usuario, LaunchAgent de macOS o carpeta Inicio de Windows): busca **actualizaciones en GitHub** y las instala (copia previa, dependencias, migraciones y vuelta atrás si algo falla; nunca pisa cambios o commits locales), arranca la web, **la abre en el navegador** (una vez por inicio de sesión; se puede desactivar) y la mantiene en marcha.
- **Avisos**: cada día, un aviso del sistema con lo que vence en los próximos 2 días (configurable); al pulsarlo se abre la app. Al abrir Claude, revisa los avisos y te propone hacerlo él: buscar y subir los gastos que falten, preparar el modelo y acompañarte en la Sede de la AEAT (guiado, o con su navegador si lo tiene; tú te identificas y das el «sí» antes de enviar).
- **MCP local con acceso completo**: las herramientas de la app más las del ordenador: buscar y leer facturas en tus carpetas, adjuntarlas por su ruta, guardar en disco lo que se descarga, abrir la web y la Sede, copias, exportación completa. Prompts listos en Claude Desktop: *Empezar*, *Revisar mis avisos*, *Presentar un modelo* y *Subir mis facturas de gastos*.

Código en [`local/`](local/); mantenimiento con `local/gestor.py` (`estado`, `actualizar`, `avisos`, `abrir`, `parar`, `desinstalar`).

### Para desarrollar

```bash
git clone https://github.com/myhousevpn/gestion-autonomos.git
cd gestion-autonomos
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(64))"   # pega el resultado en SECRET_KEY
# Para desarrollo local (sin HTTPS) añade en .env:  FLASK_ENV=development

flask --app wsgi db upgrade            # crea las tablas
flask --app wsgi run                   # http://127.0.0.1:5000
```

Abre la app: la primera vez verás el asistente **/setup** para crear el administrador (también puedes usar `flask --app wsgi create-admin`). Para probar con datos ficticios: `flask --app wsgi seed-demo tu@email.es`.

---

## Despliegue en PythonAnywhere

Funciona en cuentas gratuitas y de pago. Diseño pensado para sus limitaciones: **sin procesos en segundo plano** (las tareas periódicas son *Scheduled tasks*), **sin WebSockets/SSE** (el MCP es HTTP sin estado) y con cierre de conexiones MySQL inactivas (`pool_recycle=280`).

### Instalación automática (recomendada)

Un solo bloque que se pega en la consola hace todo lo de los pasos 1 a 6:

1. En PythonAnywhere abre **Consoles → Bash**.
2. Copia **entero** el contenido de [`deploy/PEGAR_EN_PYTHONANYWHERE.txt`](deploy/PEGAR_EN_PYTHONANYWHERE.txt), pégalo y pulsa Intro.
3. Responde a las preguntas: token de GitHub de solo lectura (Fine-grained, solo este repositorio, *Contents: Read-only*), token de la API de PythonAnywhere (**Account → API token**), e-mail, nombre y contraseña del administrador, y opcionalmente el responsable del tratamiento (RGPD).

El instalador ([`deploy/instalar_pythonanywhere.sh`](deploy/instalar_pythonanywhere.sh), comentado línea a línea) descarga la app, crea el entorno virtual, genera el `.env` con una clave aleatoria, crea la base de datos y el administrador, crea y configura la web app con la API de PythonAnywhere (virtualenv, WSGI, `/static/`, HTTPS obligatorio), programa la copia de seguridad diaria si la cuenta tiene tareas y comprueba que la web responde. Para **actualizar** la app más adelante:

```bash
bash ~/gestion-autonomos/deploy/instalar_pythonanywhere.sh
```

Vuelve a ejecutarse sin riesgo: no toca el `.env` (la clave secreta no cambia) ni los datos, hace una copia de la base de datos antes de migrarla y no duplica la web app, la tarea ni el administrador. Tras cambiar el instalador, regenera el bloque con `python deploy/generar_bloque_pegar.py` (un test comprueba que están sincronizados).

**Cuenta gratuita**: 512 MB de disco (la app ocupa unos 110 MB con su entorno), la web caduca al mes si no pulsas **Run until 1 month from today** en la pestaña Web, y las cuentas gratuitas creadas desde enero de 2026 no tienen tareas programadas: haz la copia con `flask --app wsgi db-backup` y descárgala desde **Files**.

Si prefieres hacerlo a mano, estos son los pasos equivalentes:

### 1. Clonar el repositorio (privado)
En PythonAnywhere abre una **Bash console**:
```bash
# Opción A (recomendada): token de GitHub de solo lectura (fine-grained, acceso a este repo)
git clone https://<TU_TOKEN>@github.com/myhousevpn/gestion-autonomos.git
# Opción B: clave SSH → ssh-keygen -t ed25519 y añade ~/.ssh/id_ed25519.pub como Deploy key del repo
cd gestion-autonomos
```

### 2. Entorno virtual y dependencias
```bash
mkvirtualenv --python=python3.12 gestion
pip install -r requirements.txt
```

### 3. Variables de entorno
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

### 4. Base de datos y administrador
```bash
flask --app wsgi db upgrade
flask --app wsgi create-admin
flask --app wsgi check-production     # repasa configuración, base de datos y datos legales
```

### 5. Web app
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

### 6. Tareas programadas (opcional)
Pestaña **Tasks**:
| Tarea | Comando | Frecuencia |
|---|---|---|
| Recordatorios por e-mail | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi send-reminders` | Diaria |
| Remisión Verifactu | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi verifactu-send` | Cada hora (planes de pago) |
| Copia de la base de datos y de los documentos | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi db-backup --keep 14 --uploads` | Diaria |
| Plazo de conservación del registro de actividad | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi purge-audit` | Diaria (también se aplica sola al iniciar sesión) |
| Mantenimiento de SQLite | `cd ~/gestion-autonomos && ~/.virtualenvs/gestion/bin/flask --app wsgi db-maintenance` | Semanal |

> En cuentas gratuitas, PythonAnywhere solo permite conexiones salientes a una lista blanca de dominios: el envío de correos SMTP y la remisión a la AEAT requieren normalmente un plan de pago. El resto de la app funciona igual.

### 7. Copias de seguridad
Con SQLite usa `flask --app wsgi db-backup`: hace una copia en caliente con la API de copia de SQLite (segura aunque haya usuarios conectados y con el modo WAL) en `instance/backups/` y conserva las 14 últimas (`--keep`). **No copies `app.db` a mano con la app en marcha**: en modo WAL los últimos cambios pueden estar todavía en `app.db-wal`. Con MySQL, usa `mysqldump`. Guarda también la carpeta `instance/uploads/`. Las facturas y los registros Verifactu deben conservarse **al menos 4 años**.

### 8. SQLite con varios usuarios a la vez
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

---

## Configuración del 2FA (usuarios)

1. Instala en el móvil **Google Authenticator**, **Authy**, Microsoft Authenticator o 1Password.
2. Inicia sesión con tu e-mail y contraseña. La primera vez verás un **código QR**.
3. En la app de autenticación pulsa **«+» → Escanear QR** (o introduce la clave manual que aparece debajo).
4. Escribe el código de 6 dígitos y pulsa **Verificar y activar**.
5. **Guarda los 10 códigos de recuperación** (se muestran una sola vez).
6. En adelante: contraseña + código de 6 dígitos en cada acceso.

- **¿Cambias de móvil?** *Ajustes → Seguridad → Reconfigurar 2FA* (pide contraseña y código actual).
- **¿Has perdido el móvil?** Usa un código de recuperación en la pantalla de verificación. Si tampoco los tienes, un administrador puede **restablecer tu 2FA** en *Usuarios*.
- El código depende de la hora: si falla, activa la **hora automática** del móvil.
- El secreto TOTP se guarda **cifrado** con una clave derivada de `SECRET_KEY`. Si cambias `SECRET_KEY`, todos los usuarios tendrán que reconfigurar su 2FA.

---

## Verifactu

Resumen (detalle en [`docs/VERIFACTU.md`](docs/VERIFACTU.md)):

- **Fecha de obligatoriedad vigente**: 6 de octubre de 2028 para sociedades y autónomos (Real Decreto-ley 43/2026, BOE 25/11/2026, pendiente de convalidación: si no se convalidara, vuelven el 1 de enero y el 1 de julio de 2027). Activarlo antes es voluntario.
- **Activación**: *Ajustes → Verifactu → Activar* (entorno de pruebas o producción, confirmación escrita). Irreversible durante el ejercicio.
- Desde ese momento cada factura emitida genera un `RegistroAlta` encadenado; anular genera un `RegistroAnulacion`. El PDF incluye el QR.
- **Pruebas y producción**: en pruebas se usa la preproducción de la AEAT y la factura lo indica («ENTORNO DE PRUEBAS», sin validez como factura verificable). La leyenda «VERI*FACTU» solo aparece en **producción**, que exige que la instalación tenga el certificado electrónico (`VERIFACTU_CERT_PEM`, `VERIFACTU_KEY_PEM`) y los datos del productor: una factura verificable tiene que remitirse de verdad a la AEAT. De pruebas se pasa a producción en *Ajustes → Verifactu*; la cadena de producción empieza de cero.
- **Remisión a la AEAT**: con el certificado de la instalación, a mano o con la tarea `flask verifactu-send`. Remitir en nombre de cada usuario requiere el apoderamiento o la colaboración social que exija la AEAT.
- País Vasco (TicketBAI/BATUZ) y Navarra tienen sistemas propios: no aplica Verifactu.

---

## Servidor MCP (Claude, ChatGPT…)

> **En local** no hace falta nada de esto: el instalador (o la extensión `.mcpb`) conecta Claude Desktop al MCP local `local/mcp_local.py`, sin token y con las herramientas del ordenador. Ver [`docs/INSTALACION_LOCAL.md`](docs/INSTALACION_LOCAL.md).

Endpoint: `POST https://TU_USUARIO.pythonanywhere.com/mcp` (JSON-RPC 2.0, *Streamable HTTP* sin estado, protocolo `2025-06-18`).
Autenticación: `Authorization: Bearer <token>` — créalo en **Ajustes → Integración IA (MCP)** (lectura o lectura+escritura; revocable).

El MCP tiene **paridad completa con la web** (161 herramientas): todo lo que se hace en la app se puede hacer desde Claude, Grok o ChatGPT sin abrirla. Las ediciones son parciales (solo se envía lo que cambia) y usan exactamente las mismas validaciones que las pantallas. Las herramientas que borran o anulan llevan `destructiveHint` para que el cliente pida confirmación; las de escritura no aparecen con tokens de solo lectura.

| Área | Herramientas |
|---|---|
| Situarse | `panel_inicio`, `perfil_fiscal`, `guardar_perfil_fiscal`✔ |
| Clientes y proveedores | `listar_contactos`, `obtener_contacto`, `guardar_contacto`✔, `eliminar_contacto`✔ |
| Presupuestos | `listar_presupuestos`, `obtener_presupuesto`, `guardar_presupuesto`✔, `marcar_presupuesto_enviado`✔, `aceptar_presupuesto`✔ (genera la factura y opcionalmente la emite), `facturar_presupuesto`✔, `rechazar_presupuesto`✔, `reabrir_presupuesto`✔, `duplicar_presupuesto`✔, `eliminar_presupuesto`✔, `descargar_presupuesto_pdf` |
| Facturas | `listar_facturas` (filtro de cobro: pendientes, vencidas, cobradas), `obtener_factura`, `crear_factura`✔ (emitida o recibida, con líneas y fichero), `editar_factura`✔, `emitir_factura`✔, `marcar_factura_pagada`✔ (cobrada/pagada o pendiente), `duplicar_factura`✔, `rectificar_factura`✔, `anular_factura`✔, `eliminar_factura`✔, `descargar_factura_pdf`, `registrar_factura_recibida`✔ |
| Documentos | `listar_documentos`, `descargar_documento`, `subir_documento`✔, `vincular_documento`✔, `eliminar_documento`✔ |
| Modelos AEAT | `proximos_modelos`, `estado_presentaciones`, `calcular_modelo`, `info_modelo`, `descargar_fichero_modelo` (BOE oficial, PDF, CSV, JSON), `guardar_borrador_modelo`✔, `marcar_modelo_presentado`✔ (con justificante), `desmarcar_modelo_presentado`✔, `descargar_libros_registro`, `calendario_fiscal`, `ayuda_comunidad_autonoma` |
| Cuadro de mando | `resumen_ingresos_gastos` (con los filtros del dashboard) |
| Mis gastos | `guia_deducibilidad`, `registrar_gasto`✔, `registrar_gastos`✔, `clasificar_gasto`✔, `editar_gasto`✔, `eliminar_gasto`✔, `importar_facturas_a_gastos`✔, `listar_gastos`, `resumen_finanzas` |
| Mis sociedades | `listar_titulares`, `crear_titular`✔, `editar_titular`✔, `eliminar_titular`✔, `guardar_miembro_titular`✔, `eliminar_miembro_titular`✔. Todas las demás admiten `titular_id` |
| Inmuebles | `listar_inmuebles`, `obtener_inmueble`, `historial_inmueble`, `listar_inquilinos`, `obtener_inquilino`, `guardar_inquilino`✔, `eliminar_inquilino`✔, `actualizar_renta_alquiler`✔, `eliminar_actualizacion_renta`✔, `calcular_rendimiento_alquiler`, `guia_gastos_alquiler`, `guardar_inmueble`✔, `guardar_contrato_alquiler`✔, `generar_rentas_alquiler`✔, `registrar_ingreso_inmueble`✔, `editar_ingreso_inmueble`✔, `registrar_gasto_inmueble`✔, `editar_gasto_inmueble`✔, `guardar_pendiente_inmueble`✔, `eliminar_elemento_inmueble`✔ |
| Seguridad Social | `seguridad_social` (cuotas, regularización y trámites), `guardar_datos_reta`✔, `generar_cuotas_ss`✔, `registrar_pago_seguridad_social`✔, `pagar_cuotas_vencidas_ss`✔, `editar_pago_ss`✔, `deshacer_pago_ss`✔, `eliminar_pago_ss`✔ |
| Ajustes | `obtener_ajustes`, `guardar_datos_fiscales`✔, `guardar_serie`✔, `guardar_apariencia`✔ (color del PDF, pie y logo) |
| Personal y nóminas | `resumen_personal`, `obtener_trabajador`, `guardar_trabajador`✔, `eliminar_trabajador`✔, `tipos_contrato_laboral`, `guardar_contrato_laboral`✔, `extinguir_contrato_laboral`✔ (simula el finiquito por defecto), `calcular_nominas`✔, `listar_nominas`, `obtener_nomina`, `ajustar_nomina`✔, `cambiar_estado_nomina`✔, `eliminar_nomina`✔, `simular_nomina`, `calcular_retencion_irpf`, `seguros_sociales_trabajadores`, `registrar_pago_seguros_sociales`✔, `fichar_jornada`✔, `resumen_jornada`, `anular_fichaje`✔, `certificado_retenciones`, `tramites_laborales`, `descargar_nomina_pdf`, `descargar_contrato_laboral_pdf`, `descargar_finiquito_pdf`, `descargar_certificado_retenciones_pdf` |
| Hacienda Foral | `resumen_foral`, `plazos_forales`, `configurar_territorio`✔, `listar_ticketbai`, `enviar_ticketbai`✔ (exige `usuario_ha_confirmado`) |
| Canarias, Ceuta, Melilla, OSS y extranjero | `impuesto_indirecto`, `estado_ventanilla_unica`, `listar_bienes_extranjero`, `guardar_bien_extranjero`✔, `eliminar_bien_extranjero`✔ (`crear_factura` admite `impuesto` y `pais_oss`; `calcular_modelo` calcula 420, 425, IPSI, 369, 720 y 721) |
| Fuentes oficiales | `fuentes_oficiales` |
| Verifactu | `estado_verifactu`, `obtener_registro_verifactu` (con XML), `activar_verifactu`✔ (exige `confirmacion="ACTIVAR"`), `enviar_verifactu`✔ |

✔ = escritura. **Quedan fuera a propósito** (solo en la web): inicio de sesión, 2FA, contraseña, creación y revocación de tokens MCP, gestión de usuarios (admin) y la exportación completa de datos. Así, un token MCP robado no puede crear otros tokens, desactivar el 2FA ni sacar toda la base de datos de golpe.

**Claude Code**
```bash
claude mcp add --transport http gestion-autonomos https://TU_USUARIO.pythonanywhere.com/mcp \
  --header "Authorization: Bearer ga_xxxxx"
```
**Claude Desktop** (puente stdio incluido, sin dependencias):
```json
{
  "mcpServers": {
    "gestion-autonomos": {
      "command": "python3",
      "args": ["/ruta/a/gestion-autonomos/mcp_stdio_bridge.py"],
      "env": { "GA_MCP_URL": "https://TU_USUARIO.pythonanywhere.com/mcp", "GA_MCP_TOKEN": "ga_xxxxx" }
    }
  }
}
```
**Otros clientes** (ChatGPT en modo desarrollador, Cursor…): servidor MCP remoto «Streamable HTTP» con la misma URL y cabecera. Más detalles y ejemplos en [`docs/MCP.md`](docs/MCP.md).

---

## Modelos AEAT: alcance y limitaciones

Detalle de casillas y supuestos en [`docs/MODELOS.md`](docs/MODELOS.md).

- Los cálculos usan **tus facturas** (emitidas en estado emitida/pagada y todas las recibidas) más algunos **datos adicionales** que la app no puede deducir (amortizaciones, módulos, nóminas, saldos a compensar…).
- La numeración de casillas sigue los formularios vigentes (2025-2026). La AEAT los revisa casi cada año: **contrasta siempre el borrador** con el formulario oficial antes de presentar.
- Exportación a PDF, CSV y JSON, y **fichero en formato oficial AEAT** para 303, 130, 131, 111, 115, 390, 190, 180, 347 y 349 (tabla completa en `docs/MODELOS.md`). Para la Renta (modelo 100) la app genera los **libros registro que importa Renta WEB**; el 036 se cumplimenta en la Sede. Los modelos de sociedades (200, 202, 123, 193 y 232) se presentan en la Sede (el 200 con Sociedades WEB): la app da el borrador de cifras, no el fichero. La contabilidad por partida doble se lleva en el menú **Contabilidad** (PGC de pymes).
- Territorio común, más Canarias (IGIC: 420 y 425), Ceuta y Melilla (IPSI) y, en el País Vasco y Navarra, TicketBAI y los modelos forales principales.
- **420, 425, IPSI, 369, 720 y 721**: la app da el borrador con los importes de cada apartado del formulario oficial (no hay fichero de importación publicado para ellos): se copian en el programa de ayuda de la ATC, en la web de la Ciudad Autónoma o en el formulario web de la Sede. Los tipos **reducidos** de IVA de otros países (OSS) y los tipos del IPSI por producto deben comprobarse en la TEDB y en la ordenanza de cada ciudad.

---

## Seguridad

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
- **Datos sensibles cifrados en reposo** (afiliación, IBAN, discapacidad y situación familiar de los trabajadores) con `DATA_ENCRYPTION_KEY` o, si no se define, una clave derivada de `SECRET_KEY`.
- **Tokens del asistente de IA**: de solo lectura y con caducidad por defecto (90 días), revocables, con sus consultas anotadas en el registro de actividad (por titular, si llevas sociedades); se revocan al restablecer la contraseña.
- **Facturas inalterables**: numeración sin repeticiones, PDF archivado al emitir y registros Verifactu/TicketBAI que no se pueden modificar ni borrar.
- `SECRET_KEY` propia y de al menos 32 caracteres (la app no arranca con la del ejemplo); `flask --app wsgi check-production` repasa el resto.
- **Instalación local** (`LOCAL_MODE`): la web solo escucha en `127.0.0.1` y va por http, así que la cookie no lleva `Secure` ni se envía HSTS; el 2FA sigue siendo obligatorio en la web. El MCP local no usa tokens: corre como tu usuario en tu ordenador. El token de GitHub de las actualizaciones es de solo lectura y se guarda con permisos 600.

---

## Tests

```bash
pip install -r requirements.txt
python -m pytest -q
```
Más de 450 tests: flujo completo de login con 2FA (incluida la protección anti-replay y el bloqueo), creación de usuarios, numeración y cronología de facturas, inmutabilidad, rectificativas, PDF, aislamiento de documentos entre usuarios, validación de subidas, **huella Verifactu contra los vectores oficiales de la AEAT**, encadenamiento e inalterabilidad, cálculos de 303/130/111/115/347/349, reglas del calendario, renderizado de todas las páginas, el servidor MCP, **los ficheros oficiales AEAT (longitudes, posiciones, codificación)** y los controles de cumplimiento (contenido legal de facturas, libros registro, RGPD) y los alquileres (límite y arrastre de intereses y reparaciones, amortización, todas las reducciones por fecha de contrato, parientes, imputación, cifras del caso práctico del manual de la AEAT, pantallas y herramientas MCP), Mis gastos (clasificación, paso a factura y a inmueble, MCP) y Seguridad Social (tramos 2026, cuotas, tarifa plana, pagos como gasto, regularización, calendario), presupuestos (ciclo completo hasta la factura y el 303), cobrada/no cobrada, la paridad del MCP con la web (incluido el aislamiento entre usuarios y los tokens de solo lectura), **nóminas** (algoritmo de retenciones de la AEAT con sus cifras, bases y cuotas, pagas extra, solidaridad, bajas médicas y pago delegado, finiquitos, 111/190 y asientos), **TicketBAI** (vector oficial del CRC-8, QR, firma XAdES verificada, cadena, LROE, Navarra) el repositorio de **fuentes oficiales** (toda referencia del código existe y es https), las **sociedades y comunidades de bienes** (aislamiento, modelo 184, histórico de inquilinos y rentas, migración), y la **instalación local** (MCP local de extremo a extremo por stdio, ficheros por ruta, descargas a disco, avisos, comparación de modelos, `.env`, configuración de Claude Desktop, arranque automático, actualizador contra un repositorio de prueba con vuelta atrás, sintaxis de los instaladores, extensión de Claude Desktop y paquete `.mcpb` al día).

---

## Pruebas de aceptación (UAT)

La carpeta `uat/` contiene la UAT completa: 56 escenarios de usuario (web, asistente de IA por MCP, móvil, seguridad e
instalación) que se ejecutan sobre la app real con un navegador automatizado, guardan una captura de cada paso, pintan
el diagrama de flujo de cada escenario y generan la documentación en Word (un documento por escenario y un documento
maestro con el resumen, los defectos y las matrices de trazabilidad de rutas y herramientas MCP).

```bash
pip install playwright pyotp requests pillow pypdf && python -m playwright install chromium
# además: graphviz (dot) y node con el paquete «docx» (npm install -g docx)
bash uat/build_all.sh /tmp/uat_resultados /tmp/UAT_Gestion_Autonomos
```

| Fichero | Qué hace |
|---|---|
| `uat/run.py` | Arranca la app con una base de datos nueva y ejecuta los escenarios (`sc_web_a/b/c`, `sc_mcp`, `sc_nf`). |
| `uat/diagrams.py` | Diagramas de flujo por escenario y mapas generales (Graphviz). |
| `uat/prepare_docs.py`, `uat/build_docs.js` | Matrices de cobertura y documentos Word. |
| `uat/defects.json` | Defectos encontrados en la UAT y su corrección. |

---

## Actualizar la aplicación

**Instalación local**: no hace falta hacer nada; se actualiza sola al encender el ordenador y cada 24 horas. Para hacerlo en el momento, pídeselo a Claude (*«actualiza Gestión Autónomos»*) o ejecuta `.venv/bin/python local/gestor.py actualizar` (en Windows, `.venv\Scripts\python.exe local\gestor.py actualizar`).

**PythonAnywhere**:

```bash
cd ~/gestion-autonomos
git pull
workon gestion && pip install -r requirements.txt
flask --app wsgi db upgrade
```
y pulsa **Reload** en la pestaña Web.

---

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

---

*Proyecto privado. Información fiscal divulgativa: consulta siempre la normativa vigente y, si lo necesitas, a un asesor fiscal.*
