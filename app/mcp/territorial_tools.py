"""Herramientas MCP: impuesto indirecto del territorio (IVA, IGIC, IPSI), ventanilla única de la UE y bienes o
criptomonedas en el extranjero (modelos 720 y 721)."""
from __future__ import annotations

from datetime import date

from ..extensions import db
from ..fiscal import extranjero as ext
from ..fiscal import indirectos as ind
from ..models import ForeignAsset, TaxProfile
from ..security import audit
from .tools import Tool, ToolError, _abs_url, _reg

OBJ = {"type": "object", "additionalProperties": False}
_DATE = {"type": "string", "description": "AAAA-MM-DD"}


def impuesto_indirecto(user, args):
    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    tax = ind.tax_for_profile(profile)
    out = {"impuesto": tax, "comunidad_autonoma": getattr(profile, "comunidad_autonoma", None)}
    if tax == "IGIC":
        out.update({"administracion": "Agencia Tributaria Canaria", "regimen": profile.igic_regimen,
                    "pequeno_empresario": ind.is_repep(profile),
                    "tipos": {f"{k.normalize():f}": v for k, v in ind.IGIC_RATES.items()},
                    "tipo_por_defecto": float(ind.default_rate("IGIC", profile)),
                    "modelos": ["425"] if ind.is_repep(profile) else ["420", "425"],
                    "nota": "Pequeño empresario (REPEP): facturas sin IGIC con la mención «Exención franquicia "
                            "fiscal»; límite de 50.000 € de volumen de operaciones del año anterior (desde 2026).",
                    "fuentes": ["igic-texto-refundido", "atc-modelo-420", "atc-repep"]})
    elif tax == "IPSI":
        city = ind.CITIES[profile.comunidad_autonoma]
        out.update({"administracion": city["gestor"], "ciudad": city["nombre"],
                    "tipo_servicios": float(city["tipo_servicios"]), "modelo": city["modelo"] or None,
                    "plazo_4t": f"hasta el {city['jan_end']} de enero",
                    "nota": "El IPSI soportado en servicios, inmuebles y electricidad no se deduce (art. 20.3 Ley "
                            "8/1991). El 130 y la retención de tus facturas se reducen un 60 % (art. 68.4 LIRPF).",
                    "fuentes": list(city["fuentes"])})
    else:
        out.update({"administracion": "Agencia Tributaria (AEAT)", "ventanilla_unica": _oss(user.id)})
    return out


def _oss(user_id: int, year: int | None = None) -> dict:
    st = ind.oss_status(user_id, year)
    return {**{k: (float(v) if hasattr(v, "quantize") else v) for k, v in st.items()},
            "que_cuenta": "Ventas a distancia de bienes y servicios de telecomunicaciones, radiodifusión o electrónicos "
                          "(categorías 'ventas' y 'servicios_electronicos') a particulares de otros países de la UE.",
            "como_facturar": "Si 'iva_del_pais_del_cliente' es true: crea la factura con operacion='oss' (el IVA del "
                             "país del cliente se pone solo) y decláralo en el modelo 369. Si es false: IVA español.",
            "fuentes": ["ley-iva", "modelo-369-orden", "tedb-tipos-iva-ue"]}


def estado_ventanilla_unica(user, args):
    year = int(args.get("ejercicio") or date.today().year)
    return {**_oss(user.id, year),
            "tipos_generales_iva_ue": {c: float(r) for c, r in ind.EU_STANDARD_RATES.items()},
            "nota_tipos": "Tipos generales vigentes en 2026 (TEDB, Comisión Europea). Los reducidos dependen del "
                          "producto: compruébalos en " + ind.TEDB_URL}


def listar_bienes_extranjero(user, args):
    year = int(args.get("ejercicio") or date.today().year - 1)
    items = [ext.asset_dict(a, year if args.get("solo_ejercicio") else None) for a in ext.assets(user.id)]
    res = {}
    for m in ("720", "721"):
        from ..fiscal.calculators import calculate

        r = calculate(m, user.id, year, "0A")
        res[m] = {"obligado": r.box("OBLIGADO") == "SÍ",
                  "bloques": {b.code.split()[0]: b.value for b in r.boxes if b.code.endswith("DECLARA")},
                  "avisos": r.warnings[:4]}
    return {"ejercicio": year, "bienes": items, "modelos": res, "url": _abs_url("fiscal.foreign_assets",
                                                                                 ejercicio=year),
            "claves": {"tipos": ext.KINDS, "subclaves": ext.SUBKINDS, "condicion_720": ext.CONDITIONS_720,
                       "condicion_721": ext.CONDITIONS_721}}


_ASSET_MAP = {"tipo": "kind", "subclave": "subkind", "condicion": "condition", "descripcion": "description",
              "pais": "country", "entidad": "entity_name", "id_entidad": "entity_id",
              "direccion_entidad": "entity_address", "identificacion": "identifier", "fecha_alta": "acquired_on",
              "fecha_baja": "extinguished_on", "titularidad_pct": "ownership_pct", "notas": "notes"}
_VALUE_MAP = {"valor": "value", "saldo_medio_4t": "average_q4", "unidades": "units", "valor_unitario": "unit_price",
              "fuente_cotizacion": "price_source", "importe_venta": "sale_amount"}


