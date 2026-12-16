"""Parámetros oficiales de cotización y salario mínimo por año.

2026: Orden PJC/297/2026 (BOE 31/03/2026), RDL 3/2026 y RD 126/2026 (SMI).
2027: SMI del RD 1013/2026 y algoritmo de retenciones 2027 de la AEAT. **La orden de cotización de 2027 no se ha
publicado** (16/12/2026): hasta entonces la Seguridad Social mantiene las bases y tipos del año anterior, así que la
app aplica los de 2026 (con el MEI del 1 % previsto en la DT 43.ª LGSS) y lo avisa en cada nómina como provisional.

Cada cifra cita su fuente (``app/legal/sources.py``).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import Decimal as D

GROUPS = {
    1: "Ingenieros y licenciados. Alta dirección no incluida en el art. 1.3.c ET",
    2: "Ingenieros técnicos, peritos y ayudantes titulados",
    3: "Jefes administrativos y de taller",
    4: "Ayudantes no titulados",
    5: "Oficiales administrativos",
    6: "Subalternos",
    7: "Auxiliares administrativos",
    8: "Oficiales de primera y segunda",
    9: "Oficiales de tercera y especialistas",
    10: "Peones",
    11: "Menores de 18 años, cualquiera que sea su categoría",
}
DAILY_GROUPS = {8, 9, 10, 11}


@dataclass(frozen=True)
class Params:
    year: int
    smi_mes: D
    smi_dia: D
    smi_anual: D
    base_max_mes: D
    base_max_dia: D
    bases_min_mes: dict  # grupo → €/mes (grupos 1-7)
    base_min_dia: D  # grupos 8-11 (€/día)
    bases_min_hora: dict  # grupo → €/hora (tiempo parcial)
    tope_min_atep: D
    # tipos (empresa, trabajador) en %
    cc: tuple = (D("23.60"), D("4.70"))
    desempleo_indefinido: tuple = (D("5.50"), D("1.55"))
    desempleo_temporal: tuple = (D("6.70"), D("1.60"))
    fogasa: D = D("0.20")
    fp: tuple = (D("0.60"), D("0.10"))
    mei: tuple = (D("0.75"), D("0.15"))
    horas_extra_fm: tuple = (D("12.00"), D("2.00"))
    horas_extra: tuple = (D("23.60"), D("4.70"))
    # cotización adicional de solidaridad: (desde exceso, hasta exceso, empresa %, trabajador %)
    solidaridad: tuple = ()
    contrato_corto: D = D("33.62")  # contratos de 30 días o menos (art. 28 de la orden)
    atep_oficina: D = D("1.50")  # cuadro II, letra a): personal exclusivo de oficina (0,80 IT + 0,70 IMS)
    provisional: bool = False
    fuentes: tuple = field(default_factory=tuple)
    avisos: tuple = field(default_factory=tuple)

    def base_min_month(self, group: int, days_in_month: int) -> D:
        if group in DAILY_GROUPS:
            return (self.base_min_dia * days_in_month).quantize(D("0.01"))
        return self.bases_min_mes.get(group, self.bases_min_mes[7])

    def base_max_month(self) -> D:
        return self.base_max_mes


P2026 = Params(
    year=2026, smi_mes=D("1221.00"), smi_dia=D("40.70"), smi_anual=D("17094.00"),
    base_max_mes=D("5101.20"), base_max_dia=D("170.04"),
    bases_min_mes={1: D("1989.30"), 2: D("1649.70"), 3: D("1435.20"), 4: D("1424.40"), 5: D("1424.40"),
                   6: D("1424.40"), 7: D("1424.40")},
    base_min_dia=D("47.48"),
    bases_min_hora={1: D("11.98"), 2: D("9.94"), 3: D("8.65"), **{g: D("8.58") for g in range(4, 12)}},
    tope_min_atep=D("1424.40"),
    solidaridad=((D("0"), D("510.12"), D("0.96"), D("0.19")),
                 (D("510.12"), D("2550.60"), D("1.04"), D("0.21")),
                 (D("2550.60"), None, D("1.22"), D("0.24"))),
    fuentes=("orden-cotizacion-2026", "rdl-3-2026", "smi-2026", "lgss", "reglamento-cotizacion"),
)

P2027 = replace(
    P2026, year=2027, smi_mes=D("1286.00"), smi_dia=D("42.87"), smi_anual=D("18004.00"),
    mei=(D("0.83"), D("0.17")), provisional=True,
    fuentes=("smi-2027", "lgss", "orden-cotizacion-2026", "reglamento-cotizacion"),
    avisos=("Bases y tipos de cotización provisionales: la orden de cotización de 2027 no se ha publicado. Se "
            "aplican los de 2026 (prorrogados) y el MEI del 1 % de la DT 43.ª LGSS (reparto proporcional "
            "0,83 % empresa / 0,17 % trabajador). Revisa las nóminas cuando se publique la orden.",),
)

_BY_YEAR = {2026: P2026, 2027: P2027}


def params_for(year: int) -> Params:
    if year in _BY_YEAR:
        return _BY_YEAR[year]
    if year < min(_BY_YEAR):
        p = _BY_YEAR[min(_BY_YEAR)]
        return replace(p, year=year, provisional=True,
                       avisos=(f"No hay parámetros oficiales de {year} en la app: se usan los de {p.year}.",))
    p = _BY_YEAR[max(_BY_YEAR)]
    return replace(p, year=year, provisional=True,
                   avisos=(f"Parámetros de {year} no publicados: se aplican los de {p.year} prorrogados.",))
