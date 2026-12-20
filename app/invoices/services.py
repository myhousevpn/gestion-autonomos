"""Invoice business logic: form parsing, numbering, issuing, cancelling, rectifying.

Legal rules enforced here (RD 1619/2012, Reglamento de facturación):
* Numeración correlativa por serie (y por año si la serie se reinicia).
* Una factura emitida no se modifica ni se borra: se anula o se rectifica.
* Los datos del cliente se copian en la factura al emitirla (snapshot).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import func

from ..extensions import db
from ..models import (EXPENSE_CATEGORIES, INCOME_CATEGORIES, OPERATION_KINDS, TAX_KINDS, VERIFACTU_INVOICE_TYPES,
                      Contact, Invoice, InvoiceLine, InvoiceSeries, TaxProfile, utcnow)
from ..utils import parse_date, parse_decimal
from ..ticketbai import service as ticketbai
from ..verifactu import service as verifactu

VALID_VAT_RATES = {Decimal(x) for x in ("0", "2", "4", "5", "7.5", "10", "21")}


class InvoiceError(ValueError):
    pass



def _set_account(inv, form, user_id: int) -> None:
    """Cuenta contable opcional (PGC de pymes): vacía = la que corresponde a la categoría."""
    from ..accounting import engine as acc_engine
    from ..accounting import pgc

    code = pgc.normalize(form.get("accounting_account"))
    if not code:
        inv.accounting_account = None
        return
    try:
        acc_engine.validate_account(user_id, code)
    except acc_engine.AccountingError as exc:
        raise InvoiceError(f"Cuenta contable: {exc}") from exc
    if inv.direction == "emitida" and not code.startswith(("7", "4", "5")):
        raise InvoiceError("La cuenta contable de un ingreso suele ser del grupo 7 (p. ej. 705 servicios, 700 ventas).")
    if inv.direction == "recibida" and not code.startswith(("6", "2", "4", "5")):
        raise InvoiceError("La cuenta contable de un gasto es del grupo 6 (p. ej. 629) o del 2 si es inmovilizado.")
    inv.accounting_account = code

def contact_snapshot(inv: Invoice, contact: Contact | None) -> None:
    if not contact:
        return
    inv.contact_id = contact.id
    inv.contact_name = contact.name
    inv.contact_nif = (contact.nif or "").upper()
    inv.contact_country = contact.country or "ES"
    inv.contact_address = ", ".join(filter(None, [contact.address, contact.postal_code, contact.city,
                                                  contact.province, None if contact.country == "ES" else contact.country]))


def parse_lines(form, tax: str = "IVA", default_rate: Decimal = Decimal("21"), oss: bool = False) -> list[InvoiceLine]:
    """Lines arrive as parallel arrays: line_desc[], line_qty[], line_price[]…"""
    from ..fiscal import indirectos

    descs = form.getlist("line_desc")
    qtys = form.getlist("line_qty")
    prices = form.getlist("line_price")
    discounts = form.getlist("line_discount")
    vats = form.getlist("line_vat")
    surcharges = form.getlist("line_surcharge")
    lines = []
    for i, desc in enumerate(descs):
        desc = (desc or "").strip()
        price = parse_decimal(prices[i] if i < len(prices) else "0")
        if not desc and not price:
            continue
        raw = vats[i] if i < len(vats) and str(vats[i]).strip() != "" else None
        vat = parse_decimal(raw, default_rate) if raw is not None else default_rate
        if oss:
            if vat < 0 or vat > Decimal("27"):
                raise InvoiceError(f"Tipo de IVA del país del cliente no válido en la línea {i + 1}: {vat} %")
        elif vat not in (VALID_VAT_RATES if tax == "IVA" else indirectos.valid_rates(tax)):
            raise InvoiceError(f"Tipo de {tax} no válido en la línea {i + 1}: {vat} %"
                               + (" (tipos del IGIC: 0, 1, 3, 5, 7, 9,5, 15 y 20 %)" if tax == "IGIC" else
                                  " (el IPSI va del 0,5 % al 10 % según la ordenanza de tu ciudad)" if tax == "IPSI"
                                  else ""))
        lines.append(InvoiceLine(
            position=i, description=desc or "Concepto",
            quantity=parse_decimal(qtys[i] if i < len(qtys) else "1", Decimal("1")),
            unit_price=price,
            discount_pct=parse_decimal(discounts[i] if i < len(discounts) else "0"),
            vat_rate=vat,
            surcharge_rate=Decimal("0") if tax != "IVA" or oss else
            parse_decimal(surcharges[i] if i < len(surcharges) else "0"),
        ))
    if not lines:
        raise InvoiceError("Añade al menos una línea con concepto e importe.")
    return lines


def fill_from_form(inv: Invoice, form, user_id: int) -> Invoice:
    if inv.is_locked:
        raise InvoiceError("La factura ya está emitida y no puede modificarse. Emite una rectificativa.")
    contact_id = form.get("contact_id", type=int)
    contact = Contact.query.filter_by(id=contact_id, user_id=user_id).first() if contact_id else None
    if inv.direction == "emitida":
        series_id = form.get("series_id", type=int)
        series = InvoiceSeries.query.filter_by(id=series_id, user_id=user_id).first() if series_id else None
        if not series:
            raise InvoiceError("Selecciona una serie de facturación.")
        inv.series_id = series.id
        inv.invoice_type = form.get("invoice_type", "F1")
        if inv.invoice_type not in VERIFACTU_INVOICE_TYPES:
            inv.invoice_type = "F1"
        if series.is_rectificative and not inv.invoice_type.startswith("R"):
            inv.invoice_type = "R1"
        if inv.invoice_type in {"F1", "R1", "R2", "R3", "R4", "F3"} and not contact:
            raise InvoiceError("Una factura completa necesita un cliente con NIF.")
        cat = form.get("category") or "servicios"
        inv.category = cat if cat in INCOME_CATEGORIES else "servicios"
        from ..fiscal.libros import CONCEPTOS_INGRESO

        concept = (form.get("aeat_concept") or "").upper()
        inv.aeat_concept = concept if concept in CONCEPTOS_INGRESO else None
        _set_account(inv, form, user_id)
    else:
        inv.number = (form.get("number") or "").strip()[:60] or None
        if not inv.number:
            raise InvoiceError("Indica el número de la factura del proveedor.")
        if not contact:
            raise InvoiceError("Selecciona el proveedor.")
        cat = form.get("category") or "otros"
        inv.category = cat if cat in EXPENSE_CATEGORIES else "otros"
        from ..fiscal.libros import CONCEPTOS_GASTO

        concept = (form.get("aeat_concept") or "").upper()
        inv.aeat_concept = concept if concept in CONCEPTOS_GASTO else None
        _set_account(inv, form, user_id)
        inv.deductible = form.get("deductible") == "on"
        inv.deductible_pct = min(max(parse_decimal(form.get("deductible_pct"), Decimal("100")), Decimal(0)), Decimal(100))
        inv.is_investment_good = form.get("is_investment_good") == "on"
        inv.status = "pagada" if form.get("paid") == "on" else "registrada"
        dup = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == "recibida",
                                   Invoice.number == inv.number, Invoice.contact_id == contact.id,
                                   Invoice.id != (inv.id or 0)).first()
        if dup:
            raise InvoiceError(f"Ya registraste la factura {inv.number} de este proveedor "
                               f"({dup.issue_date:%d/%m/%Y}). No se puede registrar dos veces.")

    contact_snapshot(inv, contact)
    inv.issue_date = parse_date(form.get("issue_date"), date.today())
    inv.year = inv.issue_date.year
    inv.operation_date = parse_date(form.get("operation_date"))
    inv.due_date = parse_date(form.get("due_date"))
    kind = form.get("operation_kind", "nacional")
    inv.operation_kind = kind if kind in OPERATION_KINDS else "nacional"
    from ..fiscal import indirectos

    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    tax = (form.get("tax_kind") or inv.tax_kind or "").upper()
    if not inv.id and not form.get("tax_kind"):
        tax = indirectos.tax_for_profile(profile)
    inv.tax_kind = tax if tax in TAX_KINDS else indirectos.tax_for_profile(profile)
    if inv.tax_kind != "IVA" and inv.operation_kind in {"intracomunitaria", "oss"}:
        raise InvoiceError(f"Con {inv.tax_kind} no hay operaciones intracomunitarias ni ventanilla única: las ventas "
                           "a otros países son exportaciones (elige «Exportación»).")
    inv.oss_country = None
    if inv.operation_kind == "oss":
        inv.oss_country = indirectos.eu_code((form.get("oss_country") or inv.contact_country or "").upper()[:2])
    ik = (form.get("intracom_key") or "").strip().upper()[:1]
    inv.intracom_key = ik if ik in {"E", "A", "S", "I", "T", "M", "H", "R", "D", "C"} else None
    inv.irpf_rate = parse_decimal(form.get("irpf_rate"), Decimal("0"))
    if inv.irpf_rate < 0 or inv.irpf_rate > 50:
        raise InvoiceError("El porcentaje de retención IRPF no es válido.")
    inv.concept = (form.get("concept") or "").strip()[:255]
    inv.notes = (form.get("notes") or "").strip()
    inv.legal_mention = (form.get("legal_mention") or "").strip()[:255]
    inv.payment_method = (form.get("payment_method") or "").strip()[:60]

    oss = inv.operation_kind == "oss"
    default = indirectos.EU_STANDARD_RATES.get(inv.oss_country or "", Decimal("21")) if oss else \
        indirectos.default_rate(inv.tax_kind, profile)
    inv.lines.clear()
    for line in parse_lines(form, inv.tax_kind, default, oss):
        inv.lines.append(line)
    apply_tax_rules(inv, profile, form.get("oss_reduced_ok") in ("on", "1", "true", "True"))
    inv.recompute_totals()
    return inv


def apply_tax_rules(doc, profile, reduced_ok: bool = False) -> None:
    """Reglas del impuesto que valen igual para facturas emitidas, recibidas y presupuestos.

    Ventanilla única: sin retención y con el tipo general del país salvo tipo reducido comprobado. REPEP del IGIC:
    operación exenta sin cuota. Exentas, exportaciones e intracomunitarias emitidas: sin cuota. Menciones legales.
    """
    from ..fiscal import indirectos

    emitida = getattr(doc, "direction", "emitida") == "emitida"
    if doc.operation_kind == "oss":
        doc.irpf_rate = Decimal("0")  # un particular de otro país no practica retención
        std = indirectos.EU_STANDARD_RATES.get(doc.oss_country or "")
        odd = [ln for ln in doc.lines if std is not None and Decimal(ln.vat_rate) != std]
        if odd and not reduced_ok:
            raise InvoiceError(
                f"El tipo general del IVA de {indirectos.country_name(doc.oss_country)} es el {std.normalize():f} %. "
                f"Si tu producto lleva allí un tipo reducido ({Decimal(odd[0].vat_rate).normalize():f} %), compruébalo "
                f"en la base de datos TEDB de la Comisión Europea ({indirectos.TEDB_URL}) y marca «He comprobado el "
                "tipo reducido».")
    if emitida and doc.tax_kind == "IGIC" and indirectos.is_repep(profile) and doc.operation_kind == "nacional":
        doc.operation_kind = "exenta"  # REPEP: operaciones exentas, sin repercutir IGIC (art. 90 DL 1/2025)
    # Sin cuota repercutida: exentas, no sujetas y, con inversión del sujeto pasivo, el IVA lo liquida el
    # destinatario (art. 84.Uno.2.º LIVA): la factura se expide sin IVA y con la mención del art. 6.1.m.
    if emitida and doc.operation_kind in {"intracomunitaria", "exportacion", "exenta", "no_sujeta", "isp"}:
        for line in doc.lines:
            line.vat_rate = Decimal("0")
            line.surcharge_rate = Decimal("0")
    for mention in indirectos.invoice_mentions(doc, profile):
        if mention not in (doc.legal_mention or ""):
            doc.legal_mention = (((doc.legal_mention + " · ") if doc.legal_mention else "") + mention)[:255]


def next_number(series: InvoiceSeries, year: int) -> tuple[int, str]:
    q = db.session.query(func.max(Invoice.seq)).filter(Invoice.series_id == series.id)
    if series.reset_yearly:
        q = q.filter(Invoice.year == year)
    seq = (q.scalar() or 0) + 1
    number = series.number_format.format(serie=series.code, year=year, yy=str(year)[2:], num=seq)
    return seq, number


def check_chronology(inv: Invoice) -> None:
    """Within a series, dates must follow the numbering order."""
    q = Invoice.query.filter(Invoice.series_id == inv.series_id, Invoice.status != "borrador",
                             Invoice.issue_date > inv.issue_date)
    series = inv.series
    if series and series.reset_yearly:
        q = q.filter(Invoice.year == inv.year)
    later = q.first()
    if later:
        raise InvoiceError(f"Ya existe la factura {later.number} con fecha posterior ({later.issue_date:%d/%m/%Y}) "
                           "en esta serie. La numeración debe ser correlativa en el tiempo.")


SIMPLIFIED_LIMIT = Decimal("3000")          # art. 4.2 RD 1619/2012: actividades de venta al público
SIMPLIFIED_LIMIT_GENERAL = Decimal("400")   # art. 4.1.a: límite general
EU_CODES = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "GR", "FI", "FR", "HR", "HU", "IE", "IT", "LT",
            "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"}


# Tipos de IVA admitidos en operaciones sujetas y no exentas (S1) según la fecha de la operación
# (validación 39 del diseño normalizado de libros registro de la AEAT, LSI.xlsx 2026).
RATES_FROM_2025 = {Decimal("4"), Decimal("10"), Decimal("21")}
HISTORIC_RATES = {Decimal(x) for x in ("0", "2", "4", "5", "7.5", "10", "21")}


def vat_rate_errors(inv: Invoice) -> list[str]:
    """Comprueba que el tipo de IVA de cada línea estaba vigente en la fecha de la operación."""
    if inv.direction != "emitida" or inv.operation_kind != "nacional" or (inv.tax_kind or "IVA") != "IVA":
        return []
    when = inv.operation_date or inv.issue_date
    if when is None or when < date(2025, 1, 1):
        return []
    original = inv.rectified_invoice if inv.invoice_type.startswith("R") else None
    orig_date = (original.operation_date or original.issue_date) if original is not None else None
    errors = []
    for line in inv.lines:
        rate = Decimal(line.vat_rate or 0).normalize()
        if rate in RATES_FROM_2025:
            continue
        if inv.invoice_type.startswith("R") and (orig_date is None or orig_date < date(2025, 1, 1)) \
                and rate in HISTORIC_RATES:
            continue  # rectificación de operaciones de 2024 o anteriores al tipo de entonces
        if rate == 0 and (inv.contact_nif or "")[:1].upper() in {"R", "G", "Q", "N", "W"}:
            continue
        errors.append(f"El tipo de IVA del {rate} % no está vigente para operaciones desde el 1-1-2025 "
                      "(tipos generales: 21 %, 10 % y 4 %). Si la operación está exenta o no sujeta, elige ese tipo "
                      "de operación e indica la mención legal.")
        break
    return errors


def legal_checks(inv: Invoice) -> list[str]:
    """Requisitos de contenido de la factura (art. 6 y 7 RD 1619/2012, Reglamento de facturación)."""
    errors = []
    complete = inv.invoice_type in {"F1", "F3", "R1", "R2", "R3", "R4"}
    if complete:
        if not inv.contact_name:
            errors.append("Una factura completa debe identificar al destinatario (nombre o razón social).")
        # Un particular de otro Estado miembro (ventanilla única) no tiene NIF español: art. 6.1.d solo lo exige
        # en los casos que enumera (destinatario empresario, entregas intracomunitarias exentas…).
        if not inv.contact_nif and inv.operation_kind != "oss":
            errors.append("Una factura completa debe incluir el NIF del destinatario (art. 6.1.d RD 1619/2012).")
        if not inv.contact_address:
            errors.append("Una factura completa debe incluir el domicilio del destinatario (art. 6.1.e). "
                          "Complétalo en la ficha del cliente.")
    if inv.invoice_type in {"F2", "R5"}:
        gross = abs(Decimal(inv.total) + Decimal(inv.irpf_total))
        profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
        # El límite general es de 400 € (art. 4.1.a RD 1619/2012). El de 3.000 € solo vale para las actividades
        # del art. 4.2 (ventas al por menor, hostelería, transporte de personas, peluquerías, aparcamientos…):
        # son actividades empresariales, nunca profesionales.
        art_4_2 = profile is not None and profile.tipo_actividad in {"empresarial", "comercio_minorista"}
        if gross > SIMPLIFIED_LIMIT:
            errors.append("Una factura simplificada no puede superar 3.000 € IVA incluido (art. 4.2 RD 1619/2012). "
                          "Emite una factura completa.")
        elif gross > SIMPLIFIED_LIMIT_GENERAL and not art_4_2:
            errors.append("Una factura simplificada no puede superar 400 € IVA incluido (art. 4.1.a RD 1619/2012). "
                          "El límite de 3.000 € es solo para las actividades del art. 4.2 (ventas al por menor, "
                          "hostelería, transporte de personas…): si es tu caso, indícalo en Mi perfil → tipo de "
                          "actividad. En otro caso, emite una factura completa.")
    if inv.invoice_type.startswith("R") and inv.series and not inv.series.is_rectificative:
        errors.append("Las facturas rectificativas deben numerarse en una serie específica (art. 15.5 RD 1619/2012). "
                      "Elige la serie de rectificativas.")
    if not inv.invoice_type.startswith("R") and inv.series and inv.series.is_rectificative:
        errors.append("La serie de rectificativas solo puede usarse para facturas rectificativas.")
    if inv.invoice_type.startswith("R"):
        # Art. 15.3 y 15.4 RD 1619/2012: datos identificativos de la factura rectificada (o, si son varias o es un
        # descuento por volumen, las facturas o el periodo, que se indican en «Mención legal») y la causa.
        linked = bool(inv.rectified_invoice_id and (inv.rectification_reason or "").strip())
        if not linked and not (inv.legal_mention or "").strip():
            errors.append("Una factura rectificativa debe identificar la factura que rectifica y la causa (art. 15 "
                          "RD 1619/2012): créala con «Rectificar» desde la factura original o indícalo en «Mención "
                          "legal» (p. ej. «Rectifica la factura A2026-0007 de 12/03/2026 por error en el precio»).")
    if inv.operation_kind == "intracomunitaria":
        if (inv.contact_country or "ES") not in EU_CODES:
            errors.append("Una operación intracomunitaria exige un cliente de otro Estado miembro de la UE.")
        if not inv.contact_nif:
            errors.append("Una operación intracomunitaria exige el NIF-IVA del cliente (compruébalo en VIES).")
    errors += vat_rate_errors(inv)
    if inv.invoice_type in {"F2", "R5"} and inv.operation_kind == "oss":
        errors.append("Las ventas a distancia a particulares de otros países de la UE exigen factura completa "
                      "(art. 4.3 RD 1619/2012).")
    from ..fiscal import indirectos

    errors += indirectos.oss_problems(inv, TaxProfile.query.filter_by(user_id=inv.user_id).first())
    if inv.operation_kind == "exenta" and not inv.legal_mention:
        errors.append("En una operación exenta debes indicar en «Mención legal» el precepto que la ampara "
                      "(p. ej. «Exenta según art. 20.Uno.9º LIVA») (art. 6.1.j).")
    errors += verifactu.recargo_errores(inv)
    if inv.direction == "emitida" and verifactu.is_enabled(inv.user_id):
        # Lo que la AEAT rechazaría en el registro de facturación: mejor saberlo antes de expedir la factura.
        errors += [e for e in verifactu.problemas(inv) if e not in errors]
    return errors


def issue(inv: Invoice) -> Invoice:
    """Assign the definitive number, lock the invoice and create the Verifactu record."""
    if inv.direction != "emitida" or inv.status != "borrador":
        raise InvoiceError("Solo se pueden emitir borradores de facturas emitidas.")
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    if not profile or not profile.complete:
        raise InvoiceError("Completa tus datos fiscales (NIF, nombre, dirección) en Ajustes antes de emitir.")
    if not inv.lines:
        raise InvoiceError("La factura no tiene líneas.")
    problems = legal_checks(inv)
    if problems:
        raise InvoiceError(" ".join(problems))
    check_chronology(inv)
    seq, number = next_number(inv.series, inv.issue_date.year)
    # El número identifica la factura (art. 6.1.a RD 1619/2012): nunca dos emitidas con el mismo, tampoco entre series.
    if Invoice.query.filter(Invoice.user_id == inv.user_id, Invoice.direction == "emitida",
                            Invoice.number == number, Invoice.id != inv.id, Invoice.status != "borrador").first():
        raise InvoiceError(f"Ya existe una factura emitida con el número {number}. Revisa el formato de numeración "
                           "de la serie en Ajustes → Series (dos series no pueden generar el mismo número).")
    if verifactu.is_enabled(inv.user_id) and not verifactu.numero_serie_valido(number):
        raise InvoiceError(f"El número «{number}» no vale para Verifactu: solo admite letras sin tilde, cifras y "
                           "signos básicos, sin comillas ni « < > = » y sin espacios al principio o al final. Cambia "
                           "el formato de numeración de la serie en Ajustes → Series.")
    inv.seq, inv.number, inv.year = seq, number, inv.issue_date.year
    inv.status = "emitida"
    inv.issued_at = utcnow()
    db.session.flush()
    verifactu.register_alta(inv)
    ticketbai.register_alta(inv)
    try:
        issued_pdf(inv)  # archiva el PDF tal como se expide: es el que se servirá siempre
    except Exception:  # noqa: BLE001 - un fallo de disco no debe impedir emitir; se archiva al abrir el PDF
        from flask import current_app

        current_app.logger.exception("No se pudo archivar el PDF de la factura %s", inv.number)
    return inv


def issued_pdf(inv: Invoice) -> bytes:
    """PDF de una factura emitida por el usuario.

    Una factura expedida no cambia (art. 6 RD 1619/2012; se corrige con una rectificativa): su PDF se archiva al
    emitirla y desde entonces se sirve siempre esa copia, aunque después cambien el perfil fiscal, el logotipo
    o los colores. Los borradores se generan cada vez con los datos vigentes.
    """
    from ..documents.storage import document_path, save_bytes
    from ..models import UserSettings
    from ..pdf import invoice_pdf
    from ..settings.routes import logo_file

    if inv.is_locked:
        for doc in inv.documents:
            if doc.generated:
                path = document_path(doc)
                if path.exists():
                    return path.read_bytes()
    profile = TaxProfile.query.filter_by(user_id=inv.user_id).first()
    settings = UserSettings.query.filter_by(user_id=inv.user_id).first()
    if inv.is_locked:
        # recién emitida: que el PDF vea ya el registro Verifactu/TicketBAI (su QR) creado en esta transacción
        db.session.flush()
        db.session.expire(inv, ["verifactu_records", "ticketbai_records"])
    data = invoice_pdf(inv, profile, settings, logo_file(inv.user_id))
    if inv.is_locked:
        name = f"Factura-{(inv.number or str(inv.id)).replace('/', '-')}.pdf"
        save_bytes(inv.user_id, data, name, invoice_id=inv.id, generated=True)
    return data


def cancel(inv: Invoice) -> Invoice:
    """Anulación: solo para facturas emitidas por error (p. ej. duplicadas).

    Si la operación existió, lo correcto es una rectificativa, no anular.
    """
    if inv.direction != "emitida" or inv.status not in {"emitida", "pagada"}:
        raise InvoiceError("Solo se pueden anular facturas emitidas.")
    inv.status = "anulada"
    verifactu.register_anulacion(inv)
    ticketbai.register_anulacion(inv)
    return inv


def create_rectificative(original: Invoice, reason: str) -> Invoice:
    series = InvoiceSeries.query.filter_by(user_id=original.user_id, is_rectificative=True, active=True).first()
    if not series:
        series = InvoiceSeries(user_id=original.user_id, code="R", description="Facturas rectificativas",
                               is_rectificative=True)
        db.session.add(series)
        db.session.flush()
    inv = Invoice(user_id=original.user_id, direction="emitida", status="borrador", series_id=series.id,
                  invoice_type="R5" if original.invoice_type == "F2" else "R1", rectified_invoice_id=original.id,
                  rectification_reason=reason, issue_date=date.today(), year=date.today().year,
                  contact_id=original.contact_id, contact_name=original.contact_name,
                  contact_nif=original.contact_nif, contact_address=original.contact_address,
                  contact_country=original.contact_country, category=original.category,
                  operation_kind=original.operation_kind, tax_kind=original.tax_kind,
                  oss_country=original.oss_country, intracom_key=original.intracom_key,
                  irpf_rate=original.irpf_rate, concept=f"Rectificación de la factura {original.number}",
                  legal_mention=f"Rectifica la factura {original.number} de {original.issue_date:%d/%m/%Y}. Motivo: {reason}"[:255])
    for line in original.lines:
        inv.lines.append(InvoiceLine(position=line.position, description=line.description,
                                     quantity=-Decimal(line.quantity), unit_price=line.unit_price,
                                     discount_pct=line.discount_pct, vat_rate=line.vat_rate,
                                     surcharge_rate=line.surcharge_rate))
    inv.recompute_totals()
    db.session.add(inv)
    return inv


def default_irpf_rate(profile: TaxProfile | None) -> Decimal:
    if not profile:
        return Decimal("15")
    if profile.situacion == "empresa":
        # Las sociedades no soportan retención en sus facturas (salvo casos como el alquiler de inmuebles urbanos)
        return Decimal(profile.irpf_default_rate or 0)
    rate = Decimal("7") if profile.nuevo_autonomo else Decimal(profile.irpf_default_rate or 15)
    if profile.comunidad_autonoma in {"CE", "ML"} and rate in {Decimal("15"), Decimal("7")}:
        # Rendimientos con derecho a la deducción por rentas obtenidas en Ceuta o Melilla (art. 68.4 LIRPF): la
        # retención se reduce un 60 % (art. 95 RIRPF): 6 % (o 2,8 % los años de inicio).
        rate = (rate * Decimal("0.4")).quantize(Decimal("0.01"))
    return rate


def set_paid(inv: Invoice, paid: bool, when: date | None = None) -> None:
    """Marca una factura como cobrada/pagada o la devuelve a pendiente (idempotente).

    No afecta a los modelos de IVA ni al 130 (criterio de devengo), salvo en el
    régimen de criterio de caja, donde la fecha de cobro/pago es la relevante.
    """
    if inv.status in {"borrador", "anulada"}:
        raise InvoiceError("Solo se puede marcar como cobrada o pagada una factura emitida o registrada.")
    if paid:
        inv.status = "pagada"
        inv.paid_date = when or inv.paid_date or date.today()
        if inv.paid_date < inv.issue_date:
            raise InvoiceError("La fecha de cobro/pago no puede ser anterior a la fecha de la factura.")
    else:
        inv.status = "emitida" if inv.direction == "emitida" else "registrada"
        inv.paid_date = None


def payment_state(inv: Invoice, today: date | None = None) -> str:
    """pagada | vencida | pendiente | n/a (borrador o anulada)."""
    if inv.status == "pagada":
        return "pagada"
    if inv.status in {"borrador", "anulada"}:
        return "n/a"
    today = today or date.today()
    if inv.due_date and inv.due_date < today:
        return "vencida"
    return "pendiente"


def duplicate(src: Invoice) -> Invoice:
    """Copia una factura como borrador (emitida) o como recibida «-copia». No la añade a la sesión."""
    inv = Invoice(user_id=src.user_id, direction=src.direction,
                  status="borrador" if src.direction == "emitida" else "registrada",
                  series_id=src.series_id if src.series and not src.series.is_rectificative else None,
                  invoice_type="F1" if src.invoice_type.startswith("R") else src.invoice_type,
                  issue_date=date.today(), year=date.today().year, contact_id=src.contact_id,
                  contact_name=src.contact_name, contact_nif=src.contact_nif, contact_address=src.contact_address,
                  contact_country=src.contact_country, category=src.category, operation_kind=src.operation_kind,
                  tax_kind=src.tax_kind, oss_country=src.oss_country, intracom_key=src.intracom_key,
                  irpf_rate=src.irpf_rate, concept=src.concept,
                  legal_mention=src.legal_mention, payment_method=src.payment_method, deductible=src.deductible,
                  deductible_pct=src.deductible_pct, number=None)
    if inv.series_id is None and src.direction == "emitida":
        default = InvoiceSeries.query.filter_by(user_id=src.user_id, is_default=True).first()
        inv.series_id = default.id if default else None
    for line in src.lines:
        inv.lines.append(InvoiceLine(position=line.position, description=line.description,
                                     quantity=abs(Decimal(line.quantity)), unit_price=line.unit_price,
                                     discount_pct=line.discount_pct, vat_rate=line.vat_rate,
                                     surcharge_rate=line.surcharge_rate))
    inv.recompute_totals()
    if src.direction == "recibida":
        inv.number = f"{src.number}-copia"
    return inv
