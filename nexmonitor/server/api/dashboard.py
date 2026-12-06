"""
仪表盘 API - 总览数据
"""
from flask import Blueprint, jsonify
from sqlalchemy.orm import Session
from sqlalchemy import func
from nexmonitor.server.models import get_session_factory, Asset, AlertEvent, AgentRegistry, MetricSnapshot
from nexmonitor.server.api.auth import login_required
from config.settings import get_config
import datetime

dashboard_bp = Blueprint("dashboard", __name__)


def _get_session() -> Session:
    return get_session_factory()()


@dashboard_bp.route("/overview", methods=["GET"])
@login_required
def overview():
    """获取总览数据"""
    session = _get_session()
    try:
        now = datetime.datetime.now()

        # 资产统计
        total_assets = session.query(func.count(Asset.id)).scalar() or 0
        online_assets = session.query(func.count(Asset.id)).filter(Asset.status == "online").scalar() or 0
        offline_assets = session.query(func.count(Asset.id)).filter(Asset.status == "offline").scalar() or 0
        unknown_assets = total_assets - online_assets - offline_assets

        # Agent 统计
        agents = session.query(AgentRegistry).all()
        agent_count = len(agents)
        agent_timeout = get_config().AGENT_HEARTBEAT_TIMEOUT
        online_agents = 0
        for a in agents:
            if a.status != "offline" and a.last_heartbeat and (now - a.last_heartbeat).total_seconds() < agent_timeout:
                online_agents += 1

        # 告警统计
        today = datetime.datetime.now().date()
        today_total = session.query(func.count(AlertEvent.id)).filter(
            func.date(AlertEvent.triggered_at) == today
        ).scalar() or 0
        resolved_today = session.query(func.count(AlertEvent.id)).filter(
            AlertEvent.status == "resolved",
            func.date(AlertEvent.resolved_at) == today,
        ).scalar() or 0
        triggered_alerts = session.query(func.count(AlertEvent.id)).filter(
            AlertEvent.status == "triggered"
        ).scalar() or 0
        acknowledged_alerts = session.query(func.count(AlertEvent.id)).filter(
            AlertEvent.status == "acknowledged"
        ).scalar() or 0

        # 严重告警数
        critical = session.query(func.count(AlertEvent.id)).filter(
            AlertEvent.severity == "critical", AlertEvent.status.in_(["triggered", "acknowledged"])
        ).scalar() or 0
        warnings = session.query(func.count(AlertEvent.id)).filter(
            AlertEvent.severity == "warning", AlertEvent.status.in_(["triggered", "acknowledged"])
        ).scalar() or 0

        return jsonify({
            "assets": {
                "total": total_assets,
                "online": online_assets,
                "offline": offline_assets,
                "unknown": unknown_assets,
                "online_rate": round(online_assets / total_assets * 100, 1) if total_assets > 0 else 0,
            },
            "agents": {
                "total": agent_count,
                "online": online_agents,
                "offline": agent_count - online_agents,
            },
            "alerts": {
                "triggered": triggered_alerts,
                "acknowledged": acknowledged_alerts,
                "critical": critical,
                "warning": warnings,
                "total_active": triggered_alerts + acknowledged_alerts,
                "today_total": today_total,
                "resolved_today": resolved_today,
            },
        })
    finally:
        session.close()


@dashboard_bp.route("/factory-stats", methods=["GET"])
@login_required
def factory_stats():
    """获取各工厂健康状态"""
    session = _get_session()
    try:
        from nexmonitor.server.models import Organization

        orgs = session.query(Organization).all()
        result = []
        for org in orgs:
            org_assets = session.query(Asset).filter(Asset.org_id == org.id).all()

            total = len(org_assets)
            online = sum(1 for a in org_assets if a.status == "online")
            offline = sum(1 for a in org_assets if a.status == "offline")

            # 告警数
            asset_ids = [a.id for a in org_assets]
            active_alerts = 0
            critical_alerts = 0
            if asset_ids:
                active_alerts = session.query(func.count(AlertEvent.id)).filter(
                    AlertEvent.asset_id.in_(asset_ids),
                    AlertEvent.status.in_(["triggered", "acknowledged"]),
                ).scalar() or 0
                critical_alerts = session.query(func.count(AlertEvent.id)).filter(
                    AlertEvent.asset_id.in_(asset_ids),
                    AlertEvent.severity == "critical",
                    AlertEvent.status.in_(["triggered", "acknowledged"]),
                ).scalar() or 0

            health_score = round(online / total * 100, 1) if total > 0 else 0

            result.append({
                "org_id": org.id, "name": org.name, "org_type": org.org_type,
                "asset_count": total, "online_count": online, "offline_count": offline,
                "active_alerts": active_alerts, "critical_alerts": critical_alerts,
                "health_score": health_score,
            })

        return jsonify(result)
    finally:
        session.close()


@dashboard_bp.route("/metric-history/<int:asset_id>", methods=["GET"])
@login_required
def metric_history(asset_id):
    """获取资产指标历史数据（最近24小时）"""
    session = _get_session()
    try:
        hours = int(request.args.get("hours", 24))
        since = datetime.datetime.now() - datetime.timedelta(hours=hours)

        snapshots = session.query(MetricSnapshot).filter(
            MetricSnapshot.asset_id == asset_id,
            MetricSnapshot.collected_at >= since,
        ).order_by(MetricSnapshot.collected_at.asc()).all()

        result = {
            "asset_id": asset_id,
            "timestamps": [],
            "cpu_percent": [],
            "mem_percent": [],
            "disk_percent": [],
            "net_in_mbps": [],
            "net_out_mbps": [],
            "ping_avg_ms": [],
        }
        for s in snapshots:
            ts = s.collected_at.isoformat() if s.collected_at else None
            result["timestamps"].append(ts)
            result["cpu_percent"].append(s.cpu_percent)
            result["mem_percent"].append(s.mem_percent)
            result["disk_percent"].append(s.disk_percent)
            result["net_in_mbps"].append(s.net_in_mbps or 0)
            result["net_out_mbps"].append(s.net_out_mbps or 0)
            result["ping_avg_ms"].append(s.ping_avg_ms)

        return jsonify(result)
    finally:
        session.close()
