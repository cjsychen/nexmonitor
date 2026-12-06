"""
WMI / Psutil 服务器指标采集器 (Windows)
"""
import platform
from typing import Optional
from loguru import logger


class WMICollector:
    """
    Windows 服务器指标采集
    优先使用 psutil (跨平台)，WMI 作为备用
    """

    def __init__(self, timeout: int = 10):
        self.timeout = timeout

    def collect(self, host: str, username: str = None, password: str = None) -> dict:
        """
        采集 Windows 服务器指标
        - 提供了远程凭证 + 非本机地址 → 远程 WMI 采集
        - 无凭证或本机地址 → psutil 优先，WMI 备用
        """
        result = {
            "cpu_percent": None,
            "mem_total_mb": None,
            "mem_used_mb": None,
            "mem_percent": None,
            "disk_total_gb": None,
            "disk_used_gb": None,
            "disk_percent": None,
            "net_in_mbps": None,
            "net_out_mbps": None,
        }

        is_remote = host not in ("localhost", "127.0.0.1", "::1")

        # 远程采集：有凭证且目标非本机 → 远程 WMI
        if is_remote:
            if username and password:
                return self._collect_via_wmi(host, username, password)
            else:
                logger.warning(f"远程 WMI 采集缺少凭证 [{host}]，跳过")
                return result

        try:
            # 本机采集：psutil 优先
            import psutil

            net_io = psutil.net_io_counters()
            net_in_bytes1 = net_io.bytes_recv
            net_out_bytes1 = net_io.bytes_sent

            # CPU
            result["cpu_percent"] = round(psutil.cpu_percent(interval=1), 2)

            # 内存
            mem = psutil.virtual_memory()
            result["mem_total_mb"] = round(mem.total / (1024 * 1024), 2)
            result["mem_used_mb"] = round(mem.used / (1024 * 1024), 2)
            result["mem_percent"] = round(mem.percent, 2)

            # 磁盘 - 根分区
            disk = psutil.disk_usage("/")
            result["disk_total_gb"] = round(disk.total / (1024 ** 3), 2)
            result["disk_used_gb"] = round(disk.used / (1024 ** 3), 2)
            result["disk_percent"] = round(disk.percent, 2)

            # 网络流量（粗略估算 Mbps）
            import time
            time.sleep(1)
            net_io2 = psutil.net_io_counters()
            delta_recv = net_io2.bytes_recv - net_in_bytes1
            delta_sent = net_io2.bytes_sent - net_out_bytes1
            result["net_in_mbps"] = round(delta_recv * 8 / (1024 * 1024), 2)
            result["net_out_mbps"] = round(delta_sent * 8 / (1024 * 1024), 2)

            return result

        except ImportError:
            # psutil 不可用时尝试 WMI
            return self._collect_via_wmi(host, username, password)

        except Exception as e:
            logger.error(f"服务器指标采集失败 [{host}]: {e}")
            return result

    def _collect_via_wmi(self, host: str, username: str = None, password: str = None) -> dict:
        """通过 WMI 远程采集 Windows 服务器指标"""
        result = {
            "cpu_percent": None,
            "mem_percent": None,
            "disk_percent": None,
        }

        try:
            import wmi

            if username and password and host not in ("localhost", "127.0.0.1"):
                conn = wmi.WMI(host, user=username, password=password)
            else:
                conn = wmi.WMI()

            # CPU 使用率
            for cpu in conn.Win32_Processor():
                result["cpu_percent"] = float(cpu.LoadPercentage)

            # 内存使用率
            for os_info in conn.Win32_OperatingSystem():
                total_mem = float(os_info.TotalVisibleMemorySize)  # KB
                free_mem = float(os_info.FreePhysicalMemory)  # KB
                if total_mem > 0:
                    result["mem_percent"] = round((total_mem - free_mem) / total_mem * 100, 2)
                    result["mem_total_mb"] = round(total_mem / 1024, 2)
                    result["mem_used_mb"] = round((total_mem - free_mem) / 1024, 2)

            # 磁盘使用率 (取C盘)
            for disk in conn.Win32_LogicalDisk(DriveType=3):
                if disk.DeviceID == "C:":
                    total = float(disk.Size) if disk.Size else 0
                    free = float(disk.FreeSpace) if disk.FreeSpace else 0
                    if total > 0:
                        result["disk_percent"] = round((total - free) / total * 100, 2)
                        result["disk_total_gb"] = round(total / (1024 ** 3), 2)
                        result["disk_used_gb"] = round((total - free) / (1024 ** 3), 2)
                    break

            return result

        except ImportError:
            logger.warning("pywin32/wmi 模块未安装，无法使用 WMI 采集")
            return result
        except Exception as e:
            logger.error(f"WMI 采集失败 [{host}]: {e}")
            return result

    def get_windows_services(self, service_names: list = None) -> dict:
        """检查 Windows 服务运行状态"""
        import psutil
        result = {}
        try:
            if service_names is None:
                # 默认检查关键服务
                service_names = [
                    "W3SVC",       # IIS
                    "MSSQLSERVER",  # SQL Server
                    "WinRM",        # WinRM
                    "Spooler",      # Print Spooler
                    "DNS",          # DNS Server
                ]
            for svc in psutil.win_service_iter() if hasattr(psutil, "win_service_iter") else []:
                try:
                    info = svc.as_dict()
                    if info["name"] in service_names or service_names == ["*"]:
                        key = f"svc_{info['name']}"
                        result[key] = info["status"]
                except Exception:
                    pass
            return result
        except Exception:
            return result

    def check_processes(self, process_names: list = None) -> dict:
        """检查指定进程是否在运行，返回每个进程的状态"""
        import psutil
        result = {}
        if not process_names:
            return result
        try:
            running_processes = set()
            for p in psutil.process_iter(["name"]):
                try:
                    running_processes.add(p.info["name"].lower())
                except Exception:
                    pass
            for name in process_names:
                result[name] = "running" if name.lower() in running_processes else "stopped"
            return result
        except Exception as e:
            logger.warning(f"进程检查失败: {e}")
            return result


class LocalServerCollector(WMICollector):
    """
    本机服务器指标快速采集
    Agent 运行在本机时使用此采集器
    """
    def collect_local(self) -> dict:
        """采集本机指标"""
        return self.collect("localhost")

    def get_process_list(self, top_n: int = 10) -> list:
        """获取 TOP N 进程"""
        import psutil
        procs = []
        try:
            for p in sorted(psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]),
                            key=lambda p: p.info["cpu_percent"] or 0, reverse=True)[:top_n]:
                try:
                    procs.append(p.info)
                except Exception:
                    pass
        except Exception:
            pass
        return procs
