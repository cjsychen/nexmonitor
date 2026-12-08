import datetime

import pytest

from nexmonitor.server.models import (
    Organization, Room, Asset, MetricSnapshot, AlertEvent,
)
from nexmonitor.server.services import datacenter_service as svc


def make_asset(session, org, name="测试服务器", ip="10.0.0.1", status="online"):
    asset = Asset(
        org_id=org.id, name=name, ip_address=ip,
        asset_type="server", status=status,
    )
    session.add(asset)
    session.commit()
    return asset


def test_place_asset_and_usage(db):
    asset = make_asset(db.session, db.org)

    svc.place_asset(db.session, db.rack, asset, 10, 2)

    assert asset.rack_id == db.rack.id
    assert asset.rack_u_start == 10
    assert asset.rack_u_height == 2

    usage = svc.calc_usage(db.rack, svc.get_rack_assets(db.session, db.rack.id))
    assert usage["used_u"] == 2
    assert usage["free_u"] == 40
    assert usage["usage_percent"] == 4.8
    assert usage["free_ranges"] == [
        {"start": 1, "end": 9},
        {"start": 12, "end": 42},
    ]


def test_overlap_is_rejected(db):
    first = make_asset(db.session, db.org, "数据库服务器", "10.0.0.11")
    second = make_asset(db.session, db.org, "应用服务器", "10.0.0.12")
    svc.place_asset(db.session, db.rack, first, 10, 2)

    with pytest.raises(svc.DataCenterError) as exc:
        svc.place_asset(db.session, db.rack, second, 11, 1)

    assert exc.value.code == "U_CONFLICT"
    assert "数据库服务器" in exc.value.message
    assert second.rack_id is None


@pytest.mark.parametrize(
    "u_start,u_height,error_code",
    [
        (42, 2, "U_OUT_OF_RANGE"),
        (0, 1, "U_OUT_OF_RANGE"),
        (10, 0, "U_INVALID"),
        (10, -1, "U_INVALID"),
    ],
)
def test_invalid_u_range_is_rejected(db, u_start, u_height, error_code):
    asset = make_asset(db.session, db.org)
    with pytest.raises(svc.DataCenterError) as exc:
        svc.place_asset(db.session, db.rack, asset, u_start, u_height)
    assert exc.value.code == error_code


def test_org_mismatch_is_rejected(db):
    other_org = Organization(name="其他组织", org_type="factory", status="active")
    db.session.add(other_org)
    db.session.commit()
    asset = make_asset(db.session, other_org)

    with pytest.raises(svc.DataCenterError) as exc:
        svc.place_asset(db.session, db.rack, asset, 10, 1)
    assert exc.value.code == "ORG_MISMATCH"


def test_disabled_rack_rejects_placement(db):
    db.rack.status = "disabled"
    db.session.commit()
    asset = make_asset(db.session, db.org)

    with pytest.raises(svc.DataCenterError) as exc:
        svc.place_asset(db.session, db.rack, asset, 10, 1)
    assert exc.value.code == "RACK_DISABLED"


def test_move_asset_excludes_itself(db):
    asset = make_asset(db.session, db.org)
    svc.place_asset(db.session, db.rack, asset, 10, 2)

    # 原位置调整不应把自己判定为冲突
    svc.place_asset(db.session, db.rack, asset, 10, 2, allow_move=True)
    assert asset.rack_u_start == 10

    svc.place_asset(db.session, db.rack, asset, 20, 1, allow_move=True)
    assert asset.rack_u_start == 20
    assert asset.rack_u_height == 1

    usage = svc.calc_usage(db.rack, svc.get_rack_assets(db.session, db.rack.id))
    assert usage["used_u"] == 1


def test_unplace_releases_u(db):
    asset = make_asset(db.session, db.org)
    svc.place_asset(db.session, db.rack, asset, 10, 2)

    svc.unplace_asset(db.session, db.rack, asset)

    assert asset.rack_id is None
    assert asset.rack_u_start is None
    assert asset.rack_u_height == 1
    usage = svc.calc_usage(db.rack, svc.get_rack_assets(db.session, db.rack.id))
    assert usage["used_u"] == 0
    assert usage["free_ranges"] == [{"start": 1, "end": 42}]


