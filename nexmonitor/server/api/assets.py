"""
资产管理 API
"""
import datetime
from io import BytesIO
from flask import Blueprint, request, jsonify, send_file
from sqlalchemy.orm import Session, joinedload
from nexmonitor.server.models import get_session_factory, Asset, Organization, MonitorConfig, MetricSnapshot, Rack
from nexmonitor.server.api.auth import login_required, role_required
from nexmonitor.common.utils import encrypt, decrypt, AESEncryption
from loguru import logger



assets_bp = Blueprint("assets", __name__)


def _get_session() -> Session:
    return get_session_factory()()


def _build_targets_for_assets(assets, session, encryption_key=None) -> list:
    """根据资产列表构建 targets 配置
    encryption_key: 用于对WMI密码进行传输加密的密钥（如 agent_key），为None时密文不加密"""
    targets = []
    for asset in assets:
        if not asset.ip_address:
            continue
        check_types = ["ping"]
        target = {
            "asset_id": asset.id,
            "name": asset.name,
            "host": asset.ip_address,
            "check_types": check_types,
        }
        monitors = session.query(MonitorConfig).filter(
            MonitorConfig.asset_id == asset.id,
            MonitorConfig.enabled == True,
        ).all()
        monitor_types = set(m.check_type for m in monitors if m.check_type)

        # WMI（以 Asset.wmi_enabled 为准，不再依赖 MonitorConfig.enabled）
        if asset.wmi_enabled:
            check_types.append("wmi")
            if asset.wmi_username and asset.wmi_password:
                target["wmi_username"] = asset.wmi_username
                try:
                    plain_pwd = decrypt(asset.wmi_password)
                    if encryption_key:
                        transport_aes = AESEncryption(encryption_key)
                        target["wmi_password"] = transport_aes.encrypt(plain_pwd)
                    else:
                        target["wmi_password"] = plain_pwd
                except Exception as e:
                    logger.warning(f"WMI密码处理失败 [asset={asset.id}]: {e}")

        # psutil 本地采集（Agent本机系统指标：CPU/内存/磁盘）
        if asset.psutil_enabled:
            check_types.append("psutil")

        # HTTP 端点监控
        if asset.http_enabled:
            http_endpoints = []
            extra = asset.extra_config or {}
            if extra.get("http_endpoints"):
                http_endpoints = extra["http_endpoints"]
            elif asset.http_url:
                # 向后兼容：单 http_url 字段
                http_endpoints = [{"url": asset.http_url, "method": asset.http_method or "GET", "timeout": asset.http_timeout or 10}]
            if http_endpoints:
                check_types.append("http")
                target["http_endpoints"] = http_endpoints

        if asset.asset_type in ("server", "desktop", "laptop"):
            tcp_ports = []
            service_names = []
            process_names = []
            for m in monitors:
                if m.check_type == "tcp" and m.check_params:
                    ports = m.check_params.get("ports", [])
                    tcp_ports.extend(ports)
                if m.check_type == "service" and m.check_params:
                    names = m.check_params.get("service_names", [])
                    service_names.extend(names)
                if m.check_type == "process" and m.check_params:
                    names = m.check_params.get("process_names", [])
                    process_names.extend(names)
            if tcp_ports:
                check_types.append("tcp")
                target["tcp_ports"] = list(set(tcp_ports))
            # 服务运行状态：如果 MonitorConfig 中有 service 类型检查项，下发 service_names
            if "service" in monitor_types:
                extra = asset.extra_config or {}
                configured_names = extra.get("service_names") or service_names
                if configured_names:
                    target["service_names"] = configured_names
                check_types.append("service")
            # 进程运行状态：如果 MonitorConfig 中有 process 类型检查项，下发 process_names
            if "process" in monitor_types:
                extra = asset.extra_config or {}
                configured_names = extra.get("process_names") or process_names
                if configured_names:
                    target["process_names"] = configured_names
                check_types.append("process")

        if asset.asset_type in ("router", "switch", "firewall", "vpn_host"):
            if asset.snmp_enabled:
                check_types.append("snmp")
                target["snmp_community"] = asset.snmp_community or "public"
                target["snmp_version"] = asset.snmp_version or 2

        targets.append(target)
    return targets


