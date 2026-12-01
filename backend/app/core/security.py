"""Cryptographic primitives: Argon2id, JWT, Fernet sealing, Ed25519 identities, Shamir sharing, AES-GCM."""
import base64, hashlib, json, os, secrets, time, uuid
from pathlib import Path
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidSignature
from app.core.config import get_settings

_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False


# ------------------------------------------------------------------ JWT
def make_token(user_id: int, jti: str | None = None) -> tuple[str, str, int]:
    s = get_settings()
    jti = jti or uuid.uuid4().hex
    exp = int(time.time()) + s.jwt_ttl_minutes * 60
    return jwt.encode({"sub": str(user_id), "jti": jti, "exp": exp, "iat": int(time.time())}, s.jwt_secret, algorithm="HS256"), jti, exp


def decode_token(token: str) -> dict:
    return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])


# ------------------------------------------------------------------ sealing (answer keys, randomness seeds)
def _fernet() -> Fernet:
    key = hashlib.sha256(("pz-seal|" + get_settings().master_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def seal(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def unseal(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


def sha256_hex(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


# ------------------------------------------------------------------ Ed25519 identities (SIMULATED hardware token)
def _keydir() -> Path:
    d = get_settings().keystore_dir / "keys"
    d.mkdir(parents=True, exist_ok=True)
    return d


def generate_identity(user_id: int) -> tuple[str, str]:
    """Creates a key pair. The private key goes to the simulated device keystore (a file outside the DB)."""
    priv = Ed25519PrivateKey.generate()
    (_keydir() / f"{user_id}.pem").write_bytes(priv.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    os.chmod(_keydir() / f"{user_id}.pem", 0o600)
    pub = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return pub, sha256_hex(pub)[:32]


def sign(user_id: int, message: str) -> str:
    path = _keydir() / f"{user_id}.pem"
    priv = serialization.load_pem_private_key(path.read_bytes(), None)
    return base64.b64encode(priv.sign(message.encode())).decode()


def verify_signature(public_pem: str, signature_b64: str, message: str) -> bool:
    try:
        pub = serialization.load_pem_public_key(public_pem.encode())
        assert isinstance(pub, Ed25519PublicKey)
        pub.verify(base64.b64decode(signature_b64), message.encode())
        return True
    except (InvalidSignature, Exception):
        return False


# ------------------------------------------------------------------ Shamir secret sharing over GF(p), p = 2^521-1
_P = 2**521 - 1


def shamir_split(secret: bytes, n: int, k: int) -> list[tuple[int, int]]:
    s = int.from_bytes(secret, "big")
    coeffs = [s] + [secrets.randbelow(_P) for _ in range(k - 1)]
    return [(x, sum(c * pow(x, i, _P) for i, c in enumerate(coeffs)) % _P) for x in range(1, n + 1)]


def shamir_combine(shares: list[tuple[int, int]], length: int = 32) -> bytes:
    total = 0
    for j, (xj, yj) in enumerate(shares):
        num = den = 1
        for m, (xm, _) in enumerate(shares):
            if m != j:
                num = num * (-xm) % _P
                den = den * (xj - xm) % _P
        total = (total + yj * num * pow(den, -1, _P)) % _P
    return total.to_bytes(length, "big") if total < 2 ** (8 * length) else b"\x00" * length


def share_dir() -> Path:
    d = get_settings().keystore_dir / "shares"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------ package encryption
def aes_encrypt(key: bytes, plaintext: bytes, aad: bytes) -> tuple[bytes, bytes]:
    nonce = secrets.token_bytes(12)
    return AESGCM(key).encrypt(nonce, plaintext, aad), nonce


def aes_decrypt(key: bytes, ciphertext: bytes, nonce: bytes, aad: bytes) -> bytes:
    return AESGCM(key).decrypt(nonce, ciphertext, aad)
