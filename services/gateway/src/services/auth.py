"""stdlib-only auth: pbkdf2 password hashes + HMAC-signed expiring bearer token."""
import base64
import hashlib
import hmac
import json
import os
import time

ITERS = 200_000


def _secret() -> bytes:
    return os.getenv("JWT_SECRET", "dev-secret-change-me").encode()  # ponytail: set JWT_SECRET in k8s Secret


def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    return salt.hex() + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, ITERS).hex()


def check_pw(pw: str, stored: str) -> bool:
    salt, h = stored.split("$")
    return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), ITERS).hex(), h)


def _sig(body: str) -> str:
    return hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()


def make_token(uid: str, ttl: int | None = None) -> str:
    ttl = ttl if ttl is not None else int(os.getenv("TOKEN_TTL_S", "86400"))
    body = base64.urlsafe_b64encode(json.dumps({"sub": uid, "exp": int(time.time()) + ttl}).encode()).decode()
    return f"{body}.{_sig(body)}"


def parse_token(tok: str) -> str | None:
    try:
        body, sig = tok.split(".")
        if not hmac.compare_digest(sig, _sig(body)):
            return None
        d = json.loads(base64.urlsafe_b64decode(body))
        return d["sub"] if d["exp"] > time.time() else None
    except Exception:
        return None