def test_placeable_assets_excludes_placed(db):
    placed = make_asset(db.session, db.org, "已上架", "10.0.0.21")
    free = make_asset(db.session, db.org, "待上架", "10.0.0.22")
    svc.place_asset(db.session, db.rack, placed, 10, 1)

    items = svc.list_placeable_assets(db.session, db.rack)
    ids = {item["id"] for item in items}

    assert free.id in ids
    assert placed.id not in ids

    filtered = svc.list_placeable_assets(db.session, db.rack, keyword="待上架")
    assert [item["id"] for item in filtered] == [free.id]


def test_rack_detail_aggregates_metrics_and_alerts(db):
    asset = make_asset(db.session, db.org, "核心交换机", "10.0.0.31", status="online")
    svc.place_asset(db.session, db.rack, asset, 10, 2)

    db.session.add(MetricSnapshot(
        asset_id=asset.id,
        check_type="agent",
        cpu_percent=55.5,
        mem_percent=61.2,
        disk_percent=70.0,
        collected_at=datetime.datetime.now(),
    ))
    db.session.add_all([
        AlertEvent(
            asset_id=asset.id, severity="warning", title="CPU 使用率过高",
            status="triggered",
        ),
        AlertEvent(
            asset_id=asset.id, severity="critical", title="历史告警",
            status="resolved",
        ),
    ])
    db.session.commit()

    detail = svc.build_rack_detail(db.session, db.rack)

    assert detail["usage"]["used_u"] == 2
    assert detail["summary"]["online"] == 1
    assert detail["summary"]["active_alerts"] == 1
    assert detail["summary"]["critical_alerts"] == 0
    assert len(detail["slots"]) == 42

    item = next(a for a in detail["assets"] if a["id"] == asset.id)
    assert item["latest"]["cpu_percent"] == 55.5
    assert item["latest"]["mem_percent"] == 61.2
    assert item["alerts"]["active"] == 1
    assert item["alerts"]["warning"] == 1
    assert item["alerts"]["max_severity"] == "warning"


def test_room_summary_and_layout(db):
    asset = make_asset(db.session, db.org)
    svc.place_asset(db.session, db.rack, asset, 10, 2)

    summary = svc.build_room_summary(db.session, db.room)
    assert summary["rack_count"] == 1
    assert summary["used_u"] == 2
    assert summary["total_u"] == 42
    assert summary["online"] == 1

    layout = svc.build_room_layout(db.session, db.room)
    assert layout["room"]["rows"] == 2
    assert len(layout["racks"]) == 1
    assert layout["racks"][0]["row_no"] == 1
    assert layout["racks"][0]["usage"]["used_u"] == 2


def test_org_scope_recurses_and_blocks_out_of_scope(db):
    child = Organization(
        name="子工厂", org_type="factory", parent_id=db.org.id, status="active",
    )
    db.session.add(child)
    db.session.flush()
    grandchild = Organization(
        name="子部门", org_type="department", parent_id=child.id, status="active",
    )
    db.session.add(grandchild)
    db.session.commit()

    assert svc.get_scope_org_ids(
        db.session, {"role": "admin", "org_id": db.org.id}
    ) is None
    assert svc.get_scope_org_ids(
        db.session, {"role": "operator", "org_id": db.org.id}
    ) == {db.org.id, child.id, grandchild.id}
    assert svc.get_scope_org_ids(
        db.session, {"role": "viewer", "org_id": child.id}
    ) == {child.id, grandchild.id}
    assert svc.get_scope_org_ids(
        db.session, {"role": "operator", "org_id": 99999}
    ) == {99999}

    child_room = Room(org_id=child.id, name="子工厂机房", rows=1, cols=1)
    db.session.add(child_room)
    db.session.commit()

    with pytest.raises(svc.DataCenterError) as exc:
        svc.ensure_room_in_scope(child_room, {db.org.id})
    assert exc.value.status == 403

    # 包含子组织时允许访问
    svc.ensure_room_in_scope(child_room, {db.org.id, child.id})