#!/usr/bin/env python3
"""Puente MCP stdio → HTTP (sin dependencias externas).

Algunos clientes MCP (p. ej. versiones de Claude Desktop) solo lanzan servidores
locales por stdio. Este script hace de puente: lee mensajes JSON-RPC de stdin,
los envía al endpoint HTTP de la app y escribe las respuestas en stdout.

Uso (Claude Desktop → claude_desktop_config.json):

    {
      "mcpServers": {
        "gestion-autonomos": {
          "command": "python3",
          "args": ["/ruta/a/mcp_stdio_bridge.py"],
          "env": {
            "GA_MCP_URL": "https://TU_USUARIO.pythonanywhere.com/mcp",
            "GA_MCP_TOKEN": "ga_xxxxxxxxxxxxxxxxx"
          }
        }
      }
    }
"""
import json
import os
import sys
import urllib.error
import urllib.request

URL = os.environ.get("GA_MCP_URL", "")
TOKEN = os.environ.get("GA_MCP_TOKEN", "")


def post(message: dict):
    req = urllib.request.Request(
        URL, data=json.dumps(message).encode(), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                 "Authorization": f"Bearer {TOKEN}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = resp.read().decode()
            return json.loads(body) if body.strip() else None
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode())
        except Exception:  # noqa: BLE001
            return {"jsonrpc": "2.0", "id": message.get("id"),
                    "error": {"code": -32000, "message": f"HTTP {exc.code}"}}
    except Exception as exc:  # noqa: BLE001
        return {"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32000, "message": str(exc)}}


def main():
    if not URL or not TOKEN:
        sys.stderr.write("Configura GA_MCP_URL y GA_MCP_TOKEN\n")
        sys.exit(1)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = post(msg)
        if resp is not None and "id" in msg:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
