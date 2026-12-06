"""
NexMonitor 全局配置
"""
import os
import sys
from pathlib import Path

# 检测 PyInstaller 打包环境：使用 EXE 所在目录而非临时解压目录
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

# 加载项目根目录 .env（存在时），便于生产环境配置密钥、SMTP、CORS 等
try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except Exception:
    pass


class BaseConfig:
    """基础配置"""
    DEFAULT_SECRET = "nexmonitor-secret-key-change-in-production"
    SECRET_KEY = os.getenv("NEXMONITOR_SECRET", DEFAULT_SECRET)
    DEBUG = False
    TESTING = False

    # ── CORS ──
    # 开发环境默认允许所有来源；生产环境需通过 NEXMONITOR_CORS_ORIGINS 显式配置（逗号分隔）
    CORS_ORIGINS = os.getenv("NEXMONITOR_CORS_ORIGINS", "*")

    # ── 数据库 ──
    # 默认使用 SQLite (Windows 零配置)，生产环境可切换为 PostgreSQL
    # 示例: postgresql://nexmonitor:nexmonitor123@127.0.0.1:5432/nexmonitor
    SQLALCHEMY_DATABASE_URL = os.getenv(
        "NEXMONITOR_DB_URL",
        f"sqlite:///{BASE_DIR / 'nexmonitor.db'}"
    )

    @classmethod
    def init_app(cls, app):
        """初始化 Flask 应用配置"""
        pass
    REDIS_URL = os.getenv("NEXMONITOR_REDIS_URL", "redis://127.0.0.1:6379/0")

    # ── Celery ──
    CELERY_BROKER_URL = os.getenv("NEXMONITOR_CELERY_BROKER", "redis://127.0.0.1:6379/1")
    CELERY_RESULT_BACKEND = os.getenv("NEXMONITOR_CELERY_RESULT", "redis://127.0.0.1:6379/2")

    # ── Agent 通信 ──
    AGENT_HEARTBEAT_INTERVAL = 30          # Agent 心跳间隔(秒)
    AGENT_HEARTBEAT_TIMEOUT = 75           # Agent 心跳超时(秒)，超时判定离线
    AGENT_DATA_ENDPOINT = "/api/v1/agent/report"
    SERVER_URL = os.getenv("NEXMONITOR_SERVER_URL", "http://127.0.0.1:5000")

    # ── Agent 本地缓冲（断网补传） ──
    AGENT_BUFFER_MAX_BATCHES = int(os.getenv("NEXMONITOR_AGENT_BUFFER_MAX_BATCHES", "200"))
    AGENT_BUFFER_MAX_AGE_HOURS = int(os.getenv("NEXMONITOR_AGENT_BUFFER_MAX_AGE_HOURS", "24"))
    AGENT_BUFFER_FLUSH_CHUNK = int(os.getenv("NEXMONITOR_AGENT_BUFFER_FLUSH_CHUNK", "500"))

    # ── Agent 通道签名（默认关闭，灰度开启） ──
    REQUIRE_AGENT_SIGNATURE = os.getenv("NEXMONITOR_REQUIRE_AGENT_SIGNATURE", "false").lower() in ("1", "true", "yes")
    AGENT_SIGNATURE_MAX_SKEW = int(os.getenv("NEXMONITOR_AGENT_SIGNATURE_MAX_SKEW", "300"))

    # 单次上报指标数量上限
    MAX_REPORT_METRICS = int(os.getenv("NEXMONITOR_MAX_REPORT_METRICS", "1000"))

    # ── 监控默认值 ──
    DEFAULT_CHECK_INTERVAL = 60            # 默认采集间隔(秒)
    METRICS_RETENTION_DAYS = 7             # 原始指标保留天数
    AGGREGATED_RETENTION_DAYS = 365        # 聚合数据保留天数

    # ── 告警 ──
    ALERT_DEBOUNCE_SECONDS = 300           # 告警防抖时间(秒)，同指标连续触发合并
    ALERT_AUTO_CLOSE_MINUTES = 1           # 告警自动关闭检查间隔(分钟)，每隔N分钟检查一次指标是否恢复
    ALERT_ESCALATE_MINUTES = 15            # 告警升级时间(分钟)，未确认则升级
    ALERT_ESCALATE_ENABLED = os.getenv("NEXMONITOR_ALERT_ESCALATE_ENABLED", "false").lower() in ("1", "true", "yes")  # 告警自动升级开关
    ALERT_FLAP_WINDOW_MINUTES = 10         # 抖动合并窗口(分钟)，恢复后该时间内再次触发则复用原事件
    ALERT_FLAP_THRESHOLD = 3               # 抖动次数阈值，超过后停止重复通知并升级

    # ── 通知 ──
    SMTP_HOST = os.getenv("NEXMONITOR_SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("NEXMONITOR_SMTP_PORT", "587"))
    SMTP_USER = os.getenv("NEXMONITOR_SMTP_USER", "")
    SMTP_PASS = os.getenv("NEXMONITOR_SMTP_PASS", "")
    SMTP_FROM = os.getenv("NEXMONITOR_SMTP_FROM", "noreply@nexmonitor.local")
    SMTP_SSL = os.getenv("NEXMONITOR_SMTP_SSL", "false").lower() in ("1", "true", "yes")
    SMTP_STARTTLS = os.getenv("NEXMONITOR_SMTP_STARTTLS", "true").lower() not in ("0", "false", "no")
    SMTP_TIMEOUT = int(os.getenv("NEXMONITOR_SMTP_TIMEOUT", "10"))

    # 告警邮件通知
    NOTIFY_ENABLED = os.getenv("NEXMONITOR_NOTIFY_ENABLED", "true").lower() not in ("0", "false", "no")
    NOTIFY_RECIPIENTS = os.getenv("NEXMONITOR_NOTIFY_RECIPIENTS", "")  # 逗号分隔
    NOTIFY_MIN_SEVERITY = os.getenv("NEXMONITOR_NOTIFY_MIN_SEVERITY", "info")  # info/warning/critical
    WEBHOOK_WECHAT = os.getenv("NEXMONITOR_WEBHOOK_WECHAT", "")
    WEBHOOK_DINGTALK = os.getenv("NEXMONITOR_WEBHOOK_DINGTALK", "")

    # ── SNMP 默认 ──
    SNMP_COMMUNITY = os.getenv("NEXMONITOR_SNMP_COMMUNITY", "public")
    SNMP_VERSION = 2
    SNMP_TIMEOUT = 5
    SNMP_RETRIES = 2

    # ── 日志 ──
    LOG_LEVEL = os.getenv("NEXMONITOR_LOG_LEVEL", "INFO")
    LOG_DIR = os.getenv("NEXMONITOR_LOG_DIR", str(BASE_DIR / "logs"))
    LOG_RETENTION = "7 days"

    # ── JWT ──
    JWT_SECRET_KEY = os.getenv("NEXMONITOR_JWT_SECRET", SECRET_KEY)
    JWT_ACCESS_TOKEN_EXPIRES = 3600 * 8    # 8小时

    # ── 登录安全 ──
    # 同一 IP+用户名 在窗口内连续失败达到上限后锁定
    LOGIN_MAX_ATTEMPTS = int(os.getenv("NEXMONITOR_LOGIN_MAX_ATTEMPTS", "5"))
    LOGIN_LOCK_SECONDS = int(os.getenv("NEXMONITOR_LOGIN_LOCK_SECONDS", "300"))


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    LOG_LEVEL = "DEBUG"


class ProductionConfig(BaseConfig):
    DEBUG = False
    # 生产环境必须显式配置允许的前端来源，禁止默认通配
    CORS_ORIGINS = os.getenv("NEXMONITOR_CORS_ORIGINS", "")

    @classmethod
    def init_app(cls, app):
        BaseConfig.init_app(app)
        # 拒绝默认密钥，避免生产环境使用公开的弱密钥
        if cls.SECRET_KEY == cls.DEFAULT_SECRET:
            raise RuntimeError(
                "生产环境必须通过环境变量 NEXMONITOR_SECRET 设置非默认 SECRET_KEY"
            )
        if cls.JWT_SECRET_KEY == cls.DEFAULT_SECRET:
            raise RuntimeError(
                "生产环境必须通过环境变量 NEXMONITOR_JWT_SECRET 设置非默认 JWT_SECRET_KEY"
            )
        if not cls.CORS_ORIGINS:
            raise RuntimeError(
                "生产环境必须通过环境变量 NEXMONITOR_CORS_ORIGINS 配置允许的前端来源（逗号分隔）"
            )


class TestingConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URL = "sqlite:///" + str(BASE_DIR / "test.db")


config_map = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}


def get_config() -> BaseConfig:
    config_name = os.getenv("NEXMONITOR_ENV", "development")
    return config_map.get(config_name, DevelopmentConfig)()
