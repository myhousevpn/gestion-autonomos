# Servidor MCP

El servidor implementa el transporte **Streamable HTTP** del Model Context Protocol en modo *stateless*: cada `POST /mcp` recibe un mensaje JSON-RPC (o un lote) y responde con `application/json`. No usa SSE ni sesiones, por lo que funciona en PythonAnywhere sin procesos en segundo plano.

- Versiones de protocolo aceptadas: `2025-06-18`, `2025-03-26`, `2024-11-05`.
- Métodos: `initialize`, `notifications/*` (202 sin cuerpo), `ping`, `tools/list`, `tools/call`.
- `GET /mcp` y `DELETE /mcp` devuelven 405 (no hay stream SSE ni sesiones que cerrar), conforme a la especificación.
- Autenticación: `Authorization: Bearer ga_…` (token personal; en BD solo se guarda su hash SHA-256).
- Los tokens de **solo lectura** no ven las herramientas de escritura en `tools/list`.
- Límite: 120 peticiones/minuto por IP.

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

## Grok, ChatGPT y otros asistentes

El servidor es MCP estándar (Streamable HTTP, sin estado) con autenticación `Authorization: Bearer <token>`, así que sirve para cualquier cliente que admita servidores MCP remotos: Claude (web, escritorio o Claude Code), Grok (herramientas MCP remotas de la API de xAI), ChatGPT en modo desarrollador, Cursor… Configura la URL `https://TU_USUARIO.pythonanywhere.com/mcp` y la cabecera con tu token (créalo en **Ajustes → Integración IA**; para que el asistente pueda apuntar gastos, el token debe tener permiso de escritura).

## Clasificar gastos con el asistente

- «Soy fisioterapeuta, tengo la consulta alquilada y no cobro IVA»: el asistente llama a `guardar_perfil_fiscal` y te dice qué modelos te tocan. Con `perfil_fiscal` lee tu bio al empezar.

- «Apunta este ticket» (con la foto o el PDF): el asistente llama a `guia_deducibilidad`, decide la etiqueta (actividad, alquiler, renta, no_deducible o pendiente), el % deducible y el motivo, y llama a `registrar_gasto` con su nombre en `asistente`.
- «Apunta estos movimientos del banco»: `registrar_gastos` con hasta 100 gastos.
- «Clasifica mis gastos pendientes»: `listar_gastos` con `clasificacion=pendiente` y `clasificar_gasto` en cada uno.
- «¿Cuánto me queda por pagar de autónomos y me tocará regularizar?»: `seguridad_social`.
- «Ya me han cobrado la cuota de noviembre»: `registrar_pago_seguridad_social`.

## Herramientas

Ver la tabla del README. Los esquemas JSON completos están en `app/mcp/tools.py` y los devuelve `tools/list`. Cada resultado se entrega como texto JSON y como `structuredContent`.

## Añadir una herramienta

1. Escribe la función `def mi_herramienta(user, args) -> dict` en `app/mcp/tools.py` (lanza `ToolError` para errores visibles al modelo).
2. Regístrala con `_reg(Tool(nombre, título, descripción, json_schema, función, write=False))`.
3. Añade un test en `tests/test_app.py`.
