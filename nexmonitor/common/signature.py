"""
Agent 通道签名与防重放

签名算法：HMAC-SHA256(agent_key, "{timestamp}\n{nonce}\n{body}")
- timestamp: Unix 秒
- nonce: 每次请求唯一随机串
- body: 请求原始字节（服务端使用 request.get_data() 复算）
"""
import hashlib
import hmac
import threading
import time
import uuid

# nonce 重放缓存：key -> 过期时间戳（单进程内存）
_nonce_cache = {}
_nonce_lock = threading.Lock()


def build_signature(agent_key: str, timestamp, nonce: str, body: bytes) -> str:
    """计算签名（十六进制）"""
    mac = hmac.new((agent_key or "").encode("utf-8"), digestmod=hashlib.sha256)
    mac.update(str(timestamp).encode("utf-8"))
    mac.update(b"\n")
    mac.update((nonce or "").encode("utf-8"))
    mac.update(b"\n")
    mac.update(body or b"")
    return mac.hexdigest()


def sign_body(agent_key: str, body: bytes) -> tuple:
    """生成签名参数，返回 (timestamp, nonce, signature)"""
    timestamp = str(int(time.time()))
    nonce = uuid.uuid4().hex
    return timestamp, nonce, build_signature(agent_key, timestamp, nonce, body)


def _consume_nonce(agent_key: str, nonce: str, ttl_seconds: int) -> bool:
    """登记 nonce；已使用过则返回 False。仅在签名校验通过后调用。"""
    now = time.time()
    cache_key = f"{agent_key}:{nonce}"
    with _nonce_lock:
        # 缓存过大时清理已过期项
        if len(_nonce_cache) > 10000:
            for k, exp in list(_nonce_cache.items()):
                if exp < now:
                    _nonce_cache.pop(k, None)
        if cache_key in _nonce_cache and _nonce_cache[cache_key] >= now:
            return False
        _nonce_cache[cache_key] = now + ttl_seconds
        return True


def verify_signature(agent_key: str, timestamp: str, nonce: str, signature: str,
                     body: bytes, max_skew: int = 300) -> tuple:
    """校验签名与重放，返回 (是否通过, 失败原因)"""
    if not agent_key or not timestamp or not nonce or not signature:
        return False, "缺少签名参数"
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False, "时间戳无效"

    now = int(time.time())
    if abs(now - ts) > max_skew:
        return False, "时间戳超出允许范围"
    if len(nonce) > 128:
        return False, "nonce 无效"

    expected = build_signature(agent_key, timestamp, nonce, body)
    if not hmac.compare_digest(expected, signature):
        return False, "签名不匹配"

    if not _consume_nonce(agent_key, nonce, max_skew * 2):
        return False, "重复请求(nonce已使用)"
    return True, None