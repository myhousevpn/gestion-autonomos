# Servidor MCP

El servidor implementa el transporte **Streamable HTTP** del Model Context Protocol en modo *stateless*: cada `POST /mcp` recibe un mensaje JSON-RPC (o un lote) y responde con `application/json`. No usa SSE ni sesiones, por lo que funciona en PythonAnywhere sin procesos en segundo plano.

- Versiones de protocolo aceptadas: `2025-06-18`, `2025-03-26`, `2024-11-05`.
- Métodos: `initialize`, `notifications/*` (202 sin cuerpo), `ping`, `tools/list`, `tools/call`.
- `GET /mcp` y `DELETE /mcp` devuelven 405 (no hay stream SSE ni sesiones que cerrar), conforme a la especificación.
- Autenticación: `Authorization: Bearer ga_…` (token personal; en BD solo se guarda su hash SHA-256).
- Los tokens de **solo lectura** no ven las herramientas de escritura en `tools/list`.
- Límite: 120 peticiones/minuto por IP.

## MCP local (Claude Desktop en el ordenador del usuario)

En la [instalación local](INSTALACION_LOCAL.md) Claude Desktop no usa este endpoint: arranca `local/mcp_local.py` por **stdio**, que carga la app y atiende con el mismo `_handle` (mismas herramientas, validaciones y auditoría) como el usuario de la instalación, con un token interno «Claude Desktop (este ordenador)» sin secreto. Añade:

- Herramientas solo locales (`local/herramientas_locales.py`, nunca en `POST /mcp`): `estado_instalacion`, `abrir_aplicacion`, `avisos_pendientes`, `configurar_avisos`, `comparar_modelos`, `buscar_archivos`, `leer_archivo`, `abrir_en_el_ordenador`, `preparar_presentacion_aeat`, `actualizar_aplicacion`, `copia_de_seguridad`, `exportar_todos_mis_datos`, `restablecer_2fa`.
- `ruta_archivo` en cada herramienta que admite `contenido_base64`, y los ficheros que devuelven las herramientas se guardan en *Documentos/Gestión Autónomos* (`ruta_local` en lugar del Base64).
- Prompts (`prompts/list`): `empezar`, `revisar_avisos`, `presentar_modelo`, `subir_gastos`.
- Instrucciones que piden revisar `avisos_pendientes` al empezar cada conversación.

La extensión `local/dist/gestion-autonomos.mcpb` envuelve este servidor y añade la instalación desde la conversación (`comprobar_equipo`, `instalar_gestion_autonomos`, `progreso_instalacion`).

## Conectar un cliente a la app en la nube

Endpoint: `POST https://TU_USUARIO.pythonanywhere.com/mcp`. El token se crea en **Ajustes → Integración IA (MCP)** (lectura o lectura+escritura; revocable).

**Claude Code**
```bash
claude mcp add --transport http --scope user gestion-autonomos https://TU_USUARIO.pythonanywhere.com/mcp \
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

## Prueba rápida con curl

```bash
URL=https://TU_USUARIO.pythonanywhere.com/mcp
TOKEN=ga_xxxxx
curl -s $URL -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'

