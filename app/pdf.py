"""PDF generation (ReportLab — pure Python, works on PythonAnywhere).

* ``invoice_pdf``: factura con logo, colores corporativos, desglose de IVA,
  retención de IRPF y, si Verifactu está activo, el QR tributario con la
  leyenda «VERI*FACTU».
* ``filing_pdf``: borrador de un modelo AEAT con sus casillas.
"""
from __future__ import annotations

import io
from decimal import Decimal
from pathlib import Path

import qrcode
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)
from xml.sax.saxutils import escape

from .utils import fmt_date, fmt_eur, fmt_num, fmt_pct, period_label


def _color(hex_value: str | None, default: str) -> colors.Color:
    try:
        return colors.HexColor(hex_value or default)
    except Exception:  # noqa: BLE001
        return colors.HexColor(default)


def _styles(primary):
    ss = getSampleStyleSheet()
    return {
        "h1": ParagraphStyle("h1", parent=ss["Heading1"], fontSize=20, textColor=primary, spaceAfter=2),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, textColor=primary, spaceBefore=8, spaceAfter=4),
        "n": ParagraphStyle("n", parent=ss["Normal"], fontSize=9, leading=12),
        "s": ParagraphStyle("s", parent=ss["Normal"], fontSize=7.5, leading=10, textColor=colors.HexColor("#475569")),
        "r": ParagraphStyle("r", parent=ss["Normal"], fontSize=9, leading=12, alignment=TA_RIGHT),
        "b": ParagraphStyle("b", parent=ss["Normal"], fontSize=9, leading=12, fontName="Helvetica-Bold"),
        "h1r": ParagraphStyle("h1r", parent=ss["Heading1"], fontSize=20, textColor=primary, spaceAfter=2, alignment=TA_RIGHT),
        "br": ParagraphStyle("br", parent=ss["Normal"], fontSize=10, leading=13, fontName="Helvetica-Bold", alignment=TA_RIGHT),
    }


def _p(text, style):
    return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)


def _qr_image(data: str, size_mm: float = 32, border: int = 1) -> Image:
    """QR (ISO/IEC 18004) con nivel M de corrección de errores, como exige el art. 21 de la Orden HAC/1177/2024."""
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=border)
    q.add_data(data)
    q.make(fit=True)
    img = q.make_image()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Image(buf, width=size_mm * mm, height=size_mm * mm)


def _logo(path: Path | None, max_h=22 * mm, max_w=60 * mm):
    if not path or not path.exists():
        return None
    try:
        from PIL import Image as PILImage

        with PILImage.open(path) as im:
            w, h = im.size
        ratio = min(max_w / w, max_h / h)
        return Image(str(path), width=w * ratio, height=h * ratio)
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Invoice
# ---------------------------------------------------------------------------
TYPE_TITLES = {"F1": "FACTURA", "F2": "FACTURA SIMPLIFICADA", "F3": "FACTURA", "R1": "FACTURA RECTIFICATIVA",
               "R2": "FACTURA RECTIFICATIVA", "R3": "FACTURA RECTIFICATIVA", "R4": "FACTURA RECTIFICATIVA",
               "R5": "FACTURA SIMPLIFICADA RECTIFICATIVA"}


