"""How the hub listens: data/hub.json, written by `python -m hub init`. Everything else is a setting in the panel."""
import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

from . import db

DEFAULTS = {"host": "0.0.0.0", "port": 8443, "tls": "self", "cert": "", "key": "", "legacy_port": 0}


def load():
    try:
        return {**DEFAULTS, **json.loads((db.DATA / "hub.json").read_text())}
    except FileNotFoundError:
        return {**DEFAULTS, "tls": "none"}


def save(**values):
    db.DATA.mkdir(parents=True, exist_ok=True)
    (db.DATA / "hub.json").write_text(json.dumps({**DEFAULTS, **values}, indent=2))


def certificate():
    """(cert, key) paths. The self-signed pair is made once: agents pin it."""
    settings = load()
    if settings["tls"] == "files":
        return settings["cert"], settings["key"]
    cert, key = db.DATA / "tls.crt", db.DATA / "tls.key"
    if not cert.exists():
        _make(cert, key)
    return str(cert), str(key)


def _make(cert_path, key_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "backup-hub")])
    start = datetime.now(timezone.utc) - timedelta(days=1)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(start)
            .not_valid_after(start + timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("backup-hub")]), False)
            .sign(key, hashes.SHA256()))
    descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def fingerprints():
    """(sha256 of the certificate in hex for the agent, sha256 of the public key in base64 for curl)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    cert = x509.load_pem_x509_certificate(open(certificate()[0], "rb").read())
    public = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    whole = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    return whole, base64.b64encode(hashlib.sha256(public).digest()).decode()
