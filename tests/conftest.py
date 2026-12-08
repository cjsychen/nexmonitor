import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 确保导入模型时不会连接到项目根目录的正式数据库
os.environ.setdefault("NEXMONITOR_ENV", "testing")
os.environ.setdefault("NEXMONITOR_DB_URL", "sqlite:///:memory:")


@pytest.fixture()
def db(tmp_path):
    """独立 SQLite 测试库：一个组织 + 一个机房 + 一个 42U 机柜"""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from nexmonitor.server.models import Base, Organization, Room, Rack

    engine = create_engine(f"sqlite:///{tmp_path / 'datacenter_test.db'}", future=True)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, future=True)()

    org = Organization(name="测试组织", org_type="factory", status="active")
    session.add(org)
    session.flush()

    room = Room(org_id=org.id, name="一号机房", rows=2, cols=2)
    session.add(room)
    session.flush()

    rack = Rack(
        room_id=room.id, org_id=org.id, name="A01",
        u_capacity=42, row_no=1, col_no=1,
    )
    session.add(rack)
    session.commit()

    yield types.SimpleNamespace(
        session=session, org=org, room=room, rack=rack, engine=engine,
    )

    session.close()
    engine.dispose()