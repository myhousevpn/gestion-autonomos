# Manual de usuario — Gestión Autónomos

Versión 2.1 · diciembre de 2026

<!-- s0 -->
## 1. Introducción

Gestión Autónomos es una aplicación web para que un trabajador autónomo en España (o una pequeña sociedad: SL, SA, microempresa) lleve en un solo sitio su facturación, sus gastos, sus obligaciones con Hacienda y la documentación que las justifica. Funciona en el navegador del ordenador, la tableta o el móvil, y no hace falta instalar nada.

**Qué puedes hacer con ella**

- Preparar **presupuestos** y, cuando el cliente los acepta, convertirlos en factura con un clic.
- Emitir facturas legales (completas, simplificadas y rectificativas) con numeración correlativa y PDF con tu logo, y saber en todo momento cuáles están **cobradas** y cuáles no.
- Registrar los gastos y guardar la factura física (PDF o foto) de cada ingreso y gasto.
- Calcular los modelos de la AEAT (303, 390, 130, 131, 100, 111, 115, 180, 190, 347, 349 y 036) a partir de tus facturas y **descargar el fichero oficial** que la Sede Electrónica importa directamente.
- Si tienes una **sociedad**, estimar el **Impuesto sobre Sociedades (modelo 200)** y sus **pagos fraccionados (202)**, las retenciones de dividendos (123 y 193), la informativa de operaciones vinculadas (232) y tener en el calendario los plazos del **Registro Mercantil** (formular, legalizar libros, aprobar y depositar cuentas).
- Descargar los **libros registro** de IVA e IRPF en el formato común de la AEAT.
- Apuntar **todos tus gastos**, personales o de trabajo, con la etiqueta **deducible / no deducible** (la puede poner tu asistente de IA).
- Llevar tus **cuotas de autónomo**: previstas, pagadas, regularización estimada y trámites con la Seguridad Social.
- Calcular lo que declaras en la Renta por los **inmuebles que alquilas**, con los gastos deducibles, la amortización y la reducción por alquiler de vivienda.
- Ver un calendario con tus plazos y recibir avisos por e-mail.
- Analizar ingresos y gastos con paneles y llegar con un clic hasta la factura original.
- Activar **Verifactu** (registros encadenados con huella SHA-256 y código QR) con un solo botón.
- Si tienes **trabajadores**: contratos, nóminas con las bases y tipos oficiales y el algoritmo de retenciones de la AEAT, recibo de salarios en PDF, seguros sociales, registro de jornada, finiquitos y certificado de retenciones; el 111, el 190 y la contabilidad salen solos.
- Si tributas en el **País Vasco** o **Navarra**: TicketBAI (fichero firmado, encadenado y con QR en cada factura), modelos y plazos de tu Hacienda Foral y pago fraccionado foral.
- Consultar en **Fuentes oficiales** la norma o el documento oficial de donde sale cada regla, importe o formato que usa la app.
- Llevar **toda la aplicación desde un asistente de IA** (Claude, Grok, ChatGPT u otro cliente compatible) mediante el servidor **MCP** integrado, sin abrir la web si no quieres.

**Cómo leer este manual**

Cada capítulo describe un flujo completo, de principio a fin, con los pasos numerados. Los nombres de menús y botones aparecen **en negrita**, tal como los verás en pantalla. Las notas «Importante» señalan obligaciones legales o acciones que no se pueden deshacer. Este mismo manual está disponible dentro de la aplicación, en **Manual de usuario**.

**Menú principal**

| Sección | Qué contiene |
|---|---|
| Inicio | Resumen del trimestre, próximos vencimientos y accesos rápidos |
| Facturas | Facturas emitidas y recibidas, cobradas y pendientes |
| Presupuestos | Presupuestos a clientes y su paso a factura |
| Clientes y proveedores | Tus contactos con sus datos fiscales |
| Documentos | Todos los PDF e imágenes que has subido |
| Verifactu | Registros de facturación (solo si lo has activado) |
| Modelos AEAT (e IGIC/IPSI) | Cálculo, ficheros oficiales y estado de cada modelo; libros registro. En Canarias, Ceuta y Melilla también el IGIC (420, 425) o el IPSI |
| Bienes en el extranjero | Cuentas, valores, seguros, inmuebles y criptomonedas fuera de España: te dice si tienes que presentar el 720 o el 721 y con qué datos |
| Mi perfil y obligaciones | Tu bio fiscal y los modelos que debes presentar, con el motivo |
| Mis gastos | Todos tus gastos con su etiqueta fiscal, gráficos y guía de deducibilidad |
| Seguridad Social | Cuotas de autónomo, pagos, regularización estimada y tabla de cotización |
| Personal y nóminas | Trabajadores, contratos, nóminas, seguros sociales, registro de jornada, finiquitos y trámites laborales |
| Hacienda Foral | Solo si tributas en el País Vasco o Navarra: TicketBAI, registro encadenado, modelos y plazos forales |
| Trámites | Lo que te toca hacer, explicado fácil, con el botón a la web oficial donde se hace |
| Inmuebles en alquiler | Pisos, locales y garajes que alquilas: valor catastral, precio de adquisición, contratos, histórico de inquilinos y precios, ingresos, gastos y ficha para la Renta |
| Inquilinos | Quién te alquila y quién te alquiló: contacto, contratos y rentas pagadas |
| Mis sociedades | Tus sociedades y comunidades de bienes, cada una con sus datos separados, dentro de tu misma cuenta |
| Contabilidad | Libro diario, mayor, sumas y saldos, balance y pérdidas y ganancias con el PGC de pymes; IVA, amortización, impuesto y cierre |
| Calendario | Plazos de presentación |
| Ayuda | Guía de obligaciones fiscales por comunidad autónoma |
| Fuentes oficiales | Repositorio de normas y documentos oficiales (BOE, AEAT, Seguridad Social, SEPE, Haciendas Forales) con su enlace y qué toma la app de cada uno |
| Manual de usuario | Este manual, siempre a mano dentro de la aplicación |
| Dashboards | Gráficos de ingresos y gastos |
| Ajustes | Perfil fiscal, apariencia, series, Verifactu, seguridad e integración IA |
| Usuarios | Gestión de usuarios y auditoría (solo administradores) |

En el móvil, el menú se abre con el botón ☰ de la esquina superior izquierda. Todas las pantallas se adaptan al ancho del móvil (desde 320 px), la tableta y el ordenador: las listas largas se muestran como fichas, las tablas con muchas columnas se desplazan dentro de su recuadro y las pestañas de cada sección se deslizan con el dedo.

> **Importante.** La aplicación calcula y prepara; la responsabilidad de lo que se presenta ante la AEAT, las Haciendas Forales y la Seguridad Social es tuya. Está pensada para que puedas llevarlo todo tú: cada cálculo enseña sus pasos y su fuente oficial. Revisa siempre las casillas antes de presentar y, en los casos que la app marca como «revisa» (convenios colectivos, despidos de contratos anteriores a 2012, tablas forales…), comprueba la norma enlazada.

<!-- s1 -->
## 2. Primeros pasos: acceso y seguridad

### 2.1 Crear el primer administrador (solo la primera vez)

Cuando la aplicación se instala por primera vez no tiene usuarios.

1. Abre la dirección de la aplicación. Se mostrará la pantalla de bienvenida para crear el primer usuario.
2. Escribe tu nombre, tu e-mail y una contraseña segura (mínimo 12 caracteres, con mayúsculas, minúsculas y al menos un número).
3. Pulsa **Crear administrador**. Esta pantalla deja de estar disponible en cuanto existe un usuario.

**En la instalación en tu ordenador** (apartado 10.5) la pantalla se abre sola al terminar de instalar, con tu nombre y tu e-mail ya escritos: pones la contraseña y pulsas **Crear mi cuenta**. Como la app es solo tuya, no hay condiciones de un proveedor que aceptar.

Los demás usuarios los crea un administrador desde **Usuarios** (capítulo 11).

### 2.2 Configurar la verificación en dos pasos (2FA)

El segundo factor es obligatorio para todos los usuarios. Necesitas una aplicación de autenticación en el móvil: Google Authenticator, Microsoft Authenticator, Authy, 1Password, Bitwarden o similar.

1. Inicia sesión con tu e-mail y contraseña.
2. La aplicación te lleva a la pantalla **Activa el doble factor**, que muestra un código QR.
3. En tu app de autenticación, pulsa «Añadir cuenta» y escanea el QR. Si no puedes escanearlo, escribe a mano la clave que aparece debajo.
4. Introduce el código de 6 dígitos que muestra la app y pulsa **Verificar y activar**.
5. Se muestran **10 códigos de recuperación**. Guárdalos en un lugar seguro (gestor de contraseñas o papel). Cada código sirve **una sola vez** y es la única forma de entrar si pierdes el móvil.
6. Marca la casilla **He guardado mis códigos en un lugar seguro** y pulsa **Entrar en la aplicación**.

Si un administrador te ha creado la cuenta con una contraseña temporal, la aplicación te pedirá cambiarla antes de continuar.

### 2.3 Iniciar sesión cada día

Al abrir la dirección de la aplicación verás la **portada**: qué hace la app, cómo funciona, el asistente de IA y la seguridad. Pulsa **Iniciar sesión** (arriba a la derecha o en el centro). Si aún no tienes cuenta, pídesela al administrador.

1. Escribe tu e-mail y contraseña y pulsa **Continuar**.
2. Introduce el código de 6 dígitos de tu app de autenticación y pulsa **Entrar**.
3. Si no tienes el móvil, pulsa **¿Has perdido el móvil? Usa un código de recuperación** y escribe uno de los que guardaste.

Medidas de protección que debes conocer:

- Cada código de 6 dígitos solo se acepta una vez. Si te da error, espera al siguiente (cambian cada 30 segundos).
- Tras **8 intentos fallidos** la cuenta se bloquea **15 minutos**.
- La sesión caduca tras un tiempo sin actividad. Pulsa **Cerrar sesión** al terminar si usas un ordenador compartido.

### 2.4 Gestionar tu seguridad

En **Ajustes → Seguridad** puedes:

- **Cambiar contraseña**: pide la contraseña actual y la nueva.
- **Generar nuevos** códigos de recuperación: los anteriores dejan de valer.
- **Reconfigurar 2FA**: por ejemplo, al cambiar de móvil. Pide tu contraseña y un código válido del dispositivo actual; al volver a entrar configurarás el nuevo móvil.
- **Exportar mis datos**: ver el capítulo 11.

Si has perdido el móvil y los códigos de recuperación, pide a un administrador que **restablezca tu 2FA**.

<!-- s2 -->
## 3. Configuración inicial

> **Lo que te toca.** La pantalla de **Inicio** empieza siempre por una lista de tareas pendientes, ordenadas por urgencia: modelos que vencen en los próximos días, nóminas por calcular o confirmar, seguros sociales que se cargan pronto, altas y comunicaciones de contratos, contratos que terminan, facturas vencidas, gastos sin clasificar y ficheros TicketBAI. Cada tarea es un enlace a la pantalla donde se resuelve. Si no hay nada, verás «Estás al día». Tu asistente de IA ve la misma lista con `panel_inicio`.

Dedica diez minutos a este capítulo antes de emitir la primera factura: los datos del perfil aparecen en tus facturas y en los ficheros de la AEAT.

### 3.0 Mi perfil y obligaciones: tu bio fiscal

Es lo primero que conviene rellenar. En **Mi perfil y obligaciones** cuentas quién eres y, si eres autónomo, a qué te dedicas. Con eso la app decide qué modelos tienes que presentar, los pone en el calendario y te explica cada uno.

1. Elige tu situación: **autónomo persona física**, **empresa** (la app lleva los impuestos de una sociedad: SL, SA, cooperativa…; apartado 3.0.1), **autónomo societario** (administrador o socio de una sociedad; aquí llevas lo tuyo como persona física) o **no soy autónomo** (indica si trabajas por cuenta ajena, eres pensionista, estás en desempleo…).
2. Escribe una **breve bio**: unas líneas sobre ti y lo que haces. Tu asistente de IA la lee para clasificar mejor tus gastos.
3. Si eres autónomo, describe tu actividad (a qué te dedicas, epígrafe del IAE, fecha de alta), el **tipo de actividad** (profesional, empresarial, comercio minorista o agraria), a quién facturas y cómo calculas el IRPF (estimación directa o módulos).
4. Responde **sí o no**: si te diste de alta hace menos de 3 años, si el 70 % de tus ingresos llevó retención el año pasado, si tu actividad está exenta de IVA, si tienes trabajadores, si pagas a profesionales con retención, si alquilas un local, si operas con la UE o fuera de ella y si algún cliente o proveedor supera 3.005,06 € al año.
5. Pulsa **Guardar y ver mis obligaciones**. A la derecha verás los modelos que te tocan, con su periodicidad y el motivo, y en «Lo que no te toca» los que no presentas y por qué. Si un cambio añade o quita modelos, la app te lo dice.

Ejemplos de lo que decide:

| Si… | Entonces |
|---|---|
| Eres profesional y al menos el 70 % de tus ingresos del año pasado llevó retención | No presentas el 130 |
| Tu actividad está exenta de IVA (sanidad, educación…) o estás en recargo de equivalencia | No presentas 303 ni 390 |
| Tributas por módulos | Presentas el 131 en vez del 130 |
| Alquilas un local | Presentas 115 y 180 |
| Tienes trabajadores o pagas a profesionales con retención | Presentas 111 y 190 |
| Operas con empresas de la UE | Alta en el ROI y modelo 349 |
| No eres autónomo, o eres autónomo societario | Como persona física, solo la Renta (y la cuota del RETA si eres societario) |
| Vives en Canarias, Ceuta o Melilla | IGIC o IPSI en vez del IVA |
| Eliges **Empresa** | 200, 202 (si toca), 303/390 y los de retenciones; nunca 130 ni Renta; Registro Mercantil e IAE |

Los indicadores de **Ajustes → Perfil fiscal** («Modelos que presento») se rellenan solos desde aquí; puedes ajustarlos a mano si tu asesor te indica otra cosa.

### 3.0.1 Empresa y microempresa: la sociedad

Lo normal es que tu cuenta seas tú y que la sociedad se añada en **Mis sociedades** (apartado 3.0.2): así llevas con el mismo usuario tu Renta y tu cuota de autónomo societario, y aparte los impuestos de la sociedad. También puedes elegir **Empresa** en tu propio perfil si la cuenta es solo para la sociedad. Lo que sigue se rellena en el perfil de la sociedad.

1. En **La actividad de la sociedad** indica a qué se dedica, el epígrafe del IAE y la **cifra de negocios del último ejercicio cerrado** (puedes escribir «300.000» o «300000»). Es el dato que decide los tipos del impuesto.
2. En **Tu sociedad** indica la forma jurídica, la fecha de constitución, el **primer año con beneficio** (si es reciente, aplica el 15 % de entidad de nueva creación), el activo total, la plantilla media y la **modalidad del pago fraccionado** (sobre la cuota o sobre la base).
3. Responde sí o no: si el último 200 salió con cuota a pagar, si retribuye al administrador, si reparte dividendos o paga intereses a socios, si tiene operaciones con socios o el grupo de más de 250.000 €, si es una entidad patrimonial y si su ejercicio no coincide con el año natural.
4. Pulsa **Guardar y ver mis obligaciones**.

