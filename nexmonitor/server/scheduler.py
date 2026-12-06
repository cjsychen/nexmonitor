"""
NexMonitor 后台任务调度器 (基于 APScheduler)
纯 Windows 兼容，无需 Redis/Celery
"""
import atexit
import datetime
import platform
import subprocess
import sys
import threading
from apscheduler.schedulers.background import BackgroundScheduler
from loguru import logger

_scheduler: BackgroundScheduler = None
_lock = threading.Lock()


def get_scheduler() -> BackgroundScheduler:
    """获取全局调度器实例"""
    global _scheduler
    if _scheduler is None:
        with _lock:
            if _scheduler is None:
                _scheduler = BackgroundScheduler(
                    timezone="Asia/Shanghai",
                    daemon=True,
                )
    return _scheduler


def start_scheduler():
    """启动调度器，注册所有定时任务"""
    scheduler = get_scheduler()

    if scheduler.running:
        logger.info("调度器已在运行")
        return

    # ── 每30秒: 检查Agent心跳超时 ──
    scheduler.add_job(
        _check_agent_heartbeats,
        trigger="interval",
        seconds=30,
        id="check_agent_heartbeats",
        replace_existing=True,
    )

    # ── 每60秒: 扫描告警规则 ──
    scheduler.add_job(
        _scan_alerts,
        trigger="interval",
        seconds=60,
        id="scan_alerts",
        replace_existing=True,
    )

    # ── 每10分钟: 告警升级 ──
    scheduler.add_job(
        _escalate_alerts,
        trigger="interval",
        seconds=600,
        id="escalate_alerts",
        replace_existing=True,
    )

    # ── 自动恢复告警(间隔由 ALERT_AUTO_CLOSE_MINUTES 配置决定) ──
    from config.settings import get_config
    auto_close_seconds = get_config().ALERT_AUTO_CLOSE_MINUTES * 60
    scheduler.add_job(
        _auto_close_alerts,
        trigger="interval",
        seconds=auto_close_seconds,
        id="auto_close_alerts",
        replace_existing=True,
    )

    # ── 每60秒: 服务端主动Ping探测(含资产状态更新) ──
    scheduler.add_job(
        _server_side_ping_probe,
        trigger="interval",
        seconds=60,
        id="server_side_ping_probe",
        replace_existing=True,
    )

    # ── 每小时: 清理过期指标 ──
    scheduler.add_job(
        _cleanup_old_metrics,
        trigger="interval",
        seconds=3600,
        id="cleanup_old_metrics",
        replace_existing=True,
    )

    scheduler.start()
    logger.warning("后台任务调度器已启动 (Agent心跳/服务端Ping探测/告警扫描/告警升级/自动恢复/资产状态)")
    atexit.register(lambda: scheduler.shutdown(wait=False))


# ============================================================
# 任务实现 (从 Celery tasks 移植)
# ============================================================

def _check_agent_heartbeats():
    """检查Agent心跳，标记超时离线"""
    from nexmonitor.server.models import get_session_factory, AgentRegistry
    from config.settings import get_config
    config = get_config()

    session = get_session_factory()()
    try:
        now = datetime.datetime.now()
        timeout_seconds = config.AGENT_HEARTBEAT_TIMEOUT

        agents = session.query(AgentRegistry).filter(AgentRegistry.status == "online").all()
        for agent in agents:
            if agent.last_heartbeat and (now - agent.last_heartbeat).total_seconds() > timeout_seconds:
                agent.status = "offline"
                logger.warning(f"Agent 心跳超时: {agent.agent_key} ({agent.hostname})")

                from nexmonitor.server.websocket.events import push_agent_status
                push_agent_status(agent.agent_key, "offline")

        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"Agent心跳检查失败: {e}")
    finally:
        session.close()


# 记录上次扫描的截止时间，避免同一 snapshot 被重复评估
_last_scan_time: datetime.datetime = None


