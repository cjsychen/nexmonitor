"""
Celery 告警处理任务
"""
import datetime
from sqlalchemy.orm import Session
from sqlalchemy import and_
from nexmonitor.server.tasks.celery_app import celery_app
from nexmonitor.server.models import (
    get_session_factory, MetricSnapshot, AlertRule, AlertEvent, Asset
)
from nexmonitor.server.services.alert_service import check_alerts_for_snapshot
from config.settings import get_config
from loguru import logger

config = get_config()


@celery_app.task(name="nexmonitor.server.tasks.alert_tasks.scan_alerts")
def scan_alerts():
    """
    扫描最近1分钟的指标快照，评估告警规则
    """
    session = get_session_factory()()
    try:
        since = datetime.datetime.now() - datetime.timedelta(minutes=1)
        recent_snapshots = session.query(MetricSnapshot).filter(
            MetricSnapshot.collected_at >= since
        ).order_by(MetricSnapshot.collected_at.asc()).all()

        total_triggered = 0
        for snapshot in recent_snapshots:
            triggered = check_alerts_for_snapshot(snapshot)
            total_triggered += len(triggered)

        if total_triggered > 0:
            logger.info(f"告警扫描完成: 触发 {total_triggered} 条告警")
        return {"scanned": len(recent_snapshots), "triggered": total_triggered}
    except Exception as e:
        logger.error(f"告警扫描失败: {e}")
        return {"error": str(e)}
    finally:
        session.close()


@celery_app.task(name="nexmonitor.server.tasks.alert_tasks.escalate_unacknowledged_alerts")
def escalate_unacknowledged_alerts():
    """
    告警升级：N分钟内未确认的告警，提升等级
    """
    session = get_session_factory()()
    try:
        escalate_time = datetime.datetime.now() - datetime.timedelta(
            minutes=config.ALERT_ESCALATE_MINUTES
        )

        # 查找需要升级的告警
        events = session.query(AlertEvent).filter(
            AlertEvent.status == "triggered",
            AlertEvent.triggered_at <= escalate_time,
        ).all()

        for event in events:
            # 升级严重等级
            if event.severity == "info":
                event.severity = "warning"
            elif event.severity == "warning":
                event.severity = "critical"

            event.notify_count += 1
            event.description = (event.description or "") + (
                f"\n[升级] 已超过{config.ALERT_ESCALATE_MINUTES}分钟未确认，自动升级为{event.severity}"
            )
            logger.warning(f"告警升级: {event.title} -> {event.severity}")

            # 推送升级通知
            from nexmonitor.server.websocket.events import push_alert
            push_alert({
                "id": event.id,
                "asset_id": event.asset_id,
                "severity": event.severity,
                "title": event.title,
                "description": event.description,
                "status": event.status,
                "notify_count": event.notify_count,
                "is_escalation": True,
            })

        session.commit()
        escalated = len(events)
        if escalated > 0:
            logger.info(f"告警升级完成: {escalated} 条")
        return {"escalated": escalated}
    except Exception as e:
        session.rollback()
        logger.error(f"告警升级失败: {e}")
        return {"error": str(e)}
    finally:
        session.close()


@celery_app.task(name="nexmonitor.server.tasks.alert_tasks.auto_close_recovered")
def auto_close_recovered():
    """
    自动关闭已恢复的告警
    """
    session = get_session_factory()()
    try:
        auto_close_time = datetime.timedelta(minutes=config.ALERT_AUTO_CLOSE_MINUTES)

        # 查找最近活跃的告警
        active_events = session.query(AlertEvent).filter(
            AlertEvent.status.in_(["triggered", "acknowledged"])
        ).all()

        closed = 0
        for event in active_events:
            # 检查最近的指标是否已恢复正常
            latest = session.query(MetricSnapshot).filter(
                MetricSnapshot.asset_id == event.asset_id,
                MetricSnapshot.collected_at >= event.triggered_at,
            ).order_by(MetricSnapshot.collected_at.desc()).first()

            if latest and event.metric_name:
                # 获取对应规则
                rule = session.query(AlertRule).filter(AlertRule.id == event.rule_id).first()
                if rule:
                    current_val = getattr(latest, event.metric_name, None)
                    if current_val is not None:
                        from nexmonitor.server.services.alert_service import evaluate_rule
                        # 如果不再满足触发条件，关闭告警
                        if not evaluate_rule(current_val, rule.operator, rule.threshold):
                            event.status = "resolved"
                            event.resolved_at = datetime.datetime.now()
                            event.description = (event.description or "") + (
                                f"\n[自动恢复] 指标已恢复正常 (当前值: {current_val})"
                            )
                            closed += 1

        session.commit()
        if closed > 0:
            logger.info(f"自动关闭已恢复告警: {closed} 条")
        return {"auto_closed": closed}
    except Exception as e:
        session.rollback()
        logger.error(f"自动关闭告警失败: {e}")
        return {"error": str(e)}
    finally:
        session.close()
