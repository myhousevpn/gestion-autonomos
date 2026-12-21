"""Calendario del contribuyente: plazos oficiales de presentación.

Reglas generales (territorio común, AEAT):

* Trimestrales: 1T → 1-20 abril · 2T → 1-20 julio · 3T → 1-20 octubre.
  4T → 1-30 enero (303, 130, 131, 349) o 1-20 enero (111, 115).
* Anuales: 390 → 1-30 enero · 190, 180 y 193 → 1-31 enero · 347 → febrero ·
  100 (Renta) → abril a 30 de junio.
* Entidades en atribución de rentas: 184 → 1-31 enero.
* Sociedades: 200 → 1-25 julio (25 días naturales tras los 6 meses del cierre, art. 124 LIS) ·
  202 → 1-20 de abril, octubre y diciembre del propio ejercicio (art. 40.1 LIS) ·
  123 → trimestral como el 111 · 232 → noviembre (mes siguiente a los 10 meses del cierre).
* Registro Mercantil (no son modelos de la AEAT, se muestran como hitos): legalización de
  libros hasta el 30 de abril, formulación de cuentas el 31 de marzo, junta el 30 de junio y
  depósito hasta el 30 de julio (ejercicio natural).
* Si el último día es sábado, domingo o festivo nacional, el plazo se
  traslada al siguiente día hábil (art. 30 Ley 39/2015 y Orden de cada modelo).
* Con domiciliación bancaria el plazo de presentación termina 5 días antes.

Los festivos autonómicos/locales pueden alargar un día algunos plazos: la app
usa los nacionales para ir sobre seguro (nunca te avisará tarde).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from ..utils import PF_PERIODS
from .catalog import MODELS
from .ccaa import is_foral, uses_iva


@dataclass
class Deadline:
    model: str
    fiscal_year: int
    period: str
    start: date
    end: date
    domiciliation_end: date | None = None
    approximate: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.model}-{self.fiscal_year}-{self.period}"

    @property
    def title(self) -> str:
        from ..utils import period_label

        return f"Modelo {self.model} · {period_label(self.period)} {self.fiscal_year}"

    @property
    def name(self) -> str:
        return MODELS[self.model].short


def _easter(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def national_holidays(year: int) -> set[date]:
    good_friday = _easter(year) - timedelta(days=2)
    fixed = [(1, 1), (1, 6), (5, 1), (8, 15), (10, 12), (11, 1), (12, 6), (12, 8), (12, 25)]
    return {date(year, m, d) for m, d in fixed} | {good_friday}


def next_business_day(d: date) -> date:
    holidays = national_holidays(d.year)
    while d.weekday() >= 5 or d in holidays:
        d += timedelta(days=1)
        if d.month == 1 and d.day == 1:
            holidays = national_holidays(d.year)
    return d


# Inicio de la campaña de Renta de cada ejercicio (calendario del contribuyente de la AEAT)
RENTA_START = {2026: date(2027, 4, 6)}


def _mk(model: str, fy: int, period: str, start: date, end: date, domic: bool = True,
        approximate: bool = False, roll: bool = True) -> Deadline:
    if roll:  # el plazo que acaba en sábado, domingo o festivo pasa al primer día hábil siguiente
        end = next_business_day(end)
    return Deadline(model=model, fiscal_year=fy, period=period, start=start, end=end,
                    domiciliation_end=(end - timedelta(days=5)) if domic else None,
                    approximate=approximate)


def _territorial_models(profile) -> list[str]:
    """IGIC (Canarias), IPSI (Ceuta y Melilla), ventanilla única y bienes en el extranjero."""
    from .indirectos import is_repep, tax_for_profile

    out: list[str] = []
    tax = tax_for_profile(profile)
    if tax == "IGIC":
        out += ["425"] if is_repep(profile) else ["420", "425"]
    elif tax == "IPSI":
        out.append("IPSI")
    if getattr(profile, "oss_registrado", False):
        out.append("369")
    uid = getattr(profile, "user_id", None)
    if uid:
        from ..models import ForeignAsset

        kinds = {k for (k,) in ForeignAsset.query.with_entities(ForeignAsset.kind).filter_by(user_id=uid).all()}
        if kinds - {"M"}:
            out.append("720")
        if "M" in kinds:
            out.append("721")
    return out


def applicable_models(profile) -> list[str]:
    """Modelos periódicos que aplican según el perfil fiscal del usuario."""
    if profile is None:
        return ["303", "390", "130", "100", "347"]
    return _applicable_models(profile) + [m for m in _territorial_models(profile)
                                          if getattr(profile, "situacion", "autonomo") in {"autonomo", "empresa", "atribucion"}
                                          or m in {"720", "721"}]


def _applicable_models(profile) -> list[str]:
    situacion = getattr(profile, "situacion", "autonomo")
    if situacion in {"no_autonomo", "societario"}:
        return ["100"]  # la sociedad presenta sus propios modelos; el no autónomo, solo la Renta
    if situacion == "comunero":  # el IVA y las retenciones los presenta la comunidad; el pago fraccionado, cada uno
        return (["131"] if profile.regimen_irpf == "modulos" else ["130"] if profile.obligado_130 else []) + ["100"]
    ccaa = profile.comunidad_autonoma
    models: list[str] = []
    if situacion == "atribucion":
        if uses_iva(ccaa) and profile.regimen_iva not in {"exento", "recargo_equivalencia"}:
            models += ["303", "390"]
        if profile.obligado_111:
            models += ["111", "190"]
        if profile.obligado_115:
            models += ["115", "180"]
        if profile.obligado_349:
            models.append("349")
        if profile.obligado_347:
            models.append("347")
        return models + ["184"]
    if situacion == "empresa":
        if uses_iva(ccaa) and profile.regimen_iva != "exento":
            models += ["303", "390"]
        models.append("200")
        incn = profile.cifra_negocios_anterior
        if profile.modalidad_202 == "base" or profile.cuota_200_positiva or (incn is not None and incn > 6000000):
            models.append("202")
        if profile.obligado_111:
            models += ["111", "190"]
        if profile.obligado_115:
            models += ["115", "180"]
        if profile.reparte_dividendos:
            models += ["123", "193"]
        if profile.obligado_349:
            models.append("349")
        if profile.obligado_347:
            models.append("347")
        if profile.operaciones_vinculadas:
            models.append("232")
        return models
    iva_ok = uses_iva(ccaa) and profile.regimen_iva not in {"exento", "recargo_equivalencia"}
    if iva_ok:
        models += ["303", "390"]
    if profile.regimen_irpf == "modulos":
        models.append("131")
    elif profile.obligado_130:
        models.append("130")
    if profile.obligado_111:
        models += ["111", "190"]
    if profile.obligado_115:
        models += ["115", "180"]
    if profile.obligado_349:
        models.append("349")
    if profile.obligado_347:
        models.append("347")
    models.append("100")
    return models


def deadlines_for_fiscal_year(fy: int, models: list[str] | None = None) -> list[Deadline]:
    """All deadlines that correspond to fiscal year ``fy`` (some fall in fy+1)."""
    models = models or list(MODELS)
    out: list[Deadline] = []
    for model in models:
        if model in {"303", "130", "131", "349", "111", "115", "123"}:
            for q, (m, last) in enumerate([(4, 20), (7, 20), (10, 20)], start=1):
                out.append(_mk(model, fy, f"{q}T", date(fy, m, 1), date(fy, m, last)))
            last_jan = 20 if model in {"111", "115", "123"} else 30
            out.append(_mk(model, fy, "4T", date(fy + 1, 1, 1), date(fy + 1, 1, last_jan)))
        elif model == "202":
            for period, (m, _) in PF_PERIODS.items():
                out.append(_mk(model, fy, period, date(fy, m, 1), date(fy, m, 20)))
        elif model == "200":
            out.append(_mk(model, fy, "0A", date(fy + 1, 7, 1), date(fy + 1, 7, 25)))
        elif model == "193":
            out.append(_mk(model, fy, "0A", date(fy + 1, 1, 1), date(fy + 1, 1, 31), domic=False))
        elif model == "232":
            out.append(_mk(model, fy, "0A", date(fy + 1, 11, 1), date(fy + 1, 11, 30), domic=False))
        elif model == "390":
            out.append(_mk(model, fy, "0A", date(fy + 1, 1, 1), date(fy + 1, 1, 30), domic=False))
        elif model in {"190", "180", "184"}:
            out.append(_mk(model, fy, "0A", date(fy + 1, 1, 1), date(fy + 1, 1, 31), domic=False))
        elif model == "347":
            feb_end = date(fy + 1, 3, 1) - timedelta(days=1)
            out.append(_mk(model, fy, "0A", date(fy + 1, 2, 1), feb_end, domic=False))
        elif model == "100":
            # Inicio de campaña publicado por la AEAT (calendario del contribuyente); si aún no consta, aproximado.
            start = RENTA_START.get(fy)
            d = _mk(model, fy, "0A", start or date(fy + 1, 4, 1), date(fy + 1, 6, 30), approximate=start is None)
            if start is None:
                d.notes.append("La AEAT publica cada año la fecha exacta de inicio de la campaña de Renta.")
            out.append(d)
        elif model == "420":
            # ATC: 1-20 de abril, julio y octubre; enero completo. Domiciliación: 15 primeros días (20 en enero).
            for q, m in ((1, 4), (2, 7), (3, 10)):
                d = _mk(model, fy, f"{q}T", date(fy, m, 1), date(fy, m, 20), domic=False)
                d.domiciliation_end = next_business_day(date(fy, m, 15))
                out.append(d)
            d = _mk(model, fy, "4T", date(fy + 1, 1, 1), date(fy + 1, 1, 31), domic=False)
            d.domiciliation_end = next_business_day(date(fy + 1, 1, 20))
            out.append(d)
        elif model == "425":
            out.append(_mk(model, fy, "0A", date(fy + 1, 1, 1), date(fy + 1, 1, 31), domic=False))
        elif model == "IPSI":
            for q, m in ((1, 4), (2, 7), (3, 10)):
                out.append(_mk(model, fy, f"{q}T", date(fy, m, 1), date(fy, m, 20), domic=False))
            d = _mk(model, fy, "4T", date(fy + 1, 1, 1), date(fy + 1, 1, 30), domic=False)
            d.notes.append("4.º trimestre: hasta el 30 de enero en Ceuta y el 31 en Melilla (la app avisa con el "
                           "más temprano).")
            out.append(d)
        elif model == "369":
            # Ventanilla única: el plazo acaba el último día del mes siguiente al trimestre AUNQUE sea sábado,
            # domingo o festivo (art. 369 septies Directiva 2006/112/CE; calendario del contribuyente de la AEAT).
            ends = [(f"{q}T", date(fy, m, 1), date(fy, m, last)) for q, (m, last) in
                    enumerate([(4, 30), (7, 31), (10, 31)], start=1)] + [("4T", date(fy + 1, 1, 1), date(fy + 1, 1, 31))]
            for per, start, end in ends:
                d = _mk(model, fy, per, start, end, domic=False, roll=False)
                if end.weekday() >= 5:
                    d.notes.append("Este plazo no se amplía aunque termine en fin de semana o festivo.")
                out.append(d)
        elif model in {"720", "721"}:
            out.append(_mk(model, fy, "0A", date(fy + 1, 1, 1), date(fy + 1, 3, 31), domic=False))
    for d in out:
        if d.model in {"130", "131", "303", "111", "115", "123", "200", "202", "420"} and d.domiciliation_end:
            d.notes.append(f"Si domicilias el pago, presenta antes del {d.domiciliation_end:%d/%m/%Y}.")
    return sorted(out, key=lambda d: (d.end, d.model))


def deadlines_between(start: date, end: date, profile=None) -> list[Deadline]:
    models = applicable_models(profile)
    result: list[Deadline] = []
    for fy in range(start.year - 1, end.year + 1):
        for d in deadlines_for_fiscal_year(fy, models):
            if d.end >= start and d.start <= end:
                if profile is not None and is_foral(profile.comunidad_autonoma) and d.model not in {
                        "100", "720", "721", "369"}:
                    d.notes.append("Territorio foral: confirma el plazo en tu Hacienda Foral.")
                result.append(d)
    return sorted(result, key=lambda d: (d.end, d.model))


def upcoming(profile, today: date | None = None, days: int = 60) -> list[Deadline]:
    today = today or date.today()
    return [d for d in deadlines_between(today, today + timedelta(days=days), profile) if d.end >= today]


def mercantile_events(profile, start: date, end: date) -> list[dict]:
    """Hitos del Registro Mercantil de una sociedad con ejercicio natural (no son modelos de la AEAT)."""
    if profile is None or getattr(profile, "situacion", "") != "empresa" or \
            getattr(profile, "forma_juridica", None) not in {None, "", "sl", "sa"}:
        return []
    out = []
    for y in range(start.year - 1, end.year + 1):
        fy = y - 1  # hitos del año y que corresponden al ejercicio y-1
        for d, title, detail in [
            (date(y, 3, 31), f"Formular las cuentas anuales de {fy}",
             "El órgano de administración formula cuentas, informe de gestión (si procede) y propuesta de aplicación "
             "del resultado en los 3 meses siguientes al cierre (art. 253 LSC)."),
            (date(y, 4, 30), f"Legalizar los libros de {fy}",
             "Libro diario, de inventarios y cuentas anuales, de actas y de socios: telemáticamente en el Registro "
             "Mercantil en los 4 meses siguientes al cierre (art. 18 Ley 14/2013)."),
            (date(y, 6, 30), f"Junta general: aprobar las cuentas de {fy}",
             "La junta ordinaria aprueba las cuentas y la aplicación del resultado en los 6 primeros meses (art. 164 "
             "LSC)."),
            (date(y, 7, 30), f"Depositar las cuentas de {fy} en el Registro Mercantil",
             "En el mes siguiente a la aprobación (art. 279 LSC), con la declaración de titularidad real si ha "
             "cambiado. Si la junta se celebra antes, el plazo termina antes."),
        ]:
            if start <= d <= end:
                out.append({"date": d, "title": title, "detail": detail, "kind": "mercantil"})
    return out
