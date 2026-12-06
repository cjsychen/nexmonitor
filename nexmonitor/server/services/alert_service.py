"""
告警引擎 - 规则计算与告警生成
"""
import datetime
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc
from nexmonitor.server.models import (
    get_session_factory, AlertRule, AlertEvent, Asset, MetricSnapshot, MaintenanceWindow
)
from nexmonitor.server.websocket.events import push_alert
from config.settings import get_config
from loguru import logger

config = get_config()

# 比较运算符映射
_OP_MAP = {
    ">": lambda v, t: v > t,
    "<": lambda v, t: v < t,
    ">=": lambda v, t: v >= t,
    "<=": lambda v, t: v <= t,
    "==": lambda v, t: v == t,
    "!=": lambda v, t: v != t,
}


def evaluate_rule(metric_value, operator: str, threshold) -> bool:
    """评估单条规则是否触发（支持数值和字符串比较）"""
    fn = _OP_MAP.get(operator)
    if fn is None:
        return False
    try:
        # 对于 == 和 != 操作符，支持字符串直接比较
        if operator in ("==", "!="):
            try:
                return fn(float(metric_value), float(threshold))
            except (TypeError, ValueError):
                return fn(str(metric_value), str(threshold))
        return fn(float(metric_value), float(threshold))
    except (TypeError, ValueError):
        return False


def is_in_maintenance(session: Session, asset_id: int, org_id: int = None,
                      now: datetime.datetime = None) -> bool:
    """判断资产当前是否处于维护窗口（global/org/asset 任一命中）"""
    now = now or datetime.datetime.now()
    windows = session.query(MaintenanceWindow).filter(
        MaintenanceWindow.enabled == True,
        MaintenanceWindow.start_time <= now,
        MaintenanceWindow.end_time >= now,
    ).all()
    for w in windows:
        if w.scope_type == "global":
            return True
        if w.scope_type == "asset" and w.scope_id == asset_id:
            return True
        if w.scope_type == "org" and org_id is not None and w.scope_id == org_id:
            return True
    return False