**Tipos del Impuesto sobre Sociedades que aplica la app**

| Entidad (cifra de negocios del año anterior) | 2025 | 2026 | 2027 | 2028 | 2029 y siguientes |
|---|---|---|---|---|---|
| Microempresa (< 1 M€): primeros 50.000 € / resto | 21 % / 22 % | 19 % / 21 % | 17 % / 20 % | 17 % / 20 % | 17 % / 20 % |
| Reducida dimensión (< 10 M€) | 24 % | 23 % | 22 % | 21 % | 20 % |
| Resto | 25 % | 25 % | 25 % | 25 % | 25 % |
| Nueva creación (primer año con base positiva y el siguiente) | 15 % | 15 % | 15 % | 15 % | 15 % |

Las entidades patrimoniales no aplican los tipos reducidos (25 %). Fuente: Ley 27/2014, art. 29 y disposición transitoria 44.ª (Ley 7/2024).

**Qué obligaciones verás**

- **AEAT**: 036 (alta y cambios), 200 (anual, julio), 202 (abril, octubre y diciembre, si toca), 303 y 390, 111 y 190 (si paga al administrador, a trabajadores o a profesionales), 115 y 180 (local alquilado), 123 y 193 (dividendos o intereses), 347, 349 y 232. Con más de 6.010.121,04 € de facturación pasarías a gran empresa (liquidaciones mensuales y SII): la app te avisa.
- **Registro Mercantil** (SL y SA): legalizar los libros (hasta el 30 de abril), formular las cuentas (31 de marzo), aprobarlas en junta (30 de junio) y depositarlas (30 de julio). Con activo, cifra de negocios y plantilla la app te dice si puedes usar el PGC de microempresas, balance y cuenta de pérdidas y ganancias abreviados y si la auditoría es obligatoria.
- **IAE**: exenta si la cifra de negocios es inferior a 1 M€.
- **Seguridad Social**: la sociedad cotiza por sus trabajadores (Sistema RED); el administrador con control efectivo es autónomo societario a título personal.

> **Importante.** La contabilidad por partida doble se lleva en **Contabilidad** (apartado 6.9). El 200 se presenta con **Sociedades WEB**, copiando el balance y la cuenta de pérdidas y ganancias que te da la app con su número de casilla.

### 3.0.2 Varias sociedades y comunidades de bienes en la misma cuenta

Con un solo usuario puedes llevar tus cosas como persona y todas las sociedades (SL, SA, cooperativa…) y comunidades de bienes que quieras. Cada una tiene **por separado** su NIF, facturas y series, gastos, clientes, modelos, calendario, inmuebles, inquilinos, personal, contabilidad y Verifactu o TicketBAI.

1. Abre **Mis sociedades** y rellena **Añadir una sociedad o comunidad de bienes**: nombre, forma jurídica, NIF y comunidad autónoma.
2. La app pasa a trabajar con ella. Completa **Mi perfil y obligaciones** para saber qué modelos le tocan.
3. Para cambiar de una a otra usa el desplegable **Trabajas con**, arriba en el menú. El nombre de la sociedad activa se ve siempre en la cabecera.
4. En **Datos y socios** (o **Datos y comuneros**) registra a cada miembro con su NIF, su porcentaje y sus fechas de entrada y salida.

Si tienes varias pestañas abiertas no hay riesgo de mezclar datos: cada formulario se guarda en la sociedad con la que se abrió.

**Cómo tributa cada una**

| Forma | Impuesto sobre la renta | IVA y retenciones |
|---|---|---|
| SL, SA, cooperativa, sociedad civil **con** objeto mercantil | Impuesto sobre Sociedades (200 y 202) | Los presenta la sociedad |
| Comunidad de bienes, sociedad civil **sin** objeto mercantil, herencia yacente | No paga: reparte su renta entre los comuneros (**modelo 184**, en enero) y cada uno la declara | Los presenta la comunidad con su NIF |

**Si eres comunero.** Pon en la comunidad el mismo NIF que tienes en tu perfil. Tu parte de los ingresos, los gastos y las retenciones entra sola en tu 130 (si te toca) y en tu Renta. En los alquileres de vivienda, la comunidad atribuye el rendimiento sin la reducción y la aplica cada comunero en su Renta (art. 89 LIRPF). Si a mitad de año cambia un porcentaje, pon fecha de salida en la línea actual y añade otra: la app reparte por días. La comunidad no presenta el 184 si no tiene actividad económica y sus rentas no pasan de 3.000 € al año.

**Archivar o eliminar.** Archivar quita la sociedad del menú y conserva sus datos. Eliminarla solo es posible si no hay facturas, nóminas o registros que la ley obligue a guardar.

### 3.1 Perfil fiscal

**Ajustes → Perfil fiscal**

1. **NIF** y **Nombre completo o razón social**, tal como figuran en Hacienda.
2. **Apellidos** y **Nombre (de pila)** por separado. La AEAT exige en sus ficheros el formato «APELLIDO1 APELLIDO2 NOMBRE»; si los dejas vacíos, la aplicación intentará deducirlos del nombre completo.
3. **Domicilio fiscal**, **C.P.**, **Municipio**, **Provincia** y **Comunidad autónoma**. La comunidad determina particularidades como el IGIC en Canarias o las haciendas forales del País Vasco y Navarra.
4. **Fecha de alta** en el censo (modelo 036/037).
5. **IBAN**: aparece en tus facturas para el pago por transferencia y se usa para domiciliar los modelos o solicitar devoluciones.
6. **Epígrafe IAE** y **Clave de actividad** (A05 para profesionales; A03 para comercios y empresas). La clave se usa en el 303 del cuarto trimestre y en el 390.
7. **Régimen de IRPF** (estimación directa simplificada, normal u objetiva/módulos) y **Régimen de IVA** (general, recargo de equivalencia, etc.).
8. **Retención por defecto** (15 %) y el interruptor **Nuevo autónomo (7 %)** si estás en el año de inicio o en los dos siguientes.
9. **Rendimiento neto del año anterior**: si fue igual o inferior a 12.000 €, el modelo 130 aplicará la minoración de la casilla 13.
10. **Obligaciones**: activa los interruptores de los modelos que te correspondan (por ejemplo, 115 si alquilas un local; 111 si pagas a profesionales o tienes empleados; 349 si operas con la UE). El calendario y los avisos se basan en estos interruptores.
11. Pulsa **Guardar perfil**.

### 3.2 Apariencia y recordatorios

**Ajustes → Apariencia**

- **Logo**: PNG, JPG o WEBP de hasta 2 MB. Se muestra en el menú y en tus facturas.
- **Color de tus facturas y presupuestos**: el de las cabeceras y los totales del PDF. La estética de la aplicación (negro, amarillo y azul) es la misma para todos.
- **Pie de factura**: un texto libre que se imprime al pie de cada factura (por ejemplo, datos registrales).
- **Recordatorios por e-mail**: actívalos y elige con cuántos días de antelación quieres el primer aviso. También se avisa 3 días antes, 1 día antes y el último día. Para que lleguen, el administrador debe haber configurado el correo y la tarea programada diaria (ver README).

Pulsa **Guardar preferencias**.

### 3.3 Series de facturación

**Ajustes → Series**

La aplicación crea dos series: una ordinaria (por defecto) y una de **rectificativas**, porque la ley exige numerar las rectificativas en una serie propia. Puedes crear más series (por ejemplo, una por actividad o una de tickets simplificados).

Para cada serie defines:

- **Código** (por ejemplo, `A`, `R`, `T`).
- **Formato** de número. `{serie}{year}-{num:04d}` produce `A2026-0001`.
- **Reiniciar cada año**: la numeración vuelve a 1 cada 1 de enero.
- **Rectificativas** o **Simplificadas (tickets)**: marca el tipo de serie.
- **Serie por defecto** y **Activa**.

> **Importante.** El número de una factura se asigna al **emitirla**, nunca en borrador, para que no queden huecos en la numeración.

### 3.4 Clientes y proveedores

**Clientes y proveedores → Nuevo**

1. Elige el tipo: cliente, proveedor o ambos.
2. Escribe el **NIF**. La aplicación comprueba el carácter de control de los NIF españoles: DNI, NIE y NIF de sociedades y entidades (B…, A…, Q…), igual que la AEAT. Para empresas de la UE usa el NIF-IVA con el prefijo del país (por ejemplo, `FR12345678901`).
3. Completa el **domicilio**, el **país** y el e-mail. El domicilio del destinatario es obligatorio en una factura completa.
4. **Solo para arrendadores** (modelos 115 y 180): despliega **Inmueble arrendado** y escribe la dirección, la población y el código postal del local que alquilas.
5. Pulsa **Guardar**.

Mientras haces una factura también puedes dar de alta un contacto rápido sin salir de la pantalla.

<!-- s3 -->
## 4. Flujo de facturación: emitir una factura

### 4.1 Crear y emitir una factura de principio a fin

1. Ve a **Facturas** y pulsa **Nueva factura**.
2. **Cliente**: elige uno de la lista o pulsa **+** para darlo de alta en el momento.
3. **Serie** y **Fecha** de expedición. La **Fecha de operación** solo hace falta si es distinta de la de expedición.
4. **Tipo de factura**:
   - **F1 — Completa**: la normal entre profesionales y empresas.
   - **F2 — Simplificada**: ticket, hasta 3.000 € IVA incluido (en hostelería, comercio minorista y otros sectores del art. 4.2 RD 1619/2012); hasta 400 € en el resto de casos.
   - **F3**: factura completa que sustituye a tickets simplificados.
   - **R1–R5**: rectificativas (ver 4.4).
5. **Tipo de operación**: nacional, intracomunitaria, venta a un particular de otro país de la UE con su IVA (**ventanilla única**, ver 6.12), exportación, inversión del sujeto pasivo, exenta o no sujeta. Determina el impuesto aplicable, las casillas de los modelos y la mención legal impresa en la factura. En Canarias, Ceuta y Melilla aparece además el campo **Impuesto** (IGIC o IPSI, ver 6.11).
6. **Líneas**: descripción, cantidad, precio, descuento (**Dto. %**) y **tipo de IVA**. Desde el 1-1-2025 los tipos vigentes son 21 %, 10 % y 4 %; los tipos 5 %, 2 % y 7,5 % solo se admiten en rectificativas de operaciones de 2024 o anteriores. Si vendes a un comerciante minorista en recargo de equivalencia, activa **Mostrar recargo de equivalencia** y rellena la columna **R.E. %**.
7. **Retención IRPF**: se propone tu retención por defecto (15 % o 7 %) si el cliente es empresa o profesional. Ponla a 0 si el cliente es un particular.
8. **Forma de pago**, **Vencimiento** y **Notas**.
9. Pulsa **Guardar borrador**. Un borrador se puede editar o borrar libremente y no tiene número.
10. Revisa la vista previa y pulsa **Emitir ahora**.

Al emitir, la aplicación comprueba lo que exige el Reglamento de facturación (RD 1619/2012) y no deja continuar si falta algo:

- En una factura completa: nombre, NIF y domicilio del cliente.
- En una simplificada: que no supere el límite.
- En una rectificativa: la factura que rectifica (o el motivo) y que use la serie de rectificativas.
- En una intracomunitaria: un cliente de otro Estado de la UE con NIF-IVA.
- En una exenta: la mención del artículo de la Ley del IVA que la ampara.
- Que el tipo de IVA esté vigente en la fecha de la operación.
- Que la fecha no sea anterior a la de la última factura emitida en esa serie (orden cronológico).

Si la factura se expide después de la operación (por ejemplo, un servicio de marzo facturado el 10 de abril), indica la **Fecha de operación**: la factura se declara en el trimestre de la operación (devengo).

Si todo es correcto, se asigna el número definitivo y la factura queda **bloqueada**: ya no se puede editar ni borrar. Si Verifactu está activo, se genera además el registro encadenado con su QR.

> **Importante.** Debes expedir la factura en el momento de la operación o, si el cliente es empresario o profesional, antes del día 16 del mes siguiente.

### 4.2 Descargar y enviar el PDF

En la ficha de la factura pulsa **PDF**. El PDF incluye tu logo, tus datos y los del cliente, el desglose de IVA por tipos, la retención, el total, las menciones legales y, con Verifactu activo, el código QR (con la leyenda «VERI*FACTU» en el entorno de producción, o «ENTORNO DE PRUEBAS» si aún estás probando). El PDF de una factura emitida es siempre el mismo: se archiva al emitirla y no cambia aunque después modifiques tu perfil o tu logotipo. Una copia del PDF emitido se archiva automáticamente en **Documentos**.

### 4.3 Cobro, duplicado y consulta

- **Cobrada / no cobrada**: en la ficha, elige la fecha y pulsa **Marcar cobrada** (o **Marcar pagada** en un gasto); si te equivocaste, **Marcar como no cobrada** la devuelve a pendiente. En el listado de **Facturas** la columna **Cobrada** tiene un botón **Sí / No** en cada fila para cambiarlo sin entrar en la factura.
- **Lo que te deben**: encima del listado aparece un aviso con el número de facturas sin cobrar y su importe, y cuántas están **vencidas** (con el vencimiento pasado). Púlsalo, o usa el filtro **Cobro → No cobradas / Vencidas / Cobradas**. Las vencidas se marcan en rojo con su fecha de vencimiento.
- Marcar una factura como cobrada no cambia los modelos: el IVA y el IRPF se declaran por la fecha de la factura (devengo), se cobre o no.
- **Duplicar**: crea un borrador nuevo con las mismas líneas, muy útil para facturas recurrentes.
- En **Facturas** puedes filtrar por año, trimestre, tipo, estado y texto. Al pulsar una fila se abre la factura, y el icono del documento abre el visor del PDF original desde cualquier pantalla.

### 4.4 Corregir una factura emitida: rectificar o anular

Una factura emitida no se modifica nunca. Según el caso:

| Situación | Qué hacer |
|---|---|
| Error en un importe, un descuento posterior o una devolución | **Rectificar** → se crea un borrador rectificativo en la serie de rectificativas, enlazado con la original. Ajusta las líneas (en negativo si reduces la base), indica el motivo y emítelo. |
| La factura no debió expedirse (por ejemplo, un duplicado) | **Anular**. La factura queda marcada como anulada y, con Verifactu, se genera un registro de anulación. No se reutiliza su número. |
| Crédito incobrable o cliente en concurso | **Rectificar** eligiendo el tipo R3 o R2. |

### 4.5 Presupuestos: de la propuesta a la factura

Un presupuesto es la oferta que envías al cliente antes de trabajar. **No tiene efectos fiscales**: no se declara en ningún modelo. Solo cuando el cliente lo acepta se genera la factura, y es esa factura la que va al 303, al 130 y a los libros registro.

