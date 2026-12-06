"""
SNMP 采集器 - 用于网络设备监控
支持 Cisco / 通用 HOST-RESOURCES-MIB
"""
from typing import Optional
from loguru import logger

# ── Cisco 私有 MIB OID ──
CISCO_OIDS = {
    "cpu_5sec":  "1.3.6.1.4.1.9.9.109.1.1.1.1.7.1",   # cpmCPUTotal5secRev
    "cpu_1min":  "1.3.6.1.4.1.9.9.109.1.1.1.1.6.1",   # cpmCPUTotal1minRev
    "cpu_5min":  "1.3.6.1.4.1.9.9.109.1.1.1.1.8.1",   # cpmCPUTotal5minRev
    "mem_total": "1.3.6.1.4.1.9.9.48.1.1.1.5.1",       # ciscoMemoryPoolUsed
    "mem_used":  "1.3.6.1.4.1.9.9.48.1.1.1.5.2",       # ciscoMemoryPoolFree
    "mem_free":  "1.3.6.1.4.1.9.9.48.1.1.1.6.1",       # ciscoMemoryPoolLargestFree
}

# ── 通用 HOST-RESOURCES-MIB OID（非 Cisco 设备回退） ──
GENERIC_OIDS = {
    "hr_cpu_load":    "1.3.6.1.2.1.25.3.3.1.2.1",       # hrProcessorLoad
    "hr_storage_type": "1.3.6.1.2.1.25.2.3.1.2.1",       # hrStorageType (RAM=1.3.6.1.2.1.25.2.1.2)
    "hr_storage_size": "1.3.6.1.2.1.25.2.3.1.5.1",       # hrStorageSize (物理内存总大小)
    "hr_storage_used": "1.3.6.1.2.1.25.2.3.1.6.1",       # hrStorageUsed  (物理内存已用)
}

# 系统 OID
SYS_OIDS = {
    "sys_name":        "1.3.6.1.2.1.1.5.0",
    "sys_uptime":      "1.3.6.1.2.1.1.3.0",
    "sys_description": "1.3.6.1.2.1.1.1.0",
}


