"""Certificado electrónico para remitir los registros Verifactu (subida en la instalación local)."""
import io
import os
import stat
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from app.extensions import db
from app.models import AuditLog
from app.verifactu import certificado
from tests.conftest import login


def _cert(nif="12345678Z", dias=365, desde=-1, org_id=None, nombre="ANA AUTONOMA - 12345678Z"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    attrs = [x509.NameAttribute(NameOID.COUNTRY_NAME, "ES"), x509.NameAttribute(NameOID.SERIAL_NUMBER, f"IDCES-{nif}"),
             x509.NameAttribute(NameOID.COMMON_NAME, nombre)]
    if org_id:
        attrs += [x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ACME SL"),
                  x509.NameAttribute(x509.ObjectIdentifier("2.5.4.97"), f"VATES-{org_id}")]
    ahora = datetime.now(timezone.utc)
    emisor = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "FNMT-RCM"),
                        x509.NameAttribute(NameOID.COMMON_NAME, "AC FNMT Usuarios")])
    cert = (x509.CertificateBuilder().subject_name(x509.Name(attrs)).issuer_name(emisor).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(ahora + timedelta(days=desde))
            .not_valid_after(ahora + timedelta(days=dias)).sign(key, hashes.SHA256()))
    return key, cert


def _p12(key, cert, password=b"secreta", legacy=False):
    if legacy:   # cifrado antiguo (3DES), el de muchas exportaciones de Windows
        enc = (serialization.PrivateFormat.PKCS12.encryption_builder()
               .key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC).hmac_hash(hashes.SHA1()).build(password))
    else:
        enc = serialization.BestAvailableEncryption(password)
    return pkcs12.serialize_key_and_certificates(b"ana", key, cert, None, enc)


@pytest.fixture()
def local(app, tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "LOCAL_MODE", True)
    monkeypatch.setitem(app.config, "VERIFACTU_CERT_PEM", "")
    monkeypatch.setitem(app.config, "VERIFACTU_KEY_PEM", "")
    monkeypatch.setattr(app, "instance_path", str(tmp_path / "instance"))
    return app


def test_guarda_el_certificado_y_lo_usa(local, user):
    from app.verifactu.sender import certificate_configured
    from app.verifactu.service import production_blockers

    assert not certificate_configured()
    assert any("certificado" in b for b in production_blockers())
    key, cert = _cert()
    info = certificado.guardar(_p12(key, cert), "secreta")
    assert info["nif_titular"] == "12345678Z" and info["emisor"] == "FNMT-RCM" and not info["caducado"]
    c_path, k_path = certificado.rutas()
    assert certificate_configured() and certificado.origen() == "local"
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(k_path).st_mode) == 0o600 and stat.S_IMODE(os.stat(c_path).st_mode) == 0o600
        assert stat.S_IMODE(os.stat(os.path.dirname(k_path)).st_mode) == 0o700
    # la clave guardada corresponde al certificado y no lleva contraseña (requests la lee del fichero)
    k2 = serialization.load_pem_private_key(open(k_path, "rb").read(), None)
    assert k2.public_key().public_numbers() == key.public_key().public_numbers()
    assert x509.load_pem_x509_certificate(open(c_path, "rb").read()) == cert
    assert not any("certificado" in b for b in production_blockers())
    est = certificado.estado("12345678Z")
    assert est["configurado"] and est["coincide_con_tu_nif"] and est["avisos"] == []
    from pathlib import Path

    assert not list((Path(local.instance_path) / "verifactu").glob("*.tmp"))


def test_cifrado_antiguo_y_errores_claros(local):
    key, cert = _cert()
    assert certificado.guardar(_p12(key, cert, legacy=True), "secreta")["nif_titular"] == "12345678Z"
    with pytest.raises(certificado.CertificadoError, match="contraseña no es correcta"):
        certificado.guardar(_p12(key, cert), "otra")
    with pytest.raises(certificado.CertificadoError, match="ningún fichero"):
        certificado.guardar(b"", "secreta")
    with pytest.raises(certificado.CertificadoError, match="contraseña no es correcta"):
        certificado.guardar(b"esto no es un certificado", "secreta")
    solo_cert = pkcs12.serialize_key_and_certificates(b"x", None, None, [cert],
                                                      serialization.BestAvailableEncryption(b"secreta"))
    with pytest.raises(certificado.CertificadoError, match="clave privada"):
        certificado.guardar(solo_cert, "secreta")
    k_caducado, c_caducado = _cert(dias=-1, desde=-400)
    with pytest.raises(certificado.CertificadoError, match="caducó"):
        certificado.guardar(_p12(k_caducado, c_caducado), "secreta")
    k_futuro, c_futuro = _cert(desde=10, dias=400)
    with pytest.raises(certificado.CertificadoError, match="no es válido hasta"):
        certificado.guardar(_p12(k_futuro, c_futuro), "secreta")
    # los intentos fallidos no han tocado el que estaba guardado
    assert certificado.estado("12345678Z")["configurado"]


