"""Build the app's AEAT record-design layouts (app/fiscal/boe/layouts/*.json).

Source of the field definitions (positions, lengths, types, constants): the
AEAT "diseños de registro" as encoded by the OCA project l10n-spain
(https://github.com/OCA/l10n-spain, branch 17.0, AGPL-3). Only the factual
record structure published by the AEAT is taken; Odoo expressions are replaced
by references to this app's data ("src"):

    {"k": "fixed", "v": "<T"}            constant
    {"k": "ctx",   "v": "nif"}           declaration-level value (see boe/context.py)
    {"k": "box",   "v": "07"}            casilla of the CalcResult
    {"k": "rec",   "v": "nif"}           value of the current repeated record
    {"k": "tpl",   "v": "</T3030{year}{period}0000>"}
    {"k": "blank"}                       spaces / zeros

Usage (needs a sparse checkout of OCA/l10n-spain 17.0 at $OCA):
    OCA=/tmp/oca17 python tools/build_boe_layouts.py
Every unmapped expression is printed so it can be reviewed by hand.
"""
import json, os, re, sys
from pathlib import Path

sys.path.insert(0, "/tmp/boe")
from parse_oca import norm, parse_csv, parse_xml  # noqa: E402

OCA = Path(os.environ.get("OCA", "/tmp/oca17"))
OUT = Path(__file__).resolve().parent.parent / "app" / "fiscal" / "boe" / "layouts"
M = "l10n_es_aeat_mod"

SOURCES = {
    "303": dict(files=[f"{M}303/data/2026/aeat.model.export.config.csv", f"{M}303/data/2022/aeat.model.export.config.csv",
                       f"{M}303/data/2023/aeat.model.export.config.csv"],
                root="aeat_mod303_2026_02_main_export_config", design="Diseño de registro 303 vigente desde 2026-01-01"),
    "130": dict(files=[f"{M}130/data/aeat_export_mod130_data.xml"], root="aeat_mod130_export_config",
                design="Diseño de registro 130 (Orden HAP/258/2015), ejercicios 2015 y siguientes"),
    "111": dict(files=[f"{M}111/data/aeat_export_mod111_data.xml"], root="aeat_mod111_main_export_config",
                design="Diseño de registro 111 (Orden EHA/3127/2009), 2016 y siguientes"),
    "115": dict(files=[f"{M}115/data/aeat_export_mod115_data.xml"], root="aeat_mod115_main_export_config",
                design="Diseño de registro 115 (Orden EHA/3435/2007), 2016 y siguientes"),
    "390": dict(files=[f"{M}390/data/{y}/aeat.model.export.config.csv" for y in (2021, 2022, 2023, 2024, 2025)]
                + [f"{M}390/data/aeat_export_mod390_2019_sub0{p}_data.xml" for p in (4, 7, 8)],
                root="aeat_mod390_2025_main_export_config", design="Diseño de registro 390, ejercicio 2025 y siguientes"),
    "190": dict(files=[f"{M}190/data/2025/aeat.model.export.config.csv"], root="aeat_mod190_2025_main_export_config",
                design="Diseño lógico 190 (Orden HAC/1431/2025), ejercicio 2025 y siguientes"),
    "347": dict(files=[f"{M}347/data/aeat_export_mod347_data.xml", f"{M}347/data/aeat_export_mod347_partner_data.xml",
                       f"{M}347/data/aeat_export_mod347_real_state_data.xml"], root="aeat_mod347_main_export_config",
                design="Diseño lógico 347, ejercicio 2025 y siguientes (verificado posición a posición)"),
    "349": dict(files=[f"{M}349/data/aeat_export_mod349_data.xml", f"{M}349/data/aeat_export_mod349_partner_data.xml",
                       f"{M}349/data/aeat_export_mod349_partner_refund_data.xml"], root="aeat_mod349_main_export_config",
                design="Diseño lógico 349 (Orden HAP/1846/2015?) 2016 y siguientes"),
}

