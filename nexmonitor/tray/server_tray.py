"""
服务端系统托盘入口
双击运行或: python -m nexmonitor.tray.server_tray
"""
import os
import sys
import time

# 确保项目路径在 sys.path 中
_proj_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _proj_root not in sys.path:
    sys.path.insert(0, _proj_root)

from loguru import logger
from nexmonitor.tray.tray_base import BaseTrayApp


class ServerTrayApp(BaseTrayApp):
    """服务端托盘程序"""

    CONFIG_FILE = "tray_server.json"
    WINDOW_NAME = "NexMonitor 服务端"

    def __init__(self):
        super().__init__(mode="server")
        self._server = None  # socketio 或 WSGIServer 引用

    def _default_config(self) -> dict:
        return {
            "host": "0.0.0.0",
            "port": 5000,
        }

    def start_service(self, host: str = "0.0.0.0", port: int = 5000):
        """启动总部服务"""
        # 配置日志
        from config.settings import get_config
        config = get_config()

        log_dir = config.LOG_DIR
        os.makedirs(log_dir, exist_ok=True)

        # 配置日志：GUI sink + 文件 sink
        logger.remove()

        def _gui_sink(message):
            if self.window:
                try:
                    self.window.append_log(message.record["message"])
                except Exception:
                    pass

        logger.add(
            _gui_sink,
            format="{message}",
            level=config.LOG_LEVEL,
        )
        logger.add(
            os.path.join(log_dir, "server.log"),
            rotation="10 MB",
            retention=config.LOG_RETENTION,
            level=config.LOG_LEVEL,
            encoding="utf-8",
        )

        self._log(f"[INFO] NexMonitor Server v{self.APP_VERSION} 启动中...")
        self._log(f"[INFO] 监听地址: {host}:{port}")

        # 初始化数据库
        from nexmonitor.server.models import init_db
        init_db()
        self._log("[INFO] 数据库初始化完成")

        # 创建默认管理员（默认密码强制首次登录改密）
        from nexmonitor.server.models import get_session_factory, User
        import bcrypt

        def _is_default_password(pwd_hash: str) -> bool:
            try:
                return bcrypt.checkpw("admin123".encode(), pwd_hash.encode())
            except Exception:
                return False

        session = get_session_factory()()
        try:
            admin = session.query(User).filter(User.username == "admin").first()
            if not admin:
                admin = User(
                    username="admin",
                    password_hash=bcrypt.hashpw("admin123".encode(), bcrypt.gensalt()).decode(),
                    display_name="系统管理员",
                    role="admin",
                    email="admin@nexmonitor.local",
                    must_change_password=True,
                )
                session.add(admin)
                session.commit()
                self._log("[INFO] 默认管理员账户已创建: admin/admin123（首次登录需修改密码）")
            elif _is_default_password(admin.password_hash) and not admin.must_change_password:
                admin.must_change_password = True
                session.commit()
                self._log("[INFO] 管理员仍使用默认密码，已标记为首次登录需改密")
        finally:
            session.close()

        # 创建 Flask 应用
        from nexmonitor.server.app import create_app, socketio
        app = create_app()

        # 启动调度器
        from nexmonitor.server.scheduler import start_scheduler
        start_scheduler()
        self._log("[INFO] 后台调度器已启动")

        self._log(f"[INFO] 服务已启动: http://{host}:{port}")
        self._log("[INFO] 前端页面已就绪")

        # 托盘模式运行在后台线程，不使用 socketio.run()（其 stop() 会触发
        # sys.exit），改用 Werkzeug 原生 server，通过 shutdown() 优雅停止
        from werkzeug.serving import make_server
        self._werkzeug_server = make_server(host, port, app, threaded=True)
        try:
            self._werkzeug_server.serve_forever()
        except Exception as e:
            self._log(f"[ERROR] 服务运行异常: {e}")
            logger.exception("Werkzeug 异常")

    def stop_service(self):
        """停止服务：关闭 Werkzeug server，不触发进程退出"""
        if hasattr(self, "_werkzeug_server") and self._werkzeug_server is not None:
            try:
                self._werkzeug_server.shutdown()
                self._log("[INFO] 服务端已停止")
            except Exception as e:
                self._log(f"[INFO] 服务停止异常: {e}")


def main():
    """托盘入口"""
    # 配置基础日志（在 BaseTrayApp 初始化之前）
    from config.settings import get_config
    cfg = get_config()
    os.makedirs(cfg.LOG_DIR, exist_ok=True)
    logger.add(
        os.path.join(cfg.LOG_DIR, "server_tray.log"),
        rotation="5 MB",
        retention="7 days",
        level="INFO",
        encoding="utf-8",
    )

    app = ServerTrayApp()
    app.run()


if __name__ == "__main__":
    main()
