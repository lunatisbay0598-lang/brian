#!/usr/bin/env python3
"""
月牙灣民宿 宣傳短片生成器
用法：python3 video_generator.py [--type promo|rooms|features] [--fps 30]
輸出：output/yueyawan_<type>.mp4
"""

import argparse
import json
import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ── 路徑設定 ──────────────────────────────────────────────
BASE_DIR   = os.path.join(os.path.dirname(__file__), "..")
DATA_DIR   = os.path.join(BASE_DIR, "data")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ── 影片參數 ──────────────────────────────────────────────
WIDTH, HEIGHT  = 1080, 1920
FPS            = 30
SLIDE_SEC      = 4
TRANSITION_SEC = 0.6

# ── 顏色主題 ──────────────────────────────────────────────
C = {
    "abyss":   (4,   18,  38),
    "deep":    (8,   48,  80),
    "ocean":   (0,   88,  130),
    "mid":     (0,   140, 180),
    "teal":    (0,   195, 215),
    "surface": (30,  220, 240),
    "white":   (255, 255, 255),
    "cream":   (255, 245, 220),
    "gold":    (255, 200,  55),
    "coral_r": (255, 107,  74),
    "coffee":  (110,  68,  28),
    "purple":  ( 85,  45, 135),
    "turtle_body":   (38,  80,  48),
    "turtle_shell":  (50,  105, 60),
    "turtle_scute":  (28,  60,  35),
    "sand":    (200, 175, 120),
    "reef":    (180,  80,  60),
}

# ── 字型 ─────────────────────────────────────────────────
_FONT_PATHS = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode MS.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in _FONT_PATHS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


# ════════════════════════════════════════════════════════
#  海洋場景繪製工具
# ════════════════════════════════════════════════════════

def _composite(base: Image.Image, overlay: Image.Image) -> None:
    """將 RGBA overlay 合成到 RGB base（in-place）"""
    rgba_base = base.convert("RGBA")
    rgba_base = Image.alpha_composite(rgba_base, overlay)
    base.paste(rgba_base.convert("RGB"))


def rotated_pts(cx: float, cy: float, rx: float, ry: float,
                angle_deg: float, n: int = 28) -> list[tuple]:
    """旋轉橢圓的多邊形頂點（用於繪製海龜鰭肢）"""
    a = math.radians(angle_deg)
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        lx = rx * math.cos(t)
        ly = ry * math.sin(t)
        pts.append((
            cx + lx * math.cos(a) - ly * math.sin(a),
            cy + lx * math.sin(a) + ly * math.cos(a),
        ))
    return pts


def ocean_bg(img: Image.Image,
             top: tuple = None, bottom: tuple = None) -> None:
    """多層海底漸層背景"""
    top    = top    or C["abyss"]
    bottom = bottom or C["mid"]
    draw = ImageDraw.Draw(img)
    for y in range(HEIGHT):
        t = y / HEIGHT
        # 非線性深度感（上深下淺）
        t2 = t ** 0.7
        r = int(top[0] + (bottom[0] - top[0]) * t2)
        g = int(top[1] + (bottom[1] - top[1]) * t2)
        b = int(top[2] + (bottom[2] - top[2]) * t2)
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b))


