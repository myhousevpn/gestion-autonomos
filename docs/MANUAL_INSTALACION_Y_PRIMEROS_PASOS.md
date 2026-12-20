# Gestión Autónomos en tu ordenador con Claude Desktop

**Manual paso a paso: instalarla, crear tu cuenta, la primera conversación con Claude y cómo presentar tus modelos en la Agencia Tributaria (AEAT).**

Este manual es para ti si quieres tener la aplicación **en tu propio ordenador** y llevar tus impuestos hablando con Claude. No hace falta saber de informática: Claude hace la instalación y te dice en cada momento qué tienes que hacer tú (normalmente, solo aceptar alguna ventana).

> **Tiempo total:** unos 20-30 minutos la primera vez (15 de ellos, esperando).
> **Guía técnica** (carpetas, arranque automático, mantenimiento): [`INSTALACION_LOCAL.md`](INSTALACION_LOCAL.md).

---

## Índice

1. [Antes de empezar: qué necesitas](#1-antes-de-empezar-qué-necesitas)
2. [Paso 1 · Instala Claude Desktop](#paso-1--instala-claude-desktop)
3. [Paso 2 · Crea tu llave de acceso a GitHub (token)](#paso-2--crea-tu-llave-de-acceso-a-github-token)
4. [Paso 3 · Añade la extensión a Claude Desktop](#paso-3--añade-la-extensión-a-claude-desktop)
5. [Paso 4 · Pídele a Claude que lo instale](#paso-4--pídele-a-claude-que-lo-instale)
6. [Paso 5 · Crea tu cuenta en la web (con doble factor)](#paso-5--crea-tu-cuenta-en-la-web-con-doble-factor)
7. [Paso 6 · La entrevista con Claude: tu perfil fiscal](#paso-6--la-entrevista-con-claude-tu-perfil-fiscal)
8. [Paso 7 · Sube tus facturas y gastos](#paso-7--sube-tus-facturas-y-gastos)
9. [El día a día: avisos y qué pedirle a Claude](#el-día-a-día-avisos-y-qué-pedirle-a-claude)
10. [Presentar un modelo en la AEAT con Claude](#presentar-un-modelo-en-la-aeat-con-claude)
11. [Verifactu: tu certificado electrónico](#verifactu-tu-certificado-electrónico)
12. [Linux: con Claude Code](#linux-con-claude-code)
13. [Instalar sin la extensión (desde la terminal)](#instalar-sin-la-extensión-desde-la-terminal)
14. [Problemas frecuentes](#problemas-frecuentes)
15. [Desinstalar](#desinstalar)

---

## 1. Antes de empezar: qué necesitas

| Necesitas | Detalle |
|---|---|
| **Un ordenador** | **Windows 10 u 11**, o **macOS** (Mac). En **Linux** también funciona, pero con Claude Code en lugar de Claude Desktop (apartado 11). |
| **Una cuenta de Claude** | La de [claude.ai](https://claude.ai). |
| **Una llave (token) de GitHub de solo lectura** | El repositorio de la aplicación es privado. Si el repositorio es tuyo, la creas tú (Paso 2); si no, te la da su propietario. |
| **Tu móvil** con una app de autenticación | Google Authenticator, Microsoft Authenticator, Authy o 1Password (gratis). Sirve para el doble factor de seguridad. |
| **Conexión a Internet** | Para descargar la aplicación y lo que necesita. |
| **Para presentar en la AEAT** | Tu forma habitual de identificarte en la Sede: **Cl@ve**, **certificado digital** o **DNIe**. |

No necesitas permisos de administrador: todo se instala para tu usuario. Si a tu ordenador le falta algo (git o Python), la instalación lo pone y **Windows o macOS te pedirán permiso una vez**.

---

## Paso 1 · Instala Claude Desktop

1. Entra en **[claude.ai/download](https://claude.ai/download)** y descarga Claude para tu sistema (Windows o Mac).
2. Instálalo como cualquier programa:
   - **Windows**: abre el fichero descargado y sigue los pasos.
   - **Mac**: abre el `.dmg` y arrastra **Claude** a la carpeta **Aplicaciones**.
3. Abre Claude e **inicia sesión** con tu cuenta.

---

## Paso 2 · Crea tu llave de acceso a GitHub (token)

La aplicación se descarga (y se actualiza sola) desde un repositorio privado de GitHub. Para ello necesita una **llave de solo lectura**: solo sirve para descargar, no puede cambiar nada.

> **¿El repositorio no es tuyo?** GitHub solo deja crear este tipo de llave al **propietario del repositorio** (o a los miembros de su organización). Pídele que la cree con estos mismos pasos y que te la pase por un canal privado; luego salta al Paso 3.

1. Entra en **[github.com](https://github.com)** con tu cuenta.
2. Arriba a la derecha, pulsa tu **foto** → **Settings**.
3. Abajo del todo en el menú de la izquierda: **Developer settings**.
4. **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
5. Rellena:
   - **Token name**: `Gestión Autónomos en mi ordenador`.
   - **Expiration**: la que prefieras (por ejemplo, 1 año). Cuando caduque, crea otro y cámbialo en la extensión (Paso 3).
   - **Resource owner**: tu usuario (el propietario del repositorio).
   - **Repository access** → **Only select repositories** → elige **gestion-autonomos**.
   - **Permissions** → **Repository permissions** → **Contents** → **Read-only**. No actives nada más.
6. Pulsa **Generate token** y **copia** el texto que aparece (empieza por `github_pat_…`). **Solo se ve una vez**: pégalo en el paso siguiente ahora mismo.

> 🔒 Este token se guarda en tu ordenador, protegido, y solo se usa para descargar actualizaciones. No lo pegues nunca en el chat de Claude.

---

## Paso 3 · Añade la extensión a Claude Desktop

1. **Descarga la extensión** `gestion-autonomos.mcpb`: te la da quien te ofreció la aplicación, o descárgala de GitHub (estando identificado): repositorio **gestion-autonomos** → carpeta **`local/dist`** → **`gestion-autonomos.mcpb`** → botón de **descarga** (*Download raw file*).
2. **Haz doble clic** en el fichero. Se abre Claude Desktop con la ficha de la extensión **«Gestión Autónomos (en tu ordenador)»**. Pulsa **Instalar**.
   - Si el doble clic no abre Claude: en Claude Desktop ve a **Configuración → Extensiones → Configuración avanzada → Instalar extensión…** y elige el fichero.
3. **Pon el token**: en la configuración de la extensión, en **«Token de GitHub (solo lectura)»**, pega el token del Paso 2 y guarda.
4. **El resto de opciones déjalas como están** salvo que sepas lo que haces:

| Opción | Para qué es | Valor normal |
|---|---|---|
| Carpeta de la aplicación | Dónde se instala (y donde quedan tus datos) | `gestion-autonomos` en tu carpeta personal |
| Puerto de la web local | La dirección de la web: `http://127.0.0.1:8710` | 8710 |
| Días de antelación de los avisos | Cuántos días antes de un plazo te avisa | 2 |
| URL / token del MCP en la nube | Solo si usas la app en un servidor (PythonAnywhere) | vacío |

5. Comprueba que la extensión está **activada** (el interruptor encendido).

> Los nombres exactos de los menús pueden cambiar un poco entre versiones de Claude Desktop.

---

## Paso 4 · Pídele a Claude que lo instale

1. Abre una **conversación nueva** en Claude Desktop y escribe:

   > **Instala Gestión Autónomos**

   (O usa el botón **+** de la caja de texto → **Gestión Autónomos** → **Instalar Gestión Autónomos en este ordenador**.)

2. Claude **comprueba tu ordenador** y te cuenta qué va a instalar. Por ejemplo:

   > *Claude:* He revisado tu equipo: tienes Windows 11, falta Python y git está instalado. Voy a instalar Python 3.12 solo para tu usuario, descargar la aplicación en `C:\Users\Ana\gestion-autonomos`, preparar la web local en http://127.0.0.1:8710 y dejarla configurada para que arranque sola al encender el ordenador, se actualice y te avise de los plazos. **¿Me dices tu nombre y tu e-mail** para dejarte preparada el alta de tu cuenta? ¿Empiezo?

3. **Respóndele** con tu nombre, tu e-mail y **«sí»**. (El e-mail será tu usuario para entrar en la web; la contraseña **no** se la digas: la escribirás tú en la web.)

4. **Claude puede pedir permiso para usar sus herramientas** («¿Permitir que Gestión Autónomos use…?»). Pulsa **Permitir** (o *Permitir siempre* para esta conversación).

5. **Si el sistema te pide algo, acéptalo.** Es lo único que tienes que hacer:

   | Sistema | Qué puede aparecer | Qué haces |
   |---|---|---|
   | **Windows** | *«¿Quieres permitir que esta aplicación haga cambios en el dispositivo?»* (al instalar git o Python con *winget*) | **Sí** |
   | **macOS** | *«El comando git requiere las herramientas de desarrollo para la línea de comandos»* | **Instalar** y acepta la licencia (tarda unos minutos) |
   | **Linux** | Nada; si falta git, Claude te dirá que lo instales (`sudo apt install git`) | — |

6. **Espera.** Claude te va contando cómo va (*«Instalando dependencias, 2 de 4 minutos…»*). La primera vez tarda **entre 3 y 6 minutos**. Puedes seguir usando el ordenador.

7. Al terminar, **se abre tu navegador** en la página de alta de la cuenta, con tu nombre y tu e-mail ya escritos. Sigue con el Paso 5.

> Si las herramientas de la aplicación no aparecen en Claude al terminar, **cierra Claude Desktop del todo y vuelve a abrirlo**.
>
> Si se interrumpe (se apaga el ordenador, se cierra Claude…), no pasa nada: dile otra vez *«Instala Gestión Autónomos»*. Es seguro repetirlo y no borra nada.

---

## Paso 5 · Crea tu cuenta en la web (con doble factor)

Todo esto lo haces **tú en el navegador**. Claude te espera.

1. **Alta de la cuenta** (`http://127.0.0.1:8710/setup`):
   - Comprueba tu **nombre** y tu **e-mail**.
   - Escribe una **contraseña** dos veces: **mínimo 12 caracteres, con mayúsculas, minúsculas y al menos un número**. Apúntala en un lugar seguro.
   - Pulsa **Crear mi cuenta**.
2. **Inicia sesión** con tu e-mail y tu contraseña → **Continuar**.
3. **Activa el doble factor** (pantalla *«Activa el doble factor»*):
   - En el móvil, abre tu app de autenticación, pulsa **«+»** y **escanea el código QR** de la pantalla.
   - Escribe el **código de 6 cifras** que te da la app → **Verificar y activar**.
4. **Guarda tus códigos de recuperación** (pantalla *«Guarda tus códigos de recuperación»*): pulsa **Copiar** o **Imprimir** y guárdalos fuera del ordenador. Sirven para entrar si pierdes el móvil. Marca *«He guardado mis códigos en un lugar seguro»* → **Entrar en la aplicación**.
5. Vuelve a Claude y escribe: **«Ya está»**.

> La web solo funciona **en tu ordenador** (no se puede abrir desde otro equipo ni desde Internet) y tus datos se quedan en él.

---

## Paso 6 · La entrevista con Claude: tu perfil fiscal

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

## Paso 7 · Sube tus facturas y gastos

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

## Verifactu: tu certificado electrónico

Verifactu (el sistema de la AEAT para las facturas) será obligatorio para los autónomos desde el **6 de octubre de 2028**; puedes activarlo antes si quieres. Si lo activas, la app envía cada factura a la AEAT ella sola, y para eso necesita tu **certificado electrónico** en un fichero `.pfx` o `.p12`.

1. Dile a Claude: *«Configura mi certificado de Verifactu»*.
2. Claude te abre una página de la app en el navegador. Ahí:
   - pulsa **Elegir archivo** y selecciona tu certificado;
   - escribe **la contraseña del certificado en esa página** (no en el chat: Claude no la ve ni la necesita);
   - pulsa **Comprobar y guardar**.
3. La app comprueba que todo está bien y te dice a nombre de quién está y cuándo caduca. Si algo falla (contraseña incorrecta, certificado caducado, sin clave privada) te lo explica en la misma página.
4. Vuelve a Claude y dile *«ya está»*: comprobará el estado con `certificado_verifactu`.

> **¿No tienes el fichero?** Si tu certificado está instalado en el navegador o en Windows, expórtalo marcando **«Exportar la clave privada»** y ponle una contraseña.

Desde entonces no tienes que hacer nada más: cada factura se envía sola. Si alguna sale rechazada, Claude te lo dirá al revisar tus avisos (o pregúntale *«¿cómo va Verifactu?»*) y te propondrá cómo corregirla. Te avisará también 30 días antes de que caduque el certificado.

---

## Linux: con Claude Code

Claude Desktop no tiene versión oficial para Linux, pero la aplicación funciona igual (web local, actualizaciones y avisos). Para hablar con Claude:

1. Instala la aplicación desde la terminal (apartado 12).
2. Instala [Claude Code](https://claude.com/claude-code) y conecta el servidor local:

   ```bash
   claude mcp add gestion-autonomos -- ~/gestion-autonomos/.venv/bin/python ~/gestion-autonomos/local/mcp_local.py
   ```

3. Abre `claude` y escribe *«Empieza con Gestión Autónomos»*. El resto, igual que en este manual.

---

## Instalar sin la extensión (desde la terminal)

Si prefieres no usar la extensión, descarga el instalador de GitHub (identificado en la web): carpeta **`local`** → **`instalar.ps1`** (Windows) o **`instalar.sh`** (Mac y Linux).

**Windows** (PowerShell, sin ser administrador), desde la carpeta donde lo descargaste:

```powershell
powershell -ExecutionPolicy Bypass -File instalar.ps1
```

**Mac o Linux** (Terminal):

```bash
bash instalar.sh
```

Te pide el **token de GitHub** (no se ve al escribirlo), instala lo que falte, añade la aplicación a Claude Desktop y abre el navegador para crear la cuenta. Después **cierra y abre Claude Desktop** y sigue desde el **Paso 6**.

---

## Problemas frecuentes

| Qué pasa | Qué hacer |
|---|---|
| *«No se pudo descargar el repositorio»* | Falta el token o no tiene acceso: revisa el Paso 2 (solo el repositorio **gestion-autonomos**, *Contents: Read-only*) y que tu cuenta de GitHub tenga permiso. |
| Las herramientas de la app no salen en Claude | Cierra Claude Desktop del todo (también del icono junto al reloj) y ábrelo otra vez. |
| La instalación se cortó | Dile otra vez *«Instala Gestión Autónomos»*. Es seguro repetirlo. |
| La web no abre | Dile a Claude *«Ábreme la aplicación»*: la arranca si hace falta. |
| *«El puerto lo usa otra aplicación»* | Cambia *Puerto de la web local* en la extensión (por ejemplo, a 8720) y dile a Claude *«Instala Gestión Autónomos»* otra vez: repara la instalación con el puerto nuevo. |
| No te llegan los avisos | **Windows**: Configuración → Sistema → Notificaciones → activa **Windows PowerShell**. **Mac**: el aviso es una ventanita y no necesita permisos; comprueba que el ordenador estaba encendido a esa hora. Aunque no salgan, Claude te avisa al abrirlo. |
| He perdido el móvil del doble factor | Entra con un **código de recuperación**, o dile a Claude *«restablece mi doble factor»*. |
| El token de GitHub ha caducado | Crea uno nuevo (Paso 2) y cámbialo en la extensión (Paso 3). Las actualizaciones lo usan al volver a abrir Claude Desktop. |
| Una actualización falló | No pasa nada: sigues con la versión anterior y se reintenta sola. Pregúntale a Claude *«¿Cómo está la instalación?»*. |

---

## Desinstalar

En la terminal, dentro de la carpeta de la aplicación (o pídele a Claude que te guíe):

- **Windows**: `.venv\Scripts\python.exe local\gestor.py desinstalar`
- **Mac / Linux**: `.venv/bin/python local/gestor.py desinstalar`

Quita el arranque automático y la conexión con Claude Desktop, pero **no borra tus datos**. Para borrarlo todo, elimina después la carpeta de la aplicación (`gestion-autonomos`) y la carpeta `.gestion-autonomos` de tu carpeta personal, y quita la extensión en Claude Desktop (**Configuración → Extensiones**).
