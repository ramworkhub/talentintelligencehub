from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from hiring.core.errors import Forbidden, Unauthorized

# --------------------------------------------------------------------------- roles / permissions

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "platform_admin": {"*"},
    "ta_lead": {
        "requisition:read",
        "requisition:create",
        "requisition:update",
        "requisition:launch",
        "candidate:read",
        "candidate:profile_read",
        "shortlist:decide",
        "approval:decide",
        "interview:read",
        "offer:read",
        "offer:approve",
        "audit:read",
        "sim:run",
        "flag:read",
    },
    "recruiter": {
        "requisition:read",
        "requisition:create",
        "requisition:update",
        "requisition:launch",
        "candidate:read",
        "candidate:profile_read",
        "shortlist:decide",
        "approval:decide",
        "interview:read",
        "offer:read",
        "sim:run",
    },
    "hiring_manager": {
        "requisition:read",
        "requisition:approve",
        "candidate:read",
        "candidate:profile_read",
        "approval:decide",
        "interview:read",
        "offer:read",
        "offer:approve",
    },
    "interviewer": {"candidate:read", "interview:read", "interview:feedback"},
    "auditor": {"candidate:read", "audit:read", "requisition:read", "interview:read", "offer:read"},
}

# Which role may decide which approval kind (docs/orchestration.md §7).
APPROVAL_ROLES: dict[str, set[str]] = {
    "jd_approval": {"hiring_manager", "ta_lead"},
    "shortlist_approval": {"recruiter", "ta_lead"},
    "outreach_approval": {"recruiter", "ta_lead"},
    "interview_confirm": {"recruiter", "ta_lead"},
    "hiring_decision": {"hiring_manager", "ta_lead"},
    "offer_approval": {"ta_lead", "hiring_manager"},
    "offer_release": {"ta_lead"},
}


@dataclass(frozen=True)
class Principal:
    user_id: str
    org_id: str
    email: str
    roles: tuple[str, ...] = field(default_factory=tuple)
    name: str = ""

    def permissions(self) -> set[str]:
        out: set[str] = set()
        for role in self.roles:
            out |= ROLE_PERMISSIONS.get(role, set())
        return out

    def can(self, permission: str) -> bool:
        perms = self.permissions()
        return "*" in perms or permission in perms

    def require(self, permission: str) -> None:
        if not self.can(permission):
            raise Forbidden(f"missing permission: {permission}")


# --------------------------------------------------------------------------- passwords

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + "$".join(
        [
            str(_SCRYPT["n"]),
            str(_SCRYPT["r"]),
            str(_SCRYPT["p"]),
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        ]
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = encoded.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt_b64),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(base64.b64decode(hash_b64)),
        )
        return hmac.compare_digest(digest, base64.b64decode(hash_b64))
    except (ValueError, TypeError):
        return False


# --------------------------------------------------------------------------- tokens


def create_access_token(
    principal: Principal, secret: str, algorithm: str = "HS256", minutes: int = 480
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": principal.user_id,
        "org": principal.org_id,
        "email": principal.email,
        "name": principal.name,
        "roles": list(principal.roles),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=minutes)).timestamp()),
        "jti": secrets.token_hex(8),
        "typ": "access",
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def decode_token(token: str, secret: str, algorithm: str = "HS256") -> Principal:
    try:
        payload = jwt.decode(token, secret, algorithms=[algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise Unauthorized("token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise Unauthorized("invalid token") from exc
    if payload.get("typ") != "access":
        raise Unauthorized("invalid token type")
    return Principal(
        user_id=payload["sub"],
        org_id=payload["org"],
        email=payload.get("email", ""),
        roles=tuple(payload.get("roles", [])),
        name=payload.get("name", ""),
    )


# --------------------------------------------------------------------------- field cipher

try:  # pragma: no cover - exercised only when cryptography is installed
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    _HAVE_CRYPTO = True
except ImportError:  # dev fallback: reversible obfuscation, never used in prod
    _HAVE_CRYPTO = False


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = b""
    counter = 0
    while len(out) < length:
        out += hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        counter += 1
    return out[:length]


class FieldCipher:
    """Encrypts PII at rest. AES-GCM when `cryptography` is present, keyed stream otherwise."""

    PREFIX = "enc1:"

    def __init__(self, key: str, *, allow_insecure: bool = True) -> None:
        self._key = hashlib.sha256(key.encode()).digest()
        self._allow_insecure = allow_insecure

    def encrypt(self, value: str | None) -> str | None:
        if value is None:
            return None
        nonce = secrets.token_bytes(12)
        data = value.encode()
        if _HAVE_CRYPTO:
            ct = AESGCM(self._key).encrypt(nonce, data, None)
        else:
            if not self._allow_insecure:  # pragma: no cover
                raise RuntimeError("cryptography package required for field encryption in prod")
            ct = bytes(a ^ b for a, b in zip(data, _keystream(self._key, nonce, len(data)), strict=True))
        return self.PREFIX + base64.urlsafe_b64encode(nonce + ct).decode()

    def decrypt(self, value: str | None) -> str | None:
        if value is None or not value.startswith(self.PREFIX):
            return value
        raw = base64.urlsafe_b64decode(value[len(self.PREFIX) :])
        nonce, ct = raw[:12], raw[12:]
        if _HAVE_CRYPTO:
            return AESGCM(self._key).decrypt(nonce, ct, None).decode()
        return bytes(a ^ b for a, b in zip(ct, _keystream(self._key, nonce, len(ct)), strict=True)).decode()


def email_fingerprint(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()
