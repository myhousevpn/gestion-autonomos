"""Titular del servicio y versión de los textos legales.

El titular (quien aloja la aplicación y da de alta a los usuarios) es a la vez:
* el prestador del servicio de la sociedad de la información (art. 10 de la Ley 34/2002, LSSI): aviso legal;
* el responsable del tratamiento de los datos de las cuentas (art. 13 RGPD);
* el encargado del tratamiento de los datos que cada usuario introduce de sus clientes, proveedores y
  trabajadores (art. 28 RGPD).

Sus datos no están en el código: se configuran en el ``.env`` (OPERATOR_*).
"""
from __future__ import annotations

from flask import current_app

# Versión de las condiciones de uso y de la política de privacidad. Al cambiarla, la app vuelve a pedir
# la aceptación a cada usuario en su siguiente acceso (queda registrada con fecha en su cuenta).
LEGAL_VERSION = "2026-12"
LEGAL_DATE = "17 de diciembre de 2026"

REQUIRED = {
    "OPERATOR_NAME": "nombre o razón social del titular",
    "OPERATOR_NIF": "NIF del titular",
    "OPERATOR_ADDRESS": "domicilio del titular",
    "OPERATOR_EMAIL": "correo electrónico de contacto",
}


def operator() -> dict:
    cfg = current_app.config
    return {
        "name": cfg.get("OPERATOR_NAME") or "",
        "nif": cfg.get("OPERATOR_NIF") or "",
        "address": cfg.get("OPERATOR_ADDRESS") or "",
        "email": cfg.get("OPERATOR_EMAIL") or "",
        "registry": cfg.get("OPERATOR_REGISTRY") or "",
        "dpo": cfg.get("DPO_CONTACT") or "",
        "hosting": cfg.get("HOSTING_PROVIDER") or "",
        "hosting_location": cfg.get("HOSTING_LOCATION") or "",
        "transfers": cfg.get("HOSTING_TRANSFERS") or "",
        "professional": cfg.get("OPERATOR_PROFESSIONAL") or "",
        "pricing": cfg.get("OPERATOR_PRICING") or "",
        "version": LEGAL_VERSION,
        "date": LEGAL_DATE,
        "complete": not missing(),
    }


def missing() -> list[str]:
    """Datos obligatorios del titular que faltan por configurar (vacío = todo en orden)."""
    cfg = current_app.config
    return [f"{var} ({label})" for var, label in REQUIRED.items() if not (cfg.get(var) or "").strip()]
