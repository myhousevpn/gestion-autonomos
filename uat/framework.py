"""Motor de pruebas de aceptación (UAT) con evidencias.

Cada escenario es un recorrido real por la aplicación con un navegador (Playwright) o por el MCP. Cada paso:
acción → comprobación del resultado esperado → captura de pantalla. El resultado se guarda en ``results.json`` y
alimenta los documentos Word (``build_docs.js``) y los diagramas (``diagrams.py``).

Además registra qué rutas de la web y qué herramientas del MCP toca cada escenario para la matriz de cobertura.
"""
from __future__ import annotations

import html
import json
import re
import time
import traceback
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from werkzeug.exceptions import HTTPException


@dataclass
class Step:
    n: int
    action: str
    expected: str
    obtained: str = ""
    status: str = "PENDIENTE"
    shot: str | None = None
    actor: str = ""
    duration: float = 0.0


@dataclass
class Scenario:
    id: str
    title: str
    area: str
    objective: str
    actor: str
    preconditions: list
    data: list
    flow: list
    priority: str = "Alta"
    kind: str = "Funcional"
    steps: list = field(default_factory=list)
    routes: set = field(default_factory=set)
    tools: set = field(default_factory=set)
    started: str = ""
    finished: str = ""

    @property
    def status(self) -> str:
        if not self.steps:
            return "PENDIENTE"
        return "SUPERADO" if all(s.status == "OK" for s in self.steps) else "FALLIDO"


class CheckFailed(AssertionError):
    pass


class UAT:
    def __init__(self, base: str, out: Path, app):
        self.base = base.rstrip("/")
        self.out = out
        (out / "shots").mkdir(parents=True, exist_ok=True)
        self.app = app
        self.adapter = app.url_map.bind("localhost")
        self.scenarios: list[Scenario] = []
        self.cur: Scenario | None = None
        self.route_hits: dict[str, set] = defaultdict(set)
        self.tool_hits: dict[str, set] = defaultdict(set)
        self.evidence_page = None

    # ------------------------------------------------------------------ cobertura
    def track(self, page):
        page.on("request", lambda r: self.hit(r.url, r.method))
        return page

    def hit(self, url: str, method: str):
        u = urlparse(url)
        if not url.startswith(self.base) or u.path.startswith("/static/"):
            return
        try:
            endpoint, _ = self.adapter.match(u.path, method=method)
        except HTTPException:
            return
        except Exception:  # noqa: BLE001
            return
        key = f"{method} {endpoint}"
        if self.cur:
            self.cur.routes.add(key)
            self.route_hits[key].add(self.cur.id)

    # ------------------------------------------------------------------ escenarios
    @contextmanager
    def scenario(self, id, title, area, objective, actor, preconditions, data, flow, priority="Alta",
                 kind="Funcional"):
        sc = Scenario(id, title, area, objective, actor, preconditions, data, flow, priority, kind)
        sc.started = datetime.now().isoformat(timespec="seconds")
        self.scenarios.append(sc)
        self.cur = sc
        print(f"\n=== {id} · {title}", flush=True)
        try:
            yield sc
        finally:
            sc.finished = datetime.now().isoformat(timespec="seconds")
            self.cur = None
            self.save()

    def step(self, action: str, expected: str, fn, page=None, shot="viewport", focus: str | None = None,
             actor: str = ""):
        sc = self.cur
        n = len(sc.steps) + 1
        st = Step(n, action, expected, actor=actor or sc.actor)
        t0 = time.time()
        try:
            obtained = fn()
            st.obtained = obtained if isinstance(obtained, str) and obtained else "Coincide con lo esperado."
            st.status = "OK"
        except Exception as exc:  # noqa: BLE001
            st.status = "KO"
            st.obtained = f"{type(exc).__name__}: {exc}"[:600]
            print(traceback.format_exc(limit=3), flush=True)
        st.duration = round(time.time() - t0, 2)
        if page is not None and shot:
            path = self.out / "shots" / f"{sc.id}_{n:02d}.png"
            try:
                if focus:
                    try:
                        page.locator(focus).first.scroll_into_view_if_needed(timeout=3000)
                    except Exception:  # noqa: BLE001
                        pass
                if shot == "element" and focus:
                    page.locator(focus).first.screenshot(path=str(path), timeout=8000)
                else:
                    page.screenshot(path=str(path), full_page=(shot == "full"), timeout=15000)
                st.shot = path.name
            except Exception as exc:  # noqa: BLE001
                print("  (sin captura)", exc)
        sc.steps.append(st)
        print(f"  [{st.status}] {n:02d} {action[:90]}" + ("" if st.status == "OK" else f" → {st.obtained[:200]}"),
              flush=True)
        return st.status == "OK"

    # ------------------------------------------------------------------ evidencias de API (MCP, descargas)
    def evidence(self, title: str, request: dict | str | None, response: dict | str, note: str = ""):
        """Pinta una petición/respuesta como página y la fotografía (para el MCP y las descargas)."""
        def fmt(obj):
            if obj is None:
                return ""
            text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2, default=str)
            if len(text) > 2600:
                text = text[:2600] + "\n… (recortado)"
            return html.escape(text)
        doc = f"""<html><head><meta charset="utf-8"><style>
        body{{font-family:Inter,Segoe UI,Arial,sans-serif;margin:0;background:#f4f6fa;color:#1f2937}}
        .bar{{background:#1f3a5f;color:#fff;padding:14px 22px;font-weight:600;font-size:15px}}
        .wrap{{padding:18px 22px}} h3{{margin:6px 0 8px;font-size:13px;color:#475569;text-transform:uppercase;letter-spacing:.04em}}
        pre{{background:#0f172a;color:#e2e8f0;padding:14px;border-radius:8px;font-size:12px;white-space:pre-wrap;word-break:break-word;margin:0 0 14px}}
        .note{{background:#e0f2fe;border-left:4px solid #0284c7;padding:10px 12px;border-radius:6px;font-size:13px;margin-bottom:12px}}
        </style></head><body><div class="bar">{html.escape(title)}</div><div class="wrap">
        {f'<div class="note">{html.escape(note)}</div>' if note else ''}
        {('<h3>Petición</h3><pre>' + fmt(request) + '</pre>') if request is not None else ''}
        <h3>Respuesta</h3><pre>{fmt(response)}</pre></div></body></html>"""
        self.evidence_page.set_content(doc)
        return self.evidence_page

    def mark_tool(self, name: str):
        if self.cur:
            self.cur.tools.add(name)
            self.tool_hits[name].add(self.cur.id)
            self.hit(self.base + "/mcp", "POST")

    # ------------------------------------------------------------------ resultados
    def save(self):
        data = {"generated": datetime.now().isoformat(timespec="seconds"), "scenarios": []}
        for sc in self.scenarios:
            d = asdict(sc)
            d["routes"] = sorted(sc.routes)
            d["tools"] = sorted(sc.tools)
            d["status"] = sc.status
            data["scenarios"].append(d)
        data["route_hits"] = {k: sorted(v) for k, v in self.route_hits.items()}
        data["tool_hits"] = {k: sorted(v) for k, v in self.tool_hits.items()}
        (self.out / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str))


