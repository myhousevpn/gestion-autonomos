"""SQLite robusto para varios usuarios a la vez.

* WAL (write-ahead log): lectores y un escritor trabajan a la vez sin bloquearse.
  Solo es seguro si el fichero está en un disco local: WAL usa memoria compartida
  (fichero -shm) que no funciona sobre un sistema de ficheros de red (NFS, SMB…).
  ``SQLITE_JOURNAL_MODE=auto`` (por defecto) lo comprueba al arrancar y, si el
  disco es de red, usa el diario clásico (DELETE), que sí es seguro.
* ``busy_timeout``: si otra petición está escribiendo, se espera (30 s por defecto)
  en vez de fallar con «database is locked».
* ``BEGIN IMMEDIATE`` en las peticiones que escriben (POST, PUT, PATCH, DELETE):
  reservan el turno de escritura al empezar, así una transacción que leyó datos no
  puede quedarse sin poder escribir a mitad (el error SQLITE_BUSY que el
  ``busy_timeout`` no cubre). Las peticiones GET, la CLI y las tareas programadas
  empiezan como lecturas, que no bloquean a nadie.
* ``synchronous=NORMAL`` en WAL (seguro ante caídas de la aplicación; recomendado
  por SQLite) y ``FULL`` con el diario clásico.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from pathlib import Path

from flask import has_request_context, request
from sqlalchemy import event
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)

NETWORK_FS = {"nfs", "nfs4", "cifs", "smb", "smb2", "smb3", "smbfs", "9p", "afs", "ceph", "glusterfs", "lustre",
              "gpfs", "beegfs", "davfs", "sshfs", "ncpfs", "coda", "ocfs2", "gfs2"}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def database_path(engine: Engine) -> Path | None:
    db = engine.url.database
    if not db or db == ":memory:" or db.startswith("file::memory:"):
        return None
    return Path(db).expanduser().resolve()


def filesystem_type(path: Path, mounts_file: str = "/proc/mounts") -> str | None:
    """Tipo de sistema de ficheros del directorio que contiene ``path`` (Linux); ``None`` si no se sabe."""
    try:
        with open(mounts_file, encoding="utf-8") as fh:
            mounts = [line.split()[:3] for line in fh if line.strip()]
    except OSError:
        return None
    target = str(path.parent if not path.is_dir() else path)
    best, fstype = "", None
    for _dev, mountpoint, fs in mounts:
        mp = mountpoint.replace("\\040", " ")
        if (target == mp or target.startswith(mp.rstrip("/") + "/") or mp == "/") and len(mp) >= len(best):
            best, fstype = mp, fs
    return fstype


def is_network_fs(fstype: str | None) -> bool:
    if not fstype:
        return False
    fs = fstype.lower()
    return fs in NETWORK_FS or fs.startswith("fuse") or fs.startswith("nfs") or fs.startswith("smb")


def choose_journal_mode(setting: str, path: Path | None, mounts_file: str = "/proc/mounts") -> tuple[str, str]:
    """(modo, motivo). ``setting``: auto | wal | delete | truncate."""
    setting = (setting or "auto").strip().lower()
    if path is None:
        return "memory", "base de datos en memoria"
    if setting in {"wal", "delete", "truncate"}:
        return setting, "fijado con SQLITE_JOURNAL_MODE"
    fstype = filesystem_type(path, mounts_file)
    if is_network_fs(fstype):
        return "delete", f"el disco es de red ({fstype}): WAL no es seguro ahí"
    return "wal", f"disco local ({fstype or 'desconocido'})"


def configure(app, engine: Engine) -> dict:
    """Instala los PRAGMA y el modo de transacción. Devuelve la configuración aplicada."""
    timeout_ms = int(app.config.get("SQLITE_BUSY_TIMEOUT_MS", 30000))
    path = database_path(engine)
    mode, why = choose_journal_mode(app.config.get("SQLITE_JOURNAL_MODE", "auto"), path)
    synchronous = "NORMAL" if mode == "wal" else "FULL"
    info = {"journal_mode": mode, "reason": why, "busy_timeout_ms": timeout_ms, "synchronous": synchronous,
            "path": str(path) if path else None}

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record):
        # El driver no abre transacciones por su cuenta: las controla SQLAlchemy (evento "begin").
        dbapi_conn.isolation_level = None
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        # Lo borrado o sustituido se sobrescribe con ceros: sin esto, un dato eliminado o recién cifrado seguiría
        # legible en las páginas libres del fichero (y en sus copias de seguridad).
        cur.execute("PRAGMA secure_delete=ON")
        cur.execute(f"PRAGMA busy_timeout={timeout_ms}")
        if mode in {"wal", "delete", "truncate"}:
            cur.execute(f"PRAGMA journal_mode={mode.upper()}")
            cur.execute(f"PRAGMA synchronous={synchronous}")
        cur.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        immediate = has_request_context() and request.method in WRITE_METHODS
        conn.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    if path is not None:
        try:
            raw = engine.raw_connection()
            try:
                actual = raw.cursor().execute("PRAGMA journal_mode").fetchone()[0]
            finally:
                raw.close()
            info["journal_mode"] = (actual or mode).lower()
            if mode == "wal" and info["journal_mode"] != "wal":
                log.warning("SQLite no ha podido activar WAL (modo actual: %s).", actual)
        except Exception as exc:  # pragma: no cover - p. ej. directorio aún sin crear
            log.warning("No se pudo comprobar el modo de SQLite: %s", exc)
    log.info("SQLite: modo %s (%s), busy_timeout %s ms, synchronous %s", info["journal_mode"], why, timeout_ms,
             synchronous)
    app.extensions["sqlite_tuning"] = info
    return info


def backup(engine: Engine, destination: Path) -> Path:
    """Copia de seguridad en caliente con la API de copia de SQLite (incluye lo que esté en el WAL).

    Copiar el fichero .db a mano mientras la app funciona NO es seguro en modo WAL: los últimos cambios
    pueden estar todavía en el fichero -wal.
    """
    src = database_path(engine)
    if src is None:
        raise ValueError("La base de datos no es un fichero SQLite.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(src), timeout=30) as s, sqlite3.connect(str(destination)) as d:
        s.backup(d, pages=1024)
    os.chmod(destination, 0o600)
    return destination


def maintenance(engine: Engine) -> dict:
    """Comprueba la integridad, vacía el WAL en el fichero principal y actualiza estadísticas."""
    out = {}
    raw = engine.raw_connection()  # en autocommit: los PRAGMA se ejecutan fuera de cualquier transacción
    try:
        cur = raw.cursor()
        out["integrity_check"] = cur.execute("PRAGMA integrity_check").fetchone()[0]
        out["foreign_key_errors"] = len(cur.execute("PRAGMA foreign_key_check").fetchall())
        out["journal_mode"] = cur.execute("PRAGMA journal_mode").fetchone()[0]
        if out["journal_mode"] == "wal":
            busy, log_frames, ckpt = cur.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            out["checkpoint"] = {"busy": busy, "log_frames": log_frames, "checkpointed": ckpt}
        cur.execute("PRAGMA optimize")
    finally:
        raw.close()
    return out