def _scan_alerts():
    """扫描最近指标快照，评估告警规则"""
    global _last_scan_time
    from nexmonitor.server.models import get_session_factory, MetricSnapshot
    from nexmonitor.server.services.alert_service import check_alerts_for_snapshot

    session = get_session_factory()()
    try:
        # 只扫描上次扫描之后的新快照，避免重复评估
        # 首次扫描兜底取最近 2 分钟
        if _last_scan_time is None:
            since = datetime.datetime.now() - datetime.timedelta(minutes=2)
        else:
            since = _last_scan_time - datetime.timedelta(seconds=5)  # 少量重叠防遗漏

        now = datetime.datetime.now()
        recent_snapshots = session.query(MetricSnapshot).filter(
            MetricSnapshot.collected_at >= since,
            MetricSnapshot.collected_at <= now,
        ).order_by(MetricSnapshot.collected_at.asc()).all()

        # 按 asset_id 去重，同一扫描周期内只评估每个资产的最新 snapshot
        # 优先保留包含更多系统指标（cpu/mem/disk）的 snapshot，
        # 避免 server_ping（只有 ping 数据）覆盖 Agent 上报的 WMI 数据。
        asset_snapshots = {}
        for s in recent_snapshots:
            existing = asset_snapshots.get(s.asset_id)
            if existing is None:
                asset_snapshots[s.asset_id] = s
            else:
                # 计算指标丰富度（非 None 字段数）
                def richness(sn):
                    return sum(
                        1 for f in (sn.cpu_percent, sn.mem_percent, sn.disk_percent)
                        if f is not None
                    )
                if richness(s) > richness(existing) or (
                    richness(s) == richness(existing)
                    and s.collected_at > existing.collected_at
                ):
                    asset_snapshots[s.asset_id] = s

        unique_snapshots = list(asset_snapshots.values())

        total_triggered = 0
        for snapshot in unique_snapshots:
            triggered = check_alerts_for_snapshot(snapshot)
            total_triggered += len(triggered)

        _last_scan_time = now

        if total_triggered > 0:
            logger.warning(f"告警扫描: 触发 {total_triggered} 条告警 (评估 {len(unique_snapshots)} 个资产)")
    except Exception as e:
        logger.error(f"告警扫描失败: {e}")
    finally:
        session.close()


