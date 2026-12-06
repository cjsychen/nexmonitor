"""
Agent 本地指标缓冲 - 断网时持久化，恢复后补传

存储格式：JSON Lines，每行一个批次
{"queued_at": "2026-12-05T15:00:00", "metrics": [...]}
"""
import json
import os
import threading
import datetime
from loguru import logger


class MetricBuffer:
    """基于 JSONL 的批次缓冲队列（线程安全）"""

    def __init__(self, path: str, max_batches: int = 200, max_age_hours: int = 24):
        self.path = path
        self.max_batches = max(1, int(max_batches))
        self.max_age_hours = max(1, int(max_age_hours))
        self._lock = threading.Lock()

    # ── 内部读写 ──
    def _load_unlocked(self) -> list:
        if not os.path.exists(self.path):
            return []
        records = []
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(rec, dict):
                        records.append(rec)
        except OSError as e:
            logger.warning(f"读取本地缓冲失败: {e}")
            return []
        return records

    def _save_unlocked(self, records: list) -> None:
        try:
            dirname = os.path.dirname(os.path.abspath(self.path))
            if dirname:
                os.makedirs(dirname, exist_ok=True)
            tmp = f"{self.path}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                for rec in records:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            os.replace(tmp, self.path)
        except OSError as e:
            logger.error(f"写入本地缓冲失败: {e}")

    def _prune(self, records: list) -> list:
        """按有效期和最大批次数裁剪，保留最新的批次"""
        now = datetime.datetime.now()
        cutoff = now - datetime.timedelta(hours=self.max_age_hours)
        valid = []
        for rec in records:
            if not isinstance(rec, dict):
                continue
            try:
                ts = datetime.datetime.fromisoformat(rec.get("queued_at", ""))
            except (ValueError, TypeError):
                ts = now
            if ts >= cutoff:
                valid.append(rec)
        if len(valid) > self.max_batches:
            valid = valid[-self.max_batches:]
        return valid

    # ── 对外接口 ──
    def load(self) -> list:
        """加载批次（自动清理过期数据）"""
        with self._lock:
            records = self._load_unlocked()
            pruned = self._prune(records)
            if len(pruned) != len(records):
                self._save_unlocked(pruned)
            return pruned

    def save(self, records: list) -> None:
        """覆盖写入剩余批次"""
        with self._lock:
            self._save_unlocked(self._prune(records))

    def enqueue(self, metrics: list, queued_at: str = None) -> None:
        """追加一个批次"""
        if not metrics:
            return
        with self._lock:
            records = self._load_unlocked()
            records.append({
                "queued_at": queued_at or datetime.datetime.now().isoformat(),
                "metrics": list(metrics),
            })
            self._save_unlocked(self._prune(records))

    def clear(self) -> None:
        with self._lock:
            self._save_unlocked([])

    def count(self) -> int:
        with self._lock:
            records = self._prune(self._load_unlocked())
            return sum(len(r.get("metrics", [])) for r in records)