@assets_bp.route("/", methods=["GET"])
@login_required
def list_assets():
    """获取资产列表"""

    def _collect_descendant_org_ids(session, org_id):
        """递归收集指定组织及其所有下级组织的 ID"""
        ids = {int(org_id)}
        children = session.query(Organization.id).filter(Organization.parent_id == int(org_id)).all()
        for (child_id,) in children:
            ids.update(_collect_descendant_org_ids(session, child_id))
        return ids

    session = _get_session()
    try:
        q = session.query(Asset).options(joinedload(Asset.organization), joinedload(Asset.rack))
        org_id = request.args.get("org_id")
        if org_id:
            org_ids = _collect_descendant_org_ids(session, org_id)
            q = q.filter(Asset.org_id.in_(org_ids))
        asset_type = request.args.get("asset_type")
        if asset_type:
            q = q.filter(Asset.asset_type == asset_type)
        status = request.args.get("status")
        if status:
            q = q.filter(Asset.status == status)
        keyword = request.args.get("keyword")
        if keyword:
            q = q.filter(
                Asset.name.ilike(f"%{keyword}%") | Asset.ip_address.ilike(f"%{keyword}%")
            )

        page = int(request.args.get("page", 1))
        page_size = int(request.args.get("page_size", 50))
        total = q.count()
        items = q.order_by(Asset.id.desc()).offset((page - 1) * page_size).limit(page_size).all()

        result = []
        for a in items:
            result.append({
                "id": a.id, "org_id": a.org_id, "name": a.name,
                "ip_address": a.ip_address, "mac_address": a.mac_address,
                "asset_type": a.asset_type, "category": a.category,
                "brand": a.brand, "model": a.model, "os_name": a.os_name,
                "location": a.location, "status": a.status,
                "rack_id": a.rack_id,
                "rack_name": a.rack.name if a.rack else None,
                "rack_u_start": a.rack_u_start,
                "rack_u_height": a.rack_u_height,
                "org_name": a.organization.name if a.organization else "",
                "snmp_enabled": a.snmp_enabled, "snmp_community": a.snmp_community,
                "snmp_version": a.snmp_version, "wmi_enabled": a.wmi_enabled,
                "psutil_enabled": a.psutil_enabled,
                "http_enabled": a.http_enabled, "http_url": a.http_url,
                "http_method": a.http_method, "http_timeout": a.http_timeout,
                "extra_config": a.extra_config or {},
                "tags": a.tags, "assigned_agent_id": a.assigned_agent_id,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            })
        return jsonify({"total": total, "page": page, "page_size": page_size, "items": result})
    finally:
        session.close()


