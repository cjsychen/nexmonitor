# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller Spec - NexMonitor 服务端
打包命令: pyinstaller build/server.spec
"""
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

# ── Hidden Imports ──
# Flask + SocketIO + Eventlet 运行时依赖
hiddenimports = [
    # Flask
    'flask',
    'flask_socketio',
    'flask_cors',
    'werkzeug',
    'jinja2',
    'markupsafe',
    # SocketIO / EngineIO (threading mode)
    'socketio',
    'engineio',
    'engineio.async_drivers.threading',
    # Eventlet
    'eventlet',
    'eventlet.hubs.epolls',
    'eventlet.hubs.kqueue',
    'eventlet.hubs.selects',
    'eventlet.green',
    'eventlet.green.ssl',
    'eventlet.green.os',
    'eventlet.green.socket',
    'eventlet.green.threading',
    'eventlet.green.time',
    'eventlet.greenio',
    'eventlet.queue',
    'eventlet.semaphore',
    'eventlet.timeout',
    'dns',
    'dns.rdtypes',
    'dns.rdtypes.ANY',
    'dns.rdtypes.IN',
    # SQLAlchemy
    'sqlalchemy',
    'sqlalchemy.sql.default_comparator',
    'sqlalchemy.ext.declarative',
    # APScheduler
    'apscheduler',
    'apscheduler.schedulers.background',
    'apscheduler.triggers.interval',
    'apscheduler.executors.pool',
    # API 蓝图
    'nexmonitor.server.api.assets',
    'nexmonitor.server.api.alerts',
    'nexmonitor.server.api.agents',
    'nexmonitor.server.api.topology',
    'nexmonitor.server.api.dashboard',
    'nexmonitor.server.api.auth',
    'nexmonitor.server.api.users',
    'nexmonitor.server.api.system',
    # 告警服务
    'nexmonitor.server.services.alert_service',
    'nexmonitor.server.services.notification_service',
    # WebSocket
    'nexmonitor.server.websocket.events',
    # 调度器
    'nexmonitor.server.scheduler',
    # 数据库模型
    'nexmonitor.server.models',
    # 公共模块
    'nexmonitor.common',
    'nexmonitor.common.utils',
    'nexmonitor.common.signature',
    # 托盘
    'nexmonitor.tray',
    'nexmonitor.tray.tray_base',
    'nexmonitor.tray.config_window',
    # 加密
    'PyJWT',
    'bcrypt',
    # Excel 导出
    'openpyxl',
    # 其他
    'loguru',
    'python_dotenv',
    'pystray',
    'PIL',
]

# ── 前端静态文件 ──
static_dir = ROOT / 'nexmonitor' / 'server' / 'static'
datas = []
if static_dir.exists():
    datas.append((str(static_dir), 'nexmonitor/server/static'))

# ── 托盘主窗口图标 ──
server_icon = ROOT / 'build' / 'icons' / 'server.ico'
if server_icon.exists():
    datas.append((str(server_icon), 'icons'))

# ── 配置文件（运行时自动创建，不打包进 EXE） ──
# config/ 目录下的 .json 文件由托盘程序在首次运行时自动生成

# ── Agent 配置模板 ──
for f in ROOT.glob('agent_config*.json'):
    datas.append((str(f), '.'))

a = Analysis(
    [str(ROOT / 'nexmonitor' / 'tray' / 'server_tray.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter.test',
        'unittest',
        'test',
        'pytest',
        'setuptools',
        'pip',
        'wheel',
        'gevent',
        'gunicorn',
        'celery',
        'redis',
        'pysnmp',
        'wmi',
        'pywin32',
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='NexMonitor_Server',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # 不显示 DOS 窗口
    disable_windowed_traceback=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / 'build' / 'icons' / 'server.ico'),
)