curl -s $URL -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"proximos_modelos","arguments":{"dias":60}}}'
```

## Ejemplos de preguntas a tu asistente

- «¿Qué modelos tengo que presentar este mes y cuánto me saldrá el 303?»
- «¿Cuánto he gastado en publicidad este año y quiénes son mis 3 mejores clientes?»
- «Registra esta factura de la gestoría (adjunto PDF): 90 € + IVA con retención del 15 %.»
- «¿Tengo algún modelo vencido sin presentar en 2026?»
- «Ya he presentado el 130 del 3T con CSV ABC123: márcalo.»
- «¿Cuánto tengo que declarar en la Renta por el piso de la calle Olivo? Dame la ficha para Renta WEB.»
- «He pagado 690 € por cambiar el termo del piso alquilado (adjunto factura): regístralo.» (el asistente consulta `guia_gastos_alquiler` y lo registra como reparación)
- «Alta de contrato: Laura Gómez, 850 €/mes desde el 1 de marzo, zona tensionada, 29 años. Genera las rentas de este año.»

## Todo sin abrir la web

El MCP hace lo mismo que la web (ver la [tabla de herramientas](#herramientas)). Ejemplos de conversación:

- «Hazle un presupuesto a Acme (B12345674) de 40 horas de desarrollo a 45 € y el diseño por 1.800 €, válido 30 días, y pásamelo en PDF» → `guardar_presupuesto` + `descargar_presupuesto_pdf`.
- «Acme ha aceptado el presupuesto de la web: factúralo ya» → `aceptar_presupuesto` con `emitir_factura=true`. La factura queda emitida y cuenta en el 303, el 130 y los libros.
- «¿Qué facturas tengo sin cobrar? La A2026-0012 ya me la han pagado hoy» → `listar_facturas` con `cobro=pendiente` + `marcar_factura_pagada`.
- «Genera el fichero del 303 del 4T para importarlo en la Sede» → `descargar_fichero_modelo` con `formato=boe`.
- «Cambia el IBAN de mis facturas y pon el logo que te adjunto» → `guardar_datos_fiscales` + `guardar_apariencia`.
- «Me he equivocado en la A2026-0010, el precio era 50 €» → `rectificar_factura` + `editar_factura` + `emitir_factura`.

Las ediciones son **parciales**: envía solo los campos que cambian. Si envías `lineas`, sustituyen a todas las líneas. Los errores de negocio (NIF no válido, factura ya emitida, presupuesto rechazado…) llegan con el mismo texto que en la web, con `isError: true`.

**No disponible por MCP, a propósito**: contraseña, 2FA, tokens MCP, usuarios (admin) y exportación completa de datos. Se hacen en la web, con sesión y segundo factor.

## Grok, ChatGPT y otros asistentes

El servidor es MCP estándar (Streamable HTTP, sin estado) con autenticación `Authorization: Bearer <token>`, así que sirve para cualquier cliente que admita servidores MCP remotos: Claude (web, escritorio o Claude Code), Grok (herramientas MCP remotas de la API de xAI), ChatGPT en modo desarrollador, Cursor… Configura la URL `https://TU_USUARIO.pythonanywhere.com/mcp` y la cabecera con tu token (créalo en **Ajustes → Integración IA**; para que el asistente pueda apuntar gastos, el token debe tener permiso de escritura).

## Clasificar gastos con el asistente

- «Presenta el 303 del 4T en la AEAT»: `guia_presentacion_aeat` devuelve el fichero (enlace temporal o Base64), la página de la Sede, los pasos con los botones, las casillas a comprobar, la forma de pago y las reglas. El asistente usa el navegador del usuario: el usuario se identifica, el asistente importa y valida, pregunta la forma de pago, enseña el resumen y, con el «sí», llama a `autorizar_envio_aeat` antes de «Firmar y enviar». Termina con `marcar_modelo_presentado` (CSV, nº de justificante y PDF).
- «Apunta la nómina de marzo y dime si la contabilidad cuadra con el 303»: `usar_plantilla` con `plantilla=nomina` y luego `cuadre_contable`. `balance_de_situacion` y `cuenta_perdidas_ganancias` devuelven las partidas con la casilla del modelo 200; `cerrar_ejercicio` hace regularización, cierre y apertura.
- «¿Qué trámites tengo y dónde se hacen?»: `tramites` devuelve cada obligación con pasos sencillos y el enlace oficial.
- «Tengo una SL de consultoría que facturó 300.000 € el año pasado»: `guardar_perfil_fiscal` con `situacion=empresa`, `forma_juridica=sl` y `cifra_negocios_anterior`; luego `calcular_modelo` con `modelo=200` o `modelo=202` (`periodo` 1P, 2P o 3P) estima el impuesto, y `calendario_fiscal` incluye los hitos del Registro Mercantil.
- «Soy fisioterapeuta, tengo la consulta alquilada y no cobro IVA»: el asistente llama a `guardar_perfil_fiscal` y te dice qué modelos te tocan. Con `perfil_fiscal` lee tu bio al empezar.

- «Apunta este ticket» (con la foto o el PDF): el asistente llama a `guia_deducibilidad`, decide la etiqueta (actividad, alquiler, renta, no_deducible o pendiente), el % deducible y el motivo, y llama a `registrar_gasto` con su nombre en `asistente`.
- «Apunta estos movimientos del banco»: `registrar_gastos` con hasta 100 gastos.
- «Clasifica mis gastos pendientes»: `listar_gastos` con `clasificacion=pendiente` y `clasificar_gasto` en cada uno.
- «¿Cuánto me queda por pagar de autónomos y me tocará regularizar?»: `seguridad_social`.
- «Ya me han cobrado la cuota de noviembre»: `registrar_pago_seguridad_social`.

## Personal, nóminas y territorio foral