# Odoo expression → app source. Order matters (first match wins).
NAMED = [
    (r"^</T", None),  # handled as template
    (r"previous_number", {"k": "ctx", "v": "previous_number"}),
    (r"' S' if object\.statement_type == 'S'", {"k": "ctx", "v": "statement_flag"}),
    (r"origin_year or object\.report_id\.year if object\.cash_amount", {"k": "fixed", "v": "0000"}),
    (r'\\r\\n', {"k": "fixed", "v": "\r\n"}),
    (r"field_number ?== ?(\d+)", "BOX"),
    (r"object\.casilla_(\d+)\b", "BOX"),
    (r"object\.total_devengado", {"k": "box", "v": "27"}),
    (r"object\.total_deducir", {"k": "box", "v": "45"}),
    (r"object\.porcentaje_atribuible_estado", {"k": "box", "v": "65"}),
    (r"object\.atribuible_estado", {"k": "box", "v": "66"}),
    (r"object\.potential_cuota_compensar", {"k": "box", "v": "110"}),
    (r"object\.remaining_cuota_compensar", {"k": "box", "v": "87"}),
    (r"object\.cuota_compensar", {"k": "box", "v": "78"}),
    (r"object\.regularizacion_anual", {"k": "box", "v": "68"}),
    (r"object\.previous_result", {"k": "box", "v": "70"}),
    (r"object\.resultado_liquidacion", {"k": "box", "v": "71"}),
    (r"object\.result\b", {"k": "box", "v": "19"}),
    (r"result_type == 'N'", {"k": "ctx", "v": "sin_actividad"}),
    (r"statement_type == 'C'", {"k": "ctx", "v": "complementaria"}),
    (r"statement_type == 'S'", {"k": "ctx", "v": "sustitutiva"}),
    (r"previous_number", {"k": "ctx", "v": "previous_number"}),
    (r"statement_type", {"k": "ctx", "v": "statement_flag"}),
    (r"partner_bank_id.*bank_bic", {"k": "ctx", "v": "bic_extranjero"}),
    (r"result_type in \['U', 'X', 'D'\].*partner_bank", {"k": "ctx", "v": "iban_did"}),
    (r"partner_bank_id\.bank_id\.(name|street|city|country)", {"k": "blank"}),
    (r"marca_sepa", {"k": "ctx", "v": "marca_sepa"}),
    (r"partner_bank_id|sanitized_acc_number", {"k": "ctx", "v": "iban_domiciliacion"}),
    (r"object\.result_type|object\.tipo_declaracion", {"k": "ctx", "v": "result_code"}),
    (r"object\.devolucion_mensual", {"k": "ctx", "v": "devolucion_mensual"}),
    (r"object\.is_voluntary_sii", {"k": "ctx", "v": "sii"}),
    (r"exonerated_390\)", {"k": "ctx", "v": "exonerado_390"}),
    (r"has_operation_volume", {"k": "ctx", "v": "volumen_operaciones_flag"}),
    (r"deduct_payment_petrol_delivery", {"k": "ctx", "v": "flag_gasolinas"}),
    (r"main_activity_code", {"k": "ctx", "v": "clave_actividad"}),
    (r"main_activity_iae", {"k": "ctx", "v": "epigrafe_iae"}),
    (r"main_activity\b", {"k": "ctx", "v": "actividad"}),
    (r"other_\w+_activity_code_id\.code or '0'", {"k": "fixed", "v": "0"}),
    (r"other_\w+_activity", {"k": "blank"}),
    (r"has_347", {"k": "ctx", "v": "has_347"}),
    (r"_representative", {"k": "blank"}),
    (r"colegio_concertado", {"k": "fixed", "v": ""}),
    (r"report_id\.company_vat", {"k": "ctx", "v": "nif"}),
    (r"report_id\.year", {"k": "ctx", "v": "year"}),
    (r"object\.company_vat\[0\]\.isdigit", {"k": "ctx", "v": "nombre"}),
    (r"object\.company_vat", {"k": "ctx", "v": "nif"}),
    (r"object\.company_id\.name", {"k": "ctx", "v": "razon"}),
    (r"object\.year", {"k": "ctx", "v": "year"}),
    (r"object\.period_type", {"k": "ctx", "v": "period"}),
    (r"object\.support_type", {"k": "ctx", "v": "support_type"}),
    (r"object\.contact_phone", {"k": "ctx", "v": "contact_phone"}),
    (r"object\.contact_name", {"k": "ctx", "v": "contact_name"}),
    (r"object\.contact_email", {"k": "ctx", "v": "contact_email"}),
    (r"object\.name\b", {"k": "ctx", "v": "declaration_id"}),
    (r"object\.representative_vat", {"k": "blank"}),
    (r"total_partner_records_amount", {"k": "ctx", "v": "total_amount"}),
    (r"total_partner_records", {"k": "ctx", "v": "total_records"}),
    (r"total_partner_refunds_amount", {"k": "ctx", "v": "total_refunds_amount"}),
    (r"total_partner_refunds", {"k": "ctx", "v": "total_refunds"}),
    (r"object\.total_amount", {"k": "ctx", "v": "total_amount"}),
    (r"total_real_estate_records", {"k": "ctx", "v": "total_inmuebles"}),
    (r"total_real_estate_amount", {"k": "ctx", "v": "total_inmuebles_amount"}),
    # repeated records
    (r"object\.partner_vat", {"k": "rec", "v": "nif"}),
    (r"object\.community_vat", {"k": "rec", "v": "community_vat"}),
    (r"representante_legal_vat", {"k": "blank"}),
    (r"object\.partner_id\.name", {"k": "rec", "v": "name"}),
    (r"partner_state_code == '99'", {"k": "rec", "v": "country_code"}),
    (r"object\.partner_state_code|object\.codigo_provincia", {"k": "rec", "v": "province_code"}),
    (r"object\.operation_key", {"k": "rec", "v": "clave"}),
    (r"object\.total_operation_amount", {"k": "rec", "v": "base"}),
    (r"object\.amount", {"k": "rec", "v": "total"}),
    (r"object\.first_quarter\b", {"k": "rec", "v": "t1"}),
    (r"object\.second_quarter\b", {"k": "rec", "v": "t2"}),
    (r"object\.third_quarter\b", {"k": "rec", "v": "t3"}),
    (r"object\.fourth_quarter\b", {"k": "rec", "v": "t4"}),
    (r"origin_year or object\.report_id\.year if object\.cash_amount", {"k": "fixed", "v": "0000"}),
    (r"bdns_number", {"k": "ctx", "v": "bdns_default"}),
    (r"tax_person_operation", {"k": "rec", "v": "isp"}),
    (r"insurance_operation|bussiness_real_estate_rent|cash_basis_operation|related_goods_operation", {"k": "fixed", "v": ""}),
    (r"cash_amount|real_estate_transmission", {"k": "blank"}),
    (r"aeat_perception_key_id", {"k": "rec", "v": "clave"}),
    (r"aeat_perception_subkey_id", {"k": "rec", "v": "subclave"}),
    (r"'N' if object\.percepciones_dinerarias < 0", {"k": "rec", "v": "signo_dinerarias"}),
    (r"object\.percepciones_dinerarias\b", {"k": "rec", "v": "base"}),
    (r"object\.retenciones_dinerarias\b", {"k": "rec", "v": "retencion"}),
    (r"'N' if object\.percepciones_\w+ < 0", {"k": "fixed", "v": " "}),
    (r"report_id\.year > 2023", {"k": "fixed", "v": "0"}),
    (r"object\.ejercicio_devengo", {"k": "blank"}),
    (r"object\.\w+", {"k": "blank"}),  # remaining personal/family data of 190 (employees only)
]


