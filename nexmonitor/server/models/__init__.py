"""
NexMonitor 数据库模型
"""
from sqlalchemy import create_engine, Column, Integer, String, Float, Text, DateTime, Boolean, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from config.settings import get_config
import datetime
from datetime import timezone, timedelta

BEIJING_TZ = timezone(timedelta(hours=8))

config = get_config()
Base = declarative_base()


# ============================================================
# 组织架构
# ============================================================
class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(128), nullable=False, comment="组织名称")
    parent_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, comment="上级组织")
    org_type = Column(String(32), default="factory", comment="类型: group/factory/department")
    location = Column(String(256), comment="所在地")
    contact = Column(String(64), comment="联系人")
    contact_phone = Column(String(32), comment="联系电话")
    status = Column(String(16), default="active", comment="状态: active/disabled")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))

    parent = relationship("Organization", remote_side=[id], backref="children")
    assets = relationship("Asset", back_populates="organization", cascade="all, delete-orphan")


# ============================================================
# 机房与机柜
# ============================================================
class Room(Base):
    """机房：按组织划分，机柜按行列网格摆放在机房内"""
    __tablename__ = "rooms"

    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True, comment="所属组织")
    name = Column(String(128), nullable=False, comment="机房名称")
    code = Column(String(32), comment="机房编号")
    location = Column(String(256), comment="位置描述")
    rows = Column(Integer, default=4, nullable=False, comment="布局行数")
    cols = Column(Integer, default=6, nullable=False, comment="布局列数")
    status = Column(String(16), default="active", comment="状态: active/disabled")
    description = Column(Text, comment="备注")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))

    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_rooms_org_name"),
    )


class Rack(Base):
    """标准机柜：记录总 U 数及在机房网格中的位置"""
    __tablename__ = "racks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=False, index=True, comment="所属机房")
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True, comment="所属组织(冗余，便于查询)")
    name = Column(String(64), nullable=False, comment="机柜编号")
    u_capacity = Column(Integer, default=42, nullable=False, comment="总U数")
    row_no = Column(Integer, nullable=False, comment="机房布局行号，从1开始")
    col_no = Column(Integer, nullable=False, comment="机房布局列号，从1开始")
    width_mm = Column(Integer, comment="机柜宽度(mm)")
    depth_mm = Column(Integer, comment="机柜深度(mm)")
    power_capacity_kw = Column(Float, comment="额定功率(kW)")
    status = Column(String(16), default="active", comment="状态: active/disabled/maintenance")
    description = Column(Text, comment="备注")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))

    __table_args__ = (
        UniqueConstraint("room_id", "name", name="uq_racks_room_name"),
        UniqueConstraint("room_id", "row_no", "col_no", name="uq_racks_room_pos"),
    )


# ============================================================
# IT 资产
# ============================================================
class Asset(Base):
    __tablename__ = "assets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    assigned_agent_id = Column(Integer, ForeignKey("agent_registry.id"), nullable=True, comment="分配到的Agent(null=不被采集，需指定Agent才被采集)")
    name = Column(String(128), nullable=False, comment="资产名称")
    ip_address = Column(String(45), nullable=False, comment="IP地址")
    mac_address = Column(String(17), comment="MAC地址")
    asset_type = Column(String(32), nullable=False, comment="类型: server/desktop/laptop/router/switch/firewall/vpn_host/printer/other")
    category = Column(String(32), comment="分类: physical/virtual/network/application")
    brand = Column(String(64), comment="品牌")
    model = Column(String(128), comment="型号")
    os_name = Column(String(64), comment="操作系统")
    location = Column(String(256), comment="物理位置(机柜)")
    rack_id = Column(Integer, ForeignKey("racks.id"), nullable=True, index=True, comment="所在机柜")
    rack_u_start = Column(Integer, nullable=True, comment="起始U位(最低U)")
    rack_u_height = Column(Integer, default=1, comment="占用U数")
    status = Column(String(16), default="unknown", comment="状态: online/offline/unknown/maintenance")
    snmp_enabled = Column(Boolean, default=False)
    snmp_community = Column(String(64))
    snmp_version = Column(Integer, default=2)
    wmi_enabled = Column(Boolean, default=False)
    wmi_username = Column(String(64))
    wmi_password = Column(Text)          # 加密存储
    psutil_enabled = Column(Boolean, default=False, comment="psutil本地采集开关（采集CPU/内存/磁盘等）")
    http_enabled = Column(Boolean, default=False, comment="HTTP监控开关")
    http_url = Column(String(512), comment="HTTP监控URL")
    http_method = Column(String(10), default="GET", comment="HTTP请求方法: GET/POST/HEAD")
    http_timeout = Column(Integer, default=10, comment="HTTP请求超时(秒)")
    tags = Column(JSON, default=list, comment="标签列表")
    extra_config = Column(JSON, default=dict, comment="扩展配置")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))

    organization = relationship("Organization", back_populates="assets")
    rack = relationship("Rack", foreign_keys=[rack_id])
    monitors = relationship("MonitorConfig", back_populates="asset", cascade="all, delete-orphan")
    alerts = relationship("AlertEvent", back_populates="asset", cascade="all, delete-orphan")