def guardar_bien_extranjero(user, args):
    asset = None
    if args.get("id"):
        asset = ForeignAsset.query.filter_by(id=args["id"], user_id=user.id).first()
        if not asset:
            raise ToolError("No existe ningún bien con ese id.")
    data = {_ASSET_MAP[k]: ("" if v is None else str(v)) for k, v in args.items() if k in _ASSET_MAP}
    try:
        a = ext.save_asset(user.id, asset, data)
        val = args.get("valoracion")
        if val:
            year = int(val.get("ejercicio") or date.today().year - 1)
            ext.set_value(a, year, {_VALUE_MAP[k]: v for k, v in val.items() if k in _VALUE_MAP})
    except ext.AssetError as exc:
        db.session.rollback()
        raise ToolError(str(exc)) from exc
    audit("foreign_asset_saved", f"{a.kind} {a.description}", user_id=user.id)
    db.session.commit()
    return {"ok": True, "bien": ext.asset_dict(a), "modelo": ext.model_for(a.kind),
            "siguiente": f"Consulta si tienes que presentar el {ext.model_for(a.kind)} con listar_bienes_extranjero o "
                         "calcular_modelo."}


def eliminar_bien_extranjero(user, args):
    a = ForeignAsset.query.filter_by(id=args.get("id"), user_id=user.id).first()
    if not a:
        raise ToolError("No existe ningún bien con ese id.")
    name = a.description
    audit("foreign_asset_deleted", f"{a.kind} {name}", user_id=user.id)
    db.session.delete(a)
    db.session.commit()
    return {"ok": True, "eliminado": name,
            "aviso": "Si lo vendiste o cancelaste, era mejor poner la fecha de baja: ese año hay que declararlo."}


_reg(Tool("impuesto_indirecto", "Mi impuesto indirecto (IVA, IGIC o IPSI)",
          "Qué impuesto llevan tus facturas según tu territorio (IVA; IGIC en Canarias; IPSI en Ceuta y Melilla), "
          "sus tipos, el régimen (pequeño empresario del IGIC), los modelos y, en el IVA, la situación de la "
          "ventanilla única de la UE.", {**OBJ, "properties": {}}, impuesto_indirecto))
_reg(Tool("estado_ventanilla_unica", "Umbral de la ventanilla única de la UE (OSS)",
          "Ventas a distancia y servicios electrónicos a particulares de otros países de la UE del año y del anterior, "
          "si superas 10.000 € (o estás dado de alta) y por tanto llevan el IVA del país del cliente (modelo 369), y "
          "los tipos generales de IVA de cada país.",
          {**OBJ, "properties": {"ejercicio": {"type": "integer"}}}, estado_ventanilla_unica))
_reg(Tool("listar_bienes_extranjero", "Bienes y criptomonedas en el extranjero",
          "Cuentas, valores, fondos, seguros, inmuebles (720) y criptomonedas custodiadas fuera (721) con sus "
          "valoraciones, y si tienes que presentar cada modelo del ejercicio (por defecto, el último cerrado).",
          {**OBJ, "properties": {"ejercicio": {"type": "integer"},
                                 "solo_ejercicio": {"type": "boolean",
                                                    "description": "Solo la valoración de ese ejercicio"}}},
          listar_bienes_extranjero))
_reg(Tool("guardar_bien_extranjero", "Añadir o modificar un bien en el extranjero",
          "Crea (sin id) o modifica (con id) un bien en el extranjero y, opcionalmente, su valoración de un ejercicio. "
          "Cuentas: valor a 31/12 y saldo medio del 4.º trimestre. Inmuebles: valor de adquisición. Criptomonedas "
          "(tipo M): custodio obligatorio (la autocustodia no se declara), unidades, valor unitario y fuente.",
          {**OBJ, "properties": {
              "id": {"type": "integer"},
              "tipo": {"type": "string", "enum": list(ext.KINDS)},
              "subclave": {"type": "string", "description": "Subclave oficial (C: 1-5, V: 1-3, I: 0, S: 1-2, B: 1-5, "
                                                            "M: 0)"},
              "condicion": {"type": "string", "description": "720: 1 titular, 2 representante, 3 autorizado, "
                                                             "4 beneficiario, 5 usufructuario, 6 tomador, 7 poder de "
                                                             "disposición, 8 titular real. 721: T, A, B, P, R"},
              "descripcion": {"type": "string"}, "pais": {"type": "string", "description": "ISO de 2 letras"},
              "entidad": {"type": "string"}, "id_entidad": {"type": "string"},
              "direccion_entidad": {"type": "string"},
              "identificacion": {"type": "string", "description": "IBAN, ISIN, dirección del inmueble o siglas"},
              "fecha_alta": _DATE, "fecha_baja": _DATE,
              "titularidad_pct": {"type": "number", "minimum": 0.01, "maximum": 100}, "notas": {"type": "string"},
              "valoracion": {"type": "object", "additionalProperties": False, "properties": {
                  "ejercicio": {"type": "integer"}, "valor": {"type": "number", "minimum": 0},
                  "saldo_medio_4t": {"type": "number", "minimum": 0}, "unidades": {"type": "number", "minimum": 0},
                  "valor_unitario": {"type": "number", "minimum": 0}, "fuente_cotizacion": {"type": "string"},
                  "importe_venta": {"type": "number", "minimum": 0}}}}},
          guardar_bien_extranjero, write=True))
_reg(Tool("eliminar_bien_extranjero", "Eliminar un bien en el extranjero",
          "Borra un bien y sus valoraciones. Si se vendió o canceló, mejor indicar fecha_baja con "
          "guardar_bien_extranjero (hay que declararlo ese año).",
          {**OBJ, "properties": {"id": {"type": "integer"}}, "required": ["id"]}, eliminar_bien_extranjero,
          write=True, destructive=True))
