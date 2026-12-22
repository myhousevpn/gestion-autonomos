"""Bienes, derechos y monedas virtuales en el extranjero: modelos 720 y 721.

Normativa:
* Disposición adicional 18.ª Ley 58/2003 (LGT) y arts. 42 bis (cuentas), 42 ter (valores, derechos, seguros y rentas),
  42 quater (monedas virtuales) y 54 bis (inmuebles) del Reglamento aprobado por el RD 1065/2007 (RGAT).
* Modelo 720: Orden HAP/72/2013 (claves y subclaves del diseño de registro). Modelo 721: Orden HFP/886/2023.
* Obligación: valor conjunto de cada bloque superior a 50.000 € a 31 de diciembre (cuentas: o saldo medio del último
  trimestre). Años siguientes: solo si el bloque crece más de 20.000 € respecto de la última declaración, y siempre
  por los bienes que dejas de tener (origen «C»). Plazo: 1 de enero a 31 de marzo del año siguiente.
* Régimen sancionador general (arts. 198 y 199 LGT, tras la STJUE C-788/19 y la Ley 5/2022): 20 € por dato o
  conjunto de datos, mínimo 300 € y máximo 20.000 €; la mitad si se presenta tarde sin requerimiento.
* Monedas virtuales: el 721 solo incluye las custodiadas por una persona o entidad que guarda las claves privadas
  (no las de autocustodia). No se declaran en el 720.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from ..models import ForeignAsset, TaxFiling, money
from .calculators import ZERO, CalcResult

D = Decimal
THRESHOLD = D("50000")
INCREASE = D("20000")

KINDS = {
    "C": "Cuenta en una entidad financiera del extranjero",
    "V": "Valores, acciones o participaciones (no IIC) o bienes aportados a un trust",
    "I": "Acciones o participaciones en instituciones de inversión colectiva (fondos)",
    "S": "Seguro de vida o invalidez, o renta temporal o vitalicia",
    "B": "Inmueble o derecho sobre un inmueble",
    "M": "Moneda virtual custodiada por una entidad (exchange o custodio)",
}
SUBKINDS = {
    "C": {"1": "Cuenta corriente", "2": "Cuenta de ahorro", "3": "Imposición a plazo", "4": "Cuenta de crédito",
          "5": "Otras cuentas"},
    "V": {"1": "Participación en el capital o fondos propios de una entidad", "2": "Cesión a terceros de capitales "
          "propios (bonos, obligaciones…)", "3": "Bienes aportados para su gestión a un instrumento jurídico (trust…)"},
    "I": {"0": "Acciones o participaciones en IIC"},
    "S": {"1": "Seguro de vida o invalidez", "2": "Renta temporal o vitalicia"},
    "B": {"1": "Titularidad del inmueble", "2": "Derecho real de uso o disfrute", "3": "Nuda propiedad",
          "4": "Multipropiedad o aprovechamiento por turno", "5": "Otros derechos reales"},
    "M": {"0": "Moneda virtual"},
}
CONDITIONS_720 = {"1": "Titular", "2": "Representante", "3": "Autorizado", "4": "Beneficiario", "5": "Usufructuario",
                  "6": "Tomador", "7": "Con poder de disposición", "8": "Otras formas de titularidad real"}
CONDITIONS_721 = {"T": "Titular", "A": "Autorizado", "B": "Beneficiario", "P": "Con poder de disposición",
                  "R": "Otras formas de titularidad real"}
# Bloques de información: cada uno tiene su umbral y su obligación (arts. 42 bis, 42 ter, 54 bis y 42 quater RGAT)
BLOCKS = {"720": {"C": ("C",), "VIS": ("V", "I", "S"), "B": ("B",)}, "721": {"M": ("M",)}}
BLOCK_NAMES = {"C": "Cuentas en el extranjero (art. 42 bis RGAT)",
               "VIS": "Valores, fondos, seguros y rentas (art. 42 ter RGAT)",
               "B": "Inmuebles y derechos sobre inmuebles (art. 54 bis RGAT)",
               "M": "Monedas virtuales custodiadas en el extranjero (art. 42 quater RGAT)"}
VALUE_HELP = {
    "C": "Saldo a 31 de diciembre (o a la fecha de cancelación) y saldo medio del último trimestre.",
    "V": "Valor a 31 de diciembre: cotización si cotiza; si no, valor teórico del último balance.",
    "I": "Valor liquidativo a 31 de diciembre.",
    "S": "Seguros: valor de rescate a 31 de diciembre. Rentas: valor de capitalización.",
    "B": "Titularidad: valor de adquisición (con impuestos). Otros derechos: valor según el Impuesto sobre el "
         "Patrimonio a 31 de diciembre.",
    "M": "Número de monedas a 31 de diciembre y su valor unitario en euros (cotización de una plataforma).",
}


def model_for(kind: str) -> str:
    return "721" if kind == "M" else "720"


def assets(user_id: int, model: str | None = None) -> list[ForeignAsset]:
    q = ForeignAsset.query.filter_by(user_id=user_id)
    rows = q.order_by(ForeignAsset.kind, ForeignAsset.description).all()
    return [a for a in rows if model is None or model_for(a.kind) == model]


def _held_in(a: ForeignAsset, year: int) -> bool:
    """¿Se tuvo en algún momento del año?"""
    if a.acquired_on and a.acquired_on > date(year, 12, 31):
        return False
    if a.extinguished_on and a.extinguished_on < date(year, 1, 1):
        return False
    return True


def _last_declared(user_id: int, model: str, year: int, block: str) -> tuple[int, dict] | None:
    """Última declaración presentada (año anterior a ``year``) en la que se declaró el bloque."""
    rows = TaxFiling.query.filter(TaxFiling.user_id == user_id, TaxFiling.model == model,
                                  TaxFiling.year < year, TaxFiling.status == "presentado") \
        .order_by(TaxFiling.year.desc()).all()
    for f in rows:
        try:
            data = json.loads(f.data_json or "{}")
        except ValueError:
            continue
        boxes = {b["code"]: b["value"] for b in data.get("boxes", [])}
        if str(boxes.get(f"{block} DECLARA", "")).upper() in {"SÍ", "SI"}:
            return f.year, {k: D(str(v)) for k, v in boxes.items()
                            if k in {f"{block} 31DIC", f"{block} MEDIO"}}
    return None


def _declared_ids(user_id: int, model: str, year: int) -> set[int]:
    """Bienes incluidos en declaraciones presentadas de años anteriores (para el origen «M» o «C»)."""
    out: set[int] = set()
    for f in TaxFiling.query.filter(TaxFiling.user_id == user_id, TaxFiling.model == model, TaxFiling.year < year,
                                    TaxFiling.status == "presentado").all():
        try:
            data = json.loads(f.data_json or "{}")
        except ValueError:
            continue
        for t in data.get("tables", []):
            for row in t.get("rows", []):
                if row.get("incluido") == "Sí" and row.get("id"):
                    out.add(int(row["id"]))
    return out


def calc(user_id: int, year: int, model: str, inputs: dict | None = None) -> CalcResult:
    r = CalcResult(model, year, "0A", inputs=dict(inputs or {}))
    r.official_codes = False
    r.result_type = "informativa"
    items = [a for a in assets(user_id, model) if _held_in(a, year)]
    declared_before = _declared_ids(user_id, model, year)
    must = []
    rows = []
    for block, kinds in BLOCKS[model].items():
        name = BLOCK_NAMES[block]
        block_items = [a for a in items if a.kind in kinds]
        tot31 = ZERO
        totq4 = ZERO
        for a in block_items:
            v = a.value_for(year)
            tot31 += D(v.value) if v else ZERO
            totq4 += D(v.average_q4 or 0) if v and a.kind == "C" else ZERO
        r.add(f"{block} 31DIC", f"{name}: valor conjunto a 31 de diciembre", tot31, name)
        if block == "C":
            r.add(f"{block} MEDIO", f"{name}: saldo medio conjunto del último trimestre", totq4, name)
        last = _last_declared(user_id, model, year, block)
        extinguished = [a for a in block_items if a.extinguished_on and a.extinguished_on.year == year
                        and (a.id in declared_before or last is not None)]
        if last is None:
            obliged = tot31 > THRESHOLD or totq4 > THRESHOLD
            why = (f"supera {THRESHOLD:,.0f} €".replace(",", ".") if obliged else
                   f"no supera {THRESHOLD:,.0f} €".replace(",", "."))
        else:
            ly, lv = last
            inc31 = tot31 - lv.get(f"{block} 31DIC", ZERO)
            incq4 = totq4 - lv.get(f"{block} MEDIO", ZERO)
            obliged = inc31 > INCREASE or (block == "C" and incq4 > INCREASE)
            why = (f"ha crecido más de {INCREASE:,.0f} € desde la declaración de {ly}".replace(",", ".") if obliged
                   else f"no ha crecido más de {INCREASE:,.0f} € desde la declaración de {ly}".replace(",", "."))
        only_extinctions = not obliged and bool(extinguished)
        r.add(f"{block} DECLARA", f"{name}: ¿hay que declararlo?", "SÍ" if obliged else
              ("SOLO BAJAS" if only_extinctions else "NO"), name, kind="text")
        if obliged:
            must.append(f"{name}: el bloque {why}.")
        elif only_extinctions:
            must.append(f"{name}: hay que declarar los bienes que dejaste de tener en {year} (origen «C»), aunque el "
                        f"bloque {why}.")
        for a in block_items:
            v = a.value_for(year)
            included = obliged or a in extinguished
            if a.extinguished_on and a.extinguished_on.year == year:
                origin = "C"
            elif a.id in declared_before:
                origin = "M"
            else:
                origin = "A"
            row = {"id": a.id, "bloque": block, "clave": a.kind, "subclave": a.subkind,
                   "condicion": (CONDITIONS_721 if model == "721" else CONDITIONS_720).get(a.condition, a.condition),
                   "descripcion": a.description, "pais": a.country, "entidad": a.entity_name or "",
                   "identificacion": a.identifier or "", "origen": origin,
                   "valor": money(D(v.value)) if v else ZERO,
                   "incluido": "Sí" if included else "No"}
            if model == "720":
                row["saldo_medio"] = money(D(v.average_q4)) if v and v.average_q4 is not None and a.kind == "C" else ""
                row["titularidad"] = f"{D(a.ownership_pct).normalize():f} %"
            else:
                row["unidades"] = f"{D(v.units).normalize():f}" if v and v.units is not None else ""
                row["cotizacion"] = v.price_source if v else ""
            if v is None:
                r.warnings.append(f"Falta la valoración de {year} de «{a.description}»: añádela para calcular bien la "
                                  "obligación.")
            rows.append(row)
    cols = ["Clave", "Descripción", "País", "Entidad", "Identificación", "Origen", "Valor (€)"]
    keys = ["clave", "descripcion", "pais", "entidad", "identificacion", "origen", "valor"]
    if model == "720":
        cols += ["Saldo medio 4T", "% titularidad", "Se declara"]
        keys += ["saldo_medio", "titularidad", "incluido"]
    else:
        cols += ["Unidades", "Fuente de la cotización", "Se declara"]
        keys += ["unidades", "cotizacion", "incluido"]
    r.tables.append({"title": "Bienes y derechos" if model == "720" else "Monedas virtuales", "columns": cols,
                     "keys": keys, "rows": rows})
    r.add("OBLIGADO", f"¿Tienes que presentar el modelo {model} del {year}?", "SÍ" if must else "NO", "Resultado",
          kind="text")
    r.warnings += must
    if not items:
        r.warnings.append(f"No has registrado {'bienes' if model == '720' else 'monedas virtuales'} en el extranjero "
                          f"para {year}. Si los tienes, añádelos en «Bienes en el extranjero».")
    elif not must:
        r.warnings.append(f"Con los datos registrados no tienes que presentar el modelo {model} del {year}.")
    r.warnings.append("Plazo: del 1 de enero al 31 de marzo del año siguiente, solo por internet en la Sede de la AEAT "
                      "(formulario web). Sanciones si no se presenta (arts. 198 y 199 LGT): 20 € por dato, mínimo "
                      "300 € y máximo 20.000 €; la mitad si se presenta tarde sin requerimiento.")
    if model == "721":
        r.warnings.append("Solo se declaran las monedas custodiadas por una entidad que guarda tus claves privadas "
                          "(exchanges y custodios extranjeros). Las de autocustodia (tu propio monedero) no van al 721.")
    else:
        r.warnings.append("Las monedas virtuales no se declaran en el 720: van en el 721. Si llevas tu contabilidad "
                          "conforme al Código de Comercio y en ella constan los bienes identificados, puede que no "
                          "tengas que declararlos (arts. 42 bis.4 y 54 bis.3 RGAT).")
    r.summary = (f"Obligado a presentar el {model}" if must else f"Sin obligación de presentar el {model}")
    return r


def summary(user_id: int, year: int | None = None) -> dict:
    """Situación de los modelos 720 y 721 del último ejercicio cerrado (el que se presenta de enero a marzo)."""
    year = year or date.today().year - 1
    out = {"ejercicio": year, "modelos": {}}
    for model in ("720", "721"):
        if not assets(user_id, model):
            continue
        res = calc(user_id, year, model)
        out["modelos"][model] = {"obligado": res.box("OBLIGADO") == "SÍ", "motivos": [w for w in res.warnings][:3]}
    return out


# ---------------------------------------------------------------------------
# Alta, edición y valoraciones (web y MCP)
# ---------------------------------------------------------------------------
class AssetError(ValueError):
    pass


def _dec(v, field: str, required: bool = False, euros: bool = False) -> Decimal | None:
    """``euros``: importe con punto de miles («80.000»); en monedas y cotizaciones el punto es decimal."""
    from ..utils import parse_amount, parse_decimal

    if v is None or str(v).strip() == "":
        if required:
            raise AssetError(f"Indica {field}.")
        return None
    d = parse_amount(v) if euros else parse_decimal(v, None)
    if d is None:
        raise AssetError(f"{field.capitalize()} no es un número válido.")
    if d < 0:
        raise AssetError(f"{field.capitalize()} no puede ser negativo.")
    return d


def save_asset(user_id: int, asset: ForeignAsset | None, data: dict) -> ForeignAsset:
    """Crea o actualiza un bien. ``data`` usa los nombres del formulario (kind, subkind, condition…)."""
    from ..extensions import db
    from ..utils import parse_date

    kind = (data.get("kind") or (asset.kind if asset else "")).upper()
    if kind not in KINDS:
        raise AssetError("Elige qué tipo de bien es (cuenta, valores, fondos, seguro, inmueble o moneda virtual).")
    subkind = str(data.get("subkind") or (asset.subkind if asset and asset.kind == kind else "") or
                  next(iter(SUBKINDS[kind])))
    if subkind not in SUBKINDS[kind]:
        raise AssetError("La subclave no corresponde a ese tipo de bien.")
    conds = CONDITIONS_721 if kind == "M" else CONDITIONS_720
    condition = str(data.get("condition") or (asset.condition if asset and model_for(asset.kind) == model_for(kind)
                                              else "") or next(iter(conds)))
    if condition not in conds:
        raise AssetError("La condición del declarante no es válida para este tipo de bien.")
    description = (data.get("description") or (asset.description if asset else "") or "").strip()
    if not description:
        raise AssetError("Escribe una descripción (p. ej. «Cuenta en N26» o «Apartamento en Lisboa»).")
    country = (data.get("country") or (asset.country if asset else "") or "").strip().upper()[:2]
    if len(country) != 2 or not country.isalpha():
        raise AssetError("Indica el país con su código de dos letras (p. ej. DE, PT, US).")
    if country == "ES" and kind != "M":
        raise AssetError("El 720 es para bienes situados fuera de España.")
    entity = (data.get("entity_name") or (asset.entity_name if asset else "") or "").strip()[:120] or None
    if kind == "M" and not entity:
        raise AssetError("Indica el exchange o custodio que guarda tus claves: las monedas en autocustodia no se "
                         "declaran en el 721.")
    if kind in {"C", "V", "I", "S"} and not entity:
        raise AssetError("Indica la entidad (banco, bróker, gestora o aseguradora) donde está el bien.")
    a = asset or ForeignAsset(user_id=user_id)
    a.kind, a.subkind, a.condition, a.description, a.country = kind, subkind, condition, description[:255], country
    a.entity_name = entity
    for f, n in (("entity_id", 40), ("entity_address", 255), ("identifier", 64)):
        if f in data:
            setattr(a, f, (data.get(f) or "").strip()[:n] or None)
    if kind == "C" and not a.identifier:
        raise AssetError("Indica el IBAN o el número de la cuenta.")
    if "acquired_on" in data:
        a.acquired_on = parse_date(data.get("acquired_on"))
    if "extinguished_on" in data:
        a.extinguished_on = parse_date(data.get("extinguished_on"))
    if a.acquired_on and a.extinguished_on and a.extinguished_on < a.acquired_on:
        raise AssetError("La fecha de baja no puede ser anterior a la de alta.")
    if "ownership_pct" in data and str(data.get("ownership_pct") or "").strip():
        pct = _dec(data.get("ownership_pct"), "el porcentaje de titularidad")
        if pct is None or pct <= 0 or pct > 100:
            raise AssetError("El porcentaje de titularidad va de 0,01 a 100.")
        a.ownership_pct = pct
    if "notes" in data:
        a.notes = (data.get("notes") or "").strip() or None
    if not asset:
        db.session.add(a)
    db.session.flush()
    return a


def set_value(asset: ForeignAsset, year: int, data: dict):
    """Guarda la valoración de un ejercicio (crea o sustituye)."""
    from ..extensions import db
    from ..models import ForeignAssetValue

    if year < 2012 or year > date.today().year:
        raise AssetError("El ejercicio de la valoración no es válido.")
    v = asset.value_for(year) or ForeignAssetValue(asset_id=asset.id, year=year)
    if asset.kind == "M":
        units = _dec(data.get("units"), "el número de monedas", required=True)
        price = _dec(data.get("unit_price"), "el valor unitario en euros", required=True)
        v.units, v.unit_price = units, price
        v.price_source = (data.get("price_source") or "").strip()[:50] or None
        if not v.price_source:
            raise AssetError("Indica de dónde sacas la cotización (p. ej. CoinMarketCap o el propio exchange).")
        v.value = money(units * price)
    else:
        v.value = _dec(data.get("value"), "el valor a 31 de diciembre", required=True, euros=True)
        v.average_q4 = _dec(data.get("average_q4"), "el saldo medio del último trimestre",
                            required=asset.kind == "C", euros=True)
        v.sale_amount = _dec(data.get("sale_amount"), "el importe de la venta", euros=True)
    if v.id is None:
        asset.values.append(v)
        db.session.add(v)
    db.session.flush()
    return v


def asset_dict(a: ForeignAsset, year: int | None = None) -> dict:
    out = {"id": a.id, "modelo": model_for(a.kind), "clave": a.kind, "tipo": KINDS[a.kind],
           "subclave": a.subkind, "subtipo": SUBKINDS[a.kind].get(a.subkind),
           "condicion": a.condition, "condicion_texto": (CONDITIONS_721 if a.kind == "M" else CONDITIONS_720)
           .get(a.condition), "descripcion": a.description, "pais": a.country, "entidad": a.entity_name,
           "id_entidad": a.entity_id, "direccion_entidad": a.entity_address, "identificacion": a.identifier,
           "fecha_alta": a.acquired_on.isoformat() if a.acquired_on else None,
           "fecha_baja": a.extinguished_on.isoformat() if a.extinguished_on else None,
           "titularidad_pct": float(a.ownership_pct), "notas": a.notes,
           "valoraciones": [{"ejercicio": v.year, "valor": float(v.value),
                             "saldo_medio_4t": float(v.average_q4) if v.average_q4 is not None else None,
                             "unidades": float(v.units) if v.units is not None else None,
                             "valor_unitario": float(v.unit_price) if v.unit_price is not None else None,
                             "fuente_cotizacion": v.price_source,
                             "importe_venta": float(v.sale_amount) if v.sale_amount is not None else None}
                            for v in a.values if year is None or v.year == year]}
    return out
