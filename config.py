"""
全局配置模块
"""

import os

# --- 项目路径 ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")
VOSK_MODEL_NAME = "vosk-model-small-cn-0.22"
VOSK_MODEL_PATH = os.path.join(MODELS_DIR, VOSK_MODEL_NAME)

# --- 摄像头参数 ---
CAMERA_ID = 0
FRAME_WIDTH = 960
FRAME_HEIGHT = 540
TARGET_FPS = 30

# --- MediaPipe 手势检测 ---
HAND_MIN_DETECTION_CONFIDENCE = 0.7
HAND_MIN_TRACKING_CONFIDENCE = 0.5
MAX_NUM_HANDS = 2

# --- 手势防抖 ---
GESTURE_HOLD_FRAMES = 5          # 需连续 N 帧保持一致才确认手势

# --- 位置平滑 (EMA) ---
SMOOTHING_ALPHA = 0.7            # 0~1，越大跟手越快但越抖动

# --- 语音识别 ---
VOICE_SAMPLE_RATE = 16000
VOICE_CHUNK_SIZE = 4000          # 每帧音频大小（250ms）
VOICE_COOLDOWN_SEC = 2.0         # 语音触发后冷却时间
VOICE_BUFFER_WINDOW = 2.0        # 语音命令有效窗口（秒）

# 触发关键词映射
KEYWORD_JUTSU_MAP = {
    "螺旋丸": "rasengan",
    "千鸟": "chidori",
    "豪火球之术": "fireball",
    "豪火球": "fireball",
}

# --- 特效参数 ---
EFFECT_DURATION = 5.0            # 默认特效持续时间（秒）
EFFECT_FADE_START = 0.7          # 最后 30% 时间开始淡出
COOLDOWN_DURATION = 1.5          # 特效结束后的冷却时间（秒）
MAX_PARTICLES = 500              # 粒子池最大粒子数

# --- 螺旋丸参数 ---
RASENGAN_RADIUS = 70             # 球体半径（像素）
RASENGAN_RING_COUNT = 3          # 同心旋转环数量
RASENGAN_SURFACE_PARTICLES = 200 # 表面粒子数
RASENGAN_SPIRAL_PARTICLES = 70   # 旋涡臂粒子数
RASENGAN_ROTATION_SPEED = 3.0    # 基础旋转速度（弧度/秒）

# --- 千鸟参数 ---
CHIDORI_ARC_PARTICLES = 200      # 电弧粒子数
CHIDORI_BRANCHES = 8             # 闪电分叉数

# --- 豪火球参数 ---
FIREBALL_PARTICLES = 300         # 火焰粒子数
FIREBALL_RADIUS = 80             # 火球半径

# --- 性能配置档 ---
# "high" | "standard" | "low"
PERFORMANCE_PROFILE = "standard"

PERFORMANCE_PROFILES = {
    "high": {
        "frame_width": 1280,
        "frame_height": 720,
        "skip_frames": 0,
        "max_particles": 500,
    },
    "standard": {
        "frame_width": 960,
        "frame_height": 540,
        "skip_frames": 1,          # 每 2 帧检测一次手势
        "max_particles": 300,
    },
    "low": {
        "frame_width": 640,
        "frame_height": 480,
        "skip_frames": 2,
        "max_particles": 150,
    },
}

# --- 调试选项 ---
DEBUG = True                       # 是否显示关键点、FPS 等调试信息

# --- 服装叠加参数 ---
COSTUME_SMOOTH_ALPHA = 0.85       # 提高响应速度（越大越及时，越小越平滑）
COSTUME_FADE_SPEED = 3.0           # 服装淡入淡出速度（每秒）
COSTUME_SKIP_FRAMES = 0            # FaceMesh 已降采样加速，每帧都检测
