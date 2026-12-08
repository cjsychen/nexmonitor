"""
机房监控业务逻辑：机房/机柜、U 位占用、上架校验、机柜摘要
"""
from sqlalchemy import func, and_

from nexmonitor.server.models import (
    Room, Rack, Asset, Organization, AlertEvent, MetricSnapshot,
)


class DataCenterError(Exception):
    """机房监控业务异常，携带 HTTP 状态码和错误码"""

    def __init__(self, message: str, code: str = "INVALID", status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


# ============================================================
# 组织范围
# ============================================================
def get_descendant_org_ids(session, org_id: int) -> set:
    """递归收集指定组织及其所有下级组织 ID"""
    ids = {int(org_id)}
    frontier = [int(org_id)]
    while frontier:
        children = session.query(Organization.id).filter(
            Organization.parent_id.in_(frontier)
        ).all()
        next_frontier = [int(cid) for (cid,) in children if int(cid) not in ids]
        ids.update(next_frontier)
        frontier = next_frontier
    return ids


def get_scope_org_ids(session, user: dict):
    """返回用户可见的组织 ID 集合；admin 返回 None 表示不限制"""
    if not user:
        return set()
    if user.get("role") == "admin":
        return None
    org_id = user.get("org_id")
    if not org_id:
        return set()
    return get_descendant_org_ids(session, org_id)


def ensure_org_in_scope(org_id, scope):
    if scope is not None and int(org_id) not in scope:
        raise DataCenterError("无权访问该组织", "FORBIDDEN", 403)


def ensure_room_in_scope(room: Room, scope):
    ensure_org_in_scope(room.org_id, scope)


def ensure_rack_in_scope(rack: Rack, scope):
    ensure_org_in_scope(rack.org_id, scope)


# ============================================================
# 指标与告警聚合
# ============================================================
def latest_metrics_map(session, asset_ids):
    """批量获取每个资产的最新指标"""
    asset_ids = list(asset_ids)
    if not asset_ids:
        return {}

    latest = session.query(
        MetricSnapshot.asset_id,
        func.max(MetricSnapshot.collected_at).label("max_collected_at"),
    ).filter(
        MetricSnapshot.asset_id.in_(asset_ids)
    ).group_by(MetricSnapshot.asset_id).subquery()

    rows = session.query(MetricSnapshot).join(
        latest,
        and_(
            MetricSnapshot.asset_id == latest.c.asset_id,
            MetricSnapshot.collected_at == latest.c.max_collected_at,
        ),
    ).all()

    result = {}
    for row in rows:
        result[row.asset_id] = {
            "cpu_percent": row.cpu_percent,
            "mem_percent": row.mem_percent,
            "mem_used_mb": row.mem_used_mb,
            "mem_total_mb": row.mem_total_mb,
            "disk_percent": row.disk_percent,
            "disk_used_gb": row.disk_used_gb,
            "disk_total_gb": row.disk_total_gb,
            "ping_avg_ms": row.ping_avg_ms,
            "ping_loss_pct": row.ping_loss_pct,
            "snmp_cpu_percent": row.snmp_cpu_percent,
            "snmp_mem_percent": row.snmp_mem_percent,
            "collected_at": row.collected_at.isoformat() if row.collected_at else None,
        }
    return result


def active_alert_stats(session, asset_ids):
    """批量获取资产活跃告警统计"""
    asset_ids = list(asset_ids)
    if not asset_ids:
        return {}

    rows = session.query(
        AlertEvent.asset_id,
        AlertEvent.severity,
        func.count(AlertEvent.id),
    ).filter(
        AlertEvent.asset_id.in_(asset_ids),
        AlertEvent.status.in_(["triggered", "acknowledged"]),
    ).group_by(AlertEvent.asset_id, AlertEvent.severity).all()

    severity_rank = {"critical": 3, "warning": 2, "info": 1}
    result = {}
    for asset_id, severity, count in rows:
        item = result.setdefault(asset_id, {
            "active": 0, "critical": 0, "warning": 0, "info": 0, "max_severity": None,
        })
        item["active"] += count
        if severity in item:
            item[severity] += count
        if severity_rank.get(severity, 0) > severity_rank.get(item["max_severity"], 0):
            item["max_severity"] = severity
    return result


def _metric_value(metrics, key):
    if not metrics:
        return None
    return metrics.get(key)


def serialize_asset(asset: Asset, metrics: dict, alerts: dict):
    """机柜内资产展示结构"""
    height = int(asset.rack_u_height or 1)
    return {
        "id": asset.id,
        "name": asset.name,
        "ip_address": asset.ip_address,
        "asset_type": asset.asset_type,
        "category": asset.category,
        "brand": asset.brand,
        "model": asset.model,
        "status": asset.status,
        "u_start": asset.rack_u_start,
        "u_height": height,
        "latest": metrics or {},
        "alerts": alerts or {
            "active": 0, "critical": 0, "warning": 0, "info": 0, "max_severity": None,
        },
    }


# ============================================================
# 机柜占用与摘要
# ============================================================
def get_rack_assets(session, rack_id: int):
    return session.query(Asset).filter(
        Asset.rack_id == rack_id,
        Asset.rack_u_start.isnot(None),
    ).order_by(Asset.rack_u_start.desc()).all()


def calc_usage(rack: Rack, assets) -> dict:
    capacity = int(rack.u_capacity or 42)
    used = sum(int(a.rack_u_height or 1) for a in assets)
    occupied = sorted(
        (int(a.rack_u_start), int(a.rack_u_start) + int(a.rack_u_height or 1) - 1)
        for a in assets if a.rack_u_start is not None
    )
    free_ranges = []
    cursor = 1
    for start, end in occupied:
        if start > cursor:
            free_ranges.append({"start": cursor, "end": start - 1})
        cursor = max(cursor, end + 1)
    if cursor <= capacity:
        free_ranges.append({"start": cursor, "end": capacity})

    return {
        "used_u": used,
        "free_u": max(0, capacity - used),
        "usage_percent": round(used * 100 / capacity, 1) if capacity else 0,
        "free_ranges": free_ranges,
    }


def summarize_assets(assets, metrics_map, alert_map):
    summary = {"online": 0, "offline": 0, "unknown": 0, "maintenance": 0,
               "active_alerts": 0, "critical_alerts": 0}
    for asset in assets:
        status = asset.status or "unknown"
        if status in summary:
            summary[status] += 1
        else:
            summary["unknown"] += 1
        alert = alert_map.get(asset.id) or {}
        summary["active_alerts"] += int(alert.get("active") or 0)
        summary["critical_alerts"] += int(alert.get("critical") or 0)
    return summary


def build_rack_summary(session, rack: Rack):
    """机柜列表/机房布局使用：机柜信息 + 使用率 + 状态摘要"""
    assets = get_rack_assets(session, rack.id)
    asset_ids = [a.id for a in assets]
    metrics_map = latest_metrics_map(session, asset_ids)
    alert_map = active_alert_stats(session, asset_ids)
    room = session.query(Room).filter(Room.id == rack.room_id).first()

    return {
        "id": rack.id,
        "room_id": rack.room_id,
        "room_name": room.name if room else "",
        "org_id": rack.org_id,
        "name": rack.name,
        "u_capacity": rack.u_capacity,
        "row_no": rack.row_no,
        "col_no": rack.col_no,
        "width_mm": rack.width_mm,
        "depth_mm": rack.depth_mm,
        "power_capacity_kw": rack.power_capacity_kw,
        "status": rack.status,
        "description": rack.description,
        "usage": calc_usage(rack, assets),
        "summary": summarize_assets(assets, metrics_map, alert_map),
        "updated_at": rack.updated_at.isoformat() if rack.updated_at else None,
    }


def build_rack_detail(session, rack: Rack):
    """机柜详情：槽位、设备、指标、告警"""
    room = session.query(Room).filter(Room.id == rack.room_id).first()
    assets = get_rack_assets(session, rack.id)
    asset_ids = [a.id for a in assets]
    metrics_map = latest_metrics_map(session, asset_ids)
    alert_map = active_alert_stats(session, asset_ids)

    asset_list = []
    for asset in assets:
        asset_list.append(serialize_asset(
            asset,
            metrics_map.get(asset.id),
            alert_map.get(asset.id),
        ))

    capacity = int(rack.u_capacity or 42)
    slots = []
    for u in range(capacity, 0, -1):
        occupying = None
        for asset in assets:
            start = int(asset.rack_u_start or 0)
            height = int(asset.rack_u_height or 1)
            if start <= u <= start + height - 1:
                occupying = asset
                break
        is_start = bool(
            occupying and u == int(occupying.rack_u_start or 0) + int(occupying.rack_u_height or 1) - 1
        )
        slots.append({
            "u": u,
            "asset_id": occupying.id if occupying else None,
            "is_start": is_start,
            "span": int(occupying.rack_u_height or 1) if is_start else 1,
        })

    return {
        "rack": {
            "id": rack.id, "name": rack.name, "u_capacity": rack.u_capacity,
            "row_no": rack.row_no, "col_no": rack.col_no, "status": rack.status,
            "width_mm": rack.width_mm, "depth_mm": rack.depth_mm,
            "power_capacity_kw": rack.power_capacity_kw,
            "description": rack.description, "org_id": rack.org_id,
        },
        "room": {
            "id": room.id, "name": room.name, "org_id": room.org_id,
            "rows": room.rows, "cols": room.cols, "status": room.status,
        } if room else None,
        "usage": calc_usage(rack, assets),
        "slots": slots,
        "assets": asset_list,
        "summary": summarize_assets(assets, metrics_map, alert_map),
    }


# ============================================================
# 机房
# ============================================================
def build_room_summary(session, room: Room):
    racks = session.query(Rack).filter(Rack.room_id == room.id).all()
    rack_ids = [r.id for r in racks]
    assets = session.query(Asset).filter(Asset.rack_id.in_(rack_ids)).all() if rack_ids else []
    asset_ids = [a.id for a in assets]
    alert_map = active_alert_stats(session, asset_ids)
    metrics_map = {}

    total_u = sum(int(r.u_capacity or 42) for r in racks)
    used_u = sum(int(a.rack_u_height or 1) for a in assets)
    summary = summarize_assets(assets, metrics_map, alert_map)

    return {
        "id": room.id,
        "org_id": room.org_id,
        "name": room.name,
        "code": room.code,
        "location": room.location,
        "rows": room.rows,
        "cols": room.cols,
        "status": room.status,
        "description": room.description,
        "rack_count": len(racks),
        "used_u": used_u,
        "total_u": total_u,
        "online": summary["online"],
        "offline": summary["offline"],
        "active_alerts": summary["active_alerts"],
        "created_at": room.created_at.isoformat() if room.created_at else None,
    }


def build_room_layout(session, room: Room):
    racks = session.query(Rack).filter(Rack.room_id == room.id).order_by(
        Rack.row_no.asc(), Rack.col_no.asc()
    ).all()
    return {
        "room": {
            "id": room.id, "org_id": room.org_id, "name": room.name,
            "code": room.code, "location": room.location,
            "rows": room.rows, "cols": room.cols,
            "status": room.status, "description": room.description,
        },
        "racks": [build_rack_summary(session, rack) for rack in racks],
    }


# ============================================================
# 上架校验
# ============================================================
def _parse_u(value, field_name):
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise DataCenterError(f"{field_name}必须为整数", "U_INVALID", 400)
    return value


def place_asset(session, rack: Rack, asset: Asset, u_start, u_height, allow_move=False):
    """校验并保存资产上架信息"""
    u_start = _parse_u(u_start, "起始U")
    u_height = 1 if u_height is None else _parse_u(u_height, "占用U数")

    room = session.query(Room).filter(Room.id == rack.room_id).first()
    if not room:
        raise DataCenterError("机柜所属机房不存在", "ROOM_NOT_FOUND", 404)
    if rack.status != "active":
        raise DataCenterError("机柜已停用或维护中，不能上架", "RACK_DISABLED", 400)
    if room.status != "active":
        raise DataCenterError("机房已停用，不能上架", "ROOM_DISABLED", 400)
    if int(asset.org_id) != int(rack.org_id):
        raise DataCenterError("资产与机柜不属于同一组织", "ORG_MISMATCH", 400)
    if u_height < 1:
        raise DataCenterError("占用U数必须大于 0", "U_INVALID", 400)

    capacity = int(rack.u_capacity or 42)
    u_end = u_start + u_height - 1
    if u_start < 1 or u_end > capacity:
        raise DataCenterError(
            f"U 位超出范围，机柜共 {capacity}U", "U_OUT_OF_RANGE", 400
        )

    if allow_move:
        if asset.rack_id != rack.id:
            raise DataCenterError("资产不在该机柜", "ASSET_NOT_IN_RACK", 400)
    elif asset.rack_id is not None:
        if asset.rack_id == rack.id:
            raise DataCenterError("资产已在该机柜", "ASSET_ALREADY_PLACED", 400)
        raise DataCenterError("资产已上架到其他机柜，请先下架", "ASSET_ALREADY_PLACED", 400)

    conflict = session.query(Asset).filter(
        Asset.rack_id == rack.id,
        Asset.id != asset.id,
        Asset.rack_u_start.isnot(None),
        Asset.rack_u_height.isnot(None),
        Asset.rack_u_start <= u_end,
        (Asset.rack_u_start + Asset.rack_u_height - 1) >= u_start,
    ).order_by(Asset.rack_u_start.asc()).first()
    if conflict:
        raise DataCenterError(
            f"U{u_start}-U{u_end} 与「{conflict.name}」冲突", "U_CONFLICT", 400
        )

    asset.rack_id = rack.id
    asset.rack_u_start = u_start
    asset.rack_u_height = u_height
    session.commit()
    return asset


def unplace_asset(session, rack: Rack, asset: Asset):
    if asset.rack_id != rack.id:
        raise DataCenterError("资产不在该机柜", "ASSET_NOT_IN_RACK", 404)
    asset.rack_id = None
    asset.rack_u_start = None
    asset.rack_u_height = 1
    session.commit()
    return asset


def list_placeable_assets(session, rack: Rack, keyword: str = None, limit: int = 200):
    q = session.query(Asset).filter(
        Asset.org_id == rack.org_id,
        Asset.rack_id.is_(None),
    )
    if keyword:
        q = q.filter(
            Asset.name.ilike(f"%{keyword}%") | Asset.ip_address.ilike(f"%{keyword}%")
        )
    assets = q.order_by(Asset.name.asc()).limit(limit).all()
    return [{
        "id": a.id, "name": a.name, "ip_address": a.ip_address,
        "asset_type": a.asset_type, "brand": a.brand, "model": a.model,
        "status": a.status,
    } for a in assets]