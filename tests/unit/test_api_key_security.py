import pytest

from llm_gateway.core.security import (
    generate_api_key,
    hash_api_key,
    verify_api_key,
)

PEPPER = "test-only-secret-pepper-0123456789abcdef"


def test_generates_secure_api_key():
    result = generate_api_key(PEPPER)

    assert result.raw_key.startswith("lgw_")
    assert len(result.key_prefix) == 20
    assert result.raw_key.startswith(result.key_prefix)
    assert len(result.key_hash) == 64
    assert result.raw_key != result.key_hash


def test_generated_keys_are_unique():
    first = generate_api_key(PEPPER)
    second = generate_api_key(PEPPER)

    assert first.raw_key != second.raw_key
    assert first.key_hash != second.key_hash


def test_hash_is_deterministic():
    raw_key = generate_api_key(PEPPER).raw_key

    first_hash = hash_api_key(raw_key, PEPPER)
    second_hash = hash_api_key(raw_key, PEPPER)

    assert first_hash == second_hash


def test_valid_key_verifies():
    generated = generate_api_key(PEPPER)

    assert verify_api_key(
        generated.raw_key,
        generated.key_hash,
        PEPPER,
    )


def test_wrong_key_does_not_verify():
    generated = generate_api_key(PEPPER)
    another_key = generate_api_key(PEPPER)

    assert not verify_api_key(
        another_key.raw_key,
        generated.key_hash,
        PEPPER,
    )


def test_wrong_pepper_does_not_verify():
    generated = generate_api_key(PEPPER)

    assert not verify_api_key(
        generated.raw_key,
        generated.key_hash,
        "different-secret-pepper-0123456789",
    )


def test_invalid_key_format_is_rejected():
    with pytest.raises(ValueError, match="Invalid API key format"):
        hash_api_key("invalid-key", PEPPER)


def test_weak_pepper_is_rejected():
    with pytest.raises(ValueError, match="at least 32 bytes"):
        generate_api_key("weak")