class SNMPCollector:
    """SNMP 网络设备指标采集"""

    def __init__(self, timeout: int = 5, retries: int = 2):
        self.timeout = timeout
        self.retries = retries

    # ── 公共接口 ──

    def collect(self, host: str, community: str = "public", version: int = 2) -> dict:
        """SNMP 采集主入口"""
        result = {
            "snmp_reachable": False,
            "snmp_sys_name": None,
            "snmp_uptime": None,
            "snmp_cpu_percent": None,
            "snmp_mem_percent": None,
        }

        try:
            from pysnmp.hlapi import (
                SnmpEngine, CommunityData, UdpTransportTarget,
                ContextData, ObjectType, ObjectIdentity, getCmd
            )
            transport = UdpTransportTarget(
                (host, 161), timeout=self.timeout, retries=self.retries
            )
            community_data = CommunityData(community, mpModel=version - 1)

            # 1) 批量 GET 系统信息
            sys_oids = list(SYS_OIDS.values())
            sys_keys = list(SYS_OIDS.keys())
            result.update(
                self._batch_get(SnmpEngine(), community_data, transport, sys_oids, sys_keys, host)
            )
            if not result["snmp_reachable"]:
                return result

            # 2) 先尝试 Cisco 私有 MIB 采集 CPU / 内存
            cisco_oids = list(CISCO_OIDS.values())
            cisco_keys = list(CISCO_OIDS.keys())
            cisco_raw = self._batch_get(
                SnmpEngine(), community_data, transport, cisco_oids, cisco_keys, host
            )

            if cisco_raw.get("cpu_1min") is not None and cisco_raw.get("mem_used") is not None:
                # Cisco 设备：cpu_1min 直接是百分比(0-100)
                result["snmp_cpu_percent"] = self._safe_float(cisco_raw["cpu_1min"])
                result["snmp_mem_percent"] = self._calc_mem_percent(
                    cisco_raw.get("mem_total"), cisco_raw.get("mem_used"), cisco_raw.get("mem_free")
                )
                logger.debug(f"Cisco SNMP [{host}] CPU={result['snmp_cpu_percent']}% MEM={result['snmp_mem_percent']}%")
            else:
                # 3) 回退到通用 HOST-RESOURCES-MIB
                logger.debug(f"Cisco OID 不可用 [{host}]，尝试 HOST-RESOURCES-MIB")
                generic_oids = list(GENERIC_OIDS.values())
                generic_keys = list(GENERIC_OIDS.keys())
                generic_raw = self._batch_get(
                    SnmpEngine(), community_data, transport, generic_oids, generic_keys, host
                )
                if generic_raw.get("hr_cpu_load") is not None:
                    result["snmp_cpu_percent"] = self._safe_float(generic_raw["hr_cpu_load"])
                if generic_raw.get("hr_storage_used") is not None:
                    result["snmp_mem_percent"] = self._calc_mem_percent(
                        generic_raw.get("hr_storage_size"),
                        generic_raw.get("hr_storage_used"),
                    )
                logger.debug(
                    f"Generic SNMP [{host}] CPU={result['snmp_cpu_percent']}% "
                    f"MEM={result['snmp_mem_percent']}%"
                )

            return result

        except ImportError:
            logger.warning("pysnmp 未安装，回退到系统 snmpget 命令")
            return self._collect_via_cli(host, community)
        except Exception as e:
            logger.error(f"SNMP 采集异常 [{host}]: {e}")
            return result

    # ── 内部方法 ──

    def _batch_get(self, snmp_engine, community_data, transport, oids: list, keys: list, host: str) -> dict:
        """批量 SNMP GET，返回 {key: value} 字典"""
        from pysnmp.hlapi import getCmd, ContextData, ObjectType, ObjectIdentity
        result = {}
        try:
            g = getCmd(
                snmp_engine, community_data, transport, ContextData(),
                *[ObjectType(ObjectIdentity(oid)) for oid in oids],
            )
            error_indication, error_status, error_index, var_binds = next(g)

            if error_indication:
                logger.warning(f"SNMP 错误 [{host}]: {error_indication}")
                return result
            if error_status:
                logger.warning(f"SNMP 状态错误 [{host}]: {error_status.prettyPrint()}")
                return result

            for i, vb in enumerate(var_binds):
                if i < len(keys):
                    result[keys[i]] = str(vb[1]) if vb[1] is not None else None

            # 把第一个成功的 key 当作 reachable 标志位（调用方自行判断）
        except Exception as e:
            logger.warning(f"SNMP 批量 GET 异常 [{host}]: {e}")
        return result

    @staticmethod
    def _safe_float(value) -> Optional[float]:
        """安全转为 float，失败返回 None"""
        if value is None:
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _calc_mem_percent(mem_total, mem_used, mem_free=None) -> Optional[float]:
        """计算内存使用率（百分比）"""
        total = SNMPCollector._safe_float(mem_total)
        used = SNMPCollector._safe_float(mem_used)
        if total and used and total > 0:
            return round(used / total * 100, 2)
        if used and mem_free is not None:
            free = SNMPCollector._safe_float(mem_free)
            if free is not None and (used + free) > 0:
                return round(used / (used + free) * 100, 2)
        return None

    # ── CLI 备用 ──

    def _collect_via_cli(self, host: str, community: str) -> dict:
        """通过 snmpget 命令行采集（备用，仅系统名）"""
        import subprocess
        import sys as _sys
        result = {
            "snmp_reachable": False,
            "snmp_sys_name": None,
            "snmp_uptime": None,
            "snmp_cpu_percent": None,
            "snmp_mem_percent": None,
        }
        try:
            creationflags = subprocess.CREATE_NO_WINDOW if _sys.platform == "win32" else 0
            proc = subprocess.run(
                ["snmpget", "-v2c", "-c", community, host, SYS_OIDS["sys_name"]],
                capture_output=True, text=True, timeout=self.timeout,
                creationflags=creationflags,
            )
            if proc.returncode == 0 and proc.stdout:
                result["snmp_sys_name"] = proc.stdout.strip().split(": ")[-1].strip('"')
                result["snmp_reachable"] = True
        except Exception:
            pass
        return result
