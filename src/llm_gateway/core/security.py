"""Cryptographically secure gateway API-key utilities."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass

API_KEY_PREFIX = "lgw_"
API_KEY_LOOKUP_LENGTH = 20
API_KEY_RANDOM_BYTES = 32
MIN_PEPPER_LENGTH = 32


@dataclass(frozen=True, slots=True)
class GeneratedAPIKey:
    """API key material returned only during key creation."""

    raw_key: str
    key_prefix: str
    key_hash: str


def _validate_pepper(pepper: str) -> None:
    if len(pepper.encode("utf-8")) < MIN_PEPPER_LENGTH:
        raise ValueError("API key pepper must contain at least 32 bytes.")


def generate_api_key(pepper: str) -> GeneratedAPIKey:
    """
    Generate a random API key.

    The raw key must only be displayed once to the client.
    """

    _validate_pepper(pepper)

    random_part = secrets.token_urlsafe(API_KEY_RANDOM_BYTES)
    raw_key = f"{API_KEY_PREFIX}{random_part}"

    return GeneratedAPIKey(
        raw_key=raw_key,
        key_prefix=raw_key[:API_KEY_LOOKUP_LENGTH],
        key_hash=hash_api_key(raw_key, pepper),
    )


def hash_api_key(raw_key: str, pepper: str) -> str:
    """Calculate the HMAC-SHA256 digest of an API key."""

    _validate_pepper(pepper)

    if not raw_key.startswith(API_KEY_PREFIX):
        raise ValueError("Invalid API key format.")

    return hmac.new(
        pepper.encode("utf-8"),
        raw_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_api_key(
    raw_key: str,
    expected_hash: str,
    pepper: str,
) -> bool:
    """Verify an API key using constant-time digest comparison."""

    try:
        actual_hash = hash_api_key(raw_key, pepper)
    except ValueError:
        return False

    return hmac.compare_digest(actual_hash, expected_hash)
