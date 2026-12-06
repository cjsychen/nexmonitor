"""
NexMonitor 公共工具模块
"""
import hashlib
import time
import socket
import base64
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from loguru import logger
from config.settings import get_config

config = get_config()


# ============================================================
# AES 加密 (用于存储WMI密码等敏感信息)
# ============================================================
class AESEncryption:
    """AES-256-CBC 加解密"""
    def __init__(self, key: str = None):
        self.key = hashlib.sha256(
            (key or config.SECRET_KEY).encode()
        ).digest()

    def encrypt(self, plaintext: str) -> str:
        cipher = AES.new(self.key, AES.MODE_CBC)
        ct_bytes = cipher.encrypt(pad(plaintext.encode(), AES.block_size))
        iv = base64.b64encode(cipher.iv).decode()
        ct = base64.b64encode(ct_bytes).decode()
        return f"{iv}:{ct}"

    def decrypt(self, ciphertext: str) -> str:
        try:
            iv, ct = ciphertext.split(":")
            iv = base64.b64decode(iv)
            ct = base64.b64decode(ct)
            cipher = AES.new(self.key, AES.MODE_CBC, iv)
            pt = unpad(cipher.decrypt(ct), AES.block_size)
            return pt.decode()
        except Exception:
            return ""

_aes = AESEncryption()
encrypt = _aes.encrypt
decrypt = _aes.decrypt


# ============================================================
# 网络工具
# ============================================================
def get_local_ip() -> str:
    """获取本机IP"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_hostname() -> str:
    """获取主机名"""
    return socket.gethostname()


def resolve_host(host: str) -> str:
    """解析主机名到IP"""
    try:
        return socket.gethostbyname(host)
    except Exception:
        return host


# ============================================================
# 工具函数
# ============================================================
def decode_console_bytes(raw) -> str:
    """解码控制台命令输出。

    Windows 中文环境的 ping 等命令输出为 GBK，而 Python 在部分环境默认按 UTF-8
    解码，直接用 text=True 会抛 UnicodeDecodeError 导致命令结果丢失。
    这里按 UTF-8 -> GBK -> MBCS 依次回退，全部失败再用替换模式兜底。
    """
    if not raw:
        return ""
    for encoding in ("utf-8", "gbk", "mbcs"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def generate_id(prefix: str = "") -> str:
    """生成唯一ID"""
    return f"{prefix}{int(time.time() * 1000)}{hashlib.md5(str(time.time()).encode()).hexdigest()[:6]}"


def bytes_to_human(size_bytes: int) -> str:
    """字节转人类可读"""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} PB"


def safe_float(value, default=0.0) -> float:
    """安全转换为float"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
