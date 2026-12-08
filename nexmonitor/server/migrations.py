"""
自动数据库迁移模块
每次服务器启动时自动检查并修复数据库 schema，
确保与实际 SQLAlchemy 模型定义一致。
"""
from sqlalchemy import text
from loguru import logger


# ============================================================
# 所有迁移定义
# ============================================================
# 格式: (表名, 列名, 列定义SQL)
# 仅处理 "ADD COLUMN" 类型的迁移（SQLite 支持）
ADD_COLUMN_MIGRATIONS = [
    ("metric_snapshots", "snmp_cpu_percent", "FLOAT"),
    ("metric_snapshots", "snmp_mem_percent", "FLOAT"),
    ("metric_snapshots", "process_status", "VARCHAR(16)"),
    ("alert_events", "notify_count", "INTEGER DEFAULT 0"),
    ("users", "must_change_password", "BOOLEAN DEFAULT 0"),
    ("metric_snapshots", "client_snapshot_id", "VARCHAR(64)"),
    ("alert_rules", "recovery_margin", "FLOAT DEFAULT 0"),
    ("alert_rules", "recovery_count", "INTEGER DEFAULT 1"),
    ("alert_events", "normal_count", "INTEGER DEFAULT 0"),
    ("alert_events", "suppressed", "BOOLEAN DEFAULT 0"),
    ("alert_events", "flap_count", "INTEGER DEFAULT 0"),
    ("users", "token_version", "INTEGER DEFAULT 0"),
    ("assets", "rack_id", "INTEGER"),
    ("assets", "rack_u_start", "INTEGER"),
    ("assets", "rack_u_height", "INTEGER DEFAULT 1"),
]


# ============================================================
# 索引迁移（幂等）
# ============================================================
# 部分唯一索引：仅对非空 client_snapshot_id 生效，兼容旧数据
INDEX_MIGRATIONS = [
    {
        "name": "ux_metric_snapshots_client_snapshot_id",
        "sql": (
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_metric_snapshots_client_snapshot_id "
            "ON metric_snapshots(client_snapshot_id) WHERE client_snapshot_id IS NOT NULL"
        ),
    },
    {
        "name": "ix_assets_rack_id",
        "sql": "CREATE INDEX IF NOT EXISTS ix_assets_rack_id ON assets(rack_id)",
    },
]


# ============================================================
# 需要从 REAL/NUMERIC 转为 TEXT 的列
# ============================================================
# 格式: (表名, 列名, 列定义SQL, 重建表的完整列定义列表)
# SQLite 不支持 ALTER COLUMN TYPE，需要重建表
TEXT_CONVERSION_MIGRATIONS = [
    {
        "table": "alert_rules",
        "column": "threshold",
        "col_def": "VARCHAR(64) NOT NULL DEFAULT '80'",
        "all_columns": [
            "id INTEGER PRIMARY KEY AUTOINCREMENT",
            "asset_id INTEGER",
            "monitor_config_id INTEGER",
            "metric_name VARCHAR(64) NOT NULL",
            "operator VARCHAR(8) NOT NULL",
            "threshold VARCHAR(64) NOT NULL",
            "severity VARCHAR(16) DEFAULT 'warning'",
            "duration_seconds INTEGER DEFAULT 60",
            "message_template VARCHAR(512)",
            "enabled BOOLEAN DEFAULT 1",
            "created_at DATETIME",
            "updated_at DATETIME",
        ],
    },
    {
        "table": "alert_events",
        "column": "threshold_value",
        "col_def": "VARCHAR(64)",
        "all_columns": [
            "id INTEGER PRIMARY KEY AUTOINCREMENT",
            "rule_id INTEGER",
            "asset_id INTEGER NOT NULL",
            "severity VARCHAR(16) NOT NULL",
            "title VARCHAR(256) NOT NULL",
            "description TEXT",
            "metric_name VARCHAR(64)",
            "metric_value VARCHAR(256)",
            "threshold_value VARCHAR(64)",
            "status VARCHAR(16) DEFAULT 'triggered'",
            "triggered_at DATETIME",
            "acknowledged_at DATETIME",
            "acknowledged_by VARCHAR(64)",
            "resolved_at DATETIME",
            "notify_count INTEGER DEFAULT 0",
        ],
    },
    {
        "table": "alert_events",
        "column": "metric_value",
        "col_def": "VARCHAR(256)",
        "all_columns": [
            "id INTEGER PRIMARY KEY AUTOINCREMENT",
            "rule_id INTEGER",
            "asset_id INTEGER NOT NULL",
            "severity VARCHAR(16) NOT NULL",
            "title VARCHAR(256) NOT NULL",
            "description TEXT",
            "metric_name VARCHAR(64)",
            "metric_value VARCHAR(256)",
            "threshold_value VARCHAR(64)",
            "status VARCHAR(16) DEFAULT 'triggered'",
            "triggered_at DATETIME",
            "acknowledged_at DATETIME",
            "acknowledged_by VARCHAR(64)",
            "resolved_at DATETIME",
            "notify_count INTEGER DEFAULT 0",
        ],
    },
]


