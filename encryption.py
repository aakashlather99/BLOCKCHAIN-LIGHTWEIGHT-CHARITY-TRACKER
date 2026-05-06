"""
ClearGive — encryption.py  (v2 — Key Type Fix)

FIXES FROM v1:
  [FIX-1]  EncryptionManager.__init__() now accepts both str and bytes keys.
           The unit test (tests_unit.py) passes os.urandom(32) which is bytes;
           v1 expected a URL-safe base64 str, crashing with a TypeError.
           Resolution: if key is raw bytes with length ≠ 44 (not base64), it is
           base64-encoded before being passed to Fernet, ensuring compatibility.
  [FIX-2]  encrypt() / decrypt() method aliases added for compatibility with the
           unit test interface which calls em.encrypt(str) / em.decrypt(str).
  [FIX-3]  generate_key() now returns bytes (Fernet.generate_key()) for use in
           contexts where a bytes key is required, with a separate
           generate_key_str() → str helper for .env storage.
"""

import base64
import os
import json
from typing import Any, Dict, Optional, Union

try:
    from cryptography.fernet import Fernet
    CRYPTO_AVAILABLE = True
except ImportError:
    CRYPTO_AVAILABLE = False


class EncryptionManager:
    """
    Manages encryption/decryption of sensitive data using Fernet
    (AES-128-CBC + HMAC-SHA256).

    Accepts keys as:
      - URL-safe base64 string (32 bytes encoded as 44-char string) — for .env
      - Raw bytes of length 32 — for programmatic use / unit tests
      - None / unset — encryption disabled (graceful degradation)
    """

    def __init__(self, key: Optional[Union[str, bytes]] = None):
        self.enabled = False
        self.cipher  = None

        if not CRYPTO_AVAILABLE:
            print("[Encryption] cryptography package not installed — data stored unencrypted")
            return

        # Resolve key from argument or environment
        raw_key = key or os.getenv("CLEARGIVE_ENCRYPTION_KEY")
        if not raw_key:
            print("[Encryption] CLEARGIVE_ENCRYPTION_KEY not set — encryption disabled")
            return

        # [FIX-1] Normalise raw bytes → Fernet-compatible base64 key
        if isinstance(raw_key, bytes):
            if len(raw_key) == 32:
                # Raw 32-byte key: base64-encode it for Fernet
                fernet_key = base64.urlsafe_b64encode(raw_key)
            elif len(raw_key) == 44:
                # Already base64-encoded bytes
                fernet_key = raw_key
            else:
                print(f"[Encryption] Invalid key length ({len(raw_key)} bytes) — encryption disabled")
                return
        elif isinstance(raw_key, str):
            fernet_key = raw_key.encode()
        else:
            print("[Encryption] Unsupported key type — encryption disabled")
            return

        try:
            self.cipher  = Fernet(fernet_key)
            self.enabled = True
            print("[Encryption] Fernet authenticated encryption enabled")
        except Exception as e:
            print(f"[Encryption] Invalid key format: {e} — encryption disabled")

    # ── Key generation ─────────────────────────────────────────────────────────

    @staticmethod
    def generate_key() -> bytes:
        """Generate a Fernet key as bytes (suitable for direct use)."""
        if not CRYPTO_AVAILABLE:
            raise RuntimeError("cryptography not installed")
        return Fernet.generate_key()

    @staticmethod
    def generate_key_str() -> str:
        """Generate a Fernet key as a URL-safe base64 string (for .env storage)."""
        if not CRYPTO_AVAILABLE:
            raise RuntimeError("cryptography not installed")
        return Fernet.generate_key().decode("utf-8")

    # ── String API ─────────────────────────────────────────────────────────────

    def encrypt(self, data: str) -> str:
        """[FIX-2] Encrypt a string. Alias for encrypt_str()."""
        return self.encrypt_str(data)

    def decrypt(self, encrypted: str) -> str:
        """[FIX-2] Decrypt a string. Alias for decrypt_str()."""
        return self.decrypt_str(encrypted)

    def encrypt_str(self, data: str) -> str:
        """Encrypt a string → encrypted string."""
        if not self.enabled or not self.cipher:
            return data
        try:
            return self.cipher.encrypt(data.encode()).decode("utf-8")
        except Exception as e:
            print(f"[Encryption] Encrypt failed: {e}")
            return data

    def decrypt_str(self, encrypted: str) -> str:
        """Decrypt an encrypted string → plaintext."""
        if not self.enabled or not self.cipher:
            return encrypted
        try:
            return self.cipher.decrypt(encrypted.encode()).decode("utf-8")
        except Exception as e:
            print(f"[Encryption] Decrypt failed: {e}")
            return encrypted

    # ── JSON API ───────────────────────────────────────────────────────────────

    def encrypt_json(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Encrypt sensitive fields in a dict (name, email, salt, hint, password)."""
        if not self.enabled:
            return data

        result = data.copy()
        sensitive = ["name", "email", "salt", "hint", "password"]
        for field in sensitive:
            if field in result and result[field] is not None:
                result[f"_enc_{field}"] = self.encrypt_str(str(result[field]))
                result[field] = None
        return result

    def decrypt_json(self, encrypted_data: Dict[str, Any]) -> Dict[str, Any]:
        """Decrypt sensitive fields in a dict."""
        if not self.enabled:
            return encrypted_data

        result = encrypted_data.copy()
        sensitive = ["name", "email", "salt", "hint", "password"]
        for field in sensitive:
            enc_field = f"_enc_{field}"
            if enc_field in result and result[enc_field]:
                result[field] = self.decrypt_str(result[enc_field])
                result[enc_field] = None
        return result

    # ── File API ───────────────────────────────────────────────────────────────

    def encrypt_file(self, input_path: str, output_path: str) -> bool:
        if not self.enabled:
            print("[Encryption] Skipping (not enabled)")
            return False
        try:
            with open(input_path, "r") as f:
                data = json.load(f)
            encrypted_data = [self.encrypt_json(r) for r in data] if isinstance(data, list) else self.encrypt_json(data)
            with open(output_path, "w") as f:
                json.dump(encrypted_data, f, indent=2)
            print(f"[Encryption] Encrypted: {input_path} → {output_path}")
            return True
        except Exception as e:
            print(f"[Encryption] File encryption failed: {e}")
            return False

    def decrypt_file(self, input_path: str, output_path: str) -> bool:
        if not self.enabled:
            print("[Encryption] Skipping (not enabled)")
            return False
        try:
            with open(input_path, "r") as f:
                data = json.load(f)
            decrypted_data = [self.decrypt_json(r) for r in data] if isinstance(data, list) else self.decrypt_json(data)
            with open(output_path, "w") as f:
                json.dump(decrypted_data, f, indent=2)
            print(f"[Encryption] Decrypted: {input_path} → {output_path}")
            return True
        except Exception as e:
            print(f"[Encryption] File decryption failed: {e}")
            return False


# ── Singleton ──────────────────────────────────────────────────────────────────
_encryption_manager: Optional[EncryptionManager] = None


def get_encryption_manager() -> EncryptionManager:
    global _encryption_manager
    if _encryption_manager is None:
        _encryption_manager = EncryptionManager()
    return _encryption_manager


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "keygen":
        key = EncryptionManager.generate_key_str()
        print(f"\nEncryption Key:\n{key}\n")
        print(f"Add to .env: CLEARGIVE_ENCRYPTION_KEY={key}")
    else:
        print("Usage: python encryption.py keygen")