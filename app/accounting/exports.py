"""Descarga de los libros contables en Excel (.xlsx), CSV y PDF.

El libro diario y el de inventarios y cuentas anuales (balance y pérdidas y ganancias) son los que se legalizan
en el Registro Mercantil (art. 25 del Código de Comercio y art. 18 de la Ley 14/2013): la aplicación Legalia 2 del
Colegio de Registradores admite estos ficheros.
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..utils import csv_text, xlsx_text_cells
from . import reports

BOOKS = {"diario": "Libro diario", "mayor": "Libro mayor", "sumas": "Balance de sumas y saldos",
         "balance": "Balance de situación", "pyg": "Cuenta de pérdidas y ganancias"}
FORMATS = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv",
           "pdf": "application/pdf"}


def _n(v) -> float:
    return float(v or 0)


def table(user_id: int, book: str, year: int, account: str = "") -> tuple[str, list[str], list[list], list[int]]:
    """(título, cabeceras, filas, columnas numéricas)."""
    if book == "diario":
        rows = []
        for e in reports.journal(user_id, year):
            for n, ln in enumerate(e["apuntes"]):
                rows.append([e["numero"] if n == 0 else "", e["fecha"] if n == 0 else "",
                             e["concepto"] if n == 0 else "", ln["cuenta"], ln["nombre_cuenta"], ln["descripcion"],
                             ln["debe"] or "", ln["haber"] or ""])
        return (f"Libro diario {year}", ["Asiento", "Fecha", "Concepto", "Cuenta", "Nombre de la cuenta",
                                         "Descripción", "Debe", "Haber"], rows, [6, 7])
    if book == "mayor":
        if not account:
            raise ValueError("Indica la cuenta del libro mayor.")
        m = reports.ledger(user_id, year, account)
        rows = [["", f"{year}-01-01", "Saldo inicial", "", "", "", _n(m["saldo_inicial"])]]
        rows += [[mv["asiento"], mv["fecha"].isoformat(), mv["concepto"], mv["cuenta"], _n(mv["debe"]) or "",
                  _n(mv["haber"]) or "", _n(mv["saldo"])] for mv in m["movimientos"]]
        rows.append(["", "", "Totales", "", _n(m["total_debe"]), _n(m["total_haber"]), _n(m["saldo_final"])])
        return (f"Libro mayor {year} · {m['cuenta']} {m['nombre']}",
                ["Asiento", "Fecha", "Concepto", "Cuenta", "Debe", "Haber", "Saldo"], rows, [4, 5, 6])
    if book == "sumas":
        tb = reports.trial_balance(user_id, year)
        rows = [[r["cuenta"], r["nombre"], _n(r["debe"]), _n(r["haber"]), _n(r["saldo_deudor"]),
                 _n(r["saldo_acreedor"])] for r in tb["filas"]]
        t = tb["totales"]
        rows.append(["", "TOTALES", _n(t["debe"]), _n(t["haber"]), _n(t["saldo_deudor"]), _n(t["saldo_acreedor"])])
        return (f"Balance de sumas y saldos {year}", ["Cuenta", "Nombre", "Sumas Debe", "Sumas Haber",
                                                      "Saldo deudor", "Saldo acreedor"], rows, [2, 3, 4, 5])
    if book == "balance":
        bs = reports.balance_sheet(user_id, year)
        rows = [["ACTIVO", "", ""]]
        rows += [[r["casilla"], "    " * r["nivel"] + r["partida"], _n(r["importe"])] for r in bs["activo"]]
        rows += [["", "", ""], ["PATRIMONIO NETO Y PASIVO", "", ""]]
        rows += [[r["casilla"], "    " * r["nivel"] + r["partida"], _n(r["importe"])] for r in bs["pasivo"]]
        return (f"Balance de situación (pymes) a 31/12/{year}", ["Casilla 200", "Partida", "Importe"], rows, [2])
    if book == "pyg":
        st = reports.income_statement(user_id, year)
        rows = [[r["casilla"], "    " * r["nivel"] + r["partida"], _n(r["importe"]), _n(r["anterior"])]
                for r in st["filas"]]
        return (f"Cuenta de pérdidas y ganancias (pymes) {year}", ["Casilla 200", "Partida", str(year),
                                                                    str(year - 1)], rows, [2, 3])
    raise ValueError("Libro no válido.")


def to_xlsx(title, headers, rows, numeric, company: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31].replace("/", "-")
    ws.append([company])
    ws.append([title])
    ws.append([])
    ws.append(headers)
    ws["A1"].font = Font(bold=True, size=12)
    ws["A2"].font = Font(bold=True)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
    for r in rows:
        ws.append(r)
    xlsx_text_cells(ws)
    for idx in numeric:
        col = get_column_letter(idx + 1)
        for cell in ws[col][4:]:
            cell.number_format = '#,##0.00;-#,##0.00;""'
            cell.alignment = Alignment(horizontal="right")
    for i, h in enumerate(headers, start=1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows if i - 1 < len(r)] + [8])
        ws.column_dimensions[get_column_letter(i)].width = min(width + 2, 60)
    ws.freeze_panes = "A5"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(title, headers, rows, numeric) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(headers)
    for r in rows:
        w.writerow([(f"{v:.2f}".replace(".", ",") if isinstance(v, (float, Decimal)) else csv_text(v)) for v in r])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_pdf(title, headers, rows, numeric, company: str) -> bytes:
    buf = io.BytesIO()
    wide = len(headers) > 5
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4) if wide else A4, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=title)
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=7.5, leading=9)
    data = [headers]
    for r in rows:
        data.append([(f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if isinstance(v, float)
                      else Paragraph(escape(str(v)), small)) for v in r])
    t = Table(data, repeatRows=1)
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (-1, -1), "Helvetica", 7.5),
             ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d0d7de"))]
    for idx in numeric:
        style.append(("ALIGN", (idx, 0), (idx, -1), "RIGHT"))
    t.setStyle(TableStyle(style))
    story = [Paragraph(escape(company or ""), st["Heading4"]), Paragraph(escape(title), st["Heading3"]),
             Paragraph(f"Generado el {date.today():%d/%m/%Y}", small), Spacer(1, 4 * mm), t]
    doc.build(story)
    return buf.getvalue()


def export(user_id: int, book: str, year: int, fmt: str, company: str, account: str = "") -> tuple[bytes, str, str]:
    if fmt not in FORMATS:
        raise ValueError("Formato no válido (xlsx, csv o pdf).")
    title, headers, rows, numeric = table(user_id, book, year, account)
    if fmt == "xlsx":
        data = to_xlsx(title, headers, rows, numeric, company)
    elif fmt == "csv":
        data = to_csv(title, headers, rows, numeric)
    else:
        data = to_pdf(title, headers, rows, numeric, company)
    name = f"{book}_{year}{('_' + account) if account else ''}.{fmt}"
    return data, name, FORMATS[fmt]
