"""
Windows 服务安装脚本
将 NexMonitor Agent 安装为 Windows 服务，实现开机自启
用法:
    python scripts/create_windows_service.py install
    python scripts/create_windows_service.py start
    python scripts/create_windows_service.py stop
    python scripts/create_windows_service.py remove
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class AgentService:
    """NexMonitor Agent Windows 服务"""

    def __init__(self, args):
        self.args = args
        import servicemanager
        import win32event
        import win32service
        import win32serviceutil

        self.svc_name = "NexMonitorAgent"
        self.svc_display_name = "NexMonitor Agent Service"
        self.svc_description = "NexMonitor 集团IT基础设施监控 - 工厂端采集代理"

    @staticmethod
    def install():
        """安装 Windows 服务"""
        try:
            import win32serviceutil
            import servicemanager

            exe_path = sys.executable
            script_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "run_agent.py"
            )

            win32serviceutil.InstallService(
                None,
                "NexMonitorAgent",
                "NexMonitor Agent Service",
                startType="auto",
                description="NexMonitor 集团IT基础设施监控 - 工厂端采集代理",
            )

            print(f"服务安装成功!")
            print(f"  服务名: NexMonitorAgent")
            print(f"  启动命令: net start NexMonitorAgent")
        except Exception as e:
            print(f"服务安装失败: {e}")

    @staticmethod
    def remove():
        """卸载 Windows 服务"""
        try:
            import win32serviceutil
            win32serviceutil.RemoveService("NexMonitorAgent")
            print("服务卸载成功!")
        except Exception as e:
            print(f"服务卸载失败: {e}")

    @staticmethod
    def start():
        """启动服务"""
        import subprocess
        subprocess.run(["net", "start", "NexMonitorAgent"])

    @staticmethod
    def stop():
        """停止服务"""
        import subprocess
        subprocess.run(["net", "stop", "NexMonitorAgent"])


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python create_windows_service.py [install|remove|start|stop]")
        sys.exit(1)

    action = sys.argv[1]

    if action == "install":
        # 首先安装 pywin32
        print("安装 pywin32...")
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "pywin32"], check=False)

        AgentService.install()
    elif action == "remove":
        AgentService.remove()
    elif action == "start":
        AgentService.start()
    elif action == "stop":
        AgentService.stop()
    else:
        print(f"未知操作: {action}")
        print("支持的操作: install, remove, start, stop")