def check_alerts_for_snapshot(snapshot: MetricSnapshot) -> list:
    """
    针对一条指标快照，检查所有匹配的告警规则
    返回触发的告警事件ID列表
    """
    session = get_session_factory()()
    triggered_events = []

    try:
        # 获取该资产的所有启用规则
        rules = session.query(AlertRule).filter(
            AlertRule.asset_id == snapshot.asset_id,
            AlertRule.enabled == True,
        ).all()

        # 也检查全局规则 (asset_id 为 NULL)
        global_rules = session.query(AlertRule).filter(
            AlertRule.asset_id == None,
            AlertRule.enabled == True,
        ).all()
        rules.extend(global_rules)

        asset = session.query(Asset).filter(Asset.id == snapshot.asset_id).first()

        for rule in rules:
            # 获取指标值
            metric_value = getattr(snapshot, rule.metric_name, None)
            if metric_value is None:
                continue

            # 评估阈值
            if evaluate_rule(metric_value, rule.operator, rule.threshold):
                # ── 持续时间检查 ──
                # 规则设置了 duration_seconds 时，需要确认该指标已连续超标达到指定秒数。
                # 实现方式：以当前 snapshot 的时间为基准，回溯 2*duration 的历史数据，
                # 从后往前找到最后一个正常点，确认从该正常点之后到当前的所有数据都异常，
                # 且时间跨度 >= duration_seconds（避免扫描相位差导致的历史覆盖不足）。
                if rule.duration_seconds and rule.duration_seconds > 0:
                    metric_col = getattr(MetricSnapshot, rule.metric_name, None)
                    if metric_col is None:
                        continue
                    lookback = snapshot.collected_at - datetime.timedelta(
                        seconds=rule.duration_seconds * 2
                    )
                    # 只取该指标非空的快照，避免 server_ping 等空指标快照拉长异常时间跨度
                    history = session.query(MetricSnapshot).filter(
                        MetricSnapshot.asset_id == snapshot.asset_id,
                        MetricSnapshot.collected_at >= lookback,
                        metric_col.isnot(None),
                    ).order_by(MetricSnapshot.collected_at.asc()).all()

                    if len(history) < 2:
                        logger.debug(
                            f"[规则:{rule.id}] {asset.name if asset else snapshot.asset_id} "
                            f"{rule.metric_name} 历史数据不足({len(history)}个)，"
                            f"跳过(duration={rule.duration_seconds}s)"
                        )
                        continue

                    # 从后往前找最后一个正常的 snapshot
                    last_normal_idx = -1
                    for i in range(len(history) - 1, -1, -1):
                        val = getattr(history[i], rule.metric_name, None)
                        if val is not None and not evaluate_rule(
                            val, rule.operator, rule.threshold
                        ):
                            last_normal_idx = i
                            break

                    # 取最后一个正常点之后的异常数据
                    if last_normal_idx == -1:
                        abnormal_history = history
                    else:
                        abnormal_history = history[last_normal_idx + 1:]

                    if len(abnormal_history) < 2:
                        logger.debug(
                            f"[规则:{rule.id}] {asset.name if asset else snapshot.asset_id} "
                            f"{rule.metric_name} 异常数据点不足({len(abnormal_history)}个)，"
                            f"跳过(duration={rule.duration_seconds}s)"
                        )
                        continue

                    span = (
                        abnormal_history[-1].collected_at
                        - abnormal_history[0].collected_at
                    ).total_seconds()
                    if span < (rule.duration_seconds - 1):  # 1秒容差，避免浮点精度导致临界跳过
                        logger.debug(
                            f"[规则:{rule.id}] {asset.name if asset else snapshot.asset_id} "
                            f"{rule.metric_name} 异常仅持续{span:.0f}s，"
                            f"未达到{rule.duration_seconds}s，跳过"
                        )
                        continue

                    # 再次确认异常段内所有有效点都超标（跳过无该指标的数据）
                    valid_history = [
                        h for h in abnormal_history
                        if getattr(h, rule.metric_name, None) is not None
                    ]
                    if not valid_history:
                        logger.debug(
                            f"[规则:{rule.id}] {asset.name if asset else snapshot.asset_id} "
                            f"{rule.metric_name} 异常段内无有效指标数据，跳过"
                        )
                        continue
                    all_exceeded = all(
                        evaluate_rule(
                            getattr(h, rule.metric_name), rule.operator, rule.threshold
                        )
                        for h in valid_history
                    )
                    if not all_exceeded:
                        logger.debug(
                            f"[规则:{rule.id}] {asset.name if asset else snapshot.asset_id} "
                            f"{rule.metric_name} 异常段内存在正常数据，跳过"
                        )
                        continue

                # ── 防抖：同一资产+同一指标已有活跃告警则跳过 ──
                # 注意：按 (asset_id + metric_name) 去重，而非 rule_id，
                # 避免同一指标被多条规则(资产专属+全局)匹配时产生重复告警。
                # 只要状态是 triggered/acknowledged（异常未恢复），就不再重复创建，
                # 不受 ALERT_DEBOUNCE_SECONDS 时间窗口限制。
                existing = session.query(AlertEvent).filter(
                    AlertEvent.asset_id == snapshot.asset_id,
                    AlertEvent.metric_name == rule.metric_name,
                    AlertEvent.status.in_(["triggered", "acknowledged"]),
                ).first()

                if existing:
                    # 更新已有告警的描述和数值，避免重复创建
                    existing.metric_value = metric_value
                    existing.description = _build_description(asset, rule, metric_value)
                    # 关闭自动升级时，事件等级始终回到规则等级（修正历史被升级的事件）
                    if not getattr(config, "ALERT_ESCALATE_ENABLED", False):
                        existing.severity = rule.severity
                    session.commit()
                    continue

                # ── 抖动合并：窗口内恢复后再次触发，复用最近已恢复事件 ──
                flap_window = int(getattr(config, "ALERT_FLAP_WINDOW_MINUTES", 10))
                flap_threshold = int(getattr(config, "ALERT_FLAP_THRESHOLD", 3))
                if flap_window > 0:
                    since = datetime.datetime.now() - datetime.timedelta(minutes=flap_window)
                    recent = session.query(AlertEvent).filter(
                        AlertEvent.asset_id == snapshot.asset_id,
                        AlertEvent.metric_name == rule.metric_name,
                        AlertEvent.status == "resolved",
                        AlertEvent.resolved_at >= since,
                    ).order_by(AlertEvent.resolved_at.desc()).first()

                    if recent:
                        recent.status = "triggered"
                        recent.resolved_at = None
                        recent.triggered_at = datetime.datetime.now()
                        recent.acknowledged_at = None
                        recent.acknowledged_by = None
                        recent.metric_value = metric_value
                        recent.normal_count = 0
                        recent.flap_count = (recent.flap_count or 0) + 1
                        # 事件等级始终与规则一致（历史被升级的事件在重触发时纠正）
                        recent.severity = rule.severity

                        note = (
                            f"\n[抖动重触发] 恢复后{flap_window}分钟内再次触发"
                            f"（第{recent.flap_count}次）"
                        )
                        flap_silent = recent.flap_count > flap_threshold
                        if flap_silent:
                            note += "，已静默后续重复通知"
                            # 仅在开启自动升级时提升等级
                            if getattr(config, "ALERT_ESCALATE_ENABLED", False):
                                order = ["info", "warning", "critical"]
                                idx = order.index(recent.severity) if recent.severity in order else 1
                                recent.severity = order[min(idx + 1, len(order) - 1)]
                                note += f"，并升级为{recent.severity}"

                        recent.description = (recent.description or "") + note

                        in_window = is_in_maintenance(
                            session, snapshot.asset_id, asset.org_id if asset else None
                        )
                        if in_window:
                            recent.suppressed = True
                        silent = flap_silent or bool(recent.suppressed) or in_window

                        session.commit()
                        triggered_events.append(recent.id)

                        if not silent:
                            try:
                                push_alert({
                                    "id": recent.id,
                                    "asset_id": recent.asset_id,
                                    "asset_name": asset.name if asset else "未知",
                                    "asset_ip": asset.ip_address if asset else "",
                                    "severity": recent.severity,
                                    "title": recent.title,
                                    "status": "triggered",
                                    "metric_name": recent.metric_name,
                                    "metric_value": recent.metric_value,
                                    "threshold_value": recent.threshold_value,
                                    "is_flap": True,
                                    "flap_count": recent.flap_count,
                                })
                            except Exception as e:
                                logger.warning(f"WebSocket推送失败: {e}")
                            try:
                                send_alert_notification(recent, asset)
                            except Exception as e:
                                logger.warning(f"告警通知发送失败: {e}")
                        continue

                # 创建告警事件
                title = _format_message_template(rule.message_template, asset, rule, metric_value) \
                        or _default_alert_title(asset, rule, metric_value)
                description = _build_description(asset, rule, metric_value)
                suppressed = is_in_maintenance(
                    session, snapshot.asset_id, asset.org_id if asset else None
                )
                event = AlertEvent(
                    rule_id=rule.id,
                    asset_id=snapshot.asset_id,
                    severity=rule.severity,
                    title=title,
                    description=description + ("\n[维护窗口] 通知已静默" if suppressed else ""),
                    metric_name=rule.metric_name,
                    metric_value=metric_value,
                    threshold_value=rule.threshold,
                    status="triggered",
                    suppressed=suppressed,
                    triggered_at=datetime.datetime.now(),  # 用本地时间（北京时间），不用 DB 默认的 UTC
                )
                session.add(event)
                session.commit()

                triggered_events.append(event.id)

                if not suppressed:
                    # WebSocket 推送
                    try:
                        push_alert({
                            "id": event.id,
                            "asset_id": event.asset_id,
                            "asset_name": asset.name if asset else "未知",
                            "asset_ip": asset.ip_address if asset else "",
                            "severity": event.severity,
                            "title": event.title,
                            "status": "triggered",
                            "metric_name": event.metric_name,
                            "metric_value": event.metric_value,
                            "threshold_value": event.threshold_value,
                            "triggered_at": event.triggered_at.isoformat() if event.triggered_at else None,
                        })
                    except Exception as e:
                        logger.warning(f"WebSocket推送失败: {e}")

                    # 发送通知
                    try:
                        send_alert_notification(event, asset)
                    except Exception as e:
                        logger.warning(f"告警通知发送失败: {e}")

        return triggered_events
    except Exception as e:
        session.rollback()
        logger.error(f"告警规则评估失败: {e}")
        return []
    finally:
        session.close()


