"""
NexMonitor Agent 核心 - 运行在各工厂的轻量级采集代理
"""
import os
import sys
import time
import json
import threading
import datetime
import uuid
import requests
import platform
import socket
from typing import Optional
from loguru import logger

from config.settings import get_config
from nexmonitor.agent.collectors.ping_collector import PingCollector
from nexmonitor.agent.collectors.tcp_collector import TCPCollector
from nexmonitor.agent.collectors.snmp_collector import SNMPCollector
from nexmonitor.agent.collectors.wmi_collector import WMICollector
from nexmonitor.agent.collectors.http_collector import HTTPCollector
from nexmonitor.agent.reporter import Reporter
from nexmonitor.agent.buffer import MetricBuffer
from nexmonitor.common.utils import AESEncryption

config = get_config()


class NexMonitorAgent:
    """
    Agent 主控类
    - 从本地配置文件读取待监控目标
    - 按周期执行采集
    - 批量上报到总部 Server
    - 定时发送心跳
    """

    def __init__(self, server_url: str = None, agent_key: str = None, config_file: str = None):
        self.server_url = server_url or os.getenv("NEXMONITOR_SERVER", "http://127.0.0.1:5000")
        self.agent_key = agent_key or os.getenv("NEXMONITOR_AGENT_KEY", "")
        self.config_file = config_file or "agent_config.json"
        self.org_id = None  # 所属工厂ID，从配置或服务端获取

        # 采集器
        self.ping_collector = PingCollector()
        self.tcp_collector = TCPCollector()
        self.snmp_collector = SNMPCollector()
        self.wmi_collector = WMICollector()
        self.http_collector = HTTPCollector()

        # 本地缓冲 + 上报器
        buffer_path = os.path.join(
            os.path.dirname(os.path.abspath(self.config_file)) or ".",
            "agent_buffer.jsonl",
        )
        self.buffer = MetricBuffer(
            buffer_path,
            max_batches=int(getattr(config, "AGENT_BUFFER_MAX_BATCHES", 200)),
            max_age_hours=int(getattr(config, "AGENT_BUFFER_MAX_AGE_HOURS", 24)),
        )
        self.reporter = Reporter(self.server_url, self.agent_key, buffer=self.buffer)

        # 状态
        self.running = False
        self._stop_event = threading.Event()
        self._heartbeat_thread = None
        self.collect_interval = config.DEFAULT_CHECK_INTERVAL
        self.heartbeat_interval = config.AGENT_HEARTBEAT_INTERVAL
        self.hostname = socket.gethostname()
        self.local_ip = self._get_local_ip()
        self.version = "1.0.0"

        # 监控目标配置
        self.targets: list = []

    def _get_local_ip(self) -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    def load_config(self):
        """加载连接配置；Agent Key 必须通过服务端校验，targets 以服务端下发为准"""
        # 1. 加载主配置文件（仅用于连接参数；targets 以服务端下发为准）
        cfg = {}
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                self.collect_interval = cfg.get("collect_interval", config.DEFAULT_CHECK_INTERVAL)
                self.heartbeat_interval = cfg.get("heartbeat_interval", config.AGENT_HEARTBEAT_INTERVAL)
                if not self.agent_key:
                    self.agent_key = cfg.get("agent_key", "")
                self.org_id = cfg.get("org_id", None)
                logger.info(f"主配置文件加载完成: {self.config_file}")
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"主配置文件读取失败，使用默认参数: {e}")
        else:
            logger.warning(f"配置文件 {self.config_file} 不存在，生成最简模板")
            self._generate_default_config()

        # 2. Agent Key 必填，且必须能通过服务端校验
        if not self.agent_key or self.agent_key == "CHANGE_ME":
            raise RuntimeError("未配置有效的 Agent Key，请填写服务端已注册的 Agent Key")

        # 本地 targets 仅作为服务端暂时不可达时的缓存
        self.targets = cfg.get("targets", []) if cfg else []

        # 3. 从服务端拉取最新配置（由服务端校验 Agent Key）
        self._pull_server_config()

    def _pull_server_config(self):
        """从服务端拉取最新监控配置；Agent Key 无效时拒绝启动"""
        server_cfg = self.reporter.pull_config()
        status = server_cfg.get("_http_status")

        if status in (401, 403):
            raise RuntimeError("Agent Key 无效或未在服务端注册，已拒绝启动")

        if status != 200:
            # 服务端不可达：仅在本地已有缓存目标时允许离线运行
            if self.targets:
                logger.warning(
                    f"服务端不可达（{server_cfg.get('error')}），使用本地缓存 {len(self.targets)} 个目标"
                )
                return
            raise RuntimeError(
                f"无法从服务端获取配置（{server_cfg.get('error')}），且本地无缓存，已拒绝启动"
            )

        # 服务端校验通过后，以服务端下发的 targets 为准（允许为空）
        self.targets = server_cfg.get("targets", []) or []
        self.collect_interval = server_cfg.get("collect_interval", self.collect_interval)
        self.heartbeat_interval = server_cfg.get("heartbeat_interval", self.heartbeat_interval)
        if server_cfg.get("org_id"):
            self.org_id = server_cfg["org_id"]
        self._save_local_config(server_cfg)
        logger.info(f"从服务端拉取配置成功: {len(self.targets)} 个监控目标 (org_id={self.org_id})")

    def _save_local_config(self, cfg: dict):
        """将配置保存到本地 agent_config.json"""
        try:
            save_cfg = {
                "agent_key": self.agent_key,
                "org_id": self.org_id,
                "server_url": self.server_url,
                "collect_interval": self.collect_interval,
                "heartbeat_interval": self.heartbeat_interval,
                "targets": self.targets,
            }
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(save_cfg, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.warning(f"保存本地配置失败: {e}")

    def _generate_default_config(self):
        """生成最简配置文件模板（仅连接参数，targets 由服务端下发）"""
        template = {
            "agent_key": self.agent_key or "CHANGE_ME",
            "server_url": self.server_url,
            "collect_interval": 60,
            "heartbeat_interval": 30,
            "targets": [],  # targets 必须从服务端拉取，不写死任何采集目标
        }
        try:
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(template, f, indent=2, ensure_ascii=False)
            logger.info(f"已生成配置模板: {self.config_file}")
        except Exception as e:
            logger.error(f"无法创建配置文件 {self.config_file}: {e}")

    def start(self):
        """启动 Agent"""
        self.load_config()
        self.running = True
        self._stop_event.clear()

        logger.warning(f"========================================")
        logger.warning(f"NexMonitor Agent v{self.version}")
        logger.warning(f"Agent Key: {self.agent_key}")
        logger.warning(f"Server: {self.server_url}")
        logger.warning(f"Hostname: {self.hostname} ({self.local_ip})")
        logger.warning(f"Targets: {len(self.targets)}")
        logger.warning(f"========================================")

        # 启动心跳线程
        self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._heartbeat_thread.start()

        # 启动采集循环（主线程）
        self._collect_loop()

    def stop(self):
        """停止 Agent"""
        self.running = False
        self._stop_event.set()
        # 先等心跳线程退出，避免其随后又发送一次 online 心跳覆盖离线状态
        if self._heartbeat_thread and self._heartbeat_thread.is_alive():
            self._heartbeat_thread.join(timeout=1.5)
        try:
            # 正常停止时主动通知服务端立即置为离线
            self.reporter.send_heartbeat(
                self.hostname, self.local_ip, self.version,
                status="offline", timeout=3,
            )
        except Exception as e:
            logger.debug(f"发送离线心跳失败: {e}")
        logger.warning("Agent 已停止")

    def _heartbeat_loop(self):
        """心跳发送循环"""
        while self.running:
            try:
                self.reporter.send_heartbeat(self.hostname, self.local_ip, self.version)
            except Exception as e:
                logger.error(f"心跳发送失败: {e}")
            self._stop_event.wait(self.heartbeat_interval)

    def _collect_loop(self):
        """采集主循环"""
        while self.running:
            try:
                cycle_start = time.time()
                metrics = self._run_collection()
                if metrics:
                    result = self.reporter.send_metrics(metrics)
                    logger.debug(f"上报 {len(metrics)} 条指标: {result}")
                else:
                    logger.debug("本轮无需采集")

                elapsed = time.time() - cycle_start
                sleep_time = max(1, self.collect_interval - elapsed)
                self._stop_event.wait(sleep_time)
            except Exception as e:
                logger.error(f"采集循环异常: {e}")
                # 异常后短暂休眠，避免错误死循环刷屏
                time.sleep(5)

    def _run_collection(self) -> list:
        """执行一轮完整采集"""
        all_metrics = []
        now = datetime.datetime.now().isoformat()

        for target in self.targets:
            host = target.get("host", "")
            asset_id = target.get("asset_id")
            check_types = target.get("check_types", ["ping"])

            if not host or not asset_id:
                continue

            metric = {
                "asset_id": asset_id,
                "check_type": ",".join(check_types),
                "host": host,
                "collected_at": now,
                "client_snapshot_id": uuid.uuid4().hex,
            }

            for ct in check_types:
                try:
                    if ct == "ping":
                        result = self.ping_collector.collect(host)
                        metric.update(result)
                    elif ct == "tcp":
                        ports = target.get("tcp_ports", [])
                        port_details = {}
                        all_open = True
                        for port in ports:
                            result = self.tcp_collector.collect(host, port)
                            is_open = result.get("open", False)
                            port_details[str(port)] = {
                                "open": is_open,
                                "response_ms": result.get("response_ms"),
                            }
                            if not is_open:
                                all_open = False
                        metric["port_open"] = all_open
                        if metric.get("extra_data") is None:
                            metric["extra_data"] = {}
                        metric["extra_data"]["tcp_ports"] = port_details
                    elif ct == "snmp":
                        community = target.get("snmp_community", "public")
                        version = target.get("snmp_version", 2)
                        result = self.snmp_collector.collect(host, community, version)
                        metric.update(result)
                    elif ct == "wmi":
                        # 读取 WMI 凭证（远程采集时需要用户名密码）
                        wmi_username = target.get("wmi_username")
                        wmi_password_enc = target.get("wmi_password")
                        wmi_password = None
                        if wmi_username and wmi_password_enc:
                            try:
                                aes = AESEncryption(self.agent_key)
                                wmi_password = aes.decrypt(wmi_password_enc)
                            except Exception:
                                logger.warning(f"WMI密码解密失败 [{host}]，跳过WMI采集")
                                continue
                        result = self.wmi_collector.collect(
                            host, username=wmi_username, password=wmi_password
                        )
                        metric.update(result)
                    elif ct == "psutil":
                        # 本地 psutil 采集（CPU/内存/磁盘/网络），无需凭证
                        result = self.wmi_collector.collect("localhost")
                        metric.update(result)
                    elif ct == "service":
                        # Windows 服务运行状态采集（本地，通过 psutil）
                        service_names = target.get("service_names", [])
                        svc_result = self.wmi_collector.get_windows_services(service_names if service_names else None)
                        # service_status 汇总: 全部 running 则 running，否则 stopped
                        if svc_result:
                            all_running = all(v == "running" for v in svc_result.values())
                            metric["service_status"] = "running" if all_running else "stopped"
                            metric["extra_data"] = metric.get("extra_data", {})
                            metric["extra_data"]["services"] = svc_result
                        else:
                            metric["service_status"] = "unknown"
                    elif ct == "process":
                        # 进程运行状态采集（本地，通过 psutil）
                        process_names = target.get("process_names", [])
                        proc_result = self.wmi_collector.check_processes(process_names)
                        if proc_result:
                            all_running = all(v == "running" for v in proc_result.values())
                            metric["process_status"] = "running" if all_running else "stopped"
                            metric["extra_data"] = metric.get("extra_data", {})
                            metric["extra_data"]["processes"] = proc_result
                        else:
                            metric["process_status"] = "unknown"
                    elif ct == "http":
                        # HTTP 端点监控（支持多端点）
                        http_endpoints = target.get("http_endpoints", [])
                        if not http_endpoints:
                            # 向后兼容：单个 URL 字段
                            http_url = target.get("http_url", "")
                            if http_url:
                                http_endpoints = [{"url": http_url, "method": target.get("http_method", "GET"), "timeout": target.get("http_timeout", 10)}]
                        for idx, ep in enumerate(http_endpoints):
                            ep_url = ep.get("url", "")
                            result = self.http_collector.collect(ep_url, ep.get("method", "GET"), ep.get("timeout", 10))
                            if idx == 0:
                                # 第一个端点：写入主 metric（向后兼容告警规则）
                                metric.update(result)
                                metric["extra_data"] = metric.get("extra_data", {})
                                metric["extra_data"]["http_url"] = ep_url
                            else:
                                # 额外端点：各自生成独立 snapshot
                                http_metric = {
                                    "asset_id": asset_id,
                                    "check_type": "http",
                                    "host": host,
                                    "collected_at": now,
                                    "client_snapshot_id": uuid.uuid4().hex,
                                    "http_status_code": result.get("http_status_code"),
                                    "http_response_ms": result.get("http_response_ms"),
                                    "extra_data": {"http_url": ep_url, "http_method": ep.get("method", "GET")},
                                }
                                all_metrics.append(http_metric)
                except Exception as e:
                    logger.warning(f"采集失败 [{ct}] {host}: {e}")
                    # 显式记录失败，状态类指标标记 unknown，避免静默缺失
                    if not isinstance(metric.get("extra_data"), dict):
                        metric["extra_data"] = {}
                    metric["extra_data"].setdefault("collect_errors", {})[ct] = str(e)
                    if ct == "service":
                        metric["service_status"] = "unknown"
                    elif ct == "process":
                        metric["process_status"] = "unknown"

            all_metrics.append(metric)

        return all_metrics


def main():
    """Agent 入口"""
    import argparse
    parser = argparse.ArgumentParser(description="NexMonitor Agent")
    parser.add_argument("-c", "--config", default="agent_config.json", help="配置文件路径")
    parser.add_argument("-s", "--server", help="总部Server地址")
    parser.add_argument("-k", "--key", help="Agent Key")
    args = parser.parse_args()

    # 配置日志 - 文件只记录 WARNING 及以上（异常/启停），控制台保持原级别
    logger.add(
        os.path.join(config.LOG_DIR, "agent.log"),
        rotation="10 MB",
        retention="7 days",
        level="WARNING",
    )

    agent = NexMonitorAgent(
        server_url=args.server,
        agent_key=args.key,
        config_file=args.config,
    )
    try:
        agent.start()
    except KeyboardInterrupt:
        agent.stop()
        sys.exit(0)
    except RuntimeError as e:
        logger.error(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
