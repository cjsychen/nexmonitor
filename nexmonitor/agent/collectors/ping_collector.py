"""
ICMP Ping 采集器
"""
import os
import sys
import platform
import subprocess
import re
from typing import Optional
from loguru import logger

from nexmonitor.common.utils import decode_console_bytes


class PingCollector:
    """Ping 连通性采集"""

    def __init__(self, count: int = 4, timeout: int = 5):
        self.count = count
        self.timeout = timeout

    def collect(self, host: str) -> dict:
        """
        对目标进行 Ping 探测
        返回: {"ping_avg_ms": float, "ping_min_ms": float, "ping_max_ms": float, "ping_loss_pct": float}
        """
        result = {
            "ping_avg_ms": None,
            "ping_min_ms": None,
            "ping_max_ms": None,
            "ping_loss_pct": 100.0,
            "ping_success": False,
        }

        try:
            system = platform.system().lower()
            if system == "windows":
                cmd = ["ping", "-n", str(self.count), "-w", str(self.timeout * 1000), host]
            else:
                cmd = ["ping", "-c", str(self.count), "-W", str(self.timeout), host]

            creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            proc = subprocess.run(
                cmd, capture_output=True,
                timeout=self.timeout * self.count + 5,
                creationflags=creationflags,
            )

            # 按字节读取后再多编码回退解码，避免中文 Windows 的 GBK 输出被 UTF-8 解码失败
            output = decode_console_bytes(proc.stdout)
            stderr_out = decode_console_bytes(proc.stderr)

            # ── 判断是否真正不可达 ──
            combined = output + " " + stderr_out
            # Windows: "Destination host unreachable" / "请求超时" / "一般失败"
            # Linux: "Destination Host Unreachable" / "Packet filtered"
            unreachable_patterns = [
                r"Destination host unreachable",
                r"Destination.*Unreachable",
                r"请求超时",
                r"一般失败",
                r"Packet filtered",
                r"No route to host",
                r"Host unreachable",
                r"无法访问目标主机",
                r"无法访问目标网络",
            ]
            is_unreachable = any(re.search(p, combined, re.IGNORECASE) for p in unreachable_patterns)

            if is_unreachable:
                result["ping_loss_pct"] = 100.0
                logger.debug(f"Ping 不可达 [{host}]: {combined.strip()[:100]}")
                return result

            # proc.returncode != 0 直接判定不可达（Windows ping 失败返回码）
            if proc.returncode != 0:
                result["ping_loss_pct"] = 100.0
                logger.debug(f"Ping 失败 [{host}] 返回码={proc.returncode}")
                return result

            if output:
                # 解析丢包率
                loss_match = re.search(r"(\d+)%\s*loss", output, re.IGNORECASE)
                if not loss_match:
                    # Windows 中文: "丢失 = 0 (0% 丢失)"
                    loss_match = re.search(r"(\d+)%", output)
                if loss_match:
                    result["ping_loss_pct"] = float(loss_match.group(1))

                # 解析延迟统计
                if system == "windows":
                    avg_match = re.search(r"平均\s*=\s*([\d.]+)\s*ms", output)
                    if avg_match:
                        result["ping_avg_ms"] = float(avg_match.group(1))
                else:
                    rtt_match = re.search(
                        r"rtt\s+min/avg/max/mdev\s*=\s*(\d+\.?\d*)/(\d+\.?\d*)/(\d+\.?\d*)/(\d+\.?\d*)",
                        output,
                    )
                    if rtt_match:
                        result["ping_min_ms"] = float(rtt_match.group(1))
                        result["ping_avg_ms"] = float(rtt_match.group(2))
                        result["ping_max_ms"] = float(rtt_match.group(3))

                if result["ping_loss_pct"] < 100:
                    result["ping_success"] = True

            return result

        except subprocess.TimeoutExpired:
            logger.warning(f"Ping 超时: {host}")
            return result
        except Exception as e:
            logger.error(f"Ping 异常 [{host}]: {e}")
            return result

