"""Libros registro unificados de IVA e IRPF en el formato electrónico común de la AEAT.

Fuentes oficiales (Agencia Tributaria, Sede → IVA → Libros registro):

* «Formatos electrónicos de los Libros Registro del IVA y del IRPF», especificaciones 2025-2026 (V.18.02.2026).
* «Diseños de registro normalizados para los Libros Registro del IVA y del IRPF» (LSI.xlsx, 01-01-2026):
  columnas, longitudes, listas de claves y validaciones.
* Plantilla oficial PLANTILLA_LIBROS_UNIFICADOS.xlsx: cabecera de 3 filas (copiada literalmente en
  ``libros_cabeceras.json``, erratas incluidas) y datos desde la fila 4.

El mismo fichero sirve para:

* **Renta WEB** — apartado «Rendimientos de actividades económicas en estimación directa» → «Importar Libros
  Registro»: rellena los ingresos y gastos (casillas 0171-0227) y las retenciones (apartado M). La AEAT solo admite
  XLSX de hasta 4 MB con al menos las hojas INGRESOS/EXPEDIDAS_INGRESOS y GASTOS/RECIBIDAS_GASTOS.
* **Modelo 130** — «Importar Libros Registro»: libros desde el 1 de enero hasta el último día del trimestre.
* **Pre303** y atención de requerimientos de libros.

Nombre del fichero: Ejercicio + NIF + «T» (libros unificados de IVA e IRPF) + nombre del titular.
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..models import Invoice, TaxProfile, money
from .boe import spanish_nif, vat_with_prefix

HEADERS = json.loads((Path(__file__).with_name("libros_cabeceras.json")).read_text(encoding="utf-8"))
SHEET_INGRESOS, SHEET_GASTOS, SHEET_BIENES = "EXPEDIDAS_INGRESOS", "RECIBIDAS_GASTOS", "BIENES-INVERSIÓN"
MAX_BYTES = 4 * 1024 * 1024  # límite de importación de Renta WEB y del modelo 130

# --- Claves oficiales (LSI.xlsx, hoja CODIGO-LITERAL de la plantilla) -------------------------------------
CONCEPTOS_INGRESO = {
    "I01": "Ingresos de explotación",
    "I02": "Ingresos financieros por aplazamiento o fraccionamiento de operaciones de la actividad",
    "I03": "Ingresos por subvenciones corrientes",
    "I04": "Imputación de ingresos por subvenciones de capital",
    "I05": "IVA devengado (recargo de equivalencia / compensación agraria)",
    "I06": "Variación de existencias (incremento de existencias finales)",
    "I07": "Otros ingresos",
    "I08": "Autoconsumo de bienes y servicios",
    "I09": "Transmisión de elementos con libertad de amortización (exceso)",
}
CONCEPTOS_GASTO = {
    "G01": "Compra de existencias", "G02": "Variación de existencias (disminución)",
    "G03": "Otros consumos de explotación", "G04": "Sueldos y salarios",
    "G05": "Seguridad Social a cargo de la empresa", "G45": "Seguridad Social del titular de la actividad (RETA)",
    "G46": "Aportaciones a mutualidades alternativas del titular", "G07": "Indemnizaciones",
    "G08": "Dietas y asignaciones de viaje del personal empleado",
    "G09": "Aportaciones a sistemas de previsión social del personal", "G10": "Otros gastos de personal",
    "G11": "Gastos de manutención del contribuyente (art. 30.2.5ª.c LIRPF)", "G12": "Arrendamientos y cánones",
    "G13": "Reparaciones y conservación", "GY4": "Suministros (electricidad, agua, gas, telefonía e internet)",
    "G14": "Suministro eléctrico", "G15": "Suministro de agua", "G16": "Suministro de gas",
    "G17": "Telefonía e internet", "G18": "Otros suministros", "G19": "Servicios de profesionales independientes",
    "G40": "Gastos de formalización de contratos", "G41": "Gastos de defensa jurídica",
    "G42": "Otras cantidades devengadas por terceros por servicios personales", "G20": "Primas de seguros",
    "G22": "Otros servicios exteriores", "G44": "Gastos de comunidad", "G23": "Intereses de deudas",
    "G24": "Otros gastos financieros", "G25": "IVA soportado (recargo de equivalencia / compensación agraria)",
    "G26": "Otros tributos fiscalmente deducibles", "GY8": "Amortización del inmovilizado material",
    "G38": "Amortización del inmovilizado inmaterial", "G34": "Pérdidas por insolvencias de deudores",
    "G43": "Saldos de dudoso cobro", "G37": "Otros conceptos fiscalmente deducibles (excepto provisiones)",
    "G39": "Provisiones fiscalmente deducibles", "G47": "Regularización RETA (a ingresar)",
    "G48": "Regularización RETA (devolución)",
}
INGRESO_POR_CATEGORIA = {"ventas": "I01", "servicios": "I01", "subvenciones": "I03", "otros_ingresos": "I07"}
GASTO_POR_CATEGORIA = {
    "compras": "G01", "servicios_profesionales": "G19", "alquiler": "G12", "suministros": "GY4",
    "seguridad_social": "G45", "seguros": "G20", "material_oficina": "G03", "software": "G22",
    "formacion": "G22", "publicidad": "G22", "vehiculo": "G22", "dietas": "G11", "reparaciones": "G13",
    "bancarios": "G24", "otros": "G37",
}
# Gastos que no tienen factura (recibos sin obligación de facturar): tipo «SF», solo campos comunes e IRPF.
SIN_FACTURA = {"seguridad_social"}
EU = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "GR", "ES", "FI", "FR", "HR", "HU", "IE", "IT", "LT",
      "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"}


def default_concept(inv: Invoice) -> str | None:
    """Concepto de ingreso/gasto AEAT para una factura (el elegido o el de su categoría)."""
    if inv.aeat_concept:
        return inv.aeat_concept
    if inv.direction == "emitida":
        return INGRESO_POR_CATEGORIA.get(inv.category or "", "I01")
    return GASTO_POR_CATEGORIA.get(inv.category or "", "G37")


@dataclass
class Libros:
    filename: str
    content: bytes
    warnings: list[str] = field(default_factory=list)
    ingresos: int = 0
    gastos: int = 0


def _dt(d: date | None):
    return datetime.combine(d, datetime.min.time()) if d else None


def _quarter(d: date) -> str:
    return f"{(d.month - 1) // 3 + 1}T"


def _num(v) -> float:
    return float(money(Decimal(v or 0)))


def _id_cols(nif: str | None, country: str | None) -> tuple[str, str, str]:
    """(Tipo, Código país, Identificación). NIF español: tipo y país vacíos; UE: 02 (NIF-IVA); resto: 04."""
    country = (country or "ES").upper()
    if country == "ES":
        return "", "", spanish_nif(nif)
    if country in EU:
        return "02", "EL" if country == "GR" else country, vat_with_prefix(nif, country)[:20]
    return "04", country, re.sub(r"[^A-Z0-9]", "", (nif or "").upper())[:20]


def _activity(profile: TaxProfile) -> tuple[str, str, str]:
    key = (profile.clave_actividad or "A05").upper()
    code, kind = key[:1], key[1:3]
    if code in {"C", "D"}:
        kind = ""
    return code, kind, re.sub(r"\D", "", profile.epigrafe_iae or "")[:4]


def _titular(profile: TaxProfile) -> str:
    if profile.apellidos and profile.nombre_pila:
        return f"{profile.apellidos}, {profile.nombre_pila}"
    return profile.nombre_fiscal or ""


def _safe_filename(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "", text).strip()


def _sheet(wb: Workbook, name: str, first: bool = False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = name
    spec = HEADERS["sheets"][name]
    bold = Font(bold=True)
    fill = PatternFill("solid", fgColor="DDEBF7")
    for r, row in enumerate(spec["rows"], start=1):
        for c, value in enumerate(row, start=1):
            if value is not None:
                cell = ws.cell(row=r, column=c, value=value)
                cell.font = bold
                cell.fill = fill
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for rng in spec["merges"]:
        ws.merge_cells(rng)
    ws.freeze_panes = "A4"
    for c in range(1, spec["columns"] + 1):
        ws.column_dimensions[get_column_letter(c)].width = 14
    return ws


def _write(ws, row: int, values: list) -> None:
    for c, v in enumerate(values, start=1):
        if v is None or v == "":
            continue
        cell = ws.cell(row=row, column=c, value=v)
        if isinstance(v, datetime):
            cell.number_format = "dd/mm/yyyy"
        elif isinstance(v, float):
            cell.number_format = "0.00"
        elif isinstance(v, str):
            cell.number_format = "@"
            cell.data_type = "s"  # nunca fórmula, aunque el texto empiece por «=» (nombre de un proveedor, etc.)


def _invoices(user_id: int, direction: str, start: date, end: date) -> list[Invoice]:
    q = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == direction)
    if direction == "emitida":
        q = q.filter(Invoice.status.in_(["emitida", "pagada"]))
    else:
        q = q.filter(Invoice.status != "borrador")
    def when(i: Invoice) -> date:
        return (i.operation_date or i.issue_date) if direction == "emitida" else i.issue_date

    items = [i for i in q.all() if start <= when(i) <= end]
    return sorted(items, key=lambda i: (i.issue_date, i.id))


def _calificacion(inv: Invoice) -> tuple[str, str]:
    """(Calificación de la operación, Operación exenta) de una factura emitida."""
    from .calculators import default_intracom_key

    kind = inv.operation_kind
    service = (inv.intracom_key or default_intracom_key(inv)) in {"S", "I"}
    if kind == "nacional":
        return "S1", ""
    if kind == "isp":
        return "S2", ""
    if kind == "intracomunitaria":
        return ("N2", "") if service else ("", "E5")
    if kind == "exportacion":
        return ("N2", "") if service else ("", "E2")
    if kind == "exenta":
        return "", "E1"
    if kind == "no_sujeta":
        return ("N2" if (inv.contact_country or "ES") != "ES" else "N1"), ""
    return "S1", ""


def build_workbook(user_id: int, year: int, until: date | None = None, amortizacion: Decimal | None = None) -> Libros:
    """Libros unificados (IVA + IRPF) del ejercicio, opcionalmente hasta una fecha (modelo 130)."""
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    start, end = date(year, 1, 1), min(until or date(year, 12, 31), date(year, 12, 31))
    a_code, a_type, iae = _activity(profile)
    warnings: list[str] = []
    if not iae and a_code in {"A", "B"}:
        warnings.append("Falta el epígrafe del IAE en tu perfil fiscal: Renta WEB lo necesita para identificar la "
                        "actividad.")
    if a_code == "A" and a_type == "01":
        warnings.append("Tu clave de actividad es de arrendador (A01): la AEAT exige identificar el inmueble "
                        "(situación y referencia catastral) en cada asiento; complétalo en el libro antes de "
                        "importarlo.")
    regimen_re = (profile.regimen_iva or "") == "recargo_equivalencia"

    wb = Workbook()
    ws = _sheet(wb, SHEET_INGRESOS, first=True)
    row, n_ing = 4, 0
    for inv in _invoices(user_id, "emitida", start, end):
        op_date = inv.operation_date or inv.issue_date
        tipo, pais, ident = _id_cols(inv.contact_nif, inv.contact_country)
        name = (inv.contact_name or "")[:40]
        if inv.invoice_type in {"F2", "R5"} and not ident:
            name = "VENTAS A CONSUMIDOR FINAL"
        clave = "02" if inv.operation_kind == "exportacion" and _calificacion(inv)[1] == "E2" else (
            "18" if regimen_re else "01")
        calif, exenta = _calificacion(inv)
        concept = default_concept(inv)
        groups = inv.vat_breakdown() or [{"rate": 0, "base": 0, "vat": 0, "surcharge_rate": 0, "surcharge": 0}]
        for i, g in enumerate(groups):
            base = Decimal(g["base"])
            cuota = Decimal(g["vat"]) if calif == "S1" else Decimal(0)
            recargo = Decimal(g["surcharge"]) if calif == "S1" else Decimal(0)
            total = base + cuota + recargo if calif == "S1" else base
            first = i == 0
            _write(ws, row, [
                op_date.year, _quarter(op_date), a_code, a_type, iae,
                inv.invoice_type, concept, _num(base),
                _dt(inv.issue_date), _dt(inv.operation_date) if inv.operation_date and inv.operation_date != inv.issue_date else None,
                None, (inv.number or "")[:20], None,
                tipo, pais if tipo else None, ident,
                name, clave, calif, exenta,
                _num(total), _num(base),
                _num(g["rate"]) if calif == "S1" else 0.0,
                _num(cuota),
                _num(g["surcharge_rate"]) if recargo else None, _num(recargo) if recargo else None,
                None, None, None, None,
                _num(inv.irpf_rate) if first and Decimal(inv.irpf_total or 0) else None,
                _num(inv.irpf_total) if first and Decimal(inv.irpf_total or 0) else None,
                None, None, None, None,
            ])
            row += 1
        n_ing += 1

    ws = _sheet(wb, SHEET_GASTOS)
    row, n_gas, num_fact, num_sf = 4, 0, 0, 0
    for inv in _invoices(user_id, "recibida", start, end):
        tipo, pais, ident = _id_cols(inv.contact_nif, inv.contact_country)
        pct = Decimal(inv.deductible_pct or 0) / 100 if inv.deductible else Decimal(0)
        sin_factura = (inv.category or "") in SIN_FACTURA
        if sin_factura:
            num_sf += 1
            numero = str(num_sf)
        else:
            num_fact += 1
            numero = str(num_fact)
        concept = None if (inv.is_investment_good or inv.category == "inversion" or not inv.deductible) else default_concept(inv)
        importacion = inv.operation_kind == "exportacion" and not inv.is_service
        clave = "" if sin_factura else ("09" if inv.operation_kind == "intracomunitaria" else
                                         ("13" if importacion and not inv.is_dua else "01"))
        tipo_factura = "SF" if sin_factura else ("F5" if importacion and inv.is_dua else (inv.invoice_type or "F1"))
        if importacion and inv.is_dua:
            tipo, pais, ident = "", "", spanish_nif(profile.nif)  # validación 28: NIF del titular del libro
        nombre = (_titular(profile) if importacion and inv.is_dua else (inv.contact_name or ""))[:40]
        inmueble = ("", "")
        if not sin_factura and inv.category == "alquiler" and inv.contact and inv.contact.catastral_ref:
            clave = "12"
            cp = re.sub(r"\D", "", inv.contact.property_postal_code or "")[:2]
            situacion = "2" if cp in {"01", "20", "48"} else ("3" if cp == "31" else "1")
            inmueble = (situacion, re.sub(r"\s", "", inv.contact.catastral_ref)[:20])
        elif inv.category == "alquiler" and not sin_factura:
            warnings.append(f"Alquiler de {inv.contact_name}: añade la referencia catastral del local en la ficha "
                            "del arrendador para identificar el inmueble en el libro.")
        isp = inv.is_self_assessed
        groups = inv.vat_breakdown() or [{"rate": 0, "base": 0, "vat": 0, "surcharge_rate": 0, "surcharge": 0}]
        for i, g in enumerate(groups):
            base = Decimal(g["base"])
            cuota = Decimal(g["vat"])
            recargo = Decimal(g["surcharge"])
            deducible_iva = Decimal(0) if (recargo or sin_factura or clave == "13") else money(cuota * pct)
            total = base if (isp or sin_factura) else base + cuota + recargo
            first = i == 0
            gasto = money(base * pct) if concept else None
            _write(ws, row, [
                inv.issue_date.year, _quarter(inv.issue_date), a_code, a_type, iae,
                tipo_factura, concept,
                _num(gasto) if concept else None,
                _dt(inv.issue_date), _dt(inv.operation_date) if inv.operation_date and inv.operation_date != inv.issue_date else None,
                (inv.number or "")[:40], None,
                _dt(inv.issue_date), numero, None,
                tipo, pais if tipo else None, ident, nombre,
                clave or None,
                None if sin_factura else ("S" if inv.is_investment_good else "N"),
                None if sin_factura else ("S" if isp and inv.operation_kind != "intracomunitaria" else "N"),
                None if sin_factura else "N", None, None,
                _num(total), _num(base), 0.0 if sin_factura else _num(g["rate"]),
                0.0 if sin_factura else _num(cuota), _num(deducible_iva),
                _num(g["surcharge_rate"]) if recargo else None, _num(recargo) if recargo else None,
                None, None, None, None,
                _num(inv.irpf_rate) if first and Decimal(inv.irpf_total or 0) else None,
                _num(inv.irpf_total) if first and Decimal(inv.irpf_total or 0) else None,
                None, inmueble[0] or None, inmueble[1] or None, None,
            ])
            row += 1
        n_gas += 1
    if amortizacion and Decimal(amortizacion) > 0:
        # Validación 15 del diseño: dotación de amortización sin documento (GY8), sin NIF y con IVA a cero.
        num_sf += 1
        _write(ws, row, [
            year, "4T", a_code, a_type, iae, "SF", "GY8", _num(amortizacion), _dt(end), None,
            "AMORTIZACION", None, _dt(end), str(num_sf), None, None, None, None, "DOTACION AMORTIZACION",
            None, None, None, None, None, None, _num(amortizacion), _num(amortizacion), 0.0, 0.0, 0.0,
        ])
        row += 1

    _sheet(wb, SHEET_BIENES)

    buf = io.BytesIO()
    wb.save(buf)
    content = buf.getvalue()
    if len(content) > MAX_BYTES:
        warnings.append("El fichero supera 4 MB, el límite de importación de Renta WEB y del modelo 130.")
    if n_ing == 0 and n_gas == 0:
        warnings.append("No hay facturas en el periodo seleccionado.")
    filename = _safe_filename(f"{year}{spanish_nif(profile.nif)}T{_titular(profile)}") + ".xlsx"
    return Libros(filename=filename, content=content, warnings=list(dict.fromkeys(warnings)),
                  ingresos=n_ing, gastos=n_gas)
