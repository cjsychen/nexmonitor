"""
Celery 后台检查任务
"""
import datetime
from sqlalchemy.orm import Session
from nexmonitor.server.tasks.celery_app import celery_app
from nexmonitor.server.models import get_session_factory, AgentRegistry, MetricSnapshot, Asset
from config.settings import get_config
from loguru import logger

config = get_config()


@celery_app.task(name="nexmonitor.server.tasks.check_tasks.check_agent_heartbeats")
def check_agent_heartbeats():
    """检查Agent心跳，标记超时离线"""
    session = get_session_factory()()
    try:
        now = datetime.datetime.now()
        timeout_seconds = config.AGENT_HEARTBEAT_TIMEOUT

        agents = session.query(AgentRegistry).filter(AgentRegistry.status == "online").all()
        for agent in agents:
            if agent.last_heartbeat and (now - agent.last_heartbeat).total_seconds() > timeout_seconds:
                agent.status = "offline"
                logger.warning(f"Agent 心跳超时: {agent.agent_key} ({agent.hostname})")

                # WebSocket 推送
                from nexmonitor.server.websocket.events import push_agent_status
                push_agent_status(agent.agent_key, "offline")

        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"Agent心跳检查失败: {e}")
    finally:
        session.close()


@celery_app.task(name="nexmonitor.server.tasks.check_tasks.cleanup_old_metrics")
def cleanup_old_metrics():
    """清理过期指标数据"""
    session = get_session_factory()()
    try:
        cutoff = datetime.datetime.now() - datetime.timedelta(days=config.METRICS_RETENTION_DAYS)
        deleted = session.query(MetricSnapshot).filter(MetricSnapshot.collected_at < cutoff).delete()
        session.commit()
        if deleted > 0:
            logger.info(f"清理过期指标数据: {deleted} 条")
        return {"deleted": deleted}
    except Exception as e:
        session.rollback()
        logger.error(f"清理指标失败: {e}")
        return {"error": str(e)}
    finally:
        session.close()


@celery_app.task(name="nexmonitor.server.tasks.check_tasks.update_asset_status")
def update_asset_status_from_metrics():
    """根据最新指标更新资产状态"""
    session = get_session_factory()()
    try:
        assets = session.query(Asset).all()
        now = datetime.datetime.now()
        timeout = datetime.timedelta(minutes=5)

        for asset in assets:
            latest = session.query(MetricSnapshot).filter(
                MetricSnapshot.asset_id == asset.id
            ).order_by(MetricSnapshot.collected_at.desc()).first()

            if latest and latest.collected_at:
                if latest.ping_loss_pct is not None and latest.ping_loss_pct >= 100:
                    new_status = "offline"
                elif latest.ping_loss_pct is not None and latest.ping_loss_pct > 50:
                    new_status = "offline"
                elif (now - latest.collected_at) > timeout:
                    new_status = "unknown"
                else:
                    new_status = "online"

                if asset.status != new_status:
                    old_status = asset.status
                    asset.status = new_status
                    # WebSocket 推送
                    from nexmonitor.server.websocket.events import push_asset_status_change
                    push_asset_status_change(asset.id, old_status, new_status)

        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"更新资产状态失败: {e}")
    finally:
        session.close()
