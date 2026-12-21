# Modelos AEAT — cómo calcula la app cada uno

Código: `app/fiscal/calculators.py` (cálculo), `app/fiscal/catalog.py` (textos y URLs oficiales), `app/fiscal/calendar.py` (plazos).

**Fuente de datos**: facturas emitidas en estado *emitida* o *pagada* (los borradores y las anuladas no cuentan) y todas las facturas recibidas. Las emitidas se imputan por la **fecha de la operación** (devengo; la de expedición si no consta) y las recibidas por la **fecha de la factura**; las retenciones practicadas a proveedores y arrendadores (111, 115, 190 y 180), por la **fecha de pago** si consta. Los abonos de proveedores van a «Rectificación de deducciones» (casillas 40-41 del 303). Las casillas siguen los formularios vigentes en 2025-2026; contrástalas siempre con el formulario oficial antes de presentar.

| Modelo | Origen de los datos | Datos adicionales que pide la app | Casillas principales |
|---|---|---|---|
| **303** | Emitidas nacionales por tipo de IVA (0/2/4/5/10/21 %), recargo por tipo, rectificativas en 14-15; recibidas deducibles (× % deducible); intracomunitarias e ISP autorrepercutidas | Cuotas a compensar (se encadenan con la casilla 87 del 303 anterior); complementaria; domiciliación | 01-09, 150-155, 165-167, 10-15, 16-26, 156-170, 27, 28-31, 36-39, 45, 46, 64-66, 110, 78, 87, 69, 70, 71; informativas 59, 60, 120, 122 |
| **390** | Todas las facturas del año con la numeración propia del 390 | Compensación del ejercicio anterior | 01-06, 700, 21-26, 545-552, 27-34, 35-47, 48-65, 190-638 (por tipo), 84-86, 95-98, 662, 99-110, 232 |
| **130** | Acumulado desde el 1 de enero: ingresos (base), gastos deducibles, retenciones soportadas; trimestres anteriores recalculados | Amortizaciones, 5 % difícil justificación (EDS, máx. 2.000 €; 2026: 10 % y 3.000 €, RDL 43/2026, también en el 4T); porcentaje del 20 % (19 % desde 2027 si la cifra de negocios de la última Renta presentada —para 2027, la de 2025— fue < 250.000 €), deducción vivienda, complementaria. Rendimiento neto del año anterior (perfil) para la minoración de la casilla 13 | 01-07, 12-19 |
| **131** | Retenciones del trimestre | Rendimiento neto previo según módulos, nº de asalariados (2/3/4 %) | 01-07 |
| **111** | Recibidas con retención que no son alquiler (clave G) | Nóminas: perceptores, importe y retenciones | 01-03, 07-09, 28, 30 |
| **190** | Resumen anual de las anteriores por perceptor | — | Perceptores con NIF, clave, base y retención |
| **115** | Recibidas de categoría «Alquiler» con retención | Complementaria | 01-03, 05 |
| **180** | Resumen anual por arrendador | Referencia catastral (ficha del proveedor) | Arrendadores e inmuebles |
| **349** | Facturas con operación «intracomunitaria» | Clave opcional por factura (E/S/A/I; si no, se deduce de la categoría) | Operadores por NIF-IVA y clave |
| **347** | Terceros > 3.005,06 € IVA incluido, excluidas operaciones con retención (190/180), intracomunitarias (349) y exportaciones; en módulos solo adquisiciones | — | Por tercero y clave A/B, con desglose trimestral |
| **100** | Rendimiento de la actividad del año + pagos fraccionados + retenciones | Amortizaciones | Resumen para contrastar con Renta WEB |
| **184** | Comunidades de bienes y demás entidades en atribución de rentas: facturas del año (con difícil justificación si todos los comuneros son personas físicas) y rendimiento de sus inmuebles sin la reducción del art. 23.2 | Amortizaciones; comuneros con porcentaje y fechas (en Mis sociedades) | AI, AG, ADJ, AN, II, IG, IN, RET, INCN y tabla por comunero |
| **036** | Resumen del perfil fiscal | — | Datos censales |
| **200** | Facturas del año (I1 cifra de negocios, G1 gastos con factura) y retenciones soportadas; pagos fraccionados presentados o calculados | Otros ingresos, gastos de personal, amortizaciones, otros gastos, ajustes ±, bases negativas (límite 70 %, mínimo 1 M€), reservas de capitalización y nivelación (ERD), deducciones, otras retenciones, complementaria | RC, BIP, BIN, BI, T*/Q* por tramo, CI, CL, RET, B202, PF, CD, RES |
| **202** | Cuota: casilla B202 del 200 presentado (o estimado) del último ejercicio vencido. Base: facturas acumuladas desde el 1 de enero | Base 40.2 manual; en modalidad de base, los mismos datos contables del 200 | Cuota: 01-03 (18 %). Base: BASE, P*/I* (5/7 del tipo, por defecto; 19/20 por exceso con INCN ≥ 10 M€), RET, PA, RES |
| **123** | — | Dividendos, intereses, perceptores, porcentaje (19 %) | DIV, INT, RET |
| **193** | Suma de los 123 guardados o presentados del año | — | 01-02 y tabla por trimestre |
| **232** | Terceros con > 250.000 € en el año (para revisar vinculación) | — | Tabla de candidatos |

