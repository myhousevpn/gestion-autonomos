# Fuentes oficiales

Todas las reglas, importes, tipos y formatos que usa la aplicación salen de estas publicaciones oficiales. La misma lista está en la app (menú **Fuentes oficiales**) y en el asistente de IA (herramienta `fuentes_oficiales`).

Las normas del BOE enlazan a su texto consolidado. «Consultada» indica la fecha en que se leyó la fuente para programar o actualizar la regla.

## Facturación

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Ley 37/1992, del Impuesto sobre el Valor Añadido](https://www.boe.es/eli/es/l/1992/12/28/37/con) · BOE · Jefatura del Estado · 28/12/1992 | Estatal | Tipos de IVA, operaciones intracomunitarias, inversión del sujeto pasivo, exenciones, deducciones y bienes de inversión. | — |
| [Real Decreto 1619/2012, Reglamento de facturación](https://www.boe.es/eli/es/rd/2012/11/30/1619/con) · BOE · Ministerio de Hacienda · 30/11/2012 | Estatal | Contenido obligatorio de las facturas, facturas simplificadas, rectificativas, numeración por series y plazo de expedición. | — |
| [Real Decreto 1007/2023, requisitos de los sistemas informáticos de facturación (Verifactu)](https://www.boe.es/eli/es/rd/2023/12/05/1007/con) · BOE · Ministerio de Hacienda · 05/12/2023 | Estatal | Registros de facturación encadenados con huella, QR en la factura, declaración responsable del productor del software y modalidad VERI*FACTU. | — |
| [Ley 58/2003, General Tributaria](https://www.boe.es/eli/es/l/2003/12/17/58/con) · BOE · Jefatura del Estado · 17/12/2003 | Estatal | Prescripción (4 años, art. 66), obligación de conservar justificantes, recargos por presentación fuera de plazo (art. 27) e infracciones del art. 201 bis (software de facturación). | — |

## Verifactu (territorio común)

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Real Decreto 1007/2023, requisitos de los sistemas informáticos de facturación (Verifactu)](https://www.boe.es/eli/es/rd/2023/12/05/1007/con) · BOE · Ministerio de Hacienda · 05/12/2023 | Estatal | Registros de facturación encadenados con huella, QR en la factura, declaración responsable del productor del software y modalidad VERI*FACTU. | — |
| [Orden HAC/1177/2024, especificaciones técnicas de Verifactu](https://www.boe.es/eli/es/o/2024/10/17/hac1177/con) · BOE · Ministerio de Hacienda · 17/10/2024 | Estatal | Formato XML de los registros de alta y anulación, cálculo de la huella (SHA-256), contenido del QR y servicios web de remisión. | — |
| [Real Decreto-ley 43/2026: aplazamiento de Verifactu y medidas para autónomos](https://www.boe.es/eli/es/rdl/2026/11/24/43) · BOE · Jefatura del Estado · 24/11/2026 (BOE 25/11/2026) | Estatal | Nueva fecha de uso obligatorio de sistemas Verifactu: 6 de octubre de 2028 (modifica la DF 4.ª del RD 1007/2023). Medidas tributarias para autónomos desde 2027 (pago fraccionado del 130). | 16/12/2026 |
| [Sede AEAT · Sistemas Informáticos de Facturación y VERI*FACTU](https://sede.agenciatributaria.gob.es/Sede/iva/sistemas-informaticos-facturacion-verifactu.html) · Agencia Tributaria | Estatal | Servicios de envío, entorno de pruebas, validaciones y preguntas frecuentes. | 16/12/2026 |
| [Ley 58/2003, General Tributaria](https://www.boe.es/eli/es/l/2003/12/17/58/con) · BOE · Jefatura del Estado · 17/12/2003 | Estatal | Prescripción (4 años, art. 66), obligación de conservar justificantes, recargos por presentación fuera de plazo (art. 27) e infracciones del art. 201 bis (software de facturación). | — |

## TicketBAI y Batuz (País Vasco)

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Programa TicketBAI (Gobierno Vasco y Diputaciones Forales)](https://www.euskadi.eus/ticketbai) · Gobierno Vasco | País Vasco | Qué es TicketBAI, a quién obliga y acceso a los registros de software de las tres Haciendas Forales. | 16/12/2026 |
| [TicketBAI: especificaciones técnicas y funcionales (v1.1)](https://www.euskadi.eus/contenidos/informacion/ticketbai/es_14815/adjuntos/2020.851_TicketBAI_Especificaciones_v_1_1.pdf) · Gobierno Vasco | País Vasco | Estructura del fichero TicketBAI (cabecera, sujetos, factura, huella), encadenamiento con la firma de la factura anterior y datos del software. | 16/12/2026 |
| [Anexo V: código TicketBAI y código QR](https://web.araba.eus/documents/d/araba/anexo-v-1-pdf) · Diputación Foral de Álava | Álava | Identificador TBAI de 39 caracteres (NIF, fecha, 13 primeros caracteres de la firma y CRC-8 de polinomio 0x07), QR con id, s, nf, i y cr, tamaño de 30 a 40 mm y nivel de corrección M. | 16/12/2026 |
| [Política de firma TicketBAI de Álava](https://ticketbai.araba.eus/tbai/sinadura/) · Diputación Foral de Álava | Álava | Firma XAdES-EPES de los ficheros y política aplicable. | — |
| [Política de firma TicketBAI de Gipuzkoa](https://www.gipuzkoa.eus/ticketbai/sinadura) · Diputación Foral de Gipuzkoa | Gipuzkoa | Firma XAdES (ETSI EN 319 132-1) con la política de Gipuzkoa. | 16/12/2026 |
| [Anexo IV: envío de los ficheros TicketBAI (Gipuzkoa)](https://www.gipuzkoa.eus/documents/2456431/13761128/Anexo+IV.pdf/79d4cafc-eeaf-0b73-d4a9-3eb70c68034a) · Diputación Foral de Gipuzkoa | Gipuzkoa | Servicio REST de alta y anulación y su respuesta. | 16/12/2026 |
| [Batuz: TicketBAI y Libro Registro de Operaciones Económicas (Bizkaia)](https://www.batuz.eus/) · Diputación Foral de Bizkaia | Bizkaia | En Bizkaia las facturas TicketBAI se envían dentro del LROE: modelo 140 (personas físicas) y modelo 240 (entidades). | 16/12/2026 |
| [Hacienda de Bizkaia · presentación de declaraciones y modelos](https://www.bizkaia.eus/es/tramites-tributarios-profesional/presentacion-declaraciones-y-modelos-tributarios) · Diputación Foral de Bizkaia | Bizkaia | Modelos 140/240 (LROE), 110 y 115 (retenciones), 303 (IVA), 130 (pago fraccionado). | 16/12/2026 |
| [Calendario fiscal 2026 de Bizkaia](https://www.bizkaia.eus/documents/d/guest/calendario-fiscal-2026) · Diputación Foral de Bizkaia | Bizkaia | Plazos 1-25 del mes siguiente (IVA, retenciones, pago fraccionado) y LROE trimestral. | 16/12/2026 |
| [Hacienda Foral de Álava · cuestiones generales 2026](https://web.araba.eus/documents/d/araba/a_cuestiones-generales_2026_es-pdf) · Diputación Foral de Álava | Álava | Modelos que se presentan por internet en Álava (110, 115A, 130, 303…). | 16/12/2026 |
| [Orden Foral 418/2026 de Gipuzkoa: nuevo modelo 303 de IVA](https://www.gipuzkoa.eus/es/web/ogasuna) · Diputación Foral de Gipuzkoa · 24/11/2026 | Gipuzkoa | Desde enero de 2027 Gipuzkoa usa el modelo 303 (sustituye a los modelos 300, 310, 370, 320 y 330). | 16/12/2026 |
| [Circular 1/2026 de la Dirección de Administración Tributaria: pagos a cuenta del IRPF en las tres Diputaciones Forales](https://www.euskadi.eus/contenidos/informacion/documentos_dat/es_14815/adjuntos/CIRCULAR-1-2026-cas.pdf) · Gobierno Vasco · 07/01/2026 | País Vasco | Tablas de retención de los rendimientos del trabajo de Álava, Bizkaia y Gipuzkoa para 2026 (distintas de las estatales). | 16/12/2026 |

## Navarra (Hacienda Foral)

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Hacienda Foral de Navarra](https://hacienda.navarra.es/) · Gobierno de Navarra | Navarra | Sede para presentar F69 (IVA), 130, retenciones, Renta y Sociedades (S90) en Navarra. | — |
| [Orden Foral 280/2006: modelo F-69 de IVA trimestral](https://noticias.juridicas.com/base_datos/CCAA/na-o280-2006-eha.html) · Gobierno de Navarra · 15/09/2006 | Navarra | En Navarra el IVA trimestral se declara en el modelo F69 en los 20 primeros días naturales del mes siguiente. | 16/12/2026 |
| [Orden Foral 40/2009 (modificada por la OF 23/2026): modelo 130 de Navarra](https://bon.navarra.es/) · Gobierno de Navarra · 18/03/2009 · 11/03/2026 | Navarra | Pago fraccionado del IRPF de Navarra, solo por vía electrónica. | 16/12/2026 |
| [NaTicket: futuro sistema de control de la facturación de Navarra](https://hacienda.navarra.es/) · Hacienda Foral de Navarra | Navarra | Anunciado en el Plan de Lucha contra el Fraude 2025-2027. A 16/12/2026 no hay decreto foral, especificación técnica ni fecha de obligatoriedad publicados: la app conserva un registro encadenado interno de cada factura y se adaptará cuando se publique. | 16/12/2026 |
| [Impuesto sobre Sociedades en Navarra (modelo S90)](https://sede.agenciatributaria.gob.es/Sede/impuesto-sobre-sociedades/campana-sociedades/informacion-sobre-haciendas-forales/navarra.html) · Agencia Tributaria · información foral | Navarra | Modelo S90 y plazo del día 1 del quinto mes al 25 del séptimo mes tras el cierre. | 16/12/2026 |

## IVA

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Ley 37/1992, del Impuesto sobre el Valor Añadido](https://www.boe.es/eli/es/l/1992/12/28/37/con) · BOE · Jefatura del Estado · 28/12/1992 | Estatal | Tipos de IVA, operaciones intracomunitarias, inversión del sujeto pasivo, exenciones, deducciones y bienes de inversión. | — |
| [Real Decreto 1624/1992, Reglamento del IVA](https://www.boe.es/eli/es/rd/1992/12/29/1624/con) · BOE · Ministerio de Economía y Hacienda · 29/12/1992 | Estatal | Plazos de autoliquidación (art. 71), libros registro de IVA (art. 62 y ss.). | — |
| [Ley 58/2003, General Tributaria](https://www.boe.es/eli/es/l/2003/12/17/58/con) · BOE · Jefatura del Estado · 17/12/2003 | Estatal | Prescripción (4 años, art. 66), obligación de conservar justificantes, recargos por presentación fuera de plazo (art. 27) e infracciones del art. 201 bis (software de facturación). | — |
| [Orden Foral 418/2026 de Gipuzkoa: nuevo modelo 303 de IVA](https://www.gipuzkoa.eus/es/web/ogasuna) · Diputación Foral de Gipuzkoa · 24/11/2026 | Gipuzkoa | Desde enero de 2027 Gipuzkoa usa el modelo 303 (sustituye a los modelos 300, 310, 370, 320 y 330). | 16/12/2026 |
| [Orden Foral 280/2006: modelo F-69 de IVA trimestral](https://noticias.juridicas.com/base_datos/CCAA/na-o280-2006-eha.html) · Gobierno de Navarra · 15/09/2006 | Navarra | En Navarra el IVA trimestral se declara en el modelo F69 en los 20 primeros días naturales del mes siguiente. | 16/12/2026 |
| [Modelo 303 — IVA. Autoliquidación trimestral](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G414.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 303. 1T: del 1 al 20 de abril · 2T: del 1 al 20 de julio · 3T: del 1 al 20 de octubre · 4T: del 1 al 30 de enero del año siguiente. Si domicilias el pago, el plazo acaba 5 días antes. | — |
| [Modelo 390 — IVA. Declaración-resumen anual](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G412.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 390. Del 1 al 30 de enero del año siguiente (junto con el 303 del 4.º trimestre). | — |

## IRPF de la actividad

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Real Decreto-ley 43/2026: aplazamiento de Verifactu y medidas para autónomos](https://www.boe.es/eli/es/rdl/2026/11/24/43) · BOE · Jefatura del Estado · 24/11/2026 (BOE 25/11/2026) | Estatal | Nueva fecha de uso obligatorio de sistemas Verifactu: 6 de octubre de 2028 (modifica la DF 4.ª del RD 1007/2023). Medidas tributarias para autónomos desde 2027 (pago fraccionado del 130). | 16/12/2026 |
| [Ley 35/2006, del Impuesto sobre la Renta de las Personas Físicas](https://www.boe.es/eli/es/l/2006/11/28/35/con) · BOE · Jefatura del Estado · 28/11/2006 | Estatal | Rendimientos de actividades (art. 27-32), del trabajo (art. 17-20, reducción del art. 20), mínimos personales y familiares (art. 56-61), escala, rentas exentas (indemnizaciones por despido, art. 7.e) y rendimientos del capital inmobiliario (art. 22-23). | — |
| [Real Decreto 439/2007, Reglamento del IRPF](https://www.boe.es/eli/es/rd/2007/03/30/439/con) · BOE · Ministerio de Economía y Hacienda · 30/03/2007 | Estatal | Pagos fraccionados (art. 109-112: 20 % del 130, 2 % de minoración), procedimiento general de retención sobre rendimientos del trabajo (art. 80-89: límites excluyentes del art. 81, límite del 43 % y tipo mínimo del 2 % del art. 86, regularización del art. 87), tipos de retención de profesionales (15 % / 7 %) y arrendamientos (19 %), y certificado de retenciones (art. 108). | — |
| [Ley 58/2003, General Tributaria](https://www.boe.es/eli/es/l/2003/12/17/58/con) · BOE · Jefatura del Estado · 17/12/2003 | Estatal | Prescripción (4 años, art. 66), obligación de conservar justificantes, recargos por presentación fuera de plazo (art. 27) e infracciones del art. 201 bis (software de facturación). | — |
| [Modelo 130 — IRPF. Pago fraccionado (estimación directa)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G601.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 130. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-30 de enero del año siguiente. | — |
| [Modelo 131 — IRPF. Pago fraccionado (estimación objetiva / módulos)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G602.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 131. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-30 de enero. | — |
| [Modelo 100 — Declaración de la Renta (IRPF anual)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G229.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 100. Campaña de Renta: normalmente desde principios de abril hasta el 30 de junio del año siguiente. Si sale a pagar y domicilias, hasta unos días antes del 30 de junio. | — |
| [Modelo 111 — Retenciones de trabajo y actividades profesionales](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GH01.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 111. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-20 de enero. | — |
| [Modelo 115 — Retenciones por alquiler de inmuebles urbanos](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GH02.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 115. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-20 de enero. | — |
| [Modelo 123 — Retenciones sobre dividendos e intereses](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GH04.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 123. Del 1 al 20 de abril, julio y octubre, y del 1 al 20 de enero (4.º trimestre), solo en los trimestres en que hayas pagado esas rentas. Grandes empresas: mensual. | — |

## Retenciones e ingresos a cuenta

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Ley 35/2006, del Impuesto sobre la Renta de las Personas Físicas](https://www.boe.es/eli/es/l/2006/11/28/35/con) · BOE · Jefatura del Estado · 28/11/2006 | Estatal | Rendimientos de actividades (art. 27-32), del trabajo (art. 17-20, reducción del art. 20), mínimos personales y familiares (art. 56-61), escala, rentas exentas (indemnizaciones por despido, art. 7.e) y rendimientos del capital inmobiliario (art. 22-23). | — |
| [Real Decreto 439/2007, Reglamento del IRPF](https://www.boe.es/eli/es/rd/2007/03/30/439/con) · BOE · Ministerio de Economía y Hacienda · 30/03/2007 | Estatal | Pagos fraccionados (art. 109-112: 20 % del 130, 2 % de minoración), procedimiento general de retención sobre rendimientos del trabajo (art. 80-89: límites excluyentes del art. 81, límite del 43 % y tipo mínimo del 2 % del art. 86, regularización del art. 87), tipos de retención de profesionales (15 % / 7 %) y arrendamientos (19 %), y certificado de retenciones (art. 108). | — |
| [Algoritmo de cálculo del tipo de retención del IRPF 2026 (versión 10/09/2026)](https://sede.agenciatributaria.gob.es/static_files/Sede/Programas_ayuda/Retenciones/2026/Algoritmo%20Retenciones-2026_10sept.pdf) · Agencia Tributaria · 10/09/2026 | Estatal | Paso a paso oficial que la app reproduce: gastos deducibles (2.000 €), reducción por rendimientos del trabajo (7.302 € hasta 14.852 €), mínimos (5.550 €, descendientes 2.400/2.700/4.000/4.500 €, menores de 3 años 2.800 €), escala de retenciones, límites excluyentes, límite del 43 %, truncado del tipo a dos decimales. | 16/12/2026 |
| [Algoritmo de cálculo del tipo de retención del IRPF 2027](https://sede.agenciatributaria.gob.es/static_files/Sede/Programas_ayuda/Retenciones/2027/ALGORITMO_2027.pdf) · Agencia Tributaria · 18/11/2026 | Estatal | Para las nóminas desde enero de 2027: reducción de la cuota por perceptores del SMI (REDUSMI: 1.033,58 € hasta 18.004 € de retribución, que baja 0,20 € por euro hasta 23.171,89 €), restada antes del límite del 43 %. | 16/12/2026 |
| [Real Decreto-ley 38/2026: medidas para que el SMI de 2027 no tribute](https://www.boe.es/eli/es/rdl/2026/11/17/38) · BOE · Jefatura del Estado · 17/11/2026 | Estatal | Nueva reducción en la retención de los perceptores del SMI (art. 85.3 RIRPF). | 16/12/2026 |
| [Cuadro de tipos de retención del IRPF 2026](https://sede.agenciatributaria.gob.es/static_files/Sede/Programas_ayuda/Retenciones/2026/CUADRO_TIPOS_RETENCION_IRPF_2026.pdf) · Agencia Tributaria · 2026 | Estatal | Tipos por clase de renta y claves del modelo 190 (A trabajo, G profesionales). | 16/12/2026 |
| [Modelo 145: comunicación de datos del perceptor al pagador](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G603.shtml) · Agencia Tributaria | Estatal | Datos personales y familiares que el trabajador entrega a la empresa para calcular su retención. | — |
| [Servicio de cálculo de retenciones (AEAT)](https://sede.agenciatributaria.gob.es/Sede/irpf/retenciones-ingresos-cuenta-pagos-fraccionados.html) · Agencia Tributaria | Estatal | Contraste de los tipos de retención que calcula la app. | — |
| [Circular 1/2026 de la Dirección de Administración Tributaria: pagos a cuenta del IRPF en las tres Diputaciones Forales](https://www.euskadi.eus/contenidos/informacion/documentos_dat/es_14815/adjuntos/CIRCULAR-1-2026-cas.pdf) · Gobierno Vasco · 07/01/2026 | País Vasco | Tablas de retención de los rendimientos del trabajo de Álava, Bizkaia y Gipuzkoa para 2026 (distintas de las estatales). | 16/12/2026 |
| [Modelo 130 — IRPF. Pago fraccionado (estimación directa)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G601.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 130. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-30 de enero del año siguiente. | — |
| [Modelo 131 — IRPF. Pago fraccionado (estimación objetiva / módulos)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G602.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 131. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-30 de enero. | — |
| [Modelo 100 — Declaración de la Renta (IRPF anual)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G229.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 100. Campaña de Renta: normalmente desde principios de abril hasta el 30 de junio del año siguiente. Si sale a pagar y domicilias, hasta unos días antes del 30 de junio. | — |
| [Modelo 111 — Retenciones de trabajo y actividades profesionales](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GH01.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 111. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-20 de enero. | — |
| [Modelo 190 — Resumen anual de retenciones (111)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI10.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 190. Del 1 al 31 de enero del año siguiente. | — |
| [Modelo 115 — Retenciones por alquiler de inmuebles urbanos](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GH02.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 115. 1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-20 de enero. | — |
| [Modelo 180 — Resumen anual de retenciones por alquileres (115)](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI00.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 180. Del 1 al 31 de enero del año siguiente. | — |
| [Modelo 349 — Operaciones intracomunitarias](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI28.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 349. Trimestral: 1T 1-20 de abril · 2T 1-20 de julio · 3T 1-20 de octubre · 4T 1-30 de enero. Mensual si las entregas de bienes superan 50.000 € en el trimestre. | — |
| [Modelo 347 — Operaciones con terceras personas](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI27.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 347. Del 1 al 28 (o 29) de febrero del año siguiente. | — |
| [Modelo 123 — Retenciones sobre dividendos e intereses](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GH04.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 123. Del 1 al 20 de abril, julio y octubre, y del 1 al 20 de enero (4.º trimestre), solo en los trimestres en que hayas pagado esas rentas. Grandes empresas: mensual. | — |
| [Modelo 193 — Resumen anual de retenciones sobre capital mobiliario](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI12.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 193. Del 1 al 31 de enero del año siguiente. | — |
| [Modelo 232 — Operaciones vinculadas](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI43.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 232. En el mes siguiente a los 10 meses posteriores al cierre: si es el año natural, del 1 al 30 de noviembre. | — |

## Impuesto sobre Sociedades

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Ley 27/2014, del Impuesto sobre Sociedades](https://www.boe.es/eli/es/l/2014/11/27/27/con) · BOE · Jefatura del Estado · 27/11/2014 | Estatal | Tipos (general, microempresas y entidades de nueva creación), amortizaciones (tabla del art. 12), gastos no deducibles (art. 15), pagos fraccionados (art. 40), retenciones del capital mobiliario. | — |
| [Impuesto sobre Sociedades en Navarra (modelo S90)](https://sede.agenciatributaria.gob.es/Sede/impuesto-sobre-sociedades/campana-sociedades/informacion-sobre-haciendas-forales/navarra.html) · Agencia Tributaria · información foral | Navarra | Modelo S90 y plazo del día 1 del quinto mes al 25 del séptimo mes tras el cierre. | 16/12/2026 |
| [Modelo 200 — Impuesto sobre Sociedades. Declaración anual](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GE04.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 200. En los 25 días naturales siguientes a los 6 meses posteriores al cierre del ejercicio: si coincide con el año natural, del 1 al 25 de julio del año siguiente (si domicilias, 5 días antes). | — |
| [Modelo 202 — Impuesto sobre Sociedades. Pagos fraccionados](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GE00.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 202. Del 1 al 20 de abril, octubre y diciembre (si domicilias, hasta el 15). El de abril se calcula con el 200 de hace dos años (el del año anterior aún no ha vencido) y los de octubre y diciembre con el 200 presentado en julio. | — |

## Contabilidad y libros

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Real Decreto 1515/2007, Plan General de Contabilidad de Pymes](https://www.boe.es/eli/es/rd/2007/11/16/1515/con) · BOE · Ministerio de Economía y Hacienda · 16/11/2007 | Estatal | Cuadro de cuentas, definiciones y relaciones contables, modelos de balance y de pérdidas y ganancias. | — |
| [Código de Comercio (art. 25 a 49: contabilidad de los empresarios)](https://www.boe.es/buscar/act.php?id=BOE-A-1885-6627) · BOE · 22/08/1885 | Estatal | Libro diario y de inventarios y cuentas anuales, legalización y conservación durante 6 años (art. 30). | — |

## Registro Mercantil

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Código de Comercio (art. 25 a 49: contabilidad de los empresarios)](https://www.boe.es/buscar/act.php?id=BOE-A-1885-6627) · BOE · 22/08/1885 | Estatal | Libro diario y de inventarios y cuentas anuales, legalización y conservación durante 6 años (art. 30). | — |
| [Real Decreto Legislativo 1/2010, Ley de Sociedades de Capital](https://www.boe.es/eli/es/rdlg/2010/07/02/1/con) · BOE · 02/07/2010 | Estatal | Formulación (3 meses), aprobación (6 meses) y depósito de las cuentas anuales (1 mes desde la aprobación). | — |
| [Colegio de Registradores · depósito de cuentas y legalización de libros (D2 / Legalia 2)](https://www.registradores.org/) · Colegio de Registradores de España | Estatal | Programas oficiales para depositar las cuentas anuales y legalizar los libros. | — |

## Seguridad Social (autónomos)

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Real Decreto Legislativo 8/2015, Ley General de la Seguridad Social](https://www.boe.es/eli/es/rdlg/2015/10/30/8/con) · BOE · 30/10/2015 | Estatal | Bases y tipos de cotización del Régimen General (art. 19 y 147), mecanismo de equidad intergeneracional (DT 43.ª), cotización adicional de solidaridad (DT 42.ª), tarifa de accidentes de trabajo (DA 61.ª), RETA y cotización por ingresos reales; incapacidad temporal (art. 169-176: prestación del 60 % desde el 4.º día y del 75 % desde el 21.º en contingencias comunes, 75 % desde el día siguiente a la baja en las profesionales, y pago a cargo de la empresa de los días 4 a 15; art. 102 sobre el pago delegado) y exención de cotización de las indemnizaciones (art. 147.2). | — |
| [Orden PJC/297/2026, de cotización a la Seguridad Social para 2026](https://www.boe.es/buscar/act.php?id=BOE-A-2026-7296) · BOE · 30/03/2026 (BOE 31/03/2026) | Estatal | Base máxima 5.101,20 €/mes; bases mínimas por grupo (grupo 1: 1.989,30 €, grupo 2: 1.649,70 €, grupo 3: 1.435,20 €, grupos 4-7: 1.424,40 €, grupos 8-11: 47,48 €/día); contingencias comunes 23,60 % + 4,70 %; desempleo 5,50 % + 1,55 % (indefinidos) o 6,70 % + 1,60 % (temporales); FOGASA 0,20 %; formación profesional 0,60 % + 0,10 %; MEI 0,75 % + 0,15 %; horas extra por fuerza mayor 12 % + 2 %; solidaridad 1,15 %/1,25 %/1,46 %; cotización adicional de 33,62 € en contratos de 30 días o menos; bases mínimas por hora a tiempo parcial. | 16/12/2026 |
| [Real Decreto-ley 3/2026: referencias de cotización para 2026](https://www.boe.es/buscar/act.php?id=BOE-A-2026-2548) · BOE · Jefatura del Estado · 03/02/2026 | Estatal | Bases mínimas ligadas al SMI + 1/6, tope máximo, MEI y solidaridad hasta la Ley de Presupuestos. | 16/12/2026 |
| [Import@ss: portal de la Tesorería General de la Seguridad Social](https://portal.seg-social.gob.es/wps/portal/importass/importass) · TGSS | Estatal | Alta de autónomos y de empleados del hogar, cuotas y certificados. | — |
| [Ley 20/2007, del Estatuto del Trabajo Autónomo](https://www.boe.es/eli/es/l/2007/07/11/20/con) · BOE · 11/07/2007 | Estatal | Encuadramiento en el RETA, tarifa plana y protección del autónomo. | — |
| [Real Decreto-ley 13/2022, cotización de autónomos por ingresos reales](https://www.boe.es/eli/es/rdl/2022/07/26/13/con) · BOE · 26/07/2022 | Estatal | Tramos de rendimientos, bases mínimas y máximas y regularización anual del RETA. | — |

## Contratos y obligaciones laborales

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Real Decreto 126/2026, salario mínimo interprofesional 2026](https://www.boe.es/buscar/act.php?id=BOE-A-2026-3815) · BOE · Ministerio de Trabajo · 18/02/2026 | Estatal | SMI 2026: 40,70 €/día o 1.221 €/mes (17.094 €/año). | 16/12/2026 |
| [Real Decreto 1013/2026, salario mínimo interprofesional 2027](https://www.boe.es/buscar/act.php?id=BOE-A-2026-24189) · BOE · Ministerio de Trabajo · 18/11/2026 | Estatal | SMI 2027: 42,87 €/día o 1.286 €/mes (18.004 €/año), desde el 1/1/2027. | 16/12/2026 |
| [Real Decreto Legislativo 2/2015, Estatuto de los Trabajadores](https://www.boe.es/eli/es/rdlg/2015/10/23/2/con) · BOE · 23/10/2015 | Estatal | Forma y contenido del contrato (art. 8), período de prueba (art. 14), contratos de duración determinada (art. 15) y formativos (art. 11), salario y pagas extra (art. 26-31), recibo de salarios (art. 29), jornada y registro de jornada (art. 34), vacaciones mínimas de 30 días (art. 38), extinción e indemnizaciones (art. 49, 53 y 56). | — |
| [Real Decreto-ley 32/2021, reforma laboral](https://www.boe.es/eli/es/rdl/2021/12/28/32/con) · BOE · Jefatura del Estado · 28/12/2021 | Estatal | Modalidades vigentes: indefinido, fijo discontinuo, circunstancias de la producción, sustitución y contratos formativos; cotización adicional de contratos cortos. | — |
| [Real Decreto-ley 8/2019 (registro diario de jornada, art. 34.9 ET)](https://www.boe.es/eli/es/rdl/2019/03/08/8/con) · BOE · 08/03/2019 | Estatal | Registro diario con hora de inicio y fin, conservado 4 años y a disposición del trabajador y de la Inspección. | — |
| [Ley 31/1995, de Prevención de Riesgos Laborales](https://www.boe.es/eli/es/l/1995/11/08/31/con) · BOE · 08/11/1995 | Estatal | Evaluación de riesgos y organización de la prevención antes de contratar. | — |
| [Real Decreto 84/1996, Reglamento de inscripción de empresas, afiliación, altas y bajas](https://www.boe.es/eli/es/rd/1996/01/26/84/con) · BOE · 26/01/1996 | Estatal | Inscripción de la empresa (código de cuenta de cotización), alta del trabajador antes de empezar y baja en 3 días. | — |
| [Sistema RED de la Seguridad Social](https://sede.seg-social.gob.es/wps/portal/sede/sede/EmpresasyProfesionales/red) · Tesorería General de la Seguridad Social | Estatal | Altas, bajas y liquidación mensual de cuotas (RLC/RNT) de la empresa. | — |
| [Contrat@: comunicación de contratos al SEPE](https://www.sepe.es/HomeSepe/empresas/comunica-contratacion.html) · Servicio Público de Empleo Estatal | Estatal | Comunicar el contenido del contrato en los 10 días siguientes a firmarlo. | — |
| [Contratos de trabajo: modalidades, claves y modelos (SEPE, sección Empresas)](https://www.sepe.es/HomeSepe/empresas.html) · Servicio Público de Empleo Estatal | Estatal | Modelos oficiales y claves de contrato (100, 200, 300, 402, 410, 420, 421…). | — |
| [Certific@2: certificado de empresa para el SEPE (sección Empresas)](https://www.sepe.es/HomeSepe/empresas.html) · Servicio Público de Empleo Estatal | Estatal | Envío del certificado de empresa al terminar un contrato. | — |
| [Ley Orgánica 3/2018, de Protección de Datos Personales](https://www.boe.es/eli/es/lo/2018/12/05/3/con) · BOE · 05/12/2018 | Estatal | Información a los trabajadores y deber de confidencialidad en los contratos. | — |

## Nóminas y cotización de trabajadores

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Ley 35/2006, del Impuesto sobre la Renta de las Personas Físicas](https://www.boe.es/eli/es/l/2006/11/28/35/con) · BOE · Jefatura del Estado · 28/11/2006 | Estatal | Rendimientos de actividades (art. 27-32), del trabajo (art. 17-20, reducción del art. 20), mínimos personales y familiares (art. 56-61), escala, rentas exentas (indemnizaciones por despido, art. 7.e) y rendimientos del capital inmobiliario (art. 22-23). | — |
| [Real Decreto 439/2007, Reglamento del IRPF](https://www.boe.es/eli/es/rd/2007/03/30/439/con) · BOE · Ministerio de Economía y Hacienda · 30/03/2007 | Estatal | Pagos fraccionados (art. 109-112: 20 % del 130, 2 % de minoración), procedimiento general de retención sobre rendimientos del trabajo (art. 80-89: límites excluyentes del art. 81, límite del 43 % y tipo mínimo del 2 % del art. 86, regularización del art. 87), tipos de retención de profesionales (15 % / 7 %) y arrendamientos (19 %), y certificado de retenciones (art. 108). | — |
| [Algoritmo de cálculo del tipo de retención del IRPF 2026 (versión 10/09/2026)](https://sede.agenciatributaria.gob.es/static_files/Sede/Programas_ayuda/Retenciones/2026/Algoritmo%20Retenciones-2026_10sept.pdf) · Agencia Tributaria · 10/09/2026 | Estatal | Paso a paso oficial que la app reproduce: gastos deducibles (2.000 €), reducción por rendimientos del trabajo (7.302 € hasta 14.852 €), mínimos (5.550 €, descendientes 2.400/2.700/4.000/4.500 €, menores de 3 años 2.800 €), escala de retenciones, límites excluyentes, límite del 43 %, truncado del tipo a dos decimales. | 16/12/2026 |
| [Algoritmo de cálculo del tipo de retención del IRPF 2027](https://sede.agenciatributaria.gob.es/static_files/Sede/Programas_ayuda/Retenciones/2027/ALGORITMO_2027.pdf) · Agencia Tributaria · 18/11/2026 | Estatal | Para las nóminas desde enero de 2027: reducción de la cuota por perceptores del SMI (REDUSMI: 1.033,58 € hasta 18.004 € de retribución, que baja 0,20 € por euro hasta 23.171,89 €), restada antes del límite del 43 %. | 16/12/2026 |
| [Real Decreto-ley 38/2026: medidas para que el SMI de 2027 no tribute](https://www.boe.es/eli/es/rdl/2026/11/17/38) · BOE · Jefatura del Estado · 17/11/2026 | Estatal | Nueva reducción en la retención de los perceptores del SMI (art. 85.3 RIRPF). | 16/12/2026 |
| [Modelo 145: comunicación de datos del perceptor al pagador](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G603.shtml) · Agencia Tributaria | Estatal | Datos personales y familiares que el trabajador entrega a la empresa para calcular su retención. | — |
| [Servicio de cálculo de retenciones (AEAT)](https://sede.agenciatributaria.gob.es/Sede/irpf/retenciones-ingresos-cuenta-pagos-fraccionados.html) · Agencia Tributaria | Estatal | Contraste de los tipos de retención que calcula la app. | — |
| [Real Decreto Legislativo 8/2015, Ley General de la Seguridad Social](https://www.boe.es/eli/es/rdlg/2015/10/30/8/con) · BOE · 30/10/2015 | Estatal | Bases y tipos de cotización del Régimen General (art. 19 y 147), mecanismo de equidad intergeneracional (DT 43.ª), cotización adicional de solidaridad (DT 42.ª), tarifa de accidentes de trabajo (DA 61.ª), RETA y cotización por ingresos reales; incapacidad temporal (art. 169-176: prestación del 60 % desde el 4.º día y del 75 % desde el 21.º en contingencias comunes, 75 % desde el día siguiente a la baja en las profesionales, y pago a cargo de la empresa de los días 4 a 15; art. 102 sobre el pago delegado) y exención de cotización de las indemnizaciones (art. 147.2). | — |
| [Orden PJC/297/2026, de cotización a la Seguridad Social para 2026](https://www.boe.es/buscar/act.php?id=BOE-A-2026-7296) · BOE · 30/03/2026 (BOE 31/03/2026) | Estatal | Base máxima 5.101,20 €/mes; bases mínimas por grupo (grupo 1: 1.989,30 €, grupo 2: 1.649,70 €, grupo 3: 1.435,20 €, grupos 4-7: 1.424,40 €, grupos 8-11: 47,48 €/día); contingencias comunes 23,60 % + 4,70 %; desempleo 5,50 % + 1,55 % (indefinidos) o 6,70 % + 1,60 % (temporales); FOGASA 0,20 %; formación profesional 0,60 % + 0,10 %; MEI 0,75 % + 0,15 %; horas extra por fuerza mayor 12 % + 2 %; solidaridad 1,15 %/1,25 %/1,46 %; cotización adicional de 33,62 € en contratos de 30 días o menos; bases mínimas por hora a tiempo parcial. | 16/12/2026 |
| [Real Decreto-ley 3/2026: referencias de cotización para 2026](https://www.boe.es/buscar/act.php?id=BOE-A-2026-2548) · BOE · Jefatura del Estado · 03/02/2026 | Estatal | Bases mínimas ligadas al SMI + 1/6, tope máximo, MEI y solidaridad hasta la Ley de Presupuestos. | 16/12/2026 |
| [Real Decreto 126/2026, salario mínimo interprofesional 2026](https://www.boe.es/buscar/act.php?id=BOE-A-2026-3815) · BOE · Ministerio de Trabajo · 18/02/2026 | Estatal | SMI 2026: 40,70 €/día o 1.221 €/mes (17.094 €/año). | 16/12/2026 |
| [Real Decreto 1013/2026, salario mínimo interprofesional 2027](https://www.boe.es/buscar/act.php?id=BOE-A-2026-24189) · BOE · Ministerio de Trabajo · 18/11/2026 | Estatal | SMI 2027: 42,87 €/día o 1.286 €/mes (18.004 €/año), desde el 1/1/2027. | 16/12/2026 |
| [Real Decreto 2064/1995, Reglamento de cotización y liquidación](https://www.boe.es/eli/es/rd/1995/12/22/2064/con) · BOE · 22/12/1995 | Estatal | Cómputo de la base (prorrata de pagas extra, art. 23), conceptos que no cotizan y plazo de ingreso de las cuotas (mes siguiente). | — |
| [Real Decreto Legislativo 2/2015, Estatuto de los Trabajadores](https://www.boe.es/eli/es/rdlg/2015/10/23/2/con) · BOE · 23/10/2015 | Estatal | Forma y contenido del contrato (art. 8), período de prueba (art. 14), contratos de duración determinada (art. 15) y formativos (art. 11), salario y pagas extra (art. 26-31), recibo de salarios (art. 29), jornada y registro de jornada (art. 34), vacaciones mínimas de 30 días (art. 38), extinción e indemnizaciones (art. 49, 53 y 56). | — |
| [Orden ESS/2098/2014, modelo de recibo individual de salarios](https://www.boe.es/eli/es/o/2014/11/06/ess2098/con) · BOE · 06/11/2014 | Estatal | Estructura de la nómina que genera la app: devengos, deducciones, bases de cotización y aportación de la empresa. | — |
| [Tarifa de primas por accidentes de trabajo y enfermedades profesionales (DA 61.ª LGSS)](https://www.boe.es/eli/es/rdlg/2015/10/30/8/con) · Seguridad Social | Estatal | Tipo de AT/EP según actividad (CNAE) u ocupación; personal exclusivo de oficina: 1,50 % (0,80 % IT + 0,70 % IMS). | 16/12/2026 |
| [Sistema RED de la Seguridad Social](https://sede.seg-social.gob.es/wps/portal/sede/sede/EmpresasyProfesionales/red) · Tesorería General de la Seguridad Social | Estatal | Altas, bajas y liquidación mensual de cuotas (RLC/RNT) de la empresa. | — |
| [Circular 1/2026 de la Dirección de Administración Tributaria: pagos a cuenta del IRPF en las tres Diputaciones Forales](https://www.euskadi.eus/contenidos/informacion/documentos_dat/es_14815/adjuntos/CIRCULAR-1-2026-cas.pdf) · Gobierno Vasco · 07/01/2026 | País Vasco | Tablas de retención de los rendimientos del trabajo de Álava, Bizkaia y Gipuzkoa para 2026 (distintas de las estatales). | 16/12/2026 |

## Alquileres

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Ley 35/2006, del Impuesto sobre la Renta de las Personas Físicas](https://www.boe.es/eli/es/l/2006/11/28/35/con) · BOE · Jefatura del Estado · 28/11/2006 | Estatal | Rendimientos de actividades (art. 27-32), del trabajo (art. 17-20, reducción del art. 20), mínimos personales y familiares (art. 56-61), escala, rentas exentas (indemnizaciones por despido, art. 7.e) y rendimientos del capital inmobiliario (art. 22-23). | — |
| [Ley 29/1994, de Arrendamientos Urbanos](https://www.boe.es/eli/es/l/1994/11/24/29/con) · BOE · 24/11/1994 | Estatal | Distinción entre alquiler de vivienda y de uso distinto. | — |

## Protección de datos

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Reglamento (UE) 2016/679 (RGPD)](https://eur-lex.europa.eu/eli/reg/2016/679/oj) · Diario Oficial de la UE · 27/04/2016 | Estatal | Derecho de acceso y portabilidad (exportar todos tus datos), seguridad del tratamiento. | — |
| [Ley Orgánica 3/2018, de Protección de Datos Personales](https://www.boe.es/eli/es/lo/2018/12/05/3/con) · BOE · 05/12/2018 | Estatal | Información a los trabajadores y deber de confidencialidad en los contratos. | — |

## Factura electrónica

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Ley 18/2022, de creación y crecimiento de empresas (factura electrónica B2B)](https://www.boe.es/eli/es/l/2022/09/28/18/con) · BOE · Jefatura del Estado · 28/09/2022 | Estatal | Obligación futura de factura electrónica entre empresarios (art. 12). | — |
| [Real Decreto 238/2026, sistema de facturación electrónica obligatoria entre empresarios](https://www.boe.es/buscar/act.php?id=BOE-A-2026-7295) · BOE · Ministerio de Hacienda · 25/03/2026 (BOE 31/03/2026) | Estatal | Calendario diferido de la factura electrónica B2B, contado desde la orden de la solución pública. | 16/12/2026 |

## Trámites y sedes electrónicas

| Fuente | Ámbito | Qué usa la app | Consultada |
|---|---|---|---|
| [Colegio de Registradores · depósito de cuentas y legalización de libros (D2 / Legalia 2)](https://www.registradores.org/) · Colegio de Registradores de España | Estatal | Programas oficiales para depositar las cuentas anuales y legalizar los libros. | — |
| [Sistema RED de la Seguridad Social](https://sede.seg-social.gob.es/wps/portal/sede/sede/EmpresasyProfesionales/red) · Tesorería General de la Seguridad Social | Estatal | Altas, bajas y liquidación mensual de cuotas (RLC/RNT) de la empresa. | — |
| [Import@ss: portal de la Tesorería General de la Seguridad Social](https://portal.seg-social.gob.es/wps/portal/importass/importass) · TGSS | Estatal | Alta de autónomos y de empleados del hogar, cuotas y certificados. | — |
| [Contrat@: comunicación de contratos al SEPE](https://www.sepe.es/HomeSepe/empresas/comunica-contratacion.html) · Servicio Público de Empleo Estatal | Estatal | Comunicar el contenido del contrato en los 10 días siguientes a firmarlo. | — |
| [Certific@2: certificado de empresa para el SEPE (sección Empresas)](https://www.sepe.es/HomeSepe/empresas.html) · Servicio Público de Empleo Estatal | Estatal | Envío del certificado de empresa al terminar un contrato. | — |
| [Sede electrónica de la Agencia Tributaria](https://sede.agenciatributaria.gob.es/) · Agencia Tributaria | Estatal | Presentación de todos los modelos estatales, censo (036), certificados y notificaciones. | — |
| [FNMT-RCM: certificados de persona física y de representante](https://www.sede.fnmt.gob.es/certificados) · Fábrica Nacional de Moneda y Timbre | Estatal | Certificado electrónico para firmar y presentar. | — |
| [Dirección Electrónica Habilitada única (DEHú)](https://dehu.redsara.es/) · Administración General del Estado | Estatal | Notificaciones electrónicas obligatorias para sociedades. | — |
| [Modelo 036 — Declaración censal](https://sede.agenciatributaria.gob.es/Sede/procedimientoini/G322.shtml) · Agencia Tributaria | Estatal | Plazos, instrucciones y presentación del modelo 036. Alta: antes de empezar la actividad. Modificaciones: en el plazo de un mes desde el cambio. Baja: en el plazo de un mes desde el cese. | — |