def invoice_pdf(inv, profile, settings, logo_path: Path | None = None) -> bytes:
    primary = _color(getattr(settings, "primary_color", None), "#2563eb")
    st = _styles(primary)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm,
                            title=f"{'Presupuesto' if getattr(inv, 'is_quote', False) else 'Factura'} "
                                  f"{inv.display_number}",
                            author=profile.nombre_fiscal or "")
    story = []

    # Header: logo + title/number
    quote = getattr(inv, "is_quote", False)
    if quote:
        right = [_p("PRESUPUESTO", st["h1r"]), _p(f"Nº {inv.display_number}", st["br"]),
                 _p(f"Fecha: {fmt_date(inv.issue_date)}", st["r"])]
        if inv.valid_until:
            right.append(_p(f"Válido hasta: {fmt_date(inv.valid_until)}", st["r"]))
    else:
        title = TYPE_TITLES.get(inv.invoice_type, "FACTURA")
        if inv.status == "borrador":
            title = "BORRADOR — " + title
        right = [_p(title, st["h1r"]),
                 _p(f"Nº {inv.display_number}", st["br"]),
                 _p(f"Fecha de expedición: {fmt_date(inv.issue_date)}", st["r"])]
        if inv.operation_date and inv.operation_date != inv.issue_date:
            right.append(_p(f"Fecha de operación: {fmt_date(inv.operation_date)}", st["r"]))
        if inv.due_date:
            right.append(_p(f"Vencimiento: {fmt_date(inv.due_date)}", st["r"]))
    logo = _logo(logo_path)
    header = Table([[logo or "", right]], colWidths=[85 * mm, 93 * mm])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    story += [header, Spacer(1, 6 * mm)]

    # Parties
    emisor = [_p("EMISOR", st["s"]), _p(profile.nombre_fiscal, st["b"])]
    if profile.nombre_comercial:
        emisor.append(_p(profile.nombre_comercial, st["n"]))
    emisor += [_p(f"NIF: {profile.nif}", st["n"]),
               _p(", ".join(filter(None, [profile.direccion])), st["n"]),
               _p(" ".join(filter(None, [profile.codigo_postal, profile.municipio])) +
                  (f" ({profile.provincia})" if profile.provincia else ""), st["n"])]
    if profile.email_facturacion or profile.telefono:
        emisor.append(_p(" · ".join(filter(None, [profile.email_facturacion, profile.telefono])), st["s"]))
    cliente = [_p("CLIENTE", st["s"]), _p(inv.contact_name or "—", st["b"])]
    if inv.contact_nif:
        cliente.append(_p(f"NIF: {inv.contact_nif}", st["n"]))
    if inv.contact_address:
        cliente.append(_p(inv.contact_address, st["n"]))
    parties = Table([[emisor, cliente]], colWidths=[89 * mm, 89 * mm])
    parties.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (0, 0), 0.5, colors.HexColor("#cbd5e1")),
        ("BOX", (1, 0), (1, 0), 0.5, colors.HexColor("#cbd5e1")),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story += [parties, Spacer(1, 6 * mm)]

    # Lines
    tax = getattr(inv, "tax_kind", None) or "IVA"
    label = inv.tax_label if hasattr(inv, "tax_label") else tax
    if getattr(inv, "operation_kind", "") == "oss" and not hasattr(inv, "tax_label"):
        from .fiscal.indirectos import country_name

        label = f"IVA de {country_name(inv.oss_country or inv.contact_country)}"
    data = [["Concepto", "Cant.", "Precio", "Dto.", "IVA" if inv.operation_kind == "oss" else tax, "Importe"]]
    for line in inv.lines:
        data.append([_p(line.description, st["n"]), fmt_num(line.quantity, 2), fmt_eur(line.unit_price),
                     fmt_pct(line.discount_pct) if line.discount_pct else "", fmt_pct(line.vat_rate),
                     fmt_eur(line.base)])
    t = Table(data, colWidths=[80 * mm, 16 * mm, 24 * mm, 14 * mm, 16 * mm, 28 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), primary), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
    ]))
    story += [t, Spacer(1, 4 * mm)]

    # Totals
    tot = [["Base imponible", f"Tipo {label}" if len(label) < 12 else "Tipo", f"Cuota {label}"]]
    for g in inv.vat_breakdown():
        tot.append([fmt_eur(g["base"]), fmt_pct(g["rate"]), fmt_eur(g["vat"])])
        if g["surcharge"]:
            tot.append(["", f"R.E. {fmt_pct(g['surcharge_rate'])}", fmt_eur(g["surcharge"])])
    vt = Table(tot, colWidths=[28 * mm, 20 * mm, 42 * mm])
    vt.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.5), ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.HexColor("#cbd5e1"))]))
    sums = [["Base imponible", fmt_eur(inv.base_total)], [label, fmt_eur(inv.vat_total)]]
    if Decimal(inv.surcharge_total):
        sums.append(["Recargo de equivalencia", fmt_eur(inv.surcharge_total)])
    if Decimal(inv.irpf_total):
        # El importe total de la factura (el del QR tributario) no descuenta la retención: se muestra aparte del
        # total a pagar para que el cliente pueda cotejarlo.
        sums.append(["Importe total factura", fmt_eur(Decimal(inv.total) + Decimal(inv.irpf_total))])
        sums.append([f"Retención IRPF ({fmt_pct(inv.irpf_rate)})", "-" + fmt_eur(inv.irpf_total)])
        sums.append(["TOTAL A PAGAR", fmt_eur(inv.total)])
    else:
        sums.append(["TOTAL", fmt_eur(inv.total)])
    st_t = Table(sums, colWidths=[45 * mm, 32 * mm])
    st_t.setStyle(TableStyle([
        ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, -1), (-1, -1), 11),
        ("TEXTCOLOR", (0, -1), (-1, -1), primary), ("LINEABOVE", (0, -1), (-1, -1), 1, primary),
        ("TOPPADDING", (0, -1), (-1, -1), 6),
    ]))
    totals = Table([[vt, st_t]], colWidths=[95 * mm, 83 * mm])
    totals.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
    story += [KeepTogether(totals), Spacer(1, 5 * mm)]

    # Mentions
    mentions = []
    original = getattr(inv, "rectified_invoice", None)
    if (getattr(inv, "invoice_type", "") or "").startswith("R") and original is not None \
            and (original.number or "") not in (inv.legal_mention or ""):
        # Art. 15.3 y 15.4 RD 1619/2012: la rectificativa identifica siempre la factura rectificada y la causa,
        # aunque se haya borrado la mención al editar el borrador.
        cause = (getattr(inv, "rectification_reason", "") or "").strip()
        mentions.append(f"Rectifica la factura n.º {original.number} de fecha {original.issue_date:%d/%m/%Y}."
                        + (f" Causa: {cause}." if cause else ""))
    if inv.legal_mention:
        mentions.append(inv.legal_mention)
    from .fiscal.calculators import default_intracom_key

    is_service = (inv.intracom_key or default_intracom_key(inv)) in {"S", "I"}
    if tax != "IVA" and inv.operation_kind in {"exportacion", "no_sujeta"}:
        if inv.operation_kind == "exportacion" and not is_service:
            mentions.append("Exportación de bienes exenta de IGIC (art. 11 Ley 20/1991)." if tax == "IGIC" else
                            "Exportación de bienes exenta de IPSI (art. 8 Ley 8/1991).")
        else:
            mentions.append(f"Operación no sujeta al {tax} (reglas de localización).")
    elif inv.operation_kind == "intracomunitaria":
        mentions.append("Prestación de servicios no sujeta al IVA español. Inversión del sujeto pasivo "
                        "(arts. 69 y 84.Uno.2º LIVA; art. 196 Directiva 2006/112/CE)." if is_service else
                        "Entrega intracomunitaria de bienes exenta de IVA (art. 25 LIVA).")
    elif inv.operation_kind == "isp":
        mentions.append("Inversión del sujeto pasivo (art. 84.Uno.2º LIVA).")
    elif inv.operation_kind == "exportacion":
        mentions.append("Prestación de servicios no sujeta al IVA español (art. 69 LIVA)." if is_service else
                        "Exportación de bienes exenta de IVA (art. 21 LIVA).")
    elif inv.operation_kind == "no_sujeta":
        mentions.append("Operación no sujeta al IVA (reglas de localización, arts. 68-70 LIVA).")
    if inv.payment_method:
        mentions.append(f"Forma de pago: {inv.payment_method}" +
                        (f" · IBAN {profile.iban}" if profile.iban and "transfer" in inv.payment_method.lower() else ""))
    if quote and inv.concept:
        mentions.insert(0, inv.concept)
    if quote and getattr(inv, "conditions", None):
        mentions.append("Condiciones: " + inv.conditions)
    if inv.notes:
        mentions.append(inv.notes)
    if quote:
        mentions.append("Este documento es un presupuesto y no sustituye a la factura. "
                        "Para aceptarlo, comunícalo dentro del plazo de validez.")
    for m in mentions:
        story.append(_p(m, st["n"]))
    if settings and settings.invoice_footer:
        story += [Spacer(1, 3 * mm), _p(settings.invoice_footer, st["s"])]

    # Verifactu QR
    alta = next((r for r in getattr(inv, "verifactu_records", []) if r.record_type == "alta"), None)
    if alta and alta.qr_url:
        # La leyenda solo es cierta si el registro se remite a la AEAT (art. 21 Orden HAC/1177/2024): en el entorno
        # de pruebas el QR apunta a la preproducción y la factura NO es verificable.
        # Presentación (documento «Detalle de las especificaciones técnicas del código QR» de la AEAT): al principio
        # de la factura y centrado; «QR tributario:» encima y la leyenda justo debajo, centrados y con letra no menor
        # que la del resto de la factura; QR de 30x30 a 40x40 mm con al menos 2 mm en blanco alrededor (aquí 6 mm).
        center = ParagraphStyle("qr", parent=st["n"], alignment=TA_CENTER)
        center_b = ParagraphStyle("qrb", parent=st["b"], alignment=TA_CENTER)
        if alta.environment == "produccion":
            legend = [[_p("VERI*FACTU", center_b)],
                      [_p("Factura verificable en la sede electrónica de la AEAT", center)]]
        else:
            legend = [[_p("ENTORNO DE PRUEBAS", center_b)],
                      [_p("QR de la preproducción de la AEAT. Documento sin validez como factura verificable.",
                          center)]]
        qr_block = Table([[_p("QR tributario:", center)], [_qr_image(alta.qr_url, 32, border=0)]] + legend,
                         colWidths=[62 * mm], hAlign="CENTER")
        qr_block.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 1), (0, 1), 6 * mm), ("BOTTOMPADDING", (0, 1), (0, 1), 6 * mm),
            ("TOPPADDING", (0, 0), (0, 0), 0), ("BOTTOMPADDING", (0, 0), (0, 0), 0),
            ("TOPPADDING", (0, 2), (0, -1), 0), ("BOTTOMPADDING", (0, 2), (0, -1), 1),
        ]))
        story = [qr_block, Spacer(1, 3 * mm)] + story  # el QR va antes que el resto del contenido de la factura

    # TicketBAI (País Vasco): QR de 30-40 mm con el identificador TBAI debajo
    tbai = next((r for r in getattr(inv, "ticketbai_records", []) if r.record_type == "alta" and r.qr_url), None)
    if tbai:
        qr_block = Table([[[_qr_image(tbai.qr_url, 32), _p(tbai.tbai_id, st["s"])],
                           [_p("TicketBAI", st["b"]),
                            _p("Factura registrada en el sistema TicketBAI de la Hacienda Foral", st["s"])]]],
                         colWidths=[60 * mm, 118 * mm])
        qr_block.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        story = [qr_block, Spacer(1, 2 * mm)] + story

    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Filing draft