def _escalate_alerts():
    """告警升级：按持续时长逐级提升，每个等级只升一次（含已确认告警）"""
    from nexmonitor.server.models import get_session_factory, AlertEvent
    from nexmonitor.server.websocket.events import push_alert
    from nexmonitor.server.services.alert_service import is_in_maintenance
    from config.settings import get_config
    config = get_config()

    # 未开启自动升级时，保持事件等级与规则一致
    if not getattr(config, "ALERT_ESCALATE_ENABLED", False):
        return

    # 等级顺序，critical 为上限
    severity_order = ["info", "warning", "critical"]

    session = get_session_factory()()
    try:
        now = datetime.datetime.now()
        interval_seconds = max(config.ALERT_ESCALATE_MINUTES * 60, 1)
        escalate_time = now - datetime.timedelta(minutes=config.ALERT_ESCALATE_MINUTES)

        # 包含 triggered 与 acknowledged：已确认但未恢复的告警同样按策略升级
        events = session.query(AlertEvent).filter(
            AlertEvent.status.in_(["triggered", "acknowledged"]),
            AlertEvent.triggered_at <= escalate_time,
        ).all()

        escalated = 0
        for event in events:
            cur_idx = severity_order.index(event.severity) if event.severity in severity_order else 0
            if cur_idx >= len(severity_order) - 1:
                continue  # 已到最高级，不再升级

            elapsed = (now - event.triggered_at).total_seconds()
            # 依据已过去的升级周期计算目标等级，同一周期内结果一致，天然幂等
            target_idx = min(len(severity_order) - 1, int(elapsed // interval_seconds))
            if target_idx <= cur_idx:
                continue

            event.severity = severity_order[target_idx]
            event.notify_count = (event.notify_count or 0) + 1
            event.description = (event.description or "") + (
                f"\n[升级] 已超过{config.ALERT_ESCALATE_MINUTES}分钟未恢复，自动升级为{event.severity}"
            )
            escalated += 1
            logger.warning(f"告警升级: {event.title} -> {event.severity}")

            asset = getattr(event, "asset", None)
            suppressed = bool(event.suppressed) or is_in_maintenance(
                session, event.asset_id, getattr(asset, "org_id", None)
            )
            if suppressed and not event.suppressed:
                event.suppressed = True
                event.description = (event.description or "") + "\n[维护窗口] 通知已静默"

            if not suppressed:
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

                # 升级通知（邮件）
                try:
                    from nexmonitor.server.services.alert_service import send_alert_notification
                    send_alert_notification(event, getattr(event, "asset", None))
                except Exception as e:
                    logger.warning(f"告警升级通知发送失败: {e}")

        session.commit()
        if escalated > 0:
            logger.warning(f"告警升级完成: {escalated} 条")
    except Exception as e:
        session.rollback()
        logger.error(f"告警升级失败: {e}")
    finally:
        session.close()


def _auto_close_alerts():
    """自动关闭已恢复的告警"""
    from nexmonitor.server.models import get_session_factory, AlertEvent, AlertRule, MetricSnapshot
    from nexmonitor.server.services.alert_service import evaluate_rule, is_in_maintenance
    from config.settings import get_config
    config = get_config()

    session = get_session_factory()()
    try:
        active_events = session.query(AlertEvent).filter(
            AlertEvent.status.in_(["triggered", "acknowledged"])
        ).all()

        closed = 0
        for event in active_events:
            if not event.metric_name:
                continue
            metric_col = getattr(MetricSnapshot, event.metric_name, None)
            if metric_col is None:
                continue

            # 只取该指标非空的最新快照，避免 server_ping 等空指标快照导致无法判断恢复
            latest = session.query(MetricSnapshot).filter(
                MetricSnapshot.asset_id == event.asset_id,
                MetricSnapshot.collected_at >= event.triggered_at,
                metric_col.isnot(None),
            ).order_by(MetricSnapshot.collected_at.desc()).first()

            if not latest:
                continue

            rule = session.query(AlertRule).filter(AlertRule.id == event.rule_id).first()
            if not rule:
                continue

            current_val = getattr(latest, event.metric_name, None)
            if current_val is None:
                continue

            margin = float(getattr(rule, "recovery_margin", 0) or 0)
            required = max(1, int(getattr(rule, "recovery_count", 1) or 1))

            # ── 恢复判定：先不满足触发条件，再要求越过恢复余量（滞后区间）──
            is_normal = False
            if not evaluate_rule(current_val, rule.operator, rule.threshold):
                if margin <= 0 or rule.operator not in (">", ">=", "<", "<="):
                    is_normal = True
                else:
                    try:
                        v, t = float(current_val), float(rule.threshold)
                        if rule.operator in (">", ">="):
                            is_normal = v <= t - margin
                        else:
                            is_normal = v >= t + margin
                    except (TypeError, ValueError):
                        # 非数值指标无法计算余量，按已恢复处理
                        is_normal = True

            if not is_normal:
                # 仍未恢复或处在滞后区间 → 连续正常计数清零
                if event.normal_count:
                    event.normal_count = 0
                continue

            # 连续正常达到要求次数才关闭，避免临界值抖动
            event.normal_count = (event.normal_count or 0) + 1
            if event.normal_count < required:
                continue

            event.status = "resolved"
            event.resolved_at = datetime.datetime.now()
            event.normal_count = 0
            event.description = (event.description or "") + (
                f"\n[自动恢复] 指标已恢复正常 (当前值: {current_val})"
            )
            closed += 1

            # 恢复通知（邮件）
            asset = getattr(event, "asset", None)
            suppressed = bool(event.suppressed) or is_in_maintenance(
                session, event.asset_id, getattr(asset, "org_id", None)
            )
            if suppressed and not event.suppressed:
                event.suppressed = True

            if not suppressed:
                try:
                    from nexmonitor.server.services.alert_service import send_alert_notification
                    send_alert_notification(event, asset)
                except Exception as e:
                    logger.warning(f"告警恢复通知发送失败: {e}")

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
                except Exception as e:
                    logger.warning(f"告警恢复推送失败: {e}")

        session.commit()
        if closed > 0:
            logger.info(f"自动关闭已恢复告警: {closed} 条")
    except Exception as e:
        session.rollback()
        logger.error(f"自动关闭告警失败: {e}")
    finally:
        session.close()


def _server_side_ping_probe():
    """服务端主动Ping探测 - 不依赖Agent，直接从Server发起ping，并同步更新资产状态"""
    import subprocess
    import sys as _sys
    import re as _re

    from nexmonitor.server.models import get_session_factory, Asset, MetricSnapshot
    from nexmonitor.common.utils import decode_console_bytes
    from config.settings import get_config

    _config = get_config()
    session = get_session_factory()()
    try:
        assets = session.query(Asset).all()
        now = datetime.datetime.now()
        status_changes = []

        for asset in assets:
            if not asset.ip_address:
                continue
            host = asset.ip_address

            # 执行 ping (兼容 Windows/Linux)
            try:
                system_name = platform.system().lower()
                if system_name == "windows":
                    cmd = ["ping", "-n", "2", "-w", "3000", host]
                else:
                    cmd = ["ping", "-c", "2", "-W", "3", host]

                _cf = subprocess.CREATE_NO_WINDOW if _sys.platform == "win32" else 0
                proc = subprocess.run(
                    cmd, capture_output=True, timeout=15,
                    creationflags=_cf,
                )
                # 按字节读取后再多编码回退解码，避免中文 Windows 的 GBK 输出被 UTF-8 解码失败
                output = decode_console_bytes(proc.stdout) + " " + decode_console_bytes(proc.stderr)

                # 检测不可达模式
                unreachable_patterns = [
                    r"Destination host unreachable", r"Destination.*Unreachable",
                    r"请求超时", r"一般失败", r"Packet filtered",
                    r"No route to host", r"Host unreachable",
                    r"无法访问目标主机", r"无法访问目标网络",
                ]
                is_unreachable = any(
                    _re.search(p, output, _re.IGNORECASE) for p in unreachable_patterns
                )

                loss_pct = 100.0
                avg_ms = None

                if not is_unreachable and proc.returncode == 0:
                    loss_m = _re.search(r"(\d+)%\s*(?:loss|丢失)", output, _re.IGNORECASE)
                    if not loss_m:
                        loss_m = _re.search(r"(\d+)%", output)
                    if loss_m:
                        loss_pct = float(loss_m.group(1))

                    # 延迟解析
                    if system_name == "windows":
                        avg_m = _re.search(r"平均\s*=\s*([\d.]+)\s*ms", output)
                        if avg_m:
                            avg_ms = float(avg_m.group(1))
                    else:
                        rtt_m = _re.search(
                            r"rtt\s+min/avg/max.*?=\s*([\d.]+)/([\d.]+)/([\d.]+)",
                            output,
                        )
                        if rtt_m:
                            avg_ms = float(rtt_m.group(2))

            except Exception as e:
                logger.warning(f"服务端Ping异常 [{host}]: {e}")
                loss_pct = 100.0
                avg_ms = None

            # 写入指标快照（供告警评估和历史查询使用）
            snapshot = MetricSnapshot(
                asset_id=asset.id,
                check_type="server_ping",
                ping_loss_pct=loss_pct,
                ping_avg_ms=avg_ms,
                collected_at=now,
            )
            session.add(snapshot)

            # ── 同步更新资产状态 ──
            if loss_pct >= 100:
                new_status = "offline"
            elif loss_pct >= 50:
                new_status = "offline"
            else:
                new_status = "online"

            if asset.status != new_status:
                old_status = asset.status
                asset.status = new_status
                status_changes.append((asset, old_status, new_status))

        session.commit()

        # 推送状态变更通知 & 同步链路状态
        if status_changes:
            from nexmonitor.server.websocket.events import push_asset_status_change
            from nexmonitor.server.services.link_service import sync_link_status_for_asset
            for asset, old_s, new_s in status_changes:
                push_asset_status_change(asset.id, old_s, new_s)
                logger.warning(f"资产状态变更: {asset.name}({asset.ip_address}) {old_s} -> {new_s}")
                try:
                    sync_link_status_for_asset(asset.id, session)
                except Exception:
                    pass
            # 提交链路状态变更
            try:
                session.commit()
            except Exception:
                session.rollback()

        logger.debug(f"服务端Ping探测完成: {len(assets)} 个资产, {len(status_changes)} 个状态变更")
    except Exception as e:
        session.rollback()
        logger.error(f"服务端Ping探测失败: {e}")
    finally:
        session.close()


def _cleanup_old_metrics():
    """清理过期指标数据"""
    from nexmonitor.server.models import get_session_factory, MetricSnapshot
    from config.settings import get_config
    config = get_config()

    session = get_session_factory()()
    try:
        cutoff = datetime.datetime.now() - datetime.timedelta(days=config.METRICS_RETENTION_DAYS)
        deleted = session.query(MetricSnapshot).filter(
            MetricSnapshot.collected_at < cutoff
        ).delete()
        session.commit()
        if deleted > 0:
            logger.info(f"清理过期指标数据: {deleted} 条")
    except Exception as e:
        session.rollback()
        logger.error(f"清理指标失败: {e}")
    finally:
        session.close()
