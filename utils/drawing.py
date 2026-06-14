"""
辅助绘制工具

在摄像头画面上绘制调试信息和 UI 提示。
使用 Pillow (PIL) 渲染中文文字，解决 OpenCV putText 不支持中文的问题。
"""

import os
import cv2
import numpy as np
from typing import Optional, Tuple
from PIL import Image, ImageDraw, ImageFont


# ============================================================
# 中文字体加载（macOS 优先 STHeiti，回退到默认字体）
# ============================================================

_CHINESE_FONT = None
_FONT_CACHE = {}  # 缓存不同字号的字体

_CANDIDATE_FONTS = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def _get_chinese_font(size: int) -> ImageFont.FreeTypeFont:
    """获取指定字号的汉字字体（带缓存）"""
    global _CHINESE_FONT, _FONT_CACHE

    if size in _FONT_CACHE:
        return _FONT_CACHE[size]

    for path in _CANDIDATE_FONTS:
        if os.path.exists(path):
            try:
                font = ImageFont.truetype(path, size)
                _FONT_CACHE[size] = font
                return font
            except Exception:
                continue

    # 回退到 Pillow 默认字体（不支持中文，但至少不会崩溃）
    font = ImageFont.load_default()
    _FONT_CACHE[size] = font
    return font


# ============================================================
# 核心：用 PIL 在 OpenCV 画面上绘制中文
# ============================================================

def put_chinese_text(
    frame: np.ndarray,
    text: str,
    position: Tuple[int, int],
    font_size: int = 20,
    color: Tuple[int, int, int] = (255, 255, 255),
    bg_color: Optional[Tuple[int, int, int]] = None,
    bg_padding: int = 4,
    bg_alpha: float = 1.0,
) -> Tuple[int, int]:
    """
    使用 PIL 在 OpenCV BGR 画面上绘制中文文字

    Args:
        frame: OpenCV BGR 画布 (直接在 frame 上绘制)
        text: 文字内容
        position: (x, y) 左下角坐标
        font_size: 字号（像素）
        color: BGR 文字颜色
        bg_color: 背景色（None 则无背景）
        bg_padding: 背景内边距
        bg_alpha: 背景透明度 (0~1)，仅 bg_color 非 None 时生效

    Returns:
        (text_width, text_height) 文字区域大小
    """
    h, w = frame.shape[:2]
    x, y = position

    font = _get_chinese_font(font_size)

    # 用 PIL 测量文字大小
    # 创建临时 Image 来测量
    temp_img = Image.new("RGB", (1, 1))
    temp_draw = ImageDraw.Draw(temp_img)
    bbox = temp_draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    # 边界检查
    if x + text_w <= 0 or y - text_h >= h or x >= w or y <= 0:
        return text_w, text_h

    # 绘制背景
    if bg_color is not None:
        bx1 = max(0, x - bg_padding)
        by1 = max(0, y - text_h - bg_padding)
        bx2 = min(w, x + text_w + bg_padding)
        by2 = min(h, y + bg_padding)

        if bg_alpha >= 1.0:
            cv2.rectangle(frame, (bx1, by1), (bx2, by2), bg_color, -1)
        else:
            overlay = frame.copy()
            cv2.rectangle(overlay, (bx1, by1), (bx2, by2), bg_color, -1)
            cv2.addWeighted(overlay, bg_alpha, frame, 1 - bg_alpha, 0, frame)

    # 创建文字图像（RGBA 支持透明度）
    text_img = Image.new("RGBA", (text_w + 4, text_h + 4), (0, 0, 0, 0))
    draw = ImageDraw.Draw(text_img)
    # PIL 使用 RGB，需要转换 BGR → RGB
    rgb_color = (color[2], color[1], color[0])
    draw.text((2, 0), text, font=font, fill=rgb_color)

    # 转换为 OpenCV BGR + alpha
    text_np = np.array(text_img)  # RGBA
    text_bgr = cv2.cvtColor(text_np, cv2.COLOR_RGBA2BGRA)

    # 裁剪掉多余空白
    crop_h = min(text_h + 4, text_bgr.shape[0])
    crop_w = min(text_w + 4, text_bgr.shape[1])
    text_bgr = text_bgr[:crop_h, :crop_w]

    # 计算在 frame 中的绘制区域
    tx1 = max(0, x - 2)
    ty1 = max(0, y - text_h)
    tx2 = min(w, tx1 + text_bgr.shape[1])
    ty2 = min(h, ty1 + text_bgr.shape[0])

    # 裁剪 text_bgr 以适应画面
    text_bgr = text_bgr[:ty2 - ty1, :tx2 - tx1]

    if text_bgr.shape[0] <= 0 or text_bgr.shape[1] <= 0:
        return text_w, text_h

    # Alpha 混合
    alpha_channel = text_bgr[:, :, 3] / 255.0
    alpha_3ch = np.stack([alpha_channel] * 3, axis=2)
    bg_region = frame[ty1:ty2, tx1:tx2].astype(np.float32)
    fg_region = text_bgr[:, :, :3].astype(np.float32)

    blended = fg_region * alpha_3ch + bg_region * (1 - alpha_3ch)
    frame[ty1:ty2, tx1:tx2] = blended.astype(np.uint8)

    return text_w, text_h


