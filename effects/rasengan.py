"""
螺旋丸特效 (Rasengan) — V7：参考图纹理方案

使用预渲染的漩涡参考图作为动态纹理，通过旋转动画实现漩涡效果。
100%还原参考图视觉效果。

渲染管线：
  1. 加载参考图纹理（启动时一次）
  2. 旋转纹理（每帧不同角度）
  3. 亮度→Alpha提取（黑色区域透明）
  4. 圆形遮罩裁剪
  5. 蓝色叠加层（增强蓝色调）
  6. 核心脉冲白光
  7. 辉光模糊 + 边缘清理
"""
import math, os, time, random, cv2, numpy as np
from effects.base_effect import BaseEffect
from config import RASENGAN_RADIUS, RASENGAN_ROTATION_SPEED


# 纹理路径（相对于项目根目录）
_TEX_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                         'assets', 'rasengan_vortex.png')


class Rasengan(BaseEffect):
    """螺旋丸 — 参考图纹理旋转方案"""

    def __init__(self):
        super().__init__()
        self.rotation_speed = RASENGAN_ROTATION_SPEED
        self._R = RASENGAN_RADIUS * 2
        self._render_ts = int(self._R * 3.0) | 1  # 纹理尺寸 ~421
        self._elapsed = 0.0
        self._vortex_bgr = None  # 预加载的纹理（BGR, uint8）

    def _on_start(self):
        """启动时加载纹理"""
        self.rotation_angle = 0.0
        self._elapsed = 0.0
        if self._vortex_bgr is None:
            if os.path.exists(_TEX_PATH):
                img = cv2.imread(_TEX_PATH)
                if img is not None:
                    # 缩放到渲染尺寸
                    self._vortex_bgr = cv2.resize(img, (self._render_ts, self._render_ts),
                                                  interpolation=cv2.INTER_AREA)
                    print(f"[螺旋丸] 纹理加载成功: {self._vortex_bgr.shape}")
                else:
                    print("[螺旋丸] 纹理读取失败")
            else:
                print(f"[螺旋丸] 纹理文件不存在: {_TEX_PATH}")

    def _init_particles(self):
        """能量溢出粒子"""
        self.particle_pool.clear()
        R = self._R
        for _ in range(25):
            angle = random.uniform(0, 2 * math.pi)
            r = R * random.uniform(0.80, 0.96)
            px, py = r * math.cos(angle), r * math.sin(angle)
            speed = random.uniform(100, 280)
            vx = speed * math.cos(angle) + random.uniform(-40, 40)
            vy = speed * math.sin(angle) + random.uniform(-40, 40)
            color = random.choice([(255,240,200),(255,220,180),(255,255,230),(240,255,200)])
            life = random.uniform(0.2, 0.5)
            self.particle_pool.spawn(px, py, vx, vy, life, life, random.uniform(1, 3), color)
        for _ in range(8):
            angle = random.uniform(0, 2 * math.pi)
            r = R * random.uniform(0.50, 0.80)
            px, py = r * math.cos(angle), r * math.sin(angle)
            speed = random.uniform(200, 450)
            vx, vy = speed * math.cos(angle), speed * math.sin(angle)
            color = (255, 250, 220)
            life = random.uniform(0.1, 0.3)
            self.particle_pool.spawn(px, py, vx, vy, life, life, random.uniform(0.5, 1.5), color)

    def _update_rotation(self, dt):
        self.rotation_angle += self.rotation_speed * dt
        self.rotation_angle %= 2.0 * math.pi

    def _update_particles(self, dt):
        R = self._R
        for p in self.particle_pool.alive_particles:
            if math.sqrt(p.x**2 + p.y**2) > R * 1.4:
                p.life = 0
        need = 33 - self.particle_pool.count
        for _ in range(need):
            is_escape = random.random() < 0.25
            angle = random.uniform(0, 2 * math.pi)
            if is_escape:
                r = R * random.uniform(0.50, 0.80)
                speed = random.uniform(200, 450)
                color = (255, 250, 220)
                life = random.uniform(0.08, 0.2)
                sz = random.uniform(0.5, 1.5)
            else:
                r = R * random.uniform(0.80, 0.96)
                speed = random.uniform(100, 280)
                color = random.choice([(255,240,200),(255,220,180),(255,255,230),(240,255,200)])
                life = random.uniform(0.15, 0.4)
                sz = random.uniform(1, 3)
            px, py = r * math.cos(angle), r * math.sin(angle)
            vx = speed * math.cos(angle) + random.uniform(-40, 40)
            vy = speed * math.sin(angle) + random.uniform(-40, 40)
            self.particle_pool.spawn(px, py, vx, vy, life, life, sz, color)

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
        self._update_rotation(dt)
        self.particle_pool.update(dt)
        self._update_particles(dt)

    def end(self):
        if self.phase == "active":
            self.phase = "fading"

    # =================================================================
    #  核心渲染（纹理旋转方案）
    # =================================================================

    def _render_tex(self, rot, scale=1.0):
        """
        渲染纹理方案：
        1. 旋转预加载的漩涡纹理
        2. 亮度→Alpha（黑色区域变透明）
        3. 圆形遮罩
        4. 蓝色叠加
        5. 核心白光
        6. 辉光+清理
        """
        s_orig = self._render_ts
        R_orig = self._R
        if scale >= 1.0:
            s = s_orig
            R = R_orig
        else:
            s = max(3, int(s_orig * scale) | 1)
            R = R_orig * scale

        tex = np.zeros((s, s, 4), dtype=np.float32)
        cx = cy = s // 2

        # 坐标网格
        x = np.arange(s, dtype=np.float32) - cx
        y = np.arange(s, dtype=np.float32) - cy
        xx, yy = np.meshgrid(x, y)
        rn = np.sqrt(xx**2 + yy**2) / R

        if self._vortex_bgr is not None:
            # ---- 步骤1: 旋转纹理 ----
            rot_deg = math.degrees(rot)
            M = cv2.getRotationMatrix2D((self._render_ts // 2, self._render_ts // 2),
                                        rot_deg, 1.0)
            # 如果缩放后尺寸不同，需要先缩放纹理
            if s != self._render_ts:
                vortex_scaled = cv2.resize(self._vortex_bgr, (s, s), interpolation=cv2.INTER_LINEAR)
                M = cv2.getRotationMatrix2D((cx, cy), rot_deg, 1.0)
                rotated = cv2.warpAffine(vortex_scaled, M, (s, s),
                                         borderMode=cv2.BORDER_CONSTANT,
                                         borderValue=(0, 0, 0))
            else:
                rotated = cv2.warpAffine(self._vortex_bgr, M, (s, s),
                                         borderMode=cv2.BORDER_CONSTANT,
                                         borderValue=(0, 0, 0))

            # BGR → float
            vortex_f = rotated.astype(np.float32)

            # ---- 步骤2: 亮度→Alpha ----
            # 用最大通道值作为亮度（黑色=0=透明，白色=255=不透明）
            brightness = vortex_f.max(axis=2)  # (s, s)
            alpha_from_bright = np.clip(brightness / 255.0, 0, 1)

            # 增强对比：让暗区更透明，亮区更不透明
            alpha_from_bright = np.where(alpha_from_bright < 0.08, 0,
                                         np.clip(alpha_from_bright * 1.3, 0, 1))

            # ---- 步骤3: 圆形遮罩 ----
            # 柔和边缘（rn=0.90→1.05 渐变为0）
            circle_mask = np.clip((1.08 - rn) / 0.18, 0, 1)
            final_alpha = alpha_from_bright * circle_mask

            # ---- 写入纹理 ----
            tex[:, :, :3] = vortex_f  # RGB保持原色
            tex[:, :, 3] = final_alpha * 255.0

            # ---- 步骤4: 蓝色叠加层（增强蓝色调，让AR下更蓝） ----
            blue_overlay = np.zeros((s, s, 3), dtype=np.float32)
            # 从中心到边缘：轻微蓝色叠加
            blue_strength = np.clip(rn / 0.8, 0, 1) * 0.20 * circle_mask
            blue_overlay[:, :, 0] = 200 * blue_strength  # B
            blue_overlay[:, :, 1] = 150 * blue_strength  # G
            blue_overlay[:, :, 2] = 40 * blue_strength   # R
            # 叠加蓝色（仅在有alpha的区域）
            has_alpha = final_alpha > 0.05
            tex[has_alpha, :3] = np.minimum(255, tex[has_alpha, :3] + blue_overlay[has_alpha])

        # ---- 步骤5: 核心脉冲白光 ----
        core_pulse = 0.85 + 0.15 * math.sin(rot * 5.0 + self._elapsed * 3.0)
        core_mask = rn < 0.06
        tex[core_mask, :3] = 255 * core_pulse
        tex[core_mask, 3] = 255

        # 核心过渡区
        gc = (rn >= 0.06) & (rn < 0.18)
        f = np.clip(1.0 - (rn[gc] - 0.06) / 0.12, 0, 1)
        tex[gc, 0] = np.maximum(tex[gc, 0], 255 * f * core_pulse)
        tex[gc, 1] = np.maximum(tex[gc, 1], 255 * f * core_pulse)
        tex[gc, 2] = np.maximum(tex[gc, 2], 255 * f * core_pulse)
        tex[gc, 3] = np.maximum(tex[gc, 3], f * 255)

        # ---- 步骤6: 辉光模糊 + 边缘清理 ----
        glow = cv2.GaussianBlur(tex[:, :, :3], (0, 0), sigmaX=5.0)
        tex[:, :, :3] = np.maximum(tex[:, :, :3], glow * 0.30)

        alpha_glow = cv2.GaussianBlur(tex[:, :, 3].astype(np.float32), (0, 0), sigmaX=4.0)
        tex[:, :, 3] = np.maximum(tex[:, :, 3], alpha_glow * 0.35)

        # 球体外透明
        tex[rn > 1.10, :] = 0

        tex[:, :, :3] = np.clip(tex[:, :, :3], 0, 255)
        tex[:, :, 3] = np.clip(tex[:, :, 3], 0, 255)

        return tex.astype(np.uint8)

    # =================================================================
    #  合成
    # =================================================================

    def _render_impl(self, canvas, anchor_x, anchor_y, timestamp):
        R = self._R
        rot = self.rotation_angle
        h, w = canvas.shape[:2]

        # 手部缩放
        hs = self.hand_scale
        if anchor_x < -R*2 or anchor_x > w+R*2 or anchor_y < -R*2 or anchor_y > h+R*2:
            return

        tex = self._render_tex(rot, scale=self.alpha)

        # 按手部缩放因子调整纹理大小
        if abs(hs - 1.0) > 0.05:
            new_ts = max(32, int(tex.shape[0] * hs))
            tex = cv2.resize(tex, (new_ts, new_ts),
                             interpolation=cv2.INTER_LINEAR if hs > 1.0 else cv2.INTER_AREA)

        ts = tex.shape[0]; half = ts // 2

        x1, y1 = anchor_x - half, anchor_y - half
        x2, y2 = anchor_x + half, anchor_y + half
        t1 = max(0, -x1); t2 = max(0, -y1)
        t3 = min(ts, ts + (w - x2)); t4 = min(ts, ts + (h - y2))
        c1 = max(0, x1); c2 = max(0, y1)
        c3 = min(w, x2); c4 = min(h, y2)
        if c1 >= c3 or c2 >= c4:
            return

        tc = tex[t2:t4, t1:t3]
        roi = canvas[c2:c4, c1:c3]
        tc = tc[:roi.shape[0], :roi.shape[1]]
        if tc.shape[0] == 0 or tc.shape[1] == 0:
            return

        out = np.clip(tc, 0, 255).astype(np.uint8)
        if self.alpha < 1.0:
            out[:, :, 3] = np.clip(out[:, :, 3].astype(np.float32) * self.alpha, 0, 255).astype(np.uint8)
        canvas[c2:c4, c1:c3] = out

        # 能量溢出粒子
        for p in self.particle_pool.alive_particles:
            px = int(anchor_x + p.x * hs)
            py = int(anchor_y + p.y * hs)
            size = max(1, int(p.size * p.life_ratio * self.alpha))
            if random.random() < 0.3:
                size = max(1, size + random.randint(1, 2))
            fade = p.life_ratio * self.alpha * 0.7
            cb = int(min(255, p.color[0] * fade))
            cg = int(min(255, p.color[1] * fade))
            cr = int(min(255, p.color[2] * fade))
            ca = int(min(255, 255 * fade))
            if ca < 5:
                continue
            cv2.circle(canvas, (px, py), size, (cb, cg, cr, ca), -1)