1. Ve a **Presupuestos** y pulsa **Nuevo presupuesto**.
2. Elige el **Cliente** (o créalo con **Nuevo**), la **Fecha** y **Válido hasta** (por defecto, 30 días).
3. Rellena el **Tipo de operación**, la **Retención IRPF** y las **Líneas** igual que en una factura. El resumen calcula el total al momento.
4. En **Condiciones** escribe los plazos de entrega, los hitos de pago o lo que no incluye; aparecen en el PDF.
5. Pulsa **Guardar y marcar enviado** (o **Guardar** si aún no lo vas a enviar). La numeración es propia: P2026-0001, P2026-0002…
6. En la ficha pulsa **Ver PDF** o **Descargar** y envíaselo al cliente.

Cuando el cliente responde:

- **Lo acepta**: en el recuadro **¿El cliente lo acepta?** deja activado **Generar la factura ahora** y pulsa **Marcar como aceptado**. Se crea la factura con las mismas líneas, cliente, retención y condiciones de pago, en **borrador** para que la revises y la emitas. Si activas **Emitirla directamente**, la factura se emite en el acto con su número definitivo (y su registro Verifactu). Si falta algún dato legal (por ejemplo, el domicilio del cliente), la factura se queda en borrador y la aplicación te dice qué falta. Si el trabajo se factura más adelante, desactiva **Generar la factura ahora** y pulsa **Generar factura** cuando toque.
- **Lo rechaza**: pulsa **Marcar como rechazado** e indica el motivo si quieres. Puedes editarlo y volver a enviarlo, o **Reabrirlo**.
- **No contesta**: pasada la fecha de validez aparece como **Caducado**. Si el cliente lo acepta igualmente, puedes aceptarlo o ampliar la fecha.

| Estado | Significado |
|---|---|
| Borrador | Guardado, aún no enviado |
| Enviado | Enviado al cliente, pendiente de respuesta |
| Aceptado | El cliente lo ha aceptado y falta la factura |
| Facturado | Ya tiene factura (enlazada en la ficha y en el listado) |
| Rechazado | El cliente no lo ha aceptado |
| Caducado | Pasó la fecha de validez sin respuesta |

Arriba del listado verás cuántos presupuestos esperan respuesta, el importe pendiente, el importe aceptado y tu **tasa de aceptación**. Un presupuesto facturado no se puede modificar ni eliminar (queda como respaldo de su factura); usa **Duplicar** para hacer uno parecido. Si eliminas el borrador de la factura, el presupuesto vuelve a **Aceptado**.


<!-- s4 -->
## 5. Flujo de gastos, documentos y Seguridad Social

### 5.1 Registrar una factura recibida (gasto)

1. Ve a **Facturas** y pulsa **Registrar gasto**.
2. **Factura física (PDF o foto)**: arrastra el archivo a la zona punteada o pulsa para elegirlo. Se admiten PDF, JPG, PNG y WEBP de hasta 15 MB.
3. **Proveedor** (o alta rápida), **Nº de factura del proveedor** y **Fecha**.
4. **Categoría** de gasto: compras, servicios profesionales, alquiler, suministros, cuota de autónomos, seguros, software, formación, etc.
5. **Concepto AEAT (libros registro)**: la clave oficial del gasto (G01 a G48) que decide en qué casilla de la Renta y del 130 se suma. Por defecto se usa la de la categoría (por ejemplo, suministros → GY4, cuota de autónomos → G45, gestoría → G19); cámbiala si tu gasto encaja mejor en otra.
6. **Líneas** con su tipo de IVA y, si el proveedor te retiene, la retención de IRPF (por ejemplo, el 19 % del alquiler).
7. **Gasto deducible** y **% deducible**: por ejemplo, el 30 % de los suministros si trabajas desde casa, o el 50 % del IVA de un vehículo de uso mixto.
8. **Bien de inversión**: márcalo para equipos o mobiliario de más de 3.005,06 €. No se deducen de golpe en el 130; se amortizan.
9. Si es una compra **intracomunitaria**, con **inversión del sujeto pasivo** o un **servicio de un proveedor de fuera de la UE** (tipo de operación «Exportación / importación»), la aplicación autorrepercute el IVA (lo declara como devengado y deducible a la vez) y no lo suma al total a pagar. Las **importaciones de bienes** solo dan derecho a deducir el IVA con el **DUA**: regístralo como factura recibida con su número de 18 caracteres.
10. Marca **Ya está pagada** si corresponde y pulsa **Guardar**.

La aplicación rechaza registrar dos veces la misma factura del mismo proveedor.

### 5.2 Documentos

La sección **Documentos** guarda todos los archivos: facturas recibidas, PDF de facturas emitidas, justificantes de presentación de modelos y cualquier otro documento.

- **Subir**: arrastra uno o varios archivos. Se comprueba el tipo real del archivo, no solo su extensión.
- **Vincular** un documento suelto a una factura: en la lista, elige la factura en el desplegable «Vincular a…» que aparece bajo cada documento sin vincular y pulsa el botón.
- **Ver** abre el visor integrado (PDF o imagen) en una ventana superpuesta, sin salir de la pantalla en la que estás. El mismo visor se abre desde facturas, paneles y modelos.
- **Descargar** o **Eliminar** (un documento vinculado a una factura emitida debe conservarse).

Los archivos se guardan fuera de la zona pública del servidor y solo su propietario puede abrirlos.

> **Conservación.** Debes conservar las facturas y justificantes al menos **4 años** (plazo de prescripción, art. 66 LGT) y 6 años a efectos mercantiles (art. 30 del Código de Comercio).

### 5.3 Mis gastos: todos tus gastos con su etiqueta fiscal

**Mis gastos** es tu registro de finanzas: cualquier gasto, personal o de trabajo, con una **etiqueta fiscal** que dice si se puede deducir.

| Etiqueta | Cuándo se usa | Qué pasa después |
|---|---|---|
| Deducible · actividad | Gasto necesario para tu actividad, con factura a tu nombre | Con **Registrar como factura recibida** pasa a Facturas y cuenta en el 303, el 130 y los libros registro |
| Deducible · alquiler | Gasto de un piso o local que alquilas | Con **Anotar en el inmueble** cuenta en la ficha de la Renta de ese inmueble |
| Deducción en la Renta | No es gasto, pero da derecho a deducción o reducción (donativos, plan de pensiones) | Se tiene en cuenta en la Renta |
| No deducible | Gasto personal o familiar | Solo para tus finanzas |
| Sin clasificar | Falta información | Aparece en el aviso «gastos sin clasificar»; clasifícalo desde la propia lista con el desplegable «Clasificar…» |

**Apuntar un gasto a mano**

