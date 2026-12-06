"""
NexMonitor 总部服务启动入口
"""
import os
import sys
import click
from loguru import logger

# 确保项目路径在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import get_config

config = get_config()


def setup_logging():
    """配置日志"""
    log_dir = config.LOG_DIR
    os.makedirs(log_dir, exist_ok=True)

    logger.remove()
    logger.add(
        sys.stdout,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        level=config.LOG_LEVEL,
    )
    logger.add(
        os.path.join(log_dir, "server.log"),
        rotation="10 MB",
        retention=config.LOG_RETENTION,
        level="WARNING",  # 文件日志只记录 WARNING 及以上（异常/告警/启停），减少日志量
        encoding="utf-8",
    )


def init_database():
    """初始化数据库"""
    from nexmonitor.server.models import init_db, Base
    engine = init_db()
    logger.info("数据库表结构初始化完成")
    return engine


def create_default_admin():
    """创建默认管理员账户，并要求首次登录强制改密"""
    from nexmonitor.server.models import get_session_factory, User
    import bcrypt

    def _is_default_password(pwd_hash: str) -> bool:
        """判断密码哈希是否仍为默认的 admin123"""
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
            logger.info("默认管理员账户已创建: admin/admin123（首次登录需修改密码）")
        else:
            # 存量默认密码账户同样要求首次登录改密
            if _is_default_password(admin.password_hash) and not admin.must_change_password:
                admin.must_change_password = True
                session.commit()
                logger.info("管理员仍使用默认密码，已标记为首次登录需改密")
            logger.info("管理员账户已存在")
    finally:
        session.close()


@click.group()
def cli():
    """NexMonitor - 集团IT基础设施集中监控平台"""
    pass


@cli.command()
@click.option("--host", default="0.0.0.0", help="监听地址")
@click.option("--port", default=5000, help="监听端口")
@click.option("--debug", is_flag=True, help="调试模式")
def run(host, port, debug):
    """启动总部服务"""
    setup_logging()
    logger.warning(f"NexMonitor Server v1.0.0 启动中...")

    # 初始化数据库
    init_database()
    create_default_admin()

    # 创建 Flask 应用
    from nexmonitor.server.app import create_app, socketio

    app = create_app()

    # ── 启动后台调度器 (告警扫描/心跳检查/资产状态更新等) ──
    from nexmonitor.server.scheduler import start_scheduler
    start_scheduler()

    if debug:
        # 开发模式 - Werkzeug
        # Windows 下 Flask debug reloader 有端口冲突问题，通过环境变量判断跳过重复初始化
        socketio.run(
            app,
            host=host,
            port=port,
            debug=True,
            use_reloader=False,  # Windows 下禁用自动重载，避免端口冲突
            allow_unsafe_werkzeug=True,
        )
    else:
        # 生产模式 - eventlet
        socketio.run(app, host=host, port=port)


@cli.command()
@click.option("--host", default="0.0.0.0", help="监听地址")
@click.option("--port", default=5000, help="监听端口")
def run_gevent(host, port):
    """使用 gevent 生产模式启动"""
    setup_logging()
    logger.warning(f"NexMonitor Server (gevent) 启动中...")

    init_database()
    create_default_admin()

    from nexmonitor.server.app import create_app, socketio
    app = create_app()

    # ── 启动后台调度器 ──
    from nexmonitor.server.scheduler import start_scheduler
    start_scheduler()

    from gevent import pywsgi
    from geventwebsocket.handler import WebSocketHandler

    server = pywsgi.WSGIServer((host, port), app, handler_class=WebSocketHandler)
    logger.warning(f"Server running at http://{host}:{port}")
    server.serve_forever()


@cli.command()
def initdb():
    """仅初始化数据库"""
    setup_logging()
    init_database()
    create_default_admin()
    logger.info("数据库初始化完成")


@cli.command()
def celery_worker():
    """启动 Celery Worker (需要 Redis)"""
    setup_logging()
    logger.info("Celery Worker 启动中...")
    logger.info("提示: Celery 需要 Redis，若 Redis 未安装建议直接用 run 命令(内置APScheduler)")

    from nexmonitor.server.tasks.celery_app import celery_app

    argv = [
        "worker",
        "--loglevel=info",
        "--concurrency=4",
        "--pool=eventlet",
    ]
    celery_app.start(argv)


@cli.command()
def celery_beat():
    """启动 Celery Beat (定时任务调度，需要 Redis)"""
    setup_logging()
    logger.info("Celery Beat 启动中...")
    logger.info("提示: Celery 需要 Redis，若 Redis 未安装建议直接用 run 命令(内置APScheduler)")

    from nexmonitor.server.tasks.celery_app import celery_app

    argv = [
        "beat",
        "--loglevel=info",
    ]
    celery_app.start(argv)


if __name__ == "__main__":
    cli()
