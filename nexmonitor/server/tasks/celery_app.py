"""
Celery 应用配置
"""
from celery import Celery
from config.settings import get_config

config = get_config()

celery_app = Celery(
    "nexmonitor",
    broker=config.CELERY_BROKER_URL,
    backend=config.CELERY_RESULT_BACKEND,
    include=[
        "nexmonitor.server.tasks.check_tasks",
        "nexmonitor.server.tasks.alert_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=300,
    task_soft_time_limit=240,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=200,
)


# 定时任务配置
celery_app.conf.beat_schedule = {
    # 每30秒检查Agent心跳超时
    "check-agent-heartbeats": {
        "task": "nexmonitor.server.tasks.check_tasks.check_agent_heartbeats",
        "schedule": 30.0,
    },
    # 每60秒执行告警规则扫描
    "scan-alert-rules": {
        "task": "nexmonitor.server.tasks.alert_tasks.scan_alerts",
        "schedule": 60.0,
    },
    # 每天凌晨清理过期数据
    "cleanup-old-metrics": {
        "task": "nexmonitor.server.tasks.check_tasks.cleanup_old_metrics",
        "schedule": 3600.0,  # 每小时
    },
    # 每10分钟检查告警升级
    "escalate-alerts": {
        "task": "nexmonitor.server.tasks.alert_tasks.escalate_unacknowledged_alerts",
        "schedule": 600.0,
    },
}
