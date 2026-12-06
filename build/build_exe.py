"""
NexMonitor 一键打包脚本
生成 NexMonitor_Server.exe 和 NexMonitor_Agent.exe 到 dist/ 目录
"""
import os
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build_exe(spec_file: str, name: str):
    """运行 PyInstaller 打包"""
    spec_path = ROOT / spec_file
    if not spec_path.exists():
        print(f"[ERROR] spec 文件不存在: {spec_path}")
        return False

    print(f"\n{'='*60}")
    print(f"  打包 {name}")
    print(f"{'='*60}")

    import subprocess
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--clean",
        "--noconfirm",
        str(spec_path),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build" / "temp"),
    ]
    result = subprocess.run(cmd, cwd=str(ROOT))
    return result.returncode == 0


def preflight():
    """打包前检查关键资源"""
    index = ROOT / "nexmonitor" / "server" / "static" / "index.html"
    if not index.exists():
        print("[WARN] 未找到前端静态文件 nexmonitor/server/static/index.html")
        print("       请先执行: cd web && npm run build，再打包服务端")
    else:
        print("[OK] 前端静态文件已就绪")


def main():
    print("=" * 60)
    print("  NexMonitor EXE 打包工具")
    print("=" * 60)

    preflight()

    # 清理旧构建
    dist_dir = ROOT / "dist"
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    temp_dir = ROOT / "build" / "temp"
    if temp_dir.exists():
        shutil.rmtree(temp_dir)

    os.makedirs(dist_dir, exist_ok=True)

    # 打包服务端
    ok1 = build_exe("build/server.spec", "NexMonitor_Server.exe")
    # 打包 Agent
    ok2 = build_exe("build/agent.spec", "NexMonitor_Agent.exe")

    # 校验产物是否真实生成
    ok1 = ok1 and (dist_dir / "NexMonitor_Server.exe").exists()
    ok2 = ok2 and (dist_dir / "NexMonitor_Agent.exe").exists()

    # 清理临时文件
    import glob
    for pattern in ["*.spec", "*.pyc"]:
        for f in ROOT.glob(pattern):
            if f.name not in ("server.spec", "agent.spec"):
                f.unlink(missing_ok=True)

    print("\n" + "=" * 60)
    if ok1 and ok2:
        print("  [OK] Build complete!")
        print(f"  Output: {dist_dir}")
        for exe in dist_dir.glob("*.exe"):
            size_mb = exe.stat().st_size / (1024 * 1024)
            print(f"    {exe.name}  ({size_mb:.1f} MB)")
    else:
        if ok1:
            print("  [OK] NexMonitor_Server.exe built successfully")
        else:
            print("  [FAIL] NexMonitor_Server.exe build failed")
        if ok2:
            print("  [OK] NexMonitor_Agent.exe built successfully")
        else:
            print("  [FAIL] NexMonitor_Agent.exe build failed")
    print("=" * 60)


if __name__ == "__main__":
    main()
