"""Repositorio de fuentes oficiales: cada referencia del código existe y todas las URL son https."""
import re
from pathlib import Path

from app.legal import sources as src

ROOT = Path(__file__).resolve().parents[1]


def test_sources_are_unique_and_https():
    ids = [s.id for s in src.all_sources()]
    assert len(ids) == len(set(ids))
    for s in src.all_sources():
        assert s.url.startswith("https://"), s.id
        assert s.titulo and s.organismo and s.usos, s.id
        assert set(s.areas) <= set(src.AREAS), s.id


def test_every_referenced_source_exists():
    """Toda cadena con forma de id de fuente en los módulos de personal, TicketBAI y foral existe en el repositorio."""
    known = set(src.by_id())
    files = list((ROOT / "app" / "labor").glob("*.py")) + list((ROOT / "app" / "ticketbai").glob("*.py")) + \
        [ROOT / "app" / "fiscal" / "foral.py", ROOT / "app" / "mcp" / "labor_tools.py",
         ROOT / "app" / "mcp" / "foral_tools.py", ROOT / "app" / "fiscal" / "indirectos.py",
         ROOT / "app" / "mcp" / "territorial_tools.py"]
    found, missing = set(), set()
    for f in files:
        for m in re.findall(r'"([a-z0-9]+(?:-[a-z0-9]+)+)"', f.read_text(encoding="utf-8")):
            if m.startswith(("eus-bizkaia-", "utf-")):
                continue
            (found if m in known else missing).add(m)
    assert len(found) >= 25 and not missing, missing


def test_markdown_export(app):
    md = src.markdown()
    assert md.count("https://") >= len(src.all_sources())
    assert "TicketBAI" in md and "Estatuto de los Trabajadores" in md
    assert "Decreto Legislativo 1/2025" in md and "Orden HAP/72/2013" in md and "TEDB" in md


def test_sources_page_and_mcp(app, client):
    from tests.conftest import login, make_user

    u = make_user()
    login(client, u, app)
    assert client.get("/fuentes/").status_code == 200
    assert client.get("/fuentes/?area=nominas").status_code == 200
    assert client.get("/fuentes/smi-2027").status_code == 200
