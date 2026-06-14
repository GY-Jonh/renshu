"""
几何计算工具模块

提供手指弯曲判断、手掌中心计算等几何操作。
基于 MediaPipe 手部关键点 (21 landmarks)。
"""

import numpy as np
from typing import Tuple

# MediaPipe 手部关键点索引速查
# 手腕: 0
# 拇指: MCP=1, IP=2, 指尖=4
# 食指: MCP=5, PIP=6, 指尖=8
# 中指: MCP=9, PIP=10, 指尖=12
# 无名指: MCP=13, PIP=14, 指尖=16
# 小指: MCP=17, PIP=18, 指尖=20


def finger_bend_ratio(landmarks, tip_idx: int, pip_idx: int, mcp_idx: int) -> float:
    """
    判断一根手指是否弯曲 — 距离比值法

    原理：指尖到 MCP 的距离 / PIP 到 MCP 的距离
      弯曲时指尖更靠近手掌 → 比值变小
      ratio < 0.35 → 完全弯曲（握拳）
      0.35 ≤ ratio < 0.65 → 半握
      ratio ≥ 0.85 → 伸直

    Args:
        landmarks: MediaPipe NormalizedLandmark 列表
        tip_idx: 指尖索引 (8/12/16/20)
        pip_idx: PIP 关节索引 (6/10/14/18)
        mcp_idx: MCP 关节索引 (5/9/13/17)

    Returns:
        距离比值 (0~2)
    """
    tip = np.array([landmarks[tip_idx].x, landmarks[tip_idx].y])
    pip = np.array([landmarks[pip_idx].x, landmarks[pip_idx].y])
    mcp = np.array([landmarks[mcp_idx].x, landmarks[mcp_idx].y])

    d_tip_mcp = np.linalg.norm(tip - mcp)
    d_pip_mcp = np.linalg.norm(pip - mcp)

    if d_pip_mcp < 1e-6:
        return 1.0

    return d_tip_mcp / d_pip_mcp


def finger_bend_angle(landmarks, tip_idx: int, pip_idx: int, mcp_idx: int) -> float:
    """
    计算 PIP 关节的弯曲角度 (备选方法，更精确但更慢)

    向量1: pip → tip, 向量2: pip → mcp
    夹角小于 100 度视为弯曲

    Returns:
        角度（度），0~180
    """
    tip = np.array([landmarks[tip_idx].x, landmarks[tip_idx].y])
    pip = np.array([landmarks[pip_idx].x, landmarks[pip_idx].y])
    mcp = np.array([landmarks[mcp_idx].x, landmarks[mcp_idx].y])

    v1 = tip - pip
    v2 = mcp - pip

    dot = np.dot(v1, v2)
    norm = np.linalg.norm(v1) * np.linalg.norm(v2)
    if norm < 1e-6:
        return 0.0

    cos_angle = np.clip(dot / norm, -1.0, 1.0)
    angle = np.degrees(np.arccos(cos_angle))
    return angle


def thumb_bend_ratio(landmarks) -> float:
    """
    拇指弯曲判断（拇指解剖结构不同，只有两个指节）

    使用点: 指尖(4), IP(3), MCP(2)
    计算: 指尖到 IP 的距离 / IP 到 MCP 的距离
    """
    tip = np.array([landmarks[4].x, landmarks[4].y])
    ip = np.array([landmarks[3].x, landmarks[3].y])
    mcp = np.array([landmarks[2].x, landmarks[2].y])

    d_tip_ip = np.linalg.norm(tip - ip)
    d_ip_mcp = np.linalg.norm(ip - mcp)

    if d_ip_mcp < 1e-6:
        return 1.0
    return d_tip_ip / d_ip_mcp


