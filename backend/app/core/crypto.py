"""Encryption of API keys at rest. Swap KeyCipher for a KMS-backed one later."""

import re
from typing import Protocol

from cryptography.fernet import Fernet, InvalidToken


class CryptoConfigError(Exception):
    pass


class KeyCipher(Protocol):
    def encrypt(self, plaintext: str) -> bytes: ...
    def decrypt(self, ciphertext: bytes) -> str: ...


class FernetCipher:
    """Fernet is AES-128-CBC + HMAC. master_key: output of Fernet.generate_key()."""

    def __init__(self, master_key: str) -> None:
        self._fernet = Fernet(master_key.encode()) if master_key else None

    def _f(self) -> Fernet:
        if self._fernet is None:
            raise CryptoConfigError("INHOUSE_MASTER_KEY is not set")
        return self._fernet

    def encrypt(self, plaintext: str) -> bytes:
        return self._f().encrypt(plaintext.encode())

    def decrypt(self, ciphertext: bytes) -> str:
        try:
            return self._f().decrypt(ciphertext).decode()
        except InvalidToken as e:
            raise CryptoConfigError("stored key cannot be decrypted (wrong master key?)") from e


def last4(key: str) -> str:
    return re.sub(r"\s", "", key)[-4:]
