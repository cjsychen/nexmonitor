"""
Agent 数据上报模块
"""
import datetime
import json
import requests
from typing import Optional
from loguru import logger

from config.settings import get_config
from nexmonitor.agent.buffer import MetricBuffer
from nexmonitor.common.signature import sign_body


class Reporter:
    """负责与总部 Server 通信"""

    def __init__(self, server_url: str, agent_key: str, buffer: MetricBuffer = None):
        self.server_url = server_url.rstrip("/")
        self.agent_key = agent_key
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "User-Agent": f"NexMonitor-Agent/1.0",
        })
        self.session.timeout = 15

        cfg = get_config()
        self.chunk_size = max(1, int(getattr(cfg, "AGENT_BUFFER_FLUSH_CHUNK", 500)))
        if buffer is None:
            buffer = MetricBuffer(
                "agent_buffer.jsonl",
                max_batches=int(getattr(cfg, "AGENT_BUFFER_MAX_BATCHES", 200)),
                max_age_hours=int(getattr(cfg, "AGENT_BUFFER_MAX_AGE_HOURS", 24)),
            )
        self.buffer = buffer

    def _post_signed(self, path: str, payload: dict, timeout: int):
        """发送带签名的 JSON 请求（使用固定序列化，保证服务端可复算签名）"""
        body = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        ts, nonce, sig = sign_body(self.agent_key, body)
        headers = {
            "Content-Type": "application/json",
            "X-Agent-Key": self.agent_key or "",
            "X-Agent-Timestamp": ts,
            "X-Agent-Nonce": nonce,
            "X-Agent-Signature": sig,
        }
        return self.session.post(
            f"{self.server_url}{path}", data=body, headers=headers, timeout=timeout
        )

    def send_heartbeat(self, hostname: str, ip_address: str, version: str,
                       status: str = "online", timeout: int = 10) -> dict:
        """发送心跳（status=offline 用于 Agent 正常停止时通知服务端）"""
        try:
            resp = self._post_signed(
                "/api/v1/agents/heartbeat",
                {
                    "agent_key": self.agent_key,
                    "hostname": hostname,
                    "ip_address": ip_address,
                    "version": version,
                    "status": status,
                },
                timeout,
            )
            return resp.json() if resp.ok else {"error": resp.text}
        except requests.exceptions.ConnectionError:
            logger.error(f"无法连接服务器: {self.server_url}")
            return {"error": "connection_failed"}
        except Exception as e:
            logger.error(f"心跳异常: {e}")
            return {"error": str(e)}

    @staticmethod
    def _chunks(items: list, size: int):
        for i in range(0, len(items), size):
            yield items[i:i + size]

    def _post_metrics(self, metrics: list) -> tuple:
        """单次上报，返回 (是否成功, 结果/错误)"""
        try:
            resp = self._post_signed(
                "/api/v1/agents/report",
                {
                    "agent_key": self.agent_key,
                    "metrics": metrics,
                },
                15,
            )
            if resp.ok:
                return True, resp.json()
            return False, {"error": resp.text, "status_code": resp.status_code}
        except requests.exceptions.ConnectionError:
            logger.error(f"无法连接服务器: {self.server_url}")
            return False, {"error": "connection_failed"}
        except Exception as e:
            logger.error(f"上报异常: {e}")
            return False, {"error": str(e)}

    def send_metrics(self, metrics: list) -> dict:
        """先补传本地缓冲，再发送当前批次；失败部分落盘等待下次补传"""
        current = [m for m in (metrics or []) if isinstance(m, dict)]

        # 读取本地缓冲（按批次，保留最老批次的时间用于过期计算）
        pending_records = self.buffer.load()
        pending_metrics = []
        base_time = None
        for rec in pending_records:
            ms = rec.get("metrics") or []
            if not ms:
                continue
            if base_time is None:
                base_time = rec.get("queued_at")
            pending_metrics.extend(ms)

        all_metrics = pending_metrics + current
        if not all_metrics:
            return {"status": "ok", "sent": 0, "buffered": 0}

        sent = 0
        remaining = []
        last_error = None
        chunks = list(self._chunks(all_metrics, self.chunk_size))
        for idx, chunk in enumerate(chunks):
            ok, result = self._post_metrics(chunk)
            if ok:
                sent += len(chunk)
            else:
                last_error = result
                remaining = [m for c in chunks[idx:] for m in c]
                break

        if remaining:
            self.buffer.save([{
                "queued_at": base_time or datetime.datetime.now().isoformat(),
                "metrics": remaining,
            }])
            logger.warning(f"上报失败，{len(remaining)} 条指标已缓存本地，等待补传")
            return {
                "status": "error",
                "sent": sent,
                "buffered": len(remaining),
                "error": (last_error or {}).get("error", "send_failed"),
            }

        if pending_records:
            self.buffer.clear()
        return {"status": "ok", "sent": sent, "buffered": 0}


    def pull_config(self) -> dict:
        """从服务端拉取最新监控配置"""
        try:
            resp = self.session.get(
                f"{self.server_url}/api/v1/agents/config",
                params={"agent_key": self.agent_key},
                timeout=10,
            )
            if resp.ok:
                data = resp.json()
                data["_http_status"] = resp.status_code
                return data
            else:
                logger.warning(f"拉取配置失败: {resp.status_code} {resp.text}")
                return {"error": resp.text, "_http_status": resp.status_code}
        except requests.exceptions.ConnectionError:
            logger.warning(f"无法连接服务器拉取配置: {self.server_url}")
            return {"error": "connection_failed", "_http_status": 0}
        except Exception as e:
            logger.error(f"拉取配置异常: {e}")
            return {"error": str(e), "_http_status": 0}


def test_server_connectivity(server_url: str) -> bool:
    """测试服务器连通性"""
    try:
        resp = requests.get(f"{server_url.rstrip('/')}/api/v1/agents/", timeout=5)
        return resp.status_code < 500
    except Exception:
        return False
