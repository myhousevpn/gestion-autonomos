"""Cotización de los autónomos (RETA) por ingresos reales.

Fuentes:
* Art. 308 LGSS (RDL 8/2015, redacción del RDL 13/2022): rendimientos computables y regularización.
* Orden PJC/297/2026, de 30 de marzo, de cotización para 2026 (BOE-A-2026-7296), art. 18: tablas
  general y reducida (prorrogadas de 2025) y base máxima de 5.101,20 €; tipos (28,30 % contingencias
  comunes, 1,30 % profesionales, 0,90 % cese, 0,10 % formación profesional, 0,90 % MEI).
* Art. 38 ter Ley 20/2007 (tarifa plana de 80 €/mes más el MEI).
* RD 2064/1995, art. 43 bis: cambio de base hasta seis veces al año.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from ..fiscal.calendar import national_holidays

D = Decimal

# (rendimiento mensual hasta, base mínima, base máxima); None = sin límite superior
_TABLE_2025_2026 = [
    (D("670.00"), D("653.59"), D("718.94")),
    (D("900.00"), D("718.95"), D("900.00")),
    (D("1166.69"), D("849.67"), D("1166.70")),
    (D("1300.00"), D("950.98"), D("1300.00")),
    (D("1500.00"), D("960.78"), D("1500.00")),
    (D("1700.00"), D("960.78"), D("1700.00")),
    (D("1850.00"), D("1143.79"), D("1850.00")),
    (D("2030.00"), D("1209.15"), D("2030.00")),
    (D("2330.00"), D("1274.51"), D("2330.00")),
    (D("2760.00"), D("1356.21"), D("2760.00")),
    (D("3190.00"), D("1437.91"), D("3190.00")),
    (D("3620.00"), D("1519.61"), D("3620.00")),
    (D("4050.00"), D("1601.31"), D("4050.00")),
    (D("6000.00"), D("1732.03"), None),
    (None, D("1928.10"), None),
]


@dataclass(frozen=True)
class YearRules:
    year: int
    rate: Decimal            # tipo total (incluido el MEI)
    mei: Decimal
    max_base: Decimal
    flat_rate: Decimal       # tarifa plana efectiva (80 € + MEI)
    corporate_min_base: Decimal  # base mínima de societarios y familiares (art. 308.1 reglas 4.ª y 5.ª)
    table: tuple
    official: bool = True


YEARS = {
    2025: YearRules(2025, D("31.40"), D("0.80"), D("4909.50"), D("87.60"), D("1000.00"), tuple(_TABLE_2025_2026)),
    2026: YearRules(2026, D("31.50"), D("0.90"), D("5101.20"), D("88.64"), D("1424.40"), tuple(_TABLE_2025_2026)),
    # 2027: el MEI sube al 1 % por ley (DT 43.ª LGSS): tipo total 31,60 % y tarifa plana de 80 € + MEI. La tabla de
    # rendimientos y la base máxima de 2027 no se han publicado: se mantienen las de 2026 y se marca como no oficial.
    2027: YearRules(2027, D("31.60"), D("1.00"), D("5101.20"), D("89.61"), D("1500.33"), tuple(_TABLE_2025_2026),
                    official=False),
}

TRAMO_NAMES = ([f"Tabla reducida · tramo {i}" for i in range(1, 4)]
               + [f"Tabla general · tramo {i}" for i in range(1, 13)])


def year_rules(year: int) -> YearRules:
    """Reglas del año; los años sin orden publicada usan las del último conocido (marcadas como no oficiales)."""
    if year in YEARS:
        return YEARS[year]
    last = YEARS[max(YEARS)] if year > max(YEARS) else YEARS[min(YEARS)]
    return YearRules(year, last.rate, last.mei, last.max_base, last.flat_rate, last.corporate_min_base, last.table,
                     official=False)


@dataclass(frozen=True)
class Tramo:
    index: int
    name: str
    income_to: Decimal | None
    income_from: Decimal
    min_base: Decimal
    max_base: Decimal


def tramos(year: int) -> list[Tramo]:
    yr = year_rules(year)
    out, prev = [], D("0")
    for i, (to, mn, mx) in enumerate(yr.table):
        out.append(Tramo(i, TRAMO_NAMES[i], to, prev, mn, mx or yr.max_base))
        prev = to or prev
    return out


def tramo_for(monthly_income: Decimal, year: int) -> Tramo:
    for t in tramos(year):
        if t.income_to is None or monthly_income <= t.income_to:
            return t
    return tramos(year)[-1]


def money(v) -> Decimal:
    return D(str(v)).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def monthly_fee(base: Decimal, year: int) -> Decimal:
    return money(D(base) * year_rules(year).rate / 100)


def last_business_day(year: int, month: int) -> date:
    d = date(year, month, calendar.monthrange(year, month)[1])
    hol = national_holidays(year)
    while d.weekday() >= 5 or d in hol:
        d -= timedelta(days=1)
    return d


# Cambios de base (art. 43 bis RD 2064/1995): solicitud en estos meses → efectos desde
BASE_CHANGE_WINDOWS = ((1, 2, 3), (3, 4, 5), (5, 6, 7), (7, 8, 9), (9, 10, 11), (11, 12, 1))


def next_base_change(today: date) -> tuple[date, date]:
    """(último día para pedir el cambio, fecha de efectos) de la próxima ventana."""
    for first, last, effect in BASE_CHANGE_WINDOWS:
        if first <= today.month <= last:
            deadline = date(today.year, last, calendar.monthrange(today.year, last)[1])
            eff = date(today.year + (1 if effect == 1 else 0), effect, 1)
            return deadline, eff
    raise AssertionError("unreachable")


GENERIC_DEDUCTION = {"persona_fisica": D("7"), "familiar": D("7"), "societario": D("3")}


def computable_income(net_activity: Decimal, fees_paid: Decimal, kind: str) -> Decimal:
    """Rendimiento computable para la cotización (art. 308 LGSS): rendimiento neto + cuotas RETA del titular,
    menos un 7 % de gastos genéricos (3 % los societarios)."""
    gross = D(net_activity) + D(fees_paid)
    return money(gross * (100 - GENERIC_DEDUCTION.get(kind, D("7"))) / 100)


# ---------------------------------------------------------------------------
# Trámites legales del autónomo
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Procedure:
    org: str          # Seguridad Social | Hacienda | Otros
    title: str
    when: str
    how: str
    where: str = ""
    url: str = ""


SS_URL = "https://portal.seg-social.gob.es/"
AEAT_URL = "https://sede.agenciatributaria.gob.es/"

PROCEDURES: tuple[Procedure, ...] = (
    Procedure("Hacienda", "Alta censal (modelo 036/037)",
              "Antes de empezar la actividad.",
              "Declara la actividad (epígrafe IAE), el régimen de IVA e IRPF y la fecha de inicio. También se "
              "usa para modificar datos y para la baja (en el mes siguiente al cese).", "Sede de la AEAT", AEAT_URL),
    Procedure("Seguridad Social", "Alta en el RETA",
              "Antes de iniciar la actividad: puede solicitarse hasta 60 días naturales antes. No es válida un alta "
              "posterior al inicio (se cobran recargos de las cuotas atrasadas).",
              "En Import@ss con certificado digital, Cl@ve o DNIe. Debes indicar la previsión de rendimientos netos "
              "del año (elige tramo y base), la mutua colaboradora y, si te corresponde, pedir la tarifa plana en el "
              "mismo trámite. El alta produce efectos desde el día de inicio de la actividad.",
              "Import@ss (Seguridad Social)", "https://portal.seg-social.gob.es/wps/portal/importass/importass"),
    Procedure("Seguridad Social", "Tarifa plana",
              "Al darte de alta, si no has estado de alta en los 2 años anteriores (3 si ya la disfrutaste).",
              "80 € al mes más el MEI durante 12 meses. Puedes pedir 12 meses más si tus rendimientos netos del "
              "primer año son inferiores al salario mínimo. Se pierde si no estás al corriente de pago.",
              "Import@ss", "https://portal.seg-social.gob.es/wps/portal/importass/importass"),
    Procedure("Seguridad Social", "Pago de la cuota mensual",
              "Cada mes, dentro del propio mes. Con domiciliación se carga el último día hábil del mes.",
              "Domiciliación bancaria obligatoria para los autónomos. Si no se paga en plazo se aplica un recargo del "
              "10 % (pagando en el mes siguiente) o del 20 % (después), y no estar al corriente impide cobrar "
              "prestaciones y ayudas.", "Banco / Import@ss", ""),
    Procedure("Seguridad Social", "Cambio de base o de tramo",
              "Hasta 6 veces al año. Solicitud en enero-febrero → efectos 1 de marzo; marzo-abril → 1 de mayo; "
              "mayo-junio → 1 de julio; julio-agosto → 1 de septiembre; septiembre-octubre → 1 de noviembre; "
              "noviembre-diciembre → 1 de enero del año siguiente.",
              "Si tus ingresos cambian, actualiza la previsión de rendimientos para no tener una regularización "
              "grande al final.", "Import@ss", "https://portal.seg-social.gob.es/wps/portal/importass/importass"),
    Procedure("Seguridad Social", "Regularización anual",
              "Cuando Hacienda comunica a la Seguridad Social tus rendimientos reales del año (normalmente después "
              "de la campaña de la Renta).",
              "La Tesorería compara la base por la que cotizaste con la que correspondía a tus rendimientos "
              "computables (rendimiento neto + cuotas pagadas − 7 % de gastos genéricos, 3 % los societarios). Si "
              "cotizaste de menos, pagas la diferencia hasta el último día del mes siguiente a la notificación, sin "
              "recargo. Si cotizaste de más, te devuelve el exceso de oficio.", "TGSS", SS_URL),
    Procedure("Seguridad Social", "Variaciones de datos",
              "En los 3 días naturales siguientes al cambio.",
              "Domicilio, actividad, cuenta bancaria de domiciliación, mutua…", "Import@ss",
              "https://portal.seg-social.gob.es/wps/portal/importass/importass"),
    Procedure("Seguridad Social", "Baja en el RETA",
              "En los 3 días naturales siguientes al cese de la actividad.",
              "La baja produce efectos desde el día del cese. Si no la comunicas, sigues obligado a cotizar. Recuerda "
              "también la baja en Hacienda (036/037) y en el IAE.", "Import@ss",
              "https://portal.seg-social.gob.es/wps/portal/importass/importass"),
    Procedure("Seguridad Social", "Incapacidad temporal (baja médica)",
              "Al recibir el parte de baja.",
              "Entrega el parte a tu mutua y, si la baja supera 60 días, la mutua paga tus cuotas desde el día 61. La "
              "prestación por enfermedad común es el 60 % de la base reguladora del día 4 al 20 y el 75 % desde el 21. "
              "Requisito: estar al corriente de pago.", "Mutua colaboradora", ""),
    Procedure("Seguridad Social", "Cese de actividad (paro del autónomo)",
              "Al cesar por motivos económicos, técnicos, de fuerza mayor, etc., tras al menos 12 meses cotizados.",
              "Se solicita a la mutua hasta el último día del mes siguiente al cese.", "Mutua colaboradora", ""),
    Procedure("Seguridad Social", "Si contratas trabajadores",
              "Antes de que empiece el primer trabajador.",
              "Inscripción como empresario (código de cuenta de cotización), alta del trabajador antes de que empiece, "
              "comunicación del contrato al SEPE (Contrat@) en 10 días, cotización mensual por el Sistema RED, "
              "retenciones en el modelo 111 y prevención de riesgos laborales.", "Sistema RED / SEPE", SS_URL),
    Procedure("Hacienda", "Declaraciones periódicas",
              "Trimestrales (1-20 de abril, julio y octubre; 1-30 de enero) y anuales.",
              "IVA (303/390), pagos fraccionados de IRPF (130/131), retenciones (111/115/190/180), informativas "
              "(347/349) y Renta (100). Consulta el calendario de la app.", "Sede de la AEAT", AEAT_URL),
    Procedure("Hacienda", "Facturación y libros",
              "Siempre.",
              "Emitir factura por cada operación (RD 1619/2012), conservar facturas y justificantes 4 años (6 a efectos "
              "mercantiles) y llevar los libros registro de ingresos, gastos y bienes de inversión.", "", ""),
    Procedure("Otros", "Ayuntamiento y otros",
              "Antes de abrir un local o iniciar ciertas actividades.",
              "Licencia de actividad o declaración responsable si tienes local, alta en colegio profesional si tu "
              "profesión lo exige, y registro de ficheros/RGPD si tratas datos de clientes.", "", ""),
)
