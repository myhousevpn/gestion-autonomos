"""Ejecuta la UAT completa: python -m uat.run [salida] [módulos…]"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from .env import Env
from .framework import UAT

MODULES = ["sc_web_a", "sc_web_b", "sc_web_c", "sc_mcp", "sc_nf"]


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/uat_out")
    only = sys.argv[2:] or MODULES
    out.mkdir(parents=True, exist_ok=True)
    env = Env(out)
    # Certificado de firma de pruebas para TicketBAI (el servidor lo lee de TICKETBAI_CERT_PEM / TICKETBAI_KEY_PEM)
    import subprocess

    key, crt = out / "tbai_key.pem", out / "tbai_cert.pem"
    if not crt.exists():
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out",
                        str(crt), "-days", "30", "-subj", "/CN=Certificado de pruebas TicketBAI"], check=True,
                       capture_output=True)
    os.environ["TICKETBAI_CERT_PEM"], os.environ["TICKETBAI_KEY_PEM"] = str(crt), str(key)
    resume = os.environ.get("UAT_RESUME")
    env.start_server(resume)
    u = UAT(env.base, out, env.app)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            P = {}

            def ctx(name, **kw):
                c = browser.new_context(viewport=kw.pop("viewport", {"width": 1366, "height": 860}),
                                        accept_downloads=True, locale="es-ES", **kw)
                page = c.new_page()
                page.on("dialog", lambda d: d.accept())
                page.set_default_timeout(8000)
                P[name] = u.track(page)
                return page

            for name in ("A", "L", "B", "X", "C"):
                ctx(name)
            ctx("M", viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
            u.evidence_page = browser.new_context(viewport={"width": 1100, "height": 760}).new_page()
            if resume:
                env.login(P["A"], "ana@uat.es")
            for mod in MODULES:
                if mod in only:
                    __import__(f"uat.{mod}", fromlist=["run"]).run(u, env, P)
                    env.snapshot(mod)
            browser.close()
    finally:
        u.save()
        env.stop_server()
    ok = sum(1 for s in u.scenarios if s.status == "SUPERADO")
    print(f"\nEscenarios: {len(u.scenarios)} · superados {ok} · fallidos {len(u.scenarios) - ok}")


if __name__ == "__main__":
    main()
