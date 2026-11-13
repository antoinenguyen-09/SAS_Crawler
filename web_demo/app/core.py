"""Core helpers: config, password hashing, hand-rolled JWT (HS256). No external deps."""
import base64
import hashlib
import hmac
import json
import os
import time
import uuid

SECRET_KEY = os.environ.get("DEMO_SECRET", "sas-crawler-demo-secret")
TOKEN_TTL = 60 * 60 * 8          # access token 8h
REFRESH_TTL = 60 * 60 * 24 * 7   # refresh token 7d
DEMO_2FA_CODE = "123456"         # fixed demo OTP code


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64d(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def hash_password(password: str, salt: str = None) -> str:
    salt = salt or uuid.uuid4().hex
    digest = hashlib.sha256((salt + password).encode()).hexdigest()
    return salt + "$" + digest


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.sha256((salt + password).encode()).hexdigest()
    return hmac.compare_digest(candidate, digest)


def make_token(payload: dict, ttl: int = TOKEN_TTL, kind: str = "access") -> str:
    body = dict(payload)
    now = int(time.time())
    body.update({"iat": now, "exp": now + ttl, "kind": kind, "jti": uuid.uuid4().hex[:12]})
    head = _b64e(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    pay = _b64e(json.dumps(body, separators=(",", ":")).encode())
    signing = head + "." + pay
    sig = _b64e(hmac.new(SECRET_KEY.encode(), signing.encode(), hashlib.sha256).digest())
    return signing + "." + sig


def decode_token(token: str):
    """Return payload dict or None if invalid/expired."""
    try:
        signing, sig = token.rsplit(".", 1)
        expect = _b64e(hmac.new(SECRET_KEY.encode(), signing.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expect):
            return None
        payload = json.loads(_b64d(signing.split(".", 1)[1]))
        if payload.get("exp", 0) < time.time():
            return None
        return payload
    except Exception:
        return None


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
