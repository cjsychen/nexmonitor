"""
Agent 端系统托盘入口
双击运行或: python -m nexmonitor.tray.agent_tray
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


class AgentTrayApp(BaseTrayApp):
    """Agent 端托盘程序"""

    CONFIG_FILE = "tray_agent.json"
    APP_NAME = "NexMonitor Agent"
    WINDOW_NAME = "NexMonitor Agent"

    def __init__(self):
        super().__init__(mode="agent")
        self._agent = None

    def _default_config(self) -> dict:
        return {
            "server_url": "http://127.0.0.1:5000",
            "agent_key": "",
        }

    def start_service(self, server_url: str, agent_key: str):
        """启动 Agent 采集代理"""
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
            os.path.join(log_dir, "agent.log"),
            rotation="10 MB",
            retention="7 days",
            level=config.LOG_LEVEL,
            encoding="utf-8",
        )

        self._log(f"[INFO] NexMonitor Agent v{self.APP_VERSION} 启动中...")
        self._log(f"[INFO] Server地址: {server_url}")
        self._log(f"[INFO] Agent Key: {agent_key[:12]}..." if len(agent_key) > 12 else f"[INFO] Agent Key: {agent_key}")

        from nexmonitor.agent.agent_core import NexMonitorAgent

        self._agent = NexMonitorAgent(
            server_url=server_url,
            agent_key=agent_key,
        )

        try:
            self._agent.start()
        except Exception as e:
            self._log(f"[ERROR] Agent 运行异常: {e}")
            logger.exception("Agent 异常")

    def stop_service(self):
        """停止 Agent"""
        if self._agent:
            try:
                self._agent.stop()
                self._log("[INFO] Agent 采集已停止")
            except Exception as e:
                self._log(f"[WARN] 停止 Agent 时出错: {e}")


def main():
    """托盘入口"""
    from config.settings import get_config
    cfg = get_config()
    os.makedirs(cfg.LOG_DIR, exist_ok=True)
    logger.add(
        os.path.join(cfg.LOG_DIR, "agent_tray.log"),
        rotation="5 MB",
        retention="7 days",
        level="INFO",
        encoding="utf-8",
    )

    app = AgentTrayApp()
    app.run()


if __name__ == "__main__":
    main()
