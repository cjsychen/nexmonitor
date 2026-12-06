@echo off
chcp 65001 >nul
title 后台服务
cd /d "%~dp0"

echo ==============================
echo   NexMonitor 服务端启动
echo ==============================
echo   [1] 命令行模式 (run_server.py)
echo   [2] 托盘模式 (系统托盘GUI)
echo   [3] EXE模式 (NexMonitor_Server.exe)
echo ==============================
set /p choice= 请选择 [1/2/3]: 

if "%choice%"=="1" (
    echo 启动命令行模式...
    start "" python run_server.py run
)
if "%choice%"=="2" (
    echo 启动托盘模式...
    start "" python -m nexmonitor.tray.server_tray
)
if "%choice%"=="3" (
    if exist "dist\NexMonitor_Server.exe" (
        echo 启动 EXE 模式...
        start "" "dist\NexMonitor_Server.exe"
    ) else (
        echo [错误] dist\NexMonitor_Server.exe 不存在，请先运行: python build\build_exe.py
        pause
    )
)
pause
