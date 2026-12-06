"""
告警管理 API
"""
from flask import Blueprint, request, jsonify
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from nexmonitor.server.models import get_session_factory, AlertRule, AlertEvent, Asset, MaintenanceWindow, Organization
from nexmonitor.server.api.auth import login_required, role_required
import datetime

alerts_bp = Blueprint("alerts", __name__)


def _get_session() -> Session:
    return get_session_factory()()


# ── 告警事件 ──
@alerts_bp.route("/events", methods=["GET"])
@login_required
def list_alert_events():
    """获取告警事件列表"""
    session = _get_session()
    try:
        q = session.query(AlertEvent)
        status = request.args.get("status")
        if status:
            q = q.filter(AlertEvent.status == status)
        severity = request.args.get("severity")
        if severity:
            q = q.filter(AlertEvent.severity == severity)
        asset_id = request.args.get("asset_id")
        if asset_id:
            q = q.filter(AlertEvent.asset_id == int(asset_id))

        page = int(request.args.get("page", 1))
        page_size = int(request.args.get("page_size", 20))
        total = q.count()
        items = q.order_by(desc(AlertEvent.triggered_at)).offset((page - 1) * page_size).limit(page_size).all()

        result = []
        for e in items:
            asset = session.query(Asset).filter(Asset.id == e.asset_id).first()
            result.append({
                "id": e.id, "asset_id": e.asset_id,
                "asset_name": asset.name if asset else "",
                "asset_ip": asset.ip_address if asset else "",
                "severity": e.severity, "title": e.title, "description": e.description,
                "metric_name": e.metric_name, "metric_value": e.metric_value,
                "threshold_value": e.threshold_value,
                "status": e.status,
                "suppressed": bool(e.suppressed),
                "flap_count": e.flap_count or 0,
                "triggered_at": e.triggered_at.isoformat() if e.triggered_at else None,
                "acknowledged_at": e.acknowledged_at.isoformat() if e.acknowledged_at else None,
                "acknowledged_by": e.acknowledged_by,
                "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None,
            })
        return jsonify({"total": total, "page": page, "page_size": page_size, "items": result})
    finally:
        session.close()


