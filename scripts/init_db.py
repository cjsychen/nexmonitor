"""
数据库初始化脚本
用法: python scripts/init_db.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nexmonitor.server.models import init_db, Base, get_session_factory, User, Organization
from config.settings import get_config
import bcrypt
from loguru import logger

config = get_config()


def setup_database():
    """初始化数据库表结构并创建基础数据"""
    logger.info("初始化数据库...")
    engine = init_db()
    logger.info(f"数据库表结构创建完成: {engine.url}")

    session = get_session_factory()()

    # ── 创建默认组织 ──
    orgs_data = [
        {"name": "集团总部", "org_type": "group", "location": "总部大楼", "contact": "IT运维部"},
        {"name": "工厂A", "org_type": "factory", "location": "工业园区A", "contact": "工厂A IT"},
        {"name": "工厂B", "org_type": "factory", "location": "工业园区B", "contact": "工厂B IT"},
        {"name": "工厂C", "org_type": "factory", "location": "工业园区C", "contact": "工厂C IT"},
    ]

    org_map = {}
    for org_data in orgs_data:
        existing = session.query(Organization).filter(Organization.name == org_data["name"]).first()
        if not existing:
            org = Organization(**org_data)
            session.add(org)
            session.flush()
            org_map[org.name] = org.id
            logger.info(f"  创建组织: {org.name}")
        else:
            org_map[existing.name] = existing.id
            logger.info(f"  组织已存在: {existing.name}")

    # 设置父组织关系（工厂归属集团总部）
    group_id = org_map.get("集团总部")
    if group_id:
        for factory_name in ["工厂A", "工厂B", "工厂C"]:
            f_id = org_map.get(factory_name)
            if f_id:
                fac = session.query(Organization).filter(Organization.id == f_id).first()
                if fac and fac.parent_id is None:
                    fac.parent_id = group_id

    # ── 创建默认管理员（默认密码强制首次登录改密） ──
    def _is_default_password(pwd_hash: str) -> bool:
        try:
            return bcrypt.checkpw("admin123".encode(), pwd_hash.encode())
        except Exception:
            return False

    admin = session.query(User).filter(User.username == "admin").first()
    if not admin:
        admin = User(
            username="admin",
            password_hash=bcrypt.hashpw("admin123".encode(), bcrypt.gensalt()).decode(),
            display_name="系统管理员",
            role="admin",
            email="admin@nexmonitor.local",
            must_change_password=True,
        )
        session.add(admin)
        logger.info("  创建管理员账户: admin / admin123（首次登录需修改密码）")
    else:
        if _is_default_password(admin.password_hash) and not admin.must_change_password:
            admin.must_change_password = True
            logger.info("  管理员仍使用默认密码，已标记为首次登录需改密")
        logger.info("  管理员账户已存在")

    session.commit()
    session.close()
    logger.info("数据库初始化完成!")


if __name__ == "__main__":
    setup_database()
