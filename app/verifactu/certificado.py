"""Certificado electrónico con el que se remiten los registros Verifactu a la AEAT.

Dos formas de configurarlo:

* **Instalación en la nube** (varios usuarios): el administrador indica las rutas de los ficheros PEM en
  ``VERIFACTU_CERT_PEM`` y ``VERIFACTU_KEY_PEM`` (certificado de la instalación o de un colaborador social).
* **Instalación local** (``LOCAL_MODE``, un solo usuario): el propio usuario sube su certificado (.p12 o .pfx) desde
  la web local y escribe la contraseña allí. Se guarda convertido a PEM en ``instance/verifactu/`` con permisos solo
  para el usuario del sistema. La contraseña no se guarda y nunca pasa por Claude.

La clave privada tiene que quedar sin cifrar en disco porque el envío (``requests``) la lee de un fichero; por eso
la carpeta es privada y no entra en las copias de seguridad de la base de datos ni en la exportación de datos.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app

CERT = "certificado.pem"
CLAVE = "clave.pem"
AVISO_CADUCIDAD_DIAS = 30
_NIF = re.compile(r"(?<![0-9A-Z])([0-9XYZKLM][0-9]{7}[A-Z]|[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J])(?![0-9A-Z])")


class CertificadoError(Exception):
    pass


def carpeta() -> Path:
    return Path(current_app.instance_path) / "verifactu"


def subida_permitida() -> bool:
    """Solo en la instalación local: en la nube el certificado es de la instalación y lo pone el administrador."""
    return bool(current_app.config.get("LOCAL_MODE"))


def rutas() -> tuple[str, str] | None:
    """(certificado, clave) con los que se remite, o None si no hay. Mandan las variables de entorno."""
    cfg = current_app.config
    if cfg.get("VERIFACTU_CERT_PEM") and cfg.get("VERIFACTU_KEY_PEM"):
        return cfg["VERIFACTU_CERT_PEM"], cfg["VERIFACTU_KEY_PEM"]
    if subida_permitida():
        c, k = carpeta() / CERT, carpeta() / CLAVE
        if c.is_file() and k.is_file():
            return str(c), str(k)
    return None


def origen() -> str:
    cfg = current_app.config
    if cfg.get("VERIFACTU_CERT_PEM") and cfg.get("VERIFACTU_KEY_PEM"):
        return "instalacion"
    return "local" if rutas() else ""


# ---------------------------------------------------------------------------------------------------------------
# Lectura y comprobaciones
# ---------------------------------------------------------------------------------------------------------------
def _atributo(nombre, oid) -> str:
    try:
        valores = nombre.get_attributes_for_oid(oid)
    except Exception:  # noqa: BLE001
        return ""
    return str(valores[0].value).strip() if valores else ""


def _nif_de(texto: str) -> str:
    m = _NIF.search((texto or "").upper().replace(" ", ""))
    return m.group(1) if m else ""


def describir(cert) -> dict:
    """Datos legibles de un certificado X.509 (cryptography)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import NameOID

    s, i = cert.subject, cert.issuer
    org_id = _atributo(s, x509.ObjectIdentifier("2.5.4.97"))   # organizationIdentifier: VATES-B12345678
    serie = _atributo(s, NameOID.SERIAL_NUMBER)                # IDCES-12345678Z
    cn = _atributo(s, NameOID.COMMON_NAME)
    desde = cert.not_valid_before_utc
    hasta = cert.not_valid_after_utc
    ahora = datetime.now(timezone.utc)
    return {
        "titular": cn or _atributo(s, NameOID.ORGANIZATION_NAME),
        "nif_titular": _nif_de(serie) or _nif_de(cn),
        "entidad": _atributo(s, NameOID.ORGANIZATION_NAME) if org_id else "",
        "nif_entidad": _nif_de(org_id),
        "emisor": _atributo(i, NameOID.ORGANIZATION_NAME) or _atributo(i, NameOID.COMMON_NAME),
        "valido_desde": desde.date().isoformat(),
        "valido_hasta": hasta.date().isoformat(),
        "dias_restantes": (hasta - ahora).days,
        "caducado": hasta <= ahora,
        "aun_no_valido": desde > ahora,
        "huella_sha256": cert.fingerprint(hashes.SHA256()).hex(":").upper(),
    }


def _comprobar(cert, clave) -> None:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    if clave is None:
        raise CertificadoError("El fichero no incluye la clave privada. Al exportar el certificado desde el navegador "
                               "o desde Windows, marca «Exportar la clave privada» (formato .pfx o .p12).")
    if cert is None:
        raise CertificadoError("El fichero no contiene ningún certificado.")
    pub = lambda k: k.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)  # noqa: E731
    if pub(clave.public_key()) != pub(cert.public_key()):
        raise CertificadoError("La clave privada no corresponde al certificado.")
    info = describir(cert)
    if info["caducado"]:
        raise CertificadoError(f"El certificado caducó el {info['valido_hasta']}. Renuévalo (en la FNMT o en tu "
                               "entidad emisora) y sube el nuevo.")
    if info["aun_no_valido"]:
        raise CertificadoError(f"El certificado no es válido hasta el {info['valido_desde']}.")


