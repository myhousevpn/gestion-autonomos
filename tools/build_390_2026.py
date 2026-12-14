"""Genera app/fiscal/boe/layouts/390_2026.json a partir del diseño 2025 (390.json).

Cambios del diseño oficial dr390e2026.xlsx (AEAT, ejercicio 2026) respecto de dr390e2025.xlsx:
  * Pág. 1, posición 133 (1): «Sujeto pasivo con derecho a deducir pago a cuenta de entregas de gasolinas,
    gasóleos y biocarburantes…» — "1" Sí / "2" No. Desplaza el resto de la página una posición.
  * Pág. 6, posiciones 81 y 225 (17): casilla [112] «Pago a cuenta … gasolinas, gasóleos y biocarburantes»
    (resultado anual y tributación por razón de territorio).
  * Pág. 7: el «Código CNAE» de cada prorrata pasa de 3 a 4 posiciones (CNAE-2025).
Las demás páginas (0, 2, 2 bis, 3, 4, 5, 8) no cambian.  Comprobado con tools/ en tests/test_boe.py.
"""
import copy, json, pathlib

base = pathlib.Path(__file__).resolve().parents[1] / "app" / "fiscal" / "boe" / "layouts"
d = json.loads((base / "390.json").read_text(encoding="utf-8"))
n = copy.deepcopy(d)
n["design"] = "Diseño de registro 390, ejercicio 2026 (dr390e2026.xlsx)"
n["source"] = "AEAT dr390e2026.xlsx; derivado de 390.json (2025) con tools/build_390_2026.py"

p1 = n["pages"]["aeat_mod390_2022_sub01_export_config"]
i = next(k for k, f in enumerate(p1) if f.get("n", "").startswith("2. Devengo - Sustitutiva?"))
p1.insert(i, {"n": "1. Sujeto pasivo - Derecho a deducir pago a cuenta de entregas de gasolinas, gasóleos y biocarburantes",
              "t": "str", "s": 1, "src": {"k": "fixed", "v": "2"}})

p6 = n["pages"]["aeat_mod390_2021_sub06_export_config"]
gas = {"t": "num", "s": 17, "src": {"k": "fixed", "v": "0"}}
i = next(k for k, f in enumerate(p6) if "[86]" in f.get("n", ""))
p6.insert(i, dict(gas, n="7. Resultado liquidación anual - Pago a cuenta gasolinas, gasóleos y biocarburantes [112]"))
i = next(k for k, f in enumerate(p6) if "[94]" in f.get("n", "") or "atribuible territ. comun" in f.get("n", ""))
p6.insert(i, dict(gas, n="8. Tributación razón de territorio - Pago a cuenta gasolinas, gasóleos y biocarburantes [112]"))

for f in n["pages"]["aeat_mod390_2019_sub07_export_config"]:
    if "Código CNAE" in f.get("n", ""):
        f["s"] = 4

(base / "390_2026.json").write_text(json.dumps(n, ensure_ascii=False, indent=1), encoding="utf-8")
print("ok")
