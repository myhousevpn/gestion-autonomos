#!/usr/bin/env bash
# UAT completa: ejecuta los escenarios, pinta los diagramas y genera la documentación Word.
#   bash uat/build_all.sh [carpeta_resultados] [carpeta_documentos]
# Requisitos: pip install playwright pyotp requests pillow pypdf && python -m playwright install chromium
#             graphviz (dot), node con el paquete «docx» (npm install -g docx)
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-/tmp/uat_resultados}"
DOCS="${2:-/tmp/UAT_Gestion_Autonomos}"
rm -rf "$OUT" "$DOCS"
python3 -m uat.run "$OUT"
python3 -m uat.diagrams "$OUT"
python3 -m uat.prepare_docs "$OUT"
NODE_PATH="$(npm root -g)" node uat/build_docs.js "$OUT" "$DOCS"
mkdir -p "$DOCS/Diagramas"
cp "$OUT"/diagrams/*.png "$DOCS/Diagramas/"
for f in "$DOCS"/*.docx "$DOCS"/Escenarios/*.docx; do zip -d "$f" '*/' >/dev/null 2>&1 || true; done
echo "Documentación en $DOCS"
