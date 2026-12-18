"""Entorno de ejecución de la UAT: servidor limpio, navegadores, usuarios y ayudas de sesión."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pyotp
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASSWORDS = {"ana@uat.es": "Ana-Segura-2026!", "bruno@uat.es": "Bruno-Segura-2026!", "carla@uat.es": "Carla-2026!"}
YEAR = 2026


def make_pdf(title: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(60, 780, title)
    c.setFont("Helvetica", 11)
    c.drawString(60, 755, "Documento de prueba generado para la UAT de Gestión Autónomos.")
    c.showPage()
    c.save()
    return buf.getvalue()


def make_png(color=(31, 58, 95)) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (240, 80), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 76, 76), 14, fill=color)
    d.text((92, 30), "Ana García · Consultoría", fill=color)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class Env:
    def __init__(self, out: Path, port: int = 5099):
        self.out = out
        self.port = port
        self.base = f"http://localhost:{port}"
        self.db_path = Path("/tmp/uat.db")
        self.files = out / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.ids: dict = {}
        self.tokens: dict = {}
        self.proc = None

    # ------------------------------------------------------------------ servidor
    def snapshot(self, name: str):
        """Copia de la base de datos y de los ids tras un bloque (solo para depurar con UAT_RESUME)."""
        import shutil
        import sqlite3

        d = Path(f"/tmp/uat_snap_{name}")
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        src = sqlite3.connect(self.db_path)
        dst = sqlite3.connect(d / "uat.db")
        src.backup(dst)
        src.close(), dst.close()
        (d / "ids.json").write_text(json.dumps(self.ids))
        if (self.out / "uploads").exists():
            shutil.copytree(self.out / "uploads", d / "uploads")

    def start_server(self, resume: str | None = None):
        import shutil

        for p in (self.db_path, Path(str(self.db_path) + "-wal"), Path(str(self.db_path) + "-shm")):
            p.unlink(missing_ok=True)
        if resume:
            d = Path(f"/tmp/uat_snap_{resume}")
            shutil.copy(d / "uat.db", self.db_path)
            self.ids = json.loads((d / "ids.json").read_text())
            if (d / "uploads").exists():
                shutil.rmtree(self.out / "uploads", ignore_errors=True)
                shutil.copytree(d / "uploads", self.out / "uploads")
        env = dict(os.environ, DATABASE_URL=f"sqlite:///{self.db_path}", SECRET_KEY="uat-secret-key-0123456789abcdef0123456789",
                   FLASK_APP="wsgi.py", UPLOAD_FOLDER=str(self.out / "uploads"))
        os.environ.update({k: env[k] for k in ("DATABASE_URL", "SECRET_KEY", "UPLOAD_FOLDER")})
        subprocess.run(["flask", "db", "upgrade"], cwd=ROOT, env=env, check=True, capture_output=True)
        self.proc = subprocess.Popen(["flask", "run", "--port", str(self.port), "--host", "127.0.0.1"], cwd=ROOT,
                                     env=env, stdout=open(self.out / "server.log", "w"), stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                requests.get(self.base + "/login", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.5)
        from app import create_app

        self.app = create_app()

    def stop_server(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=10)

    # ------------------------------------------------------------------ base de datos (lectura)
    def q(self, fn):
        from app.extensions import db

        with self.app.app_context():
            db.session.remove()
            return fn(db)

    def user_id(self, email):
        from app.models import User

        return self.q(lambda db: User.query.filter_by(email=email).first().id)

    def totp(self, email: str) -> str:
        """Código 2FA válido y no usado (la app rechaza repetir el mismo intervalo)."""
        from app.models import User
        from app.security import decrypt_secret

        def read(db):
            u = User.query.filter_by(email=email).first()
            return decrypt_secret(u.totp_secret_enc), u.totp_last_counter

        secret, last = self.q(read)
        t = pyotp.TOTP(secret)
        now = t.timecode(datetime.now())
        counter = max(now, (last or 0) + 1)
        while counter > now + 1:
            time.sleep(2)
            now = t.timecode(datetime.now())
        return t.generate_otp(counter)

    # ------------------------------------------------------------------ sesión
    def login(self, page, email: str, password: str | None = None):
        password = password or PASSWORDS[email]
        page.goto(self.base + "/login")
        page.fill("input[name=email]", email)
        page.fill("input[name=password]", password)
        page.click("form button.btn-primary")
        page.wait_for_load_state("networkidle")
        if "/2fa/verificar" in page.url:
            page.fill("input[name=code]", self.totp(email))
            page.click("form button.btn-primary")
            page.wait_for_load_state("networkidle")
        if "/condiciones/aceptar" in page.url:  # primer acceso: aceptar condiciones de uso y privacidad
            page.check("input[name=accept]")
            page.click("form button.btn-primary")
            page.wait_for_load_state("networkidle")

    def go(self, page, path: str):
        page.goto(self.base + path)
        page.wait_for_load_state("networkidle")
        if path.startswith("/admin/usuarios"):
            self.admin_confirm(page)
        return page

    def admin_confirm(self, page):
        """Gestionar cuentas pide el código 2FA del administrador (vale 10 minutos): se confirma si hace falta."""
        form = page.locator("form[action$='/admin/confirmar']")
        if form.count() == 0:
            return
        email = (form.get_attribute("data-admin") or "").strip()
        form.locator("input[name=code]").fill(self.totp(email))
        form.locator("button").click()
        page.wait_for_load_state("networkidle")

    def file(self, name: str, content: bytes) -> str:
        p = self.files / name
        p.write_bytes(content)
        return str(p)

    # ------------------------------------------------------------------ MCP
    def mcp(self, uat, token: str, name: str, check=True, **arguments):
        time.sleep(0.55)  # el servidor limita a 120 llamadas por minuto
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
        r = requests.post(self.base + "/mcp", json=body, headers={"Authorization": f"Bearer {token}"}, timeout=60)
        uat.mark_tool(name)
        res = r.json().get("result") or r.json()
        if check and (r.status_code != 200 or res.get("isError") or "error" in res):
            raise AssertionError(f"{name}: {json.dumps(res, ensure_ascii=False)[:400]}")
        return res.get("structuredContent", res)

    def rpc(self, token: str | None, method: str, params: dict | None = None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return requests.post(self.base + "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method,
                                                       "params": params or {}}, headers=headers, timeout=30)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def num(text: str) -> float:
    """«1.234,56 €» → 1234.56"""
    m = re.search(r"-?[\d.]+,\d{2}", text)
    return float(m.group(0).replace(".", "").replace(",", ".")) if m else float("nan")
