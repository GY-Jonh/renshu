"""
豪火球之术特效 (Fireball Jutsu)

火焰粒子系统，包含：
  - 300 火焰粒子从锚点向上方和四周扩散
  - 颜色渐变：亮黄 → 橙 → 深红（随生命值变化）
  - 粒子有向上加速度（模拟热气流）+ 随机横向漂移
  - 多层同心圆叠加 + 径向渐变模拟火球核心

视觉参考：火影中佐助/鼬的豪火球之术。
"""

import math
import random
import cv2
import numpy as np

from effects.base_effect import BaseEffect
from effects.particle import lerp_color
from config import FIREBALL_PARTICLES, FIREBALL_RADIUS


# 火焰颜色渐变表 (BGR)
FIRE_COLOR_YELLOW = (0, 255, 255)      # 亮黄
FIRE_COLOR_ORANGE = (0, 165, 255)      # 橙
FIRE_COLOR_RED = (0, 0, 220)           # 红
FIRE_COLOR_DARK = (0, 0, 30)           # 暗红


def fire_color(life_ratio: float) -> tuple:
    """根据生命比例返回火焰颜色"""
    if life_ratio > 0.7:
        # 新生：亮黄
        return FIRE_COLOR_YELLOW
    elif life_ratio > 0.4:
        # 中期：黄→橙
        t = (life_ratio - 0.4) / 0.3
        return lerp_color(FIRE_COLOR_YELLOW, FIRE_COLOR_ORANGE, 1.0 - t)
    elif life_ratio > 0.15:
        # 后期：橙→红
        t = (life_ratio - 0.15) / 0.25
        return lerp_color(FIRE_COLOR_ORANGE, FIRE_COLOR_RED, 1.0 - t)
    else:
        # 末期：红→暗
        t = life_ratio / 0.15
        return lerp_color(FIRE_COLOR_RED, FIRE_COLOR_DARK, 1.0 - t)


class Fireball(BaseEffect):
    """豪火球之术特效"""

    def __init__(self):
        super().__init__()
        self.radius = FIREBALL_RADIUS
        self.core_radius = self.radius * 0.5  # 内核半径

        # 火焰抖动相位
        self._flicker_phase = 0.0

    def _init_particles(self):
        """初始化火焰粒子"""
        self.particle_pool.clear()
        R = self.radius

        for _ in range(FIREBALL_PARTICLES):
            self._spawn_fire_particle(R)

    def _spawn_fire_particle(self, R):
        """生成单个火焰粒子"""
        # 从球心或接近球心处出发
        angle = random.uniform(0, 2 * math.pi)
        r = random.uniform(0, R * 0.6)

        px = r * math.cos(angle)
        py = r * math.sin(angle)

        # 速度：偏向上方（模拟热气上升）+ 径向扩散
        upward_bias = random.uniform(-80, 120)   # 偏向上方
        radial_speed = random.uniform(30, 160)
        vx = radial_speed * math.cos(angle) + random.uniform(-30, 30)
        vy = radial_speed * math.sin(angle) - random.uniform(20, 80) + upward_bias

        life = random.uniform(0.1, 0.8)
        color = fire_color(1.0)  # 初始亮黄

        self.particle_pool.spawn(
            px, py, vx, vy, life, life,
            random.uniform(3, 10), color
        )

    def _update_rotation(self, dt: float):
        """火焰抖动"""
        self._flicker_phase += dt * 8

    def _update_particles(self, dt: float):
        """更新火焰粒子 + 补充"""
        R = self.radius

        # 补充死亡粒子
        need = FIREBALL_PARTICLES - self.particle_pool.count
        for _ in range(need):
            self._spawn_fire_particle(R)

        # 更新粒子颜色（随生命变化）
        for p in self.particle_pool.alive_particles:
            p.color = fire_color(p.life_ratio)
            # 粒子速度加入向上加速度（热气流）
            p.vy -= 40 * dt  # 向上
            # 轻微减速
            p.vx *= 0.98

    def _render_impl(self, canvas, anchor_x, anchor_y, timestamp):
        """渲染豪火球"""
        R = self.radius
        alpha = self.alpha

        h, w = canvas.shape[:2]
        if anchor_x < -R or anchor_x > w + R or anchor_y < -R or anchor_y > h + R:
            return

        # 火焰抖动因子
        flicker = 1.0 + 0.05 * math.sin(self._flicker_phase)
        current_r = int(R * flicker)

        # === 1. 外层光晕（橙红辉光） ===
        self._draw_multilayer_glow(
            canvas, anchor_x, anchor_y, current_r,
            (0, 80, 200), layers=4, alpha=alpha * 0.5
        )

        # === 2. 火球核心（多层径向渐变） ===
        # 外层：橙
        cv2.circle(canvas, (anchor_x, anchor_y), int(current_r * 0.8),
                   (0, 160, 230), -1)
        # 中层：橙黄
        cv2.circle(canvas, (anchor_x, anchor_y), int(current_r * 0.55),
                   (0, 200, 250), -1)
        # 内层：亮黄
        cv2.circle(canvas, (anchor_x, anchor_y), int(current_r * 0.35),
                   (0, 240, 255), -1)
        # 最内部：白
        cv2.circle(canvas, (anchor_x, anchor_y), int(current_r * 0.15),
                   (255, 255, 255), -1)

        # === 3. 火焰粒子 ===
        for p in self.particle_pool.alive_particles:
            px = int(anchor_x + p.x)
            py = int(anchor_y + p.y)

            size = int(p.size * p.life_ratio * alpha)
            if size < 1:
                continue

            c = tuple(int(v * alpha) for v in p.color)
            cv2.circle(canvas, (px, py), size, c, -1)

            # 大粒子添加额外小粒子（火星飞溅）
            if size > 4 and random.random() < 0.3:
                spark_x = px + random.randint(-3, 3)
                spark_y = py + random.randint(-3, 3)
                cv2.circle(canvas, (spark_x, spark_y), 1, c, -1)

        # === 4. 底部热浪扭曲线 ===
        for _ in range(6):
            angle = random.uniform(-0.5, 0.5) - math.pi / 2  # 偏向上方
            r1 = current_r * random.uniform(0.4, 0.9)
            r2 = r1 + random.uniform(10, 25)
            x1 = int(anchor_x + r1 * math.cos(angle))
            y1 = int(anchor_y + r1 * math.sin(angle))
            x2 = int(anchor_x + r2 * math.cos(angle))
            y2 = int(anchor_y + r2 * math.sin(angle))
            c = int(150 * alpha)
            cv2.line(canvas, (x1, y1), (x2, y2), (0, c, c + 50), 1)
