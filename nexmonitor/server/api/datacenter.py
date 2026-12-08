"""
机房监控 API：机房、机柜、U 位上架、机柜摘要
"""
from flask import Blueprint, request, jsonify
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from nexmonitor.server.models import (
    get_session_factory, Room, Rack, Asset, Organization,
)
from nexmonitor.server.api.auth import login_required, role_required
from nexmonitor.server.services import datacenter_service as svc

datacenter_bp = Blueprint("datacenter", __name__)

ROOM_STATUS = {"active", "disabled"}
RACK_STATUS = {"active", "disabled", "maintenance"}


def _get_session():
    return get_session_factory()()


def _user():
    return getattr(request, "current_user", None) or {}


def _error(exc: svc.DataCenterError):
    return jsonify({"error": exc.message, "code": exc.code}), exc.status


def _int_field(data, key, default=None, min_value=None, max_value=None, label=None):
    raw = data.get(key, default)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise svc.DataCenterError(f"{label or key}必须为整数", "INVALID", 400)
    if min_value is not None and value < min_value:
        raise svc.DataCenterError(f"{label or key}不能小于 {min_value}", "INVALID", 400)
    if max_value is not None and value > max_value:
        raise svc.DataCenterError(f"{label or key}不能大于 {max_value}", "INVALID", 400)
    return value


def _apply_room_scope(query, session):
    scope = svc.get_scope_org_ids(session, _user())
    if scope is not None:
        query = query.filter(Room.org_id.in_(scope))
    return query, scope


# ============================================================
# 机房
# ============================================================
@datacenter_bp.route("/rooms", methods=["GET"])
@login_required
def list_rooms():
    session = _get_session()
    try:
        q, scope = _apply_room_scope(session.query(Room), session)
        org_id = request.args.get("org_id")
        if org_id:
            try:
                org_id = int(org_id)
            except ValueError:
                raise svc.DataCenterError("org_id 必须为整数", "INVALID", 400)
            svc.ensure_org_in_scope(org_id, scope)
            q = q.filter(Room.org_id == org_id)
        status = request.args.get("status")
        if status:
            q = q.filter(Room.status == status)
        keyword = request.args.get("keyword")
        if keyword:
            q = q.filter(Room.name.ilike(f"%{keyword}%") | Room.code.ilike(f"%{keyword}%"))
        rooms = q.order_by(Room.id.desc()).all()
        items = [svc.build_room_summary(session, room) for room in rooms]
        return jsonify({"items": items})
    except svc.DataCenterError as e:
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/rooms", methods=["POST"])
@login_required
@role_required("admin")
def create_room():
    session = _get_session()
    try:
        data = request.get_json() or {}
        org_id = _int_field(data, "org_id", label="所属组织")
        if not org_id:
            raise svc.DataCenterError("所属组织不能为空", "INVALID", 400)
        org = session.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise svc.DataCenterError("组织不存在", "ORG_NOT_FOUND", 404)
        if org.status != "active":
            raise svc.DataCenterError("组织已停用，不能新建机房", "ORG_DISABLED", 400)

        name = (data.get("name") or "").strip()
        if not name:
            raise svc.DataCenterError("机房名称不能为空", "INVALID", 400)
        rows = _int_field(data, "rows", 4, 1, 50, "布局行数")
        cols = _int_field(data, "cols", 6, 1, 50, "布局列数")

        room = Room(
            org_id=org_id,
            name=name,
            code=data.get("code"),
            location=data.get("location"),
            rows=rows,
            cols=cols,
            status=data.get("status") or "active",
            description=data.get("description"),
        )
        session.add(room)
        session.commit()
        return jsonify({"message": "机房创建成功", "room": svc.build_room_summary(session, room)}), 201
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    except IntegrityError:
        session.rollback()
        return jsonify({"error": "同一组织下机房名称已存在", "code": "ROOM_EXISTS"}), 409
    finally:
        session.close()


