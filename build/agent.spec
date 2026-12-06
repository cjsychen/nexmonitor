# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller Spec - NexMonitor Agent
打包命令: pyinstaller build/agent.spec
"""
import os
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

# ── Hidden Imports ──
hiddenimports = [
    # Agent 核心
    'nexmonitor.agent.agent_core',
    'nexmonitor.agent.reporter',
    'nexmonitor.agent.buffer',
    # 采集器
    'nexmonitor.agent.collectors',
    'nexmonitor.agent.collectors.ping_collector',
    'nexmonitor.agent.collectors.tcp_collector',
    'nexmonitor.agent.collectors.snmp_collector',
    'nexmonitor.agent.collectors.wmi_collector',
    'nexmonitor.agent.collectors.http_collector',
    # 公共模块
    'nexmonitor.common',
    'nexmonitor.common.utils',
    'nexmonitor.common.signature',
    # 托盘
    'nexmonitor.tray',
    'nexmonitor.tray.tray_base',
    'nexmonitor.tray.config_window',
    # 第三方
    'psutil',
    'requests',
    'pysnmp',
    'pysnmp.hlapi',
    'wmi',
    'win32api',
    'win32security',
    'win32con',
    'win32com',
    'win32com.client',
    'pythoncom',
    'PyJWT',
    'bcrypt',
    'loguru',
    'python_dotenv',
    'pystray',
    'PIL',
    # Agent 使用的加密
    'pycryptodome',
    'Crypto',
    'Crypto.Cipher',
    'Crypto.Cipher.AES',
]

# ── 数据文件 ──
datas = []

# ── 托盘主窗口图标 ──
agent_icon = ROOT / 'build' / 'icons' / 'agent.ico'
if agent_icon.exists():
    datas.append((str(agent_icon), 'icons'))

# ── 配置文件（运行时自动创建，不打包进 EXE） ──
# config/ 目录下的 .json 文件由托盘程序在首次运行时自动生成
# agent_config*.json 不打包 —— targets 必须从服务端下发，避免本地残留旧配置导致错误采集

a = Analysis(
    [str(ROOT / 'nexmonitor' / 'tray' / 'agent_tray.py')],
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
        'flask',
        'flask_socketio',
        'flask_cors',
        'werkzeug',
        'jinja2',
        'sqlalchemy',
        'apscheduler',
        'eventlet',
        'gunicorn',
        'celery',
        'redis',
        'gevent',
        'pandas',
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
    name='NexMonitor_Agent',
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
    icon=str(ROOT / 'build' / 'icons' / 'agent.ico'),
)