# ============================================================
# 监控配置
# ============================================================
class MonitorConfig(Base):
    __tablename__ = "monitor_configs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    asset_id = Column(Integer, ForeignKey("assets.id"), nullable=False)
    check_type = Column(String(32), nullable=False, comment="检查类型: ping/snmp/wmi/tcp/http/service/process")
    check_name = Column(String(128), comment="检查项名称")
    check_params = Column(JSON, default=dict, comment="检查参数(JSON)")
    interval_seconds = Column(Integer, default=60, comment="采集间隔(秒)")
    timeout_seconds = Column(Integer, default=10, comment="超时(秒)")
    retry_count = Column(Integer, default=3, comment="重试次数")
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))

    asset = relationship("Asset", back_populates="monitors")


# ============================================================
# Agent 注册表
# ============================================================
class AgentRegistry(Base):
    __tablename__ = "agent_registry"

    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    agent_key = Column(String(64), unique=True, nullable=False, comment="Agent唯一标识")
    hostname = Column(String(128), comment="主机名")
    ip_address = Column(String(45), comment="Agent所在IP")
    version = Column(String(16), comment="Agent版本")
    last_heartbeat = Column(DateTime, comment="最后心跳时间")
    status = Column(String(16), default="offline", comment="状态: online/offline")
    config = Column(JSON, default=dict, comment="Agent本地配置")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))


# ============================================================
# 告警规则
# ============================================================
class AlertRule(Base):
    __tablename__ = "alert_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    asset_id = Column(Integer, ForeignKey("assets.id"), nullable=True, comment="关联资产(null=全局)")
    monitor_config_id = Column(Integer, ForeignKey("monitor_configs.id"), nullable=True)
    metric_name = Column(String(64), nullable=False, comment="指标名: cpu_percent/mem_percent/disk_percent/ping_loss/port_status")
    operator = Column(String(8), nullable=False, comment="比较符: >/</>=/<=/==/!=")
    threshold = Column(String(64), nullable=False, comment="阈值(数值或字符串)")
    severity = Column(String(16), default="warning", comment="严重等级: critical/warning/info")
    duration_seconds = Column(Integer, default=60, comment="持续多少秒才触发")
    recovery_margin = Column(Float, default=0, comment="恢复余量：需越过阈值该幅度才视为恢复")
    recovery_count = Column(Integer, default=1, comment="连续多少次正常才自动关闭")
    message_template = Column(String(512), comment="告警消息模板")
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))


# ============================================================
# 告警事件
# ============================================================
class AlertEvent(Base):
    __tablename__ = "alert_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rule_id = Column(Integer, ForeignKey("alert_rules.id"), nullable=True)
    asset_id = Column(Integer, ForeignKey("assets.id"), nullable=False)
    severity = Column(String(16), nullable=False, comment="严重等级")
    title = Column(String(256), nullable=False, comment="告警标题")
    description = Column(Text, comment="告警详情")
    metric_name = Column(String(64))
    metric_value = Column(String(256), comment="指标值(数值或字符串)")
    threshold_value = Column(String(64), comment="阈值(数值或字符串)")
    status = Column(String(16), default="triggered", comment="状态: triggered/acknowledged/resolved")
    triggered_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by = Column(String(64), nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    notify_count = Column(Integer, default=0, comment="通知次数")
    normal_count = Column(Integer, default=0, comment="连续正常次数(恢复滞后用)")
    suppressed = Column(Boolean, default=False, comment="维护窗口内创建，通知已静默")
    flap_count = Column(Integer, default=0, comment="抖动重触发次数")

    asset = relationship("Asset", back_populates="alerts")


# ============================================================
# 通知发送记录
# ============================================================
class NotificationLog(Base):
    """告警通知发送记录（邮件等通道）"""
    __tablename__ = "notification_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    alert_event_id = Column(Integer, ForeignKey("alert_events.id"), nullable=True)
    channel = Column(String(32), default="email", comment="通知通道: email")
    recipient = Column(String(256), comment="收件人")
    subject = Column(String(512))
    status = Column(String(16), default="sent", comment="状态: sent/failed")
    error = Column(Text, comment="失败原因")
    retry_count = Column(Integer, default=0, comment="重试次数")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))


