"""渠道密钥加密（AES-GCM）

设计：
- 主密钥来自 APP_SECRET（SHA-256 派生 32 字节）；未配置时在数据目录生成
  secret.key 并持久化，保证零配置也能加密、且重启后能解密；
- 密文格式 v1:<base64(nonce|ciphertext)>，随机 nonce 保证同一明文多次加密结果不同；
- 接口只返回 has_secret / 掩码，明文永不出服务端。
"""
import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings

_PREFIX = "v1:"
_key_cache: bytes | None = None


def _master_key() -> bytes:
    global _key_cache
    if _key_cache is not None:
        return _key_cache

    secret = (settings.app_secret or "").strip()
    if secret:
        _key_cache = hashlib.sha256(f"leadchat-channel:{secret}".encode()).digest()
        return _key_cache

    key_path = Path(settings.db_dir) / "secret.key"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():
        raw = key_path.read_bytes().strip()
        try:
            decoded = base64.b64decode(raw)
        except Exception:  # noqa: BLE001  损坏时按原始字节派生，避免启动失败
            decoded = b""
        _key_cache = decoded if len(decoded) == 32 else hashlib.sha256(raw).digest()
    else:
        key = os.urandom(32)
        key_path.write_bytes(base64.b64encode(key))
        _key_cache = key
    return _key_cache


def encrypt_json(data: dict) -> str:
    """把字典加密为可入库字符串；空字典返回空串。"""
    if not data:
        return ""
    aes = AESGCM(_master_key())
    nonce = os.urandom(12)
    plain = json.dumps(data, ensure_ascii=False).encode("utf-8")
    cipher = aes.encrypt(nonce, plain, None)
    return _PREFIX + base64.b64encode(nonce + cipher).decode("ascii")


def decrypt_json(token: str | None) -> dict:
    """解密入库字符串；空值或格式不符时返回空字典，不抛异常。"""
    if not token or not isinstance(token, str) or not token.startswith(_PREFIX):
        return {}
    try:
        raw = base64.b64decode(token[len(_PREFIX):])
        nonce, cipher = raw[:12], raw[12:]
        plain = AESGCM(_master_key()).decrypt(nonce, cipher, None)
        data = json.loads(plain.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001  密钥变更/数据损坏时视为未配置
        return {}


def mask_secret(value: str | None) -> str:
    """密钥掩码：只保留末 4 位，前端用它提示「已配置」。"""
    text = (value or "").strip()
    if not text:
        return ""
    if len(text) <= 4:
        return "****"
    return "****" + text[-4:]


def reset_cache() -> None:
    """测试用：清除主密钥缓存（切换 APP_SECRET 后重新派生）。"""
    global _key_cache
    _key_cache = None