def box_code(n: str) -> str:
    return str(int(n)).zfill(2)


def convert_expr(model, line, unmapped):
    expr, fixed = line["expr"], line["fixed"]
    if fixed and not expr:
        if fixed == "odoo":
            return {"k": "ctx", "v": "software_version"}
        if fixed == "G87846952":
            return {"k": "ctx", "v": "developer_nif"}
        return {"k": "fixed", "v": fixed}
    if not expr:
        return {"k": "blank"}
    if expr.startswith("</T"):
        return {"k": "tpl", "v": expr.replace("${object.year}", "{year}").replace("${object.period_type}", "{period}")}
    if expr.strip() in ("0", "${False}"):
        return {"k": "fixed", "v": ""} if line["type"] == "boolean" else {"k": "blank"}
    for pattern, src in NAMED:
        m = re.search(pattern, expr)
        if not m:
            continue
        if src == "BOX":
            return {"k": "box", "v": box_code(m.group(1))}
        if src is None:
            continue
        if src["k"] == "blank" and pattern == r"object\.\w+":
            unmapped.append((model, line["config"], line["seq"], line["name"][:70], expr[:80]))
        return dict(src)
    unmapped.append((model, line["config"], line["seq"], line["name"][:70], expr[:80]))
    return {"k": "blank"}


