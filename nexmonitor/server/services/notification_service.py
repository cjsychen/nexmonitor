"""
告警通知服务 - 邮件(SMTP)发送与结果记录

设计要点：
- 异步发送：通过线程池投递，避免 SMTP 超时阻塞告警扫描/调度线程
- 失败重试：最多 3 次，指数退避
- 结果落库：notification_logs 记录每个收件人的发送结果
- 任何异常都不会向上抛出，保证告警主流程不受影响
"""
import smtplib
import time
import datetime
from email.message import EmailMessage
from email.utils import formataddr
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from loguru import logger

from config.settings import get_config
from nexmonitor.server.models import get_session_factory, NotificationLog

# 严重等级排序（用于最小等级过滤）
SEVERITY_ORDER = {"info": 0, "warning": 1, "critical": 2}
SEVERITY_CN = {"critical": "严重", "warning": "警告", "info": "提示"}

# 有界线程池：通知发送与告警评估解耦
_executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="notify")


def _parse_recipients(raw) -> list:
    """解析收件人配置（支持逗号/分号分隔）"""
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        items = raw
    else:
        items = str(raw).replace(";", ",").split(",")
    return [str(x).strip() for x in items if str(x).strip()]


def _severity_allowed(severity: str) -> bool:
    """判断告警等级是否达到通知下限"""
    cfg = get_config()
    min_sev = getattr(cfg, "NOTIFY_MIN_SEVERITY", "info")
    return SEVERITY_ORDER.get(severity, 0) >= SEVERITY_ORDER.get(min_sev, 0)


def _payload_from_event(event, asset=None) -> dict:
    """从告警事件构建可跨线程传递的通知数据（避免依赖 ORM 会话）"""
    severity = getattr(event, "severity", "warning") or "warning"
    status = getattr(event, "status", "triggered")
    title = getattr(event, "title", "") or "告警通知"
    metric_name = getattr(event, "metric_name", "") or "-"
    metric_value = getattr(event, "metric_value", None)
    threshold_value = getattr(event, "threshold_value", None)
    triggered_at = getattr(event, "triggered_at", None)
    resolved_at = getattr(event, "resolved_at", None)

    asset_name = getattr(asset, "name", None) if asset else None
    asset_ip = getattr(asset, "ip_address", None) if asset else None

    if status == "resolved":
        subject = f"[NexMonitor][已恢复] {title}"
    else:
        subject = f"[NexMonitor][{SEVERITY_CN.get(severity, severity)}] {title}"

    lines = [
        f"告警事件: {title}",
        f"严重等级: {SEVERITY_CN.get(severity, severity)} ({severity})",
        f"当前状态: {status}",
        f"设备: {asset_name or '未知'} ({asset_ip or '-'})",
        f"指标条件: {metric_name}，阈值: {threshold_value if threshold_value is not None else '-'}",
        f"当前值: {metric_value if metric_value is not None else '-'}",
        f"触发时间: {triggered_at.strftime('%Y-%m-%d %H:%M:%S') if triggered_at else '-'}",
    ]
    if status == "resolved":
        lines.append(f"恢复时间: {resolved_at.strftime('%Y-%m-%d %H:%M:%S') if resolved_at else '-'}")
    description = getattr(event, "description", None)
    if description:
        lines.append("")
        lines.append("详情:")
        lines.append(str(description))

    return {
        "event_id": getattr(event, "id", None),
        "severity": severity,
        "status": status,
        "subject": subject,
        "body": "\n".join(lines),
    }


def _build_message(subject: str, body: str, recipients: list) -> EmailMessage:
    """构建邮件对象"""
    cfg = get_config()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("NexMonitor", cfg.SMTP_FROM))
    msg["To"] = ", ".join(recipients)
    msg.set_content(body, charset="utf-8")
    return msg


