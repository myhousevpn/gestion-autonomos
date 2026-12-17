"""Documentos de personal en PDF.

* Recibo individual justificativo del pago de salarios con la estructura del anexo de la Orden ESS/2098/2014
  (encabezado, devengos salariales y no salariales, deducciones, líquido, bases de cotización y aportación de la
  empresa).
* Contrato de trabajo con el contenido mínimo del art. 8.5 ET y el RD 1659/1998 (información de los elementos
  esenciales). Para comunicarlo al SEPE se usan los datos en Contrat@, no este PDF.
* Documento de liquidación (finiquito) y certificado de retenciones.
"""
from __future__ import annotations

import calendar
import io
import json
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

from ..pdf import _color, _p, _styles
from ..utils import fmt_date, fmt_eur
from .params import GROUPS
from .service import CONTRACT_TYPES

MONTHS = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]


def payslip_filename(s) -> str:
    kind = "finiquito" if s.kind == "finiquito" else "nomina"
    return f"{kind}-{s.year}-{s.month:02d}-{s.employee.nif}.pdf"


def contract_filename(c) -> str:
    return f"contrato-{c.employee.nif}-{c.start_date}.pdf"


def finiquito_filename(c) -> str:
    return f"finiquito-{c.employee.nif}-{c.extinction_date}.pdf"


def certificate_filename(cert: dict) -> str:
    return f"certificado-retenciones-{cert['anio']}-{cert['nif']}.pdf"


def _doc(buf, title):
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=13 * mm,
                             bottomMargin=14 * mm, title=title)