def build(model, spec, unmapped):
    configs, lines = {}, []
    for f in spec["files"]:
        p = OCA / f
        c, l = parse_xml(p) if f.endswith(".xml") else parse_csv(p, str(p).replace("aeat.model.export.config.csv",
                                                                                   "aeat.model.export.config.line.csv"))
        configs.update({k.split(".")[-1]: v for k, v in c.items()})
        lines += l
    by_cfg = {}
    for l in norm(lines):
        by_cfg.setdefault(l["config"], {})[l["seq"]] = l  # later files override
    pages, todo = {}, [spec["root"]]
    while todo:
        cfg = todo.pop()
        if cfg in pages:
            continue
        fields = []
        for seq in sorted(by_cfg.get(cfg, {})):
            l = by_cfg[cfg][seq]
            if l["type"] == "subconfig":
                if not l["sub"]:
                    continue
                if l["cond"].strip() == "False":
                    continue  # page never exported (omitted by design)
                f = {"n": l["name"], "t": "page", "page": l["sub"]}
                if l["repeat"]:
                    f["repeat"] = {"partner_record_ids": "records", "real_estate_record_ids": "inmuebles",
                                   "partner_refund_ids": "refunds"}[l["repeat"].split(".")[-1]]
                if l["cond"] and l["cond"].strip() != "True":
                    f["when"] = "pagina_4t_exonerados" if "exonerated" in l["cond"] else "never"
                fields.append(f)
                todo.append(l["sub"])
                continue
            if l["size"] == 0:
                continue
            t = {"string": "str", "alphabetic": "str", "float": "num", "integer": "int", "boolean": "bool"}[l["type"]]
            f = {"n": l["name"], "t": t, "s": l["size"], "src": convert_expr(model, l, unmapped)}
            # Pages with separate "Apellidos" + "Nombre" fields: surnames only in the first one
            if model in ("130", "111", "390") and re.search(r"Apellidos$", l["name"].strip()) \
                    and f["src"] == {"k": "ctx", "v": "razon"}:
                f["src"] = {"k": "ctx", "v": "apellidos"}
            if re.search(r"Identificación: Nombre$|Sujeto pasivo\. Nombre$", l["name"].strip()):
                f["src"] = {"k": "ctx", "v": "nombre"}
            if t == "num":
                f["d"] = l["dec"]
            if t in ("num", "int"):
                f["sg"] = bool(l["sign"])
                if l["sign"]:
                    f["pos"], f["neg"] = l["pos"], l["neg"]
            if t == "str" and l["align"] == "right":
                f["a"] = "r"
            if t == "bool":
                f["y"], f["no"] = l["yes"], l["no"]
            fields.append(f)
        pages[cfg] = fields
    return {"model": model, "design": spec["design"], "root": spec["root"],
            "source": "AEAT diseños de registro (estructura tomada de OCA/l10n-spain 17.0)", "pages": pages}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    unmapped = []
    for model, spec in SOURCES.items():
        layout = build(model, spec, unmapped)
        (OUT / f"{model}.json").write_text(json.dumps(layout, ensure_ascii=False, indent=1), encoding="utf-8")
        print(model, {k: len(v) for k, v in layout["pages"].items()})
    print("\nUNMAPPED (set to blank):")
    for u in unmapped:
        print(" ", u)
