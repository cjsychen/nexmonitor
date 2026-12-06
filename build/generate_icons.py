"""
生成 NexMonitor 应用图标 (.ico)
- server.ico : 深绿色圆角方形（服务器/监控）
- agent.ico  : 绿色六边形（网络节点/探针）
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent / "icons"


def create_icon_ico(color: str, style: str, out_path: Path, size: int = 256):
    """绘制图标并保存为多尺寸 .ico"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    m = 10
    accent = "#F0F0F0"
    accent_width = max(2, size // 64)

    if style == "server":
        # 圆角方形 + 横条 (服务器/监控)
        draw.rounded_rectangle(
            [m, m, size - m, size - m],
            radius=size // 7,
            fill=color,
            outline=accent,
            width=accent_width,
        )
        bar_left = m + int(size * 0.14)
        bar_right = size - m - int(size * 0.14)
        for i in range(3):
            by = size // 2 - int(size * 0.075) + i * int(size * 0.10)
            draw.rounded_rectangle(
                [bar_left, by, bar_right, by + max(2, size // 32)],
                radius=2,
                fill=accent,
            )
    else:
        # 六边形 + 中心圆 (Agent 探针)
        cx, cy = size / 2, size / 2
        r = size / 2 - m - 2
        pts = []
        for i in range(6):
            a = math.pi / 6 + i * math.pi / 3
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        draw.polygon(pts, fill=color, outline=accent, width=accent_width)
        dot_r = int(size * 0.10)
        draw.ellipse(
            [cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r],
            fill=accent,
        )

    # 生成多尺寸 .ico (16~256)
    icon_sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    resized = []
    for w, h in icon_sizes:
        resized.append(img.resize((w, h), Image.LANCZOS))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    resized[0].save(
        str(out_path),
        format="ICO",
        sizes=[(iw, ih) for iw, ih in icon_sizes],
        append_images=resized[1:],
    )
    print(f"  OK {out_path.name}  ({', '.join(f'{w}x{h}' for w, h in icon_sizes)})")


if __name__ == "__main__":
    create_icon_ico("#1B9E4B", "server", OUT_DIR / "server.ico")   # 深绿色
    create_icon_ico("#00C853", "agent", OUT_DIR / "agent.ico")     # 绿色
    print("Icons generated successfully")
