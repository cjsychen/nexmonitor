"""
注册 Agent 到数据库
用法: python scripts/register_agent.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nexmonitor.server.models import get_session_factory, AgentRegistry
from loguru import logger
import datetime

session = get_session_factory()()

agent_key = "jk12345601"
existing = session.query(AgentRegistry).filter(AgentRegistry.agent_key == agent_key).first()
if existing:
    logger.info(f"Agent {agent_key} 已存在，跳过注册")
else:
    agent = AgentRegistry(
        org_id=1,
        agent_key=agent_key,
        hostname="DESKTOP-P110SG4",
        ip_address="172.17.10.250",
        version="1.0.0",
        status="offline",
    )
    session.add(agent)
    session.commit()
    logger.info(f"Agent {agent_key} 注册成功!")

session.close()