# ---------------------------------------------------------------------------
def filing_pdf(result, model, profile, settings) -> bytes:
    primary = _color(getattr(settings, "primary_color", None), "#2563eb")
    st = _styles(primary)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f"Borrador modelo {model.code}")
    story = [_p(f"Borrador — {model.name}", st["h1"]),
             _p(f"Ejercicio {result.year} · {period_label(result.period)}", st["b"])]
    if profile:
        story.append(_p(f"{profile.nombre_fiscal or ''} · NIF {profile.nif or '—'}", st["n"]))
    story += [Spacer(1, 3 * mm),
              _p("Documento de ayuda generado por la app. No es válido para su presentación: copia las casillas "
                 "en el formulario oficial de la Sede electrónica de la AEAT.", st["s"]), Spacer(1, 4 * mm)]

    section = None
    rows = []

    def flush():
        if rows:
            t = Table(rows, colWidths=[16 * mm, 122 * mm, 40 * mm])
            t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.5), ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                                   ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                                   ("TEXTCOLOR", (0, 0), (0, -1), primary), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold")]))
            story.append(t)

    for b in result.boxes:
        if b.section != section:
            flush()
            rows = []
            section = b.section
            story.append(_p(section, st["h2"]))
        if b.kind == "money":
            val = fmt_eur(b.value)
        elif b.kind == "pct":
            val = fmt_pct(b.value)
        else:
            val = str(b.value)
        rows.append([f"[{b.code}]", _p(b.label, st["n"]), val])
    flush()

    for table in result.tables:
        story.append(_p(table["title"], st["h2"]))
        data = [table["columns"]]
        for r in table["rows"]:
            data.append([fmt_eur(r[k]) if isinstance(r[k], Decimal) else _p(r[k], st["n"]) for k in table["keys"]])
        if len(data) == 1:
            data.append(["Sin datos"] + [""] * (len(table["columns"]) - 1))
        t = Table(data, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), primary), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1"))]))
        story.append(t)

    story += [Spacer(1, 4 * mm), _p(f"Resultado: {fmt_eur(result.result)} ({result.result_type})", st["h2"])]
    for w in result.warnings:
        story.append(_p("• " + w, st["s"]))
    doc.build(story)
    return buf.getvalue()
