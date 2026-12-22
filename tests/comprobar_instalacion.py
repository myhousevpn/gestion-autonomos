"""Comprueba una instalación local recién hecha: web, conexión con Claude Desktop, servidor MCP y desinstalación.

Lo ejecuta .github/workflows/instaladores.yml con el Python de la instalación. Desinstala al final: no lo uses en tu
instalación de verdad.
"""
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

APP = Path.home() / "gestion-autonomos"
sys.path.insert(0, str(APP))
from local import comun as c  # noqa: E402

with urllib.request.urlopen(c.url_base() + "/setup", timeout=30) as r:
    assert r.status == 200
print("Web local: responde")

config = c.rutas_config_claude_desktop()[0]
entrada = json.loads(config.read_text(encoding="utf-8"))["mcpServers"][c.NOMBRE_MCP]
print("Claude Desktop:", config)

# Se arranca con la orden exacta que ejecutará Claude Desktop
mensajes = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}}},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
]
out = subprocess.run([entrada["command"], *entrada["args"]], input="".join(json.dumps(m) + "\n" for m in mensajes),
                     capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=str(Path.home()))
respuestas = {m.get("id"): m for m in map(json.loads, out.stdout.splitlines())}
herramientas = {t["name"] for t in respuestas[2]["result"]["tools"]}
assert {"estado_instalacion", "calcular_modelo", "buscar_archivos"} <= herramientas, out.stderr[-2000:]
print("Servidor MCP:", len(herramientas), "herramientas")

print("Claude Desktop abierto:", c.pids_claude_desktop(), "· instalado:", c.claude_desktop_instalado())

gestor = [sys.executable, str(APP / "local" / "gestor.py")]
estado = json.loads(subprocess.run([*gestor, "estado"], capture_output=True, text=True, encoding="utf-8",
                                   check=True).stdout)
assert estado["arranque_automatico"] != "no instalado", estado
print("Arranque automático:", estado["arranque_automatico"])
subprocess.run([*gestor, "desinstalar"], check=True, capture_output=True)
assert c.NOMBRE_MCP not in json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
assert (APP / "instance").is_dir(), "desinstalar no puede borrar los datos"
print("Desinstalación: correcta, con los datos conservados")
