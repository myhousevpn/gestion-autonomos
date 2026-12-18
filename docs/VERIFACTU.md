# Verifactu — implementación

Normativa: Real Decreto 1007/2023 (Reglamento de sistemas informáticos de facturación), Orden HAC/1177/2024 (especificaciones técnicas) y Real Decreto-ley 43/2026 (aplaza la obligación al **6 de octubre de 2028** para sociedades y autónomos; pendiente de convalidación por el Congreso: si no se convalidara, volverían el 1 de enero y el 1 de julio de 2027).

## Qué hace la app

| Requisito | Implementación | Código |
|---|---|---|
| Registro de facturación de alta | `register_alta()` al emitir una factura | `app/verifactu/service.py` |
| Registro de anulación | `register_anulacion()` al anular | ídem |
| Huella SHA-256 | Cadena `IDEmisorFactura=…&NumSerieFactura=…&FechaExpedicionFactura=…&TipoFactura=…&CuotaTotal=…&ImporteTotal=…&Huella=…&FechaHoraHusoGenRegistro=…`, hex en mayúsculas | `hash_alta()`, `hash_anulacion()` |
| Encadenamiento | Cada registro incluye la huella del anterior del mismo obligado (una cadena por usuario/NIF); `chain_seq` único | `VerifactuRecord` |
| Inalterabilidad | Listener `before_flush` de SQLAlchemy: prohíbe `DELETE` y la modificación de cualquier campo de la huella. Solo el estado de remisión es actualizable | `app/models.py` |
| Verificación de integridad | Recalcula todas las huellas y enlaces | `verify_chain()` → pantalla Verifactu |
| QR | `https://www2.agenciatributaria.gob.es/wlpl/TIKE-CONT/ValidarQR?nif=…&numserie=…&fecha=dd-mm-aaaa&importe=…` (preproducción: `prewww2.aeat.es`) | `qr_url()` |
| Factura | QR al inicio del PDF y texto «QR tributario:». En producción, leyenda «VERI*FACTU» y «Factura verificable en la sede electrónica de la AEAT»; en pruebas, «ENTORNO DE PRUEBAS» (sin validez como factura verificable) | `app/pdf.py` |
| XML | `RegistroAlta` / `RegistroAnulacion` (SuministroInformacion.xsd) y sobre SOAP `RegFactuSistemaFacturacion` | `_alta_xml()`, `build_envelope()` |
| Remisión | SOAP con certificado cliente, hasta 1.000 registros por envío, en orden de cadena | `app/verifactu/sender.py` |

## Validación

Los tests comprueban la huella con los **dos ejemplos oficiales** publicados por la AEAT:

```
IDEmisorFactura=89890001K&NumSerieFactura=12345678/G33&FechaExpedicionFactura=01-01-2024&TipoFactura=F1&CuotaTotal=12.35&ImporteTotal=123.45&Huella=&FechaHoraHusoGenRegistro=2024-01-01T19:20:30+01:00
→ 3C464DAF61ACB827C65FDA19F352A4E3BDC2C640E9E9FC4CC058073F38F12F60
```
y el segundo registro encadenado (`→ F7B94CFD…2A2B97`).

## Activación

*Ajustes → Verifactu*: elegir entorno (pruebas/producción), escribir `ACTIVAR` y pulsar el botón. Requiere NIF y nombre fiscal en el perfil. Irreversible durante el ejercicio (no hay botón de desactivar).

- **Pruebas**: usa la preproducción de la AEAT. Las facturas llevan el QR de preproducción y el texto «ENTORNO DE PRUEBAS»: no son facturas verificables.
- **Producción**: solo se puede elegir si la instalación tiene configurados el certificado (`VERIFACTU_CERT_PEM`, `VERIFACTU_KEY_PEM`) y el productor del sistema (`VERIFACTU_PRODUCER_*` u `OPERATOR_*`), porque una factura con la leyenda «VERI*FACTU» tiene que remitirse a la AEAT.
- **De pruebas a producción**: en la misma pantalla, escribiendo `PRODUCCION`. La cadena de huellas de producción empieza de cero (la AEAT no conoce los registros de preproducción); los registros de pruebas se conservan y la integridad se comprueba por entorno.
- Con registros de producción en el año no se puede cambiar de territorio fiscal hasta el ejercicio siguiente.

## Remisión a la AEAT

1. Exporta tu certificado (o el de tu colaborador social) a PEM:
   ```bash
   openssl pkcs12 -in certificado.p12 -clcerts -nokeys -out cert.pem
   openssl pkcs12 -in certificado.p12 -nocerts -nodes -out key.pem
   chmod 600 cert.pem key.pem
   ```
2. En `.env`: `VERIFACTU_CERT_PEM=/home/USUARIO/certs/cert.pem` y `VERIFACTU_KEY_PEM=/home/USUARIO/certs/key.pem` (fuera del repositorio).
3. Envía desde la pantalla Verifactu («Enviar registros pendientes») o con la tarea programada `flask verifactu-send`.

> Antes de usar producción, prueba en el **entorno de preproducción** de la AEAT y revisa las respuestas guardadas en cada registro. El esquema XML sigue la versión 1.0 de los XSD; si la AEAT publica cambios, se ajustan en `service.py`.

## Pendiente / a tener en cuenta

- El sistema actúa como SIF «VERI*FACTU» (remisión). La modalidad «no VERI*FACTU» (firma XAdES de cada registro y registro de eventos) no está implementada, porque al remitir los registros no es necesaria.
- La **declaración responsable** del productor del software (art. 13 RD 1007/2023, art. 15 Orden HAC/1177/2024) está en *Ajustes → Verifactu → Declaración responsable del sistema*. El productor es el titular de la instalación (`OPERATOR_*`) o el indicado en `VERIFACTU_PRODUCER_*`; debe revisarla, fecharla (`VERIFACTU_DECLARATION_DATE`, `VERIFACTU_DECLARATION_PLACE`) y actualizarla en cada versión.
- **Autorización por usuario**: el certificado de la instalación es uno solo. El administrador autoriza en *Usuarios* (icono de la insignia) a cada usuario que le haya otorgado su apoderamiento o para el que actúe como colaborador social; sin esa autorización el usuario no puede pasar a producción ni remitir registros.