## Supuestos y simplificaciones conocidas

- **Criterio de devengo** por fecha de factura (no se implementa el régimen especial del criterio de caja).
- **Prorrata** de IVA, régimen simplificado de IVA, REAGP y bienes usados no se calculan automáticamente.
- **Bienes de inversión**: su IVA va a las casillas 30-31/38-39, pero en el IRPF no se imputan como gasto; introduce la amortización en el campo correspondiente.
- **Tipos especiales** (0 %, 2 %, 5 %, 7,5 %) se agrupan en una fila «otros tipos» con aviso para revisar la casilla exacta del formulario.
- **Modelo 349** trimestral; si tus entregas de bienes superan 50.000 € por trimestre, debe ser mensual.
- **Sociedades**: si la sociedad lleva la contabilidad en la app, el 200 y el 202 por base parten de la cuenta de pérdidas y ganancias (casilla 00325) y suman los gastos marcados como no deducibles; si no, se estiman con facturas y datos añadidos. No se calculan el pago mínimo del 23 % (INCN ≥ 10 M€), consolidación fiscal, regímenes especiales (cooperativas, SOCIMI, ZEC…) ni ejercicios no naturales en el calendario (solo aviso).
- **Calendario**: festivos nacionales; los autonómicos/locales podrían alargar un día algún plazo (la app nunca avisa tarde).

## Ficheros en formato oficial (botón «Descargar fichero»)

Cada diseño se ha comprobado **campo a campo (posición y longitud)** contra el fichero oficial de la AEAT con las
herramientas de `tools/` (ver «Verificación» más abajo).

| Modelo | Fichero | Cómo se presenta | Diseño aplicado |
|---|---|---|---|
| 303 | `303.txt` — páginas 01, 03 y DID | Formulario → **Importar** | DR303e26v101.xlsx (2026) |
| 130 | `130.txt` | Formulario → Importar | DR130e15v12.xls (Orden HAP/258/2015) |
| 131 | `131.txt` — páginas 01 y DID | Formulario → Importar | DR131_2026.xlsx (2026). Si procede la minoración de la casilla 09 la app no genera el fichero (el diseño exige un código de tramo no publicado en el propio diseño): se presenta en el formulario |
| 111 | `111.txt` | Formulario → Importar | dr111e16v18.xls (v1.8) — sin CRLF final |
| 115 | `115.txt` | Formulario → Importar | DR115e15v13.xls — sin CRLF final |
| 390 | `390.txt` — páginas 01-07 | Formulario → Importar | dr390e2025.xlsx para 2025; **dr390e2026.xlsx** para 2026 (nuevo campo de gasolinas en pág. 1, casilla [112] en pág. 6, CNAE de 4 posiciones en pág. 7) |
| 190 | Registros de 500 + CRLF | Presentación mediante fichero | Ejercicio 2025 (Orden HAC/1431/2025); **2026: Orden HAC/1310/2026** (campo 395-407) |
| 180 | Registros de 500 | Presentación mediante fichero | DR_Mod_180 (Orden HFP/1284/2023) |
| 347 | Registros de 500 | Presentación mediante fichero | Ejercicio 2025 y siguientes (Orden HAC/1431/2025, BDNS) |
| 349 | Registros de 500 | Presentación mediante fichero | Orden HAC/174/2020 (con registros de rectificación de periodos anteriores) |
| 100 | Libros registro XLSX | Renta WEB → «Importar Libros Registro» | Formato electrónico común (LSI.xlsx, 01-01-2026) |
| 036 | — | Formulario web de la Sede | — |
| 200 | — | Sociedades WEB (necesita balance y cuenta de pérdidas y ganancias) | — |
| 202, 123, 193, 232 | — | Formulario web de la Sede (copiar casillas del borrador) | — |
| 369 | — | Formulario web de la Sede (régimen de la Unión, país por país) | Orden HAC/610/2021 |
| 720 | — | Formulario web de la Sede (un registro por bien) | Orden HAP/72/2013 |
| 721 | — | Formulario web de la Sede (un registro por moneda virtual) | Orden HFP/886/2023 |
| 420, 425 | — | Programa de ayuda y sede de la Agencia Tributaria Canaria (copiar los apartados del borrador) | Decreto Legislativo 1/2025 (Canarias) |
| IPSI | — | Sede o registro de la Ciudad Autónoma de Ceuta o de Melilla | Ley 8/1991 y ordenanzas de cada ciudad |

