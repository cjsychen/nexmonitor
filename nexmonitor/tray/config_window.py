"""
tkinter 配置窗口
- 服务端：IP、端口、状态、启动/停止
- Agent端：Server URL、Agent Key、状态、启动/停止
"""
import tkinter as tk
from tkinter import ttk
from tkinter import scrolledtext
import threading
import queue
import socket


def _local_ipv4_addresses() -> list:
    """获取本机 IPv4 地址列表，用于下拉选择"""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    # 通过 UDP 探测默认出口地址（不会真正发送数据）
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            ips.add(sock.getsockname()[0])
        finally:
            sock.close()
    except Exception:
        pass
    ips.discard("0.0.0.0")
    try:
        return sorted(ips, key=lambda ip: tuple(int(p) for p in ip.split(".")))
    except Exception:
        return sorted(ips)


class ConfigWindow:
    """托盘配置主窗口"""

    TITLE = "NexMonitor"

    def __init__(self, app: "BaseTrayApp"):
        self.app = app
        self.mode = app.mode
        self.root: tk.Tk | None = None
        self.status_label: ttk.Label | None = None
        self.log_text: scrolledtext.ScrolledText | None = None
        self.hidden = False  # 关闭窗口 = 隐藏到托盘
        self._stopping = False  # Agent 正在停止中
        self._pending_service_stopped = False  # 后台服务线程已退出，等待主线程复位按钮
        self._log_queue: queue.Queue = queue.Queue()  # 线程安全日志队列

        self._create()

    def _create(self):
        """创建窗口"""
        self.root = tk.Tk()
        title = f"{self.app.WINDOW_NAME} v{self.app.APP_VERSION}"
        self.root.title(title)

        # 主窗口图标（服务端/Agent 使用各自图标）
        icon_path = self.app.get_window_icon_path()
        if icon_path:
            try:
                self.root.iconbitmap(default=icon_path)
            except Exception:
                pass

        self.root.geometry("500x420")
        self.root.resizable(True, True)
        self.root.minsize(420, 350)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)  # 点 X → 隐藏

        # 居中
        self.root.update_idletasks()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.root.geometry(f"+{x}+{y}")

        # 样式
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TButton", focuscolor="none")  # 去掉按钮虚线聚焦框
        style.configure("Status.TLabel", foreground="#9E9E9E", font=("Microsoft YaHei", 10, "bold"))
        style.configure("StatusGreen.TLabel", foreground="#00C853", font=("Microsoft YaHei", 10, "bold"))
        style.configure("StatusStopping.TLabel", foreground="#FA8C16", font=("Microsoft YaHei", 10, "bold"))
        style.configure("StatusStarting.TLabel", foreground="#1890FF", font=("Microsoft YaHei", 10, "bold"))
        style.configure("Tip.TLabel", foreground="#999999", font=("Microsoft YaHei", 8), anchor="w")

        # ── 主框架 ──
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # ── 配置区 ──
        config_frame = ttk.LabelFrame(main_frame, text="连接设置", padding="10")
        config_frame.pack(fill=tk.X, pady=(0, 5))

        if self.mode == "server":
            self._create_server_config(config_frame)
        else:
            self._create_agent_config(config_frame)

        # ── 状态 + 按钮 ──
        status_frame = ttk.Frame(main_frame)
        status_frame.pack(fill=tk.X, pady=5)

        self.status_label = ttk.Label(
            status_frame,
            text="● 未启动",
            style="Status.TLabel",
        )
        self.status_label.pack(side=tk.LEFT, padx=(0, 10))

        self.start_btn = ttk.Button(
            status_frame,
            text="▶ 启动",
            command=self._on_start,
            width=10,
        )
        self.start_btn.pack(side=tk.RIGHT, padx=2)

        self.stop_btn = ttk.Button(
            status_frame,
            text="■ 停止",
            command=self._on_stop,
            state="disabled",
            width=10,
        )
        self.stop_btn.pack(side=tk.RIGHT, padx=2)

        # ── 日志区 ──
        log_frame = ttk.LabelFrame(main_frame, text="运行日志", padding="5")
        log_frame.pack(fill=tk.BOTH, expand=True, pady=(5, 0))

        self.log_text = scrolledtext.ScrolledText(
            log_frame,
            height=8,
            font=("Consolas", 9),
            state="disabled",
            bg="#1E1E1E",
            fg="#D4D4D4",
            insertbackground="white",
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)

        # 加载历史日志
        for msg in self.app.log_queue[-20:]:
            self._append_log(msg)

        # ── 底部提示 ──
        tip = ttk.Label(
            main_frame,
            text="提示：关闭窗口会隐藏到系统托盘，右键托盘图标可退出",
            style="Tip.TLabel",
        )
        tip.pack(pady=(3, 0))

        # 启动主线程日志消费循环
        self._process_log_queue()

    def _process_log_queue(self):
        """主线程循环消费日志队列（线程安全）"""
        while not self._log_queue.empty():
            msg = self._log_queue.get_nowait()
            self._append_log_raw(msg)

        # 后台服务线程已退出：复位为“已停止”，保证启动/停止按钮状态正确
        if self._pending_service_stopped and not self._stopping:
            self._pending_service_stopped = False
            self.update_status(False)
            self.start_btn.config(state="normal")
            self.stop_btn.config(state="disabled")

        if self.root:
            self.root.after(100, self._process_log_queue)

    def _append_log_raw(self, msg: str):
        """在主线程中直接写日志（非线程安全，仅供 _process_log_queue 调用）"""
        if not self.log_text:
            return
        try:
            self.log_text.config(state="normal")
            self.log_text.insert(tk.END, msg + "\n")
            self.log_text.see(tk.END)
            self.log_text.config(state="disabled")
        except Exception:
            pass

    def _create_server_config(self, parent):
        """服务端配置项"""
        row1 = ttk.Frame(parent)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="监听地址:", width=10).pack(side=tk.LEFT)
        current_host = self.app.config.get("host", "0.0.0.0")
        host_options = ["0.0.0.0", "127.0.0.1"] + _local_ipv4_addresses()
        if current_host not in host_options:
            host_options.insert(0, current_host)
        self.host_var = tk.StringVar(value=current_host)
        # 下拉列出本机地址，同时允许手动输入
        self.host_entry = ttk.Combobox(
            row1, textvariable=self.host_var, values=host_options, width=18, state="normal"
        )
        self.host_entry.pack(side=tk.LEFT, padx=(0, 15))

        ttk.Label(row1, text="监听端口:", width=10).pack(side=tk.LEFT)
        self.port_var = tk.StringVar(value=str(self.app.config.get("port", 5000)))
        self.port_entry = ttk.Entry(row1, textvariable=self.port_var, width=8)
        self.port_entry.pack(side=tk.LEFT)

        # 绑定变化事件
        self.host_var.trace_add("write", lambda *a: self._update_cmd_preview())
        self.port_var.trace_add("write", lambda *a: self._update_cmd_preview())

    def _create_agent_config(self, parent):
        """Agent 配置项"""
        row1 = ttk.Frame(parent)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="Server地址:", width=10).pack(side=tk.LEFT)
        # 服务端通常不在本机，保持手工输入，避免误选成本机 IP
        self.server_url_var = tk.StringVar(
            value=self.app.config.get("server_url", "http://127.0.0.1:5000")
        )
        self.server_entry = ttk.Entry(row1, textvariable=self.server_url_var, width=45)
        self.server_entry.pack(side=tk.LEFT)

        row2 = ttk.Frame(parent)
        row2.pack(fill=tk.X, pady=2)
        ttk.Label(row2, text="Agent Key:", width=10).pack(side=tk.LEFT)
        self.agent_key_var = tk.StringVar(value=self.app.config.get("agent_key", ""))
        self.agent_key_entry = ttk.Entry(row2, width=45)
        # 初始显示脱敏后的值
        self._masked_show()
        self.agent_key_entry.bind("<FocusIn>", self._on_key_focus_in)
        self.agent_key_entry.bind("<FocusOut>", self._on_key_focus_out)
        self.agent_key_entry.pack(side=tk.LEFT)



    def _mask_key(self, key: str) -> str:
        """脱敏：保留后4位，前面显示*"""
        if not key:
            return ""
        if len(key) <= 4:
            return "*" * len(key)
        return "*" * (len(key) - 4) + key[-4:]

    def _masked_show(self):
        """将 agent_key 脱敏后显示在 Entry 中"""
        if self.agent_key_entry:
            masked = self._mask_key(self.agent_key_var.get())
            self.agent_key_entry.delete(0, tk.END)
            self.agent_key_entry.insert(0, masked)

    def _on_key_focus_in(self, event):
        """获得焦点时显示真实 Key"""
        self.agent_key_entry.delete(0, tk.END)
        self.agent_key_entry.insert(0, self.agent_key_var.get())

    def _on_key_focus_out(self, event):
        """失去焦点时保存并脱敏"""
        real_key = self.agent_key_entry.get()
        self.agent_key_var.set(real_key)
        self._masked_show()

    def _current_agent_key(self) -> str:
        """获取输入框中的真实 Agent Key（兼容未触发 FocusOut 的情况）"""
        if not self.agent_key_entry:
            return (self.agent_key_var.get() or "").strip()
        text = (self.agent_key_entry.get() or "").strip()
        masked = self._mask_key(self.agent_key_var.get())
        if text and text != masked:
            return text
        return (self.agent_key_var.get() or "").strip()

    def _update_cmd_preview(self):
        """更新启动参数预览（已移除）"""
        pass

    def _on_start(self):
        """点击启动按钮"""
        if self.mode == "server":
            host = self.host_var.get()
            try:
                port = int(self.port_var.get())
            except ValueError:
                self._append_log("[ERROR] 端口号无效!")
                return
            self.start_btn.config(state="disabled")
            self.stop_btn.config(state="normal")
            self.app.launch_service(host=host, port=port)
        else:
            server_url = (self.server_url_var.get() or "").strip()
            agent_key = self._current_agent_key()
            if not server_url.startswith(("http://", "https://")):
                self._append_log("[ERROR] Server 地址必须以 http:// 或 https:// 开头")
                return
            if not agent_key:
                self._append_log("[ERROR] 请填写服务端已注册的 Agent Key")
                return
            self.agent_key_var.set(agent_key)
            self.start_btn.config(state="disabled")
            self.stop_btn.config(state="disabled")
            if self.status_label:
                self.status_label.configure(text="● 启动中", style="StatusStarting.TLabel")
            self._append_log("[INFO] 正在校验 Agent Key...")

            def worker():
                try:
                    from nexmonitor.agent.reporter import Reporter
                    result = Reporter(server_url, agent_key).pull_config()
                    status = result.get("_http_status")
                except Exception as e:
                    result = {"error": str(e)}
                    status = 0

                def done():
                    if status == 200:
                        # 服务端确认 Key 有效，正式启动
                        self.start_btn.config(state="disabled")
                        self.stop_btn.config(state="normal")
                        self.app.launch_service(server_url=server_url, agent_key=agent_key)
                        return

                    if status in (401, 403):
                        self._append_log("[ERROR] Agent Key 无效或未在服务端注册，已拒绝启动")
                    else:
                        self._append_log(f"[ERROR] 无法连接服务端校验 Agent Key: {result.get('error')}")
                    self.start_btn.config(state="normal")
                    self.stop_btn.config(state="disabled")
                    self.update_status(False)

                if self.root:
                    try:
                        self.root.after(0, done)
                    except Exception:
                        pass

            threading.Thread(target=worker, daemon=True, name="agent-key-check").start()

    def _on_stop(self):
        """点击停止按钮（服务端/Agent 通用）"""
        if self._stopping:
            return
        self._stopping = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="disabled")
        if self.status_label:
            self.status_label.configure(text="● 停止中", style="StatusStopping.TLabel")

        def worker():
            try:
                # 停止后台服务（服务端关闭 Werkzeug / Agent 退出采集）
                self.app.stop_service()
            except Exception as e:
                self._append_log(f"[ERROR] 停止服务失败: {e}")
            finally:
                if self.root:
                    try:
                        self.root.after(0, self._finish_stop)
                    except Exception:
                        pass

        threading.Thread(target=worker, daemon=True, name=f"{self.mode}-stop").start()

    def _finish_stop(self):
        """停止完成后更新界面（必须在 Tk 主线程执行）"""
        self._stopping = False
        self._pending_service_stopped = False
        self.app.running = False
        if self.app.tray_icon:
            try:
                self.app.tray_icon.icon = self.app._create_icon_image("#9E9E9E", style=self.app.mode)
            except Exception:
                pass
        self.update_status(False)
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")

    def _on_close(self):
        """关闭窗口 → 隐藏到托盘"""
        self.hidden = True
        if self.root:
            self.root.withdraw()

    # ── 公开接口（供 BaseTrayApp 调用） ──

    def show(self):
        """显示窗口"""
        if self.root:
            self.root.deiconify()
            self.root.lift()
            self.hidden = False

    def destroy(self):
        """销毁窗口"""
        if self.root:
            self.root.destroy()
            self.root = None

    def run(self):
        """运行 tkinter 主循环"""
        if self.root:
            self.root.mainloop()

    def update_status(self, running: bool):
        """更新状态标签"""
        # 停止流程未完成前，忽略后台线程提前推送的“已停止”
        if not running and self._stopping:
            return
        if running:
            self.status_label.configure(text="● 运行中", style="StatusGreen.TLabel")
        else:
            self.status_label.configure(text="● 已停止", style="Status.TLabel")

    def append_log(self, msg: str):
        """线程安全地追加日志（任何线程均可调用）"""
        self._log_queue.put(msg)

    def notify_service_stopped(self):
        """后台服务线程退出时调用（可跨线程），由主线程轮询复位按钮"""
        self._pending_service_stopped = True

    def _append_log(self, msg: str):
        """兼容旧接口，实际行为与 append_log 相同"""
        self.append_log(msg)