def _default_alert_title(asset, rule, value) -> str:
    """生成默认告警标题"""
    metric_names = {
        "cpu_percent": "CPU使用率", "mem_percent": "内存使用率",
        "disk_percent": "磁盘使用率", "ping_loss_pct": "Ping丢包率",
        "ping_avg_ms": "Ping延迟", "service_status": "服务运行状态",
        "process_status": "进程运行状态",
        "snmp_cpu_percent": "SNMP CPU使用率", "snmp_mem_percent": "SNMP 内存使用率",
    }
    metric_cn = metric_names.get(rule.metric_name, rule.metric_name)
    asset_name = asset.name if asset else "未知设备"
    return f"[{asset_name}] {metric_cn} {rule.operator}{rule.threshold} (当前: {value})"


def _format_message_template(template: str, asset, rule, value) -> Optional[str]:
    """格式化用户自定义的消息模板"""
    if not template:
        return None
    metric_names = {
        "cpu_percent": "CPU使用率", "mem_percent": "内存使用率",
        "disk_percent": "磁盘使用率", "ping_loss_pct": "Ping丢包率",
        "ping_avg_ms": "Ping延迟", "service_status": "服务运行状态",
        "process_status": "进程运行状态",
        "snmp_cpu_percent": "SNMP CPU使用率", "snmp_mem_percent": "SNMP 内存使用率",
    }
    try:
        return template.format(
            asset_name=asset.name if asset else "未知设备",
            metric_name=metric_names.get(rule.metric_name, rule.metric_name),
            metric_value=value,
            threshold=rule.threshold,
        )
    except (KeyError, ValueError):
        # 模板格式不对时回退到原始模板
        return template