# ============================================================
# 维护窗口（窗口内告警记录但静默通知）
# ============================================================
class MaintenanceWindow(Base):
    __tablename__ = "maintenance_windows"

    id = Column(Integer, primary_key=True, autoincrement=True)
    scope_type = Column(String(16), nullable=False, default="global", comment="范围: global/org/asset")
    scope_id = Column(Integer, nullable=True, comment="org_id 或 asset_id")
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False)
    reason = Column(String(256))
    created_by = Column(String(64))
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))


# ============================================================
# 指标快照缓存 (结构化 - 用于快速查询)
# ============================================================
class MetricSnapshot(Base):
    """近期指标快照，保留METRICS_RETENTION_DAYS天"""
    __tablename__ = "metric_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    asset_id = Column(Integer, ForeignKey("assets.id"), nullable=False)
    client_snapshot_id = Column(String(64), nullable=True, comment="Agent生成的快照唯一ID，用于补传去重")
    check_type = Column(String(32))
    cpu_percent = Column(Float)
    mem_total_mb = Column(Float)
    mem_used_mb = Column(Float)
    mem_percent = Column(Float)
    disk_total_gb = Column(Float)
    disk_used_gb = Column(Float)
    disk_percent = Column(Float)
    net_in_mbps = Column(Float)
    net_out_mbps = Column(Float)
    ping_avg_ms = Column(Float)
    ping_loss_pct = Column(Float)
    port_open = Column(Boolean)
    http_status_code = Column(Integer)
    http_response_ms = Column(Float)
    service_status = Column(String(16), comment="running/stopped")
    process_status = Column(String(16), comment="进程运行状态: running/stopped/unknown")
    snmp_cpu_percent = Column(Float, comment="SNMP网络设备CPU使用率(%)")
    snmp_mem_percent = Column(Float, comment="SNMP网络设备内存使用率(%)")
    extra_data = Column(JSON, default=dict)
    collected_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), index=True)

    __table_args__ = (
        {"comment": "指标快照表"},
    )


# ============================================================
# 网络拓扑
# ============================================================
class NetworkTopology(Base):
    __tablename__ = "network_topology"

    id = Column(Integer, primary_key=True, autoincrement=True)
    from_asset_id = Column(Integer, ForeignKey("assets.id"), nullable=False)
    to_asset_id = Column(Integer, ForeignKey("assets.id"), nullable=False)
    link_type = Column(String(32), default="ethernet", comment="链路类型: ethernet/fiber/vpn/wireless")
    bandwidth_mbps = Column(Float, comment="带宽(Mbps)")
    label = Column(String(128), comment="链路标签")
    status = Column(String(16), default="unknown")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))

    from_asset = relationship("Asset", foreign_keys=[from_asset_id])
    to_asset = relationship("Asset", foreign_keys=[to_asset_id])


# ============================================================
# 用户
# ============================================================
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(64), unique=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    display_name = Column(String(128))
    email = Column(String(128))
    phone = Column(String(32))
    role = Column(String(16), default="viewer", comment="角色: admin/operator/viewer")
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=True)
    status = Column(String(16), default="active")
    must_change_password = Column(Boolean, default=False, comment="首次登录/默认密码需强制修改")
    token_version = Column(Integer, default=0, comment="Token版本号，改密/禁用后自增使旧Token失效")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ))
    updated_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), onupdate=lambda: datetime.datetime.now(BEIJING_TZ))


# ============================================================
# 管理员操作审计
# ============================================================
class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=True, comment="操作人ID")
    username = Column(String(64), comment="操作人用户名")
    action = Column(String(64), comment="操作动作")
    method = Column(String(8), comment="HTTP方法")
    path = Column(String(256), comment="请求路径")
    status_code = Column(Integer, comment="响应状态码")
    ip = Column(String(45), comment="来源IP")
    detail = Column(Text, comment="附加信息")
    created_at = Column(DateTime, default=lambda: datetime.datetime.now(BEIJING_TZ), index=True)


# ============================================================
# 数据库初始化
# ============================================================
def _create_engine(db_url: str = None):
    """创建数据库引擎，根据数据库类型自动适配参数"""
    url = db_url or config.SQLALCHEMY_DATABASE_URL
    if "sqlite" in url:
        # SQLite 不需要连接池参数
        engine = create_engine(
            url,
            echo=config.DEBUG,
            connect_args={"check_same_thread": False},
        )
    else:
        engine = create_engine(
            url,
            echo=config.DEBUG,
            pool_size=10,
            max_overflow=20,
        )
    return engine


def init_db(db_url: str = None):
    """初始化数据库表结构并执行自动迁移"""
    engine = _create_engine(db_url)
    Base.metadata.create_all(engine)
    # 自动迁移：为新表或已有表补充缺失的列
    from nexmonitor.server.migrations import run_migrations
    run_migrations(engine)
    return engine


def get_session_factory(db_url: str = None):
    """获取 Session 工厂"""
    engine = _create_engine(db_url)
    return sessionmaker(bind=engine)