def test_avisos_de_nif_y_caducidad(local):
    key, cert = _cert(nif="00000000T", dias=20)
    certificado.guardar(_p12(key, cert), "secreta")
    est = certificado.estado("12345678Z")
    assert est["coincide_con_tu_nif"] is False
    assert any("no de tu NIF" in a for a in est["avisos"]) and any("caduca en" in a for a in est["avisos"])
    # representante de persona jurídica: vale si el NIF de la entidad es el de las facturas
    key, cert = _cert(nif="00000000T", org_id="B12345674")
    certificado.guardar(_p12(key, cert), "secreta")
    est = certificado.estado("B12345674")
    assert est["coincide_con_tu_nif"] and est["nif_entidad"] == "B12345674" and est["entidad"] == "ACME SL"


def test_en_la_nube_no_se_sube_y_mandan_las_variables(app, tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "LOCAL_MODE", False)
    monkeypatch.setattr(app, "instance_path", str(tmp_path / "instance"))
    key, cert = _cert()
    with pytest.raises(certificado.CertificadoError, match="administrador"):
        certificado.guardar(_p12(key, cert), "secreta")
    pem_c, pem_k = tmp_path / "c.pem", tmp_path / "k.pem"
    pem_c.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem_k.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    monkeypatch.setitem(app.config, "VERIFACTU_CERT_PEM", str(pem_c))
    monkeypatch.setitem(app.config, "VERIFACTU_KEY_PEM", str(pem_k))
    assert certificado.rutas() == (str(pem_c), str(pem_k)) and certificado.origen() == "instalacion"
    assert certificado.estado()["titular"].startswith("ANA")


def test_envio_con_certificado_caducado_no_sale(local, user, monkeypatch):
    from app.verifactu import sender

    key, cert = _cert()
    certificado.guardar(_p12(key, cert), "secreta")
    monkeypatch.setattr(certificado, "leer_instalado", lambda: {"caducado": True, "valido_hasta": "2026-01-01"})
    res = sender.send_pending(user.id)
    assert res["sent"] == 0 and "caducó" in res["error"]


