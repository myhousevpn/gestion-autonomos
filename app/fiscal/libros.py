"""Libros registro de IVA (y de ingresos/gastos del IRPF) en Excel.

Estructura del «Formato electrónico común de Libros Registro de IVA e IRPF» de la
AEAT (fichero XLSX, una hoja por libro):

* Nombre del fichero: Ejercicio + NIF + letra del tipo de libro + Nombre.
  Letra **C** = libros de IVA (hojas EXPEDIDAS y RECIBIDAS).
* Cabecera en las filas 1-4 (título, ejercicio, NIF, nombre), encabezados de
  columna en las filas 6-7 y una línea por factura y tipo de IVA a partir de la 8.

Columnas siguiendo el orden publicado (las de códigos opcionales —concepto,
clave de operación— se dejan vacías, igual que hacen las principales soluciones
de software del mercado). Antes de usarlo en Pre303 o ante un requerimiento,
puedes comprobarlo con el servicio de validación de libros de la Sede.

Contenido mínimo legal: art. 63 y 64 del Reglamento del IVA y Orden HAC/773/2019.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..models import Invoice, TaxProfile
from .boe import clean_text, spanish_nif, vat_with_prefix

THIN = Side(style="thin", color="999999")
HEAD = dict(font=Font(bold=True), fill=PatternFill("solid", fgColor="F2F2F2"),
            alignment=Alignment(horizontal="center", vertical="center", wrap_text=True),
            border=Border(left=THIN, right=THIN, top=THIN, bottom=THIN))

EXPEDIDAS = [
    ("Autoliquidación", ["Ejercicio", "Periodo"]),
    ("Actividad", ["Código", "Tipo", "Grupo o Epígrafe del IAE"]),
    (None, ["Tipo de factura"]), (None, ["Concepto de Ingreso"]), (None, ["Ingreso Computable"]),
    (None, ["Fecha Expedición"]), (None, ["Fecha Operación"]),
    ("Identificación de la Factura", ["Serie", "Número", "Número-Final"]),
    ("NIF Destinatario", ["Tipo", "Código País", "Identificación"]),
    (None, ["Nombre Destinatario"]), (None, ["Clave de Operación"]), (None, ["Calificación de la operación"]),
    (None, ["Operación Exenta"]), (None, ["Total Factura"]), (None, ["Base Imponible"]), (None, ["Tipo de IVA"]),
    (None, ["Cuota IVA Repercutida"]), (None, ["Tipo de Recargo eq."]), (None, ["Cuota Recargo eq."]),
    ("Cobro (Operación Criterio de Caja)", ["Fecha", "Importe", "Medio Utilizado", "Identificación Medio Utilizado"]),
    (None, ["Tipo de Retención del IRPF"]), (None, ["Importe Retenido del IRPF"]),
]
RECIBIDAS = [
    ("Autoliquidación", ["Ejercicio", "Periodo"]),
    ("Actividad", ["Código", "Tipo", "Grupo o Epígrafe del IAE"]),
    (None, ["Tipo de factura"]), (None, ["Concepto de Gasto"]), (None, ["Gasto Deducible"]),
    (None, ["Fecha Expedición"]), (None, ["Fecha Operación"]),
    ("Identificación Factura del Expedidor", ["(Serie-Número)", "Número-Final"]),
    (None, ["Fecha Recepción"]), (None, ["Número Recepción"]), (None, ["Número Recepción Final"]),
    ("NIF Expedidor", ["Tipo", "Código País", "Identificación"]),
    (None, ["Nombre Expedidor"]), (None, ["Clave de Operación"]), (None, ["Bien de Inversión"]),
    (None, ["Inversión del Sujeto Pasivo"]), (None, ["Deducible en Periodo Posterior"]),
    ("Periodo Deducción", ["Ejercicio", "Periodo"]),
    (None, ["Total Factura"]), (None, ["Base Imponible"]), (None, ["Tipo de IVA"]), (None, ["Cuota IVA Soportado"]),
    (None, ["Cuota Deducible"]), (None, ["Tipo de Recargo eq."]), (None, ["Cuota Recargo eq."]),
    ("Pago (Operación Criterio de Caja)", ["Fecha", "Importe", "Medio Utilizado", "Identificación Medio Utilizado"]),
    (None, ["Tipo de Retención del IRPF"]), (None, ["Importe Retenido del IRPF"]),
]
CALIFICACION = {"nacional": "S1", "isp": "S2", "intracomunitaria": "N2", "exportacion": "N2", "no_sujeta": "N1"}


def _f(v) -> float:
    return float(Decimal(v or 0))


def _period(d: date) -> str:
    return f"{(d.month - 1) // 3 + 1}T"


def _nif_cols(nif: str | None, country: str | None) -> tuple[str, str, str]:
    """(Tipo, Código país, Identificación) — vacío/'' para NIF español; 02 = NIF-IVA UE; 06 = otro."""
    country = (country or "ES").upper()
    if country == "ES":
        return "", "", spanish_nif(nif)
    from ..contacts.routes import EU_COUNTRIES

    if country in EU_COUNTRIES or country == "GR":
        return "02", country, vat_with_prefix(nif, country)
    return "06", country, re.sub(r"\s", "", nif or "")


def _activity(profile: TaxProfile) -> tuple[str, str, str]:
    key = (profile.clave_actividad or "A05")
    return key[:1], key[1:], re.sub(r"[^\d.]", "", profile.epigrafe_iae or "")


def _header(ws, title: str, profile: TaxProfile, year: int, spec) -> int:
    ws["B1"] = title
    ws["B1"].font = Font(bold=True, size=13)
    ws["A2"] = f"Ejercicio: {year}"
    ws["A3"] = f"NIF: {spanish_nif(profile.nif)}"
    ws["A4"] = f"NOMBRE/RAZÓN SOCIAL: {profile.nombre_fiscal or ''}"
    col = 1
    for group, subs in spec:
        if group:
            ws.merge_cells(start_row=6, start_column=col, end_row=6, end_column=col + len(subs) - 1)
            c = ws.cell(row=6, column=col, value=group)
            for k, v in HEAD.items():
                setattr(c, k, v)
            for i, s in enumerate(subs):
                c = ws.cell(row=7, column=col + i, value=s)
                for k, v in HEAD.items():
                    setattr(c, k, v)
        else:
            ws.merge_cells(start_row=6, start_column=col, end_row=7, end_column=col)
            c = ws.cell(row=6, column=col, value=subs[0])
            for k, v in HEAD.items():
                setattr(c, k, v)
        col += len(subs)
    for i in range(1, col):
        ws.column_dimensions[get_column_letter(i)].width = 15
    ws.freeze_panes = "A8"
    return 8


def _invoices(user_id: int, direction: str, year: int):
    q = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == direction, Invoice.year == year)
    if direction == "emitida":
        q = q.filter(Invoice.status.in_(["emitida", "pagada", "anulada"]))
    return q.order_by(Invoice.issue_date, Invoice.id).all()


def build_workbook(user_id: int, year: int) -> tuple[str, bytes]:
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    a_code, a_type, iae = _activity(profile)
    wb = Workbook()

    ws = wb.active
    ws.title = "EXPEDIDAS"
    row = _header(ws, "LIBRO REGISTRO FACTURAS EXPEDIDAS", profile, year, EXPEDIDAS)
    for inv in _invoices(user_id, "emitida", year):
        tipo, pais, ident = _nif_cols(inv.contact_nif, inv.contact_country)
        serie = inv.series.code if inv.series else ""
        numero = (inv.number or "")
        groups = inv.vat_breakdown() or [{"rate": 0, "base": 0, "vat": 0, "surcharge_rate": 0, "surcharge": 0}]
        cancelled = inv.status == "anulada"
        for i, g in enumerate(groups):
            values = [str(year), _period(inv.issue_date), a_code, a_type, iae,
                      inv.invoice_type, "", 0 if cancelled else _f(g["base"]),
                      datetime.combine(inv.issue_date, datetime.min.time()),
                      datetime.combine(inv.operation_date, datetime.min.time()) if inv.operation_date else None,
                      serie, numero[-20:], "", tipo, pais, ident,
                      (inv.contact_name or "")[:40] if not cancelled else "FACTURA ANULADA", "",
                      "" if inv.operation_kind == "exenta" else CALIFICACION.get(inv.operation_kind, "S1"),
                      "E1" if inv.operation_kind == "exenta" else "",
                      (0 if cancelled else _f(inv.total) + _f(inv.irpf_total)) if i == 0 else None,
                      0 if cancelled else _f(g["base"]), _f(g["rate"]), 0 if cancelled else _f(g["vat"]),
                      _f(g["surcharge_rate"]) or None, (_f(g["surcharge"]) or None) if not cancelled else None,
                      None, None, "", "",
                      _f(inv.irpf_rate) if i == 0 and inv.irpf_total else None,
                      (0 if cancelled else _f(inv.irpf_total)) if i == 0 and inv.irpf_total else None]
            for c, v in enumerate(values, start=1):
                cell = ws.cell(row=row, column=c, value=v)
                if isinstance(v, datetime):
                    cell.number_format = "dd/mm/yyyy"
                elif isinstance(v, float):
                    cell.number_format = "0.00"
            row += 1

    ws = wb.create_sheet("RECIBIDAS")
    row = _header(ws, "LIBRO REGISTRO FACTURAS RECIBIDAS", profile, year, RECIBIDAS)
    for n, inv in enumerate(_invoices(user_id, "recibida", year), start=1):
        tipo, pais, ident = _nif_cols(inv.contact_nif, inv.contact_country)
        groups = inv.vat_breakdown() or [{"rate": 0, "base": 0, "vat": 0, "surcharge_rate": 0, "surcharge": 0}]
        pct = Decimal(inv.deductible_pct) / 100 if inv.deductible else Decimal(0)
        for i, g in enumerate(groups):
            values = [str(year), _period(inv.issue_date), a_code, a_type, iae,
                      "F1", "", _f(Decimal(g["base"]) * pct) if not inv.is_investment_good else 0,
                      datetime.combine(inv.issue_date, datetime.min.time()),
                      datetime.combine(inv.operation_date, datetime.min.time()) if inv.operation_date else None,
                      (inv.number or "")[:40], "", datetime.combine(inv.issue_date, datetime.min.time()), str(n), "",
                      tipo, pais, ident, (inv.contact_name or "")[:40], "",
                      "S" if inv.is_investment_good else "N", "S" if inv.is_self_assessed else "N", "N",
                      str(year), _period(inv.issue_date),
                      (_f(inv.base_total) + _f(inv.vat_total) + _f(inv.surcharge_total)) if i == 0 else None,
                      _f(g["base"]), _f(g["rate"]), _f(g["vat"]), _f(Decimal(g["vat"]) * pct),
                      _f(g["surcharge_rate"]) or None, _f(g["surcharge"]) or None, None, None, "", "",
                      _f(inv.irpf_rate) if i == 0 and inv.irpf_total else None,
                      _f(inv.irpf_total) if i == 0 and inv.irpf_total else None]
            for c, v in enumerate(values, start=1):
                cell = ws.cell(row=row, column=c, value=v)
                if isinstance(v, datetime):
                    cell.number_format = "dd/mm/yyyy"
                elif isinstance(v, float):
                    cell.number_format = "0.00"
            row += 1

    buf = io.BytesIO()
    wb.save(buf)
    name = clean_text(profile.nombre_fiscal or "")[:40].strip()
    return f"{year}{spanish_nif(profile.nif)}C{name}.xlsx", buf.getvalue()