def run_migrations(engine):
    """执行所有必要的数据库迁移（幂等，可安全重复执行）"""
    with engine.begin() as conn:
        _migrate_add_columns(conn)
        _migrate_text_conversions(conn)
        _migrate_indexes(conn)
    logger.info("数据库自动迁移检查完成")


def _col_exists(conn, table: str, col_name: str) -> bool:
    """检查表中是否存在指定列"""
    try:
        result = conn.execute(text(f'PRAGMA table_info("{table}")'))
        cols = {row[1] for row in result.fetchall()}
        return col_name in cols
    except Exception:
        return False


def _col_type(conn, table: str, col_name: str) -> str:
    """获取列的类型名（大写），若不存在则返回空字符串"""
    try:
        result = conn.execute(text(f'PRAGMA table_info("{table}")'))
        for row in result.fetchall():
            if row[1] == col_name:
                return (row[2] or "").upper()
    except Exception:
        pass
    return ""


def _migrate_add_columns(conn):
    """添加缺失的列（ADD COLUMN，SQLite 原生支持）"""
    for table, col_name, col_def in ADD_COLUMN_MIGRATIONS:
        if not _col_exists(conn, table, col_name):
            try:
                conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {col_name} {col_def}'))
                logger.info(f"[迁移] {table}: 已添加列 {col_name} ({col_def})")
            except Exception as e:
                logger.warning(f"[迁移] {table}: 添加列 {col_name} 失败 - {e}")


def _migrate_indexes(conn):
    """创建必要索引（CREATE ... IF NOT EXISTS，幂等）"""
    for mig in INDEX_MIGRATIONS:
        try:
            conn.execute(text(mig["sql"]))
            logger.info(f"[迁移] 索引已就绪: {mig['name']}")
        except Exception as e:
            logger.warning(f"[迁移] 创建索引 {mig['name']} 失败 - {e}")


def _migrate_text_conversions(conn):
    """将 REAL/NUMERIC/INTEGER 类型的列转换为 TEXT（需重建表）"""
    for mig in TEXT_CONVERSION_MIGRATIONS:
        table = mig["table"]
        column = mig["column"]
        col_def = mig["col_def"]
        all_cols = mig["all_columns"]

        current_type = _col_type(conn, table, column)
        if current_type in ("TEXT", "VARCHAR", ""):
            continue  # 已经是 TEXT 或列不存在

        if current_type not in ("REAL", "FLOAT", "INTEGER", "NUMERIC"):
            continue  # 不需要转换

        logger.info(f"[迁移] {table}.{column} 类型为 {current_type}，正在转换为 TEXT...")

        # 1. 创建新表
        cols_sql = ", ".join(all_cols)
        new_table = f"{table}_new"
        conn.execute(text(f"CREATE TABLE {new_table} ({cols_sql})"))

        # 2. 复制数据（CAST 转换目标列）
        col_names = [c.split()[0] for c in all_cols]
        old_cols = ", ".join(col_names)
        new_cols_list = []
        for c in col_names:
            if c == column:
                new_cols_list.append(f"CAST({c} AS TEXT)")
            else:
                new_cols_list.append(c)
        new_cols = ", ".join(new_cols_list)

        conn.execute(text(f"INSERT INTO {new_table} ({old_cols}) SELECT {new_cols} FROM \"{table}\""))

        # 3. 删除旧表，重命名新表
        conn.execute(text(f'DROP TABLE "{table}"'))
        conn.execute(text(f"ALTER TABLE {new_table} RENAME TO \"{table}\""))

        logger.info(f"[迁移] {table}.{column} 已成功转换为 TEXT")