- «Contrata a Marta como auxiliar con un indefinido de 20.000 € en 14 pagas desde el lunes»: `guardar_trabajador` (con su modelo 145) y `guardar_contrato_laboral`. La respuesta trae el código de contrato del SEPE, el PDF y lo que hay que hacer (alta en la Seguridad Social y Contrat@).
- «Hazme las nóminas de enero; a Luis súmale 150 € de incentivos»: `calcular_nominas` con `variables_por_contrato`, o `ajustar_nomina` sobre una nómina; luego `cambiar_estado_nomina` con `confirmada` y `pagada`. `obtener_nomina` explica el cálculo del IRPF paso a paso.
- «¿Cuánto me cuesta contratar a alguien por 22.000 €?»: `simular_nomina` (no guarda nada). «¿Qué retención le corresponde?»: `calcular_retencion_irpf` con el algoritmo oficial de la AEAT.
- «Pásame el recibo de la nómina de marzo de Luis para enviárselo»: `descargar_nomina_pdf` (también `descargar_contrato_laboral_pdf`, `descargar_finiquito_pdf` y `descargar_certificado_retenciones_pdf`). Devuelven el PDF en Base64, como `descargar_factura_pdf`.
- «¿Cuánto pago de seguros sociales este mes?»: `seguros_sociales_trabajadores`; con el recibo, `registrar_pago_seguros_sociales`.
- «Calcula el finiquito de Luis si lo despido el 31 de marzo»: `extinguir_contrato_laboral` con `simular=true` (por defecto). Solo con el sí del usuario, `simular=false`.
- «Estoy en Bizkaia: ¿qué presento y cuándo? ¿Está bien TicketBAI?»: `resumen_foral`, `plazos_forales` y `listar_ticketbai`. `enviar_ticketbai` exige `usuario_ha_confirmado=true` tras el «sí» del usuario.
- «¿De dónde sale este cálculo?»: `fuentes_oficiales` devuelve la norma oficial con su enlace.

## Canarias, Ceuta, Melilla, ventas a la UE y bienes en el extranjero

- «Vivo en Las Palmas, ¿qué impuesto pongo en mis facturas?»: `impuesto_indirecto` devuelve IGIC, sus tipos y los modelos (420/425) con la administración que los gestiona.
- «Factura 300 € a mi cliente de Tenerife»: `crear_factura` aplica el IGIC al 7 % por defecto; para el 3 %, `iva_pct=3` en la línea.
- «Véndele el curso online a este cliente particular de Lyon»: `estado_ventanilla_unica` (¿has pasado 10.000 €? ¿estás dado de alta?) y `crear_factura` con `operacion=oss` (y `pais_oss=FR` si el contacto no lo indica). Sin alta o con cliente empresa, la app lo rechaza y explica por qué.
- «¿Tengo que presentar el 720? Tengo 60.000 € en N26 y 0,5 BTC en Kraken»: `guardar_bien_extranjero` para cada bien (con su `valoracion`: `valor`, `saldo_medio_4t` o, en criptomonedas, `unidades` y `valor_unitario`) y `listar_bienes_extranjero` con el ejercicio. `calcular_modelo` con `modelo=720` o `721` da el borrador.

## Varias sociedades

El token es de la cuenta (la persona). Cada herramienta de negocio admite `titular_id`, el id de `listar_titulares`:

- Con un solo titular no hace falta indicarlo.
- Con varios, las **escrituras lo exigen** (si falta, el error enumera los titulares) y las consultas sin él son de la persona. El resultado dice siempre de quién es (`titular`) y los enlaces abren la web en ese titular.
- Un `titular_id` de otra cuenta o archivado se rechaza.

Ejemplos: «Crea la CB que tengo con mi hermano al 50 %» → `crear_titular`; «sube un 3 % la renta del local de la CB desde enero» → `actualizar_renta_alquiler`; «¿qué inquilinos ha tenido el piso y qué pagaban?» → `historial_inmueble`; «¿cuánto me toca de la CB?» → `calcular_modelo` con `modelo=184`.

## Herramientas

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

Los esquemas JSON completos los devuelve `tools/list`; el código está en `app/mcp/` (`tools.py`, `billing_tools.py`, `office_tools.py`, `finance_tools.py`, `rental_tools.py`, `bio_tools.py`, `accounting_tools.py`, `aeat_tools.py`, `labor_tools.py`, `foral_tools.py`, `territorial_tools.py`, `legal_tools.py`, `holder_tools.py`). Cada resultado se entrega como texto JSON y como `structuredContent`. Las anotaciones `readOnlyHint` y `destructiveHint` indican al cliente qué herramientas leen y cuáles borran o anulan.

## Añadir una herramienta

1. Si la pantalla tiene lógica propia, sácala a una función de servicio (como `apply_series`, `export_model`, `set_paid`) y llámala desde la ruta y desde la herramienta: una sola fuente de verdad.
2. Escribe `def mi_herramienta(user, args) -> dict`: `user` ya es el titular elegido y `titular_id` se añade solo al esquema (lanza `ToolError` o el error de negocio del módulo para errores visibles al modelo).
3. Regístrala con `_reg(Tool(nombre, título, descripción, json_schema, función, write=..., destructive=...))`.
4. Añade un test en `tests/test_mcp_parity.py`.
