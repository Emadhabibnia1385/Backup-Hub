"""Passwords, tokens, stored secrets, and the encryption of archives that leave the hub."""
import hashlib
import hmac
import json
import os
import secrets

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from . import db

KDF_ROUNDS = 600_000
DECRYPT_COMMAND = f"openssl enc -d -aes-256-cbc -pbkdf2 -iter {KDF_ROUNDS} -md sha256 -in FILE.enc -out FILE.tar.gz"


def hash_password(password):
    salt = os.urandom(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=2 ** 26)
    return f"{salt.hex()}:{key.hex()}"


_DUMMY = hash_password(secrets.token_hex(8))


def check_password(password, stored):
    """`stored` None costs the same time, so a wrong user name cannot be told from a wrong password."""
    salt, key = (stored or _DUMMY).split(":")
    seen = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 15, r=8, p=1, maxmem=2 ** 26)
    return hmac.compare_digest(seen.hex(), key) and stored is not None


def new_token():
    return secrets.token_urlsafe(32)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _fernet():
    path = db.DATA / "secret.key"
    try:
        return Fernet(path.read_bytes())
    except FileNotFoundError:
        db.DATA.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return Fernet(path.read_bytes())
        key = Fernet.generate_key()
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(key)
        return Fernet(key)


def seal(data):
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def unseal(text):
    if not text:
        return {}
    try:
        return json.loads(_fernet().decrypt(text.encode()))
    except InvalidToken:
        raise RuntimeError("secret.key does not match this database") from None


def encrypt_file(source, target, password):
    """The format of `openssl enc`, so a backup opens on any server even when the hub is gone."""
    salt = os.urandom(8)
    material = PBKDF2HMAC(hashes.SHA256(), 48, salt, KDF_ROUNDS).derive(password.encode())
    cipher = Cipher(algorithms.AES(material[:32]), modes.CBC(material[32:])).encryptor()
    pad = padding.PKCS7(128).padder()
    with open(source, "rb") as src, open(target, "wb") as dst:
        dst.write(b"Salted__" + salt)
        while block := src.read(1 << 20):
            dst.write(cipher.update(pad.update(block)))
        dst.write(cipher.update(pad.finalize()) + cipher.finalize())
