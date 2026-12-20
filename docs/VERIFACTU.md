# Verifactu — implementación

Normativa: Real Decreto 1007/2023 (Reglamento de sistemas informáticos de facturación), Orden HAC/1177/2024 (especificaciones técnicas) y Real Decreto-ley 43/2026 (aplaza la obligación al **6 de octubre de 2028** para sociedades y autónomos). Documentación técnica de la AEAT seguida: esquemas `SuministroLR.xsd`, `SuministroInformacion.xsd` y `RespuestaSuministro.xsd`; «Validaciones y errores» v1.2.2; «Descripción del servicio web»; «Especificaciones de la huella»; «Detalle de las especificaciones técnicas del código QR»; diseño de registro y listas (`DsRegistroVeriFactu.xlsx`) y las FAQ para desarrolladores.

## Qué hace la app

| Requisito | Implementación | Código |
|---|---|---|
| Registro de facturación de alta | `register_alta()` al emitir una factura | `app/verifactu/service.py` |
| Registro de anulación | `register_anulacion()` al anular; con `SinRegistroPrevio=S` si la AEAT rechazó el alta y no la tiene | ídem |
| Huella SHA-256 | Cadena `IDEmisorFactura=…&NumSerieFactura=…&FechaExpedicionFactura=…&TipoFactura=…&CuotaTotal=…&ImporteTotal=…&Huella=…&FechaHoraHusoGenRegistro=…`, hex en mayúsculas | `hash_alta()`, `hash_anulacion()` |
| Encadenamiento | Cada registro incluye la huella del anterior del mismo obligado (una cadena por usuario y entorno); `chain_seq` único | `VerifactuRecord` |
| Inalterabilidad | Listener `before_flush` de SQLAlchemy: prohíbe `DELETE` y la modificación de cualquier campo del registro. Solo los datos de la remisión (estado, respuesta, error) son actualizables | `app/models.py` |
| Verificación de integridad | Recalcula todas las huellas y enlaces y comprueba que el XML guardado lleva la misma huella, fecha y huella anterior | `verify_chain()` → pantalla Verifactu |
| QR | `https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR?nif=…&numserie=…&fecha=dd-mm-aaaa&importe=…` (preproducción: `prewww2.aeat.es`); nivel M de corrección de errores | `qr_url()`, `app/pdf.py` |
| Factura | QR de 32 × 32 mm al principio del PDF, centrado, con 6 mm en blanco alrededor; «QR tributario:» encima y, justo debajo, «VERI*FACTU» y «Factura verificable en la sede electrónica de la AEAT» (en pruebas, «ENTORNO DE PRUEBAS»), con letra no menor que la del resto. Si hay retención, «Importe total factura» (el del QR) y «Total a pagar» por separado | `app/pdf.py` |
| XML | `RegistroAlta` / `RegistroAnulacion` y sobre SOAP `RegFactuSistemaFacturacion`, validados en los tests contra los XSD oficiales | `_alta_xml()`, `build_envelope()` |
| Remisión | Automática, con control de flujo, respuesta por registro, subsanación e incidencias (ver abajo) | `app/verifactu/sender.py` |

### Contenido del registro de alta

- **Desglose**: una línea por cada par (tipo impositivo, tipo de recargo de equivalencia). `CuotaTotal` = Σ cuotas + recargos; `ImporteTotal` = Σ bases + cuotas + recargos (sin restar la retención de IRPF).
- **Impuesto** (L1): 01 IVA, 02 IPSI, 03 IGIC.
- **Calificación** (L9) y **exención** (L10): S1 sujeta; S2 inversión del sujeto pasivo, con `TipoImpositivo` y `CuotaRepercutida` a 0 (validación 15.4); N1 no sujeta; N2 no sujeta por localización (servicios a clientes de otros países o de otro territorio español, ventanilla única); E1 exenta en operaciones interiores (art. 20 LIVA, capítulo I del DL 1/2025 del IGIC, art. 7 de la Ley 8/1991 del IPSI); E2 exportación de bienes; E5 entrega intracomunitaria de bienes; E6 pequeño empresario canario (REPEP, FAQ 24).
- **Clave de régimen** (L8A/L8B y claves del IPSI):

  | Caso | Clave |
  |---|---|
  | Ventanilla única | 17 (con N2; el IVA del otro país va dentro del importe no sujeto) |
  | Exportación de bienes | 02 (solo con exención E2: validación 15.6.1) |
  | Servicio no sujeto localizado en otro territorio español (IVA ↔ IGIC ↔ IPSI, por el código postal del cliente) | 08 (siempre con N2: validación 15.6.6; FAQ 22 y 23) |
  | IVA, operaciones interiores, recargo de equivalencia / régimen simplificado | 18 / 20 |
  | IGIC, operaciones interiores, comerciante minorista / régimen simplificado / pequeño empresario (REPEP) | 17 / 21 / 18 |
  | IPSI | 01, o 19 si es una operación interior exenta (la AEAT rechaza el IPSI sin clave desde el 1-1-2027) |
  | Resto (también exportaciones de servicios e intracomunitarias) | 01 |