def _grid(rows, widths, primary, header=True, bold_last=False):
    t = Table(rows, colWidths=widths)
    style = [("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                  ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    if bold_last:
        style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")]
    t.setStyle(TableStyle(style))
    return t


def _company(profile):
    if not profile:
        return "—", "—", "—", "—"
    addr = ", ".join(x for x in (profile.direccion, profile.codigo_postal, profile.municipio) if x) \
        if hasattr(profile, "direccion") else ""
    return profile.nombre_fiscal or "—", profile.nif or "—", addr or "—", getattr(profile, "ccc", None) or "—"


def payslip_pdf(slip, profile, settings) -> bytes:
    primary = _color(getattr(settings, "primary_color", None), "#2563eb")
    st = _styles(primary)
    det = json.loads(slip.result)
    c, e = slip.contract, slip.employee
    buf = io.BytesIO()
    doc = _doc(buf, f"Recibo de salarios {slip.month:02d}/{slip.year} {e.full_name}")
    name, nif, addr, ccc = _company(profile)
    last = calendar.monthrange(slip.year, slip.month)[1]
    titulo = "RECIBO INDIVIDUAL JUSTIFICATIVO DEL PAGO DE SALARIOS" if slip.kind == "mensual" else \
        "RECIBO DE SALARIOS · LIQUIDACIÓN (FINIQUITO)"
    story = [_p(titulo, st["h2"])]
    head = [["Empresa", "Trabajador/a"],
            [_p(f"{name}\nDomicilio: {addr}\nCIF/NIF: {nif}\nCCC: {ccc}", st["n"]),
             _p(f"{e.full_name}\nNIF: {e.nif}\nNº afiliación SS: {e.naf or '—'}\nCategoría: {c.categoria or c.puesto or '—'}"
                f"\nGrupo de cotización: {c.grupo_cotizacion} · Antigüedad: {fmt_date(c.start_date)}\n"
                f"Contrato: {CONTRACT_TYPES.get(c.tipo, {}).get('nombre', c.tipo)} ({c.clave})", st["n"])]]
    story.append(_grid(head, [90 * mm, 90 * mm], primary))
    story.append(_p(f"Periodo de liquidación: del 1 al {last} de {MONTHS[slip.month]} de {slip.year} · "
                    f"Total días: {det['dias']}", st["b"]))
    story.append(Spacer(1, 2 * mm))

    dev = [ln for ln in det["lineas"] if ln["tipo"] == "devengo"]
    sal = [ln for ln in dev if ln.get("salarial", ln["cotiza"] or ln["tributa"])]
    nosal = [ln for ln in dev if ln not in sal]
    rows = [["I. DEVENGOS", "Importe"], ["1. Percepciones salariales", ""]]
    rows += [[_p("   " + ln["concepto"], st["n"]), fmt_eur(ln["importe"])] for ln in sal]
    rows += [["2. Percepciones no salariales", ""]]
    rows += [[_p("   " + ln["concepto"], st["n"]), fmt_eur(ln["importe"])] for ln in nosal]
    rows += [["A. TOTAL DEVENGADO", fmt_eur(det["totales"]["devengado"])]]
    story.append(_grid(rows, [140 * mm, 40 * mm], primary, bold_last=True))
    story.append(Spacer(1, 2 * mm))

    ded = [ln for ln in det["lineas"] if ln["tipo"] == "deduccion"]
    ss = [ln for ln in ded if not ln["concepto"].startswith(("Retención IRPF", "Anticipos")) and ln["tributa"]]
    rows = [["II. DEDUCCIONES", "Importe"], ["1. Aportación del trabajador a las cotizaciones a la Seguridad Social", ""]]
    rows += [[_p("   " + ln["concepto"], st["n"]), fmt_eur(ln["importe"])] for ln in ss]
    rows += [[_p(ln["concepto"], st["n"]), fmt_eur(ln["importe"])] for ln in ded if ln not in ss]
    rows += [["B. TOTAL A DEDUCIR", fmt_eur(det["totales"]["deducciones"])]]
    story.append(_grid(rows, [140 * mm, 40 * mm], primary, bold_last=True))
    story.append(Spacer(1, 2 * mm))
    story.append(_grid([["LÍQUIDO TOTAL A PERCIBIR (A − B)", fmt_eur(det["totales"]["liquido"])]],
                       [140 * mm, 40 * mm], primary, header=True))
    story.append(Spacer(1, 3 * mm))
    story.append(_p(f"Firma y sello de la empresa{' ' * 40}Recibí: {e.full_name}\n\n\nFecha: "
                    f"{fmt_date(slip.paid_date) if slip.paid_date else '____/____/______'}", st["n"]))
    story.append(Spacer(1, 3 * mm))

    bases = [ln for ln in det["lineas"] if ln["tipo"] == "base"]
    emp = [ln for ln in det["lineas"] if ln["tipo"] == "empresa"]
    rows = [["DETERMINACIÓN DE LAS BASES DE COTIZACIÓN Y APORTACIÓN DE LA EMPRESA", "Importe"]]
    rows += [[_p(ln["concepto"] + (f" — {ln['nota']}" if ln.get("nota") else ""), st["s"]), fmt_eur(ln["importe"])]
             for ln in bases]
    rows += [[_p("Aportación empresa: " + ln["concepto"], st["s"]), fmt_eur(ln["importe"])] for ln in emp]
    rows += [["Total aportación de la empresa", fmt_eur(det["totales"]["ss_empresa"])],
             [_p(f"Base sujeta a retención del IRPF (tipo {det['totales']['irpf_pct']} %)", st["s"]),
              fmt_eur(det["bases"]["irpf"])]]
    story.append(_grid(rows, [140 * mm, 40 * mm], primary))
    for a in det.get("avisos", []):
        story.append(_p("⚠ " + a, st["s"]))
    story.append(_p("Recibo conforme a la Orden ESS/2098/2014 (BOE 11/11/2014). Generado por Gestión Autónomos.",
                    st["s"]))
    doc.build(story)
    return buf.getvalue()


def contract_pdf(c, profile, settings) -> bytes:
    primary = _color(getattr(settings, "primary_color", None), "#2563eb")
    st = _styles(primary)
    e = c.employee
    t = CONTRACT_TYPES.get(c.tipo, {})
    name, nif, addr, ccc = _company(profile)
    buf = io.BytesIO()
    doc = _doc(buf, f"Contrato {e.full_name}")
    story = [_p("CONTRATO DE TRABAJO", st["h1"]),
             _p(f"Modalidad: {t.get('nombre', c.tipo)} · Código de contrato SEPE: {c.clave} · "
                f"Jornada {'completa' if c.jornada == 'completa' else 'a tiempo parcial'}", st["b"]),
             Spacer(1, 3 * mm), _p("REUNIDOS", st["h2"]),
             _p(f"De una parte, {name}, con NIF {nif}, domicilio en {addr} y código de cuenta de cotización {ccc}, "
                "en calidad de EMPRESA.", st["n"]),
             _p(f"De otra parte, {e.full_name}, con NIF/NIE {e.nif}, número de afiliación a la Seguridad Social "
                f"{e.naf or '________'}, nacido/a el {fmt_date(e.birth_date) if e.birth_date else '________'} y con "
                f"domicilio en {', '.join(x for x in (e.address, e.postal_code, e.city) if x) or '________'}, en "
                "calidad de TRABAJADOR/A.", st["n"]),
             _p("Ambas partes se reconocen capacidad para contratar y acuerdan las siguientes", st["n"]),
             _p("CLÁUSULAS", st["h2"])]
    fin = f"hasta el {fmt_date(c.end_date)}" if c.end_date else "por tiempo indefinido"
    clauses = [
        f"Objeto y puesto. La persona trabajadora prestará servicios como {c.puesto or '________'}, categoría "
        f"{c.categoria or '________'}, grupo de cotización {c.grupo_cotizacion} ({GROUPS.get(c.grupo_cotizacion, '')}), "
        f"en el centro de trabajo situado en {c.centro_trabajo or addr}.",
        f"Duración. El contrato empieza el {fmt_date(c.start_date)} y se concierta {fin}."
        + (f" Causa que justifica la temporalidad (art. 15 ET): {c.causa}." if t.get("temporal") and c.causa else ""),
        f"Periodo de prueba: {c.trial_days} días, con los efectos del art. 14 ET." if c.trial_days else
        "No se pacta periodo de prueba.",
        f"Jornada y horario. {c.horas_semana:g} horas semanales"
        + (f", con el horario: {c.horario}" if c.horario else "") + ". La distribución irregular, si la hay, se "
        "ajustará al convenio. El registro diario de jornada se lleva según el art. 34.9 ET.",
        f"Retribución. Salario bruto anual de {fmt_eur(c.salario_bruto_anual)}, en {c.num_pagas} pagas"
        + (" (pagas extraordinarias prorrateadas mensualmente)" if c.pagas_prorrateadas else "")
        + (f", más complementos salariales de {fmt_eur(c.complementos_mes)} al mes" if c.complementos_mes else "")
        + (f" y percepciones no salariales de {fmt_eur(c.plus_no_salarial_mes)} al mes" if c.plus_no_salarial_mes else "")
        + ". Se paga por transferencia bancaria antes del último día de cada mes.",
        f"Vacaciones: {c.vacaciones_dias} días naturales al año (art. 38 ET).",
        f"Convenio colectivo aplicable: {c.convenio or '________'}. En lo no previsto rige el Estatuto de los "
        "Trabajadores y la normativa vigente.",
        "Seguridad Social. La empresa dará de alta a la persona trabajadora antes del inicio de la prestación y "
        "comunicará el contenido de este contrato al Servicio Público de Empleo en los 10 días siguientes.",
        "Protección de datos. Responsable: la empresa. Finalidad: gestionar la relación laboral, la nómina, las "
        "retenciones y la cotización. Base jurídica: ejecución del contrato y obligaciones legales (arts. 6.1.b y "
        "6.1.c RGPD); los datos de salud y discapacidad, art. 9.2.b RGPD. Destinatarios: Seguridad Social, Agencia "
        "Tributaria, Servicio Público de Empleo, entidad bancaria y, en su caso, la asesoría y el proveedor del "
        "programa de nóminas como encargados del tratamiento. Conservación: mientras dure la relación y los plazos "
        "legales posteriores (4 años con carácter general). La persona trabajadora puede ejercer ante la empresa "
        "sus derechos de acceso, rectificación, supresión, limitación, oposición y portabilidad, y reclamar ante "
        "la Agencia Española de Protección de Datos.",
    ]
    for i, txt in enumerate(clauses, 1):
        story.append(_p(f"{i}.ª {txt}", st["n"]))
        story.append(Spacer(1, 1.5 * mm))
    story += [Spacer(1, 6 * mm), _p(f"Firmado por duplicado en ________, a {fmt_date(c.start_date)}.", st["n"]),
              Spacer(1, 14 * mm),
              _grid([["La empresa", "La persona trabajadora"], ["", ""]], [90 * mm, 90 * mm], primary),
              Spacer(1, 3 * mm),
              _p("Modelo orientativo con el contenido del art. 8.5 ET. El SEPE publica modelos oficiales para cada "
                 "modalidad; si tu convenio exige cláusulas propias, añádelas.", st["s"])]
    doc.build(story)
    return buf.getvalue()


def finiquito_pdf(c, profile, settings) -> bytes:
    primary = _color(getattr(settings, "primary_color", None), "#2563eb")
    st = _styles(primary)
    res = json.loads(c.finiquito)
    e = c.employee
    name, nif, _, _ = _company(profile)
    buf = io.BytesIO()
    doc = _doc(buf, f"Finiquito {e.full_name}")
    story = [_p("DOCUMENTO DE LIQUIDACIÓN Y FINIQUITO", st["h1"]),
             _p(f"Empresa: {name} (NIF {nif}) · Trabajador/a: {e.full_name} (NIF {e.nif})", st["n"]),
             _p(f"Fecha de baja: {fmt_date(c.extinction_date)} · Causa: {res['causa_texto']} · Meses de servicio: "
                f"{res['meses_servicio']} · Salario diario: {fmt_eur(res['salario_diario'])}", st["n"]),
             Spacer(1, 3 * mm)]
    rows = [["Concepto", "Importe"]] + [[_p(ln["concepto"], st["n"]), fmt_eur(ln["importe"])] for ln in res["lineas"]]
    rows.append(["Total bruto de la liquidación", fmt_eur(sum(ln["importe"] for ln in res["lineas"]))])
    story.append(_grid(rows, [140 * mm, 40 * mm], primary, bold_last=True))
    story.append(_p("A estas cantidades se les aplican las cotizaciones y la retención de IRPF que constan en el recibo "
                    "de salarios de la liquidación (la indemnización legal está exenta).", st["s"]))
    for a in res.get("avisos", []):
        story.append(_p("⚠ " + a, st["s"]))
    story += [Spacer(1, 5 * mm),
              _p("La persona trabajadora recibe las cantidades anteriores. Puede firmar este documento con la "
                 "mención «no conforme» y pedir la presencia de un representante legal de los trabajadores "
                 "(art. 49.2 ET).", st["n"]),
              Spacer(1, 14 * mm),
              _grid([["La empresa", "La persona trabajadora"], ["", ""]], [90 * mm, 90 * mm], primary)]
    doc.build(story)
    return buf.getvalue()


def certificate_pdf(cert: dict, profile, settings) -> bytes:
    primary = _color(getattr(settings, "primary_color", None), "#2563eb")
    st = _styles(primary)
    name, nif, addr, _ = _company(profile)
    buf = io.BytesIO()
    doc = _doc(buf, f"Certificado de retenciones {cert['anio']}")
    rows = [["Concepto", "Importe"],
            ["Rendimientos íntegros del trabajo (dinerarios)", fmt_eur(cert["rendimientos_integros"])],
            ["Retenciones practicadas a cuenta del IRPF", fmt_eur(cert["retenciones"])],
            ["Gastos deducibles: cotizaciones a la Seguridad Social (art. 19.2.a LIRPF)",
             fmt_eur(cert["gastos_deducibles_ss"])]]
    if cert["rentas_exentas_indemnizacion"]:
        rows.append(["Rentas exentas: indemnización por despido o cese (art. 7.e LIRPF)",
                     fmt_eur(cert["rentas_exentas_indemnizacion"])])
    story = [_p(f"CERTIFICADO DE RETENCIONES E INGRESOS A CUENTA DEL IRPF · EJERCICIO {cert['anio']}", st["h2"]),
             _p(f"{name}, con NIF {nif} y domicilio en {addr}, CERTIFICA que a {cert['trabajador']} (NIF "
                f"{cert['nif']}) le ha satisfecho en {cert['anio']} los rendimientos del trabajo y le ha practicado las "
                "retenciones siguientes:", st["n"]), Spacer(1, 3 * mm),
             _grid(rows, [140 * mm, 40 * mm], primary), Spacer(1, 4 * mm),
             _p(f"Y para que conste, a {fmt_date(date.today())}.", st["n"]), Spacer(1, 12 * mm),
             _p("Firma y sello", st["n"]), Spacer(1, 4 * mm), _p(cert["nota"], st["s"])]
    doc.build(story)
    return buf.getvalue()