Las autoliquidaciones se descargan como `<modelo>.txt`, el nombre que esperan los formularios (nota 2 de los diseños
111, 115 y 130: «se espera que el fichero esté localizado en C:\AEAT\ y que su nombre sea 130.txt»).

Reglas de formato (Manual de uso de diseños de registro de la AEAT): ISO-8859-1, mayúsculas sin acentos (se conservan Ñ y
Ç), texto alineado a la izquierda con blancos, números alineados a la derecha con ceros y sin coma decimal, negativos con
«N» en la primera posición, y los campos numéricos sin contenido a ceros. Los diseños están en
`app/fiscal/boe/layouts/<modelo>.json`; un diseño de un ejercicio concreto se guarda como `<modelo>_<año>.json` y se
aplica a ese ejercicio y a los siguientes (`390_2026.json`, `190_2026.json`).

### Verificación

`tools/build_390_2026.py` y `tools/build_190_2026.py` documentan los cambios de diseño de 2026. Los tests de
`tests/test_boe.py` comprueban longitudes, posiciones, codificación, el diseño por ejercicio y los campos nuevos.

## Libros registro (IVA + IRPF) y Renta WEB

`Modelos AEAT → Libros registro` y las tarjetas de los modelos 100, 130 y 303 descargan los **libros unificados de IVA e
IRPF** en el formato electrónico común de la AEAT (especificaciones 2025-2026 y LSI.xlsx de 01-01-2026):

* Hojas `EXPEDIDAS_INGRESOS`, `RECIBIDAS_GASTOS` y `BIENES-INVERSIÓN`, con la cabecera de 3 filas de la plantilla
  oficial (`app/fiscal/libros_cabeceras.json`, copiada literalmente) y los datos desde la fila 4.
* Fichero `Ejercicio + NIF + T + titular.xlsx` (T = libros unificados), máximo 4 MB.
* Claves oficiales: actividad (A05, A03…), epígrafe IAE, tipo de factura, **concepto de ingreso (I01…) y de gasto
  (G01…)** —elegido en cada factura o derivado de la categoría—, clave de operación, calificación (S1, S2, N1, N2) y
  causa de exención (E1-E6), NIF-IVA (tipo 02) y documentos de terceros países (04), retenciones una sola vez por
  factura, numeración de recepción correlativa (con serie propia para los asientos «SF» sin factura, como la cuota de
  autónomos G45) y el inmueble (situación y referencia catastral) en los alquileres de local (clave 12).
* **Renta WEB**: importando el libro del ejercicio se rellenan las casillas de rendimientos de actividades económicas en
  estimación directa (ingresos 0171-0179, gastos 0181-0227 según el concepto) y las retenciones (apartado M). Se puede
  añadir la amortización anual como asiento GY8.
* **Modelo 130**: libros del 1 de enero al último día del trimestre («Importar Libros Registro» del formulario).

La declaración completa de la Renta (modelo 100) se confecciona en Renta WEB: incluye rentas y circunstancias personales
que la app no conoce, así que la app no genera el XML del modelo 100.
