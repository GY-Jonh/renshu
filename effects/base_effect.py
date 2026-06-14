"""
特效基类

所有忍术特效的抽象基类，管理生命周期、透明度和粒子池。
"""

import math
import time
from abc import ABC, abstractmethod
from typing import Optional, Tuple

import cv2
import numpy as np

from config import (
    EFFECT_DURATION,
    EFFECT_FADE_START,
    MAX_PARTICLES,
)
from effects.particle import ParticlePool


class BaseEffect(ABC):
    """
    特效基类

    生命周期:
        idle → active → fading → finished
    """

    def __init__(
        self,
        duration: float = EFFECT_DURATION,
        max_particles: int = MAX_PARTICLES,
    ):
        self.duration = duration
        self.start_time: Optional[float] = None
        self.phase = "idle"            # idle | active | fading | finished
        self.alpha = 1.0               # 当前透明度 [0, 1]
        self.anchor: Optional[Tuple[int, int]] = None  # (x, y) 像素坐标锚点
        self.hand_scale: float = 1.0   # 手部视觉缩放因子
        self.rotation_angle = 0.0      # 旋转角度（弧度）

        # 粒子池
        self.particle_pool = ParticlePool(max_particles)

        # 时间戳（秒，使用 time.perf_counter 而非每帧的 timestamp）
        self._last_update_time: Optional[float] = None

    def start(self, timestamp: float):
        """启动特效"""
        self.start_time = timestamp
        self.phase = "active"
        self.alpha = 1.0
        self._last_update_time = timestamp
        self._init_particles()
        self._on_start()

    def update(self, timestamp: float):
        """
        更新特效状态

        Args:
            timestamp: 当前时间戳（秒）
        """
        if self.phase in ("idle", "finished"):
            return

        # 计算时间差
        if self._last_update_time is None:
            self._last_update_time = timestamp
        dt = timestamp - self._last_update_time
        self._last_update_time = timestamp

        # 限制 dt 避免大跳帧
        dt = min(dt, 0.1)

        # 更新生命周期
        if self.phase == "fading":
            # 手动或计时器触发的淡出：递减 alpha
            self.alpha = max(0.0, self.alpha - dt * 2.0)
            if self.alpha <= 0:
                self.phase = "finished"
                return
        elif self.start_time is not None:
            elapsed = timestamp - self.start_time
            if elapsed > self.duration:
                self.phase = "finished"
                self.alpha = 0.0
                return
            elif elapsed > self.duration * EFFECT_FADE_START:
                self.phase = "fading"
                fade_elapsed = elapsed - self.duration * EFFECT_FADE_START
                fade_duration = self.duration * (1.0 - EFFECT_FADE_START)
                self.alpha = max(0.0, 1.0 - fade_elapsed / fade_duration)
            else:
                self.phase = "active"
                self.alpha = 1.0

        # 更新旋转角度
        self._update_rotation(dt)

        # 更新粒子
        self.particle_pool.update(dt)
        self._update_particles(dt)

    def _update_rotation(self, dt: float):
        """旋转角度更新（子类可重写）"""
        pass

    def _update_particles(self, dt: float):
        """粒子自定义更新（子类可重写）"""
        pass

    def render(
        self,
        canvas: np.ndarray,
        anchor_x: int,
        anchor_y: int,
        timestamp: float,
        hand_scale: float = 1.0,
    ):
        """
        渲染特效到画布

        Args:
            canvas: BGR 画布 (h, w, 3)
            anchor_x, anchor_y: 锚点像素坐标
            timestamp: 时间戳
            hand_scale: 手部视觉缩放因子
        """
        if self.phase in ("idle", "finished"):
            return

        # 更新锚点
        self.anchor = (anchor_x, anchor_y)
        self.hand_scale = hand_scale

        # 调用子类渲染
        self._render_impl(canvas, anchor_x, anchor_y, timestamp)

    @abstractmethod
    def _init_particles(self):
        """初始化粒子（子类实现）"""
        pass

    @abstractmethod
    def _render_impl(
        self,
        canvas: np.ndarray,
        anchor_x: int,
        anchor_y: int,
        timestamp: float,
    ):
        """
        渲染实现（子类实现）

        Args:
            canvas: BGR 画布，直接在 canvas 上绘制
            anchor_x, anchor_y: 锚点像素坐标
            timestamp: 时间戳
        """
        pass

    def _on_start(self):
        """特效启动时的额外操作（子类可重写）"""
        pass

    def end(self):
        """手动结束特效（子类可重写）"""
        if self.phase == "active":
            self.phase = "fading"

    def is_finished(self) -> bool:
        return self.phase == "finished"

    def reset(self):
        """重置特效"""
        self.phase = "idle"
        self.alpha = 1.0
        self.start_time = None
        self._last_update_time = None
        self.anchor = None
        self.rotation_angle = 0.0
        self.particle_pool.clear()

    @staticmethod
    def _draw_glow_circle(
        canvas: np.ndarray,
        cx: int,
        cy: int,
        radius: int,
        color: Tuple[int, int, int],
        alpha: float,
    ):
        """绘制发光圆（径向渐变）"""
        if radius <= 0:
            return
        overlay = canvas.copy()
        cv2.circle(overlay, (cx, cy), radius, color, -1)
        cv2.addWeighted(overlay, alpha, canvas, 1.0 - alpha, 0, canvas)

    @staticmethod
    def _draw_multilayer_glow(
        canvas: np.ndarray,
        cx: int,
        cy: int,
        base_radius: int,
        color: Tuple[int, int, int],
        layers: int = 5,
        alpha: float = 1.0,
    ):
        """绘制多层光晕（实现发光模糊效果）"""
        for i in range(layers, 0, -1):
            r = int(base_radius * (1.0 + i * 0.3))
            layer_alpha = 0.06 * i * alpha
            BaseEffect._draw_glow_circle(canvas, cx, cy, r, color, layer_alpha)
