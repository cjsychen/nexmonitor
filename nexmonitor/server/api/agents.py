"""
Agent 管理 API + Agent 数据上报接口
"""
from flask import Blueprint, request, jsonify
from sqlalchemy.orm import Session
from nexmonitor.server.models import get_session_factory, AgentRegistry, MetricSnapshot, Organization, Asset, MonitorConfig
from nexmonitor.server.api.auth import login_required, role_required
from nexmonitor.server.app import socketio
from nexmonitor.common.utils import decrypt, AESEncryption
from nexmonitor.common.signature import verify_signature
from config.settings import get_config
import datetime

agents_bp = Blueprint("agents", __name__)


def _get_session() -> Session:
    return get_session_factory()()


def _parse_collected_at(raw, fallback):
    """解析 Agent 上报的采集时间（补传时保留原始时间），失败则回退服务器当前时间"""
    if isinstance(raw, str) and raw:
        try:
            dt = datetime.datetime.fromisoformat(raw)
            if dt.tzinfo is not None:
                dt = dt.astimezone().replace(tzinfo=None)
            return dt
        except ValueError:
            return fallback
    return fallback


def _check_agent_signature():
    """按配置校验 Agent 请求签名。返回 (签名中的agent_key, 错误响应)"""
    cfg = get_config()
    if not getattr(cfg, "REQUIRE_AGENT_SIGNATURE", False):
        return None, None

    agent_key = request.headers.get("X-Agent-Key", "")
    timestamp = request.headers.get("X-Agent-Timestamp", "")
    nonce = request.headers.get("X-Agent-Nonce", "")
    signature = request.headers.get("X-Agent-Signature", "")
    ok, reason = verify_signature(
        agent_key, timestamp, nonce, signature, request.get_data(),
        max_skew=int(getattr(cfg, "AGENT_SIGNATURE_MAX_SKEW", 300)),
    )
    if not ok:
        return None, (jsonify({"error": f"签名校验失败: {reason}"}), 401)
    return agent_key, None


