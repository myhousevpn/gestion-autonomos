# Modelos AEAT — cómo calcula la app cada uno

Código: `app/fiscal/calculators.py` (cálculo), `app/fiscal/catalog.py` (textos y URLs oficiales), `app/fiscal/calendar.py` (plazos).

**Fuente de datos**: facturas emitidas en estado *emitida* o *pagada* (los borradores y las anuladas no cuentan) y todas las facturas recibidas, por **fecha de expedición**. Las casillas siguen los formularios vigentes en 2025-2026; contrástalas siempre con el formulario oficial antes de presentar.

| Modelo | Origen de los datos | Datos adicionales que pide la app | Casillas principales |
|---|---|---|---|
| **303** | Emitidas nacionales por tipo de IVA; recibidas deducibles (× % deducible); intracomunitarias e ISP autorrepercutidas | Cuotas a compensar de periodos anteriores (se sugiere desde el 303 anterior marcado «a compensar») | 01-09, 10-13, 27, 28-31, 36-39, 45, 46, 64-66, 110, 78, 87, 69, 71; informativas 59, 60, 122, 124 |
| **390** | Suma de los cuatro 303 + volumen de operaciones | — | Totales por casilla + 108 |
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

## Próxima fase propuesta: ficheros en formato BOE

La AEAT publica cada año los **diseños de registro** (ficheros posicionales que se importan en el formulario web con «Importar»). La arquitectura está preparada para añadir, por modelo, una definición de campos (posición, longitud, tipo) que genere el fichero a partir del mismo `CalcResult`. Hay que validarlo con los diseños oficiales del ejercicio concreto antes de usarlo.
