"""Small shared helpers: Spanish formatting, parsing and date utilities."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

MONTHS_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
             "septiembre", "octubre", "noviembre", "diciembre"]
MONTHS_SHORT_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
WEEKDAYS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def fmt_eur(value, symbol: bool = True) -> str:
    """1234.5 -> '1.234,50 €' (formato español)."""
    if value is None or value == "":
        value = 0
    d = Decimal(str(value)).quantize(Decimal("0.01"))
    sign = "-" if d < 0 else ""
    integer, frac = f"{abs(d):.2f}".split(".")
    integer = f"{int(integer):,}".replace(",", ".")
    return f"{sign}{integer},{frac}" + (" €" if symbol else "")


def fmt_num(value, decimals: int = 2) -> str:
    if value is None:
        return ""
    d = Decimal(str(value))
    s = f"{abs(d):,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if d < 0 else "") + s


def fmt_pct(value) -> str:
    d = Decimal(str(value or 0)).normalize()
    s = format(d, "f").replace(".", ",")
    return f"{s} %"


def fmt_date(value, long: bool = False) -> str:
    if not value:
        return ""
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    if isinstance(value, datetime):
        value_d = value.date()
    else:
        value_d = value
    if long:
        return f"{value_d.day} de {MONTHS_ES[value_d.month - 1]} de {value_d.year}"
    return value_d.strftime("%d/%m/%Y")


def fmt_datetime(value) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else ""


def parse_decimal(raw, default: Decimal | None = Decimal("0")) -> Decimal | None:
    """Accept '1.234,56', '1234.56', '1234,56'."""
    if raw is None:
        return default
    s = str(raw).strip().replace("€", "").replace(" ", "")
    if s == "":
        return default
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        value = Decimal(s)
    except InvalidOperation:
        return default
    # «NaN», «Infinity» o «1e999» son Decimal válidos pero no importes: romperían los cálculos más adelante
    return value if value.is_finite() and abs(value) < Decimal("1e12") else default


def parse_amount(raw, default: Decimal | None = None) -> Decimal | None:
    """Importes en euros escritos a la española: «1.200.000», «180.000», «95.000,50» o «95000.5».

    Solo para euros con dos decimales como mucho: en cantidades o precios unitarios «1.459» sí puede ser decimal."""
    return parse_decimal(normalize_amount(raw), default)


def normalize_amount(raw):
    """Quita los puntos de miles de un importe escrito a la española; cualquier otro valor vuelve tal cual."""
    if isinstance(raw, str):
        text = raw.strip().replace("€", "").replace(" ", "")
        if re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+(,\d+)?", text):
            return text.replace(".", "").replace(",", ".")
    return raw


def parse_date(raw, default: date | None = None) -> date | None:
    if not raw:
        return default
    if isinstance(raw, date):
        return raw
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(raw).strip(), fmt).date()
        except ValueError:
            continue
    return default


def quarter_of(d: date) -> int:
    return (d.month - 1) // 3 + 1


def quarter_range(year: int, q: int) -> tuple[date, date]:
    start = date(year, 3 * (q - 1) + 1, 1)
    end = date(year, 12, 31) if q == 4 else date(year, 3 * q + 1, 1) - timedelta(days=1)
    return start, end


def period_range(year: int, period: str) -> tuple[date, date]:
    """'1T'..'4T' -> quarter, '0A' -> year, '01'..'12' -> month."""
    if period.endswith("T"):
        return quarter_range(year, int(period[0]))
    if period in PF_PERIODS:  # pagos fraccionados del Impuesto sobre Sociedades: acumulado desde enero
        return date(year, 1, 1), date(year, PF_PERIODS[period][1] + 1, 1) - timedelta(days=1)
    if period == "0A":
        return date(year, 1, 1), date(year, 12, 31)
    if period.isdigit():
        m = int(period)
        start = date(year, m, 1)
        end = date(year + (m == 12), (m % 12) + 1, 1) - timedelta(days=1)
        return start, end
    return date(year, 1, 1), date(year, 12, 31)


# Modelo 202: periodo → (mes de presentación, último mes de la base de la modalidad art. 40.3 LIS)
PF_PERIODS = {"1P": (4, 3), "2P": (10, 9), "3P": (12, 11)}


def period_label(period: str) -> str:
    if period.endswith("T"):
        return f"{period[0]}.º trimestre"
    if period in PF_PERIODS:
        return {"1P": "1.er pago (abril)", "2P": "2.º pago (octubre)", "3P": "3.er pago (diciembre)"}[period]
    if period == "0A":
        return "Anual"
    if period.isdigit():
        return MONTHS_ES[int(period) - 1].capitalize()
    return {"AL": "Alta", "MO": "Modificación", "BA": "Baja"}.get(period, period)


def url_with(**updates) -> str:
    """Current URL with some query-string parameters replaced (pagination, filters)."""
    from flask import request, url_for

    args = request.args.to_dict()
    args.update({k: v for k, v in updates.items() if v is not None})
    return url_for(request.endpoint, **(request.view_args or {}), **args)


def es_amounts(text) -> str:
    """Pasa a formato español los importes escritos como «1234.50 €» dentro de un texto: «1.234,50 €»."""
    import re

    return re.sub(r"(-?\d+\.\d{2}) €", lambda m: fmt_eur(m.group(1)), str(text or ""))


def register_template_filters(app) -> None:
    app.jinja_env.filters.update(
        eur=fmt_eur, num=fmt_num, pct=fmt_pct, fdate=fmt_date, fdatetime=fmt_datetime,
        period_label=period_label, es_amounts=es_amounts,
    )
    app.jinja_env.globals.update(url_with=url_with, MONTHS_ES=MONTHS_ES, MONTHS_SHORT_ES=MONTHS_SHORT_ES, WEEKDAYS_ES=WEEKDAYS_ES)


def safe_next(target: str | None) -> str | None:
    """Destino de un «volver a…» recibido del navegador: solo rutas internas de la propia aplicación.

    Rechaza URL absolutas, ``//otro-sitio``, barras invertidas y caracteres de control (los navegadores y el
    servidor los normalizan y ``/\t/otro-sitio`` acabaría fuera). Devuelve None si no es seguro.
    """
    from urllib.parse import urlsplit

    if not target or not target.startswith("/") or target.startswith("//"):
        return None
    if "\\" in target or any(ord(c) < 32 or ord(c) == 127 for c in target):
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    return target


def csv_text(value):
    """Texto seguro para una celda de CSV: las hojas de cálculo ejecutan como fórmula lo que empieza por
    ``=``, ``+``, ``-`` o ``@``. A esos textos (no a los importes) se les antepone un apóstrofo."""
    import re as _re

    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") \
            and not _re.fullmatch(r"[-+]?[\d.,]+", value):
        return "'" + value
    return value


def csv_row(values) -> list:
    return [csv_text(v) for v in values]


def xlsx_text_cells(ws) -> None:
    """openpyxl convierte en fórmula cualquier texto que empiece por «=»: se fuerza a texto literal."""
    for row in ws.iter_rows():
        for cell in row:
            if cell.data_type == "f":
                cell.data_type = "s"