# ── Agent 数据上报接口（无需认证，Agent 使用 Agent Key 标识） ──
@agents_bp.route("/report", methods=["POST"])
def agent_report():
    """Agent 上报监控数据"""
    sig_key, sig_err = _check_agent_signature()
    if sig_err:
        return sig_err

    data = request.get_json()
    agent_key = data.get("agent_key", "")
    if sig_key is not None and sig_key != agent_key:
        return jsonify({"error": "签名 agent_key 与请求体不一致"}), 401

    session = _get_session()
    try:
        agent = session.query(AgentRegistry).filter(AgentRegistry.agent_key == agent_key).first()
        if not agent:
            return jsonify({"error": "Agent未注册", "agent_key": agent_key}), 403

        # 更新心跳
        prev_agent_status = agent.status
        agent.last_heartbeat = datetime.datetime.now()
        agent.status = "online"
        # hostname 仅在首次（空值）或 Agent 明确上报时更新，避免覆盖用户手动修改
        reported_hostname = data.get("hostname", "").strip()
        if reported_hostname and not agent.hostname:
            agent.hostname = reported_hostname
        agent.version = data.get("version", agent.version)

        # 存储指标快照，并同步更新资产在线状态
        from nexmonitor.server.models import Asset

        metrics_list = data.get("metrics", [])
        if not isinstance(metrics_list, list):
            return jsonify({"error": "metrics 必须为列表"}), 400
        max_metrics = int(getattr(get_config(), "MAX_REPORT_METRICS", 1000))
        if len(metrics_list) > max_metrics:
            return jsonify({"error": f"单次上报指标数超过上限 {max_metrics}"}), 413
        now = datetime.datetime.now()

        # ── 上报去重：Agent 断网补传时，同一 client_snapshot_id 只入库一次 ──
        client_ids = [
            m.get("client_snapshot_id")
            for m in metrics_list
            if isinstance(m, dict) and m.get("client_snapshot_id")
        ]
        existing_ids = set()
        if client_ids:
            rows = session.query(MetricSnapshot.client_snapshot_id).filter(
                MetricSnapshot.client_snapshot_id.in_(client_ids)
            ).all()
            existing_ids = {r[0] for r in rows}
        seen_ids = set()
        duplicate_count = 0

        for m in metrics_list:
            if not isinstance(m, dict):
                continue
            cid = m.get("client_snapshot_id") or None
            if cid:
                if cid in existing_ids or cid in seen_ids:
                    duplicate_count += 1
                    continue
                seen_ids.add(cid)

            snapshot = MetricSnapshot(
                asset_id=m.get("asset_id"),
                client_snapshot_id=cid,
                check_type=m.get("check_type", "agent"),
                cpu_percent=m.get("cpu_percent"),
                mem_total_mb=m.get("mem_total_mb"),
                mem_used_mb=m.get("mem_used_mb"),
                mem_percent=m.get("mem_percent"),
                disk_total_gb=m.get("disk_total_gb"),
                disk_used_gb=m.get("disk_used_gb"),
                disk_percent=m.get("disk_percent"),
                net_in_mbps=m.get("net_in_mbps"),
                net_out_mbps=m.get("net_out_mbps"),
                ping_avg_ms=m.get("ping_avg_ms"),
                ping_loss_pct=m.get("ping_loss_pct"),
                port_open=m.get("port_open"),
                http_status_code=m.get("http_status_code"),
                http_response_ms=m.get("http_response_ms"),
                service_status=m.get("service_status"),
                process_status=m.get("process_status"),
                snmp_cpu_percent=m.get("snmp_cpu_percent"),
                snmp_mem_percent=m.get("snmp_mem_percent"),
                extra_data=m.get("extra_data", {}),
                collected_at=_parse_collected_at(m.get("collected_at"), now),
            )
            session.add(snapshot)

            # 根据 Ping 结果同步更新资产在线状态
            asset_id = m.get("asset_id")
            ping_loss = m.get("ping_loss_pct")
            if asset_id and ping_loss is not None:
                asset = session.query(Asset).filter(Asset.id == asset_id).first()
                if asset:
                    if ping_loss >= 100:
                        new_status = "offline"
                    elif ping_loss > 50:
                        new_status = "offline"
                    else:
                        new_status = "online"
                    if asset.status != new_status:
                        old_status = asset.status
                        asset.status = new_status
                        try:
                            from nexmonitor.server.websocket.events import push_asset_status_change
                            push_asset_status_change(asset_id, old_status, new_status)
                        except Exception:
                            pass
                        # 资产状态变更后，同步更新关联的链路状态
                        try:
                            from nexmonitor.server.services.link_service import sync_link_status_for_asset
                            sync_link_status_for_asset(asset_id, session)
                        except Exception:
                            pass

        session.commit()

        # Agent 由离线恢复在线时立即推送状态变更
        if prev_agent_status != "online":
            try:
                from nexmonitor.server.websocket.events import push_agent_status
                push_agent_status(agent.agent_key, "online")
            except Exception:
                pass

        # 实时推送到前端
        socketio.emit("metrics_update", {
            "agent_key": agent_key,
            "org_id": agent.org_id,
            "metrics": metrics_list,
            "timestamp": datetime.datetime.now().isoformat(),
        })

        return jsonify({"status": "ok", "received": len(metrics_list)})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@agents_bp.route("/heartbeat", methods=["POST"])
