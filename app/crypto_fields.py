"""Cifrado en reposo de los datos especialmente sensibles (art. 32 RGPD).

Los campos declarados con ``EncryptedText`` se guardan cifrados en la base de datos (y, por tanto, en las copias
de seguridad) y se leen descifrados de forma transparente. Se usa para los datos de los trabajadores que más daño
harían si se filtraran: número de afiliación, IBAN, grado de discapacidad (dato de salud), NIF del
cónyuge, hijos y ascendientes, y notas. El código de situación familiar del modelo 145 (1, 2 o 3) no se cifra.

Clave: ``DATA_ENCRYPTION_KEY`` si está definida; si no, se deriva de ``SECRET_KEY``. Sin esa clave los datos no se
pueden leer: guarda una copia del ``.env`` fuera del servidor.

Los valores anteriores a esta función (texto en claro) se siguen leyendo y se cifran al volver a guardarse o con
``flask --app wsgi encrypt-data``.
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

PREFIX = "enc:v1:"


def _fernet() -> Fernet:
    cfg = current_app.config
    secret = cfg.get("DATA_ENCRYPTION_KEY") or ("data-enc:" + cfg["SECRET_KEY"])
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def encrypt(value: str) -> str:
    return PREFIX + _fernet().encrypt(value.encode()).decode()


def decrypt(stored: str) -> str | None:
    try:
        return _fernet().decrypt(stored[len(PREFIX):].encode()).decode()
    except InvalidToken:
        current_app.logger.error("No se pudo descifrar un dato protegido (¿ha cambiado DATA_ENCRYPTION_KEY o "
                                 "SECRET_KEY?). Restaura la clave original del fichero .env.")
        return None


class EncryptedText(TypeDecorator):
    """Columna de texto cifrada en reposo. No sirve para buscar ni ordenar por ella."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "":
            return value
        return encrypt(str(value))

    def process_result_value(self, value, dialect):
        if isinstance(value, str) and value.startswith(PREFIX):
            return decrypt(value)
        return value  # dato anterior al cifrado: se lee tal cual y se cifrará al guardarlo


# (tabla, columnas) cifradas: lo usan «flask encrypt-data» y «flask check-production»
ENCRYPTED_COLUMNS = {"employees": ("naf", "iban", "nif_conyuge", "discapacidad", "descendientes", "ascendientes", "notes")}


def pending_plaintext() -> int:
    """Filas con algún dato sensible todavía sin cifrar."""
    from sqlalchemy import text

    from .extensions import db

    total = 0
    for table, cols in ENCRYPTED_COLUMNS.items():
        cond = " OR ".join(f"({c} IS NOT NULL AND {c} != '' AND {c} NOT LIKE '{PREFIX}%')" for c in cols)
        total += db.session.execute(text(f"SELECT COUNT(*) FROM {table} WHERE {cond}")).scalar() or 0  # noqa: S608
    return total


def encrypt_pending() -> int:
    """Cifra los datos sensibles que siguen en claro. Devuelve cuántas filas ha tocado."""
    from sqlalchemy import text

    from .extensions import db

    done = 0
    for table, cols in ENCRYPTED_COLUMNS.items():
        select = ", ".join(cols)
        rows = db.session.execute(text(f"SELECT id, {select} FROM {table}")).mappings().all()  # noqa: S608
        for row in rows:
            changes = {c: encrypt(row[c]) for c in cols
                       if isinstance(row[c], str) and row[c] and not row[c].startswith(PREFIX)}
            if changes:
                sets = ", ".join(f"{c} = :{c}" for c in changes)
                db.session.execute(text(f"UPDATE {table} SET {sets} WHERE id = :id"), {**changes, "id": row["id"]})  # noqa: S608
                done += 1
    return done
