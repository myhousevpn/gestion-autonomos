"""Herramientas MCP de contabilidad (PGC de pymes) y de trámites con sus enlaces oficiales.

Usan las mismas funciones que las pantallas (``accounting.engine``, ``accounting.reports``, ``fiscal.tramites``):
lo que hace el asistente es exactamente lo que haría el usuario en la web.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..accounting import engine, exports, pgc, reports
from ..extensions import db
from ..fiscal import tramites
from ..models import JournalEntry, TaxProfile, User
from ..security import audit
from ..utils import parse_date
from .billing_tools import _b64, _r, _w
from .tools import _DATE, ToolError, _abs_url

_YEAR = {"type": "integer", "description": "Ejercicio (año). Por defecto, el actual"}


def _f(v) -> float:
    return float(v or 0)


def _year(args) -> int:
    return int(args.get("ejercicio") or date.today().year)


def _profile(user: User):
    return TaxProfile.query.filter_by(user_id=user.id).first()


def _err(fn):
    def wrapper(user, args):
        try:
            return fn(user, args)
        except engine.AccountingError as exc:
            db.session.rollback()
            raise ToolError(str(exc)) from exc
    wrapper.__name__ = fn.__name__
    return wrapper


def _sync(user: User, year: int) -> engine.SyncReport:
    rep = engine.sync(user.id, year)
    db.session.commit()
    return rep


def _rows(rows):
    return [{"casilla_200": r["casilla"], "partida": r["partida"], "nivel": r["nivel"], "importe": _f(r["importe"]),
             **({"anterior": _f(r["anterior"])} if "anterior" in r else {}),
             "cuentas": [{"cuenta": c["cuenta"], "nombre": c["nombre"], "importe": _f(c["importe"])}
                         for c in r.get("cuentas", [])]}
            for r in rows if r["importe"] or r["es_total"]]


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------
@_err
def contabilidad_resumen(user: User, args: dict) -> dict:
    year = _year(args)
    rep = _sync(user, year)
    st = reports.income_statement(user.id, year, compare=False)
    bs = reports.balance_sheet(user.id, year)
    cash = sum((r["importe"] for r in bs["activo"] if r["clave"] == "EFE"), Decimal(0))
    checks = reports.reconciliation(user.id, year)
    vat_done = [q for q in range(1, 5) if JournalEntry.query.filter_by(user_id=user.id,
                                                                         source=f"iva:{year}:{q}").first()]
    return {
        "ejercicio": year, "cerrado": engine.is_closed(user.id, year),
        "explicacion": "Contabilidad por partida doble con el Plan General Contable de pymes. Las facturas, los "
                       "cobros y pagos marcados y los pagos de modelos presentados se apuntan solos. Lo demás "
                       "(nóminas, préstamos, capital…) se apunta con plantillas o asientos libres.",
        "asientos_automaticos_actualizados": rep.as_dict(),
        "cifra_negocios_00255": _f(st["cifra_negocios"]),
        "resultado_antes_impuestos_00325": _f(st["resultado_antes_impuestos"]),
        "resultado_ejercicio_00500": _f(st["resultado"]),
        "tesoreria_57": _f(cash), "total_activo": _f(bs["total_activo"]), "balance_cuadra": bs["cuadra"],
        "pasos": [
            {"paso": "Facturas, cobros y pagos", "hecho": True},
            {"paso": "Liquidación del IVA por trimestre", "hecho_trimestres": vat_done},
            {"paso": "Amortización", "hecho": bool(JournalEntry.query.filter_by(user_id=user.id,
                                                                              source=f"amort:{year}").first())},
            {"paso": "Impuesto sobre Sociedades", "hecho": bool(JournalEntry.query.filter_by(
                user_id=user.id, source=f"is:{year}").first())},
            {"paso": "Cierre del ejercicio", "hecho": engine.is_closed(user.id, year)}],
        "cuadre": [{"ok": c["ok"], "nivel": c["nivel"], "comprobacion": c["titulo"], "detalle": c["detalle"]}
                   for c in checks],
        "url": _abs_url("accounting.index", ejercicio=year),
    }


def plan_de_cuentas(user: User, args: dict) -> dict:
    q = (args.get("buscar") or "").strip().lower()
    grupo = pgc.normalize(args.get("grupo"))
    custom = engine.custom_accounts(user.id)
    items = [{"cuenta": c, "nombre": n, "propia": False, "se_puede_apuntar": pgc.is_postable(c)}
             for c, n in pgc.ACCOUNTS.items()]
    items += [{"cuenta": c, "nombre": n, "propia": True, "se_puede_apuntar": True} for c, n in custom.items()]
    if grupo:
        items = [i for i in items if i["cuenta"].startswith(grupo)]
    if q:
        items = [i for i in items if q in i["cuenta"] or q in i["nombre"].lower()]
    items.sort(key=lambda i: i["cuenta"])
    limit = min(int(args.get("limite") or 200), 500)
    return {"grupos": [{"grupo": g, "nombre": pgc.GROUPS[g], "para_que_sirve": pgc.GROUP_HELP[g]} for g in pgc.GROUPS],
            "cuentas": items[:limit], "total": len(items),
            "reglas": "Solo se apunta en cuentas de 3 o más dígitos. Las subcuentas (4 o más dígitos) empiezan por una "
                      "cuenta del PGC: 5720001 = segundo banco. Los clientes y proveedores tienen subcuenta propia "
                      "automática: 430 + 5 cifras (cliente), 400/410/523 + 5 cifras (proveedor o acreedor)."}


@_err
def listar_asientos(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    rows = reports.journal(user.id, year, parse_date(args.get("desde")), parse_date(args.get("hasta")),
                           pgc.normalize(args.get("cuenta")), args.get("buscar") or "", args.get("tipo") or "")
    offset, limit = int(args.get("desde_n") or 0), min(int(args.get("limite") or 50), 200)
    return {"ejercicio": year, "total": len(rows), "asientos": rows[offset: offset + limit],
            "tipos": engine.KIND_LABELS, "url": _abs_url("accounting.entries", ejercicio=year)}


def _own_entry(user: User, entry_id) -> JournalEntry:
    e = db.session.get(JournalEntry, int(entry_id or 0))
    if not e or e.user_id != user.id:
        raise ToolError("No existe ese asiento.")
    return e


def obtener_asiento(user: User, args: dict) -> dict:
    e = _own_entry(user, args.get("id"))
    return engine.entry_dict(e, engine.numbering(user.id, e.year).get(e.id))


@_err
def libro_mayor(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    m = reports.ledger(user.id, year, args.get("cuenta") or "")
    return {"cuenta": m["cuenta"], "nombre": m["nombre"], "ejercicio": year, "saldo_inicial": _f(m["saldo_inicial"]),
            "movimientos": [{"fecha": mv["fecha"].isoformat(), "asiento": mv["asiento"], "concepto": mv["concepto"],
                             "cuenta": mv["cuenta"], "debe": _f(mv["debe"]), "haber": _f(mv["haber"]),
                             "saldo": _f(mv["saldo"])} for mv in m["movimientos"]],
            "total_debe": _f(m["total_debe"]), "total_haber": _f(m["total_haber"]), "saldo_final": _f(m["saldo_final"]),
            "como_leer_el_saldo": "Saldo positivo = deudor (lo que se tiene o se ha gastado); negativo = acreedor (lo "
                                  "que se debe o se ha ingresado)."}


@_err
def balance_sumas_y_saldos(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    tb = reports.trial_balance(user.id, year, level=int(args.get("nivel") or 0))
    t = tb["totales"]
    return {"ejercicio": year, "cuadra": tb["cuadra"],
            "filas": [{"cuenta": r["cuenta"], "nombre": r["nombre"], "debe": _f(r["debe"]), "haber": _f(r["haber"]),
                       "saldo_deudor": _f(r["saldo_deudor"]), "saldo_acreedor": _f(r["saldo_acreedor"])}
                      for r in tb["filas"]],
            "totales": {k: _f(v) for k, v in t.items()}}


@_err
def balance_de_situacion(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    bs = reports.balance_sheet(user.id, year)
    return {"ejercicio": year, "modelo": "Balance de pymes (RD 1515/2007) con las casillas de las páginas 3 a 6 del "
                                         "modelo 200",
            "activo": _rows(bs["activo"]), "patrimonio_neto_y_pasivo": _rows(bs["pasivo"]),
            "total_activo": _f(bs["total_activo"]), "total_patrimonio_neto_y_pasivo": _f(bs["total_pasivo"]),
            "cuadra": bs["cuadra"], "url": _abs_url("accounting.balance", ejercicio=year)}


@_err
def cuenta_perdidas_ganancias(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    st = reports.income_statement(user.id, year)
    return {"ejercicio": year, "modelo": "Pérdidas y ganancias de pymes con las casillas de las páginas 7 y 8 del 200",
            "partidas": _rows(st["filas"]), "resultado_antes_impuestos_00325": _f(st["resultado_antes_impuestos"]),
            "impuesto_00326": _f(st["impuesto"]), "resultado_00500": _f(st["resultado"]),
            "url": _abs_url("accounting.pyg", ejercicio=year)}


@_err
def cuadre_contable(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    return {"ejercicio": year, "comprobaciones": [
        {"ok": c["ok"], "nivel": c["nivel"], "comprobacion": c["titulo"], "detalle": c["detalle"]}
        for c in reports.reconciliation(user.id, year)]}


def plantillas_asiento(user: User, args: dict) -> dict:
    return {"plantillas": [{"plantilla": t.key, "titulo": t.title, "cuando_usarla": t.help,
                            "datos": [{"campo": n, "que_es": label} for n, label in t.fields]}
                           for t in engine.templates_for(_profile(user))],
            "consejo": "Si no hay plantilla para lo que ha pasado, usa crear_asiento con las cuentas del plan."}


@_err
def descargar_libro_contable(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    p = _profile(user)
    company = (p.nombre_fiscal if p and p.nombre_fiscal else user.name) + (f" · NIF {p.nif}" if p and p.nif else "")
    try:
        data, name, mime = exports.export(user.id, args["libro"], year, args.get("formato") or "xlsx", company,
                                          pgc.normalize(args.get("cuenta")))
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return _b64(data, name, mime)


def tramites_con_enlaces(user: User, args: dict) -> dict:
    return tramites.as_dict(_profile(user), _abs_url)


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------
def _lines(args) -> list[dict]:
    lines = args.get("apuntes") or []
    if not isinstance(lines, list):
        raise ToolError("'apuntes' es una lista.")
    return lines


@_err
def crear_asiento(user: User, args: dict) -> dict:
    when = parse_date(args.get("fecha"))
    if not when:
        raise ToolError("Indica la fecha (AAAA-MM-DD).")
    e = engine.post(user.id, when, args.get("concepto", ""), _lines(args), document_ref=args.get("documento"))
    audit("asiento_creado", engine.audit_json(e), user_id=user.id)
    db.session.commit()
    return {"ok": True, "asiento": engine.entry_dict(e, engine.numbering(user.id, e.year).get(e.id))}


@_err
def editar_asiento(user: User, args: dict) -> dict:
    e = _own_entry(user, args.get("id"))
    if e.kind in engine.AUTO_KINDS:
        raise ToolError("Ese asiento lo hace la app desde su origen (factura, cobro, modelo, cierre…): cambia el "
                        "origen o rehaz la operación.")
    when = parse_date(args.get("fecha")) or e.date
    lines = _lines(args) if "apuntes" in args else [
        {"cuenta": ln.account, "debe": ln.debit, "haber": ln.credit, "descripcion": ln.description or "",
         "no_deducible": ln.nondeductible} for ln in e.lines]
    engine.post(user.id, when, args.get("concepto") or e.concept, lines, kind=e.kind,
                document_ref=args.get("documento", e.document_ref), entry=e)
    audit("asiento_modificado", engine.audit_json(e), user_id=user.id)
    db.session.commit()
    return {"ok": True, "asiento": engine.entry_dict(e, engine.numbering(user.id, e.year).get(e.id))}


@_err
def eliminar_asiento(user: User, args: dict) -> dict:
    e = _own_entry(user, args.get("id"))
    info = engine.audit_json(e)
    engine.delete_entry(e)
    audit("asiento_eliminado", info, user_id=user.id)
    db.session.commit()
    return {"ok": True}


@_err
def usar_plantilla(user: User, args: dict) -> dict:
    when = parse_date(args.get("fecha"))
    if not when:
        raise ToolError("Indica la fecha (AAAA-MM-DD).")
    e = engine.post_template(user.id, args.get("plantilla", ""), when, args.get("datos") or {}, args.get("concepto"))
    audit("asiento_creado", engine.audit_json(e), user_id=user.id)
    db.session.commit()
    return {"ok": True, "asiento": engine.entry_dict(e, engine.numbering(user.id, e.year).get(e.id))}


@_err
def guardar_subcuenta(user: User, args: dict) -> dict:
    acc = engine.save_account(user.id, args.get("cuenta"), args.get("nombre"))
    db.session.commit()
    return {"ok": True, "cuenta": acc.code, "nombre": acc.name}


@_err
def eliminar_subcuenta(user: User, args: dict) -> dict:
    engine.delete_account(user.id, args.get("cuenta"))
    db.session.commit()
    return {"ok": True}


@_err
def actualizar_asientos_automaticos(user: User, args: dict) -> dict:
    return {"ok": True, **_sync(user, _year(args)).as_dict()}


@_err
def liquidar_iva_trimestre(user: User, args: dict) -> dict:
    year, q = _year(args), int(args.get("trimestre") or 0)
    pv = engine.vat_settlement_preview(user.id, year, q) if q in {1, 2, 3, 4} else None
    e = engine.post_vat_settlement(user.id, year, q)
    db.session.commit()
    return {"ok": True, "hecho": e is not None, "resumen": {k: (_f(v) if isinstance(v, Decimal) else str(v))
                                                           for k, v in (pv or {}).items()},
            "asiento": engine.entry_dict(e) if e else None}


@_err
def amortizaciones(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    rates = args.get("porcentajes") or {}
    rows = engine.depreciation_preview(user.id, year, rates)
    out = {"ejercicio": year, "bienes": [{"cuenta": r["cuenta"], "nombre": r["nombre"], "alta": r["fecha_alta"].isoformat(),
                                          "concepto": r["concepto"], "coste": _f(r["coste"]),
                                          "porcentaje_anual": _f(r["porcentaje"]),
                                          "amortizado_antes": _f(r["amortizado_antes"]),
                                          "dotacion_este_ano": _f(r["dotacion"])} for r in rows],
           "nota": "Método lineal con los coeficientes máximos de la tabla del art. 12.1.a) LIS, proporcional a los "
                   "días desde el alta. Pasa contabilizar=true para apuntarla."}
    if args.get("contabilizar"):
        e = engine.post_depreciation(user.id, year, rates)
        db.session.commit()
        out["asiento"] = engine.entry_dict(e) if e else None
    return out


@_err
def contabilizar_impuesto_sociedades(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    pv = engine.corporate_tax_preview(user.id, year)
    e = engine.post_corporate_tax(user.id, year)
    db.session.commit()
    return {"ok": True, "calculo": {k: (_f(v) if isinstance(v, Decimal) else str(v)) for k, v in pv.items()},
            "asiento": engine.entry_dict(e) if e else None}


@_err
def cerrar_ejercicio(user: User, args: dict) -> dict:
    year = _year(args)
    _sync(user, year)
    res = engine.close_year(user.id, year)
    audit("ejercicio_cerrado", str(year), user_id=user.id)
    db.session.commit()
    return {"ok": True, "ejercicio": year, "resultado": _f(res["resultado"]),
            "hecho": ["Regularización (grupos 6 y 7 contra la 129)", "Asiento de cierre",
                      f"Asiento de apertura de {year + 1}"]}


@_err
def reabrir_ejercicio(user: User, args: dict) -> dict:
    year = _year(args)
    engine.reopen_year(user.id, year)
    audit("ejercicio_reabierto", str(year), user_id=user.id)
    db.session.commit()
    return {"ok": True, "ejercicio": year}


_LINE = {"type": "object", "properties": {
    "cuenta": {"type": "string", "description": "Cuenta del PGC de 3 o más dígitos (572, 629, 43000012…)"},
    "debe": {"type": "number", "minimum": 0}, "haber": {"type": "number", "minimum": 0},
    "descripcion": {"type": "string"},
    "no_deducible": {"type": "boolean", "description": "Gasto no deducible en el Impuesto sobre Sociedades"}},
    "required": ["cuenta"], "additionalProperties": False}

_r("contabilidad_resumen", "Resumen de la contabilidad",
   "Estado de la contabilidad del año: cifra de negocios, resultado, tesorería, si el balance cuadra, pasos del "
   "año (IVA, amortización, impuesto, cierre) y el cuadre con los modelos de la AEAT. Actualiza antes los asientos "
   "automáticos de facturas, cobros y pagos.", {"ejercicio": _YEAR}, contabilidad_resumen)
_r("plan_de_cuentas", "Plan de cuentas (PGC de pymes)",
   "Cuentas del Plan General de Contabilidad de pymes y subcuentas propias, con una explicación sencilla de cada "
   "grupo. Filtra por grupo o texto.", {"grupo": {"type": "string", "description": "1 a 7, o un prefijo (62, 57…)"},
                                        "buscar": {"type": "string"}, "limite": {"type": "integer"}},
   plan_de_cuentas)
_r("listar_asientos", "Listar asientos del libro diario",
   "Asientos del ejercicio en orden cronológico con su número, apuntes (cuenta, Debe, Haber) y si son automáticos.",
   {"ejercicio": _YEAR, "desde": _DATE, "hasta": _DATE, "cuenta": {"type": "string"}, "buscar": {"type": "string"},
    "tipo": {"type": "string", "enum": list(engine.KIND_LABELS)}, "desde_n": {"type": "integer"},
    "limite": {"type": "integer"}}, listar_asientos)
_r("obtener_asiento", "Ver un asiento", "Detalle de un asiento.", {"id": {"type": "integer"}}, obtener_asiento,
   ["id"])
_r("libro_mayor", "Libro mayor de una cuenta",
   "Movimientos de una cuenta (o de todas las que empiezan por ese número) con saldo inicial y acumulado.",
   {"cuenta": {"type": "string"}, "ejercicio": _YEAR}, libro_mayor, ["cuenta"])
_r("balance_sumas_y_saldos", "Balance de sumas y saldos",
   "Balance de comprobación: sumas del Debe y del Haber y saldos por cuenta. nivel 0 = subcuentas, 3 = cuentas, "
   "2 = subgrupos, 1 = grupos.", {"ejercicio": _YEAR, "nivel": {"type": "integer", "enum": [0, 1, 2, 3]}},
   balance_sumas_y_saldos)
_r("balance_de_situacion", "Balance de situación (pymes, con casillas del 200)",
   "Activo, patrimonio neto y pasivo a 31 de diciembre según el modelo de pymes, con la casilla del modelo 200 de "
   "cada partida y las cuentas que la forman.", {"ejercicio": _YEAR}, balance_de_situacion)
_r("cuenta_perdidas_ganancias", "Cuenta de pérdidas y ganancias (con casillas del 200)",
   "Ingresos y gastos del año según el modelo de pymes, con las casillas 00255 a 00500 del modelo 200 y el año "
   "anterior para comparar.", {"ejercicio": _YEAR}, cuenta_perdidas_ganancias)
_r("cuadre_contable", "¿Cuadra la contabilidad con Hacienda?",
   "Comprueba que el diario y el balance cuadran, que todas las facturas están contabilizadas, que el IVA de cada "
   "trimestre coincide con el 303, que las retenciones coinciden con 111/115/123 y que los pagos de modelos están "
   "apuntados.", {"ejercicio": _YEAR}, cuadre_contable)
_r("plantillas_asiento", "Plantillas de asientos fáciles",
   "Operaciones habituales sin factura (nómina, préstamo, capital, comisión, multa, reparto del beneficio…) con los "
   "datos que pide cada una. Úsalas con usar_plantilla.", {}, plantillas_asiento)
_r("descargar_libro_contable", "Descargar un libro contable",
   "Libro diario, mayor, sumas y saldos, balance o pérdidas y ganancias en Excel, PDF (para legalizar en el Registro "
   "Mercantil con Legalia 2) o CSV, en Base64.",
   {"libro": {"type": "string", "enum": list(exports.BOOKS)}, "formato": {"type": "string", "enum": list(exports.FORMATS)},
    "ejercicio": _YEAR, "cuenta": {"type": "string", "description": "Solo para el mayor"}},
   descargar_libro_contable, ["libro"])
_r("tramites", "Mis trámites con sus enlaces oficiales",
   "Lo que tiene que hacer el usuario según su perfil, explicado muy fácil: qué es, cuándo, pasos numerados, qué "
   "necesita y el enlace a la web oficial donde se hace (Sede de la AEAT, Import@ss, Sistema RED, Registro "
   "Mercantil, FNMT, DEHú…), más el atajo dentro de la app.", {}, tramites_con_enlaces)

_w("crear_asiento", "Crear un asiento",
   "Asiento libre por partida doble. Cada apunte lleva una cuenta y un importe en el Debe o en el Haber; la suma del "
   "Debe debe ser igual a la del Haber. Lo que entra o se tiene va al Debe; de dónde sale, al Haber.",
   {"fecha": _DATE, "concepto": {"type": "string"}, "documento": {"type": "string"},
    "apuntes": {"type": "array", "items": _LINE, "minItems": 2}}, crear_asiento, ["fecha", "concepto", "apuntes"])
_w("editar_asiento", "Modificar un asiento",
   "Cambia fecha, concepto o apuntes de un asiento manual o de plantilla (los automáticos siguen a su origen).",
   {"id": {"type": "integer"}, "fecha": _DATE, "concepto": {"type": "string"}, "documento": {"type": "string"},
    "apuntes": {"type": "array", "items": _LINE, "minItems": 2}}, editar_asiento, ["id"])
_w("eliminar_asiento", "Borrar un asiento", "Borra un asiento manual o de plantilla de un ejercicio abierto.",
   {"id": {"type": "integer"}}, eliminar_asiento, ["id"], destructive=True)
_w("usar_plantilla", "Crear un asiento con una plantilla",
   "Crea el asiento de una operación habitual a partir de importes sencillos (ver plantillas_asiento).",
   {"plantilla": {"type": "string", "enum": list(engine.TEMPLATE_MAP)}, "fecha": _DATE,
    "datos": {"type": "object", "description": "Importes de la plantilla, p. ej. {\"bruto\": 2000, \"irpf\": 300}"},
    "concepto": {"type": "string"}}, usar_plantilla, ["plantilla", "fecha", "datos"])
_w("guardar_subcuenta", "Crear o renombrar una subcuenta",
   "Subcuenta propia (4 a 12 dígitos) que empieza por una cuenta del PGC, p. ej. 5720001 «Banco Sabadell».",
   {"cuenta": {"type": "string"}, "nombre": {"type": "string"}}, guardar_subcuenta, ["cuenta", "nombre"])
_w("eliminar_subcuenta", "Borrar una subcuenta", "Borra una subcuenta propia sin apuntes.",
   {"cuenta": {"type": "string"}}, eliminar_subcuenta, ["cuenta"], destructive=True)
_w("actualizar_asientos_automaticos", "Actualizar los asientos automáticos",
   "Crea, actualiza o borra los asientos de facturas, cobros/pagos y pagos de modelos para que sigan a su origen.",
   {"ejercicio": _YEAR}, actualizar_asientos_automaticos)
_w("liquidar_iva_trimestre", "Liquidar el IVA de un trimestre",
   "Asiento de liquidación del IVA (477 y 472 contra 4750 a pagar o 4700 a compensar), con la compensación de "
   "trimestres anteriores. Rehacerlo lo recalcula.", {"ejercicio": _YEAR, "trimestre": {"type": "integer",
                                                                                      "minimum": 1, "maximum": 4}},
   liquidar_iva_trimestre, ["trimestre"])
_w("amortizaciones", "Calcular (y contabilizar) la amortización",
   "Lista los bienes de inversión (cuentas 20, 21, 22) y la dotación del año por el método lineal. Con "
   "contabilizar=true crea el asiento (68x contra 28x). Se pueden cambiar los porcentajes por cuenta.",
   {"ejercicio": _YEAR, "contabilizar": {"type": "boolean"},
    "porcentajes": {"type": "object", "description": "{\"217\": 25, \"216\": 10}"}}, amortizaciones)
_w("contabilizar_impuesto_sociedades", "Contabilizar el Impuesto sobre Sociedades",
   "Calcula el impuesto con el modelo 200 (desde la contabilidad) y lo apunta: 6300 al Debe, 473 (pagos a cuenta) y "
   "4752 (a pagar) o 4709 (a devolver).", {"ejercicio": _YEAR}, contabilizar_impuesto_sociedades)
_w("cerrar_ejercicio", "Cerrar el ejercicio",
   "Regularización, asiento de cierre y apertura del año siguiente. Después no se puede cambiar el año salvo "
   "reabriéndolo.", {"ejercicio": _YEAR}, cerrar_ejercicio, ["ejercicio"])
_w("reabrir_ejercicio", "Reabrir un ejercicio cerrado",
   "Quita la regularización, el cierre y la apertura del año siguiente para poder corregir.", {"ejercicio": _YEAR},
   reabrir_ejercicio, ["ejercicio"], destructive=True)
