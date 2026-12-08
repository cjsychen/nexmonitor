"""
NexMonitor 总部服务端 - Flask 应用工厂
"""
import os
from flask import Flask, request
from flask_cors import CORS
from flask_socketio import SocketIO
from config.settings import get_config

# 全局 SocketIO 实例
socketio = SocketIO(cors_allowed_origins="*", async_mode="threading", logger=False, engineio_logger=False)


def create_app(config_name: str = None) -> Flask:
    """Flask 应用工厂"""
    config_name = config_name or os.getenv("NEXMONITOR_ENV", "development")
    config = get_config()

    app = Flask(__name__)
    app.config.from_object(config)
    config.init_app(app)

    # CORS
    raw_origins = getattr(config, "CORS_ORIGINS", "*")
    if isinstance(raw_origins, str):
        origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    else:
        origins = list(raw_origins)
    if not origins:
        origins = ["*"]
    CORS(app, resources={r"/api/*": {"origins": origins}})

    # SocketIO 初始化（使用同一来源白名单）
    socketio.init_app(app, async_mode="threading", cors_allowed_origins=origins)

    # ── 前端静态文件 ──
    static_dir = os.path.join(os.path.dirname(__file__), "static")
    if os.path.isdir(static_dir):
        @app.route("/", defaults={"path": ""})
        @app.route("/<path:path>")
        def serve_static(path):
            """服务前端静态文件（支持 React Router 前端路由）"""
            if path and os.path.exists(os.path.join(static_dir, path)):
                return app.send_static_file(path)
            return app.send_static_file("index.html")

    # ── 注册蓝图 ──
    from nexmonitor.server.api.assets import assets_bp
    from nexmonitor.server.api.alerts import alerts_bp
    from nexmonitor.server.api.agents import agents_bp
    from nexmonitor.server.api.datacenter import datacenter_bp
    from nexmonitor.server.api.topology import topology_bp
    from nexmonitor.server.api.dashboard import dashboard_bp
    from nexmonitor.server.api.auth import auth_bp
    from nexmonitor.server.api.users import users_bp
    from nexmonitor.server.api.system import system_bp

    app.register_blueprint(assets_bp, url_prefix="/api/v1/assets")
    app.register_blueprint(alerts_bp, url_prefix="/api/v1/alerts")
    app.register_blueprint(datacenter_bp, url_prefix="/api/v1/datacenter")
    app.register_blueprint(agents_bp, url_prefix="/api/v1/agents")
    app.register_blueprint(topology_bp, url_prefix="/api/v1/topology")
    app.register_blueprint(dashboard_bp, url_prefix="/api/v1/dashboard")
    app.register_blueprint(auth_bp, url_prefix="/api/v1/auth")
    app.register_blueprint(users_bp, url_prefix="/api/v1/users")
    app.register_blueprint(system_bp, url_prefix="/api/v1/system")

    # ── 注册 WebSocket 事件 ──
    import nexmonitor.server.websocket.events  # noqa: 触发事件注册

    # ── 注册错误处理 ──
    register_error_handlers(app)

    # ── 安全响应头与操作审计 ──
    register_security(app)

    return app


def register_security(app: Flask):
    """添加安全响应头，并统一记录已认证用户的写操作审计"""

    @app.after_request
    def _security_and_audit(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )

        # 仅记录已认证用户的非 GET 管理操作（登录由 auth 模块单独记录）
        try:
            if (
                request.method in ("POST", "PUT", "PATCH", "DELETE")
                and request.path.startswith("/api/v1/")
                and not request.path.startswith("/api/v1/auth/login")
            ):
                user = getattr(request, "current_user", None)
                if user:
                    from nexmonitor.server.services.audit_service import record

                    forwarded = request.headers.get("X-Forwarded-For", "")
                    ip = forwarded.split(",")[0].strip() if forwarded else (request.remote_addr or "-")
                    record(
                        user_id=user.get("user_id"),
                        username=user.get("username"),
                        action=f"{request.method} {request.path}",
                        method=request.method,
                        path=request.path,
                        status_code=response.status_code,
                        ip=ip,
                    )
        except Exception:
            # 审计失败绝不影响业务响应
            pass

        return response


def register_error_handlers(app: Flask):
    """全局错误处理"""
    from flask import jsonify

    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({"error": "Bad Request", "message": str(e)}), 400

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "Not Found", "message": str(e)}), 404

    @app.errorhandler(500)
    def internal_error(e):
        return jsonify({"error": "Internal Server Error", "message": str(e)}), 500
