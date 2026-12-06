"""
操作审计服务
统一记录管理类操作，写入失败不影响主流程。
"""
from loguru import logger

from nexmonitor.server.models import AdminAuditLog, get_session_factory


def record(user_id=None, username=None, action="", method="", path="",
           status_code=None, ip=None, detail=None):
    """写入一条审计记录（独立会话，异常吞掉）"""
    try:
        session = get_session_factory()()
        try:
            session.add(AdminAuditLog(
                user_id=user_id,
                username=username,
                action=(action or "")[:64],
                method=(method or "")[:8],
                path=(path or "")[:256],
                status_code=status_code,
                ip=(ip or "")[:45],
                detail=detail,
            ))
            session.commit()
        finally:
            session.close()
    except Exception as e:
        logger.warning(f"[审计] 写入失败: {e}")