def test_pantalla_web_local(local, client, user):
    login(client, user, local)
    r = client.get("/verifactu/certificado")
    assert r.status_code == 200 and "Subir tu certificado" in r.get_data(as_text=True)
    key, cert = _cert()
    r = client.post("/verifactu/certificado", data={"fichero": (io.BytesIO(_p12(key, cert)), "ana.pfx"),
                                                     "contrasena": "mal"}, content_type="multipart/form-data",
                    follow_redirects=True)
    assert "contraseña no es correcta" in r.get_data(as_text=True) and not certificado.rutas()
    r = client.post("/verifactu/certificado", data={"fichero": (io.BytesIO(_p12(key, cert)), "ana.pfx"),
                                                     "contrasena": "secreta"}, content_type="multipart/form-data",
                    follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Certificado guardado" in html and "ANA AUTONOMA" in html and certificado.rutas()
    registro = AuditLog.query.filter_by(action="verifactu_certificate").all()
    assert registro and all("secreta" not in a.detail for a in registro)
    # quitar pide confirmación
    client.post("/verifactu/certificado/quitar", data={"confirm": "no"})
    assert certificado.rutas()
    client.post("/verifactu/certificado/quitar", data={"confirm": "QUITAR"})
    assert not certificado.rutas()


def test_pantalla_web_en_la_nube(app, client, user, monkeypatch):
    monkeypatch.setitem(app.config, "LOCAL_MODE", False)
    login(client, user, app)
    assert client.get("/verifactu/certificado").status_code == 404
    assert client.post("/verifactu/certificado", data={}).status_code == 404


def test_herramienta_local_del_certificado(local, user, monkeypatch, tmp_path):
    from local import comun as c
    from local.herramientas_locales import LOCALES

    t = LOCALES["certificado_verifactu"]
    est = t.fn(user, {})
    assert est["certificado"]["configurado"] is False and est["verifactu"]["falta_para_produccion"]
    abiertas = []
    monkeypatch.setattr(c, "asegurar_servidor", lambda *a, **k: True)
    monkeypatch.setattr(c, "abrir_url", lambda u: abiertas.append(u) or True)
    monkeypatch.setattr(c, "carpetas_de_usuario", lambda: {"descargas": tmp_path / "dl"})
    (tmp_path / "dl").mkdir()
    (tmp_path / "dl" / "mi certificado.pfx").write_bytes(b"x")
    with local.test_request_context():
        res = t.fn(user, {"accion": "configurar"})
    assert abiertas and abiertas[0].endswith("/verifactu/certificado")
    assert res["ficheros_encontrados"][0]["ruta"].endswith("mi certificado.pfx")
    assert "nunca en el chat" in " ".join(res["que_hace_el_usuario"])
    key, cert = _cert()
    certificado.guardar(_p12(key, cert), "secreta")
    assert t.fn(user, {"accion": "estado"})["certificado"]["coincide_con_tu_nif"] is True
    from app.mcp.tools import ToolError

    with pytest.raises(ToolError, match="QUITAR"):
        t.fn(user, {"accion": "quitar"})
    with local.test_request_context("/mcp"):          # como lo llama el MCP local (mcp_local.py)
        assert t.fn(user, {"accion": "quitar", "confirmacion": "QUITAR"})["quitado"] is True
    assert not certificado.rutas()


def test_claude_no_puede_leer_los_secretos(local, user, monkeypatch, tmp_path):
    from app.mcp.tools import ToolError
    from local import comun as c
    from local.herramientas_locales import LOCALES

    monkeypatch.setenv("GA_HOME", str(tmp_path / "ga"))
    app_dir = tmp_path / "app"
    (app_dir / "instance" / "verifactu").mkdir(parents=True)
    monkeypatch.setattr(c, "APP_DIR", app_dir)
    (tmp_path / "ga").mkdir()
    secretos = [tmp_path / "ga" / "credenciales.json", app_dir / ".env", app_dir / ".env.local",
                app_dir / "instance" / "verifactu" / "notas.txt", app_dir / "instance" / "app.json"]
    for p in secretos:
        p.write_text("secreto")
    enlace = tmp_path / "atajo.txt"
    try:
        enlace.symlink_to(app_dir / ".env")
        secretos.append(enlace)
    except OSError:
        pass
    leer = LOCALES["leer_archivo"].fn
    for p in secretos:
        with pytest.raises(ToolError, match="protegidos"):
            leer(user, {"ruta": str(p)})
    normal = tmp_path / "factura.txt"
    normal.write_text("Factura 1")
    assert leer(user, {"ruta": str(normal)})["texto"] == "Factura 1"
    db.session.rollback()


def test_aviso_de_certificado_en_produccion(local, user):
    from app.models import UserSettings
    from local.avisos import calcular

    s = UserSettings.query.filter_by(user_id=user.id).first()
    assert not [a for a in calcular(user, 2) if a["tipo"] == "certificado"]     # Verifactu sin activar: nada
    s.verifactu_enabled, s.verifactu_environment = True, "produccion"
    db.session.commit()
    avisos = [a for a in calcular(user, 2) if a["tipo"] == "certificado"]
    assert avisos and "no hay certificado" in avisos[0]["texto"]
    key, cert = _cert(dias=10)
    certificado.guardar(_p12(key, cert), "secreta")
    avisos = [a for a in calcular(user, 2) if a["tipo"] == "certificado"]
    assert avisos and "caduca en" in avisos[0]["texto"] and avisos[0]["herramientas"] == ["certificado_verifactu"]
    key, cert = _cert(dias=300)
    certificado.guardar(_p12(key, cert), "secreta")
    assert not [a for a in calcular(user, 2) if a["tipo"] == "certificado"]
