"""
通用粒子系统

提供单个粒子和粒子池，支持高效的内存复用。
"""

import random
import math
import numpy as np
from dataclasses import dataclass
from typing import Tuple


@dataclass
class Particle:
    """单个粒子"""
    x: float       # 相对特效锚点的 x 坐标
    y: float       # 相对特效锚点的 y 坐标
    vx: float      # x 方向速度
    vy: float      # y 方向速度
    life: float    # 剩余生命（秒）
    max_life: float  # 总生命（秒）
    size: float    # 粒子半径
    color: Tuple[int, int, int]  # BGR 颜色

    def update(self, dt: float):
        """更新粒子位置和生命"""
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.life -= dt

        # 可选：速度衰减
        # self.vx *= 0.99
        # self.vy *= 0.99

    @property
    def is_alive(self) -> bool:
        return self.life > 0

    @property
    def life_ratio(self) -> float:
        """生命比例 [0, 1]，用于颜色/大小渐变"""
        return max(0.0, min(1.0, self.life / self.max_life))

    def reset(self):
        """重置粒子（供粒子池复用）"""
        self.x = 0.0
        self.y = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.life = 0.0
        self.max_life = 1.0
        self.size = 0.0
        self.color = (0, 0, 0)


class ParticlePool:
    """
    预分配的粒子池

    避免每帧 malloc，通过复用已死亡的粒子槽位实现高效管理。
    """

    def __init__(self, max_particles: int = 500):
        self.max_particles = max_particles
        self.particles = [
            Particle(0, 0, 0, 0, 0, 1.0, 0, (0, 0, 0))
            for _ in range(max_particles)
        ]
        self.active_count = 0

    def spawn(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        life: float,
        max_life: float,
        size: float,
        color: Tuple[int, int, int],
    ) -> bool:
        """
        生成一个新粒子

        Returns:
            True 成功，False 池已满
        """
        if self.active_count >= self.max_particles:
            return False

        p = self.particles[self.active_count]
        p.x = x
        p.y = y
        p.vx = vx
        p.vy = vy
        p.life = life
        p.max_life = max_life
        p.size = size
        p.color = color
        self.active_count += 1
        return True

    def update(self, dt: float):
        """更新所有活跃粒子，移除死亡粒子"""
        # 使用索引交换法：将活粒子移到前面
        write_idx = 0
        for read_idx in range(self.active_count):
            p = self.particles[read_idx]
            p.update(dt)
            if p.is_alive:
                if write_idx != read_idx:
                    self.particles[write_idx] = p
                write_idx += 1
        self.active_count = write_idx

    def clear(self):
        """清空所有粒子"""
        self.active_count = 0

    @property
    def alive_particles(self):
        """返回所有存活粒子的迭代器"""
        for i in range(self.active_count):
            yield self.particles[i]

    @property
    def count(self) -> int:
        return self.active_count


def random_radial_velocity(speed: float, angle: float = None) -> Tuple[float, float]:
    """生成随机方向的径向速度"""
    if angle is None:
        angle = random.uniform(0, 2 * math.pi)
    return speed * math.cos(angle), speed * math.sin(angle)


def lerp_color(
    color1: Tuple[int, int, int],
    color2: Tuple[int, int, int],
    t: float,
) -> Tuple[int, int, int]:
    """在两个 BGR 颜色间线性插值"""
    t = max(0.0, min(1.0, t))
    return (
        int(color1[0] + (color2[0] - color1[0]) * t),
        int(color1[1] + (color2[1] - color1[1]) * t),
        int(color1[2] + (color2[2] - color1[2]) * t),
    )
