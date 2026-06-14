"""
千鸟特效 (Chidori) — V2 性能优化版

核心优化策略：
  - 半分辨率渲染（320×320 → resize到640×640），像素量减4倍
  - 辉光在最小buffer上做
  - 预分配所有临时buffer
  - 闪电分支数12→8，刷新60ms
  - 粒子数100→60
"""

import math
import random
import cv2
import numpy as np

from effects.base_effect import BaseEffect
from config import CHIDORI_BRANCHES


class Chidori(BaseEffect):
    """千鸟特效 V2 — 手掌白光 + 递归分叉雷电溢出"""

    def __init__(self):
        super().__init__()
        self.radius = 640
        self.num_main_branches = 10
        self._max_branch_depth = 2

        self._branch_timer = 0.0
        self._branch_interval = 0.06
        self._elapsed = 0.0
        self._lightning_tree = []

        # 半分辨率渲染尺寸
        self._half_R = self.radius // 2  # 320
        self._half_pad = 20
        self._half_size = (self._half_R + self._half_pad) * 2  # ~680

        # 预分配
        self._off_half = None   # 半分辨率离屏
        self._blue_half = None  # 半分辨率蓝色层
        self._glow_tiny = None  # 极小辉光buffer
        self._circle_mask = None  # 圆形alpha遮罩

    def _on_start(self):
        self._elapsed = 0.0
        self._branch_timer = 0.0
        self._lightning_tree = []

        s = self._half_size
        if self._off_half is None or self._off_half.shape[0] != s:
            self._off_half = np.zeros((s, s, 4), dtype=np.uint8)
            self._blue_half = np.zeros((s, s, 4), dtype=np.uint8)
            self._glow_tiny = np.zeros((s // 4, s // 4, 4), dtype=np.uint8)
            # 预计算圆形alpha遮罩
            Y, X = np.ogrid[:s, :s]
            cx, cy = s // 2, s // 2
            dist = np.sqrt((X - cx)**2 + (Y - cy)**2)
            # 遮罩半径 = _half_R + 小余量
            mask_r = self._half_R + 5
            self._circle_mask = np.clip((mask_r - dist) / 8.0, 0, 1).astype(np.float32)

    def update(self, timestamp):
        if self.phase in ("idle", "finished"):
            return
        if self._last_update_time is None:
            self._last_update_time = timestamp
        dt = min(timestamp - self._last_update_time, 0.1)
        self._last_update_time = timestamp
        if self.phase == "fading":
            self.alpha = max(0.0, self.alpha - dt * 2.0)
            if self.alpha <= 0:
                self.phase = "finished"
        self._elapsed += dt
        self.particle_pool.update(dt)
        self._update_particles(dt)

    def end(self):
        if self.phase == "active":
            self.phase = "fading"

    def _init_particles(self):
        self.particle_pool.clear()

    def _update_particles(self, dt):
        self._elapsed += dt
        need = 60 - self.particle_pool.count
        for _ in range(need):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(150, 500)
            vx = speed * math.cos(angle) + random.uniform(-60, 60)
            vy = speed * math.sin(angle) + random.uniform(-60, 60)
            b = random.randint(230, 255)
            g = random.randint(230, 255)
            r_val = random.randint(200, 255)
            life = random.uniform(0.04, 0.20)
            self.particle_pool.spawn(
                0.0, 0.0, vx, vy, life, life, random.uniform(1, 3), (b, g, r_val)
            )
        self._branch_timer += dt
        if self._branch_timer >= self._branch_interval:
            self._branch_timer = 0.0
            self._generate_lightning_tree()

    def _generate_lightning_tree(self):
        self._lightning_tree = []
        R = self._half_R  # 半分辨率半径
        for _ in range(self.num_main_branches):
            angle = random.uniform(0, 2 * math.pi)
            length = R * random.uniform(0.5, 1.0)
            self._grow_branch((0.0, 0.0), angle, length, 0, 3.0)

    def _grow_branch(self, start, angle, length, depth, parent_t):
        if depth > self._max_branch_depth or length < 6:
            return
        segs = random.randint(4, 8) if depth == 0 else random.randint(3, 5)
        seg_len = length / segs
        points = [start]
        ca = angle
        bt = max(1, parent_t * (0.6 if depth > 0 else 1.0))

        for i in range(segs):
            ca += random.uniform(-(0.4 + depth * 0.15), 0.4 + depth * 0.15)
            # 锯齿化：垂直偏移（perpendicular jitter）
            perp = random.uniform(-0.5, 0.5) * seg_len * 0.3
            perp_x = perp * math.cos(ca + math.pi / 2)
            perp_y = perp * math.sin(ca + math.pi / 2)
            dx = seg_len * random.uniform(0.6, 1.4) * math.cos(ca) + perp_x
            dy = seg_len * random.uniform(0.6, 1.4) * math.sin(ca) + perp_y
            prev = points[-1]
            points.append((prev[0] + dx, prev[1] + dy))
            # 子分支
            if 0 < i < segs - 1 and random.random() < 0.45:
                sa = ca + random.choice([-1, 1]) * random.uniform(0.5, 1.4)
                sl = length * random.uniform(0.25, 0.55)
                self._grow_branch(points[-1], sa, sl, depth + 1, bt)
            # 微型分支（细丝）
            if depth == 0 and random.random() < 0.35:
                ma = ca + random.choice([-1, 1]) * random.uniform(0.8, 1.6)
                self._grow_branch(points[-1], ma, random.uniform(6, 14), 2, 1.0)

        self._lightning_tree.append((points, bt, depth))

    # ================================================================
    #  渲染（半分辨率 → resize放大）
    # ================================================================

    def _render_impl(self, canvas, anchor_x, anchor_y, timestamp):
        alpha = self.alpha
        h, w = canvas.shape[:2]
        hs = self._half_size
        hcx = hs // 2
        hcy = hs // 2

        off = self._off_half
        off[:] = 0

        # ---- 1. 核心白光 ----
        self._draw_core_glow(off, hcx, hcy, alpha)

        # ---- 2. 闪电树（单遍白线 + 蓝弧叠加） ----
        self._draw_lightning(off, hcx, hcy, alpha)

        # ---- 3. 辉光 ----
        self._apply_glow(off)

        # ---- 4. 放大到全分辨率 ----
        full_size = hs * 2
        off_full = cv2.resize(off, (full_size, full_size), interpolation=cv2.INTER_LINEAR)

        # ---- 4.5 按手部缩放因子调整大小 ----
        hs_val = self.hand_scale
        if abs(hs_val - 1.0) > 0.05:
            scaled_size = max(64, int(full_size * hs_val))
            off_full = cv2.resize(off_full, (scaled_size, scaled_size),
                                  interpolation=cv2.INTER_LINEAR if hs_val > 1.0 else cv2.INTER_AREA)
            full_size = scaled_size

        # ---- 5. 粒子（直接画在主canvas上） ----
        hs_val = self.hand_scale
        for p in self.particle_pool.alive_particles:
            px = int(anchor_x + p.x * hs_val)
            py = int(anchor_y + p.y * hs_val)
            if px < 0 or px >= w or py < 0 or py >= h:
                continue
            fade = p.life_ratio * alpha * random.uniform(0.5, 1.0)
            sz = max(1, int(p.size * fade))
            cb = min(255, int(p.color[0] * fade))
            cg = min(255, int(p.color[1] * fade))
            cr = min(255, int(p.color[2] * fade))
            ca = min(255, int(160 * fade))
            if ca < 8:
                continue
            cv2.circle(canvas, (px, py), sz, (cb, cg, cr, ca), -1)

        # ---- 6. Alpha合成到主canvas ----
        cx_off = full_size // 2
        x1 = anchor_x - cx_off
        y1 = anchor_y - cx_off
        x2 = x1 + full_size
        y2 = y1 + full_size

        sx = max(0, -x1); sy = max(0, -y1)
        ex = min(full_size, full_size + (w - x2))
        ey = min(full_size, full_size + (h - y2))
        dx = max(0, x1); dy = max(0, y1)

        if dx >= w or dy >= h or sx >= ex or sy >= ey:
            return

        src = off_full[sy:ey, sx:ex]
        if src.shape[0] == 0 or src.shape[1] == 0:
            return
        dst = canvas[dy:dy + src.shape[0], dx:dx + src.shape[1]]
        if dst.shape[:2] != src.shape[:2]:
            return

        sa = src[:, :, 3:4]
        if sa.max() == 0:
            return
        sa_f = sa.astype(np.float32) * (1.0 / 255.0)
        inv_sa = 1.0 - sa_f
        dst[:, :, :3] = (src[:, :, :3].astype(np.float32) * sa_f +
                         dst[:, :, :3].astype(np.float32) * inv_sa).astype(np.uint8)
        dst[:, :, 3:4] = np.maximum(dst[:, :, 3:4], sa)

    # ---- 核心白光（半分辨率上直接画） ----

    def _draw_core_glow(self, off, cx, cy, alpha):
        pulse = 0.88 + 0.12 * math.sin(self._elapsed * 10)
        R = self._half_R

        tiny = self._glow_tiny
        tiny[:] = 0
        tc = tiny.shape[0] // 2

        # 大发光源（覆盖手掌）
        r1 = max(4, tc // 3)
        cv2.circle(tiny, (tc, tc), r1, (255, 255, 255, int(255 * alpha * pulse)), -1)

        # 第一层模糊：近距离锐利
        layer1 = cv2.GaussianBlur(tiny.copy(), (0, 0), sigmaX=6.0)
        layer1[:, :, 3] = cv2.GaussianBlur(layer1[:, :, 3], (0, 0), sigmaX=6.0)

        s = off.shape[0]
        glow1 = cv2.resize(layer1, (s, s), interpolation=cv2.INTER_LINEAR)

        # 叠加第一层（锐利，强）
        ga1 = glow1[:, :, 3:4].astype(np.float32) * (1.0 / 255.0)
        off[:, :, :3] = np.minimum(255, (
            off[:, :, :3].astype(np.float32) * (1 - ga1) +
            glow1[:, :, :3].astype(np.float32) * ga1 * 3.5
        )).astype(np.uint8)
        off[:, :, 3] = np.maximum(off[:, :, 3], glow1[:, :, 3])

        # 中心高亮点
        r_pure = max(3, int(R * 0.12))
        cv2.circle(off, (cx, cy), r_pure,
                   (255, 255, 255, int(255 * alpha * pulse)), -1)

    # ---- 闪电（半分辨率绘制） ----

    def _draw_lightning(self, off, cx, cy, alpha):
        hs = off.shape[0]
        blue = self._blue_half
        blue[:] = 0

        for points, thickness, depth in self._lightning_tree:
            df = 1.0 / (1.0 + depth * 0.5)
            la = df * alpha
            n = len(points)
            cm = int(min(255, 255 * la))
            am = int(min(255, 230 * la))

            for i in range(n - 1):
                x1 = int(cx + points[i][0])
                y1 = int(cy + points[i][1])
                x2 = int(cx + points[i + 1][0])
                y2 = int(cy + points[i + 1][1])
                if (x1 < 0 and x2 < 0) or (x1 >= hs and x2 >= hs):
                    continue
                if (y1 < 0 and y2 < 0) or (y1 >= hs and y2 >= hs):
                    continue

                t = max(1, int(thickness * (1.0 - i / (n * 1.5))))

                # 层1: 外层辉光（淡蓝，粗，模拟电离）
                gt = t + 6
                cv2.line(blue, (x1, y1), (x2, y2),
                         (int(min(255, 255 * la)), int(min(255, 160 * la)),
                          int(min(255, 30 * la)), int(min(255, 100 * la))), gt)

                # 层2: 主线（白色）
                cv2.line(off, (x1, y1), (x2, y2), (cm, cm, cm, am), t)

                # 层3: 高亮核心（1px纯白，随机闪烁）
                if random.random() > 0.30:
                    cv2.line(off, (x1, y1), (x2, y2),
                             (255, 255, 255, int(255 * la)), 1)

                # 蓝弧增强（画到blue层）
                bt = t + 5
                ba = int(min(255, 255 * la))
                ga_val = int(min(255, 180 * la))
                aa = int(min(255, 180 * la))
                cv2.line(blue, (x1, y1), (x2, y2), (ba, ga_val, 0, aa), bt)

        # np.maximum叠加蓝色
        off[:, :, 0] = np.maximum(off[:, :, 0], blue[:, :, 0])
        off[:, :, 1] = np.maximum(off[:, :, 1], blue[:, :, 1])
        off[:, :, 3] = np.maximum(off[:, :, 3], blue[:, :, 3])

    # ---- 辉光（极小buffer模糊） ----

    def _apply_glow(self, off):
        s = off.shape[0]
        # 只在已有alpha的区域添加辉光
        orig_alpha = off[:, :, 3].copy()
        # 缩到1/4，模糊，放大回来
        q = s // 4
        small = cv2.resize(off[:, :, :3], (q, q), interpolation=cv2.INTER_AREA)
        blurred = cv2.GaussianBlur(small, (0, 0), sigmaX=2.5)
        blurred[:, :, 0] = np.minimum(255, (blurred[:, :, 0].astype(np.int16) * 13 // 10))
        glow = cv2.resize(blurred, (s, s), interpolation=cv2.INTER_LINEAR)
        off[:, :, :3] = np.minimum(255, off[:, :, :3].astype(np.int16) +
                                    glow.astype(np.int16) * 3 // 10).astype(np.uint8)
        # 辉光不产生新alpha，只保留原有alpha
        off[:, :, 3] = orig_alpha