def add_light_rays(img: Image.Image, count: int = 6,
                   seed: int = 0) -> None:
    """陽光穿透水面的光柱效果"""
    rng = random.Random(seed)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for _ in range(count):
        # 光柱從頂部射入，底部擴散
        top_x  = rng.randint(100, WIDTH - 100)
        spread = rng.randint(200, 500)
        alpha  = rng.randint(18, 38)
        h_end  = rng.randint(HEIGHT // 2, HEIGHT * 3 // 4)
        pts = [
            (top_x - 30, 0),
            (top_x + 30, 0),
            (top_x + spread // 2, h_end),
            (top_x - spread // 2, h_end),
        ]
        draw.polygon(pts, fill=(180, 230, 255, alpha))
    # 輕微模糊讓光柱更自然
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=18))
    _composite(img, overlay)


def add_bubbles(img: Image.Image, count: int = 35, seed: int = 1) -> None:
    """水泡（大小不一的半透明圓）"""
    rng = random.Random(seed)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for _ in range(count):
        x = rng.randint(40, WIDTH - 40)
        y = rng.randint(HEIGHT // 6, HEIGHT - 200)
        r = rng.randint(4, 22)
        alpha = rng.randint(30, 90)
        draw.ellipse([x - r, y - r, x + r, y + r],
                     outline=(200, 240, 255, alpha), width=2)
        # 高光點
        draw.ellipse([x - r//3, y - r//2,
                      x + r//3, y - r//6],
                     fill=(255, 255, 255, alpha // 2))
    _composite(img, overlay)


def add_seaweed(img: Image.Image,
                positions: list[int] = None, seed: int = 2) -> None:
    """底部海草（正弦波曲線）"""
    rng = random.Random(seed)
    positions = positions or [
        100, 200, 320, 480, 600, 750, 880, 980
    ]
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for bx in positions:
        h  = rng.randint(140, 280)
        w  = rng.randint(10, 20)
        freq = rng.uniform(1.5, 3.0)
        phase = rng.uniform(0, math.pi)
        gr = rng.randint(100, 140)
        alpha = rng.randint(120, 180)
        pts = []
        for dy in range(h):
            t = dy / h
            x = bx + int(w * math.sin(freq * math.pi * t + phase))
            y = HEIGHT - 60 - dy
            pts.append((x, y))
        if len(pts) > 1:
            draw.line(pts, fill=(20, gr, 50, alpha), width=rng.randint(4, 8))
    _composite(img, overlay)


def add_coral(img: Image.Image,
              specs: list[dict] = None, seed: int = 3) -> None:
    """珊瑚礁（遞迴分枝）"""
    rng = random.Random(seed)

    def branch(draw, x, y, length, angle, depth, color, alpha):
        if depth == 0 or length < 6:
            return
        ex = x + length * math.sin(math.radians(angle))
        ey = y - length * math.cos(math.radians(angle))
        a = max(0, min(255, alpha))
        draw.line([(x, y), (ex, ey)],
                  fill=(*color, a), width=max(1, depth * 2))
        spread = rng.randint(25, 45)
        branch(draw, ex, ey, length * 0.65, angle - spread, depth - 1, color, alpha - 20)
        branch(draw, ex, ey, length * 0.65, angle + spread, depth - 1, color, alpha - 20)
        if depth > 2:
            branch(draw, ex, ey, length * 0.50, angle, depth - 1, color, alpha - 30)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    default_specs = [
        {"x": 80,  "y": HEIGHT - 80, "len": 90, "angle":  5, "depth": 4, "color": C["reef"]},
        {"x": 180, "y": HEIGHT - 60, "len": 70, "angle": -8, "depth": 3, "color": (160, 60, 80)},
        {"x": 900, "y": HEIGHT - 80, "len": 85, "angle": -5, "depth": 4, "color": C["reef"]},
        {"x": 980, "y": HEIGHT - 55, "len": 60, "angle": 10, "depth": 3, "color": (150, 70, 90)},
        {"x": 540, "y": HEIGHT - 50, "len": 55, "angle":  0, "depth": 3, "color": (130, 80, 50)},
    ]
    for sp in (specs or default_specs):
        branch(draw, sp["x"], sp["y"], sp["len"],
               sp["angle"], sp["depth"], sp["color"], 200)

    _composite(img, overlay)


def add_sand(img: Image.Image) -> None:
    """底部沙地"""
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    # 沙地漸層帶
    for y in range(HEIGHT - 80, HEIGHT):
        t = (y - (HEIGHT - 80)) / 80
        a = int(180 * t)
        r, g, b = C["sand"]
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b, a))
    # 沙紋
    for i in range(8):
        sy = HEIGHT - 60 + i * 8
        draw.arc([100 + i*30, sy - 5, 900 - i*20, sy + 5],
                 start=0, end=180,
                 fill=(180, 155, 100, 60), width=2)
    _composite(img, overlay)


def add_turtle(img: Image.Image, cx: int, cy: int, size: int,
               angle_deg: float = 0, alpha: int = 200) -> None:
    """
    海龜剪影（俯視游泳姿態）
    size = 龜殼半長（像素），angle_deg = 旋轉角度
    """
    R = size
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    body_c  = (*C["turtle_body"],  alpha)
    shell_c = (*C["turtle_shell"], alpha)
    scute_c = (*C["turtle_scute"], min(255, alpha + 30))

    # ── 龜殼主體（橢圓）──
    sw, sh = int(R * 0.68), R
    draw.ellipse([cx - sw, cy - sh, cx + sw, cy + sh], fill=shell_c)

    # ── 龜甲紋（中央脊板＋側板線條）──
    # 中央脊板
    draw.ellipse([cx - sw//5, cy - sh + 10,
                  cx + sw//5, cy + sh - 10], outline=scute_c, width=3)
    # 橫向分割線
    for dy_frac in (-0.35, 0.0, 0.38):
        dy = int(sh * dy_frac)
        half = int(sw * 0.88)
        draw.arc([cx - half, cy + dy - 18, cx + half, cy + dy + 18],
                 start=0, end=180, fill=scute_c, width=3)
        draw.arc([cx - half, cy + dy - 18, cx + half, cy + dy + 18],
                 start=180, end=360, fill=scute_c, width=3)

    # ── 頭部 ──
    hr = int(R * 0.22)
    hcx, hcy = cx, cy - sh - int(R * 0.18)
    # 頸部（梯形）
    draw.polygon([
        (cx - sw//4, cy - sh + 10),
        (cx + sw//4, cy - sh + 10),
        (cx + hr, hcy + hr),
        (cx - hr, hcy + hr),
    ], fill=body_c)
    # 頭橢圓
    draw.ellipse([hcx - hr, hcy - hr, hcx + hr, hcy + hr], fill=body_c)
    # 眼睛
    ey = int(R * 0.08)
    for ex_off in (-int(hr * 0.5), int(hr * 0.5)):
        draw.ellipse([hcx + ex_off - 4, hcy - ey - 4,
                      hcx + ex_off + 4, hcy - ey + 4],
                     fill=(200, 230, 200, alpha))

    # ── 前鰭（大，斜上方展開）──
    for side in (-1, 1):
        fcx = cx + side * int(sw * 0.85)
        fcy = cy - int(sh * 0.28)
        pts = rotated_pts(fcx, fcy, int(R * 0.75), int(R * 0.16),
                          angle_deg=side * (-42))
        draw.polygon(pts, fill=body_c)

    # ── 後鰭（小，斜下方）──
    for side in (-1, 1):
        rcx = cx + side * int(sw * 0.72)
        rcy = cy + int(sh * 0.62)
        pts = rotated_pts(rcx, rcy, int(R * 0.44), int(R * 0.13),
                          angle_deg=side * (-138))
        draw.polygon(pts, fill=body_c)

    # ── 尾巴 ──
    draw.polygon([
        (cx - int(R * 0.08), cy + sh - 8),
        (cx + int(R * 0.08), cy + sh - 8),
        (cx, cy + sh + int(R * 0.22)),
    ], fill=body_c)

    # 旋轉海龜層
    if angle_deg != 0:
        layer = layer.rotate(-angle_deg, center=(cx, cy), resample=Image.BICUBIC)

    _composite(img, layer)


def add_fish_school(img: Image.Image, cx: int, cy: int,
                   count: int = 6, seed: int = 10) -> None:
    """小魚群（三角形）"""
    rng = random.Random(seed)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    colors = [(180, 230, 255, 160), (255, 200, 100, 140), (255, 150, 100, 130)]
    for i in range(count):
        fx = cx + rng.randint(-120, 120)
        fy = cy + rng.randint(-80, 80)
        s  = rng.randint(10, 22)
        col = rng.choice(colors)
        draw.polygon([(fx, fy), (fx - s, fy - s//2), (fx - s, fy + s//2)], fill=col)
    _composite(img, overlay)


# ════════════════════════════════════════════════════════
#  文字工具
# ════════════════════════════════════════════════════════

def centered_text(draw: ImageDraw.Draw, text: str, y: int,
                  font: ImageFont.FreeTypeFont, color: tuple,
                  shadow_offset: int = 4) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    x = (WIDTH - w) // 2
    if shadow_offset:
        shadow = tuple(max(0, c - 90) for c in color[:3])
        draw.text((x + shadow_offset, y + shadow_offset), text, font=font, fill=shadow)
    draw.text((x, y), text, font=font, fill=color)


def wave_strip(img: Image.Image, y_top: int, wave_h: int,
               color: tuple, freq: float = 2.0) -> None:
    draw = ImageDraw.Draw(img)
    pts = [(x, y_top + int(wave_h * 0.35 * math.sin(2 * math.pi * freq * x / WIDTH)))
           for x in range(WIDTH + 1)]
    draw.polygon(pts + [(WIDTH, HEIGHT), (0, HEIGHT)], fill=color)


def pill_tag(draw: ImageDraw.Draw, text: str, x: int, y: int,
             font: ImageFont.FreeTypeFont, bg: tuple, fg: tuple) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    px, py = 24, 14
    w, h = tw + px * 2, th + py * 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=bg)
    draw.text((x + px, y + py), text, font=font, fill=fg)
    return w


# ════════════════════════════════════════════════════════
#  投影片工廠
# ════════════════════════════════════════════════════════

def slide_title() -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT))
    ocean_bg(img, top=C["abyss"], bottom=C["ocean"])
    add_light_rays(img, count=7, seed=0)
    add_bubbles(img, count=40, seed=1)

    # 背景大海龜（半透明）
    add_turtle(img, cx=WIDTH + 60, cy=HEIGHT // 3, size=320,
               angle_deg=-18, alpha=55)
    # 中景小海龜
    add_turtle(img, cx=150, cy=HEIGHT * 2 // 3 - 100, size=110,
               angle_deg=12, alpha=90)

    add_fish_school(img, cx=800, cy=500, count=8, seed=5)
    add_seaweed(img, seed=2)
    add_coral(img, seed=3)
    add_sand(img)

    # 半透明遮罩讓文字更好讀
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rectangle([0, HEIGHT // 3, WIDTH, HEIGHT * 3 // 4], fill=(0, 0, 0, 80))
    _composite(img, overlay)

    draw = ImageDraw.Draw(img)
    centered_text(draw, "月牙灣民宿",          HEIGHT // 2 - 130, _font(110), C["white"])
    centered_text(draw, "Crescent Bay Hostel", HEIGHT // 2 +  10, _font(46),  C["teal"],  shadow_offset=2)
    centered_text(draw, "島嶼上最有溫度的家 ✨", HEIGHT // 2 +  90, _font(50),  C["gold"])

    tags = ["🐢 看海龜", "☕ 精品咖啡", "📸 秘境打卡"]
    tag_font = _font(40)
    total_w = sum(draw.textbbox((0, 0), t, font=tag_font)[2] + 70 for t in tags)
    sx = (WIDTH - total_w) // 2
    ty = HEIGHT * 2 // 3 + 20
    for t in tags:
        tw = draw.textbbox((0, 0), t, font=tag_font)[2]
        pill_tag(draw, t, sx, ty, tag_font, C["ocean"], C["white"])
        sx += tw + 90

    centered_text(draw, "小琉球・屏東縣琉球鄉", HEIGHT - 110, _font(42), C["teal"], shadow_offset=2)
    return img


def slide_room(room: dict) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT))
    ocean_bg(img, top=C["abyss"], bottom=C["deep"])
    add_light_rays(img, count=5, seed=room.get("id", "x").__hash__() & 0xFF)

    # 小海龜角落裝飾
    add_turtle(img, cx=WIDTH - 180, cy=200, size=130, angle_deg=-25, alpha=70)
    add_bubbles(img, count=20, seed=3)
    add_seaweed(img, positions=[60, 160, 880, 1000], seed=5)
    add_coral(img, specs=[
        {"x": 60,  "y": HEIGHT - 80, "len": 70, "angle":  8, "depth": 3, "color": C["reef"]},
        {"x": 980, "y": HEIGHT - 80, "len": 65, "angle": -8, "depth": 3, "color": C["reef"]},
    ], seed=6)
    add_sand(img)

    # 文字區遮罩
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rectangle([0, 260, WIDTH, HEIGHT - 80], fill=(0, 0, 0, 100))
    _composite(img, overlay)

    emoji_map = {"double_sea": "🌅", "family": "🏠", "single": "🎒"}
    emoji = emoji_map.get(room["id"], "🛏️")

    draw = ImageDraw.Draw(img)
    centered_text(draw, emoji,        280, _font(160), C["white"], shadow_offset=0)
    centered_text(draw, room["name"], 500, _font(98),  C["white"])

    desc = room.get("description", "")
    lines, cur = [], ""
    for ch in desc:
        cur += ch
        if len(cur) >= 13 or ch in ("，", "。", "！", "？"):
            lines.append(cur); cur = ""
    if cur:
        lines.append(cur)
    for i, ln in enumerate(lines[:3]):
        centered_text(draw, ln, 650 + i * 72, _font(48), C["cream"])

    centered_text(draw, f"👤 最多 {room['capacity']} 人",             880, _font(52), C["gold"])
    centered_text(draw, f"平日 ${room['price_weekday']}  ／  假日 ${room['price_weekend']}",
                  975, _font(56), C["white"])

    tag_font = _font(38)
    tx, ty = 80, 1110
    for am in room.get("amenities", [])[:5]:
        w = pill_tag(draw, am, tx, ty, tag_font, C["ocean"], C["white"])
        tx += w + 20
        if tx > WIDTH - 180:
            tx = 80; ty += 76

    centered_text(draw, "月牙灣民宿・小琉球 🌊", HEIGHT - 100, _font(42), C["teal"], shadow_offset=2)
    return img


def slide_turtle_feature() -> Image.Image:
    """海龜特色投影片：全版海底場景＋大海龜"""
    img = Image.new("RGB", (WIDTH, HEIGHT))
    ocean_bg(img, top=C["abyss"], bottom=C["mid"])
    add_light_rays(img, count=8, seed=10)

    # 主角大海龜
    add_turtle(img, cx=WIDTH // 2 + 80, cy=HEIGHT // 2 + 100,
               size=260, angle_deg=-15, alpha=210)
    # 遠景小海龜
    add_turtle(img, cx=200, cy=HEIGHT // 3, size=90, angle_deg=20, alpha=80)

    add_fish_school(img, cx=700, cy=350, count=10, seed=8)
    add_fish_school(img, cx=250, cy=800, count=6, seed=9)
    add_bubbles(img, count=50, seed=11)
    add_seaweed(img, seed=12)
    add_coral(img, seed=13)
    add_sand(img)

    # 頂部遮罩
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rectangle([0, 0, WIDTH, 500], fill=(0, 0, 0, 110))
    _composite(img, overlay)

    draw = ImageDraw.Draw(img)
    centered_text(draw, "小琉球看海龜 🐢",   80,  _font(90),  C["white"])
    centered_text(draw, "與海龜的奇幻相遇",  210, _font(60),  C["teal"], shadow_offset=2)

    lw = 140
    draw.rectangle([(WIDTH - lw) // 2, 310, (WIDTH + lw) // 2, 318], fill=C["teal"])

    lines = ["小樂每天掌握最新海龜出沒位置", "浮潛裝備＋教練預約全包辦", "遇見海龜，是最值得的相遇 ✨"]
    for i, ln in enumerate(lines):
        centered_text(draw, ln, 360 + i * 76, _font(50), C["cream"])

    centered_text(draw, "月牙灣民宿・小琉球 🌊", HEIGHT - 100, _font(42), C["teal"], shadow_offset=2)
    return img


def slide_coffee_feature() -> Image.Image:
    """咖啡特色：日出海景色調"""
    img = Image.new("RGB", (WIDTH, HEIGHT))
    # 晨光漸層（溫暖橘紅 → 深藍）
    draw_temp = ImageDraw.Draw(img)
    for y in range(HEIGHT):
        t = y / HEIGHT
        # 上段橘紅，下段深藍
        if t < 0.5:
            t2 = t / 0.5
            r = int(30  + (200 - 30)  * t2)
            g = int(20  + (100 - 20)  * t2)
            b = int(60  + (60  - 60)  * t2)
        else:
            t2 = (t - 0.5) / 0.5
            r = int(200 + (8   - 200) * t2)
            g = int(100 + (50  - 100) * t2)
            b = int(60  + (90  - 60)  * t2)
        draw_temp.line([(0, y), (WIDTH, y)], fill=(r, g, b))

    # 海面波光
    wave_strip(img, HEIGHT // 2 - 30, 60, (0, 60, 100), freq=2.3)
    wave_strip(img, HEIGHT // 2 + 30, 40, (0, 40, 75),  freq=3.1)

    # 日出光暈
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for r_size in range(300, 60, -30):
        alpha = int(40 * (300 - r_size) / 300)
        d.ellipse([WIDTH // 2 - r_size, HEIGHT // 4 - r_size,
                   WIDTH // 2 + r_size, HEIGHT // 4 + r_size],
                  fill=(255, 200, 80, alpha))
    _composite(img, overlay)

    # 背景小海龜（若隱若現）
    add_turtle(img, cx=WIDTH - 200, cy=HEIGHT * 2 // 3, size=140, angle_deg=-10, alpha=50)
    add_bubbles(img, count=15, seed=20)
    add_seaweed(img, positions=[80, 200, 900, 1000], seed=21)
    add_coral(img, seed=22)
    add_sand(img)

    overlay2 = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d2 = ImageDraw.Draw(overlay2)
    d2.rectangle([0, 0, WIDTH, 530], fill=(0, 0, 0, 100))
    _composite(img, overlay2)

    draw = ImageDraw.Draw(img)
    centered_text(draw, "自家濾掛咖啡 ☕",   80,  _font(90),  C["white"])
    centered_text(draw, "每天早晨的幸福感",  210, _font(60),  C["gold"], shadow_offset=2)

    lw = 140
    draw.rectangle([(WIDTH - lw) // 2, 310, (WIDTH + lw) // 2, 318], fill=C["gold"])

    lines = ["老闆親選精品豆，香氣十足", "坐在海景陽台配著海風", "這是最道地的小琉球晨間儀式 ✨"]
    for i, ln in enumerate(lines):
        centered_text(draw, ln, 360 + i * 76, _font(50), C["cream"])

    centered_text(draw, "月牙灣民宿・小琉球 🌊", HEIGHT - 100, _font(42), C["teal"], shadow_offset=2)
    return img


def slide_photo_feature() -> Image.Image:
    """打卡秘境：夕陽海景色調"""
    img = Image.new("RGB", (WIDTH, HEIGHT))
    draw_temp = ImageDraw.Draw(img)
    # 夕陽漸層（橘紫 → 深海藍）
    for y in range(HEIGHT):
        t = y / HEIGHT
        if t < 0.4:
            t2 = t / 0.4
            r = int(40  + (240 - 40)  * t2)
            g = int(20  + (120 - 20)  * t2)
            b = int(80  + (80  - 80)  * t2)
        else:
            t2 = (t - 0.4) / 0.6
            r = int(240 + (8   - 240) * t2)
            g = int(120 + (48  - 120) * t2)
            b = int(80  + (85  - 80)  * t2)
        draw_temp.line([(0, y), (WIDTH, y)], fill=(r, g, b))

    # 島嶼剪影
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    silhouette = [
        (0, HEIGHT * 2 // 5),
        (100, HEIGHT * 2 // 5 - 60), (200, HEIGHT * 2 // 5 - 20),
        (320, HEIGHT * 2 // 5 - 110), (450, HEIGHT * 2 // 5 - 80),
        (WIDTH, HEIGHT * 2 // 5 - 20), (WIDTH, HEIGHT),
        (0, HEIGHT),
    ]
    d.polygon(silhouette, fill=(10, 20, 15, 200))
    _composite(img, overlay)

    add_bubbles(img, count=10, seed=30)
    add_seaweed(img, positions=[100, 900], seed=31)
    add_coral(img, seed=32)
    add_sand(img)

    overlay2 = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d2 = ImageDraw.Draw(overlay2)
    d2.rectangle([0, 0, WIDTH, 530], fill=(0, 0, 0, 100))
    _composite(img, overlay2)

    draw = ImageDraw.Draw(img)
    centered_text(draw, "隱藏版打卡秘境 📸",   80,  _font(82),  C["white"])
    centered_text(draw, "只有住客才知道的角度",   200, _font(60),  C["gold"], shadow_offset=2)

    lw = 140
    draw.rectangle([(WIDTH - lw) // 2, 305, (WIDTH + lw) // 2, 313], fill=C["gold"])

    lines = ["小樂親授：拍起來腿最長的地方", "每個時段都有不同的魔法光線", "告別廣角，這裡才是真秘境 ✨"]
    for i, ln in enumerate(lines):
        centered_text(draw, ln, 360 + i * 76, _font(50), C["cream"])

    centered_text(draw, "月牙灣民宿・小琉球 🌊", HEIGHT - 100, _font(42), C["teal"], shadow_offset=2)
    return img


def slide_cta() -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT))
    ocean_bg(img, top=C["abyss"], bottom=C["deep"])
    add_light_rays(img, count=6, seed=40)
    add_turtle(img, cx=WIDTH // 2, cy=HEIGHT // 2 + 200, size=300,
               angle_deg=0, alpha=55)
    add_fish_school(img, cx=300, cy=400, count=7, seed=41)
    add_fish_school(img, cx=800, cy=700, count=5, seed=42)
    add_bubbles(img, count=45, seed=43)
    add_seaweed(img, seed=44)
    add_coral(img, seed=45)
    add_sand(img)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rectangle([0, 0, WIDTH, HEIGHT * 2 // 3], fill=(0, 0, 0, 110))
    _composite(img, overlay)

    draw = ImageDraw.Draw(img)
    centered_text(draw, "準備好了嗎？",       HEIGHT // 8,       _font(104), C["white"])
    centered_text(draw, "來小琉球，讓小樂",    HEIGHT // 8 + 130, _font(60),  C["gold"])
    centered_text(draw, "帶你找到屬於你的島嶼時光 🌊",
                                              HEIGHT // 8 + 215, _font(52),  C["gold"])

    lw = 200
    draw.rectangle([(WIDTH - lw) // 2, HEIGHT // 8 + 290, (WIDTH + lw) // 2, HEIGHT // 8 + 298],
                   fill=C["teal"])

    centered_text(draw, "📱 Line：@月牙灣民宿",   HEIGHT // 3,       _font(54), C["white"])
    centered_text(draw, "📍 小琉球・屏東縣琉球鄉", HEIGHT // 3 + 85,  _font(46), C["cream"])

    by = HEIGHT // 3 + 230
    draw.rounded_rectangle([(WIDTH // 2 - 230, by), (WIDTH // 2 + 230, by + 115)],
                           radius=58, fill=C["coral_r"])
    centered_text(draw, "立即預訂 →", by + 24, _font(58), C["white"], shadow_offset=0)

    centered_text(draw, "月牙灣民宿・小琉球 🌊", HEIGHT - 100, _font(42), C["teal"], shadow_offset=2)
    return img


# ════════════════════════════════════════════════════════
#  轉場 & 主流程
# ════════════════════════════════════════════════════════

def crossfade(a: Image.Image, b: Image.Image, n: int) -> list[np.ndarray]:
    arr_a = np.array(a, dtype=np.float32)
    arr_b = np.array(b, dtype=np.float32)
    return [(arr_a * (1 - t / n) + arr_b * (t / n)).astype(np.uint8) for t in range(n)]


def build_slides(video_type: str) -> list[Image.Image]:
    rooms = json.load(open(os.path.join(DATA_DIR, "rooms.json"), encoding="utf-8"))["rooms"]
    slides: list[Image.Image] = []

    if video_type in ("promo", "all"):
        slides.append(slide_title())

    if video_type in ("rooms", "promo", "all"):
        for r in rooms:
            slides.append(slide_room(r))

    if video_type in ("features", "promo", "all"):
        slides.append(slide_coffee_feature())
        slides.append(slide_turtle_feature())
        slides.append(slide_photo_feature())

    if video_type in ("promo", "all"):
        slides.append(slide_cta())

    return slides


def generate_video(video_type: str = "promo", output_path: str = None,
                   fps: int = FPS) -> str:
    try:
        import imageio
        import imageio.plugins.ffmpeg
    except ImportError:
        sys.exit("❌ 請先安裝：pip3 install imageio imageio-ffmpeg")

    if output_path is None:
        output_path = os.path.join(OUTPUT_DIR, f"yueyawan_{video_type}.mp4")

    slides = build_slides(video_type)
    print(f"🎬 共 {len(slides)} 張投影片，開始生成影片…")

    slide_frames = SLIDE_SEC * fps
    trans_frames = int(TRANSITION_SEC * fps)

    writer = imageio.get_writer(output_path, fps=fps, codec="libx264",
                                macro_block_size=1,
                                output_params=["-crf", "18", "-pix_fmt", "yuv420p"])
    for i, slide in enumerate(slides):
        arr = np.array(slide)
        hold = slide_frames - trans_frames if i < len(slides) - 1 else slide_frames
        for _ in range(hold):
            writer.append_data(arr)

        if i < len(slides) - 1:
            for frame in crossfade(slide, slides[i + 1], trans_frames):
                writer.append_data(frame)

        print(f"  投影片 {i+1}/{len(slides)} ✅", flush=True)

    writer.close()
    print(f"\n🎉 完成！→ {output_path}")
    return output_path


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="月牙灣民宿宣傳短片生成器")
    ap.add_argument("--type", choices=["promo", "rooms", "features", "all"],
                    default="promo", help="影片類型")
    ap.add_argument("--output", help="輸出路徑")
    ap.add_argument("--fps", type=int, default=FPS, help="幀率（預設 30）")
    args = ap.parse_args()
    generate_video(video_type=args.type, output_path=args.output, fps=args.fps)