def agent_heartbeat():
    """Agent 心跳上报"""
    sig_key, sig_err = _check_agent_signature()
    if sig_err:
        return sig_err

    data = request.get_json()
    agent_key = data.get("agent_key", "")
    if sig_key is not None and sig_key != agent_key:
        return jsonify({"error": "签名 agent_key 与请求体不一致"}), 401

    session = _get_session()
    try:
        agent = session.query(AgentRegistry).filter(AgentRegistry.agent_key == agent_key).first()
        if not agent:
            return jsonify({"error": "Agent未注册"}), 403

        prev_status = agent.status
        reported_status = (data.get("status") or "online").lower()
        new_status = "offline" if reported_status == "offline" else "online"
        agent.last_heartbeat = datetime.datetime.now()
        agent.status = new_status
        # hostname 仅首次设置，避免覆盖用户手动修改
        if not agent.hostname:
            agent.hostname = data.get("hostname", agent.hostname)
        if not agent.ip_address and data.get("ip_address"):
            agent.ip_address = data.get("ip_address")
        session.commit()

        if prev_status != new_status:
            try:
                from nexmonitor.server.websocket.events import push_agent_status
                push_agent_status(agent.agent_key, new_status)
            except Exception:
                pass

        return jsonify({"status": "ok"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


# ── Agent 管理接口 ──
@agents_bp.route("/", methods=["GET"])
@login_required
def list_agents():
    """获取Agent列表"""
    session = _get_session()
    try:
        agents = session.query(AgentRegistry).all()
        now = datetime.datetime.now()
        heartbeat_timeout = get_config().AGENT_HEARTBEAT_TIMEOUT
        result = []
        for a in agents:
            is_online = False
            if a.status != "offline" and a.last_heartbeat:
                is_online = (now - a.last_heartbeat).total_seconds() < heartbeat_timeout
            result.append({
                "id": a.id, "org_id": a.org_id, "agent_key": a.agent_key,
                "hostname": a.hostname, "ip_address": a.ip_address,
                "version": a.version, "status": "online" if is_online else "offline",
                "last_heartbeat": a.last_heartbeat.isoformat() if a.last_heartbeat else None,
                "config": a.config,
            })
        return jsonify(result)
    finally:
        session.close()


@agents_bp.route("/register", methods=["POST"])
@login_required
@role_required("admin", "operator")
def register_agent():
    """注册新Agent"""
    session = _get_session()
    try:
        data = request.get_json() or {}
        import uuid
        org_id = data.get("org_id")
        hostname = (data.get("hostname") or "").strip()
        ip_address = (data.get("ip_address") or "").strip()
        if org_id in (None, ""):
            return jsonify({"error": "请选择所属工厂"}), 400
        if not hostname:
            return jsonify({"error": "主机名不能为空"}), 400
        if not ip_address:
            return jsonify({"error": "IP地址不能为空"}), 400

        agent_key = str(data.get("agent_key") or "").strip() or str(uuid.uuid4())[:12]

        exists = session.query(AgentRegistry).filter(AgentRegistry.agent_key == agent_key).first()
        if exists:
            return jsonify({"error": "Agent Key已存在"}), 409

        agent = AgentRegistry(
            org_id=org_id, agent_key=agent_key,
            hostname=hostname, ip_address=ip_address,
            version=data.get("version", ""), status="offline",
            config=data.get("config", {}),
        )
        session.add(agent)
        session.commit()
        return jsonify({"message": "Agent注册成功", "agent_key": agent_key, "agent_id": agent.id}), 201
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@agents_bp.route("/<int:agent_id>", methods=["PUT"])
@login_required
@role_required("admin", "operator")
def update_agent(agent_id):
    """更新Agent信息（名称、IP、所属工厂）"""
    session = _get_session()
    try:
        agent = session.query(AgentRegistry).filter(AgentRegistry.id == agent_id).first()
        if not agent:
            return jsonify({"error": "Agent不存在"}), 404

        data = request.get_json() or {}
        if "hostname" in data:
            hostname = (data.get("hostname") or "").strip()
            if not hostname:
                return jsonify({"error": "主机名不能为空"}), 400
            agent.hostname = hostname
        if "ip_address" in data:
            ip_address = (data.get("ip_address") or "").strip()
            if not ip_address:
                return jsonify({"error": "IP地址不能为空"}), 400
            agent.ip_address = ip_address
        if "org_id" in data:
            if data.get("org_id") in (None, ""):
                return jsonify({"error": "请选择所属工厂"}), 400
            agent.org_id = data["org_id"]

        session.commit()
        return jsonify({
            "message": "更新成功",
            "id": agent.id, "org_id": agent.org_id,
            "agent_key": agent.agent_key, "hostname": agent.hostname,
            "ip_address": agent.ip_address, "version": agent.version,
            "status": agent.status,
        })
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@agents_bp.route("/<int:agent_id>", methods=["DELETE"])
@login_required
@role_required("admin", "operator")
def delete_agent(agent_id):
    """删除Agent注册"""
    session = _get_session()
    try:
        agent = session.query(AgentRegistry).filter(AgentRegistry.id == agent_id).first()
        if not agent:
            return jsonify({"error": "Agent不存在"}), 404
        session.delete(agent)
        session.commit()
        return jsonify({"message": "删除成功"})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


@agents_bp.route("/<int:agent_id>/regenerate-key", methods=["POST"])
@login_required
@role_required("admin", "operator")
def regenerate_agent_key(agent_id):
    """重新生成Agent的密钥"""
    import uuid
    session = _get_session()
    try:
        agent = session.query(AgentRegistry).filter(AgentRegistry.id == agent_id).first()
        if not agent:
            return jsonify({"error": "Agent不存在"}), 404

        new_key = str(uuid.uuid4())[:16]
        agent.agent_key = new_key
        session.commit()

        return jsonify({"message": "密钥已重新生成", "agent_key": new_key})
    except Exception as e:
        session.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()


# ── Agent 配置拉取接口（Agent 启动时从服务端获取最新监控目标） ──
@agents_bp.route("/config", methods=["GET"])
def pull_agent_config():
    """Agent 从服务端拉取最新监控配置，替代本地 agent_config.json 中的 targets"""
    agent_key = request.args.get("agent_key", "")

    session = _get_session()
    try:
        agent = session.query(AgentRegistry).filter(AgentRegistry.agent_key == agent_key).first()
        if not agent:
            return jsonify({"error": "Agent未注册"}), 403

        # 只返回明确分配给该 Agent 的资产（未分配的不采集）
        assets = session.query(Asset).filter(
            Asset.org_id == agent.org_id,
            Asset.assigned_agent_id == agent.id,
        ).all()
        targets = []
        for asset in assets:
            if not asset.ip_address:
                continue

            check_types = ["ping"]
            target_info = {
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

            # WMI（以 Asset.wmi_enabled 为准）
            if asset.wmi_enabled:
                check_types.append("wmi")
                # 下发 WMI 凭证（密码用 agent_key 加密传输）
                if asset.wmi_username and asset.wmi_password:
                    target_info["wmi_username"] = asset.wmi_username
                    try:
                        plain_pwd = decrypt(asset.wmi_password)
                        transport_aes = AESEncryption(agent_key)
                        target_info["wmi_password"] = transport_aes.encrypt(plain_pwd)
                    except Exception as e:
                        pass

            # psutil 本地采集（Agent本机系统指标：CPU/内存/磁盘）
            if asset.psutil_enabled:
                check_types.append("psutil")

            # HTTP 端点监控（Agent 本机发起 HTTP 请求，采集响应状态码和响应时间）
            if asset.http_enabled:
                http_endpoints = []
                extra = asset.extra_config or {}
                if extra.get("http_endpoints"):
                    http_endpoints = extra["http_endpoints"]
                elif asset.http_url:
                    http_endpoints = [{"url": asset.http_url, "method": asset.http_method or "GET", "timeout": asset.http_timeout or 10}]
                if http_endpoints:
                    check_types.append("http")
                    target_info["http_endpoints"] = http_endpoints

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
                    target_info["tcp_ports"] = list(set(tcp_ports))
                # 服务运行状态
                if "service" in monitor_types:
                    extra = asset.extra_config or {}
                    configured_names = extra.get("service_names") or service_names
                    if configured_names:
                        target_info["service_names"] = configured_names
                    check_types.append("service")
                # 进程运行状态
                if "process" in monitor_types:
                    extra = asset.extra_config or {}
                    configured_names = extra.get("process_names") or process_names
                    if configured_names:
                        target_info["process_names"] = configured_names
                    check_types.append("process")

            if asset.asset_type in ("router", "switch", "firewall", "vpn_host"):
                if asset.snmp_enabled:
                    check_types.append("snmp")
                    target_info["snmp_community"] = asset.snmp_community or "public"
                    target_info["snmp_version"] = asset.snmp_version or 2

            targets.append(target_info)

        config_data = {
            "agent_key": agent_key,
            "org_id": agent.org_id,
            "server_url": request.host_url.rstrip("/"),
            "collect_interval": get_config().DEFAULT_CHECK_INTERVAL,
            "heartbeat_interval": get_config().AGENT_HEARTBEAT_INTERVAL,
            "targets": targets,
        }

        return jsonify(config_data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        session.close()