1. **Mis gastos → Nuevo gasto**. Escribe el concepto, el importe pagado (IVA incluido), la fecha, la forma de pago y la categoría (supermercado, vivienda, vehículo, suscripciones, cuota de autónomos, gasto de la actividad…).
2. Al elegir la categoría, la app **sugiere** la etiqueta y explica la regla a la derecha (por ejemplo, la luz de casa: 30 % de la parte afecta si trabajas en casa).
3. Elige la etiqueta, el **% deducible** (100 o la parte profesional) y el motivo. Adjunta el ticket o la factura y, si quieres, etiquetas libres (#viaje-madrid).
4. Pulsa **Guardar** (o **Guardar y añadir otro**).
5. Si es de la actividad, en la ficha del gasto pulsa **Registrar como factura recibida** con el número de factura y el IVA. Si es de un inmueble alquilado, **Anotar en el inmueble**. Mientras no lo hagas, la lista muestra «Falta registrarlo».

**Con tu asistente de IA (Claude, Grok…)**

Conecta el asistente por MCP (capítulo 10) y dile, por ejemplo: «Apunta este ticket», «Apunta estos movimientos del extracto», o «Clasifica mis gastos pendientes». El asistente consulta los criterios de la app (herramienta `guia_deducibilidad`), decide la etiqueta, explica el motivo y lo guarda; el gasto muestra quién lo clasificó. Si es de la actividad y le das el número de factura, también lo registra como factura recibida. Puedes cambiar cualquier clasificación: quedará como hecha por ti.

**El panel**

Arriba ves lo gastado en el periodo, lo deducible, lo no deducible y lo pendiente de clasificar; un gráfico por meses y otro por categorías (pulsa una barra para filtrar). **Traer facturas recibidas** añade al registro las facturas que registraste directamente en Facturas, sin duplicar. **CSV** descarga la lista con su clasificación para tu asesor. **¿Qué es deducible?** abre la guía completa.

### 5.4 Seguridad Social: cuotas, pagos y regularización

1. Abre **Seguridad Social → Mis datos RETA**. Indica tu tipo de autónomo, la fecha de alta, los **rendimientos netos previstos al mes** (deciden tu tramo) y, si no cotizas por la mínima del tramo, tu **base elegida**. Si tienes **tarifa plana**, su fecha de inicio y duración.
2. Al guardar, la app crea las **cuotas previstas** del año: base × 31,50 % en 2026 (88,64 € con tarifa plana), con la fecha de cargo (último día hábil del mes) y el primer mes prorrateado por días.
3. Cuando se cobre cada cuota, pulsa **Pagar** (puedes adjuntar el recibo) o **Marcar como pagadas** todas las vencidas. Cada cuota pagada se anota sola como **gasto deducible** de la actividad (Facturas, concepto G45) y en Mis gastos.
4. Registra también las **regularizaciones**, **recargos** (no deducibles) y **devoluciones** con **Otro movimiento**.
5. La tarjeta **Regularización (estimación)** calcula tu rendimiento computable (rendimiento neto + cuotas − 7 % de gastos genéricos; 3 % si eres societario), el tramo que te corresponde y la diferencia con lo que has cotizado. Si sale a pagar, sube tu base en el próximo plazo de cambio (la app te dice hasta qué día).
6. Los cargos y los plazos de cambio de base aparecen en el **Calendario** (y en el .ics) y la próxima cuota en **Inicio**.

> **Importante.** La regularización la hace la Tesorería con los datos que le pasa Hacienda; la de la app es una estimación con las facturas registradas. Los meses de tarifa plana no se incluyen en la estimación.

### 5.5 Trámites: qué hacer y dónde, con su enlace

**Trámites** te enseña, según tu perfil, todo lo que tienes que hacer. Cada tarjeta dice **qué es** (en una frase), **cuándo**, los **pasos** numerados y **qué necesitas**, y tiene un botón azul que te lleva a la web oficial donde se hace. Si se puede preparar en la app, hay un segundo botón (por ejemplo, «Ver el borrador en la app» o «Descargar el libro diario»).

1. **Antes de nada**: tu llave digital (certificado de la FNMT, DNI electrónico o Cl@ve). Si eres una sociedad, el certificado de representante de la empresa y el buzón de notificaciones **DEHú** (las cartas de Hacienda llegan ahí; si no las abres, cuentan como recibidas a los 10 días).
2. **Lo que te toca a ti**: cada modelo con el enlace a su ficha en la Sede de la AEAT; la cuota de autónomos con Import@ss; los seguros sociales con el Sistema RED; la legalización de libros con Legalia 2 y el depósito de cuentas con el Registro online de los Registradores; el IAE con el modelo 840.
3. **Guía general del autónomo** (si no eres una sociedad):

- **Seguridad Social**: alta en el RETA (hasta 60 días antes de empezar), tarifa plana, pago mensual domiciliado (recargo del 10 % o 20 % si se paga tarde), cambios de base (hasta 6 al año), regularización anual, variaciones de datos y baja (3 días), incapacidad temporal, cese de actividad y qué hacer si contratas trabajadores.
- **Hacienda**: alta censal (036/037), declaraciones periódicas, facturación y libros.
- **Otros**: licencia o declaración responsable del ayuntamiento, colegio profesional y protección de datos.

### 5.6 Personal: trabajadores, contratos y nóminas

Todo lo de tus trabajadores por cuenta ajena está en **Personal y nóminas**. Primero hay unos trámites de una sola vez (inscribir la empresa en la Seguridad Social, autorizarte en el Sistema RED, organizar la prevención de riesgos): los tienes en **Personal y nóminas → Trámites laborales**, cada uno con su enlace oficial y una tabla de **qué contrato hacer**.

**Dar de alta a un trabajador y su contrato**

1. **Nuevo trabajador**: nombre, NIF/NIE, número de afiliación, fecha de nacimiento, dirección e IBAN.
2. Copia los datos de su **modelo 145** (situación familiar, hijos y ascendientes que conviven con él, discapacidad, movilidad geográfica, hipoteca anterior a 2013). Con ellos se calcula su IRPF. Si te pide por escrito un tipo mayor, o si tu empresa está en el País Vasco o Navarra, escribe el **tipo de IRPF fijo**.
3. **Nuevo contrato**: modalidad (indefinido, fijo discontinuo, temporal por circunstancias de la producción, sustitución, formación en alternancia o práctica profesional), fechas, jornada y horas, grupo de cotización, convenio, salario bruto anual, número de pagas y si se prorratean. La app comprueba el SMI, la jornada máxima, la causa y duración de los temporales, el periodo de prueba y las vacaciones mínimas, y te da el **código de contrato del SEPE**.
4. Antes de que empiece: **alta en la Seguridad Social** (Sistema RED) y, en los 10 días siguientes, **comunicación del contrato al SEPE** con Contrat@. Guarda las dos fechas en el contrato; mientras falten, la app te lo recuerda.
5. **Contrato (PDF)** genera el documento para firmar con el contenido del art. 8.5 del Estatuto de los Trabajadores.

**Las nóminas de cada mes**

1. **Nóminas → Calcular nóminas del mes**. Cada nómina se calcula con las bases y tipos de la orden de cotización del año (contingencias comunes, desempleo, FOGASA, formación, MEI, accidentes de trabajo y la cotización de solidaridad si se supera la base máxima), las bases mínima y máxima del grupo, las pagas extra (en junio y diciembre o prorrateadas) y el **algoritmo oficial de retenciones de la AEAT** con la regularización del tipo.
2. Abre una nómina para añadir horas extra, incentivos, días trabajados, anticipos u otros conceptos y pulsa **Recalcular**. Verás también **cómo se ha calculado el IRPF**, paso a paso.
   Si el trabajador está de **baja médica**, indica el inicio, el alta (si la hay), si es enfermedad común o accidente de trabajo y, si tu convenio la complementa, hasta qué porcentaje. La app separa los días sin prestación (1 a 3 en enfermedad común), los que paga la empresa al 60 % (4 a 15) y los de **pago delegado** (60 % hasta el día 20 y 75 % después; 75 % desde el día siguiente al accidente de trabajo), que adelantas y se descuentan de los seguros sociales del mes. La cotización sigue con la base ordinaria.
3. **Confirmar**: desde ese momento la nómina ya no cambia y pasa sola a la contabilidad (640, 642, 4751, 476 y 465), al **modelo 111** del trimestre, al **modelo 190** anual (clave A con los datos del 145) y a los **seguros sociales** del mes.
4. **Marcar pagada** con la fecha (asiento 465 a 572). **Recibo de salarios** genera el PDF con el formato oficial (Orden ESS/2098/2014) para que lo firme el trabajador.

> **Importante.** Si la orden de cotización del año aún no se ha publicado (como la de 2027 a fecha de este manual), la app usa las bases del año anterior y lo avisa en cada nómina como **provisional**. El convenio colectivo puede fijar salarios, pluses y pagas mayores: compruébalo en su texto.

**Seguros sociales, jornada, finiquito y certificados**

- **Seguros sociales**: cuota de trabajadores y empresa del mes, desglosada, y vencimiento (último día del mes siguiente). La liquidación se hace en el Sistema RED; compara su recibo con este resumen y **Registra el pago**.
- **Registro de jornada**: entrada, salida y pausas de cada día (obligatorio, art. 34.9 ET), resumen de horas frente a las del contrato y exportación a CSV. Para que el registro sea fiable, un fichaje equivocado no se borra: se **anula** escribiendo el motivo y se ficha el correcto. Consérvalo 4 años.
- **Extinguir** un contrato: elige la causa (fin de contrato, despido objetivo o improcedente, dimisión, periodo de prueba…), la fecha y las vacaciones disfrutadas. **Calcular finiquito** muestra vacaciones pendientes, partes de pagas extra, preaviso e indemnización (12, 20 o 33 días por año con sus topes; exenta de IRPF y de cotización en la cuantía legal). Al confirmar se generan la nómina del mes y la de liquidación y el **documento de finiquito** en PDF. Después: baja en la Seguridad Social en 3 días y certificado de empresa con Certific@2.
- **Certificado de retenciones** del año para cada trabajador (desde su ficha), con los mismos datos que el 190.


<!-- s5 -->
## 6. Flujo de modelos AEAT: calcular, descargar el fichero oficial y presentar

### 6.1 El flujo completo de un trimestre (ejemplo: 303 y 130)

1. Antes del día 20 del mes siguiente al trimestre, comprueba que todas las facturas emitidas y recibidas del trimestre están registradas.
2. Ve a **Modelos AEAT** y abre el **303**. Elige el ejercicio y el trimestre.
3. Revisa el cálculo. Cada casilla muestra su número oficial y su descripción. Debajo aparecen los **avisos** (por ejemplo, facturas exentas que debes revisar).
4. Completa los **Datos adicionales** si te afectan (cuotas a compensar de periodos anteriores, autoliquidación rectificativa) y marca **Domiciliar el pago** si quieres que se cargue en tu cuenta. Pulsa **Recalcular**.
5. Pulsa **Guardar borrador** para conservar el cálculo.
6. En la tarjeta **Fichero oficial para la AEAT**, pulsa **Descargar fichero (formato BOE)**. Obtendrás el archivo `303.txt`, el nombre que espera el formulario de la AEAT.
7. Pulsa **Abrir en la AEAT** (se abre la Sede Electrónica en una pestaña nueva) y entra en la presentación del modelo con tu certificado, Cl@ve o DNI electrónico.
8. En el formulario, pulsa **Importar** y selecciona el fichero. Las casillas se rellenan solas.
9. Pulsa **Validar**, revisa que no haya errores y que el resultado coincide con el de la aplicación, y después **Firmar y enviar**.
10. Descarga el justificante en PDF que devuelve la AEAT.
11. De vuelta en la aplicación, pulsa **Marcar como presentado** y completa **Fecha de presentación**, **Nº de justificante**, **CSV del justificante**, **Importe declarado** y **Justificante (PDF)**.

Repite el proceso con el **130**. El calendario y el panel de inicio pasan a mostrar ambos modelos como presentados.

### 6.2 Presentar una declaración informativa (190, 180, 347, 349)

Las declaraciones informativas no se presentan desde un formulario, sino como fichero:

1. Abre el modelo, revisa la lista de perceptores o declarados y pulsa **Descargar fichero** (registros de 500 posiciones, formato BOE).
2. En la Sede Electrónica, elige «Presentación mediante fichero».
3. Selecciona el fichero, pulsa **Validar** y, si no hay errores, **Firmar y enviar**.
4. Marca el modelo como presentado con su CSV.

Si el validador de la AEAT muestra avisos (por ejemplo, un NIF no identificado), corrige el contacto en la aplicación y vuelve a descargar el fichero.

### 6.3 Qué formato se descarga para cada modelo

| Modelo | Fichero oficial | Cómo se presenta |
|---|---|---|
| 303 IVA trimestral | Sí (`303.txt`) | Formulario → Importar |
| 130 IRPF pago fraccionado | Sí (`130.txt`) | Formulario → Importar |
| 111 Retenciones | Sí (`111.txt`) | Formulario → Importar |
| 115 Retenciones de alquileres | Sí (`115.txt`) | Formulario → Importar |
| 390 Resumen anual de IVA | Sí (`390.txt`, diseño del ejercicio) | Formulario → Importar |
| 190 Resumen anual de retenciones | Sí (`.txt`) | Presentación mediante fichero |
| 184 Atribución de rentas | No: PDF y CSV con el reparto | Formulario de la Sede |
| 180 Resumen anual de alquileres | Sí (`.txt`) | Presentación mediante fichero |
| 347 Operaciones con terceros | Sí (`.txt`) | Presentación mediante fichero |
| 349 Operaciones intracomunitarias | Sí (`.txt`) | Presentación mediante fichero |
| 131 Módulos | Sí (`131.txt`) | Formulario → Importar (salvo si aplicas la minoración de la casilla 09: entonces en el formulario) |
| 100 Renta | Libros registro (`.xlsx`) | Renta WEB → «Importar Libros Registro» (apartado 6.6) |
| 036 Censo | No | Formulario web de la Sede |
| 200 Impuesto sobre Sociedades | No | Sociedades WEB (necesita la contabilidad); la app da el borrador de cifras |
| 202 Pagos fraccionados de Sociedades | No | Formulario de la Sede: copia las casillas del borrador |
| 123 Retenciones de dividendos e intereses | No | Formulario de la Sede |
| 193 Resumen anual del 123 | No | Formulario de la Sede (con cada perceptor) |
| 232 Operaciones vinculadas | No | Formulario de la Sede; la app lista los terceros que superan los umbrales |

Cada fichero usa el diseño de registro oficial del ejercicio que declaras (por ejemplo, el 390 y el 190 de 2026 llevan los campos nuevos de ese año). Además, cada modelo se puede exportar con **Exportar** como **PDF** (borrador para revisar o enviar a tu asesor), **CSV** o **JSON**.

### 6.4 Notas por modelo

- **303**: el IVA a compensar de trimestres anteriores se propone automáticamente, encadenando el saldo pendiente (casilla 87) de cada trimestre. En el 4T, un resultado negativo se solicita como devolución (necesitas el IBAN en el perfil). Si domicilias, el plazo acaba 5 días antes.
- **130**: se calcula con los ingresos y gastos acumulados desde el 1 de enero. Sigue el encadenamiento oficial: la casilla 05 resta los pagos previos positivos (casilla 07) de los trimestres anteriores; si las retenciones superan lo que tocaría pagar, la casilla 12 es cero y ese exceso no pasa a los trimestres siguientes (lo recuperas en la Renta); la minoración de la casilla 13 se aplica íntegra cada trimestre y, si deja el resultado en negativo, ese importe se descuenta en los trimestres siguientes del mismo año (casilla 15). En estimación directa simplificada añade el 5 % de gastos de difícil justificación (máximo 2.000 € al año); para 2026 el Real Decreto-ley 43/2026 lo sube al **10 % con un máximo de 3.000 €**, también en el pago del 4.º trimestre. Desde 2027 el porcentaje del 130 baja al **19 %** si la cifra de negocios de tu última Renta presentada antes del 1 de abril (para 2027, la del ejercicio 2025) fue inferior a 250.000 €, y no tienes que presentarlo si fue inferior a 85.000 € y esa Renta salió a devolver al menos lo que pagaste a cuenta (indícalo en **Mi perfil**). El RDL está pendiente de convalidación: si se derogara, la app volverá a las reglas anteriores. Los bienes de inversión se amortizan: indica la amortización acumulada.
- **131**: indica el rendimiento neto previo anual calculado con los módulos de tu actividad y el personal asalariado; la app aplica el porcentaje (2 %, 3 % o 4 %), las retenciones, la minoración y los negativos de trimestres anteriores con la numeración oficial de casillas. Si te corresponde la minoración (rendimiento neto del año anterior ≤ 12.000 €), presenta ese trimestre en el formulario copiando las casillas.
- **390**: se genera con todas las facturas del año, la clave de actividad del perfil y el resultado del 303 del 4T.
- **111 y 190**: recogen las retenciones que **tú** practicas (a profesionales, empleados…).
- **115 y 180**: recogen las retenciones del alquiler de tu local. Requieren los datos del inmueble en la ficha del arrendador.
- **347**: incluye a cada cliente o proveedor con el que superes 3.005,06 € en el año (IVA incluido), con el desglose trimestral. Las operaciones intracomunitarias y las facturas con retención no se incluyen.
- **200**: parte de las facturas del año y de los datos que añades (gastos de personal, amortizaciones, ajustes, bases negativas, reservas de capitalización y nivelación, deducciones). Aplica los tipos por tramos según tu tamaño, la compensación de bases negativas con el límite del 70 % (siempre hasta 1 M€) y resta retenciones y pagos fraccionados. La casilla **B202** es la base de los pagos fraccionados del año siguiente.
- **202**: en la **modalidad de cuota** (art. 40.2 LIS) es el 18 % de la cuota del último 200 vencido: el pago de abril usa el 200 de dos años antes y los de octubre y diciembre el del año anterior. En la **modalidad de base** (art. 40.3 LIS) aplica a la base acumulada los 5/7 del tipo, redondeados por defecto (2026: 13 % y 15 % la microempresa, 16 % la de reducida dimensión, 17 % el resto) y resta retenciones y pagos anteriores del año. Con más de 6 M€ de cifra de negocios la modalidad de base es obligatoria y hay que presentarlo aunque salga cero.
- **123 y 193**: retención del 19 % sobre dividendos e intereses pagados a socios o prestamistas; el 193 resume los 123 del año.
- **232**: se presenta en noviembre del año siguiente si hay operaciones con la misma persona o entidad vinculada de más de 250.000 €, o específicas de más de 100.000 €.
- **349**: lista los clientes y proveedores de la UE por trimestre con la clave de operación (E entregas, A adquisiciones, S servicios prestados, I servicios recibidos). Una rectificativa de una operación de un trimestre anterior se declara como **rectificación** de ese trimestre (nueva base y base declarada antes), como exige el diseño de la AEAT.

### 6.5 Libros registro

En **Modelos AEAT → Libros registro** descargas tus **libros unificados de IVA e IRPF** en el formato electrónico común de la AEAT: un Excel con las hojas EXPEDIDAS_INGRESOS, RECIBIDAS_GASTOS y BIENES-INVERSIÓN, la cabecera de la plantilla oficial y las claves de la AEAT (actividad y epígrafe, tipo de factura, concepto de ingreso o gasto, calificación de la operación, retenciones…). El nombre del fichero es ejercicio + NIF + «T» + tu nombre.

Sirve para:

- **La Renta** (apartado 6.6).
- **El modelo 130**: en la tarjeta «Libros registro» del 130 descargas los libros del 1 de enero al final del trimestre y los importas en el formulario («Importar Libros Registro»).
- **Pre303** y para atender un requerimiento de Hacienda.

### 6.6 La declaración de la Renta (modelo 100) paso a paso

La Renta se presenta en **Renta WEB**. La aplicación te prepara la parte de tu actividad económica en el formato que Renta WEB importa:

1. Antes de terminar el año, revisa que todas tus facturas emitidas y recibidas están registradas y que cada gasto tiene el **Concepto AEAT** correcto.
2. Abre **Modelos AEAT → 100**, elige el ejercicio y revisa el resumen (ingresos, gastos, rendimiento neto, pagos fraccionados y retenciones).
3. En la tarjeta **Libros registro para importar en la AEAT** escribe, si la tienes, la amortización anual de tus bienes de inversión y pulsa **Descargar libros para Renta WEB**.
4. Entra en Renta WEB, abre el apartado **«Rendimientos de actividades económicas en estimación directa»** y pulsa **«Importar Libros Registro»**. Selecciona el fichero (XLSX, máximo 4 MB).
5. Renta WEB rellena los ingresos, los gastos de cada concepto y las retenciones de tus facturas. Comprueba las cifras con el resumen de la app.
6. Si alquilas algún inmueble, copia los datos de la **Ficha Renta** de cada uno (apartado 6.8) en «Rendimientos del capital inmobiliario».
7. Completa el resto de la declaración (trabajo, ahorro, familia, deducciones), revísala, preséntala y marca el modelo 100 como presentado en la app.

> **Importante.** Los gastos de difícil justificación (5 %) y la reducción por rendimientos de la actividad los calcula Renta WEB. La app no genera la declaración completa porque incluye datos que no conoce.

### 6.7 Corregir una presentación

- Si te equivocas al marcar un modelo, pulsa **Desmarcar** (vuelve a pendiente).
- **303 ya presentado con errores**: desde 2025 se corrige con una **autoliquidación rectificativa** (tanto si sale a ingresar como a devolver). Corrige las facturas, abre el 303 del periodo y en **Datos adicionales** escribe el resultado de la autoliquidación anterior y su **n.º de justificante** (13 dígitos). El fichero descargado irá marcado como rectificativa.
- **130, 111 o 115 con errores a tu cargo**: presenta una **complementaria** indicando el resultado anterior y su n.º de justificante del mismo modo. Si el error fue a tu favor (pagaste de más), la vía es una solicitud de rectificación en la Sede.

### 6.8 Alquileres: inmuebles en alquiler

Si alquilas un piso, un local o un garaje, lo que ganas es un **rendimiento del capital inmobiliario**. Se declara en la Renta (modelo 100), aparte de tu actividad: no va en los libros registro ni en el 130. El menú **Inmuebles en alquiler** lo calcula inmueble a inmueble y te da una ficha con cada dato que pide Renta WEB.

**Flujo completo**

1. Abre **Inmuebles en alquiler → Nuevo inmueble** (si es de una sociedad, elígela antes en **Trabajas con**). Rellena el nombre, el tipo (vivienda, local, garaje), la **referencia catastral** (20 caracteres, está en el recibo del IBI) y tu **% de titularidad**.
2. En **Adquisición y valores** escribe el precio de compra (o el valor declarado en Sucesiones o Donaciones), los gastos y tributos de la compra (notaría, registro, ITP o IVA, AJD, agencia), el **valor catastral total** y el **de la construcción**, ambos del recibo del IBI. Marca **Valores catastrales revisados desde 2012** si es tu caso, porque decide si la imputación es del 1,1 % o del 2 %. Si ya amortizabas el inmueble antes de usar la app, escribe lo amortizado hasta entonces.
3. Pulsa **Guardar**. Se abre la ficha del inmueble. En **Datos del inmueble** tienes siempre a la vista el valor catastral, el precio de adquisición y el coste total con las mejoras.
4. En la pestaña **Contratos** pulsa **Nuevo contrato**. Indica el inquilino, su NIF, el tipo de arrendamiento, la **fecha de firma** (decide la reducción), las fechas de inicio y fin, la **renta mensual inicial** y la fianza. El inquilino se elige de la lista o se crea al momento. Si el inquilino es tu cónyuge o un pariente hasta el tercer grado, márcalo. Rellena los datos de la reducción: zona tensionada, edad del inquilino, primer alquiler, última renta del contrato anterior, índice de precios, etc. Al guardar verás la **reducción sugerida** y su motivo.
5. En el contrato pulsa **Generar rentas** del ejercicio. Se crea una mensualidad por cada mes del contrato, prorrateada en los meses incompletos, sin duplicar las que ya existen. Si un mes no te pagan, edítalo y desmarca **Cobrado**: se declara igualmente, porque la renta es exigible.
6. En la pestaña **Gastos** registra cada gasto con su **categoría**, su importe (el del inmueble completo, IVA incluido), el proveedor y su factura o recibo. A la derecha verás si es deducible y cómo. El **reparto** indica qué parte cuenta:
   - **Anual** (IBI, seguro, intereses del año): solo la parte de los días alquilados.
   - **Según fecha** (recibos mensuales de luz, agua o administración): cuenta si su fecha cae en un periodo alquilado.
   - **Íntegro** (reparaciones, gastos del contrato): cuenta entero.
7. Si de años anteriores te quedaron intereses o reparaciones **pendientes de deducir**, anótalos en la pestaña **Pendientes**, con el año en que se generaron y el importe que figura en tu Renta.
8. Abre la pestaña **Ficha Renta**. Revisa los avisos y copia los datos en Renta WEB: **Rendimientos del capital inmobiliario** → inmueble (referencia catastral y %) → uso **Arrendamiento** → datos del alquiler. El botón **CSV** descarga la ficha para tu asesor.

**Qué gastos son deducibles**

| Tipo | Ejemplos | Cómo se deduce |
|---|---|---|
| Intereses y gastos de financiación | Intereses de la hipoteca del inmueble, comisiones, seguro de vida exigido por el banco | Por los días alquilados. Junto con reparación, hasta los ingresos del inmueble; el exceso, en los 4 años siguientes |
| Reparación y conservación | Pintura, arreglos de fontanería o electricidad, cambiar la caldera o un electrodoméstico existente | Mismo límite conjunto con los intereses |
| Tributos y tasas | IBI, basuras, alumbrado, vado | Sí, salvo multas y sanciones |
| Comunidad | Cuotas ordinarias | Sí |
| Servicios de terceros | Administración del alquiler, portería, vigilancia, jardinería | Sí; guarda el NIF del proveedor |
| Formalización y defensa jurídica | Honorarios del contrato, abogado y procurador por impagos | Sí |
| Seguros | Hogar, responsabilidad civil, impago del alquiler | Sí |
| Suministros | Agua, luz, gas o internet que pagas tú | Sí |
| Saldos de dudoso cobro | Rentas impagadas con el inquilino en concurso o más de 6 meses desde la primera gestión de cobro | Sí, si antes las declaraste como ingreso |
| Otros necesarios | Anuncio, certificado energético, cambio de cerradura entre inquilinos | Sí |
| Amortización del inmueble | — | 3 % del mayor entre el coste de adquisición y el valor catastral, sin el suelo, por los días alquilados |
| Mejoras y ampliaciones | Reforma integral, instalar ascensor o calefacción nuevos | No se deducen: se amortizan al 3 % desde la fecha de la obra |
| Muebles y enseres | Muebles, electrodomésticos nuevos, menaje | Se amortizan al 10 % anual |
| **No deducibles** | Capital del préstamo, multas, gastos de los días vacíos o de uso propio, el propio IRPF | No |

Solo son deducibles los gastos del periodo en que el inmueble está alquilado. Los de los días vacíos no se deducen aunque el piso esté anunciado. La guía completa está en **Inmuebles en alquiler → Gastos deducibles**.

**Reducción por alquiler de vivienda**

Solo para la vivienda habitual del inquilino; no se aplica a locales, alquileres de temporada ni turísticos.

> **IVA en estancias cortas.** Desde el 1 de diciembre de 2026, el alquiler de una vivienda amueblada por 30 noches o menos al mismo inquilino no está exento de IVA: lleva el 10 % (arts. 20.Uno.23.º.e' y 91.Uno.2.2.º de la Ley del IVA, Real Decreto-ley 29/2026), salvo que sea la vivienda en la que tú resides. Supone alta en el censo (036), facturar con IVA y presentar el 303 y el 390. La aplicación te avisa cuando registras un contrato así sin IVA.
 Se aplica sobre el rendimiento neto **positivo** y solo si declaras el alquiler antes de cualquier requerimiento de Hacienda.

| Fecha de firma del contrato | Reducción |
|---|---|
| Antes del 26-05-2023 | 60 % |
| Del 26-05-2023 al 30-11-2026 | 90 % (nuevo contrato en zona tensionada con la renta rebajada más de un 5 %); 70 % (primer alquiler en zona tensionada a joven de 18 a 35 años, o alquiler social); 60 % (rehabilitación en los 2 años anteriores); 50 % en los demás casos |
| Desde el 01-12-2026 (RDL 29/2026) | Renta rebajada más de un 5 %: 100 % (mismo inquilino tras el plazo mínimo, o renta bajo el índice de referencia) o 95/90/85/70 % según zona y edad. Renta igual o menor: 50 %. Renta subida: del 40 % al 15 %. Primer alquiler: 100 % bajo el índice; si no está por debajo, 95/90/85 % según zona tensionada y edad del inquilino, y 50 % en los demás casos (se aplica la mayor). Alquiler social: 70 %. Rehabilitación: 60 %. Prórroga tácita: 80 %. Los grandes tenedores no tienen las reducciones por rebaja, primer alquiler ni prórroga |

Si en el contrato hay **prórroga tácita** desde una fecha posterior al 01-12-2026, la app pondera por días el porcentaje del contrato y el 80 % de la prórroga. Si tu asesor te indica otro porcentaje, puedes fijarlo a mano en el contrato.

**Otros cálculos que hace la app**

- **Inquilino pariente**: el rendimiento no puede ser inferior a la imputación de rentas de esos días (1,1 % o 2 % del valor catastral).
- **Días sin alquilar**: si el inmueble es urbano, la ficha calcula la **renta imputada** de esos días, que se declara en «Imputación de rentas inmobiliarias».
- **Copropiedad**: registra los importes del inmueble completo; la ficha aplica tu porcentaje.
- **Retenciones**: si alquilas un local a una empresa o a un autónomo y te retiene el 19 %, indícalo en el contrato; las retenciones aparecen en la ficha.

**Histórico de inquilinos y precios**

- La pestaña **Inquilinos y precios** de cada inmueble enseña todos los inquilinos que ha tenido, las fechas, lo que pagaba cada uno en cada momento, lo cobrado, la fianza y los periodos vacíos. Se descarga en **CSV**.
- Cuando suba o baje la renta (IPC, índice de referencia, acuerdo…), pulsa **Actualizar renta** y escribe desde qué día y la nueva renta o el porcentaje. No cambies la renta inicial del contrato: así se conservan los dos precios. Las mensualidades se generan con la renta que hubiera cada día.
- Para reconstruir el pasado, añade también los contratos antiguos con sus fechas de inicio y fin.
- En el menú **Inquilinos** está la ficha de cada uno (NIF, teléfono, e-mail) con todos los contratos que ha tenido contigo.

**Inmuebles de una sociedad o de una comunidad**

- **Sociedad** (SL, SA…): sus alquileres pagan el Impuesto sobre Sociedades. No hay reducción por vivienda ni imputación de rentas, y cada mensualidad se factura. Las facturas y la contabilidad son las que cuentan para los modelos; los inmuebles te sirven de control.
- **Comunidad de bienes**: el rendimiento se reparte entre los comuneros en el 184. Los días sin alquilar generan renta imputada, que declara cada titular por su parte.

> **Importante.** Si alquilas un local, la renta lleva IVA del 21 % y debes declararlo en tu 303; esta sección calcula el IRPF del alquiler. El alquiler turístico con servicios propios de hostelería es una actividad económica y no se declara aquí.

### 6.9 Contabilidad (Plan General Contable de pymes)

Las sociedades están obligadas a llevar contabilidad por partida doble (Código de Comercio, art. 25). La app la lleva con el **Plan General de Contabilidad de pymes** y casi todo se apunta solo. En **Contabilidad → Inicio** verás seis pasos con su estado:

1. **Tus facturas ya están apuntadas.** Cada factura emitida o recibida, cada cobro o pago que marcas y cada modelo que marcas como presentado se convierten en asientos. Si cambias la factura, el asiento cambia. Los clientes y proveedores tienen su propia subcuenta (43000012, 41000007…).
2. **Apunta lo que no tiene factura** con una **plantilla**: los socios ponen el capital, préstamo, cuota del préstamo, nómina, pago de seguros sociales, sueldo del administrador, comisiones e intereses del banco, tributos, multas, subvenciones, cuenta con los socios, reparto del beneficio y pago del dividendo (autónomos: meter o sacar dinero del negocio). Las nóminas y el sueldo del administrador apuntados así **rellenan solos el modelo 111** del trimestre (sueldos y retenciones; revisa el número de perceptores). Si no hay plantilla, usa el **asiento libre**: cada línea es una cuenta con un importe en el Debe o en el Haber, y la app te avisa si no cuadra.
3. **Liquida el IVA** de cada trimestre (Cierre): el IVA repercutido (477) y el soportado (472) pasan a la 4750 (a pagar) o la 4700 (a compensar).
4. **Amortiza tus bienes** a fin de año: la app usa los coeficientes máximos de la tabla oficial (art. 12 LIS), proporcionales a los días, y puedes cambiar el porcentaje.
5. **Impuesto sobre Sociedades** (solo empresas): la app calcula el 200 desde tu contabilidad y apunta el gasto (6300), lo pagado a cuenta (473) y lo que queda (4752 a pagar o 4709 a devolver).
6. **Cierra el ejercicio**: regularización (gastos e ingresos a la 129), cierre y apertura del año siguiente. Un ejercicio cerrado no se puede cambiar salvo que lo reabras.

**Libros e informes**: libro diario, libro mayor de cualquier cuenta, balance de sumas y saldos (por subcuenta, cuenta, subgrupo o grupo), **balance de situación** y **cuenta de pérdidas y ganancias** del modelo de pymes con el **número de casilla del modelo 200** en cada partida (páginas 3 a 8, según el Manual práctico de Sociedades de la AEAT). Todo se descarga en Excel, PDF (para legalizar con Legalia 2) o CSV.

**Cuadre con la AEAT**: la app comprueba que el diario y el balance cuadran, que todas las facturas tienen asiento, que el IVA de cada trimestre coincide con las casillas 27 y 45 del 303, que las retenciones (4751) coinciden con el 111, 115 y 123 y que los pagos de los modelos presentados están apuntados.

**Modelo 200 y 202 desde la contabilidad**: si la sociedad lleva la contabilidad en la app, el 200 parte del **resultado antes de impuestos (casilla 00325)** de la cuenta de pérdidas y ganancias y suma solos los gastos marcados como **no deducibles** (multas, la parte no deducible de una factura). El pago fraccionado por la modalidad de base también. Puedes elegir «Solo facturas» como origen de las cifras.

**Cuenta contable en la factura** (opcional): en cada factura puedes indicar la cuenta del PGC (por ejemplo 629, 623 o 217). Si la dejas vacía, la app la elige por la categoría.

> **Importante.** La contabilidad la firma y responde de ella el administrador. Revisa el cuadre antes de cerrar y consulta a tu asesor las operaciones poco habituales (ventas de inmovilizado, provisiones, subvenciones de capital, consolidación…).

### 6.10 Presentar un modelo en la AEAT: tú solo o con tu asistente de IA

En la página de cada modelo, el recuadro **Presentarlo en la AEAT** tiene dos pestañas:

- **Lo hago yo**: los pasos numerados, el botón **Descargar fichero** (el fichero oficial para «Importar»), el botón **Ir a la Sede de la AEAT** y la ayuda técnica oficial.
- **Con mi asistente de IA**: un texto listo para copiar y pegar en Claude (u otro asistente conectado por MCP que pueda usar tu navegador).

Si se lo pides al asistente, hace esto, siempre en tu navegador y contigo delante:

1. Te pide permiso y te enseña el resultado.
2. Descarga el fichero oficial con un enlace temporal (caduca en 30 minutos) y abre la página del modelo en la Sede.
3. **Tú te identificas** con Cl@ve, certificado o DNIe. El asistente nunca escribe tus claves ni elige tu certificado.
4. Pulsa «Importar» (o «Leer fichero» en las informativas), «Validar declaración» y comprueba que las casillas de la AEAT coinciden con las de la app. Si algo no cuadra, para y te lo cuenta.
5. Te pregunta **cómo quieres pagar** (domiciliación, NRC, reconocimiento de deuda) o en qué cuenta quieres la devolución. No paga por ti.
6. Te enseña el resumen final y te pregunta: «¿Lo envío a Hacienda?». **Solo con tu «sí»** deja constancia en la app (registro de auditoría) y pulsa «Firmar y enviar» → «Conforme» → «Firmar y enviar».
7. Guarda en la app el CSV, el número de justificante y el PDF, y el modelo queda **presentado** (y su pago, en la contabilidad).

Para el 202, el 123, el 193, el 232 y el 036 no hay fichero para importar: el asistente rellena las casillas del formulario con las cifras de la app. El 200 se hace en Sociedades WEB con el balance y la cuenta de pérdidas y ganancias de Contabilidad, y la Renta en Renta WEB con «Importar Libros Registro».

También tienes un **enlace para subir el justificante** sin iniciar sesión (caduca a las 3 horas): útil si presentas desde otro ordenador.

> **Importante.** La app no se conecta sola a la AEAT ni guarda tus certificados o claves: la presentación la haces tú (o tu asistente en tu navegador, con tu permiso). Revisa siempre el resumen antes de decir que sí.

### 6.11 Canarias, Ceuta y Melilla: IGIC e IPSI

En Canarias, Ceuta y Melilla **no se aplica el IVA** (art. 3 de la Ley 37/1992). En su lugar:

| Territorio | Impuesto | Se declara | Ante quién |
|---|---|---|---|
| Canarias | **IGIC** (Impuesto General Indirecto Canario) | Modelo **420** trimestral y **425** resumen anual | Agencia Tributaria Canaria (ATC) |
| Ceuta | **IPSI** (Impuesto sobre la Producción, los Servicios y la Importación) | Autoliquidación trimestral (modelo 001) | Ciudad Autónoma de Ceuta |
| Melilla | **IPSI** | Autoliquidación trimestral | Ciudad Autónoma de Melilla |

**Cómo se activa.** Basta con elegir la comunidad en **Mi perfil y obligaciones**. Desde ese momento:

- Las facturas llevan IGIC o IPSI en lugar de IVA: el desplegable de tipos solo ofrece los tipos válidos de ese impuesto, el PDF dice «IGIC 7 %» o «IPSI 4 %» y el registro Verifactu se genera con el código de impuesto correcto (02 IPSI, 03 IGIC).
- El menú **Modelos AEAT e IGIC** (o «e IPSI») muestra el 420/425 o el IPSI con su borrador, sus plazos y el botón a la sede de la administración que corresponde. El 303 y el 390 desaparecen si no tienes operaciones con IVA.
- Lo mismo vale para los **presupuestos** (y la factura que generan) y para los **gastos** que pasas a la actividad desde «Mis gastos»: el impuesto por defecto es el de tu territorio, y puedes elegir IVA si el proveedor es de la península o Baleares.
- Si vendes a la Península o al extranjero, elige el tipo de operación **Exportación**: la factura lleva la mención de exención (art. 11 de la Ley 20/1991 en Canarias; art. 8 de la Ley 8/1991 en Ceuta y Melilla).

**IGIC (Canarias).** Tipos del Decreto Legislativo 1/2025 (texto refundido de los tributos derivados del REF): **0 %** (art. 33), **1 %** (art. 33 bis), **3 %** superreducido (art. 34), **5 %** reducido (art. 35), **7 %** general (art. 32.1), **9,5 %** (arts. 39-41), **15 %** incrementado (art. 36) y **20 %** especial (art. 37).

- **Régimen general**: el 420 suma el IGIC devengado por tipo y resta el IGIC deducible de tus facturas recibidas (bienes corrientes y bienes de inversión). Si sale negativo, la app arrastra la cantidad a compensar al trimestre siguiente; en el 4.º trimestre puedes pedir la devolución.
- **Pequeño empresario (REPEP)**: personas físicas con un volumen de operaciones del año anterior de hasta **50.000 €** (desde 2026, arts. 89-91). Facturas **sin IGIC** con la mención «Exención franquicia fiscal», sin 420 y con el **425** en enero. Elígelo en **Mi perfil → Régimen del IGIC** (solo personas físicas). El IGIC que te repercuten pasa a ser un gasto.
- **Plazos del 420**: del 1 al 20 de abril, julio y octubre, y del 1 al 31 de enero. Con domiciliación, los 15 primeros días (20 en enero). Se presenta en la sede de la ATC con certificado, DNIe o Cl@ve.

**IPSI (Ceuta y Melilla).** Ley 8/1991. Cada ciudad fija sus tipos por ordenanza (entre el 0,5 % y el 10 %); para la prestación de servicios, el tipo general es el **4 %** en las dos. Diferencias importantes:

- La cuota del IPSI que soportas por servicios, inmuebles y electricidad **no es deducible** (art. 20.3 Ley 8/1991): la app la suma a tus gastos. Si eres productor o importador con derecho a deducción, indícalo en el campo «Cuotas deducibles» del borrador.
- **Plazos**: 20 días naturales tras cada trimestre (abril, julio y octubre) y hasta el 30 de enero (Ceuta) o el 31 de enero (Melilla) para el 4.º trimestre.
- **IRPF**: si tu domicilio fiscal está en Ceuta o Melilla tienes una **deducción del 60 %** de la cuota por las rentas obtenidas allí (art. 68.4 LIRPF), y los pagos a cuenta bajan: el **130 al 8 %** (interruptor «Ceuta o Melilla» del borrador, activado por defecto) y la **retención del 6 %** en tus facturas (2,8 % si eres nuevo autónomo).

> **Qué no hace.** La app prepara el borrador con los importes de cada apartado del formulario oficial, pero no genera fichero de importación para el 420, el 425 ni el IPSI: se copian en el programa de ayuda de la ATC o en la web de tu Ciudad Autónoma. Los tipos especiales del IPSI por producto (bienes) varían según la ordenanza: revísalos en la ordenanza de tu ciudad (enlace en **Fuentes oficiales**).

### 6.12 Ventas online a particulares de otros países de la UE: ventanilla única (OSS, modelo 369)

Si vendes **a distancia productos** o prestas **servicios electrónicos, de telecomunicaciones o de radiodifusión** (descargas, SaaS, cursos online automatizados, streaming…) a **particulares** de otros países de la UE:

- Mientras el total de esas ventas en el año, sumando todos los países, no pase de **10.000 €** (y tampoco lo pasara el año anterior), aplicas el **IVA español** (arts. 68.Tres, 70.Uno.4.º y 73 LIVA).
- Por encima de 10.000 €, aplicas el **IVA del país del cliente**. Para no darte de alta en cada país, te registras en la **ventanilla única** con el formulario **035** (régimen de la Unión) y declaras ese IVA cada trimestre en el **modelo 369**, que la AEAT reparte entre los países.

**Cómo se usa en la app.**

1. En **Mi perfil y obligaciones → Ventas a particulares de otros países de la UE**, marca si estás dado de alta en la ventanilla única y desde qué fecha. Si ya vendías así antes de usar la app, indica las ventas del año pasado. La app suma tus facturas y te avisa al acercarte a los 10.000 €.
2. En **Clientes y proveedores**, marca «Operador intracomunitario (VIES)» solo si el cliente es una empresa o profesional con NIF-IVA; un particular no lo es. Si lo das de alta tu asistente de IA, se deduce del prefijo del NIF-IVA (DE…, FR…).
3. Al emitir la factura (o el presupuesto) a un cliente particular de otro país de la UE (sin NIF-IVA), elige la categoría **Venta de bienes** o **Servicios electrónicos** y el tipo de operación **Venta a un particular de otro país de la UE (ventanilla única)**. La app propone el **tipo general de IVA de ese país** (tabla TEDB de la Comisión Europea, por ejemplo 19 % Alemania, 20 % Francia). Si tu producto lleva allí un tipo reducido, cámbialo y marca «He comprobado el tipo reducido». La factura sale con «IVA de Alemania 19 %», sin retención y con la mención del régimen de la Unión.
4. La app **no te deja** usar la ventanilla única si el cliente es una empresa (eso es intracomunitaria, arts. 25 y 69 LIVA) o si no estás dado de alta. Y al revés: si ya has pasado los 10.000 € y emites esa venta con IVA español, te avisa y no la emite. Darte de alta antes de llegar al umbral equivale a optar por el IVA del país del cliente (art. 73 LIVA), con un compromiso mínimo de dos años.
5. El **369** aparece en Modelos AEAT con el desglose por país y tipo, las correcciones de trimestres anteriores y el control del umbral. Plazo: **hasta el último día del mes siguiente** al trimestre (30 de abril, 31 de julio, 31 de octubre y 31 de enero). En el 369 **no se deduce IVA soportado**: el IVA de tus compras se sigue deduciendo en el 303.
6. En el **303** esas ventas van en la casilla **123** (operaciones no sujetas por la ventanilla única) y en el **390** en la casilla **126**. En Verifactu se registran con la clave de régimen 17 y la calificación N2 (no sujeta por localización).

> Los servicios profesionales «normales» a particulares de otros países (consultoría, diseño a medida…) **no** van por la ventanilla única: siguen con IVA español (art. 69 LIVA).

### 6.13 Bienes y criptomonedas en el extranjero (modelos 720 y 721)

Menú **Bienes en el extranjero**. Si vives en España y tienes fuera:

- **Modelo 720** (Orden HAP/72/2013): cuentas en bancos extranjeros (art. 42 bis RGAT), valores, fondos, seguros y rentas (art. 42 ter) e inmuebles (art. 54 bis).
- **Modelo 721** (Orden HFP/886/2023): monedas virtuales **custodiadas** por un exchange o proveedor extranjero (art. 42 quater RGAT). Las que guardas tú (autocustodia, «wallet» propia) no se declaran.

**Qué apuntas.** Cada bien con su tipo y subtipo (las claves y subclaves oficiales), tu condición (titular, autorizado, beneficiario…), el país, la entidad (nombre, NIF o BIC y domicilio), el IBAN o identificador, la fecha de alta o compra y, si lo cancelas o vendes, la fecha de baja. Cada año, su **valor a 31 de diciembre** (en las cuentas, también el **saldo medio del último trimestre**; en las criptomonedas, las unidades, el valor unitario y la fuente de la cotización).

**Qué te dice la app.** Para cada **bloque** (cuentas · valores, fondos y seguros · inmuebles · criptomonedas):

- Si la suma supera **50.000 €** el primer año: hay que declararlo (en las cuentas basta con que lo supere el saldo a 31 de diciembre **o** el saldo medio del 4.º trimestre).
- Los años siguientes, **solo** si el bloque ha crecido **más de 20.000 €** respecto a la última declaración, y **siempre** que vendas, canceles o dejes de ser titular de un bien que declaraste.
- El borrador lista cada bien con su clave, condición, país, entidad, identificación, origen (A alta, M ya declarado, C baja) y valoraciones, que se copian en el formulario web de la Sede de la AEAT.

**Plazo**: del 1 de enero al 31 de marzo del año siguiente, solo por internet. Desde la Ley 5/2022 (tras la sentencia del TJUE C-788/19) las sanciones son las generales de los arts. 198 y 199 LGT: 20 € por dato, mínimo 300 € y máximo 20.000 €; la mitad si lo presentas tarde sin requerimiento.

> Si tributas en el País Vasco o Navarra, la declaración equivalente se presenta ante tu Hacienda Foral, no ante la AEAT.

<!-- s6 -->
## 7. Calendario y recordatorios

**Calendario** muestra los vencimientos de los modelos que tienes activados en tu perfil:

| Periodo | Modelos | Plazo |
|---|---|---|
| 1T | 303, 130/131, 111, 115, 349 | 1 al 20 de abril |
| 2T | 303, 130/131, 111, 115, 349 | 1 al 20 de julio |
| 3T | 303, 130/131, 111, 115, 349 | 1 al 20 de octubre |
| 4T | 303, 130/131, 111, 115, 349 | 1 al 30 de enero |
| Anual | 390, 190, 180 | 1 al 30 de enero |
| Anual | 347 | febrero |
| Anual | 100 (Renta) | abril a 30 de junio |

Si el último día cae en sábado, domingo o festivo nacional, el plazo se traslada al siguiente día hábil.

- Cada vencimiento muestra su estado: **En plazo**, **Próximo**, **Vencido sin marcar** o **Presentado**. Al pulsarlo se abre el modelo. Si domicilias, se indica también la fecha límite de domiciliación.
- **Añadir a mi calendario (.ics)**: descarga un archivo que puedes importar en Google Calendar, Outlook o el calendario del móvil.
- **Recordatorios por e-mail**: actívalos en **Ajustes → Apariencia** (apartado 3.2).
- **En la instalación en tu ordenador** (apartado 10.5) recibes además un **aviso del sistema** cada día con lo que vence en los próximos 2 días (puedes cambiarlo; al pulsarlo se abre la app), y Claude te lo recuerda al abrirlo y te propone hacerlo él.
- **Ayuda** tiene un filtro por comunidad autónoma con las particularidades de cada una (Canarias, País Vasco, Navarra, Ceuta y Melilla).

<!-- s7 -->
## 8. Dashboards: analizar ingresos y gastos

**Dashboards** reúne los indicadores y gráficos de tu actividad:

- **Indicadores**: ingresos, gastos, beneficio y pendiente de cobro del periodo filtrado.
- **Ingresos vs. gastos**, agrupados por día, mes o trimestre.
- **Gastos por categoría** y **Principales clientes**.
- **Facturas del periodo filtrado**: la tabla con todas las facturas que componen los datos.

**Filtros** (en una fila sobre los gráficos): **Rango rápido** (este año, año pasado, últimos 12 meses, todo), **Desde** / **Hasta**, **Agrupar**, contacto, categoría y estado (cobrada/pagada o pendiente).

**Llegar a la factura original**: haz clic en una barra o en una categoría. La tabla inferior se filtra con las facturas que componen ese dato (**Quitar selección** vuelve al total). Pulsa una factura para abrir su ficha o el icono del documento para ver el PDF o la foto original en el visor.

En el móvil, los gráficos se apilan en una sola columna.

<!-- s8 -->
## 9. Verifactu

### 9.1 Qué es

Verifactu es el sistema de la AEAT para garantizar que el software de facturación no permite alterar las facturas (Ley 11/2021 antifraude y RD 1007/2023). Cada factura emitida genera un **registro de facturación** con una **huella** SHA-256 encadenada con la del registro anterior, y la factura lleva un **código QR** con el que el cliente puede comprobarla en la AEAT. Según el calendario vigente al redactar este manual (RDL 43/2026), la obligación para autónomos comienza en 2028, pero puedes activarlo antes de forma voluntaria.

### 9.2 Activarlo

1. Completa tu NIF y tu nombre fiscal en el perfil.
2. Ve a **Ajustes → Verifactu**.
3. Elige el entorno: **Pruebas** (para probar sin efectos fiscales) o **Producción**.
4. Escribe `ACTIVAR` en la casilla de confirmación y pulsa **Activar Verifactu**.

> **Importante.** Una vez activado, Verifactu no se puede desactivar durante el ejercicio, tal como exige la normativa.

Desde ese momento:

- Cada factura que emitas genera un registro de alta con su huella y su QR.
- Cada anulación genera un registro de anulación.
- Los registros no se pueden modificar ni borrar.
- En el menú aparece la sección **Verifactu**.

### 9.3 Consultar y enviar los registros

- En **Verifactu** verás la cadena de registros con su estado (pendiente, enviado, aceptado o rechazado). **Ver registro y QR** muestra la huella, el registro anterior y el XML.
- **Enviar registros pendientes** los remite a la AEAT. Para ello el administrador debe haber instalado el certificado electrónico en el servidor y configurado la tarea programada de envío.
- La **Declaración responsable** del sistema (art. 13 RD 1007/2023) está en **Verifactu → Declaración responsable** y enlazada al pie del menú lateral.

### 9.4 País Vasco y Navarra: TicketBAI y Hacienda Foral

Si tu domicilio fiscal está en Álava, Bizkaia, Gipuzkoa o Navarra, tus impuestos se presentan ante la **Hacienda Foral** y no ante la AEAT, y Verifactu no te aplica. Elige tu territorio en **Mi perfil y obligaciones** (comunidad autónoma) o con el enlace «Elegir territorio»; la app lo deduce de tu comunidad y tu código postal. Desde entonces verás en el menú **Hacienda Foral**, la pantalla de Inicio te enseña los plazos forales y las pantallas de modelos de la AEAT te avisan de que no se presentan allí. En Inicio, «Lo que te toca» te recuerda los ficheros TicketBAI pendientes de enviar.

**País Vasco: TicketBAI.** Desde ese momento, cada factura que emitas genera un **fichero TicketBAI**: XML con la versión 1.2 de la especificación, **firmado** con firma XAdES y la política de tu Diputación, **encadenado** con la firma de la factura anterior, con su **identificador TBAI** (39 caracteres con su código de control CRC-8) y el **código QR** que se imprime en la factura. Las anulaciones generan su fichero de anulación. Los ficheros no se pueden modificar ni borrar, y la página comprueba que la cadena está íntegra.

1. El administrador del servidor configura el certificado de firma (`TICKETBAI_CERT_PEM` y `TICKETBAI_KEY_PEM`). Sin él, las facturas se registran **sin firma ni QR** y la app avisa de que no cumplen TicketBAI.
2. El software debe estar **inscrito en el registro de software TicketBAI** de tu Diputación, que da la **licencia TicketBAI**; escríbela en la página. Usa primero el entorno de **pruebas**.
3. **Enviar pendientes** remite los ficheros: en Álava y Gipuzkoa uno a uno al servicio de la Diputación; en Bizkaia dentro del **LROE** (modelo 140 si eres persona física, 240 si eres sociedad). Tu asistente de IA solo puede enviarlos con tu permiso expreso.

> **Importante.** El envío no se ha probado contra los servidores reales de las Diputaciones: hasta completar la inscripción y las pruebas de homologación, descarga los ficheros desde la tabla y consérvalos.

**Navarra.** La Hacienda Foral de Navarra ha anunciado NaTicket, pero a fecha de este manual no ha publicado ni la norma ni el formato. Mientras tanto la app guarda una **huella encadenada** de cada factura que permite demostrar que no se ha alterado, y se adaptará cuando se publique.

**Modelos, plazos y pago fraccionado foral.** La página muestra los modelos de tu Hacienda (IVA 303 —300 en Gipuzkoa hasta 2026—, 110 y 115 de retenciones, 130 de pago fraccionado, 190, 180, 347, LROE en Bizkaia; en Navarra F69, 130, 111, 115…), los próximos plazos y el **calendario del año** (orientativo, con enlace al oficial), y en el País Vasco calcula el **pago fraccionado** (5 % del rendimiento neto del penúltimo año menos las retenciones del trimestre). Los importes de IVA y retenciones que calcula la app sirven igual; el fichero se presenta en la sede de tu Hacienda Foral. Las retenciones de las nóminas usan las **tablas forales**: escribe el tipo en la ficha de cada trabajador.

### 9.5 Fuentes oficiales

En **Fuentes oficiales** tienes el repositorio de todas las normas y documentos oficiales que usa la app (BOE, AEAT, Seguridad Social, SEPE, boletines y Haciendas Forales), con su enlace, su fecha, su ámbito territorial y **qué toma la app de cada uno** (un tipo, un plazo, un formato…). Puedes buscar por palabra, tema o territorio. Al pie de las pantallas de nóminas, seguros sociales y TicketBAI hay una **Base legal** desplegable con las fuentes de esa pantalla. El repositorio completo está también en `docs/FUENTES_OFICIALES.md` y tu asistente lo consulta con la herramienta `fuentes_oficiales`.

<!-- s9 -->
## 10. Integración con IA (MCP)

El servidor MCP permite llevar **toda la aplicación desde un asistente de IA** (Claude, Grok, ChatGPT o cualquier cliente MCP): crear presupuestos y facturas, marcarlas cobradas, apuntar gastos, descargar los ficheros de la AEAT, llevar los alquileres y la Seguridad Social o cambiar los ajustes, sin abrir la web. El asistente trabaja siempre con tu token, solo sobre tus datos y con las mismas comprobaciones legales que la web.

### 10.1 Conectar un asistente

1. Ve a **Ajustes → Integración IA (MCP)**.
2. Escribe un nombre para el token (por ejemplo, «Claude portátil»). Deja activado **lectura y escritura** si quieres que el asistente pueda crear y modificar datos; desactívalo para un token de **solo lectura** (solo consultas).
3. **Copia el token en ese momento**: no se volverá a mostrar.
4. En tu asistente, añade un conector MCP remoto con la URL `https://TU_DOMINIO/mcp` y la cabecera `Authorization: Bearer <token>`. Si tu cliente solo admite servidores locales, usa el puente `mcp_stdio_bridge.py` (instrucciones en `docs/MCP.md` del repositorio).

### 10.2 Qué puede hacer

| Área | Herramientas |
|---|---|
| Situarse | panel_inicio (lo que te toca y el resumen de Inicio: empieza siempre por aquí), perfil_fiscal, guardar_perfil_fiscal |
| Clientes y proveedores | listar_contactos, obtener_contacto, guardar_contacto, eliminar_contacto |
| Presupuestos | listar_presupuestos, obtener_presupuesto, guardar_presupuesto, marcar_presupuesto_enviado, aceptar_presupuesto, facturar_presupuesto, rechazar_presupuesto, reabrir_presupuesto, duplicar_presupuesto, eliminar_presupuesto, descargar_presupuesto_pdf |
| Facturas | listar_facturas (también pendientes de cobro y vencidas), obtener_factura, crear_factura, editar_factura, emitir_factura, marcar_factura_pagada, duplicar_factura, rectificar_factura, anular_factura, eliminar_factura, descargar_factura_pdf, registrar_factura_recibida |
| Documentos | listar_documentos, descargar_documento, subir_documento, vincular_documento, eliminar_documento |
| Modelos AEAT | proximos_modelos, estado_presentaciones, calcular_modelo, info_modelo, descargar_fichero_modelo (fichero oficial BOE, PDF, CSV o JSON), guardar_borrador_modelo, marcar_modelo_presentado, desmarcar_modelo_presentado, descargar_libros_registro, calendario_fiscal, ayuda_comunidad_autonoma |
| Dashboards | resumen_ingresos_gastos |
| Mis gastos | guia_deducibilidad, registrar_gasto, registrar_gastos, clasificar_gasto, editar_gasto, eliminar_gasto, importar_facturas_a_gastos, listar_gastos, resumen_finanzas |
| Mis sociedades | listar_titulares, crear_titular, editar_titular (también archiva), eliminar_titular, guardar_miembro_titular, eliminar_miembro_titular. Las demás herramientas admiten `titular_id` para decir de quién se trata |
| Inmuebles en alquiler | listar_inmuebles, obtener_inmueble, historial_inmueble, calcular_rendimiento_alquiler, guia_gastos_alquiler, guardar_inmueble, listar_inquilinos, obtener_inquilino, guardar_inquilino, eliminar_inquilino, guardar_contrato_alquiler, actualizar_renta_alquiler, eliminar_actualizacion_renta, generar_rentas_alquiler, registrar_ingreso_inmueble, editar_ingreso_inmueble, registrar_gasto_inmueble, editar_gasto_inmueble, guardar_pendiente_inmueble, eliminar_elemento_inmueble |
| Seguridad Social | seguridad_social, guardar_datos_reta, generar_cuotas_ss, registrar_pago_seguridad_social, pagar_cuotas_vencidas_ss, editar_pago_ss, deshacer_pago_ss, eliminar_pago_ss |
| Ajustes | obtener_ajustes, guardar_datos_fiscales, guardar_serie, guardar_apariencia |
| Verifactu | estado_verifactu, obtener_registro_verifactu, activar_verifactu, enviar_verifactu |
| Contabilidad | contabilidad_resumen, plan_de_cuentas, guardar_subcuenta, eliminar_subcuenta, listar_asientos, obtener_asiento, crear_asiento, editar_asiento, eliminar_asiento, plantillas_asiento, usar_plantilla, actualizar_asientos_automaticos, libro_mayor, balance_sumas_y_saldos, balance_de_situacion, cuenta_perdidas_ganancias, cuadre_contable, liquidar_iva_trimestre, amortizaciones, contabilizar_impuesto_sociedades, cerrar_ejercicio, reabrir_ejercicio, descargar_libro_contable |
| Trámites | tramites (qué hacer, pasos y enlace oficial de cada uno) |
| Personal y nóminas | resumen_personal, obtener_trabajador, guardar_trabajador, eliminar_trabajador, tipos_contrato_laboral, guardar_contrato_laboral, extinguir_contrato_laboral (simula el finiquito antes de extinguir), calcular_nominas, listar_nominas, obtener_nomina, ajustar_nomina, cambiar_estado_nomina, eliminar_nomina, simular_nomina, calcular_retencion_irpf, seguros_sociales_trabajadores, registrar_pago_seguros_sociales, fichar_jornada, resumen_jornada, anular_fichaje, certificado_retenciones, tramites_laborales, y los PDF para firmar o enviar por correo: descargar_nomina_pdf, descargar_contrato_laboral_pdf, descargar_finiquito_pdf, descargar_certificado_retenciones_pdf |
| Hacienda Foral | resumen_foral, plazos_forales, configurar_territorio, listar_ticketbai, enviar_ticketbai (solo con tu permiso) |
| Canarias, Ceuta, Melilla, ventanilla única y bienes en el extranjero | impuesto_indirecto (IVA, IGIC o IPSI que te toca, con tipos y modelos), estado_ventanilla_unica (umbral de 10.000 € y alta), listar_bienes_extranjero (y si te toca el 720 o el 721), guardar_bien_extranjero, eliminar_bien_extranjero. crear_factura acepta `impuesto` y `pais_oss`; calcular_modelo calcula 420, 425, IPSI, 369, 720 y 721 |
| Fuentes oficiales | fuentes_oficiales (de qué norma sale cada regla, con su enlace) |
| Presentar en la AEAT | guia_presentacion_aeat (fichero, pasos, casillas a comprobar, pago y justificante), autorizar_envio_aeat (registra tu OK antes de enviar), marcar_modelo_presentado |

Ejemplos de lo que puedes pedir:

- «Hazle un presupuesto a Acme de 40 horas a 45 € y pásamelo en PDF.»
- «Acme ha aceptado el presupuesto de la web: emite la factura.»
- «¿Qué facturas tengo sin cobrar? La A2026-0012 me la han pagado hoy.»
- «Genera el fichero del 303 del cuarto trimestre para importarlo en la Sede.»
- «Registra esta factura de Iberdrola de 72,60 € del 3 de marzo» (con el PDF adjunto).
- «¿Es deducible la derrama del ascensor de mi piso alquilado?»
- «Añade la comunidad de bienes que tengo con mi hermano al 50 % y registra en ella el local.»
- «Sube un 2,2 % la renta del piso de Mayor desde el 1 de abril.» · «¿Cuánto pagaba el inquilino anterior?»
- «Da de alta a Marta con un indefinido de 24.000 € en 14 pagas y hazme las nóminas de enero.» · «¿Cuánto me cuesta contratar a alguien por 22.000 €?»
- «Calcula el finiquito de Luis si lo despido el 31 de marzo por causas objetivas; no lo extingas todavía.»
- «Mándame en PDF las nóminas de marzo y el certificado de retenciones de Luis.»
- «Estoy en Gipuzkoa: ¿qué modelos tengo este trimestre y está bien la cadena TicketBAI?»
- «¿Cuadra la contabilidad con el 303 del segundo trimestre?» · «Cierra el ejercicio 2026.»
- «¿Qué trámites tengo este mes y dónde se hacen?»
- «Presenta el 303 del cuarto trimestre en la AEAT con mi navegador; pregúntame antes de enviar.»

### 10.3 Qué no hace el asistente

- **Tu cuenta** solo se gestiona en la web, a propósito (en tu ordenador hay algunas excepciones, apartado 10.5): contraseña, doble factor y códigos de recuperación, crear o revocar tokens, «Exportar mis datos» y todo lo de administración (usuarios, roles, auditoría). Así una IA nunca puede darse acceso a sí misma.
- **Presentar ante los organismos** lo haces tú: en la AEAT el asistente prepara el fichero y te guía con un navegador, pero te identificas tú y das el «sí» antes de enviar. Las altas y bajas en la Seguridad Social y el pago de los seguros sociales (Sistema RED), Contrat@ y Certific@2 del SEPE y los modelos de las Haciendas Forales se hacen en sus sedes. La app calcula los importes, prepara los documentos y te recuerda los plazos. Las excepciones son Verifactu y TicketBAI: el asistente los envía, siempre con tu permiso.
- **Pantallas de consulta**: el manual, la privacidad y la declaración responsable de Verifactu se leen en la web. Los gráficos de Inicio y las descargas en CSV no salen como tales, pero el asistente tiene los mismos datos. El calendario `.ics` se da como enlace para suscribirte.

### 10.4 Seguridad

- Por MCP **no** se puede (en la versión en servidor; en tu ordenador, ver 10.5): cambiar la contraseña, configurar el 2FA, crear o revocar tokens, gestionar usuarios ni exportar todos tus datos. Eso solo se hace en la web, con tu sesión y tu segundo factor. Así, aunque alguien obtuviera tu token, no podría quedarse con tu cuenta ni llevarse todos tus datos de golpe.
- Las herramientas que borran, anulan o no tienen vuelta atrás (eliminar o anular, emitir una factura, enviar Verifactu o TicketBAI, cerrar el ejercicio, extinguir un contrato…) van marcadas para que tu asistente te pida confirmación. Activar Verifactu exige además que confirmes escribiendo «ACTIVAR».
- Las reglas legales son las mismas que en la web: una factura emitida no se puede editar ni borrar por MCP; se rectifica o se anula.
- Usa un token de **solo lectura** si solo quieres hacer consultas.
- Revoca un token en cuanto dejes de usarlo o si sospechas que se ha filtrado (**Revocar**).
- Cada acción de escritura hecha por un asistente queda en la auditoría con el nombre del token.

### 10.5 Instalación en tu ordenador con Claude Desktop

Además de en un servidor, puedes tener la aplicación **en tu propio ordenador** (Windows o macOS; también Linux), solo para ti y llevada desde **Claude Desktop**. Manual paso a paso: `docs/MANUAL_INSTALACION_Y_PRIMEROS_PASOS.md` del repositorio (guía técnica: `docs/INSTALACION_LOCAL.md`).

1. Copia y pega en la terminal el comando de instalación de tu sistema (está en el manual paso a paso y en el README). También puedes instalar la extensión `gestion-autonomos.mcpb` y decirle a Claude *«Instala Gestión Autónomos»*.
2. Acepta si Windows o macOS te piden permiso. La instalación conecta la app a Claude Desktop y, si lo tienes abierto, te ofrece reiniciarlo.
3. Se abre el navegador para crear tu cuenta (apartado 2.1) y configurar el 2FA.
4. Escribe *«Empieza con Gestión Autónomos»*: Claude te pregunta por tu situación y por los modelos que crees que te tocan, los compara con los que te tocan de verdad y te dice qué hacer.

Qué cambia respecto a la versión en servidor:

- **Se pone en marcha sola** al encender el ordenador, en `http://127.0.0.1:8710` (solo accesible desde tu ordenador), **se abre sola en el navegador** (una vez por inicio de sesión; díselo a Claude si prefieres que no) y **se actualiza sola** desde GitHub al arrancar y cada 24 horas.
- **Avisos de plazos** del sistema (capítulo 7). Cuando abres Claude, revisa los avisos y te propone, por ejemplo, *«¿Quieres que suba los gastos que faltan y prepare el 303?»*.
- **Claude tiene acceso completo**, sin tokens: además de todo lo del apartado 10.2, busca y lee tus facturas en tus carpetas (Descargas, Escritorio, Documentos), las registra por su ruta, guarda en *Documentos → Gestión Autónomos* los PDF y ficheros que descarga, abre la web y la Sede de la AEAT, hace copias de seguridad, exporta todos tus datos y puede restablecer tu 2FA si cambias de móvil (escribiendo «RESTABLECER»).
- **Presentar en la AEAT**: Claude prepara el fichero y abre la Sede. Tú te identificas (con certificado, Cl@ve o DNIe; Claude nunca escribe tus claves) y, o bien sigues sus pasos, o bien, si tiene acceso a un navegador, él carga el fichero y rellena por ti. Antes de **Firmar y enviar** te enseña el resultado y espera tu «sí».
- La contraseña de la web sigue escribiéndose solo en la web, y el 2FA sigue siendo obligatorio.

<!-- s10 -->
## 11. Administración, privacidad y protección de datos

### 11.1 Gestión de usuarios (administradores)

En **Usuarios** el administrador puede:

- **Crear** un usuario con una contraseña temporal. El usuario deberá cambiarla y configurar su 2FA al entrar.
- Cambiar el **rol** (administrador o usuario). Cada usuario solo ve sus propios datos; el administrador además gestiona cuentas.
- **Desactivar** o reactivar una cuenta (impide el acceso sin borrar nada).
- Antes de cualquiera de estas acciones, **confirmar su propio código 2FA** (vale 10 minutos): así una sesión de administrador abierta en un equipo desatendido no basta para tomar el control de otras cuentas.
- **Autorizar el certificado** (icono de la insignia): permite a ese usuario pasar Verifactu a producción y remitir a Hacienda con el certificado de la instalación. Hazlo solo si te ha otorgado su apoderamiento o actúas como colaborador social. Las **sociedades y comunidades de bienes** de cada usuario aparecen debajo de él, con su nombre y su NIF, y se autorizan **una a una**: cada una es un obligado tributario distinto y necesita su propio apoderamiento.
- Ver las **bajas solicitadas** por los usuarios (aparecen marcadas en la lista) para atenderlas en el plazo de un mes.
- **Restablecer 2FA** o **Restablecer contraseña** cuando alguien pierde el acceso. Al hacerlo se cierran las sesiones abiertas de ese usuario y, con la contraseña, se revocan sus tokens del asistente de IA. La contraseña temporal se muestra una sola vez.
- **Eliminar** un usuario. Solo es posible si no tiene documentación dentro del plazo legal de conservación: facturas y registros de facturación de los últimos 6 años, o nóminas y registro de jornada de los últimos 4. En ese caso se borran todos sus datos y archivos. Si la tiene, desactiva la cuenta (sus datos quedan bloqueados, sin más uso que su conservación) y elimínala cuando venzan los plazos.

Un administrador no puede cambiar su propio rol, desactivarse ni eliminarse.

**Auditoría** registra los inicios de sesión, los fallos, la emisión y anulación de facturas, las presentaciones, los cambios de seguridad y las acciones de administración y las escrituras hechas por asistentes de IA, con fecha e IP. El administrador ve el detalle de los eventos de seguridad; de las operaciones de negocio de otros usuarios solo ve el tipo y la fecha. Las direcciones IP se borran al año y los eventos a los cinco años.

Si faltan los datos del titular del servicio (aviso legal y privacidad), el administrador ve un aviso en Inicio hasta que se completan en el fichero `.env`.

### 11.2 Tus derechos sobre tus datos (RGPD)

- **Acceso y portabilidad**: en **Ajustes → Seguridad → Exportar mis datos** introduce tu código 2FA y descarga un ZIP con todos tus datos en JSON, todos tus documentos y los libros registro de cada ejercicio.
- **Rectificación**: puedes corregir tus datos y los de tus contactos en cualquier momento (salvo facturas emitidas, que se corrigen con una rectificativa).
- **Supresión**: pídela en **Ajustes → Seguridad → Darme de baja** (con tu código 2FA) o escribiendo al titular del servicio (su contacto está en el aviso legal). Puedes retirar la solicitud mientras no se haya tramitado. Si tu cuenta no contiene documentación sujeta a conservación legal se elimina por completo; si la contiene, se desactiva y los datos quedan bloqueados hasta que vencen los plazos.
- El **Aviso legal**, la **Política de privacidad y cookies** y las **Condiciones de uso** están enlazados al pie del menú lateral, en la portada y en la pantalla de inicio de sesión. La primera vez que entras (y cuando cambian) la aplicación te pide que aceptes las condiciones; la fecha queda registrada en tu cuenta. La aplicación solo usa una cookie técnica de sesión: no hay cookies de analítica ni de publicidad.
- **Sesiones**: al cerrar sesión o cambiar la contraseña se cierran también las sesiones abiertas en otros dispositivos.
- **Datos de tus trabajadores**: el número de afiliación, el IBAN, la discapacidad, el NIF del cónyuge, los hijos y ascendientes y las notas se guardan cifrados.
- **Tokens del asistente de IA**: se crean de solo lectura y con caducidad (90 días por defecto; puedes elegir 30 días, 1 año o sin caducidad). En el registro de actividad queda una línea por token y día con las consultas realizadas.

<!-- s11 -->
## 12. Cumplimiento normativo

| Norma | Cómo la cumple la aplicación |
|---|---|
| RD 1619/2012 (Reglamento de facturación) | Contenido obligatorio validado al emitir; numeración correlativa por serie sin huecos; serie propia de rectificativas; límites de simplificadas; menciones de exención, ISP y operaciones intracomunitarias; orden cronológico |
| Ley 58/2003 General Tributaria (art. 29.2.j) y RD 1007/2023 (Verifactu) | Facturas emitidas inalterables; registros encadenados con huella SHA-256, QR y declaración responsable; remisión a la AEAT en el entorno de producción (el sistema funciona solo como «VERI*FACTU», por lo que no lleva el registro de eventos de la modalidad no verificable) |
| Orden HAC/1177/2024 | Especificaciones técnicas de los registros, la huella y el QR Verifactu |
| Órdenes de aprobación de cada modelo | Ficheros en el formato de diseño de registro publicado por la AEAT (ISO-8859-1, posiciones fijas) |
| Arts. 62 a 70 RIVA | Libros registro de facturas expedidas y recibidas en el formato electrónico común de la AEAT |
| Art. 66 LGT y art. 30 del Código de Comercio | Conservación: no se pueden borrar facturas emitidas ni usuarios con facturas |
| RGPD (UE) 2016/679 y LOPDGDD 3/2018 | Política de privacidad, minimización, exportación de datos (portabilidad), supresión, cifrado del secreto 2FA, contraseñas con Argon2, registro de auditoría |
| LSSI 34/2002 (art. 22.2) | Solo cookie técnica de sesión; no requiere consentimiento |
| Ley 27/2014 del Impuesto sobre Sociedades (arts. 26, 29, 40, 105; DT 44.ª) | Tipos por tamaño y año, compensación de bases negativas, pagos fraccionados en sus dos modalidades, reserva de nivelación |
| Real Decreto Legislativo 1/2010 (Ley de Sociedades de Capital) y Ley 14/2013 | Plazos de formulación, junta, depósito de cuentas y legalización de libros en el calendario |
| Real Decreto-ley 43/2026 | Gastos de difícil justificación de 2026, porcentaje del 130 desde 2027 y exención del 130 para rendimientos bajos |
| Estatuto de los Trabajadores (RDLeg 2/2015) y RDL 32/2021 | Modalidades de contrato y sus límites, periodo de prueba, jornada, vacaciones, registro de jornada, pagas extra, finiquito e indemnizaciones |
| LGSS (RDLeg 8/2015), Orden PJC/297/2026 y RDL 3/2026 | Bases mínimas y máximas, tipos de cotización, MEI, cotización de solidaridad y contratos de corta duración |
| RD 126/2026 y RD 1013/2026 (SMI 2026 y 2027) | Control del salario mínimo en cada contrato |
| Art. 80-89 RIRPF y algoritmo de retenciones de la AEAT 2026/2027 | Tipo de retención de cada nómina con regularización; modelos 111 y 190 (clave A) y certificado de retenciones |
| Orden ESS/2098/2014 | Recibo individual de salarios |
| Normativa TicketBAI de Álava, Bizkaia y Gipuzkoa | Fichero XML 1.2, firma XAdES con la política de cada Diputación, encadenamiento, identificador TBAI con CRC-8, QR y envío (REST o LROE) |

**Lo que sigue siendo responsabilidad tuya**

- Que los datos que introduces (fechas, importes, tipos de IVA, contactos) sean correctos.
- Elegir los modelos que te corresponden y presentarlos en plazo.
- Validar los ficheros en la Sede Electrónica antes de presentarlos. La AEAT puede cambiar el diseño de un modelo para un ejercicio nuevo; la aplicación indica en cada modelo el diseño que aplica.
- Hacer copias de seguridad periódicas (exporta tus datos, o pide al administrador que copie la base de datos y la carpeta de documentos).

<!-- s12 -->
## 13. Preguntas frecuentes, solución de problemas y glosario

### Preguntas frecuentes

**El código 2FA siempre da error.** Comprueba que la hora del móvil está en automático. Cada código solo vale una vez: espera al siguiente.

**He perdido el móvil.** Entra con un código de recuperación y pulsa **Reconfigurar 2FA**. Si tampoco tienes los códigos, pide a un administrador que restablezca tu 2FA.

**No me deja emitir una factura.** Lee el mensaje rojo: indica el dato que falta (normalmente, el domicilio o el NIF del cliente) o que la fecha es anterior a la última factura de la serie.

**Me equivoqué en una factura emitida.** No se puede editar: crea una rectificativa (apartado 4.4).

**¿El presupuesto cuenta en el IVA?** No. Solo cuenta la factura que generas al aceptarlo, y solo cuando está emitida (no en borrador).

**Marqué una factura como cobrada por error.** Ábrela y pulsa **Marcar como no cobrada**, o pulsa **Sí** en su fila del listado para volver a **No**.

**La AEAT rechaza el fichero al importarlo.** Revisa el perfil fiscal (NIF, apellidos y nombre) y los NIF de los contactos, y vuelve a descargarlo. Comprueba que el ejercicio y el periodo coinciden con los del formulario. Si persiste, usa el borrador PDF para copiar las casillas a mano y comunica el error al administrador.

**El 130 me sale negativo.** No se devuelve: preséntalo como «negativo». La aplicación lo descontará en los siguientes trimestres del mismo año.

**¿Por qué no está en el 347 una factura?** Porque el cliente no supera 3.005,06 € en el año, o porque la operación ya se declara en otro modelo (intracomunitarias en el 349, retenciones en el 190 o el 180).

**¿Por qué la factura de un servicio de marzo aparece en el 1T si la emití en abril?** Porque indicaste la fecha de operación: el IVA se devenga cuando se presta el servicio.

**¿Por qué no me deja deducir el IBI entero de mi piso alquilado?** Porque solo estuvo alquilado parte del año: los gastos de los días vacíos no se deducen. La ficha deduce la parte de los días alquilados.

**Mis intereses y reparaciones superan lo que cobro de alquiler.** Se deducen hasta los ingresos del inmueble; el resto queda pendiente y la app lo aplica en los 4 años siguientes (pestaña **Pendientes**).

**¿Por qué la cuota de autónomos sale en Facturas y en Mis gastos?** Es el mismo pago visto desde dos sitios: en Facturas cuenta como gasto de la actividad (130, Renta, libros) y en Mis gastos forma parte de tus finanzas. No se suma dos veces.

**Mi asistente clasificó mal un gasto.** Ábrelo, cambia la etiqueta y guarda: quedará como clasificado por ti. Si ya lo había registrado como factura, corrige o elimina la factura en Facturas.

**No soy autónomo, ¿me sirve la app?** Sí: marca «No soy autónomo» en Mi perfil y usa Mis gastos, Inmuebles en alquiler y la Renta. Los modelos de autónomo desaparecen del calendario.

**No me llegan los recordatorios.** Actívalos en **Ajustes → Apariencia** y confirma con el administrador que el correo y la tarea diaria están configurados.

### Glosario

| Término | Significado |
|---|---|
| AEAT | Agencia Estatal de Administración Tributaria |
| Base de cotización | Importe sobre el que se calcula la cuota de autónomo (tu cuota = base × tipo) |
| Base imponible | Importe de la factura antes de impuestos |
| Presupuesto | Oferta al cliente con precio y condiciones; no tiene efectos fiscales hasta que se factura |
| CSV | Código seguro de verificación del justificante de presentación |
| Estimación directa simplificada | Régimen de IRPF por ingresos menos gastos reales, con un 5 % adicional de gastos de difícil justificación |
| Formato BOE | Fichero de texto de posiciones fijas que la AEAT publica para cada modelo |
| DUA | Documento único administrativo de las importaciones; permite deducir el IVA pagado en aduana |
| Libros registro unificados | Libros de IVA e IRPF en un solo Excel con el formato de la AEAT, importables en Renta WEB y en el 130 |
| Huella | Resumen criptográfico (SHA-256) que encadena los registros Verifactu |
| Atribución de rentas | Régimen de las comunidades de bienes: la entidad no paga impuesto sobre la renta; la reparte entre sus comuneros y cada uno la declara |
| Imputación de rentas inmobiliarias | Renta que se declara por un inmueble urbano no alquilado ni usado como vivienda habitual (1,1 % o 2 % del valor catastral) |
| ISP | Inversión del sujeto pasivo: el cliente declara el IVA en lugar del vendedor |
| IVA repercutido / soportado | El que cobras en tus facturas / el que pagas en tus gastos |
| MEI | Mecanismo de Equidad Intergeneracional: cotización adicional (0,90 % en 2026) |
| MCP | Model Context Protocol, el estándar para conectar asistentes de IA con aplicaciones |
| Rendimiento del capital inmobiliario | Lo que ganas al alquilar un inmueble: ingresos menos gastos deducibles y amortización |
| RETA | Régimen Especial de Trabajadores Autónomos de la Seguridad Social |
| Regularización (RETA) | Ajuste anual entre lo cotizado y lo que correspondía a tus rendimientos reales |
| Recargo de equivalencia | Régimen de IVA de los comerciantes minoristas |
| Rectificativa | Factura que corrige otra ya emitida |
| Retención de IRPF | Parte del pago que el cliente adelanta a Hacienda en tu nombre |
| Referencia catastral | Código de 20 caracteres que identifica un inmueble en el Catastro |
| ROI | Registro de Operadores Intracomunitarios, necesario para facturar sin IVA a empresas de la UE |
| Zona de mercado residencial tensionado | Zona declarada por la comunidad autónoma según la Ley 12/2023 de vivienda; da derecho a reducciones mayores |
| Tarifa plana | Cuota reducida de 80 € al mes (más el MEI) para nuevos autónomos durante 12 meses, ampliable |
| TOTP | Código temporal de 6 dígitos de la app de autenticación |
