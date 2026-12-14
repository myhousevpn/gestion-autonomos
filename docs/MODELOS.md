# Modelos AEAT — cómo calcula la app cada uno

Código: `app/fiscal/calculators.py` (cálculo), `app/fiscal/catalog.py` (textos y URLs oficiales), `app/fiscal/calendar.py` (plazos).

**Fuente de datos**: facturas emitidas en estado *emitida* o *pagada* (los borradores y las anuladas no cuentan) y todas las facturas recibidas, por **fecha de expedición**. Las casillas siguen los formularios vigentes en 2025-2026; contrástalas siempre con el formulario oficial antes de presentar.

| Modelo | Origen de los datos | Datos adicionales que pide la app | Casillas principales |
|---|---|---|---|
| **303** | Emitidas nacionales por tipo de IVA (0/2/4/5/10/21 %), recargo por tipo, rectificativas en 14-15; recibidas deducibles (× % deducible); intracomunitarias e ISP autorrepercutidas | Cuotas a compensar (se encadenan con la casilla 87 del 303 anterior); complementaria; domiciliación | 01-09, 150-155, 165-167, 10-15, 16-26, 156-170, 27, 28-31, 36-39, 45, 46, 64-66, 110, 78, 87, 69, 70, 71; informativas 59, 60, 120, 122 |
| **390** | Todas las facturas del año con la numeración propia del 390 | Compensación del ejercicio anterior | 01-06, 700, 21-26, 545-552, 27-34, 35-47, 48-65, 190-638 (por tipo), 84-86, 95-98, 662, 99-110, 232 |
| **130** | Acumulado desde el 1 de enero: ingresos (base), gastos deducibles, retenciones soportadas; trimestres anteriores recalculados | Amortizaciones, 5 % difícil justificación (EDS, máx. 2.000 €), deducción vivienda, complementaria. Rendimiento neto del año anterior (perfil) para la minoración de la casilla 13 | 01-07, 12-19 |
| **131** | Retenciones del trimestre | Rendimiento neto previo según módulos, nº de asalariados (2/3/4 %) | 01-07 |
| **111** | Recibidas con retención que no son alquiler (clave G) | Nóminas: perceptores, importe y retenciones | 01-03, 07-09, 28, 30 |
| **190** | Resumen anual de las anteriores por perceptor | — | Perceptores con NIF, clave, base y retención |
| **115** | Recibidas de categoría «Alquiler» con retención | Complementaria | 01-03, 05 |
| **180** | Resumen anual por arrendador | Referencia catastral (ficha del proveedor) | Arrendadores e inmuebles |
| **349** | Facturas con operación «intracomunitaria» | Clave opcional por factura (E/S/A/I; si no, se deduce de la categoría) | Operadores por NIF-IVA y clave |
| **347** | Terceros > 3.005,06 € IVA incluido, excluidas operaciones con retención (190/180), intracomunitarias (349) y exportaciones; en módulos solo adquisiciones | — | Por tercero y clave A/B, con desglose trimestral |
| **100** | Rendimiento de la actividad del año + pagos fraccionados + retenciones | Amortizaciones | Resumen para contrastar con Renta WEB |
| **036** | Resumen del perfil fiscal | — | Datos censales |

## Supuestos y simplificaciones conocidas

- **Criterio de devengo** por fecha de factura (no se implementa el régimen especial del criterio de caja).
- **Prorrata** de IVA, régimen simplificado de IVA, REAGP y bienes usados no se calculan automáticamente.
- **Bienes de inversión**: su IVA va a las casillas 30-31/38-39, pero en el IRPF no se imputan como gasto; introduce la amortización en el campo correspondiente.
- **Tipos especiales** (0 %, 2 %, 5 %, 7,5 %) se agrupan en una fila «otros tipos» con aviso para revisar la casilla exacta del formulario.
- **Modelo 349** trimestral; si tus entregas de bienes superan 50.000 € por trimestre, debe ser mensual.
- **Calendario**: festivos nacionales; los autonómicos/locales podrían alargar un día algún plazo (la app nunca avisa tarde).

## Ficheros en formato oficial (botón «Descargar fichero»)

| Modelo | Tipo de fichero | Cómo se presenta | Diseño aplicado |
|---|---|---|---|
| 303 | `<T3030…>` con páginas 01, 03 y DID (IBAN) | Formulario de la Sede → **Importar** | Vigente desde 01/01/2026 |
| 130 | `<T1300…>` | Formulario → Importar | Orden HAP/258/2015 |
| 111 | `<T1110…>` | Formulario → Importar | Orden EHA/3127/2009 (2016+) |
| 115 | `<T1150…>` | Formulario → Importar | Orden EHA/3435/2007 (2016+) |
| 390 | `<T3900…>` páginas 01-07 | Formulario → Importar | Ejercicio 2025 y siguientes |
| 190 | Registros de 500 posiciones + CRLF | Presentación mediante fichero | Orden HAC/1431/2025 |
| 180 | Registros de 500 posiciones | Presentación mediante fichero | Orden HFP/1284/2023 |
| 347 | Registros de 500 posiciones | Presentación mediante fichero | Ejercicio 2025 y siguientes |
| 349 | Registros de 500 posiciones | Presentación mediante fichero | 2016 y siguientes |
| 100 | — | Renta WEB (no admite importar ficheros) | — |
| 036 | — | Formulario web de la Sede | — |
| 131 | Pendiente (DR131_2026.xlsx) | Copiar casillas del borrador | — |

Reglas de formato (Manual de uso de diseños de registro de la AEAT): ISO-8859-1, mayúsculas sin acentos (se conservan Ñ y Ç), texto alineado a la izquierda con blancos, números alineados a la derecha con ceros y sin coma decimal, negativos con «N» en la primera posición. Los diseños están en `app/fiscal/boe/layouts/*.json`; su origen y el conversor están en `tools/build_boe_layouts.py` (estructura tomada de OCA/l10n-spain, verificada contra los PDF oficiales en el caso del 347 y el 180). Los tests `tests/test_boe.py` comprueban longitudes, posiciones y codificación.

## Libros registro

`Modelos AEAT → Libros registro` descarga un Excel con las hojas EXPEDIDAS y RECIBIDAS según el «Formato electrónico común de Libros Registro de IVA e IRPF» de la AEAT (nombre: ejercicio + NIF + «C» + nombre). Las columnas de códigos opcionales (concepto de ingreso/gasto, clave de operación) se dejan vacías. Valídalo con el servicio de la Sede antes de importarlo en Pre303.