@assets_bp.route("/export", methods=["GET"])
@login_required
def export_assets():
    """导出资产列表为 Excel"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from nexmonitor.server.models import AgentRegistry

    def _collect_descendant_org_ids(session, org_id):
        ids = {int(org_id)}
        children = session.query(Organization.id).filter(Organization.parent_id == int(org_id)).all()
        for (child_id,) in children:
            ids.update(_collect_descendant_org_ids(session, child_id))
        return ids

    session = _get_session()
    try:
        q = session.query(Asset).options(joinedload(Asset.organization))
        org_id = request.args.get("org_id")
        if org_id:
            org_ids = _collect_descendant_org_ids(session, org_id)
            q = q.filter(Asset.org_id.in_(org_ids))
        asset_type = request.args.get("asset_type")
        if asset_type:
            q = q.filter(Asset.asset_type == asset_type)
        status = request.args.get("status")
        if status:
            q = q.filter(Asset.status == status)
        keyword = request.args.get("keyword")
        if keyword:
            q = q.filter(
                Asset.name.ilike(f"%{keyword}%") | Asset.ip_address.ilike(f"%{keyword}%")
            )

        assets = q.order_by(Asset.id.desc()).all()

        # 预加载 Agent 名称映射
        agent_ids = set(a.assigned_agent_id for a in assets if a.assigned_agent_id)
        agent_map = {}
        if agent_ids:
            agents = session.query(AgentRegistry).filter(AgentRegistry.id.in_(agent_ids)).all()
            agent_map = {ag.id: ag.hostname or ag.agent_key for ag in agents}

        # 资产类型中文映射
        type_labels = {
            "server": "服务器", "desktop": "台式机", "laptop": "笔记本",
            "router": "路由器", "switch": "交换机",
            "firewall": "防火墙", "vpn_host": "VPN设备", "printer": "打印机", "other": "其他",
        }
        status_labels = {
            "online": "在线", "offline": "离线", "unknown": "未知", "maintenance": "维护中",
        }

        rows = []
        for a in assets:
            extra = a.extra_config or {}
            tcp_ports = extra.get("tcp_ports", [])
            http_eps = extra.get("http_endpoints", [])
            service_names = extra.get("service_names", [])
            process_names = extra.get("process_names", [])

            rows.append({
                "名称": a.name,
                "IP地址": a.ip_address,
                "MAC地址": a.mac_address or "",
                "资产类型": type_labels.get(a.asset_type, a.asset_type),
                "分类": a.category or "",
                "操作系统": a.os_name or "",
                "所属组织": a.organization.name if a.organization else "",
                "品牌": a.brand or "",
                "型号": a.model or "",
                "位置": a.location or "",
                "状态": status_labels.get(a.status, a.status),
                "标签": ", ".join(a.tags) if a.tags else "",
                "SNMP采集": "是" if a.snmp_enabled else "否",
                "WMI远程": "是" if a.wmi_enabled else "否",
                "psutil本地": "是" if a.psutil_enabled else "否",
                "HTTP监控": "是" if a.http_enabled else "否",
                "HTTP端点": ", ".join(ep.get("url", "") for ep in http_eps) if http_eps else (a.http_url or ""),
                "TCP端口": ", ".join(str(p) for p in tcp_ports) if tcp_ports else "",
                "服务监控": ", ".join(service_names) if service_names else "",
                "进程监控": ", ".join(process_names) if process_names else "",
                "分配Agent": agent_map.get(a.assigned_agent_id, "") if a.assigned_agent_id else "未分配",
                "创建时间": a.created_at.strftime("%Y-%m-%d %H:%M:%S") if a.created_at else "",
                "更新时间": a.updated_at.strftime("%Y-%m-%d %H:%M:%S") if a.updated_at else "",
            })

        # ── 用 openpyxl 写 Excel ──
        wb = Workbook()
        ws = wb.active
        ws.title = "资产列表"

        if rows:
            headers = list(rows[0].keys())
            header_font = Font(bold=True, size=11)
            header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
            header_align = Alignment(horizontal="center", vertical="center")

            for col_idx, h in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_idx, value=h)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_align

            for row_idx, row_data in enumerate(rows, 2):
                for col_idx, h in enumerate(headers, 1):
                    ws.cell(row=row_idx, column=col_idx, value=row_data.get(h, ""))

            # 自动调整列宽
            for col_idx, h in enumerate(headers, 1):
                col_letter = ws.cell(row=1, column=col_idx).column_letter
                max_width = 0
                for row_idx in range(1, len(rows) + 2):
                    val = ws.cell(row=row_idx, column=col_idx).value
                    if val is not None:
                        text = str(val)
                        char_width = sum(2 if ord(c) > 127 else 1 for c in text)
                        max_width = max(max_width, char_width)
                ws.column_dimensions[col_letter].width = min(max_width + 4, 50)

        output = BytesIO()
        wb.save(output)
        output.seek(0)
        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=f"资产列表_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
        )
    finally:
        session.close()


@assets_bp.route("/<int:asset_id>", methods=["GET"])
@login_required
def get_asset(asset_id):
    """获取资产详情(含最新指标)"""
    session = _get_session()
    try:
        asset = session.query(Asset).options(joinedload(Asset.organization), joinedload(Asset.rack)).filter(Asset.id == asset_id).first()
        if not asset:
            return jsonify({"error": "资产不存在"}), 404

        latest_metric = (
            session.query(MetricSnapshot)
            .filter(MetricSnapshot.asset_id == asset_id)
            .order_by(MetricSnapshot.collected_at.desc())
            .first()
        )
        metric = {}
        if latest_metric:
            metric = {
                "cpu_percent": latest_metric.cpu_percent,
                "mem_percent": latest_metric.mem_percent,
                "mem_used_mb": latest_metric.mem_used_mb,
                "mem_total_mb": latest_metric.mem_total_mb,
                "disk_percent": latest_metric.disk_percent,
                "disk_used_gb": latest_metric.disk_used_gb,
                "disk_total_gb": latest_metric.disk_total_gb,
                "net_in_mbps": latest_metric.net_in_mbps,
                "net_out_mbps": latest_metric.net_out_mbps,
                "ping_avg_ms": latest_metric.ping_avg_ms,
                "ping_loss_pct": latest_metric.ping_loss_pct,
                "service_status": latest_metric.service_status,
                "collected_at": latest_metric.collected_at.isoformat() if latest_metric.collected_at else None,
            }

        monitors = session.query(MonitorConfig).filter(MonitorConfig.asset_id == asset_id).all()
        result = {
            "id": asset.id, "org_id": asset.org_id, "name": asset.name,
            "ip_address": asset.ip_address, "mac_address": asset.mac_address,
            "asset_type": asset.asset_type, "category": asset.category,
            "brand": asset.brand, "model": asset.model, "os_name": asset.os_name,
            "location": asset.location, "status": asset.status,
            "rack_id": asset.rack_id,
            "rack_name": asset.rack.name if asset.rack else None,
            "rack_u_start": asset.rack_u_start,
            "rack_u_height": asset.rack_u_height,
            "org_name": asset.organization.name if asset.organization else "",
            "snmp_enabled": asset.snmp_enabled, "snmp_community": asset.snmp_community,
            "snmp_version": asset.snmp_version, "wmi_enabled": asset.wmi_enabled,
            "psutil_enabled": asset.psutil_enabled,
            "http_enabled": asset.http_enabled, "http_url": asset.http_url,
            "http_method": asset.http_method, "http_timeout": asset.http_timeout,
            "tags": asset.tags, "extra_config": asset.extra_config,
            "assigned_agent_id": asset.assigned_agent_id,
            "latest_metric": metric,
            "monitors": [{"id": m.id, "check_type": m.check_type, "check_name": m.check_name,
                          "interval_seconds": m.interval_seconds, "enabled": m.enabled} for m in monitors],
        }
        return jsonify(result)
    finally:
        session.close()


def _check_local_agent_ip(session, ip_address):
    """检查本地采集（psutil/服务监控）：资产的 IP 必须存在于已注册 Agent 列表中
    psutil 和 Windows 服务监控都只能采集 Agent 本机，不能跨机采集。"""
    if not ip_address:
        return True  # 无 IP 不阻止
    from nexmonitor.server.models import AgentRegistry
    agent = session.query(AgentRegistry).filter(AgentRegistry.ip_address == ip_address).first()
    if agent is None:
        return False
    return True


@assets_bp.route("/", methods=["POST"])
@login_required
@role_required("admin", "operator")
def create_asset():
    """创建资产"""
    session = _get_session()
    try:
        data = request.get_json()
        # psutil 本地采集：只能采集 Agent 本机，IP 必须在 Agent 列表中
        if data.get("psutil_enabled"):
            if not _check_local_agent_ip(session, data.get("ip_address", "")):
                return jsonify({"error": "psutil本地采集仅适用于Agent本机，该IP未在Agent列表中找到"}), 400
        # Windows 服务监控：只能采集 Agent 本机，IP 必须在 Agent 列表中
        extra = data.get("extra_config") or {}
        if isinstance(extra, dict) and extra.get("service_names"):
            if not _check_local_agent_ip(session, data.get("ip_address", "")):
                return jsonify({"error": "Windows服务监控仅适用于Agent本机，该IP未在Agent列表中找到"}), 400
        # HTTP 端点监控开关检查：IP 必须在 Agent 列表中
        if data.get("http_enabled"):
            if not _check_local_agent_ip(session, data.get("ip_address", "")):
                return jsonify({"error": "HTTP端点监控仅适用于分配给Agent的本机资产，该IP未在Agent列表中找到"}), 400
        # WMI 密码加密存储
        wmi_pwd = data.get("wmi_password")
        if wmi_pwd:
            wmi_pwd = encrypt(wmi_pwd)
        asset = Asset(
            org_id=data["org_id"], name=data["name"], ip_address=data["ip_address"],
            mac_address=data.get("mac_address"), asset_type=data["asset_type"],
            category=data.get("category"), brand=data.get("brand"),
            model=data.get("model"), os_name=data.get("os_name"),
            location=data.get("location"), snmp_enabled=data.get("snmp_enabled", False),
            snmp_community=data.get("snmp_community"), snmp_version=data.get("snmp_version", 2),
            wmi_enabled=data.get("wmi_enabled", False),
            wmi_username=data.get("wmi_username"), wmi_password=wmi_pwd,
            psutil_enabled=data.get("psutil_enabled", False),
            http_enabled=data.get("http_enabled", False),
            http_url=data.get("http_url", ""),
            http_method=data.get("http_method", "GET"),
            http_timeout=data.get("http_timeout", 10),
            tags=data.get("tags", []), extra_config=data.get("extra_config", {}),
            assigned_agent_id=data.get("assigned_agent_id"),
        )
        session.add(asset)
        # 自动创建默认监控项
        if asset.asset_type in ("server", "desktop", "laptop"):
            session.flush()
            for check in [
                {"check_type": "ping", "check_name": "Ping检测", "interval_seconds": 30, "enabled": True},
                {"check_type": "wmi", "check_name": "CPU/内存/磁盘", "interval_seconds": 60, "enabled": asset.wmi_enabled},
                {"check_type": "tcp", "check_name": "TCP端口检测", "interval_seconds": 30,
                 "check_params": {"ports": [80, 443, 3389]}, "enabled": False},
                {"check_type": "service", "check_name": "Windows服务", "interval_seconds": 300, "enabled": False},
                {"check_type": "process", "check_name": "进程监控", "interval_seconds": 60, "enabled": False},
            ]:
                session.add(MonitorConfig(asset_id=asset.id, **check))
        elif asset.asset_type in ("router", "switch", "firewall"):
            session.flush()
            for check in [
                {"check_type": "ping", "check_name": "Ping检测", "interval_seconds": 30},
                {"check_type": "snmp", "check_name": "SNMP采集", "interval_seconds": 60,
                 "check_params": {"community": asset.snmp_community or "public"}},
            ]:
                session.add(MonitorConfig(asset_id=asset.id, **check))

        session.commit()
        # 如果前端传了 tcp_ports，更新 TCP 监控项端口列表
        extra = data.get("extra_config") or {}
        if isinstance(extra, dict) and extra.get("tcp_ports") and asset.asset_type in ("server", "desktop", "laptop"):
            tcp_ports = extra["tcp_ports"]
            tcp_mon = session.query(MonitorConfig).filter(
                MonitorConfig.asset_id == asset.id,
                MonitorConfig.check_type == "tcp"
            ).first()
            if tcp_mon:
                tcp_mon.check_params = {"ports": tcp_ports}
            else:
                session.add(MonitorConfig(
                    asset_id=asset.id, check_type="tcp",
                    check_name="TCP端口检测", check_params={"ports": tcp_ports},
                    interval_seconds=30
                ))
            session.commit()

        # 如果前端传了 service_names，更新 Windows 服务监控项
        if isinstance(extra, dict) and extra.get("service_names") and asset.asset_type in ("server", "desktop", "laptop"):
            service_names = extra["service_names"]
            svc_mon = session.query(MonitorConfig).filter(
                MonitorConfig.asset_id == asset.id,
                MonitorConfig.check_type == "service"
            ).first()
            if svc_mon:
                svc_mon.check_params = {"service_names": service_names}
                svc_mon.enabled = True
            else:
                session.add(MonitorConfig(
                    asset_id=asset.id, check_type="service",
                    check_name="Windows服务", check_params={"service_names": service_names},
                    interval_seconds=300
                ))
            session.commit()

        # 如果前端传了 process_names，更新进程监控项
        if isinstance(extra, dict) and extra.get("process_names") and asset.asset_type in ("server", "desktop", "laptop"):
            process_names = extra["process_names"]
            proc_mon = session.query(MonitorConfig).filter(
                MonitorConfig.asset_id == asset.id,
                MonitorConfig.check_type == "process"
            ).first()
            if proc_mon:
                proc_mon.check_params = {"process_names": process_names}
                proc_mon.enabled = True
            else:
                session.add(MonitorConfig(
                    asset_id=asset.id, check_type="process",
                    check_name="进程监控", check_params={"process_names": process_names},
                    interval_seconds=60
                ))
            session.commit()

        
        return jsonify({"message": "资产创建成功", "asset_id": asset.id}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@assets_bp.route("/<int:asset_id>", methods=["PUT"])
@login_required
@role_required("admin", "operator")
def update_asset(asset_id):
    """更新资产"""
    session = _get_session()
    try:
        asset = session.query(Asset).filter(Asset.id == asset_id).first()
        if not asset:
            return jsonify({"error": "资产不存在"}), 404
        data = request.get_json()
        # 已上架资产更换组织时，必须与机柜所属组织一致
        if "org_id" in data and asset.rack_id and data.get("org_id") is not None:
            try:
                new_org_id = int(data["org_id"])
            except (TypeError, ValueError):
                return jsonify({"error": "所属组织不合法"}), 400
            if new_org_id != int(asset.org_id):
                rack = session.query(Rack).filter(Rack.id == asset.rack_id).first()
                if rack and int(rack.org_id) != new_org_id:
                    return jsonify({"error": "资产已上架，不能直接更换到其他组织，请先下架"}), 400
        # psutil 本地采集：只能采集 Agent 本机
        if data.get("psutil_enabled"):
            ip_to_check = data.get("ip_address") or asset.ip_address
            if not _check_local_agent_ip(session, ip_to_check):
                return jsonify({"error": "psutil本地采集仅适用于Agent本机，该IP未在Agent列表中找到"}), 400
        # Windows 服务监控：只能采集 Agent 本机
        extra = data.get("extra_config") or {}
        if isinstance(extra, dict) and extra.get("service_names"):
            ip_to_check = data.get("ip_address") or asset.ip_address
            if not _check_local_agent_ip(session, ip_to_check):
                return jsonify({"error": "Windows服务监控仅适用于Agent本机，该IP未在Agent列表中找到"}), 400
        # HTTP 端点监控开关检查：IP 必须在 Agent 列表中
        if data.get("http_enabled"):
            ip_to_check = data.get("ip_address") or asset.ip_address
            if not _check_local_agent_ip(session, ip_to_check):
                return jsonify({"error": "HTTP端点监控仅适用于分配给Agent的本机资产，该IP未在Agent列表中找到"}), 400
        for field in ["name", "ip_address", "mac_address", "asset_type", "category", "brand",
                       "model", "os_name", "location", "status", "snmp_enabled", "snmp_community",
                       "snmp_version", "wmi_enabled", "wmi_username", "psutil_enabled",
                       "http_enabled", "http_url", "http_method", "http_timeout", "tags",
                       "extra_config", "org_id", "assigned_agent_id"]:
            if field in data:
                setattr(asset, field, data[field])
        # WMI 密码特殊处理：加密后存储
        if "wmi_password" in data and data["wmi_password"]:
            setattr(asset, "wmi_password", encrypt(data["wmi_password"]))
        session.commit()

        # 同步更新 wmi MonitorConfig 的 enabled 状态（与 Asset.wmi_enabled 保持一致）
        if "wmi_enabled" in data and asset.asset_type in ("server", "desktop", "laptop"):
            wmi_mon = session.query(MonitorConfig).filter(
                MonitorConfig.asset_id == asset_id,
                MonitorConfig.check_type == "wmi"
            ).first()
            if wmi_mon:
                wmi_mon.enabled = data["wmi_enabled"]
                session.commit()

        # 如果前端传了 tcp_ports，更新 TCP 监控项
        extra = data.get("extra_config") or {}
        if isinstance(extra, dict) and "tcp_ports" in extra and asset.asset_type in ("server", "desktop", "laptop"):
            tcp_ports = extra["tcp_ports"]
            tcp_mon = session.query(MonitorConfig).filter(
                MonitorConfig.asset_id == asset_id,
                MonitorConfig.check_type == "tcp"
            ).first()
            if tcp_mon:
                if tcp_ports:
                    tcp_mon.check_params = {"ports": tcp_ports}
                    tcp_mon.enabled = True
                else:
                    tcp_mon.check_params = {"ports": []}
                    tcp_mon.enabled = False
            elif tcp_ports:
                session.add(MonitorConfig(
                    asset_id=asset_id, check_type="tcp",
                    check_name="TCP端口检测",
                    check_params={"ports": tcp_ports},
                    interval_seconds=30, enabled=True
                ))
            session.commit()

        # 如果前端传了 service_names，更新 Windows 服务监控项
        if isinstance(extra, dict) and "service_names" in extra and asset.asset_type in ("server", "desktop", "laptop"):
            service_names = extra["service_names"]
            svc_mon = session.query(MonitorConfig).filter(
                MonitorConfig.asset_id == asset_id,
                MonitorConfig.check_type == "service"
            ).first()
            if svc_mon:
                if service_names:
                    svc_mon.check_params = {"service_names": service_names}
                    svc_mon.enabled = True
                else:
                    svc_mon.enabled = False
            elif service_names:
                session.add(MonitorConfig(
                    asset_id=asset_id, check_type="service",
                    check_name="Windows服务", check_params={"service_names": service_names},
                    interval_seconds=300
                ))
            session.commit()

        # 如果前端传了 process_names，更新进程监控项
        if isinstance(extra, dict) and "process_names" in extra and asset.asset_type in ("server", "desktop", "laptop"):
            process_names = extra["process_names"]
            proc_mon = session.query(MonitorConfig).filter(
                MonitorConfig.asset_id == asset_id,
                MonitorConfig.check_type == "process"
            ).first()
            if proc_mon:
                if process_names:
                    proc_mon.check_params = {"process_names": process_names}
                    proc_mon.enabled = True
                else:
                    proc_mon.enabled = False
            elif process_names:
                session.add(MonitorConfig(
                    asset_id=asset_id, check_type="process",
                    check_name="进程监控", check_params={"process_names": process_names},
                    interval_seconds=60
                ))
            session.commit()

        
        return jsonify({"message": "更新成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@assets_bp.route("/<int:asset_id>", methods=["DELETE"])
@login_required
@role_required("admin", "operator")
def delete_asset(asset_id):
    """删除资产"""
    session = _get_session()
    try:
        asset = session.query(Asset).filter(Asset.id == asset_id).first()
        if not asset:
            return jsonify({"error": "资产不存在"}), 404
        session.delete(asset)
        session.commit()
        
        return jsonify({"message": "删除成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@assets_bp.route("/organizations", methods=["GET"])
@login_required
def list_organizations():
    """获取组织树"""
    session = _get_session()
    try:
        orgs = session.query(Organization).all()
        result = [{"id": o.id, "name": o.name, "parent_id": o.parent_id,
                    "org_type": o.org_type, "location": o.location,
                    "contact": o.contact, "status": o.status} for o in orgs]
        return jsonify(result)
    finally:
        session.close()


@assets_bp.route("/organizations", methods=["POST"])
@login_required
@role_required("admin", "operator")
def create_organization():
    """创建组织"""
    session = _get_session()
    try:
        data = request.get_json()
        org = Organization(
            name=data["name"], parent_id=data.get("parent_id"),
            org_type=data.get("org_type", "factory"),
            location=data.get("location"), contact=data.get("contact"),
            contact_phone=data.get("contact_phone"),
        )
        session.add(org)
        session.commit()
        return jsonify({"message": "组织创建成功", "org_id": org.id}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@assets_bp.route("/organizations/<int:org_id>", methods=["PUT"])
@login_required
@role_required("admin", "operator")
def update_organization(org_id):
    """更新组织信息"""
    session = _get_session()
    try:
        org = session.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            return jsonify({"error": "组织不存在"}), 404

        data = request.get_json()
        for field in ["name", "parent_id", "org_type", "location", "contact",
                       "contact_phone", "status"]:
            if field in data:
                setattr(org, field, data[field])

        session.commit()
        return jsonify({"message": "更新成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@assets_bp.route("/organizations/<int:org_id>", methods=["DELETE"])
@login_required
@role_required("admin", "operator")
def delete_organization(org_id):
    """删除组织（同时解除关联资产和Agent）"""
    session = _get_session()
    try:
        org = session.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            return jsonify({"error": "组织不存在"}), 404

        # 检查是否有子组织
        children = session.query(Organization).filter(Organization.parent_id == org_id).count()
        if children > 0:
            return jsonify({"error": "该组织下存在子组织，请先删除子组织"}), 400

        # 解除关联：将资产和Agent的org_id置空或删除
        from nexmonitor.server.models import Asset, AgentRegistry
        asset_count = session.query(Asset).filter(Asset.org_id == org_id).count()
        agent_count = session.query(AgentRegistry).filter(AgentRegistry.org_id == org_id).count()
        from nexmonitor.server.models import Room, Rack
        room_count = session.query(Room).filter(Room.org_id == org_id).count()
        rack_count = session.query(Rack).filter(Rack.org_id == org_id).count()

        if room_count > 0 or rack_count > 0:
            return jsonify({
                "error": f"该组织下有 {room_count} 个机房和 {rack_count} 个机柜，请先删除",
                "room_count": room_count,
                "rack_count": rack_count,
            }), 400

        if asset_count > 0 or agent_count > 0:
            return jsonify({
                "error": f"该组织下有 {asset_count} 个资产和 {agent_count} 个Agent，请先迁移或删除它们",
                "asset_count": asset_count,
                "agent_count": agent_count,
            }), 400

        session.delete(org)
        session.commit()
        return jsonify({"message": "组织已删除"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()