def _build_description(asset, rule, value) -> str:
    """构建告警详情"""
    lines = [
        f"设备: {asset.name if asset else '未知'}",
        f"指标: {rule.metric_name}",
        f"条件: {rule.metric_name} {rule.operator} {rule.threshold}",
        f"当前值: {value}",
        f"严重等级: {rule.severity}",
        f"触发时间: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    return "\n".join(lines)


def auto_resolve_alerts(asset_id: int, metric_name: str, current_value: float, rule: AlertRule):
    """当指标恢复正常时，自动关闭相关告警"""
    session = get_session_factory()()
    try:
        # 判断是否恢复到正常范围
        if rule.operator in (">", ">="):
            recovered = current_value <= rule.threshold
        elif rule.operator in ("<", "<="):
            recovered = current_value >= rule.threshold
        else:
            recovered = not evaluate_rule(current_value, rule.operator, rule.threshold)

        if recovered:
            events = session.query(AlertEvent).filter(
                AlertEvent.rule_id == rule.id,
                AlertEvent.asset_id == asset_id,
                AlertEvent.status.in_(["triggered", "acknowledged"]),
            ).all()
            for e in events:
                e.status = "resolved"
                e.resolved_at = datetime.datetime.now()
                logger.warning(f"告警自动恢复: {e.title}")
            session.commit()
    except Exception as e:
        session.rollback()
    finally:
        session.close()


def send_alert_notification(event: AlertEvent, asset=None):
    """发送告警通知（邮件），失败不影响告警主流程"""
    try:
        from nexmonitor.server.services.notification_service import notify_alert
        notify_alert(event, asset)
    except Exception as e:
        logger.warning(f"告警通知发送失败: {e}")
