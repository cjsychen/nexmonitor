"""
系统运维接口 - 健康检查
"""
import datetime
import os
import shutil

from flask import Blueprint, jsonify, request
from sqlalchemy import text

from config.version import APP_VERSION
from nexmonitor.server.models import AdminAuditLog, BEIJING_TZ, get_session_factory
from nexmonitor.server.api.auth import login_required, role_required
from nexmonitor.server.scheduler import get_scheduler

system_bp = Blueprint("system", __name__)


@system_bp.route("/health", methods=["GET"])
def health():
    """健康检查：数据库、调度器、前端静态资源、磁盘空间"""
    checks = {}
    ok = True

    # 数据库连通性
    try:
        session = get_session_factory()()
        try:
            session.execute(text("SELECT 1"))
            checks["database"] = {"status": "ok"}
        finally:
            session.close()
    except Exception as e:
        checks["database"] = {"status": "error", "error": str(e)}
        ok = False

    # 调度器状态
    try:
        running = bool(get_scheduler().running)
        checks["scheduler"] = {"status": "ok" if running else "stopped", "running": running}
        if not running:
            ok = False
    except Exception as e:
        checks["scheduler"] = {"status": "error", "error": str(e)}
        ok = False

    # 前端静态资源
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    has_index = os.path.isfile(os.path.join(static_dir, "index.html"))
    checks["static"] = {"status": "ok" if has_index else "missing", "path": static_dir}
    if not has_index:
        ok = False

    # 磁盘剩余空间
    try:
        root = os.path.abspath(os.sep)
        usage = shutil.disk_usage(root)
        free_gb = round(usage.free / (1024 ** 3), 2)
        checks["disk"] = {"status": "ok" if free_gb >= 1 else "low", "free_gb": free_gb}
        if free_gb < 1:
            ok = False
    except Exception as e:
        checks["disk"] = {"status": "error", "error": str(e)}

    return jsonify({
        "status": "ok" if ok else "degraded",
        "version": APP_VERSION,
        "time": datetime.datetime.now().isoformat(),
        "checks": checks,
    }), (200 if ok else 503)


@system_bp.route("/audit", methods=["GET"])
@login_required
@role_required("admin")
def audit_logs():
    """管理员操作审计查询（分页）"""
    try:
        page = max(int(request.args.get("page", 1)), 1)
        page_size = min(max(int(request.args.get("page_size", 20)), 1), 200)
    except (TypeError, ValueError):
        return jsonify({"error": "分页参数无效"}), 400

    username = (request.args.get("username") or "").strip()
    action = (request.args.get("action") or "").strip()

    session = get_session_factory()()
    try:
        query = session.query(AdminAuditLog)
        if username:
            query = query.filter(AdminAuditLog.username == username)
        if action:
            query = query.filter(AdminAuditLog.action.like(f"%{action}%"))

        total = query.count()
        rows = (
            query.order_by(AdminAuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        def _fmt(dt):
            if not dt:
                return None
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BEIJING_TZ)
            return dt.astimezone(BEIJING_TZ).isoformat()

        items = [
            {
                "id": r.id,
                "user_id": r.user_id,
                "username": r.username,
                "action": r.action,
                "method": r.method,
                "path": r.path,
                "status_code": r.status_code,
                "ip": r.ip,
                "detail": r.detail,
                "created_at": _fmt(r.created_at),
            }
            for r in rows
        ]
        return jsonify({
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": items,
        })
    finally:
        session.close()