@alerts_bp.route("/events/<int:event_id>/acknowledge", methods=["POST"])
@login_required
@role_required("admin", "operator")
def acknowledge_event(event_id):
    """确认告警"""
    session = _get_session()
    try:
        event = session.query(AlertEvent).filter(AlertEvent.id == event_id).first()
        if not event:
            return jsonify({"error": "告警事件不存在"}), 404
        if event.status != "triggered":
            return jsonify({"error": "告警已处理"}), 400
        event.status = "acknowledged"
        event.acknowledged_at = datetime.datetime.now()
        event.acknowledged_by = request.current_user.get("username", "system")
        session.commit()
        return jsonify({"message": "告警已确认"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@alerts_bp.route("/events/<int:event_id>/resolve", methods=["POST"])
@login_required
@role_required("admin", "operator")
def resolve_event(event_id):
    """关闭告警"""
    session = _get_session()
    try:
        event = session.query(AlertEvent).filter(AlertEvent.id == event_id).first()
        if not event:
            return jsonify({"error": "告警事件不存在"}), 404
        if event.status == "resolved":
            return jsonify({"message": "告警已关闭"})
        event.status = "resolved"
        event.resolved_at = datetime.datetime.now()
        session.commit()

        # 手动关闭也发送恢复通知（维护窗口内保持静默）
        if not event.suppressed:
            try:
                from nexmonitor.server.services.alert_service import send_alert_notification
                send_alert_notification(event, event.asset)
            except Exception:
                pass
            # 实时推送恢复事件
            try:
                from nexmonitor.server.websocket.events import push_alert
                push_alert({
                    "id": event.id,
                    "asset_id": event.asset_id,
                    "severity": event.severity,
                    "title": event.title,
                    "description": event.description,
                    "status": "resolved",
                    "is_recovery": True,
                })
            except Exception:
                pass
        return jsonify({"message": "告警已关闭"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


# ── 告警规则 ──
@alerts_bp.route("/rules", methods=["GET"])
@login_required
def list_rules():
    """获取告警规则列表"""
    session = _get_session()
    try:
        rules = session.query(AlertRule).all()
        result = []
        for r in rules:
            asset = session.query(Asset).filter(Asset.id == r.asset_id).first() if r.asset_id else None
            result.append({
                "id": r.id, "asset_id": r.asset_id, "monitor_config_id": r.monitor_config_id,
                "metric_name": r.metric_name, "operator": r.operator, "threshold": r.threshold,
                "severity": r.severity, "duration_seconds": r.duration_seconds,
                "recovery_margin": r.recovery_margin, "recovery_count": r.recovery_count,
                "message_template": r.message_template, "enabled": r.enabled,
                "asset_name": asset.name if asset else "全局",
                "asset_ip": asset.ip_address if asset else "",
            })
        return jsonify(result)
    finally:
        session.close()


@alerts_bp.route("/rules", methods=["POST"])
@login_required
@role_required("admin", "operator")
def create_rule():
    """创建告警规则"""
    session = _get_session()
    try:
        data = request.get_json()
        try:
            recovery_margin = max(0.0, float(data.get("recovery_margin", 0) or 0))
            recovery_count = max(1, int(data.get("recovery_count", 1) or 1))
        except (TypeError, ValueError):
            return jsonify({"error": "恢复余量/连续正常次数格式无效"}), 400

        rule = AlertRule(
            asset_id=data.get("asset_id"), monitor_config_id=data.get("monitor_config_id"),
            metric_name=data["metric_name"], operator=data["operator"],
            threshold=data["threshold"], severity=data.get("severity", "warning"),
            duration_seconds=data.get("duration_seconds", 60),
            recovery_margin=recovery_margin, recovery_count=recovery_count,
            message_template=data.get("message_template"),
            enabled=data.get("enabled", True),
        )
        session.add(rule)
        session.commit()
        return jsonify({"message": "规则创建成功", "rule_id": rule.id}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@alerts_bp.route("/rules/<int:rule_id>", methods=["PUT"])
@login_required
@role_required("admin", "operator")
def update_rule(rule_id):
    """更新告警规则"""
    session = _get_session()
    try:
        rule = session.query(AlertRule).filter(AlertRule.id == rule_id).first()
        if not rule:
            return jsonify({"error": "规则不存在"}), 404
        data = request.get_json()
        for field in ["asset_id", "metric_name", "operator", "threshold", "severity",
                       "duration_seconds", "message_template", "enabled"]:
            if field in data:
                setattr(rule, field, data[field])
        try:
            if "recovery_margin" in data:
                rule.recovery_margin = max(0.0, float(data["recovery_margin"] or 0))
            if "recovery_count" in data:
                rule.recovery_count = max(1, int(data["recovery_count"] or 1))
        except (TypeError, ValueError):
            return jsonify({"error": "恢复余量/连续正常次数格式无效"}), 400
        session.commit()
        return jsonify({"message": "更新成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@alerts_bp.route("/rules/<int:rule_id>", methods=["DELETE"])
@login_required
@role_required("admin", "operator")
def delete_rule(rule_id):
    """删除告警规则"""
    session = _get_session()
    try:
        rule = session.query(AlertRule).filter(AlertRule.id == rule_id).first()
        if not rule:
            return jsonify({"error": "规则不存在"}), 404
        session.delete(rule)
        session.commit()
        return jsonify({"message": "删除成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


# ── 统计 ──
@alerts_bp.route("/stats", methods=["GET"])
@login_required
def alert_stats():
    """告警统计"""
    session = _get_session()
    try:
        # 今日待处理数（仅统计今天触发且尚未确认/关闭的）
        today = datetime.datetime.now().date()
        today_pending = session.query(func.count(AlertEvent.id)).filter(
            func.date(AlertEvent.triggered_at) == today,
            AlertEvent.status == "triggered",
        ).scalar()

        # 各状态数量
        triggered = session.query(func.count(AlertEvent.id)).filter(AlertEvent.status == "triggered").scalar()
        acknowledged = session.query(func.count(AlertEvent.id)).filter(AlertEvent.status == "acknowledged").scalar()

        # 按严重等级
        severity_stats = session.query(
            AlertEvent.severity, func.count(AlertEvent.id)
        ).filter(AlertEvent.status.in_(["triggered", "acknowledged"])).group_by(AlertEvent.severity).all()

        return jsonify({
            "today_pending": today_pending or 0,
            "triggered": triggered,
            "acknowledged": acknowledged or 0,
            "by_severity": {s: c for s, c in severity_stats},
        })
    finally:
        session.close()


# ── 通知测试 ──
@alerts_bp.route("/notifications/test", methods=["POST"])
@login_required
@role_required("admin")
def test_notification():
    """发送测试邮件（仅 admin），用于验证 SMTP 配置"""
    data = request.get_json(silent=True) or {}
    to_addr = (data.get("email") or "").strip() or None
    from nexmonitor.server.services.notification_service import send_test_email

    ok, err = send_test_email(to_addr)
    if ok:
        return jsonify({"message": "测试邮件已发送"})
    return jsonify({"error": err or "测试邮件发送失败"}), 400


# ============================================================
# 维护窗口
# ============================================================
def _parse_dt(value):
    """解析前端传入的时间（ISO 字符串），统一为本地 naive datetime"""
    if not value:
        return None
    if isinstance(value, datetime.datetime):
        dt = value
    else:
        try:
            dt = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def _mw_to_dict(mw, session):
    scope_name = "全局"
    if mw.scope_type == "asset" and mw.scope_id:
        a = session.query(Asset).filter(Asset.id == mw.scope_id).first()
        scope_name = a.name if a else f"资产#{mw.scope_id}"
    elif mw.scope_type == "org" and mw.scope_id:
        o = session.query(Organization).filter(Organization.id == mw.scope_id).first()
        scope_name = o.name if o else f"组织#{mw.scope_id}"
    return {
        "id": mw.id,
        "scope_type": mw.scope_type,
        "scope_id": mw.scope_id,
        "scope_name": scope_name,
        "start_time": mw.start_time.isoformat() if mw.start_time else None,
        "end_time": mw.end_time.isoformat() if mw.end_time else None,
        "reason": mw.reason,
        "created_by": mw.created_by,
        "enabled": bool(mw.enabled),
        "created_at": mw.created_at.isoformat() if mw.created_at else None,
    }


@alerts_bp.route("/maintenance", methods=["GET"])
@login_required
def list_maintenance():
    """获取维护窗口列表"""
    session = _get_session()
    try:
        rows = session.query(MaintenanceWindow).order_by(desc(MaintenanceWindow.start_time)).all()
        return jsonify([_mw_to_dict(m, session) for m in rows])
    finally:
        session.close()


@alerts_bp.route("/maintenance", methods=["POST"])
@login_required
@role_required("admin", "operator")
def create_maintenance():
    """创建维护窗口"""
    data = request.get_json(silent=True) or {}
    scope_type = data.get("scope_type", "global")
    if scope_type not in ("global", "org", "asset"):
        return jsonify({"error": "范围类型无效"}), 400

    scope_id = data.get("scope_id")
    if scope_type == "global":
        scope_id = None
    else:
        try:
            scope_id = int(scope_id)
        except (TypeError, ValueError):
            return jsonify({"error": "请选择组织或资产"}), 400

    start = _parse_dt(data.get("start_time"))
    end = _parse_dt(data.get("end_time"))
    if not start or not end:
        return jsonify({"error": "开始/结束时间格式无效"}), 400
    if end <= start:
        return jsonify({"error": "结束时间必须晚于开始时间"}), 400

    session = _get_session()
    try:
        mw = MaintenanceWindow(
            scope_type=scope_type,
            scope_id=scope_id,
            start_time=start,
            end_time=end,
            reason=data.get("reason", ""),
            created_by=request.current_user.get("username", ""),
            enabled=bool(data.get("enabled", True)),
        )
        session.add(mw)
        session.commit()
        return jsonify({"message": "维护窗口已创建", "id": mw.id}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@alerts_bp.route("/maintenance/<int:mw_id>", methods=["PUT"])
@login_required
@role_required("admin", "operator")
def update_maintenance(mw_id):
    """更新维护窗口"""
    data = request.get_json(silent=True) or {}
    session = _get_session()
    try:
        mw = session.query(MaintenanceWindow).filter(MaintenanceWindow.id == mw_id).first()
        if not mw:
            return jsonify({"error": "维护窗口不存在"}), 404

        if "scope_type" in data:
            if data["scope_type"] not in ("global", "org", "asset"):
                return jsonify({"error": "范围类型无效"}), 400
            mw.scope_type = data["scope_type"]
        if "scope_id" in data:
            if mw.scope_type == "global" or data["scope_id"] in (None, ""):
                mw.scope_id = None
            else:
                try:
                    mw.scope_id = int(data["scope_id"])
                except (TypeError, ValueError):
                    return jsonify({"error": "范围ID无效"}), 400

        if "start_time" in data:
            start = _parse_dt(data["start_time"])
            if not start:
                return jsonify({"error": "开始时间格式无效"}), 400
            mw.start_time = start
        if "end_time" in data:
            end = _parse_dt(data["end_time"])
            if not end:
                return jsonify({"error": "结束时间格式无效"}), 400
            mw.end_time = end

        if "reason" in data:
            mw.reason = data["reason"]
        if "enabled" in data:
            mw.enabled = bool(data["enabled"])

        if mw.scope_type == "global":
            mw.scope_id = None
        elif not mw.scope_id:
            return jsonify({"error": "请选择组织或资产"}), 400
        if mw.end_time <= mw.start_time:
            return jsonify({"error": "结束时间必须晚于开始时间"}), 400

        session.commit()
        return jsonify({"message": "更新成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@alerts_bp.route("/maintenance/<int:mw_id>", methods=["DELETE"])
@login_required
@role_required("admin", "operator")
def delete_maintenance(mw_id):
    """删除维护窗口"""
    session = _get_session()
    try:
        mw = session.query(MaintenanceWindow).filter(MaintenanceWindow.id == mw_id).first()
        if not mw:
            return jsonify({"error": "维护窗口不存在"}), 404
        session.delete(mw)
        session.commit()
        return jsonify({"message": "删除成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()
