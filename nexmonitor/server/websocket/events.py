"""
WebSocket 实时事件处理
"""
from flask import request
from flask_socketio import emit, join_room, leave_room
from nexmonitor.server.app import socketio
from loguru import logger

# 已连接客户端统计
connected_clients = {}


@socketio.on("connect")
def handle_connect():
    """客户端连接"""
    sid = request.sid
    connected_clients[sid] = {"connected_at": __import__("datetime").datetime.now()}
    logger.info(f"[WebSocket] Client connected: {sid}, total: {len(connected_clients)}")
    emit("welcome", {"message": "已连接到NexMonitor实时服务", "client_count": len(connected_clients)})


@socketio.on("disconnect")
def handle_disconnect():
    """客户端断开"""
    sid = request.sid
    connected_clients.pop(sid, None)
    logger.info(f"[WebSocket] Client disconnected: {sid}, total: {len(connected_clients)}")


@socketio.on("join_room")
def handle_join_room(data):
    """加入房间"""
    room = data.get("room", "")
    if room:
        join_room(room)
        emit("joined", {"room": room, "message": f"已加入房间: {room}"})
        logger.info(f"[WebSocket] {request.sid} joined room: {room}")


@socketio.on("leave_room")
def handle_leave_room(data):
    """离开房间"""
    room = data.get("room", "")
    if room:
        leave_room(room)
        emit("left", {"room": room})
        logger.info(f"[WebSocket] {request.sid} left room: {room}")


# ── 服务端主动推送事件 ──

def push_alert(alert_event: dict):
    """推送告警事件"""
    try:
        data = {
            "type": "alert",
            "event": alert_event,
            "severity": alert_event.get("severity", "warning"),
        }
        socketio.emit("alert_notification", data)
        logger.info(f"[Alert Push] {alert_event.get('title', '')}")
    except Exception as e:
        logger.warning(f"[Alert Push] 推送失败(可能WebSocket未初始化): {e}")


def push_metrics_update(updates: list):
    """推送指标更新"""
    socketio.emit("metrics_refresh", {"updates": updates})


def push_agent_status(agent_key: str, status: str):
    """推送Agent状态变更"""
    socketio.emit("agent_status_change", {"agent_key": agent_key, "status": status})


def push_asset_status_change(asset_id: int, old_status: str, new_status: str):
    """推送资产状态变更"""
    socketio.emit("asset_status_change", {
        "asset_id": asset_id,
        "old_status": old_status,
        "new_status": new_status,
    })


def get_client_count() -> int:
    """获取当前连接的客户端数量"""
    return len(connected_clients)
