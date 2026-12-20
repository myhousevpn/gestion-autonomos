#!/usr/bin/env python3
"""Aviso que abre la app al pulsarlo (macOS y Linux).

    python local/aviso_clic.py "<título>" "<texto>" "<url>"

En esos sistemas hay que esperar a que el usuario pulse el aviso, así que comun.notificar lo lanza como proceso
aparte (en Windows no hace falta: la propia notificación abre el enlace). Si lo pulsa, se asegura de que la web
local esté en marcha y la abre en el navegador. Solo biblioteca estándar.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from local import comun as c  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    titulo, texto, url = argv
    try:
        pulsado = c.aviso_mac_con_boton(titulo, texto) if c.ES_MAC else c.aviso_linux_con_accion(titulo, texto)
    except Exception as exc:  # noqa: BLE001
        c.log(f"No se pudo mostrar el aviso: {exc}")
        return 1
    if pulsado:
        if url.startswith(c.url_base()):
            c.asegurar_servidor(espera=60)
        c.abrir_url(url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
