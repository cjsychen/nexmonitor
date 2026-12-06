"""
HTTP 服务监控采集器
发送 HTTP 请求，记录响应状态码与响应时间
"""
import time
from typing import Optional
from loguru import logger


class HTTPCollector:
    """HTTP 端点健康检查"""

    def __init__(self, timeout: int = 10):
        self.timeout = timeout

    def collect(self, url: str, method: str = "GET", timeout: int = None) -> dict:
        """
        采集 HTTP 端点指标
        :param url: 请求 URL（必填）
        :param method: 请求方法 GET/POST/HEAD
        :param timeout: 超时秒数
        :return: {"http_status_code": int, "http_response_ms": float}
        """
        result = {
            "http_status_code": None,
            "http_response_ms": None,
        }

        if not url:
            logger.warning("HTTP采集缺少URL")
            return result

        try:
            import requests
            t = timeout or self.timeout
            start = time.time()
            resp = requests.request(method.upper(), url, timeout=t, allow_redirects=True)
            elapsed = (time.time() - start) * 1000  # 毫秒
            result["http_status_code"] = resp.status_code
            result["http_response_ms"] = round(elapsed, 2)
            logger.debug(f"HTTP [{url}] -> {resp.status_code} ({elapsed:.0f}ms)")
        except ImportError:
            logger.warning("requests 库未安装，无法使用 HTTP 采集")
        except Exception as e:
            logger.warning(f"HTTP采集失败 [{url}]: {e}")

        return result
