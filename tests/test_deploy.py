"""El instalador de PythonAnywhere y su bloque para pegar."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parent.parent / "deploy"


def test_paste_block_is_up_to_date():
    import importlib.util

    spec = importlib.util.spec_from_file_location("gen", DEPLOY / "generar_bloque_pegar.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert (DEPLOY / "PEGAR_EN_PYTHONANYWHERE.txt").read_text(encoding="utf-8") == gen.render(), \
        "Ejecuta: python deploy/generar_bloque_pegar.py"


def test_paste_block_survives_an_interactive_bash_paste():
    text = (DEPLOY / "PEGAR_EN_PYTHONANYWHERE.txt").read_text(encoding="utf-8")
    assert "\t" not in text, "Un tabulador pegado en Bash dispara el autocompletado"
    # «!» seguido de algo que no sea espacio, = o ( activa la expansión del historial de Bash.
    assert not re.search(r"!(?![\s=(])", text)
    assert text.rstrip().endswith("bash ~/instalar_gestion_autonomos.sh")


@pytest.mark.skipif(not shutil.which("bash"), reason="sin bash")
def test_installer_syntax():
    subprocess.run(["bash", "-n", str(DEPLOY / "instalar_pythonanywhere.sh")], check=True)
    out = DEPLOY / "PEGAR_EN_PYTHONANYWHERE.txt"
    subprocess.run(["bash", "-n", str(out)], check=True)


def test_wsgi_entry_loads_dotenv_without_flask_cli(tmp_path):
    """Como en PythonAnywhere: el servidor importa wsgi.py desde otra carpeta y sin variables de entorno."""
    import os
    import sys

    root = Path(__file__).resolve().parent.parent
    project = tmp_path / "proyecto"
    shutil.copytree(root / "app", project / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(root / "wsgi.py", project / "wsgi.py")
    db_file = tmp_path / "app.db"
    (project / ".env").write_text(
        f'SECRET_KEY="clave-de-prueba-larga-0123456789abcdef"\nDATABASE_URL="sqlite:///{db_file}"\n'
        f'PUBLIC_BASE_URL="https://ana.pythonanywhere.com"\n', encoding="utf-8")
    env = {k: v for k, v in os.environ.items()
           if k not in {"SECRET_KEY", "DATABASE_URL", "PUBLIC_BASE_URL", "FLASK_APP"}}
    code = ("import sys; sys.path.insert(0, %r); from wsgi import application as a; "
            "print(a.config['PUBLIC_BASE_URL'], a.config['SQLALCHEMY_DATABASE_URI'])" % str(project))
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.split() == ["https://ana.pythonanywhere.com", f"sqlite:///{db_file}"]