def _send_once(msg: EmailMessage, recipients: list) -> None:
    """单次 SMTP 发送"""
    cfg = get_config()
    timeout = getattr(cfg, "SMTP_TIMEOUT", 10)
    if getattr(cfg, "SMTP_SSL", False):
        server = smtplib.SMTP_SSL(cfg.SMTP_HOST, cfg.SMTP_PORT, timeout=timeout)
    else:
        server = smtplib.SMTP(cfg.SMTP_HOST, cfg.SMTP_PORT, timeout=timeout)
    try:
        server.ehlo()
        if not getattr(cfg, "SMTP_SSL", False) and getattr(cfg, "SMTP_STARTTLS", True):
            server.starttls()
            server.ehlo()
        if cfg.SMTP_USER:
            server.login(cfg.SMTP_USER, cfg.SMTP_PASS)
        server.send_message(msg, from_addr=cfg.SMTP_FROM, to_addrs=recipients)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def _send_with_retry(subject: str, body: str, recipients: list) -> tuple:
    """带重试的发送，返回 (是否成功, 错误信息, 重试次数)"""
    msg = _build_message(subject, body, recipients)
    last_err = None
    attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            _send_once(msg, recipients)
            return True, None, attempt - 1
        except Exception as e:
            last_err = str(e)
            logger.warning(f"[通知] 邮件发送失败(第{attempt}次): {e}")
            if attempt < attempts:
                time.sleep(attempt)  # 1s, 2s 退避
    return False, last_err, attempts - 1


def _save_log(event_id: Optional[int], recipients: list, subject: str,
              status: str, error: Optional[str], retry_count: int) -> None:
    """记录通知发送结果（独立会话，失败仅记日志）"""
    try:
        session = get_session_factory()()
        try:
            for rcpt in recipients:
                session.add(NotificationLog(
                    alert_event_id=event_id,
                    channel="email",
                    recipient=rcpt,
                    subject=subject[:500] if subject else "",
                    status=status,
                    error=error,
                    retry_count=retry_count,
                ))
            session.commit()
        finally:
            session.close()
    except Exception as e:
        logger.warning(f"[通知] 记录发送结果失败: {e}")


def _dispatch(payload: dict, recipients: list) -> None:
    """线程池内执行：发送并记录结果"""
    try:
        ok, err, retries = _send_with_retry(
            payload["subject"], payload["body"], recipients
        )
        _save_log(
            payload.get("event_id"), recipients, payload["subject"],
            "sent" if ok else "failed", err, retries,
        )
        if ok:
            logger.info(f"[通知] 邮件已发送: {payload['subject']} -> {', '.join(recipients)}")
        else:
            logger.error(f"[通知] 邮件发送最终失败: {payload['subject']} ({err})")
    except Exception as e:
        # 兜底：线程内异常不丢失记录
        logger.error(f"[通知] 发送线程异常: {e}")
        _save_log(
            payload.get("event_id"), recipients, payload.get("subject", ""),
            "failed", str(e), 0,
        )


def notify_alert(event, asset=None) -> bool:
    """发送告警通知（异步）。返回是否已投递到发送队列。"""
    try:
        cfg = get_config()
        if not getattr(cfg, "NOTIFY_ENABLED", True):
            return False
        if not cfg.SMTP_HOST:
            logger.warning("[通知] SMTP_HOST 未配置，跳过邮件通知")
            return False
        recipients = _parse_recipients(getattr(cfg, "NOTIFY_RECIPIENTS", ""))
        if not recipients:
            logger.warning("[通知] 未配置收件人 NEXMONITOR_NOTIFY_RECIPIENTS，跳过邮件通知")
            return False
        if not _severity_allowed(getattr(event, "severity", "warning")):
            return False

        payload = _payload_from_event(event, asset)
        _executor.submit(_dispatch, payload, recipients)
        return True
    except Exception as e:
        logger.warning(f"[通知] 投递通知失败: {e}")
        return False


def send_test_email(to_addr: Optional[str] = None) -> tuple:
    """发送测试邮件（同步），返回 (是否成功, 错误信息)"""
    cfg = get_config()
    if not cfg.SMTP_HOST:
        return False, "SMTP_HOST 未配置"
    recipients = [to_addr] if to_addr else _parse_recipients(getattr(cfg, "NOTIFY_RECIPIENTS", ""))
    if not recipients:
        return False, "未配置收件人（可传入 email 或设置 NEXMONITOR_NOTIFY_RECIPIENTS）"

    subject = f"[NexMonitor] 测试通知 {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    body = (
        "这是一条来自 NexMonitor 的测试通知。\n\n"
        "收到本邮件说明 SMTP 配置可用，告警触发/升级/恢复时将向该收件人发送通知。"
    )
    ok, err, retries = _send_with_retry(subject, body, recipients)
    _save_log(None, recipients, subject, "sent" if ok else "failed", err, retries)
    return ok, err