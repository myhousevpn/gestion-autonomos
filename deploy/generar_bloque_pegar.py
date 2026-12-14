"""Genera deploy/PEGAR_EN_PYTHONANYWHERE.txt a partir de deploy/instalar_pythonanywhere.sh.

El bloque para pegar envuelve el instalador en un «here-document»: al pegarlo, Bash
guarda el script en ~/instalar_gestion_autonomos.sh y luego lo ejecuta. Así las
preguntas del instalador se leen del teclado y no se «comen» líneas del texto pegado.

Ejecuta este fichero cada vez que cambies el instalador:
    python deploy/generar_bloque_pegar.py
(tests/test_deploy.py comprueba que el bloque está al día).
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "instalar_pythonanywhere.sh"
OUTPUT = HERE / "PEGAR_EN_PYTHONANYWHERE.txt"
DELIMITER = "__FIN_INSTALADOR_GESTION_AUTONOMOS__"

HEADER = """\
# =============================================================================
#  Gestión Autónomos · instalación en PythonAnywhere
#
#  1. Entra en PythonAnywhere → pestaña «Consoles» → «Bash».
#  2. Copia TODO este bloque (desde esta línea hasta la última) y pégalo en la consola.
#  3. Responde a las preguntas. En 3-5 minutos tendrás la web funcionando.
#
#  Ten a mano: un token de GitHub de solo lectura del repositorio y tu token de la
#  API de PythonAnywhere (Account → API token). El instalador te explica cómo crearlos.
# =============================================================================
set +H
cat > ~/instalar_gestion_autonomos.sh <<'{d}'
"""


def body() -> str:
    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    if lines and lines[0].startswith("#" + "!"):   # el shebang no hace falta: se ejecuta con «bash fichero»
        lines = lines[1:]
    return "\n".join(lines) + "\n"


def render() -> str:
    text = body()
    if DELIMITER in text:
        raise SystemExit("El instalador contiene el delimitador del here-document.")
    return HEADER.format(d=DELIMITER) + text + DELIMITER + "\nbash ~/instalar_gestion_autonomos.sh\n"


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"Generado {OUTPUT.relative_to(HERE.parent)} ({len(render().splitlines())} líneas).")
