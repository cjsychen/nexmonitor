"""
TCP 端口探测采集器
"""
import socket
from typing import Optional
from loguru import logger


class TCPCollector:
    """TCP 端口连通性采集"""

    def __init__(self, timeout: int = 5):
        self.timeout = timeout

    def collect(self, host: str, port: int) -> dict:
        """
        检测 TCP 端口是否开放
        返回: {"port": int, "open": bool, "response_ms": float}
        """
        import time
        result = {"port": port, "open": False, "response_ms": None}

        try:
            start = time.time()
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(self.timeout)
            ret = sock.connect_ex((host, port))
            elapsed = (time.time() - start) * 1000
            sock.close()

            if ret == 0:
                result["open"] = True
                result["response_ms"] = round(elapsed, 2)
            else:
                result["open"] = False

            return result

        except socket.gaierror:
            logger.warning(f"TCP 域名解析失败: {host}:{port}")
            return result
        except socket.timeout:
            logger.warning(f"TCP 超时: {host}:{port}")
            return result
        except Exception as e:
            logger.error(f"TCP 异常 [{host}:{port}]: {e}")
            return result

    def batch_collect(self, host: str, ports: list) -> list:
        """批量端口检测"""
        import concurrent.futures
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = {executor.submit(self.collect, host, p): p for p in ports}
            for future in concurrent.futures.as_completed(futures):
                results.append(future.result())
        return results
