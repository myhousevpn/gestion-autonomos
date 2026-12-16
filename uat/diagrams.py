"""Diagramas de flujo de la UAT (Graphviz): uno por escenario y los mapas generales de la aplicación.

python -m uat.diagrams <carpeta_resultados>   → <carpeta>/diagrams/*.png
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

FONT = "DejaVu Sans"
NAVY, BLUE, LIGHT, GREEN, AMBER, GREY = "#1f3a5f", "#2563eb", "#eef3fb", "#15803d", "#b45309", "#64748b"


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _wrap(s: str, width=22) -> str:
    return "\\n".join(textwrap.wrap(s, width)) or s


def _node(name: str) -> str:
    label = _wrap(_q(name))
    low = name.lower()
    if low in {"inicio", "fin"}:
        color = GREEN if low == "inicio" else NAVY
        return (f'"{_q(name)}" [label="{label}", shape=ellipse, style="filled", fillcolor="{color}", '
                f'fontcolor="white", color="{color}"];')
    if name.rstrip().endswith("?"):
        return (f'"{_q(name)}" [label="{label}", shape=diamond, style="filled", fillcolor="#fff7e6", '
                f'color="{AMBER}", fontcolor="#7c2d12", margin="0.02,0.02"];')
    if any(w in low for w in ("error", "aviso", "rechaz", "404", "400", "403", "bloqueo", "bloquea", "bloqueado", "no se envía", "defecto")):
        return (f'"{_q(name)}" [label="{label}", shape=box, style="rounded,filled", fillcolor="#fdecec", '
                f'color="#b91c1c", fontcolor="#7f1d1d"];')
    return (f'"{_q(name)}" [label="{label}", shape=box, style="rounded,filled", fillcolor="{LIGHT}", '
            f'color="{BLUE}", fontcolor="#0f172a"];')


def flow_dot(title: str, edges: list, rankdir="TB") -> str:
    nodes = []
    for e in edges:
        for n in e[:2]:
            if n not in nodes:
                nodes.append(n)
    lines = [f'digraph G {{ graph [rankdir={rankdir}, bgcolor="white", pad="0.3", nodesep="0.35", ranksep="0.42", '
             f'fontname="{FONT}", label="{_q(title)}", labelloc=t, fontsize=15, fontcolor="{NAVY}"];',
             f'node [fontname="{FONT}", fontsize=11, penwidth=1.3, margin="0.14,0.07"];',
             f'edge [fontname="{FONT}", fontsize=10, color="{GREY}", fontcolor="#334155", arrowsize=0.75, '
             f'penwidth=1.2];']
    lines += [_node(n) for n in nodes]
    for e in edges:
        attrs = f' [label=" {_q(e[2])} ", fontcolor="{AMBER}"]' if len(e) > 2 and e[2] else ""
        lines.append(f'"{_q(e[0])}" -> "{_q(e[1])}"{attrs};')
    lines.append("}")
    return "\n".join(lines)


def render(dot: str, out: Path, dpi=150):
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["dot", "-Tpng", f"-Gdpi={dpi}", "-o", str(out)], input=dot.encode(), check=True)


# ---------------------------------------------------------------------- mapas generales
def app_map() -> str:
    groups = {
        "Acceso": ["Instalación (administrador)", "Acceso + 2FA", "Cambiar contraseña"],
        "Facturación": ["Facturas emitidas", "Facturas recibidas", "Presupuestos", "Clientes y proveedores",
                        "Documentos", "Verifactu"],
        "Finanzas": ["Mis gastos", "Inmuebles en alquiler", "Contabilidad (PGC)"],
        "Hacienda y Seguridad Social": ["Mi perfil y obligaciones", "Modelos AEAT", "Presentar en la AEAT",
                                        "Seguridad Social", "Trámites", "Calendario"],
        "Administración": ["Ajustes", "Usuarios y auditoría"],
        "Asistente de IA (MCP)": ["Tokens", "111 herramientas", "Puente Claude Desktop"],
    }
    colors = ["#e0e7ff", "#dbeafe", "#dcfce7", "#fef3c7", "#f1f5f9", "#fae8ff"]
    lines = [f'digraph G {{ graph [rankdir=TB, bgcolor="white", pad="0.3", nodesep="0.3", ranksep="0.35", '
             f'fontname="{FONT}", label="Mapa de la aplicación Gestión Autónomos", labelloc=t, fontsize=16, '
             f'fontcolor="{NAVY}", compound=true];',
             f'node [fontname="{FONT}", fontsize=11, shape=box, style="rounded,filled", penwidth=1.2];',
             f'edge [color="{GREY}", arrowsize=0.7];',
             f'"Inicio" [shape=ellipse, fillcolor="{GREEN}", fontcolor=white, color="{GREEN}"];']
    for i, (g, items) in enumerate(groups.items()):
        lines.append(f'subgraph cluster_{i} {{ label="{_q(g)}"; style="rounded,filled"; fillcolor="{colors[i]}"; '
                     f'color="{BLUE}"; fontname="{FONT}"; fontsize=12; fontcolor="{NAVY}";')
        for it in items:
            lines.append(f'"{_q(it)}" [fillcolor="white", color="{BLUE}", label="{_wrap(_q(it), 18)}"];')
        for a, b in zip(items, items[1:]):
            lines.append(f'"{_q(a)}" -> "{_q(b)}" [style=invis];')
        lines.append("}")
        lines.append(f'"Inicio" -> "{_q(items[0])}" [lhead=cluster_{i}];')
    lines.append("}")
    return "\n".join(lines)


GENERAL = {
    "mapa_aplicacion": ("Mapa de la aplicación", None),
    "flujo_datos": ("Cómo viajan los datos por la aplicación", [
        ("Inicio", "Presupuesto"), ("Presupuesto", "Factura emitida"), ("Inicio", "Factura recibida / gasto"),
        ("Mis gastos", "Factura recibida / gasto"), ("Cuota de autónomos", "Factura recibida / gasto"),
        ("Factura emitida", "Registro Verifactu (QR)"), ("Factura emitida", "Libros registro"),
        ("Factura recibida / gasto", "Libros registro"), ("Factura emitida", "Asientos PGC"),
        ("Factura recibida / gasto", "Asientos PGC"), ("Libros registro", "Modelos AEAT"),
        ("Asientos PGC", "Modelos AEAT"), ("Inmuebles en alquiler", "Modelos AEAT"),
        ("Modelos AEAT", "Fichero oficial (BOE)"), ("Fichero oficial (BOE)", "Sede de la AEAT"),
        ("Sede de la AEAT", "Justificante en la app"), ("Justificante en la app", "Fin")]),
    "ciclo_autonomo": ("Ciclo anual de una autónoma", [
        ("Inicio", "Alta: perfil, RETA y 036"), ("Alta: perfil, RETA y 036", "Día a día"),
        ("Día a día", "Facturas emitidas y cobros"), ("Día a día", "Gastos y justificantes"),
        ("Facturas emitidas y cobros", "¿Fin de trimestre?"), ("Gastos y justificantes", "¿Fin de trimestre?"),
        ("¿Fin de trimestre?", "Día a día", "No"), ("¿Fin de trimestre?", "303 · 130 · 111 · 115 · 349", "Sí"),
        ("303 · 130 · 111 · 115 · 349", "Presentar en la AEAT"), ("Presentar en la AEAT", "Justificante en la app"),
        ("Justificante en la app", "¿Enero?"), ("¿Enero?", "Día a día", "No"),
        ("¿Enero?", "Anuales: 390 · 190 · 180 · 347", "Sí"), ("Anuales: 390 · 190 · 180 · 347", "Renta (100) con libros"),
        ("Renta (100) con libros", "Regularización RETA"), ("Regularización RETA", "Fin")]),
    "ciclo_empresa": ("Ciclo anual de una empresa (SL)", [
        ("Inicio", "Constitución: Registro Mercantil, 036, FNMT"), ("Constitución: Registro Mercantil, 036, FNMT", "Día a día"),
        ("Día a día", "Facturas → asientos automáticos"), ("Día a día", "Nóminas y bancos (plantillas)"),
        ("Facturas → asientos automáticos", "¿Fin de trimestre?"), ("Nóminas y bancos (plantillas)", "¿Fin de trimestre?"),
        ("¿Fin de trimestre?", "Día a día", "No"), ("¿Fin de trimestre?", "303 · 111 · 115 · 123 · 202", "Sí"),
        ("303 · 111 · 115 · 123 · 202", "¿Cierre del año?"), ("¿Cierre del año?", "Día a día", "No"),
        ("¿Cierre del año?", "Liquidar IVA, amortizar, IS", "Sí"), ("Liquidar IVA, amortizar, IS", "¿Cuadra con la AEAT?"),
        ("¿Cuadra con la AEAT?", "Corregir", "No"), ("Corregir", "Liquidar IVA, amortizar, IS"),
        ("¿Cuadra con la AEAT?", "Cerrar ejercicio (apertura siguiente)", "Sí"),
        ("Cerrar ejercicio (apertura siguiente)", "Modelo 200 · 390 · 347 · 190 · 193 · 232"),
        ("Modelo 200 · 390 · 347 · 190 · 193 · 232", "Depósito de cuentas"), ("Depósito de cuentas", "Fin")]),
    "presentacion_aeat": ("Presentación de un modelo en la AEAT", [
        ("Inicio", "Modelo calculado"), ("Modelo calculado", "¿Quién lo presenta?"),
        ("¿Quién lo presenta?", "Descargar fichero (enlace 30 min)", "Yo"),
        ("¿Quién lo presenta?", "Asistente: guia_presentacion_aeat", "Asistente IA"),
        ("Asistente: guia_presentacion_aeat", "Abre la Sede en el navegador"),
        ("Descargar fichero (enlace 30 min)", "Abre la Sede en el navegador"),
        ("Abre la Sede en el navegador", "El usuario se identifica (Cl@ve / certificado)"),
        ("El usuario se identifica (Cl@ve / certificado)", "Importar y validar"),
        ("Importar y validar", "¿El usuario dice «sí»?"), ("¿El usuario dice «sí»?", "No se envía", "No"),
        ("¿El usuario dice «sí»?", "autorizar_envio_aeat (auditoría)", "Sí"),
        ("autorizar_envio_aeat (auditoría)", "Firmar y enviar"), ("Firmar y enviar", "Justificante (enlace 3 h)"),
        ("Justificante (enlace 3 h)", "Presentado en la app"), ("Presentado en la app", "Fin"), ("No se envía", "Fin")]),
    "acceso_seguridad": ("Acceso, roles y seguridad", [
        ("Inicio", "¿Hay usuarios?"), ("¿Hay usuarios?", "Crear administrador", "No"),
        ("¿Hay usuarios?", "Pantalla de acceso", "Sí"), ("Crear administrador", "Pantalla de acceso"),
        ("Pantalla de acceso", "¿Contraseña correcta?"), ("¿Contraseña correcta?", "Error (8 fallos → bloqueo 15 min)", "No"),
        ("¿Contraseña correcta?", "¿2FA configurado?", "Sí"), ("¿2FA configurado?", "QR + códigos de recuperación", "No"),
        ("¿2FA configurado?", "Código 2FA", "Sí"), ("QR + códigos de recuperación", "¿Contraseña temporal?"),
        ("Código 2FA", "¿Contraseña temporal?"), ("¿Contraseña temporal?", "Cambiar contraseña", "Sí"),
        ("¿Contraseña temporal?", "Aplicación (solo sus datos)", "No"), ("Cambiar contraseña", "Aplicación (solo sus datos)"),
        ("Aplicación (solo sus datos)", "¿Administrador?"), ("¿Administrador?", "Usuarios y auditoría", "Sí"),
        ("¿Administrador?", "Fin", "No"), ("Usuarios y auditoría", "Fin")]),
    "arquitectura_mcp": ("Asistente de IA: conexión MCP", [
        ("Inicio", "Ajustes → crear token"), ("Ajustes → crear token", "¿Cliente?"),
        ("¿Cliente?", "HTTP POST /mcp (Bearer)", "Remoto"), ("¿Cliente?", "Puente stdio (Claude Desktop)", "Local"),
        ("Puente stdio (Claude Desktop)", "HTTP POST /mcp (Bearer)"), ("HTTP POST /mcp (Bearer)", "¿Token válido?"),
        ("¿Token válido?", "401 No autorizado", "No"), ("¿Token válido?", "¿Herramienta de escritura?", "Sí"),
        ("¿Herramienta de escritura?", "¿Token con escritura?", "Sí"),
        ("¿Token con escritura?", "Rechazado: solo lectura", "No"), ("¿Token con escritura?", "Misma lógica que la web", "Sí"),
        ("¿Herramienta de escritura?", "Misma lógica que la web", "No"), ("Misma lógica que la web", "Auditoría + respuesta"),
        ("Auditoría + respuesta", "Fin"), ("401 No autorizado", "Fin"), ("Rechazado: solo lectura", "Fin")]),
}


def main(folder: str):
    out = Path(folder)
    data = json.loads((out / "results.json").read_text())
    ddir = out / "diagrams"
    for sc in data["scenarios"]:
        if sc.get("flow"):
            render(flow_dot(f"{sc['id']} · {sc['title']}", [tuple(e) for e in sc["flow"]]), ddir / f"{sc['id']}.png")
    for key, (title, edges) in GENERAL.items():
        dot = app_map() if edges is None else flow_dot(title, edges)
        render(dot, ddir / f"general_{key}.png", dpi=170)
    print(f"{len(list(ddir.glob('*.png')))} diagramas en {ddir}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/uat_out")