def classify_hand_gesture(landmarks) -> str:
    """
    分类手势 — 使用角度法（比距离比值法更可靠）

    对食指/中指/无名指/小指使用 PIP 关节角度判断弯曲程度，
    拇指使用 IP 关节角度。

    角度法原理：
      - 向量 v1 = tip - pip, 向量 v2 = mcp - pip
      - 夹角 ≈ 180° → 手指伸直
      - 夹角 ≈ 90°  → 手指弯曲 90 度
      - 夹角 < 80°  → 手指完全弯曲（握拳）

    Returns:
        "fist"       - 握拳（3+指完全弯曲，角度 < 90°）
        "peace"      - 比耶✌️（食指+中指伸直，无名指+小指弯曲）
        "open"       - 手掌完全张开（4指伸直，角度 > 140°）
        "half_open"  - 半张开（3指伸直）
        "unknown"    - 无法判断
    """
    if landmarks is None or len(landmarks) < 21:
        return "unknown"

    # 四指配置: (指尖, PIP, MCP, 名称)
    finger_configs = [
        (8, 6, 5, "index"),    # 食指
        (12, 10, 9, "middle"), # 中指
        (16, 14, 13, "ring"),  # 无名指
        (20, 18, 17, "pinky"), # 小指
    ]

    finger_states = {}
    fully_bent_count = 0   # 角度 < 90° 完全弯曲
    bent_count = 0          # 角度 < 140° 弯曲（含完全弯曲）
    extended_count = 0      # 角度 ≥ 140° 伸直

    for tip, pip, mcp, name in finger_configs:
        angle = finger_bend_angle(landmarks, tip, pip, mcp)
        if angle < 90:
            finger_states[name] = "bent"
            fully_bent_count += 1
            bent_count += 1
        elif angle < 140:
            finger_states[name] = "bent"
            bent_count += 1
        else:
            finger_states[name] = "extended"
            extended_count += 1

    # 拇指角度（使用 IP 关节：点 4,3,2）
    thumb_angle = finger_bend_angle(landmarks, 4, 3, 2)
    thumb_bent = thumb_angle < 140

    # ========== 分类逻辑 ==========

    # 1. 握拳：3根以上手指完全弯曲（<90°）+ 拇指弯曲
    if fully_bent_count >= 3 and thumb_bent:
        return "fist"

    # 2. 比耶✌️：精确匹配 —— 食指+中指伸直（≥140°），无名指+小指弯曲（<140°）
    if (finger_states.get("index") == "extended"
            and finger_states.get("middle") == "extended"
            and finger_states.get("ring") == "bent"
            and finger_states.get("pinky") == "bent"):
        return "peace"

    # 3. 手掌完全张开：4指伸直（≥140°）
    if extended_count >= 4:
        return "open"

    # 4. 半张开：3指伸直（拇指也可以不弯）
    if extended_count >= 3:
        return "half_open"

    # 5. 默认：完全弯曲多 → 握拳
    if fully_bent_count >= 3 and thumb_bent:
        return "fist"

    # 6. 其余情况：半张开
    if extended_count >= 2:
        return "half_open"

    return "unknown"


def get_palm_center(landmarks) -> Tuple[float, float]:
    """
    计算手掌中心坐标（掌心位置）

    使用四个 MCP 关节平均值与手腕点的加权平均，
    偏向手腕方向（0.6:0.4），使锚点落在手掌几何中心。

    Returns:
        (x, y) 归一化坐标 [0, 1]
    """
    index_mcp = np.array([landmarks[5].x, landmarks[5].y])
    mid_mcp = np.array([landmarks[9].x, landmarks[9].y])
    ring_mcp = np.array([landmarks[13].x, landmarks[13].y])
    pinky_mcp = np.array([landmarks[17].x, landmarks[17].y])
    wrist = np.array([landmarks[0].x, landmarks[0].y])

    mcp_avg = (index_mcp + mid_mcp + ring_mcp + pinky_mcp) / 4.0
    # 掌心 = 35% 手腕 + 65% 指根平均（手掌几何中心）
    center = wrist * 0.35 + mcp_avg * 0.65
    # 向左上微调偏移（归一化坐标）
    center[0] -= 0.02  # 向左
    center[1] -= 0.03  # 向上
    return (float(center[0]), float(center[1]))


def get_hand_scale(landmarks) -> float:
    """
    计算手部视觉大小（用于深度缩放）

    使用手腕到中指尖的距离作为手部大小的代理指标。
    基线值 0.25 表示手距摄像头约 50cm 时的典型归一化距离。

    Returns:
        scale 因子（1.0 = 基线大小，>1 = 更近/更大，<1 = 更远/更小）
    """
    wrist = np.array([landmarks[0].x, landmarks[0].y])
    middle_tip = np.array([landmarks[12].x, landmarks[12].y])
    dist = float(np.linalg.norm(middle_tip - wrist))
    # 基线归一化距离（手距摄像头约 50cm 时的典型值）
    baseline = 0.25
    scale = dist / baseline
    # 整体缩小系数
    scale *= 0.55
    # 限制缩放范围，避免过大或过小
    return max(0.4, min(2.5, scale))


def get_fingertip_positions(landmarks) -> dict:
    """
    获取所有指尖的归一化坐标

    Returns:
        {"thumb": (x,y), "index": (x,y), ...}
    """
    return {
        "thumb": (landmarks[4].x, landmarks[4].y),
        "index": (landmarks[8].x, landmarks[8].y),
        "middle": (landmarks[12].x, landmarks[12].y),
        "ring": (landmarks[16].x, landmarks[16].y),
        "pinky": (landmarks[20].x, landmarks[20].y),
    }
