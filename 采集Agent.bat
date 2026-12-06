@echo off
chcp 65001 >nul
title 采集Agent
cd /d "%~dp0"

echo ==============================
echo   NexMonitor Agent 启动
echo ==============================
echo   [1] 命令行模式 (run_agent.py)
echo   [2] 托盘模式 (系统托盘GUI)
echo   [3] EXE模式 (NexMonitor_Agent.exe)
echo ==============================
set /p choice= 请选择 [1/2/3]: 

if "%choice%"=="1" (
    echo 启动命令行模式...
    start "" python run_agent.py --server http://127.0.0.1:5000 --key 5ffb805c-a9c8-47
)
if "%choice%"=="2" (
    echo 启动托盘模式...
    start "" python -m nexmonitor.tray.agent_tray
)
if "%choice%"=="3" (
    if exist "dist\NexMonitor_Agent.exe" (
        echo 启动 EXE 模式...
        start "" "dist\NexMonitor_Agent.exe"
    ) else (
        echo [错误] dist\NexMonitor_Agent.exe 不存在，请先运行: python build\build_exe.py
        pause
    )
)
pause
