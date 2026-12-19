"""Empaqueta la extensión de Claude Desktop: local/dist/gestion-autonomos.mcpb

Un .mcpb es un ZIP con manifest.json en la raíz (formato MCP Bundle). Contiene el servidor de la extensión
(Node, sin dependencias), el icono y una copia de los instaladores (local/instalar.sh y local/instalar.ps1) para
poder instalar la app en un ordenador donde aún no hay nada. Para instalarla: doble clic en el fichero, o en Claude
Desktop: Configuración → Extensiones → Configuración avanzada → Instalar extensión.

Ejecútalo cada vez que cambies la extensión o los instaladores (tests/test_local.py comprueba que está al día):
    python local/construir_extension.py
El ZIP es reproducible (sin compresión y con fechas fijas): el mismo código da siempre el mismo fichero.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

LOCAL = Path(__file__).resolve().parent
EXT = LOCAL / "claude-extension"
SALIDA = LOCAL / "dist" / "gestion-autonomos.mcpb"

FICHEROS = [
    ("manifest.json", EXT / "manifest.json"),
    ("icon.png", EXT / "icon.png"),
    ("server/index.js", EXT / "server" / "index.js"),
    ("scripts/instalar.sh", LOCAL / "instalar.sh"),
    ("scripts/instalar.ps1", LOCAL / "instalar.ps1"),
]


def construir() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for nombre, origen in FICHEROS:
            info = zipfile.ZipInfo(nombre, date_time=(2026, 1, 1, 0, 0, 0))
            modo = 0o755 if nombre.endswith((".sh", ".js")) else 0o644
            info.external_attr = (0o100000 | modo) << 16
            info.create_system = 3   # Unix: conserva los permisos de ejecución
            z.writestr(info, origen.read_bytes())
    return buf.getvalue()


if __name__ == "__main__":
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    datos = construir()
    SALIDA.write_bytes(datos)
    print(f"Generado {SALIDA.relative_to(LOCAL.parent)} ({len(datos) // 1024} KB).")
