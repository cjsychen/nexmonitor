"""
Windows 系统托盘基类
- 托盘图标 + 右键菜单
- 后台服务线程管理
- 配置持久化
"""
import os
import sys
import json
import threading
from pathlib import Path
from loguru import logger

try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except ImportError:
    HAS_TRAY = False
    pystray = None

try:
    import tkinter as tk
    HAS_TK = True
except ImportError:
    HAS_TK = False
    tk = None

from config.settings import BASE_DIR

CONFIG_DIR = Path(BASE_DIR) / "config"


class BaseTrayApp:
    """托盘程序基类"""

    APP_NAME = "NexMonitor"
    APP_VERSION = "1.0.0"
    WINDOW_NAME = "NexMonitor"
    CONFIG_FILE = "tray_config.json"

    def __init__(self, mode: str = "server"):
        """
        Args:
            mode: "server" 或 "agent"
        """
        self.mode = mode
        self.running = False
        self.service_thread: threading.Thread | None = None
        self.tray_icon: "pystray.Icon" | None = None
        self.window = None

        # 配置
        self.config_path = CONFIG_DIR / self.CONFIG_FILE
        self.config = self._load_config()

        # 日志重定向
        self.log_queue: list = []  # GUI 日志缓冲

    # ── 配置持久化 ──

    def _load_config(self) -> dict:
        """加载托盘配置"""
        defaults = self._default_config()
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                defaults.update(saved)
                logger.debug(f"已加载托盘配置: {self.config_path}")
            except json.JSONDecodeError as e:
                logger.warning(f"托盘配置文件损坏，使用默认配置: {e}")
                # 损坏文件不覆盖（保留现场），但提示用户
            except Exception as e:
                logger.warning(f"加载托盘配置失败: {e}")
        else:
            # 配置文件不存在：创建目录并写入默认配置
            logger.info(f"托盘配置文件不存在，将创建默认配置: {self.config_path}")
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            try:
                with open(self.config_path, "w", encoding="utf-8") as f:
                    json.dump(defaults, f, indent=2, ensure_ascii=False)
            except Exception as e:
                logger.warning(f"创建默认配置文件失败: {e}")
        return defaults

    def _save_config(self):
        """保存托盘配置"""
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
            logger.debug(f"托盘配置已保存: {self.config_path}")
        except Exception as e:
            logger.error(f"保存托盘配置失败: {e}")

    def _default_config(self) -> dict:
        """子类覆盖：默认配置"""
        return {}

    # ── 应用图标 ──

    def get_window_icon_path(self) -> str | None:
        """获取主窗口图标路径（server.ico / agent.ico）"""
        filename = "server.ico" if self.mode == "server" else "agent.ico"
        candidates = []
        # PyInstaller 打包环境：图标随 datas 解压到 _MEIPASS/icons
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "icons" / filename)
        # 源码运行环境
        candidates.append(Path(BASE_DIR) / "build" / "icons" / filename)
        candidates.append(Path(__file__).resolve().parent.parent.parent / "build" / "icons" / filename)

        for path in candidates:
            if path.exists():
                return str(path)
        return None

    # ── 托盘图标生成 ──

    @staticmethod
    def _create_icon_image(color: str = "#00C853", style: str = "server", size: int = 64) -> "Image":
        """生成托盘图标
        - server: 圆角方形服务器图标（外壳 + 横条指示灯）
        - agent:  六边形节点图标（中心圆 + 信号波纹）
        """
        import math
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        m = 4  # margin
        accent = "#F0F0F0"

        if style == "server":
            # 圆角方形外壳（类服务器/屏幕造型）
            draw.rounded_rectangle(
                [m, m, size - m, size - m],
                radius=9,
                fill=color,
                outline=accent,
                width=2,
            )
            # 3 条横线模拟服务器前面板/散热格栅
            bl, br = m + 9, size - m - 9
            for i in range(3):
                by = size // 2 - 5 + i * 7
                draw.rounded_rectangle([bl, by, br, by + 2], radius=1, fill=accent)
        else:
            # 六边形（网络节点/探针）
            cx, cy = size / 2, size / 2
            r = size / 2 - m - 1
            pts = []
            for i in range(6):
                a = math.pi / 6 + i * math.pi / 3
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
            draw.polygon(pts, fill=color, outline=accent, width=2)
            # 中心圆
            dr = 6
            draw.ellipse([cx - dr, cy - dr, cx + dr, cy + dr], fill=accent)

        return img

    # ── 服务控制 ──

    def start_service(self, **kwargs):
        """子类覆盖：启动后台服务"""
        raise NotImplementedError

    def stop_service(self):
        """子类覆盖：停止后台服务"""
        raise NotImplementedError

    def _run_service(self, **kwargs):
        """在线程中运行服务"""
        try:
            self.start_service(**kwargs)
        except Exception as e:
            self._log(f"[ERROR] 服务异常: {e}")
            logger.exception("服务崩溃")
        finally:
            self.running = False
            self._log("[INFO] 服务已停止")
            if self.window:
                try:
                    self.window.notify_service_stopped()
                except Exception:
                    pass
                try:
                    self.window.update_status(False)
                except Exception:
                    pass
            if self.tray_icon:
                try:
                    self.tray_icon.icon = self._create_icon_image("#9E9E9E", style=self.mode)
                except Exception:
                    pass

    def launch_service(self, **kwargs):
        """启动服务（从 GUI 按钮调用）"""
        if self.running:
            self._log("[WARN] 服务已在运行中")
            return

        # 保存配置
        for key in ("host", "port", "server_url", "agent_key"):
            if key in kwargs:
                self.config[key] = kwargs[key]
        self._save_config()

        self.running = True
        self.service_thread = threading.Thread(
            target=self._run_service,
            kwargs=kwargs,
            daemon=True,
            name=f"{self.mode}-service",
        )
        self.service_thread.start()
        self._log(f"[INFO] {self.APP_NAME} {self.mode} 服务启动中...")

        # 更新托盘图标为绿色
        if self.tray_icon:
            try:
                self.tray_icon.icon = self._create_icon_image("#00C853", style=self.mode)
            except Exception:
                pass

        if self.window:
            self.window.update_status(True)

    def shutdown_service(self):
        """停止服务"""
        if not self.running:
            self._log("[WARN] 服务未在运行")
            return

        self._log("[INFO] 正在停止服务...")
        self.running = False
        try:
            self.stop_service()
        except Exception as e:
            self._log(f"[ERROR] 停止服务时出错: {e}")

        # 更新图标
        if self.tray_icon:
            try:
                self.tray_icon.icon = self._create_icon_image("#9E9E9E", style=self.mode)
            except Exception:
                pass

        if self.window:
            self.window.update_status(False)

    # ── 托盘菜单 ──

    def _create_menu(self):
        """创建托盘右键菜单"""
        if not pystray:
            return None

        menu = pystray.Menu(
            pystray.MenuItem(
                "显示主窗口",
                self._on_show_window,
                default=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda text: f"● 服务运行中" if self.running else "○ 服务已停止",
                self._noop,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", self._on_exit),
        )
        return menu

    def _noop(self, icon, item):
        """空操作"""
        pass

    def _on_show_window(self, icon, item=None):
        """显示主窗口"""
        if self.window:
            self.window.show()

    def _on_exit(self, icon, item=None):
        """退出程序"""
        self._log("[INFO] 正在退出...")
        if self.running:
            self.shutdown_service()
        if self.tray_icon:
            self.tray_icon.stop()
        if self.window:
            self.window.destroy()
        os._exit(0)

    # ── 日志 ──

    def _log(self, msg: str):
        """记录日志（loguru → _gui_sink 自动转发 GUI，无需重复投递）"""
        logger.info(msg)
        self.log_queue.append(msg)
        if len(self.log_queue) > 500:
            self.log_queue = self.log_queue[-300:]

    # ── 主入口 ──

    def run(self):
        """启动托盘程序"""
        if not HAS_TRAY:
            print("[ERROR] 需要安装 pystray: pip install pystray Pillow")
            sys.exit(1)
        if not HAS_TK:
            print("[ERROR] tkinter 不可用，请安装完整版 Python")
            sys.exit(1)

        # 1. 创建设置窗口（在主线程，tkinter 要求）
        from nexmonitor.tray.config_window import ConfigWindow
        self.window = ConfigWindow(self)
        self.window.show()

        # 2. 创建托盘图标
        self.tray_icon = pystray.Icon(
            self.APP_NAME,
            icon=self._create_icon_image("#9E9E9E", style=self.mode),
            title=f"{self.APP_NAME} - {'服务端' if self.mode == 'server' else 'Agent'}",
            menu=self._create_menu(),
        )

        # 3. 在后台线程运行托盘
        tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        tray_thread.start()

        # 4. 主线程运行 tkinter 消息循环
        self.window.run()
