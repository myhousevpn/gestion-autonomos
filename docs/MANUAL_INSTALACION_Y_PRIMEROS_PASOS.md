# Manual de instalación y primeros pasos

**Instalar Gestión Autónomos en tu ordenador, conectarla a Claude Desktop, crear tu cuenta y preparar tu primer modelo.**

No hace falta saber de informática. La instalación consiste en copiar una línea, pegarla y aceptar las ventanas que salgan.

> **Tiempo:** unos 20 minutos la primera vez, de los que entre 3 y 6 son de espera.
>
> **Úsala bajo tu responsabilidad.** Se ofrece sin garantías, puede contener errores y no sustituye a un asesor fiscal. Antes de instalarla, lee el [descargo de responsabilidad](../README.md#descargo-de-responsabilidad).

---

## Índice

1. [Qué necesitas](#qué-necesitas)
2. [Paso 1 · Instala Claude Desktop](#paso-1--instala-claude-desktop)
3. [Paso 2 · Instala la aplicación](#paso-2--instala-la-aplicación): [Mac](#en-mac) · [Windows](#en-windows)
4. [Paso 3 · Comprueba que Claude está conectado](#paso-3--comprueba-que-claude-está-conectado)
5. [Paso 4 · Crea tu cuenta en la web (con doble factor)](#paso-4--crea-tu-cuenta-en-la-web-con-doble-factor)
6. [Paso 5 · La entrevista con Claude: tu perfil fiscal](#paso-5--la-entrevista-con-claude-tu-perfil-fiscal)
7. [Paso 6 · Sube tus facturas y gastos](#paso-6--sube-tus-facturas-y-gastos)
8. [El día a día: avisos y qué pedirle a Claude](#el-día-a-día-avisos-y-qué-pedirle-a-claude)
9. [Presentar un modelo en la AEAT con Claude](#presentar-un-modelo-en-la-aeat-con-claude)
10. [Instalarla desde Claude, sin terminal](#instalarla-desde-claude-sin-terminal)
11. [Linux y Claude Code](#linux-y-claude-code)
12. [Conectar Claude a mano](#conectar-claude-a-mano)
13. [Problemas frecuentes](#problemas-frecuentes)
14. [Desinstalar](#desinstalar)

---

## Qué necesitas

| Necesitas | Detalle |
|---|---|
| **Un ordenador** | Mac, o Windows 10 u 11. En Linux también funciona: mira [Linux y Claude Code](#linux-y-claude-code). |
| **Una cuenta de Claude** | La de [claude.ai](https://claude.ai). |
| **Tu móvil con una app de códigos** | Google Authenticator, Microsoft Authenticator, Authy o 1Password. Protege tu cuenta con un segundo paso (doble factor). |
| **Conexión a Internet** | Para descargar la aplicación. |
| **Para presentar en la AEAT** | Tu forma habitual de identificarte: Cl@ve, certificado digital o DNIe. |

**No** necesitas cuenta de GitHub ni saber programar. Si a tu ordenador le falta git o Python, el instalador los pone y puede que el sistema te pida permiso.

---

## Paso 1 · Instala Claude Desktop

**Si ya lo tienes, pasa al Paso 2.**

1. Entra en [claude.com/download](https://claude.com/download) y descarga la versión de tu sistema.
2. Instálalo:
   - **Mac**: abre el fichero descargado y arrastra **Claude** a **Aplicaciones**.
   - **Windows**: abre el fichero descargado y sigue los pasos.
3. Abre Claude e inicia sesión.

---

## Paso 2 · Instala la aplicación

### En Mac

1. **Abre la Terminal.** Pulsa `⌘ + espacio`, escribe `Terminal` y pulsa Intro. Se abre una ventana con texto.
2. **Copia esta línea entera** (en GitHub, con el botón de copiar que aparece a su derecha):

   ```bash
   curl -fsSL https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/instalar.sh -o /tmp/instalar-ga.sh && bash /tmp/instalar-ga.sh
   ```

3. **Pégala** en la Terminal con `⌘ + V` y pulsa **Intro**.
4. **Si sale la ventana** *«…requiere las herramientas de línea de comandos»*, pulsa **Instalar** y acepta. Tarda unos minutos. No cierres la Terminal: la instalación sigue sola.

### En Windows

1. **Abre PowerShell.** Pulsa la tecla Windows, escribe `PowerShell` y pulsa Intro. Ábrelo de forma normal, no como administrador.
2. **Copia esta línea entera** (en GitHub, con el botón de copiar que aparece a su derecha):

   ```powershell
   irm https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/instalar.ps1 -OutFile "$env:TEMP\instalar-ga.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\instalar-ga.ps1"
   ```

3. **Pégala** en PowerShell con `Ctrl + V` (o con el botón derecho del ratón) y pulsa **Intro**.
4. **Si Windows pregunta** *«¿Quieres permitir que esta aplicación haga cambios en el dispositivo?»*, pulsa **Sí**. Está instalando git o Python.

> Tiene que ser **PowerShell**. En el «Símbolo del sistema» (cmd) la línea no funciona.

### Qué verás mientras se instala

El instalador va contando los pasos, por ejemplo `==> [3/8] Entorno de Python y dependencias`. Ese es el más largo: puede estar unos minutos sin escribir nada nuevo. **No cierres la ventana.**

**Si tienes Claude Desktop abierto**, te hará una pregunta:

```
Claude Desktop está abierto y tiene que reiniciarse para cargar la aplicación.
¿Lo reinicio yo ahora? Se cortará lo que esté haciendo. [S/n]:
```

Pulsa **Intro** para que lo reinicie. Si Claude está a medias de algo, escribe `n` e Intro, y reinícialo tú después.

Al terminar verás **«Gestión Autónomos está instalada en tu ordenador»** y se abrirá el navegador para crear tu cuenta. Ya puedes cerrar la terminal.

> **¿Se ha cortado?** Vuelve a pegar la misma línea. Es seguro repetirla y no borra tus datos.
>
> **¿Quieres ver qué hace antes de ejecutarlo?** Lee [`instalar.sh`](../local/instalar.sh) (Mac) o [`instalar.ps1`](../local/instalar.ps1) (Windows). Están comentados.

---

## Paso 3 · Comprueba que Claude está conectado

El instalador **conecta la aplicación a Claude Desktop él solo**. No tienes que tocar ningún fichero.

1. Si el instalador no reinició Claude Desktop, hazlo tú. **Cerrar la ventana no basta**, hay que salir del todo:
   - **Mac**: con Claude delante, pulsa `⌘ + Q`. Vuelve a abrirlo.
   - **Windows**: clic derecho en el icono de Claude, junto al reloj → **Salir**. Vuelve a abrirlo.
2. Abre una conversación nueva y escribe:

   > **¿Cómo está la instalación de Gestión Autónomos?**

3. La primera vez, Claude te pide permiso para usar la aplicación. Pulsa **Permitir**.

Si te responde con la versión y la dirección de la web, **está conectada**. Si dice que no la conoce, mira [Problemas frecuentes](#problemas-frecuentes).

> **¿Has instalado Claude Desktop después que la aplicación?** También se conecta sola, como mucho en una hora o al reiniciar el ordenador. Luego cierra y abre Claude una vez.

---

## Paso 4 · Crea tu cuenta en la web (con doble factor)

Esto lo haces **tú en el navegador**, en la página que ha abierto el instalador.

1. **Alta de la cuenta** (`http://127.0.0.1:8710/setup`):
   - Escribe tu **nombre** y tu **e-mail** (será tu usuario).
   - Escribe una **contraseña** dos veces: **mínimo 12 caracteres, con mayúsculas, minúsculas y al menos un número**. Apúntala en un lugar seguro.
   - Pulsa **Crear mi cuenta**.
2. **Inicia sesión** con tu e-mail y tu contraseña → **Continuar**.
3. **Activa el doble factor** (pantalla *«Activa el doble factor»*):
   - En el móvil, abre tu app de autenticación, pulsa **«+»** y **escanea el código QR** de la pantalla.
   - Escribe el **código de 6 cifras** que te da la app → **Verificar y activar**.
4. **Guarda tus códigos de recuperación** (pantalla *«Guarda tus códigos de recuperación»*): pulsa **Copiar** o **Imprimir** y guárdalos fuera del ordenador. Sirven para entrar si pierdes el móvil. Marca *«He guardado mis códigos en un lugar seguro»* → **Entrar en la aplicación**.
5. Vuelve a Claude y sigue con el Paso 5.

> La web solo funciona **en tu ordenador** (no se puede abrir desde otro equipo ni desde Internet) y tus datos se guardan en él. Lo que Claude lee para responderte se envía a Anthropic, como cualquier conversación.

---

## Paso 5 · La entrevista con Claude: tu perfil fiscal

Escribe:

> **Empieza con Gestión Autónomos**

(O botón **+** → **Gestión Autónomos** → **Empezar: crear mi cuenta y configurar mi perfil fiscal**.)

Claude te hace una **entrevista corta, por bloques y en lenguaje sencillo**. No tienes que saber términos fiscales: si no sabes algo, díselo y te lo explica o lo deja para después.

### Las preguntas

**Bloque 1 · Quién eres**
- ¿Eres **autónomo**, tienes una **empresa** (una SL, por ejemplo), eres **autónomo societario** (administrador de tu sociedad) o **no eres autónomo** (por ejemplo, solo alquilas un piso)?
- ¿**A qué te dedicas** y **desde cuándo**? (Si lo sabes, tu **epígrafe del IAE**.) ¿Te acabas de dar de alta?
- ¿En qué **comunidad autónoma** vives o tienes la actividad? (Canarias, País Vasco, Navarra, Ceuta y Melilla tienen reglas propias.)

**Bloque 2 · Cómo facturas**
- ¿Facturas a **empresas y profesionales**, a **particulares** o a los dos?
- ¿Te **retienen IRPF** en tus facturas? ¿Más del **70 %** de tus ingresos llevan retención?
- ¿Cómo tributas en el IRPF? (**estimación directa simplificada** es lo más habitual; **módulos**…)
- ¿Tu actividad está **exenta de IVA**? (Médicos, formación reglada, algunos seguros…)

**Bloque 3 · Gastos y personas**
- ¿Tienes **trabajadores**?
- ¿Pagas a **profesionales** (asesor, abogado, diseñador…) que te facturan con retención?
- ¿**Alquilas un local** u oficina para tu actividad?

**Bloque 4 · Operaciones especiales**
- ¿Compras o vendes a **empresas de otros países de la UE**? ¿Y **fuera de la UE**?
- ¿Algún cliente o proveedor te ha facturado **más de 3.005,06 € en el año**?

**Si tienes una empresa**, además: forma jurídica, fecha de constitución, cifra de negocios, activo y número de trabajadores.

### La pregunta clave: ¿qué modelos crees que tienes que presentar?

Al final, Claude te pregunta:

> *Claude:* Y tú, **¿qué modelos crees que tienes que presentar?** Dímelo aunque no estés seguro.

Contesta lo que creas (por ejemplo: *«el 303, el 130, la renta y el 111»*). Claude **guarda tu perfil y lo compara** con lo que te toca de verdad según la normativa. Para un diseñador autónomo que factura a empresas y alquila un local, la respuesta es de este estilo:

> *Claude:* He guardado tu perfil. Comparando con lo que me has dicho:
> - ✅ **Coinciden:** el **303** (IVA trimestral), el **130** (pago fraccionado del IRPF) y el **100** (la Renta).
> - ⚠️ **Te tocan y no los habías dicho:**
>   - el **115** cada trimestre y su resumen anual, el **180**, porque alquilas un local y tienes que ingresar la retención del alquiler;
>   - el **390**, el resumen anual del IVA que acompaña al 303;
>   - el **347**, si con algún cliente o proveedor pasas de 3.005,06 € en el año;
>   - la **cuota de autónomos (RETA)** cada mes;
>   - el **036**, solo cuando cambien tus datos (domicilio, actividad…).
> - ❌ **No te toca aunque lo dijiste:** el **111**, porque no tienes trabajadores ni pagas a profesionales con retención.
>
> **Próximas fechas:** 303, 130 y 115 del 4.º trimestre, del 1 al 30 de enero.
> **Ahora:** te propongo registrar tus facturas del trimestre. ¿Busco las que tengas en Descargas?

Por último, Claude **configura los avisos** (2 días antes de cada plazo; puedes pedirle otros) y te dice **qué hacer ahora**.

> Puedes repetir la entrevista cuando cambie tu situación: *«He contratado a una persona, actualiza mi perfil»*.

---

## Paso 6 · Sube tus facturas y gastos

Claude puede **buscar tus facturas en tu ordenador**, leerlas y registrarlas. Dile, por ejemplo:

> **Busca en Descargas las facturas de gastos de este trimestre y regístralas**

(O botón **+** → **Subir mis facturas de gastos desde una carpeta**.)

1. Claude busca los PDF y fotos de tickets en la carpeta (Descargas, Escritorio, Documentos o la que digas).
2. Los lee y te enseña una **tabla**: proveedor, fecha, base, IVA y categoría que propone.
3. Revisa y dile **«sí»** (o corrige lo que haga falta: *«la de Amazon es personal, quítala»*).
4. Las registra **con el PDF adjunto**, sin que tengas que subir nada a mano.

Lo mismo con tus **facturas emitidas**: *«Hazle una factura a Acme de 40 horas a 45 €»*. Claude te pregunta antes de **emitir** (una factura emitida ya no se puede borrar, solo rectificar).

Lo que Claude descarga (PDF de facturas, ficheros de la AEAT, copias) lo guarda en **Documentos → Gestión Autónomos**.

---

## El día a día: avisos y qué pedirle a Claude

**No tienes que acordarte de nada.** La aplicación arranca sola al encender el ordenador, se **actualiza sola** y te avisa:

1. **Al encender el ordenador se abre sola en tu navegador** (en unos segundos, o unos minutos si justo se está actualizando). Inicias sesión con tu contraseña y el código del móvil y ves en Inicio lo que te toca. Si prefieres que no se abra, dile a Claude *«no abras la app al encender el ordenador»* (y *«vuelve a abrirla al encender»* para recuperarlo).
2. **Aviso del ordenador**: cada día a partir de las **9:00** (o al encenderlo, si es más tarde) te salta un **aviso** con lo que vence en los próximos 2 días. Por ejemplo: *«El 303 del 4T vence el 30 de enero»*. **Púlsalo y se abre la app** en tu navegador, en la pantalla de Inicio con lo que te toca.
   - **Windows**: es una notificación normal (abajo a la derecha); haz clic en ella.
   - **Mac**: es una ventanita con el botón **Abrir la app** (o **Más tarde**).
   - **Linux**: notificación con el botón **Abrir la app**.
3. **Al abrir Claude**: en cada conversación nueva, Claude revisa tus avisos y **te propone hacerlo él**:

   > *Claude:* Tienes el **303 y el 130 del 4.º trimestre**, que vencen **pasado mañana**. Me faltan 3 facturas de gastos de diciembre que veo en tu carpeta de Descargas. **¿Quieres que las suba y te prepare los dos modelos para presentarlos?**

Cosas que le puedes pedir:

| Quieres… | Dile a Claude |
|---|---|
| Saber qué te toca | *«¿Qué tengo pendiente?»* |
| Subir gastos | *«Sube las facturas que tengo en el Escritorio»* |
| Facturar | *«Factura a Acme 1.200 € más IVA por el proyecto web»* |
| Cobros | *«¿Qué facturas tengo sin cobrar? La A-12 me la han pagado hoy»* |
| Presentar un modelo | *«Presenta el 303 del cuarto trimestre»* |
| Ver la aplicación | *«Ábreme la aplicación en los modelos»* |
| Cambiar los avisos | *«Avísame 5 días antes»* |
| Copia de seguridad | *«Haz una copia de seguridad»* |
| Todos tus datos | *«Exporta todos mis datos»* |
| Has perdido el móvil del 2FA | *«He perdido el móvil, restablece mi doble factor»* (te pedirá que escribas **RESTABLECER**) |

En el botón **+** → **Gestión Autónomos** tienes atajos: **Empezar**, **Revisar mis avisos y plazos**, **Presentar un modelo en la AEAT** y **Subir mis facturas de gastos desde una carpeta**.

---

## Presentar un modelo en la AEAT con Claude

Claude **prepara todo** y te **acompaña en la Sede electrónica** de la Agencia Tributaria. **Tú haces dos cosas que nadie puede hacer por ti: identificarte y dar el «sí» final.**

### Paso a paso

1. **Pídelo** (o acepta cuando te lo proponga un aviso):

   > **Presenta el 303 del cuarto trimestre**

2. **Repasáis juntos el trimestre.** Claude comprueba contigo que estén todas las facturas y gastos y, si falta alguno, te ofrece buscarlo en tus carpetas.

3. **Claude prepara la presentación**:
   - calcula el modelo y te enseña el **resultado** (*«Te sale a ingresar 842,30 €»*) y las **casillas** importantes;
   - **guarda el fichero oficial** para importar en la Sede en **Documentos → Gestión Autónomos → AEAT → 2026 4T** (y te abre la carpeta).

4. **Elige cómo lo hacéis.** Claude te pregunta:

   | Forma | Cómo funciona | Qué necesitas |
   |---|---|---|
   | **Guiada** | Claude **abre la Sede en tu navegador** y te dice en cada pantalla dónde hacer clic, qué fichero elegir y qué comprobar. Tú haces los clics. | Nada más |
   | **Con el navegador de Claude** | Tú entras en la Sede y **Claude hace los clics por ti** en tu navegador (importar el fichero, validar, revisar). | La extensión **Claude in Chrome** instalada en Google Chrome |

5. **Te identificas tú** en la Sede con **Cl@ve, certificado o DNIe**. Claude **se para** y espera a que le digas *«ya estoy dentro»*. **Nunca escribe tus claves, ni tu PIN, ni elige tu certificado.**

6. **Importar y validar.** En el formulario del modelo: **Importar** → eliges el fichero de la carpeta del paso 3 → **Validar declaración**. Claude comprueba que el **NIF, el ejercicio y el periodo** son los tuyos y que las **casillas coinciden** con las calculadas. Si algo no cuadra o la AEAT da un error, **para y te lo explica**: no cambia importes por su cuenta.

7. **La forma de pago la eliges tú** (domiciliación, NRC del banco…). Claude te explica las opciones, pero no elige ni paga.

8. **El «sí» final.** Antes de **Firmar y enviar**, Claude te enseña un **resumen** (modelo, periodo, resultado y forma de pago) y te pregunta. Solo con tu **«sí»** explícito se marca **Conforme** y se envía.

9. **El justificante.** Descarga el **PDF del justificante** que te da la Sede. Claude lo guarda en la aplicación con el modelo marcado como **presentado** (con su código CSV).

> **Lo que Claude nunca hace:** escribir tus contraseñas o claves, elegir tu certificado, pagar, cambiar importes sin decírtelo ni enviar nada sin tu «sí».

---

## Instalarla desde Claude, sin terminal

Es la alternativa al Paso 2 si prefieres no usar la terminal. **Elige una de las dos**: con las dos, las herramientas salen repetidas en Claude.

1. Descarga la extensión [`gestion-autonomos.mcpb`](https://github.com/myhousevpn/gestion-autonomos/raw/main/local/dist/gestion-autonomos.mcpb).
2. En Claude Desktop abre **Configuración → Extensiones → Configuración avanzada → Instalar extensión…** y elige el fichero. En las versiones recientes, *Extensiones* está dentro de **Configuración → Aplicación de escritorio**, en **Gestionar**.
3. Deja las opciones como están y comprueba que la extensión queda **activada**.
4. En una conversación nueva, escribe **«Instala Gestión Autónomos»**. Claude revisa tu ordenador, te dice qué va a instalar y te pide tu nombre y tu e-mail. **No le digas la contraseña**: la escribes tú en la web.
5. Responde **«sí»** y acepta los permisos que pidan Claude y tu sistema.
6. Cuando termine, se abre el navegador. Sigue con el [Paso 4](#paso-4--crea-tu-cuenta-en-la-web-con-doble-factor).

---

## Linux y Claude Code

**Instalar en Linux.** Necesitas git (`sudo apt install git`) y la misma línea que en Mac:

```bash
curl -fsSL https://raw.githubusercontent.com/myhousevpn/gestion-autonomos/main/local/instalar.sh -o /tmp/instalar-ga.sh && bash /tmp/instalar-ga.sh
```

**Claude Desktop en Linux** está en beta para Ubuntu y Debian. Si ya lo tienes instalado, el instalador lo conecta: ciérralo del todo y ábrelo. Si lo instalas después, repite la línea.

**Claude Code** (en Mac o Linux) se conecta con este comando:

```bash
claude mcp add --scope user gestion-autonomos -- ~/gestion-autonomos/.venv/bin/python ~/gestion-autonomos/local/mcp_local.py
```

En Windows, en PowerShell:

```powershell
claude mcp add --scope user gestion-autonomos -- "$HOME\gestion-autonomos\.venv\Scripts\python.exe" "$HOME\gestion-autonomos\local\mcp_local.py"
```

Después abre `claude` y escribe *«Empieza con Gestión Autónomos»*.

---

## Conectar Claude a mano

Solo si la conexión automática no ha funcionado. Primero prueba este comando, que la vuelve a poner:

```bash
# Mac y Linux
~/gestion-autonomos/.venv/bin/python ~/gestion-autonomos/local/gestor.py claude-desktop
```

```powershell
# Windows (PowerShell)
& "$HOME\gestion-autonomos\.venv\Scripts\python.exe" "$HOME\gestion-autonomos\local\gestor.py" claude-desktop
```

Cierra Claude Desktop del todo y ábrelo. Si sigue sin salir:

1. En Claude Desktop abre **Configuración → Desarrollador → Editar configuración**. Se abre la carpeta con el fichero `claude_desktop_config.json`.
2. Ábrelo con un editor de texto y añade esto, cambiando `TU_USUARIO`. Si ya hay otros servidores en `mcpServers`, añade solo la parte de `gestion-autonomos`, separada por una coma.

   **Mac**

   ```json
   {
     "mcpServers": {
       "gestion-autonomos": {
         "command": "/Users/TU_USUARIO/gestion-autonomos/.venv/bin/python",
         "args": ["/Users/TU_USUARIO/gestion-autonomos/local/mcp_local.py"]
       }
     }
   }
   ```

   **Windows** (con las barras dobles, tal cual)

   ```json
   {
     "mcpServers": {
       "gestion-autonomos": {
         "command": "C:\\Users\\TU_USUARIO\\gestion-autonomos\\.venv\\Scripts\\python.exe",
         "args": ["C:\\Users\\TU_USUARIO\\gestion-autonomos\\local\\mcp_local.py"]
       }
     }
   }
   ```

3. Guarda, cierra Claude Desktop del todo y ábrelo.

---

## Problemas frecuentes

| Qué pasa | Qué hacer |
|---|---|
| Claude no conoce la aplicación | Cierra Claude Desktop **del todo** (Paso 3) y ábrelo. Si sigue igual, vuelve a pegar la línea de instalación o [conéctalo a mano](#conectar-claude-a-mano). |
| Funcionaba y ha dejado de salir en Claude | A veces Claude Desktop reescribe su configuración y borra la conexión. La aplicación la repone sola en una hora como mucho: después, cierra y abre Claude. |
| La instalación se cortó o dio un error | Vuelve a pegar la línea. Si se repite, mira el final de `.gestion-autonomos/logs/instalacion.log`, en la carpeta de tu usuario. |
| *«No se pudo descargar la aplicación»* | Revisa tu conexión. En redes de empresa, un cortafuegos puede bloquear GitHub. |
| **Windows**: *«irm no se reconoce como un comando»* | Estás en el «Símbolo del sistema». Abre **PowerShell** y pega allí la línea. |
| La línea da un error nada más pegarla | Seguramente se ha copiado a medias. Copia la línea entera, sin saltos, con el botón de copiar de GitHub. |
| Las herramientas salen repetidas en Claude | Has instalado también la extensión. Desactívala en **Configuración → Extensiones**. |
| *«El puerto lo usa otra aplicación»* | Repite la instalación con otro puerto. **Mac**: escribe `export GA_PUERTO=8720`, pulsa Intro y pega la línea. **Windows**: lo mismo con `$env:GA_PUERTO = "8720"`. |
| La web no abre | Dile a Claude *«Ábreme la aplicación»*: la arranca si hace falta. |
| No te llegan los avisos | **Windows**: Configuración → Sistema → Notificaciones → activa **Windows PowerShell**. **Mac**: el aviso es una ventanita y no necesita permisos; comprueba que el ordenador estaba encendido a esa hora. Aunque no salgan, Claude te avisa al abrirlo. |
| He perdido el móvil del doble factor | Entra con un **código de recuperación**, o dile a Claude *«restablece mi doble factor»*. |
| Una actualización falló | No pasa nada: sigues con la versión anterior y se reintenta sola. Pregúntale a Claude *«¿Cómo está la instalación?»*. |

---

## Desinstalar

**Mac y Linux** (Terminal):

```bash
~/gestion-autonomos/.venv/bin/python ~/gestion-autonomos/local/gestor.py desinstalar
```

**Windows** (PowerShell):

```powershell
& "$HOME\gestion-autonomos\.venv\Scripts\python.exe" "$HOME\gestion-autonomos\local\gestor.py" desinstalar
```

Quita el arranque automático y la conexión con Claude Desktop, pero **no borra tus datos**. Si usaste la extensión, quítala también en **Configuración → Extensiones**.

Para borrarlo todo, elimina después las carpetas `gestion-autonomos` y `.gestion-autonomos` de tu usuario. **La primera contiene tus facturas y documentos**: guarda antes una copia, porque tienes que conservarlos durante los plazos legales.
