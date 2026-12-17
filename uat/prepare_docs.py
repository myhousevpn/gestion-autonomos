"""Prepara los datos de los documentos Word: capturas en JPEG, tamaños de imagen, matrices de rutas y herramientas.

python -m uat.prepare_docs <carpeta_resultados>   → <carpeta>/manifest.json y <carpeta>/jpg/
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def main(folder: str):
    out = Path(folder)
    data = json.loads((out / "results.json").read_text())
    jdir = out / "jpg"
    jdir.mkdir(exist_ok=True)
    images = {}
    for png in sorted((out / "shots").glob("*.png")):
        jpg = jdir / (png.stem + ".jpg")
        im = Image.open(png).convert("RGB")
        if im.width > 1400:
            im = im.resize((1400, round(im.height * 1400 / im.width)), Image.LANCZOS)
        im.save(jpg, "JPEG", quality=82)
        images[png.name] = {"path": str(jpg), "w": im.width, "h": im.height}
    diagrams = {}
    for png in sorted((out / "diagrams").glob("*.png")):
        with Image.open(png) as im:
            diagrams[png.stem] = {"path": str(png), "w": im.width, "h": im.height}

    os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/uat_manifest.db")
    os.environ.setdefault("SECRET_KEY", "uat-docs-secret-key-0123456789abcdef0123456789")
    sys.path.insert(0, str(ROOT))
    from app import create_app

    app = create_app()
    from app.mcp.tools import TOOLS

    routes = []
    for r in sorted(app.url_map.iter_rules(), key=lambda r: (r.rule, r.endpoint)):
        if r.endpoint == "static":
            continue
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            key = f"{m} {r.endpoint}"
            routes.append({"metodo": m, "ruta": r.rule, "endpoint": r.endpoint,
                           "escenarios": data["route_hits"].get(key, [])})
    tools = [{"nombre": t.name, "titulo": t.title, "escritura": bool(t.write),
              "escenarios": data["tool_hits"].get(t.name, [])} for t in TOOLS.values()]
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                            text=True).stdout.strip()
    defects = json.loads((ROOT / "uat" / "defects.json").read_text())
    manifest = {"generated": datetime.now().strftime("%d/%m/%Y %H:%M"), "commit": commit, "scenarios":
                data["scenarios"], "images": images, "diagrams": diagrams, "routes": routes, "tools": tools,
                "defects": defects}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1, default=str))
    print(f"{len(images)} capturas · {len(diagrams)} diagramas · {len(routes)} rutas · {len(tools)} herramientas")


if __name__ == "__main__":
    main(sys.argv[1])