# ---------------------------------------------------------------------- ayudas de página
def body_text(page) -> str:
    return page.inner_text("body")


def see(page, *texts, absent=()) -> str:
    t = body_text(page)
    missing = [x for x in texts if x.lower() not in t.lower()]
    if missing:
        raise CheckFailed(f"No aparece en pantalla: {missing}")
    present = [x for x in absent if x.lower() in t.lower()]
    if present:
        raise CheckFailed(f"Aparece y no debería: {present}")
    return "Se muestra: " + "; ".join(f"«{x}»" for x in texts) if texts else "Pantalla correcta."


def flash(page) -> str:
    loc = page.locator(".alert").first
    try:
        return re.sub(r"\s+", " ", loc.inner_text(timeout=2000)).strip()
    except Exception:  # noqa: BLE001
        return ""


def expect_flash(page, *texts, kind=None) -> str:
    msgs = [re.sub(r"\s+", " ", x) for x in page.locator(".alert").all_inner_texts()]
    joined = " | ".join(msgs)
    for t in texts:
        if t.lower() not in joined.lower():
            raise CheckFailed(f"Mensaje esperado «{t}» no encontrado. Mensajes: {joined or '(ninguno)'}")
    return f"Mensaje: «{joined.strip()[:300]}»"


def fill(page, values: dict, scope: str = ""):
    for name, value in values.items():
        loc = page.locator(f"{scope} [name='{name}']".strip()).first
        loc.evaluate("e => { const d = e.closest('details'); if (d) d.open = true; }")
        tag = loc.evaluate("e => e.tagName.toLowerCase()")
        typ = (loc.get_attribute("type") or "").lower()
        if tag == "select":
            vals = loc.evaluate("e => [...e.options].map(o => o.value)")
            if str(value) in vals:
                loc.select_option(value=str(value))
            else:
                loc.select_option(label=str(value))
        elif typ == "checkbox":
            loc.set_checked(bool(value))
        elif typ == "radio":
            r = page.locator(f"{scope} [name='{name}'][value='{value}']".strip()).first
            rid = r.get_attribute("id")
            lab = page.locator(f"label[for='{rid}']") if rid else None
            if lab is not None and lab.count():
                lab.first.click()
            else:
                r.check(force=True)
        elif typ == "file":
            loc.set_input_files(value)
        else:
            loc.fill(str(value))


def submit(page, text: str | None = None, scope: str = "main"):
    if text:
        page.locator(f"{scope} button:has-text('{text}'), {scope} input[type=submit][value='{text}']").first.click()
    else:
        page.locator(f"{scope} form button[type=submit], {scope} form button:not([type])").first.click()
    page.wait_for_load_state("networkidle")
