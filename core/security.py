"""Хеширование паролей/PIN: PBKDF2-HMAC-SHA256 + случайная соль."""

from __future__ import annotations

import hashlib
import hmac
import secrets

PBKDF2_ITERATIONS = 240_000
SALT_BYTES = 16
HASH_NAME = "sha256"


def make_salt() -> str:
    """Случайная соль в hex-виде."""
    return secrets.token_hex(SALT_BYTES)


def hash_password(password: str, salt: str) -> str:
    """Hex-хеш пароля с указанной солью."""
    digest = hashlib.pbkdf2_hmac(
        HASH_NAME,
        password.encode("utf-8"),
        bytes.fromhex(salt),
        PBKDF2_ITERATIONS,
    )
    return digest.hex()


def verify_password(password: str, salt: str, expected_hash: str) -> bool:
    """Сравнение введённого пароля с сохранённым хешем (constant-time)."""
    try:
        actual = hash_password(password, salt)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected_hash)
