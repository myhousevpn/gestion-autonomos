"""Corrige 190.json (ejercicio 2025) y genera 190_2026.json (ejercicio 2026).

Diseño oficial ejercicio 2025 (DISENOS_LOGICOS_190_2025.pdf, Orden EHA/3127/2009 modificada por HAC/1431/2025):
  * Regla general: «Todos los campos tendrán contenido… Si no lo tuvieran, los campos numéricos se rellenarán a ceros».
    Las posiciones 388, 389 y 390-394 del registro de perceptor son numéricas: se rellenan con «0» (antes salían
    en blanco o con un valor erróneo).
Ejercicio 2026 (Orden HAC/1310/2026, BOE 4-12-2026): nuevo campo numérico en las posiciones 395-407 del registro de
perceptor (importe de los rendimientos de la gestión de fondos de la posición 389, solo claves A y E): a ceros para
el resto de claves; las posiciones 408-500 siguen en blanco.
"""
import copy, json, pathlib

base = pathlib.Path(__file__).resolve().parents[1] / "app" / "fiscal" / "boe" / "layouts"
d = json.loads((base / "190.json").read_text(encoding="utf-8"))
page = next(k for k in d["pages"] if "partner" in k)
fields = d["pages"][page]
for f in fields:
    n = f.get("n", "")
    if n.startswith("Excesos entrega acciones empresas emergentes"):
        f.update({"t": "int", "s": 1, "src": {"k": "fixed", "v": "0"}})
    elif n.startswith("Rendimientos obtenidos por la gestión de fondos") or n.startswith("Prestaciones de la clave B.01"):
        f.update({"t": "int", "s": 1, "src": {"k": "fixed", "v": "0"}})
        f.pop("y", None); f.pop("no", None)
(base / "190.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

n = copy.deepcopy(d)
n["design"] = "Diseño de registro 190, ejercicio 2026 (Orden EHA/3127/2009 modificada por la Orden HAC/1310/2026)"
fields = n["pages"][page]
i = next(k for k, f in enumerate(fields) if f.get("n", "").startswith("Espacios en blanco") and f.get("s") == 106)
fields[i:i + 1] = [
    {"n": "Importe de los rendimientos de gestión de fondos sometidos a retención (solo claves A y E)",
     "t": "num", "s": 13, "d": 2, "src": {"k": "fixed", "v": "0"}},
    {"n": "Espacios en blanco", "t": "str", "s": 93, "src": {"k": "blank"}},
]
(base / "190_2026.json").write_text(json.dumps(n, ensure_ascii=False, indent=1), encoding="utf-8")
print("ok")