- **Destinatario**: NIF si es español; si es un empresario de otro Estado miembro (operación intracomunitaria u operador intracomunitario), `IDOtro` con `IDType` 02 y el NIF-IVA completo con su prefijo (EL en Grecia), comprobando la estructura oficial de cada país; en los demás casos (otros países, particulares de la UE), `CodigoPais` + `IDType` 04. Las facturas simplificadas (F2, R5) no llevan destinatario.
- **FechaOperacion**, si es distinta de la de expedición. **Rectificativas**: tipo «I» (por diferencias), con la factura rectificada; heredan el impuesto, la clase de operación y el país de la ventanilla única de la original.
- **Textos**: sin caracteres de control, con los espacios normalizados y recortados a la longitud del XSD (120 en nombres, 500 en la descripción).
- **SistemaInformatico**: `NumeroInstalacion` = identificador aleatorio de la instalación + número de usuario, fijo desde el primer registro (variable `VERIFACTU_INSTALLATION_ID` para fijarlo); `IndicadorMultiplesOT` se calcula por usuario (FAQ 3 de la AEAT): S solo si ese usuario ha facturado con más de un NIF.

### Antes de emitir

Con Verifactu activo, la factura no se emite si la AEAT rechazaría su registro, y se explica por qué: fecha de expedición futura o anterior al 28-10-2024; fecha de operación posterior a la de expedición; factura completa sin identificar al cliente (también en ventanilla única); NIF español que no tiene 9 caracteres; identificador extranjero de más de 20 caracteres o país que no es un código ISO; NIF-IVA sin la estructura oficial en una operación intracomunitaria; factura simplificada con inversión del sujeto pasivo; número de factura con caracteres que la AEAT no admite (`" ' < > =` o no ASCII) o con espacios al principio o al final. Además, siempre, el recargo de equivalencia tiene que corresponder al tipo de IVA (21 % → 5,2 % o 1,75 %; 10 % → 1,4 %; 4 % → 0,5 %).

## Validación

- Huella: los tests la comprueban con los **dos ejemplos oficiales** de la AEAT:
  ```
  IDEmisorFactura=89890001K&NumSerieFactura=12345678/G33&FechaExpedicionFactura=01-01-2024&TipoFactura=F1&CuotaTotal=12.35&ImporteTotal=123.45&Huella=&FechaHoraHusoGenRegistro=2024-01-01T19:20:30+01:00
  → 3C464DAF61ACB827C65FDA19F352A4E3BDC2C640E9E9FC4CC058073F38F12F60
  ```
  y el segundo registro encadenado (`→ F7B94CFD…2A2B97`).
- XML: `tests/test_verifactu_conformidad.py` genera registros de todos los tipos (nacional con recargo, ISP, exportaciones, intracomunitarias, Grecia, exentas, no sujetas, Canarias, ventanilla única, IGIC, IPSI, rectificativas, subsanaciones y anulaciones) y valida el envío completo contra los XSD oficiales (copiados en `tests/aeat_xsd`; solo el import de xmldsig apunta a un esquema mínimo local). Las respuestas simuladas de la AEAT se validan contra `RespuestaSuministro.xsd`.

## Activación

*Ajustes → Verifactu*: elegir entorno (pruebas/producción), escribir `ACTIVAR` y pulsar el botón. Requiere NIF y nombre fiscal en el perfil. Irreversible durante el ejercicio (no hay botón de desactivar).

- **Pruebas**: usa la preproducción de la AEAT. Las facturas llevan el QR de preproducción y el texto «ENTORNO DE PRUEBAS»: no son facturas verificables. Sirve para comprobar que todo funciona; para cumplir el Reglamento cuando sea obligatorio hay que estar en producción.
- **Producción**: solo se puede elegir si hay certificado electrónico válido y productor del sistema (`VERIFACTU_PRODUCER_*` u `OPERATOR_*`), porque una factura con la leyenda «VERI*FACTU» tiene que remitirse a la AEAT.
- **De pruebas a producción**: en la misma pantalla, escribiendo `PRODUCCION`. La cadena de huellas de producción empieza de cero (la AEAT no conoce los registros de preproducción); los registros de pruebas se conservan y la integridad se comprueba por entorno.
- Con registros de producción en el año no se puede cambiar de territorio fiscal hasta el ejercicio siguiente.

## Certificado electrónico

