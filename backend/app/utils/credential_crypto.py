"""Authenticated AES-256-GCM encryption and masking helpers for runtime API credentials."""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.utils.errors import ConfigurationError

_ALGORITHM = "AES-256-GCM"


def _derive_aes256_key(master_key: str) -> bytes:
    """Derive a 32-byte AES-256 key from INTEGRATION_ENCRYPTION_KEY."""
    cleaned = str(master_key or "").strip()
    if len(cleaned) < 16:
        raise ConfigurationError(
            message=(
                "INTEGRATION_ENCRYPTION_KEY is missing or too short (minimum 16 characters) "
                "for encrypted runtime credential storage."
            )
        )

    # Support 64-char hex keys directly
    if len(cleaned) == 64:
        try:
            raw = bytes.fromhex(cleaned)
            if len(raw) == 32:
                return raw
        except ValueError:
            pass

    # Support base64 / urlsafe-base64 32-byte keys directly
    if len(cleaned) in {43, 44}:
        for decoder in (base64.urlsafe_b64decode, base64.b64decode):
            try:
                padded = cleaned + "=" * ((4 - len(cleaned) % 4) % 4)
                raw = decoder(padded.encode("ascii"))
                if len(raw) == 32:
                    return raw
            except (binascii.Error, ValueError):
                pass

    # Domain-separated SHA-256 derivation for strong passphrase keys
    return hashlib.sha256(f"cinemate-integration-aes256gcm-v1:{cleaned}".encode("utf-8")).digest()


def encrypt_credential(plaintext: str, master_key: str, *, key_version: int = 1) -> dict[str, Any]:
    """Encrypt a plaintext API credential using AES-256-GCM with a random 96-bit nonce."""
    secret = str(plaintext or "").strip()
    if not secret:
        raise ValueError("Credential plaintext must be a non-empty string.")

    aes_key = _derive_aes256_key(master_key)
    nonce = os.urandom(12)
    aad = f"cinemate-integration-v{int(key_version)}".encode("utf-8")
    ciphertext = AESGCM(aes_key).encrypt(nonce, secret.encode("utf-8"), aad)
    return {
        "alg": _ALGORITHM,
        "key_version": int(key_version),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }


def decrypt_credential(envelope: dict[str, Any], master_key: str) -> str:
    """Decrypt an AES-256-GCM credential envelope."""
    if not isinstance(envelope, dict) or envelope.get("alg") != _ALGORITHM:
        raise ConfigurationError(message="Unsupported encrypted credential format.")

    aes_key = _derive_aes256_key(master_key)
    key_version = int(envelope.get("key_version", 1))
    aad = f"cinemate-integration-v{key_version}".encode("utf-8")
    try:
        nonce = base64.b64decode(str(envelope.get("nonce", "")).encode("ascii"))
        ciphertext = base64.b64decode(str(envelope.get("ciphertext", "")).encode("ascii"))
        plaintext = AESGCM(aes_key).decrypt(nonce, ciphertext, aad)
        return plaintext.decode("utf-8")
    except (InvalidTag, ValueError, binascii.Error) as exc:
        raise ConfigurationError(
            message="Unable to decrypt stored integration credential. Verify INTEGRATION_ENCRYPTION_KEY."
        ) from exc


def mask_credential(secret: str) -> str:
    """Return a non-reversible masked key identifier for admin UI display."""
    cleaned = str(secret or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 6:
        return "••••"
    return f"••••{cleaned[-4:]}"
