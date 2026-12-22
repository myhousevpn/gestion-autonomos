"""SQLite robusto: WAL, busy_timeout, BEGIN IMMEDIATE y concurrencia real con varios hilos."""
import threading
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

from app import create_app
from app.config import TestingConfig
from app.extensions import db
from app.models import PersonalExpense
from app.sqlite_tuning import backup, choose_journal_mode, filesystem_type, is_network_fs, maintenance
from tests.conftest import make_user


def _mounts(tmp_path, lines):
    f = tmp_path / "mounts"
    f.write_text("\n".join(lines) + "\n")
    return str(f)


def test_detects_network_filesystems(tmp_path):
    m = _mounts(tmp_path, ["/dev/sda1 / ext4 rw 0 0", "srv:/home /home nfs4 rw 0 0",
                           "sshfs#x /mnt/remote fuse.sshfs rw 0 0", "tmpfs /tmp tmpfs rw 0 0"])
    assert filesystem_type(Path("/home/ana/app/instance/app.db"), m) == "nfs4"
    assert filesystem_type(Path("/srv/app/app.db"), m) == "ext4"
    assert filesystem_type(Path("/tmp/x.db"), m) == "tmpfs"
    assert is_network_fs("nfs4") and is_network_fs("fuse.sshfs") and is_network_fs("cifs")
    assert not is_network_fs("ext4") and not is_network_fs("xfs") and not is_network_fs(None)
    assert choose_journal_mode("auto", Path("/srv/app/app.db"), m)[0] == "wal"
    mode, why = choose_journal_mode("auto", Path("/home/ana/app.db"), m)
    assert mode == "delete" and "nfs4" in why
    assert choose_journal_mode("wal", Path("/home/ana/app.db"), m)[0] == "wal"      # forzado por el usuario
    assert choose_journal_mode("auto", None, m)[0] == "memory"


@pytest.fixture()
def file_app(tmp_path, monkeypatch):
    monkeypatch.setattr(TestingConfig, "SQLALCHEMY_DATABASE_URI", f"sqlite:///{tmp_path / 'app.db'}")
    monkeypatch.setattr(TestingConfig, "SQLITE_BUSY_TIMEOUT_MS", 30000, raising=False)
    app = create_app("testing")
    app.config["UPLOAD_FOLDER"] = str(tmp_path / "uploads")
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


def test_pragmas_on_file_database(file_app):
    info = file_app.extensions["sqlite_tuning"]
    assert info["journal_mode"] == "wal" and info["synchronous"] == "NORMAL"
    with db.engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() == 30000
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert c.exec_driver_sql("PRAGMA secure_delete").scalar() == 1
        assert c.exec_driver_sql("PRAGMA synchronous").scalar() == 1      # NORMAL


def test_concurrent_writers_and_readers(file_app):
    """8 escritores (leen y luego escriben, como una petición real) y 4 lectores a la vez: ningún error."""
    user_id = make_user().id
    db.session.commit()
    errors, reads = [], []
    writers, per_writer = 8, 25
    start = threading.Barrier(writers + 4)

    def writer(n):
        try:
            start.wait()
            for i in range(per_writer):
                with file_app.test_request_context("/gastos/nuevo", method="POST"):
                    count = PersonalExpense.query.filter_by(user_id=user_id).count()  # lee…
                    db.session.add(PersonalExpense(user_id=user_id, date=date(2026, 1, 1), amount=D("1.00"),
                                                   concept=f"w{n}-{i} tras {count}", fiscal_status="pendiente",
                                                   deductible_pct=D(0)))  # …y escribe en la misma transacción
                    db.session.commit()
                    db.session.remove()
        except Exception as exc:  # pragma: no cover - es lo que el test comprueba que no pase
            errors.append(repr(exc))

    def reader():
        try:
            start.wait()
            for _ in range(40):
                with file_app.test_request_context("/gastos/", method="GET"):
                    reads.append(PersonalExpense.query.count())
                    db.session.remove()
        except Exception as exc:  # pragma: no cover
            errors.append(repr(exc))

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(writers)]
    threads += [threading.Thread(target=reader) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert errors == []
    assert PersonalExpense.query.count() == writers * per_writer
    assert len(reads) == 160


def test_backup_and_maintenance(file_app, tmp_path):
    u = make_user()
    db.session.add(PersonalExpense(user_id=u.id, date=date(2026, 1, 1), amount=D("5"), concept="x",
                                   fiscal_status="pendiente", deductible_pct=D(0)))
    db.session.commit()
    dest = backup(db.engine, tmp_path / "copias" / "copia.db")
    import sqlite3
    with sqlite3.connect(dest) as c:
        assert c.execute("SELECT count(*) FROM personal_expenses").fetchone()[0] == 1
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    out = maintenance(db.engine)
    assert out["integrity_check"] == "ok" and out["foreign_key_errors"] == 0 and out["journal_mode"] == "wal"
    assert out["checkpoint"]["busy"] == 0
    runner = file_app.test_cli_runner()
    r = runner.invoke(args=["db-maintenance"])
    assert r.exit_code == 0 and "Integridad: ok" in r.output and "Modo: wal" in r.output
    r = runner.invoke(args=["db-backup", "--dir", str(tmp_path / "bk"), "--keep", "1"])
    assert r.exit_code == 0 and len(list((tmp_path / "bk").glob("app-*.db"))) == 1


def test_busy_error_page(app, auth_client=None):
    """Si SQLite sigue ocupado tras el busy_timeout, el usuario ve un aviso claro (y en GET se reintenta)."""
    from sqlalchemy.exc import OperationalError

    @app.route("/_lock_test", methods=["GET", "POST"])
    def _lock_test():
        raise OperationalError("UPDATE x", {}, Exception("database is locked"))

    c = app.test_client()
    r = c.get("/_lock_test?a=1")
    assert r.status_code == 302 and "_reintento=1" in r.headers["Location"] and "a=1" in r.headers["Location"]
    assert c.get("/_lock_test?_reintento=1").status_code == 503
    r = c.post("/_lock_test")
    assert r.status_code == 503 and r.headers["Retry-After"] == "5" and "No se ha guardado nada" in r.get_data(
        as_text=True)
