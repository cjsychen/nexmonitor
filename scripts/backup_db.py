"""
NexMonitor SQLite 数据库备份

用法:
  python scripts/backup_db.py [备份目录] [保留份数]
默认备份到项目根目录 backups/，保留最近 7 份。
"""
import datetime
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import get_config


def main() -> int:
    cfg = get_config()
    url = cfg.SQLALCHEMY_DATABASE_URL
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        print(f"[ERROR] 仅支持 SQLite 备份，当前数据库: {url}")
        return 1

    src = Path(url[len(prefix):])
    if not src.is_absolute():
        src = ROOT / src
    if not src.exists():
        print(f"[ERROR] 数据库文件不存在: {src}")
        return 1

    backup_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backups"
    try:
        keep = max(1, int(sys.argv[2])) if len(sys.argv) > 2 else 7
    except ValueError:
        print("[ERROR] 保留份数必须为整数")
        return 1
    backup_dir.mkdir(parents=True, exist_ok=True)

    dst = backup_dir / f"nexmonitor_{datetime.datetime.now():%Y%m%d_%H%M%S}.db"
    src_conn = sqlite3.connect(str(src))
    try:
        dst_conn = sqlite3.connect(str(dst))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()

    size_mb = dst.stat().st_size / (1024 * 1024)
    print(f"[OK] 备份完成: {dst} ({size_mb:.2f} MB)")

    backups = sorted(backup_dir.glob("nexmonitor_*.db"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    for old in backups[keep:]:
        old.unlink(missing_ok=True)
        print(f"[OK] 已清理旧备份: {old.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())