- **Instalación local**: *Ajustes → Verifactu → Certificado* (o, desde Claude, la herramienta `certificado_verifactu`, que abre esa página). El usuario elige su `.pfx`/`.p12` y escribe la contraseña **en la web local**; nunca pasa por el chat. Se comprueba que la contraseña es correcta, que incluye la clave privada y que no ha caducado, y se avisa si el NIF no coincide con el del perfil (válido si es de un representante o colaborador social con apoderamiento). Se guarda en `instance/verifactu/` con permisos 600, fuera de las copias de seguridad y de la exportación de datos. Los avisos de plazos avisan 30 días antes de que caduque.
- **Nube**: `VERIFACTU_CERT_PEM` y `VERIFACTU_KEY_PEM` en `.env` (rutas a ficheros PEM fuera del repositorio):
  ```bash
  openssl pkcs12 -in certificado.p12 -clcerts -nokeys -out cert.pem
  openssl pkcs12 -in certificado.p12 -nocerts -nodes -out key.pem
  chmod 600 cert.pem key.pem
  ```

## Remisión a la AEAT

- **Inmediata**: al guardar una factura emitida o anulada, su registro se envía en segundo plano. En la instalación local, la web reintenta cada minuto lo pendiente; en la nube, programa la tarea `flask --app wsgi verifactu-send`. También hay un botón «Enviar registros pendientes» y la herramienta MCP `enviar_verifactu`.
- **Control de flujo** (art. 16.2 de la Orden): tras cada envío se espera el `TiempoEsperaEnvio` que devuelve la AEAT (60 s al principio), salvo que haya 1.000 registros pendientes. Un envío lleva como máximo 1.000 registros del mismo NIF (el de la cabecera) y solo del entorno en uso: los que quedaran pendientes de las pruebas no se envían una vez en producción. El turno de envío se reserva en la base de datos, así que la web y la tarea programada nunca envían a la vez.
- **Respuesta**: cada registro guarda su estado (aceptado, aceptado con errores, rechazado), el código y la descripción del error y el CSV. Un registro sin línea en la respuesta, o un envío rechazado entero sin detalle, sigue pendiente y se reenvía. **Duplicados** (error 3000): en un reenvío (tras perder la respuesta) cuenta como recibido; si la AEAT tiene la factura anulada y aquí sigue vigente, queda «aceptado con errores» para reactivarla con una subsanación (anexo 6.1, OK(5)); en el primer envío significa que la AEAT tiene otra factura con el mismo NIF, número y fecha que esta aplicación no le envió, y se marca rechazado para que se revise en la sede (una subsanación no lo arreglaría).
- **Fallos**: sin conexión o con un `Fault` de servidor, los registros siguen pendientes, se reintenta con espera creciente (hasta 15 min) y el envío que por fin llega lleva `RemisionVoluntaria/Incidencia=S`. Un `Fault` de cliente (mensaje o certificado incorrectos; p. ej. 4112, certificado sin apoderamiento) o un certificado que no se puede leer se muestra en la pantalla y se reintenta solo cada hora (a mano, en cualquier momento). Si un registro lleva más de un día sin llegar, o hay registros rechazados sin resolver, los avisos diarios de la instalación local lo dicen.
- **Subsanación** (anexo 6 de las validaciones): en un registro rechazado o aceptado con errores, «Generar registro de subsanación» (o `subsanar_verifactu`) crea un registro nuevo encadenado con los datos actuales de la factura: alta rechazada → `Subsanacion=S` + `RechazoPrevio=X`; subsanación rechazada de un alta que la AEAT sí tiene → `RechazoPrevio=S`; aceptada con errores → `Subsanacion=S`; anulación rechazada → `RechazoPrevio=S` (y `SinRegistroPrevio=S` si la AEAT no tiene la factura). Si el error está en los datos de la factura, lo que procede es una factura rectificativa.
- Remitir con el certificado de otra persona exige el apoderamiento o la colaboración social que pida la AEAT.

## Pendiente / a tener en cuenta

- **No se ha probado contra la AEAT real** (ni preproducción): los XML se validan contra los XSD oficiales y las respuestas se simulan. Antes de usar producción, haz pruebas en preproducción y revisa las respuestas guardadas en cada registro.
- El sistema actúa como SIF «VERI*FACTU» (remisión). La modalidad «no VERI*FACTU» (firma XAdES de cada registro y registro de eventos) no está implementada, porque al remitir los registros no es necesaria.
- **Productor del sistema**: el entorno de producción exige los datos del productor para el bloque `SistemaInformatico` y la **declaración responsable** (art. 13 RD 1007/2023). En la nube son los del titular (`OPERATOR_*`) o `VERIFACTU_PRODUCER_*`; en una instalación local hay que configurarlos en su `.env` hasta que se decida quién figura como productor.
- Los regímenes especiales que la aplicación no gestiona (REBU, agencias de viajes, criterio de caja, oro de inversión, grupos de entidades…) no tienen clave propia: se usa la del régimen del perfil.
