import pyotp
import pytest

from app import create_app
from app.auth.routes import ensure_user_rows
from app.extensions import db
from app.models import TaxProfile, User
from app.security import decrypt_secret, hash_password

PASSWORD = "SuperSegura1234"


@pytest.fixture()
def app(tmp_path):
    app = create_app("testing")
    app.config["UPLOAD_FOLDER"] = str(tmp_path / "uploads")
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def make_user(email="ana@example.com", role="user", complete=True, accepted=True):
    """Usuario de pruebas. Con ``accepted`` ya ha aceptado las condiciones de uso vigentes."""
    from app.legal.operator import LEGAL_VERSION
    from app.models import utcnow

    u = User(email=email, name="Ana Autónoma", password_hash=hash_password(PASSWORD), role=role)
    if accepted:
        u.terms_version, u.terms_accepted_at = LEGAL_VERSION, utcnow()
    db.session.add(u)
    db.session.flush()
    ensure_user_rows(u)
    db.session.flush()
    if complete:
        p = TaxProfile.query.filter_by(user_id=u.id).first()
        p.nif, p.nombre_fiscal = "12345678Z", "Ana Autónoma"
        p.direccion, p.codigo_postal, p.municipio, p.provincia = "Calle Mayor 1", "28013", "Madrid", "Madrid"
    db.session.commit()
    return u


def login(client, user, app):
    """Full login: password → 2FA setup (first time) → recovery codes → logged in."""
    r = client.post("/login", data={"email": user.email, "password": PASSWORD})
    assert r.status_code == 302
    if "/2fa/configurar" in r.headers["Location"]:
        client.get("/2fa/configurar")
        db.session.refresh(user)
        secret = decrypt_secret(user.totp_secret_enc)
        r = client.post("/2fa/configurar", data={"code": pyotp.TOTP(secret).now()})
        assert "/2fa/codigos" in r.headers["Location"], r.headers["Location"]
        client.get("/2fa/codigos")
        r = client.post("/2fa/codigos/continuar")
    else:
        db.session.refresh(user)
        secret = decrypt_secret(user.totp_secret_enc)
        r = client.post("/2fa/verificar", data={"code": pyotp.TOTP(secret).now()})
    assert r.status_code == 302 and "/inicio" in r.headers["Location"], r.headers.get("Location")
    return secret


@pytest.fixture()
def user(app):
    return make_user()


@pytest.fixture()
def auth_client(client, user, app):
    login(client, user, app)
    return client


def certificado_de_prueba(app, tmp_path, nif="12345678Z"):
    """Certificado electrónico válido (autofirmado) en PEM y configurado como el de la instalación."""
    from cryptography.hazmat.primitives import serialization

    from tests.test_verifactu_certificado import _cert

    key, cert = _cert(nif=nif)
    pem_c, pem_k = tmp_path / "cert.pem", tmp_path / "key.pem"
    pem_c.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem_k.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    app.config.update(VERIFACTU_CERT_PEM=str(pem_c), VERIFACTU_KEY_PEM=str(pem_k))
    return pem_c, pem_k