@datacenter_bp.route("/rooms/<int:room_id>", methods=["PUT"])
@login_required
@role_required("admin")
def update_room(room_id):
    session = _get_session()
    try:
        room = session.query(Room).filter(Room.id == room_id).first()
        if not room:
            raise svc.DataCenterError("机房不存在", "ROOM_NOT_FOUND", 404)
        data = request.get_json() or {}

        if "name" in data:
            name = (data.get("name") or "").strip()
            if not name:
                raise svc.DataCenterError("机房名称不能为空", "INVALID", 400)
            room.name = name
        for field in ("code", "location", "description"):
            if field in data:
                setattr(room, field, data.get(field))
        if "status" in data:
            if data["status"] not in ROOM_STATUS:
                raise svc.DataCenterError("机房状态不合法", "INVALID", 400)
            room.status = data["status"]

        # 缩小布局前，确保现有柜位仍在范围内
        new_rows = _int_field(data, "rows", room.rows, 1, 50, "布局行数")
        new_cols = _int_field(data, "cols", room.cols, 1, 50, "布局列数")
        if new_rows < room.rows or new_cols < room.cols:
            overflow = session.query(Rack).filter(
                Rack.room_id == room.id,
                or_(Rack.row_no > new_rows, Rack.col_no > new_cols),
            ).first()
            if overflow:
                raise svc.DataCenterError(
                    f"机柜「{overflow.name}」位置超出新布局，无法缩小",
                    "ROOM_LAYOUT_CONFLICT", 400,
                )
        room.rows = new_rows
        room.cols = new_cols

        session.commit()
        return jsonify({"message": "机房更新成功", "room": svc.build_room_summary(session, room)})
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    except IntegrityError:
        session.rollback()
        return jsonify({"error": "同一组织下机房名称已存在", "code": "ROOM_EXISTS"}), 409
    finally:
        session.close()


@datacenter_bp.route("/rooms/<int:room_id>", methods=["DELETE"])
@login_required
@role_required("admin")
def delete_room(room_id):
    session = _get_session()
    try:
        room = session.query(Room).filter(Room.id == room_id).first()
        if not room:
            raise svc.DataCenterError("机房不存在", "ROOM_NOT_FOUND", 404)
        rack_count = session.query(Rack).filter(Rack.room_id == room.id).count()
        if rack_count:
            raise svc.DataCenterError("机房下仍有柜，不能删除", "ROOM_HAS_RACKS", 400)
        session.delete(room)
        session.commit()
        return jsonify({"message": "机房已删除"})
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/rooms/<int:room_id>/layout", methods=["GET"])
@login_required
def room_layout(room_id):
    session = _get_session()
    try:
        room = session.query(Room).filter(Room.id == room_id).first()
        if not room:
            raise svc.DataCenterError("机房不存在", "ROOM_NOT_FOUND", 404)
        scope = svc.get_scope_org_ids(session, _user())
        svc.ensure_room_in_scope(room, scope)
        return jsonify(svc.build_room_layout(session, room))
    except svc.DataCenterError as e:
        return _error(e)
    finally:
        session.close()


# ============================================================
# 机柜
# ============================================================
@datacenter_bp.route("/racks", methods=["GET"])
@login_required
def list_racks():
    session = _get_session()
    try:
        scope = svc.get_scope_org_ids(session, _user())
        q = session.query(Rack)
        if scope is not None:
            q = q.filter(Rack.org_id.in_(scope))

        room_id = request.args.get("room_id")
        if room_id:
            try:
                room_id = int(room_id)
            except ValueError:
                raise svc.DataCenterError("room_id 必须为整数", "INVALID", 400)
            room = session.query(Room).filter(Room.id == room_id).first()
            if not room:
                raise svc.DataCenterError("机房不存在", "ROOM_NOT_FOUND", 404)
            svc.ensure_room_in_scope(room, scope)
            q = q.filter(Rack.room_id == room_id)

        org_id = request.args.get("org_id")
        if org_id:
            try:
                org_id = int(org_id)
            except ValueError:
                raise svc.DataCenterError("org_id 必须为整数", "INVALID", 400)
            svc.ensure_org_in_scope(org_id, scope)
            q = q.filter(Rack.org_id == org_id)

        status = request.args.get("status")
        if status:
            q = q.filter(Rack.status == status)

        racks = q.order_by(Rack.room_id.asc(), Rack.row_no.asc(), Rack.col_no.asc()).all()
        return jsonify({"items": [svc.build_rack_summary(session, rack) for rack in racks]})
    except svc.DataCenterError as e:
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/racks", methods=["POST"])
@login_required
@role_required("admin")
def create_rack():
    session = _get_session()
    try:
        data = request.get_json() or {}
        room_id = _int_field(data, "room_id", label="所属机房")
        if not room_id:
            raise svc.DataCenterError("所属机房不能为空", "INVALID", 400)
        room = session.query(Room).filter(Room.id == room_id).first()
        if not room:
            raise svc.DataCenterError("机房不存在", "ROOM_NOT_FOUND", 404)
        if room.status != "active":
            raise svc.DataCenterError("机房已停用，不能新建机柜", "ROOM_DISABLED", 400)

        name = (data.get("name") or "").strip()
        if not name:
            raise svc.DataCenterError("机柜编号不能为空", "INVALID", 400)
        u_capacity = _int_field(data, "u_capacity", 42, 1, 60, "总U数")
        row_no = _int_field(data, "row_no", 1, 1, room.rows, "行号")
        col_no = _int_field(data, "col_no", 1, 1, room.cols, "列号")
        status = data.get("status") or "active"
        if status not in RACK_STATUS:
            raise svc.DataCenterError("机柜状态不合法", "INVALID", 400)

        if session.query(Rack).filter(
            Rack.room_id == room.id, Rack.row_no == row_no, Rack.col_no == col_no
        ).first():
            raise svc.DataCenterError("该位置已有柜", "RACK_POSITION_EXISTS", 409)

        rack = Rack(
            room_id=room.id, org_id=room.org_id, name=name,
            u_capacity=u_capacity, row_no=row_no, col_no=col_no,
            width_mm=_int_field(data, "width_mm", None, 1, 3000, "宽度"),
            depth_mm=_int_field(data, "depth_mm", None, 1, 3000, "深度"),
            power_capacity_kw=data.get("power_capacity_kw"),
            status=status,
            description=data.get("description"),
        )
        session.add(rack)
        session.commit()
        return jsonify({"message": "机柜创建成功", "rack": svc.build_rack_summary(session, rack)}), 201
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    except IntegrityError:
        session.rollback()
        return jsonify({"error": "机柜编号或位置已存在", "code": "RACK_EXISTS"}), 409
    finally:
        session.close()