# ============================================================
# HUD 绘制函数
# ============================================================

def draw_gesture_label(
    frame: np.ndarray,
    gesture: Optional[str],
    x: int = 20,
    y: int = 40,
):
    """在手部附近显示手势标签"""
    if gesture is None:
        return

    gesture_names = {
        "open": "手掌张开 [可触发]",
        "half_open": "半张开 [可触发]",
        "peace": "比耶 [可触发]",
        "fist": "握拳 (不触发)",
        "unknown": "未识别 [可触发]",
    }
    label = gesture_names.get(gesture, f"{gesture} [可触发]")

    # 颜色：可触发绿色，不可触发红/蓝
    if gesture != "fist":
        color = (0, 255, 100)
        bg = (0, 40, 20)
    else:
        color = (100, 100, 255)
        bg = (20, 0, 30)

    put_chinese_text(
        frame, label, (x, y),
        font_size=22, color=color, bg_color=bg, bg_padding=5, bg_alpha=0.6
    )


def draw_voice_status(
    frame: np.ndarray,
    text: str,
    x: int = 20,
    y: int = 80,
):
    """显示语音识别状态"""
    if len(text) > 30:
        text = text[:27] + "..."

    put_chinese_text(
        frame, text, (x, y),
        font_size=18, color=(255, 200, 100),
        bg_color=(30, 20, 0), bg_padding=4, bg_alpha=0.6
    )


def draw_fps(
    frame: np.ndarray,
    fps: float,
    x: int = None,
    y: int = 30,
):
    """在右上角显示 FPS（纯英文，用 OpenCV 原生绘制更快）"""
    if x is None:
        x = frame.shape[1] - 120

    label = f"FPS: {fps:.1f}"
    color = (0, 255, 0) if fps >= 25 else (0, 165, 255) if fps >= 15 else (0, 0, 255)
    cv2.putText(frame, label, (x, y),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 1)


def draw_jutsu_name(
    frame: np.ndarray,
    jutsu_name: Optional[str],
    alpha: float = 1.0,
):
    """在屏幕底部中央显示当前忍术名称"""
    if jutsu_name is None:
        return

    jutsu_labels = {
        "rasengan": "螺旋丸!",
        "chidori": "千鸟!",
        "fireball": "豪火球之术!",
    }
    label = jutsu_labels.get(jutsu_name, jutsu_name)

    h, w = frame.shape[:2]

    # 颜色根据忍术类型
    colors = {
        "rasengan": (255, 180, 80),   # 蓝
        "chidori": (255, 255, 200),   # 白蓝
        "fireball": (0, 165, 255),    # 橙
    }
    color = colors.get(jutsu_name, (255, 255, 255))
    color = tuple(int(c * alpha) for c in color)

    # 测量文字大小
    font = _get_chinese_font(40)
    temp_img = Image.new("RGB", (1, 1))
    temp_draw = ImageDraw.Draw(temp_img)
    bbox = temp_draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    cx, cy = w // 2, h - 80
    x = cx - tw // 2
    y = cy + th // 2

    put_chinese_text(
        frame, label, (x, y),
        font_size=40, color=color
    )


def draw_status_bar(
    frame: np.ndarray,
    status_text: str,
):
    """在画面底部绘制状态栏"""
    h, w = frame.shape[:2]

    put_chinese_text(
        frame, status_text, (10, h - 8),
        font_size=16, color=(200, 200, 200),
        bg_color=(0, 0, 0), bg_padding=3, bg_alpha=0.5
    )


def draw_hud(
    frame: np.ndarray,
    gesture: Optional[str],
    voice_text: str,
    voice_status: str,
    jutsu_name: Optional[str],
    fps: float,
    status_text: str = "",
    debug: bool = True,
):
    """绘制完整的 HUD（抬头显示）"""
    if not debug:
        return

    # 左上：手势
    draw_gesture_label(frame, gesture, 20, 40)

    # 左上：声音状态
    draw_voice_status(frame, f"语音: {voice_status}", 20, 75)

    if voice_text:
        draw_voice_status(frame, f"识别: {voice_text}", 20, 105)

    # 右上：FPS
    draw_fps(frame, fps)

    # 底部：状态栏
    if status_text:
        draw_status_bar(frame, status_text)

    # 底部中央：忍术名
    if jutsu_name:
        draw_jutsu_name(frame, jutsu_name)


def draw_hand_anchor(
    frame: np.ndarray,
    anchor_x: int,
    anchor_y: int,
    effect_type: Optional[str] = None,
):
    """在手掌锚点位置绘制标记（调试用）"""
    color = (0, 255, 0)
    if effect_type == "rasengan":
        color = (255, 180, 80)
    elif effect_type == "chidori":
        color = (255, 255, 200)
    elif effect_type == "fireball":
        color = (0, 165, 255)

    cv2.drawMarker(frame, (anchor_x, anchor_y), color,
                   cv2.MARKER_CROSS, 20, 2)