def leer_p12(datos: bytes, contrasena: str):
    """(clave, certificado, cadena) de un .p12/.pfx. Errores con un mensaje que se puede enseñar al usuario."""
    from cryptography.hazmat.primitives.serialization import pkcs12

    if not datos:
        raise CertificadoError("No has elegido ningún fichero.")
    try:
        clave, cert, cadena = pkcs12.load_key_and_certificates(datos, (contrasena or "").encode("utf-8") or None)
    except ValueError:
        raise CertificadoError("No se ha podido abrir: la contraseña no es correcta o el fichero no es un "
                               "certificado .p12/.pfx.") from None
    except Exception as exc:  # noqa: BLE001 — p. ej. cifrados antiguos que la biblioteca no admite
        raise CertificadoError(f"No se ha podido leer el certificado ({exc.__class__.__name__}). Vuelve a "
                               "exportarlo desde el navegador o desde Windows en formato .pfx.") from None
    _comprobar(cert, clave)
    return clave, cert, list(cadena or [])


# ---------------------------------------------------------------------------------------------------------------
# Guardar, quitar y estado
# ---------------------------------------------------------------------------------------------------------------
def _escribir_privado(path: Path, datos: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # 600 desde el primer byte
    with os.fdopen(fd, "wb") as fh:
        fh.write(datos)
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def guardar(datos: bytes, contrasena: str) -> dict:
    """Comprueba el .p12/.pfx y lo deja listo para remitir (certificado y cadena, y clave privada, en PEM)."""
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

    if not subida_permitida():
        raise CertificadoError("En esta instalación el certificado lo configura el administrador.")
    clave, cert, cadena = leer_p12(datos, contrasena)
    destino = carpeta()
    destino.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(destino, 0o700)
    pem_cert = cert.public_bytes(Encoding.PEM) + b"".join(c.public_bytes(Encoding.PEM) for c in cadena)
    pem_clave = clave.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    _escribir_privado(destino / CLAVE, pem_clave)
    _escribir_privado(destino / CERT, pem_cert)
    return describir(cert)


def quitar() -> bool:
    if not subida_permitida():
        raise CertificadoError("En esta instalación el certificado lo configura el administrador.")
    hecho = False
    for nombre in (CERT, CLAVE):
        p = carpeta() / nombre
        if p.exists():
            p.unlink()
            hecho = True
    return hecho


def leer_instalado() -> dict | None:
    """Datos del certificado con el que se remite (o None si no hay o no se puede leer)."""
    from cryptography import x509

    r = rutas()
    if not r:
        return None
    try:
        cert = x509.load_pem_x509_certificate(Path(r[0]).read_bytes())
    except (OSError, ValueError) as exc:
        return {"error": f"No se puede leer el certificado configurado: {exc}"}
    return describir(cert)


def estado(nif_obligado: str | None = None) -> dict:
    """Resumen para la web y para Claude: si hay certificado, de quién es, hasta cuándo vale y si encaja con el NIF
    con el que se emiten las facturas."""
    info = leer_instalado()
    out: dict = {"configurado": bool(info) and not (info or {}).get("error"), "origen": origen(),
                 "se_puede_subir_aqui": subida_permitida()}
    if not info:
        return out
    out.update(info)
    avisos = []
    if info.get("error"):
        avisos.append(info["error"])
    elif info["caducado"]:
        avisos.append(f"El certificado caducó el {info['valido_hasta']}: la AEAT rechazará los envíos. Sube uno "
                      "renovado.")
    elif info["dias_restantes"] <= AVISO_CADUCIDAD_DIAS:
        avisos.append(f"El certificado caduca en {info['dias_restantes']} días ({info['valido_hasta']}). Renuévalo "
                      "antes para no interrumpir los envíos a la AEAT.")
    nif = (nif_obligado or "").strip().upper()
    if nif and not info.get("error"):
        out["coincide_con_tu_nif"] = nif in {info.get("nif_titular"), info.get("nif_entidad")}
        if not out["coincide_con_tu_nif"]:
            avisos.append(f"El certificado es de {info.get('titular') or 'otra persona'} "
                          f"({info.get('nif_entidad') or info.get('nif_titular') or 'NIF desconocido'}), no de tu NIF "
                          f"({nif}). Solo sirve si ese titular es tu representante o colaborador social autorizado "
                          "ante la AEAT; si no, la AEAT rechazará los envíos.")
    out["avisos"] = avisos
    return out