@datacenter_bp.route("/racks/<int:rack_id>", methods=["PUT"])
@login_required
@role_required("admin")
def update_rack(rack_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        room = session.query(Room).filter(Room.id == rack.room_id).first()
        if not room:
            raise svc.DataCenterError("机柜所属机房不存在", "ROOM_NOT_FOUND", 404)
        data = request.get_json() or {}

        if "room_id" in data and int(data["room_id"]) != rack.room_id:
            raise svc.DataCenterError("一期暂不支持机柜跨机房移动", "INVALID", 400)

        if "name" in data:
            name = (data.get("name") or "").strip()
            if not name:
                raise svc.DataCenterError("机柜编号不能为空", "INVALID", 400)
            rack.name = name

        new_capacity = _int_field(data, "u_capacity", rack.u_capacity, 1, 60, "总U数")
        if new_capacity < rack.u_capacity:
            placed = session.query(Asset).filter(
                Asset.rack_id == rack.id, Asset.rack_u_start.isnot(None)
            ).all()
            max_end = max(
                (int(a.rack_u_start) + int(a.rack_u_height or 1) - 1 for a in placed),
                default=0,
            )
            if new_capacity < max_end:
                raise svc.DataCenterError(
                    f"已有设备占用到 U{max_end}，总U数不能小于该值",
                    "U_CAPACITY_CONFLICT", 400,
                )
        rack.u_capacity = new_capacity

        new_row = _int_field(data, "row_no", rack.row_no, 1, room.rows, "行号")
        new_col = _int_field(data, "col_no", rack.col_no, 1, room.cols, "列号")
        if new_row != rack.row_no or new_col != rack.col_no:
            exists = session.query(Rack).filter(
                Rack.room_id == rack.room_id,
                Rack.id != rack.id,
                Rack.row_no == new_row,
                Rack.col_no == new_col,
            ).first()
            if exists:
                raise svc.DataCenterError("该位置已有柜", "RACK_POSITION_EXISTS", 409)
        rack.row_no = new_row
        rack.col_no = new_col

        for field in ("width_mm", "depth_mm", "power_capacity_kw", "description"):
            if field in data:
                setattr(rack, field, data.get(field))
        if "status" in data:
            if data["status"] not in RACK_STATUS:
                raise svc.DataCenterError("机柜状态不合法", "INVALID", 400)
            rack.status = data["status"]

        session.commit()
        return jsonify({"message": "机柜更新成功", "rack": svc.build_rack_summary(session, rack)})
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    except IntegrityError:
        session.rollback()
        return jsonify({"error": "机柜编号或位置已存在", "code": "RACK_EXISTS"}), 409
    finally:
        session.close()


@datacenter_bp.route("/racks/<int:rack_id>", methods=["DELETE"])
@login_required
@role_required("admin")
def delete_rack(rack_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        asset_count = session.query(Asset).filter(
            Asset.rack_id == rack.id, Asset.rack_u_start.isnot(None)
        ).count()
        if asset_count:
            raise svc.DataCenterError("机柜下仍有资产，不能删除", "RACK_HAS_ASSETS", 400)
        session.delete(rack)
        session.commit()
        return jsonify({"message": "机柜已删除"})
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/racks/<int:rack_id>", methods=["GET"])
@login_required
def rack_detail(rack_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        scope = svc.get_scope_org_ids(session, _user())
        svc.ensure_rack_in_scope(rack, scope)
        return jsonify(svc.build_rack_detail(session, rack))
    except svc.DataCenterError as e:
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/racks/<int:rack_id>/available-u", methods=["GET"])
@login_required
def available_u(rack_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        scope = svc.get_scope_org_ids(session, _user())
        svc.ensure_rack_in_scope(rack, scope)
        assets = svc.get_rack_assets(session, rack.id)
        return jsonify(svc.calc_usage(rack, assets))
    except svc.DataCenterError as e:
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/racks/<int:rack_id>/placeable-assets", methods=["GET"])
@login_required
def placeable_assets(rack_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        scope = svc.get_scope_org_ids(session, _user())
        svc.ensure_rack_in_scope(rack, scope)
        keyword = request.args.get("keyword")
        return jsonify({"items": svc.list_placeable_assets(session, rack, keyword)})
    except svc.DataCenterError as e:
        return _error(e)
    finally:
        session.close()


# ============================================================
# 上架 / 下架
# ============================================================
@datacenter_bp.route("/racks/<int:rack_id>/assets", methods=["POST"])
@login_required
@role_required("admin")
def place_asset(rack_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        data = request.get_json() or {}
        asset_id = _int_field(data, "asset_id", label="资产")
        if not asset_id:
            raise svc.DataCenterError("资产不能为空", "INVALID", 400)
        asset = session.query(Asset).filter(Asset.id == asset_id).first()
        if not asset:
            raise svc.DataCenterError("资产不存在", "ASSET_NOT_FOUND", 404)

        svc.place_asset(
            session, rack, asset,
            data.get("u_start"), data.get("u_height", 1),
            allow_move=False,
        )
        return jsonify({
            "message": "上架成功",
            "detail": svc.build_rack_detail(session, rack),
        }), 201
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/racks/<int:rack_id>/assets/<int:asset_id>", methods=["PUT"])
@login_required
@role_required("admin")
def move_asset(rack_id, asset_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        asset = session.query(Asset).filter(Asset.id == asset_id).first()
        if not asset:
            raise svc.DataCenterError("资产不存在", "ASSET_NOT_FOUND", 404)
        data = request.get_json() or {}
        svc.place_asset(
            session, rack, asset,
            data.get("u_start"), data.get("u_height", asset.rack_u_height or 1),
            allow_move=True,
        )
        return jsonify({
            "message": "移动成功",
            "detail": svc.build_rack_detail(session, rack),
        })
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    finally:
        session.close()


@datacenter_bp.route("/racks/<int:rack_id>/assets/<int:asset_id>", methods=["DELETE"])
@login_required
@role_required("admin")
def remove_asset(rack_id, asset_id):
    session = _get_session()
    try:
        rack = session.query(Rack).filter(Rack.id == rack_id).first()
        if not rack:
            raise svc.DataCenterError("机柜不存在", "RACK_NOT_FOUND", 404)
        asset = session.query(Asset).filter(Asset.id == asset_id).first()
        if not asset:
            raise svc.DataCenterError("资产不存在", "ASSET_NOT_FOUND", 404)
        svc.unplace_asset(session, rack, asset)
        return jsonify({
            "message": "下架成功",
            "detail": svc.build_rack_detail(session, rack),
        })
    except svc.DataCenterError as e:
        session.rollback()
        return _error(e)
    finally:
        session.close()


# ============================================================
# 概览
# ============================================================
@datacenter_bp.route("/overview", methods=["GET"])
@login_required
def overview():
    session = _get_session()
    try:
        scope = svc.get_scope_org_ids(session, _user())
        room_q = session.query(Room)
        rack_q = session.query(Rack)
        if scope is not None:
            room_q = room_q.filter(Room.org_id.in_(scope))
            rack_q = rack_q.filter(Rack.org_id.in_(scope))
        rooms = room_q.all()
        racks = rack_q.all()
        rack_ids = [r.id for r in racks]
        assets = session.query(Asset).filter(Asset.rack_id.in_(rack_ids)).all() if rack_ids else []
        asset_ids = [a.id for a in assets]
        alert_map = svc.active_alert_stats(session, asset_ids)

        total_u = sum(int(r.u_capacity or 42) for r in racks)
        used_u = sum(int(a.rack_u_height or 1) for a in assets)
        online = sum(1 for a in assets if a.status == "online")
        offline = sum(1 for a in assets if a.status == "offline")
        active_alerts = sum(int((alert_map.get(a.id) or {}).get("active") or 0) for a in assets)
        critical_alerts = sum(int((alert_map.get(a.id) or {}).get("critical") or 0) for a in assets)

        return jsonify({
            "room_count": len(rooms),
            "rack_count": len(racks),
            "asset_count": len(assets),
            "online": online,
            "offline": offline,
            "active_alerts": active_alerts,
            "critical_alerts": critical_alerts,
            "used_u": used_u,
            "total_u": total_u,
        })
    finally:
        session.close()