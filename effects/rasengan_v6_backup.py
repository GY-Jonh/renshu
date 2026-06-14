"""
螺旋丸特效 (Rasengan) — V6：双倍漩涡 + 亮蓝色 + 无黑色背景
"""
import math, time, random, cv2, numpy as np
from effects.base_effect import BaseEffect
from config import RASENGAN_RADIUS, RASENGAN_ROTATION_SPEED
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection


class Rasengan(BaseEffect):
    _shared_sprite = None

    def __init__(self):
        super().__init__()
        self.rotation_speed = RASENGAN_ROTATION_SPEED
        self._R = RASENGAN_RADIUS * 2
        self._sprite_scale = 2
        self._ts = int(self._R * self._sprite_scale * 3.0) | 1
        self._render_ts = int(self._R * 3.0) | 1
        self._sprite = None
        self._elapsed = 0.0

    def _on_start(self):
        self.rotation_angle = 0.0
        self._elapsed = 0.0
        if Rasengan._shared_sprite is None:
            print("[螺旋丸] 正在预生成...)")
            t0 = time.time()
            Rasengan._shared_sprite = self._generate_sprite()
            print(f"[螺旋丸] 完成 ({time.time()-t0:.1f}s)")
        self._sprite = Rasengan._shared_sprite

    def _init_particles(self):
        """初始化能量溢出粒子（轨道+逃逸）"""
        self.particle_pool.clear()
        R = self._R
        # 轨道粒子 (40)
        for _ in range(40):
            angle = random.uniform(0, 2 * math.pi)
            r = R * random.uniform(0.80, 0.96)
            px = r * math.cos(angle)
            py = r * math.sin(angle)
            speed = random.uniform(100, 300)
            vx = speed * math.cos(angle) + random.uniform(-50, 50)
            vy = speed * math.sin(angle) + random.uniform(-50, 50)
            color = random.choice([(255,240,200),(255,220,180),(255,255,230),(240,255,200)])
            life = random.uniform(0.15, 0.5)
            self.particle_pool.spawn(px, py, vx, vy, life, life, random.uniform(1, 3), color)
        # 逃逸火花 (15) — 向外射出
        for _ in range(15):
            angle = random.uniform(0, 2 * math.pi)
            r = R * random.uniform(0.50, 0.80)
            px = r * math.cos(angle)
            py = r * math.sin(angle)
            speed = random.uniform(200, 500)
            vx = speed * math.cos(angle)
            vy = speed * math.sin(angle)
            color = (255, 250, 220)
            life = random.uniform(0.1, 0.3)
            self.particle_pool.spawn(px, py, vx, vy, life, life, random.uniform(0.5, 1.5), color)

    def _update_rotation(self, dt):
        self.rotation_angle += self.rotation_speed * dt
        self.rotation_angle %= 2.0 * math.pi

    def _update_particles(self, dt):
        """补充能量溢出粒子（轨道+逃逸）"""
        R = self._R
        # 杀死超出范围的逃逸粒子
        for p in self.particle_pool.alive_particles:
            dist = math.sqrt(p.x**2 + p.y**2)
            if dist > R * 1.4:
                p.life = 0
        need = 55 - self.particle_pool.count
        for _ in range(need):
            is_escape = random.random() < 0.3
            angle = random.uniform(0, 2 * math.pi)
            if is_escape:
                r = R * random.uniform(0.50, 0.80)
                speed = random.uniform(200, 500)
                color = (255, 250, 220)
                life = random.uniform(0.08, 0.2)
                sz = random.uniform(0.5, 1.5)
            else:
                r = R * random.uniform(0.80, 0.96)
                speed = random.uniform(100, 300)
                color = random.choice([(255,240,200),(255,220,180),(255,255,230),(240,255,200)])
                life = random.uniform(0.15, 0.4)
                sz = random.uniform(1, 3)
            px = r * math.cos(angle)
            py = r * math.sin(angle)
            vx = speed * math.cos(angle) + random.uniform(-50, 50)
            vy = speed * math.sin(angle) + random.uniform(-50, 50)
            self.particle_pool.spawn(px, py, vx, vy, life, life, sz, color)

    def update(self, timestamp):
        """覆盖基类：不依赖计时器自动结束，由状态机控制生命周期"""
        if self.phase in ("idle", "finished"):
            return
        if self._last_update_time is None:
            self._last_update_time = timestamp
        dt = min(timestamp - self._last_update_time, 0.1)
        self._last_update_time = timestamp
        if self.phase == "fading":
            self.alpha = max(0.0, self.alpha - dt * 2.0)  # ~0.5s 淡出
            if self.alpha <= 0:
                self.phase = "finished"
        self._elapsed += dt
        self._update_rotation(dt)
        self.particle_pool.update(dt)
        self._update_particles(dt)

    def end(self):
        """手动触发结束：开始缩小+淡出"""
        if self.phase == "active":
            self.phase = "fading"

    def _generate_sprite(self):
        R = self._R * self._sprite_scale
        ts = self._ts
        dpi = 120
        fig = plt.figure(figsize=(ts/dpi, ts/dpi), dpi=dpi)
        fig.patch.set_alpha(0)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(-R*1.1, R*1.1)
        ax.set_ylim(-R*1.1, R*1.1)
        ax.set_aspect('equal')
        ax.axis('off')
        segs, cols, lws = [], [], []
        np.random.seed(42)
        for ci in range(20):
            ca = np.random.uniform(0, 2*math.pi)
            for _ in range(np.random.randint(12, 20)):
                sa = ca + np.random.uniform(-0.35, 0.35)
                turns = np.random.uniform(3.0, 5.0)
                mr = np.random.uniform(0.85, 0.98)
                n = np.random.randint(80, 150)
                t = np.linspace(0, 1, n)
                th = t * turns * math.pi + sa
                r = R * (0.02 + t * mr)
                x, y = r*np.cos(th), r*np.sin(th)
                pts = np.column_stack([x, y])
                for i in range(n-1):
                    segs.append([pts[i], pts[i+1]])
                    f = (i+1)/n
                    cols.append((1.0, 1.0, 1.0, 0.12+f*0.82))
                    lws.append(0.3+f*2.8)
        for _ in range(60):
            sa = np.random.uniform(0, 2*math.pi)
            n = np.random.randint(15, 35)
            t = np.linspace(0, 1, n)
            th = t * 0.5 * math.pi + sa
            r = R * t * np.random.uniform(0.1, 0.35)
            x, y = r*np.cos(th), r*np.sin(th)
            pts = np.column_stack([x, y])
            for i in range(n-1):
                segs.append([pts[i], pts[i+1]])
                f = (i+1)/n
                cols.append((1.0, 1.0, 1.0, 0.1+f*0.85))
                lws.append(0.3+f*2.0)  # 更粗短辐射线
        lc = LineCollection(segs, colors=cols, linewidths=lws)
        lc.set_capstyle('round')
        lc.set_joinstyle('round')
        ax.add_collection(lc)
        fig.canvas.draw()
        w, h = fig.canvas.get_width_height()
        try:
            buf = fig.canvas.tostring_argb()
            rgba = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)
            rgba = np.roll(rgba, shift=-1, axis=2)
        except Exception:
            buf = fig.canvas.tostring_rgb()
            rgb = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 3)
            a = np.clip(rgb.max(axis=2).astype(np.float32)*1.8, 0, 255).astype(np.uint8)
            rgba = np.zeros((h, w, 4), dtype=np.uint8)
            rgba[:,:,:3] = rgb; rgba[:,:,3] = a
        plt.close(fig)
        sp = cv2.resize(rgba, (self._render_ts, self._render_ts), interpolation=cv2.INTER_AREA)
        sp[:,:,:3] = cv2.GaussianBlur(sp[:,:,:3], (0,0), sigmaX=1.0, sigmaY=1.0)
        return sp

    def _render_tex(self, rot, scale=1.0):
        s_orig = self._render_ts
        R_orig = self._R
        # 缩小：同步减小纹理尺寸和效果半径，保持颜色不变
        if scale >= 1.0:
            s = s_orig
            R = R_orig
        else:
            s = max(3, int(s_orig * scale) | 1)
            R = R_orig * scale
        tex = np.zeros((s, s, 4), dtype=np.float32)
        cx = cy = s // 2
        x = np.arange(s, dtype=np.float32) - cx
        y = np.arange(s, dtype=np.float32) - cy
        xx, yy = np.meshgrid(x, y)
        rn = np.sqrt(xx**2 + yy**2) / R

        # === 三段式动画爆发系数（增强混乱度） ===
        burst = 1.0
        if self._elapsed < 0.3:
            t = self._elapsed / 0.3
            burst = 1.0 + 0.35 * (1.0 - t)  # 爆发期 1.35→1.0
        elif self._elapsed < 1.2:
            t_env = self._elapsed * 6.0
            spike_1 = 0.05 * math.sin(t_env)
            spike_2 = 0.03 * max(0, math.sin(t_env * 3.7)) ** 6
            spike_3 = 0.02 * max(0, math.sin(t_env * 5.3 + 1.0)) ** 4
            burst = 1.0 + spike_1 + spike_2 + spike_3

        # === 3D 球体光照 ===
        rn_clip = np.minimum(rn, 1.0)
        sphere_z = np.sqrt(1.0 - rn_clip**2)
        theta = np.arctan2(yy, xx)

        # === 球体悬浮阴影 ===
        shadow_r = R * 0.06
        shadow_dx, shadow_dy = int(shadow_r * 1.2), int(shadow_r * 1.6)
        shadow = np.zeros((s, s, 4), dtype=np.float32)
        shadow_mask = (sphere_z > 0.05).astype(np.float32)
        shadow[:, :, 0] = 15 * shadow_mask
        shadow[:, :, 1] = 8 * shadow_mask
        shadow[:, :, 2] = 4 * shadow_mask
        shadow[:, :, 3] = 100 * shadow_mask * burst
        shadow = cv2.GaussianBlur(shadow, (0, 0), sigmaX=8.0, sigmaY=8.0)
        off_m = np.float32([[1, 0, shadow_dx], [0, 1, shadow_dy]])
        shadow = cv2.warpAffine(shadow, off_m, (s, s),
                                borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        tex = np.maximum(tex, shadow)

        # 基础光晕：球体表面亮度（中心亮、边缘暗）— 鲜艳青蓝色
        g = sphere_z ** 1.3
        tex[:, :, 0] += np.clip(255 * g * burst, 0, 255)     # B: 255
        tex[:, :, 1] += np.clip(230 * g * burst, 0, 255)     # G: 180→230
        tex[:, :, 2] += np.clip(150 * g * burst, 0, 255)     # R: 30→150
        tex[:, :, 3] = np.maximum(tex[:, :, 3], g * burst * 255)

        # === 暗色放射条纹（非谐波频率，避免规则感） ===
        num_rays = 18
        ray_angle = theta * num_rays + 0.4 * np.sin(theta * 3.7 + rot * 1.5) + \
                    0.25 * np.sin(theta * 5.3 + rot * 2.3) + \
                    0.15 * np.sin(theta * 7.1 * rn)
        rays = np.maximum(0, np.cos(ray_angle)) ** 24
        ray_mask = (rn > 0.15) & (rn < 0.90)
        rays = rays * ray_mask * 0.55 * burst
        dark_factor = 1.0 - rays
        tex[:,:,:3] *= dark_factor[:,:,np.newaxis]
        tex[:,:,3] *= dark_factor

        # Fresnel 边缘辉光
        fresnel = (1.0 - sphere_z) ** 1.5
        fresnel *= np.clip((1.02 - rn) / 0.04, 0, 1)
        tex[:, :, 0] = np.maximum(tex[:, :, 0], 250 * fresnel * burst)   # 220→250
        tex[:, :, 1] = np.maximum(tex[:, :, 1], 245 * fresnel * burst)   # 200→245
        tex[:, :, 2] = np.maximum(tex[:, :, 2], 220 * fresnel * burst)   # 100→220
        tex[:, :, 3] = np.maximum(tex[:, :, 3], fresnel * 0.6 * burst * 255)

        # 高光反射
        sx = xx / R + 0.35
        sy = yy / R + 0.45
        specular = np.exp(-(sx**2 + sy**2) * 12.0)
        tex[:, :, 0] = np.maximum(tex[:, :, 0], 255 * specular * burst)
        tex[:, :, 1] = np.maximum(tex[:, :, 1], 250 * specular * burst)
        tex[:, :, 2] = np.maximum(tex[:, :, 2], 210 * specular * burst)
        tex[:, :, 3] = np.maximum(tex[:, :, 3], specular * burst * 255)

        # === 漩涡光臂（4条蓝色）===
        spiral_angle = (theta + rot * 0.3) * 4 + rn * 6.0 * np.pi
        spiral = np.maximum(0.0, np.cos(spiral_angle)) ** 6
        spiral_vis = np.where(rn < 1.0, 1.0, 0.0).astype(np.float32)
        spiral *= spiral_vis * burst * 0.35
        tex[:, :, 0] = np.maximum(tex[:, :, 0], 255 * spiral)  # 240→255
        tex[:, :, 1] = np.maximum(tex[:, :, 1], 240 * spiral)  # 200→240
        tex[:, :, 2] = np.maximum(tex[:, :, 2], 180 * spiral)  # 80→180
        tex[:, :, 3] = np.maximum(tex[:, :, 3], spiral * 220)

        # === 白色能量细丝（3层不同频率，避免规则感） ===
        filament_configs = [
            (9,  0.50, 7.0, 0.12),
            (13, 0.35, 9.0, 0.18),
            (5,  0.20, 5.0, 0.08),
        ]
        for n_arms, weight, pitch, jitter in filament_configs:
            ang = theta * n_arms + rn * pitch * np.pi + rot * 1.5
            ang += jitter * np.sin(rot * (2.0 + 0.5 * n_arms) + theta * (1.5 + 0.3 * n_arms))
            fv = np.maximum(0, np.cos(ang)) ** 20
            fv *= np.clip(1.0 - (rn - 0.10) / 0.82, 0, 1)
            fv[rn < 0.10] = 0
            w = weight * burst
            tex[:,:,0] = np.maximum(tex[:,:,0], fv * 255 * w)
            tex[:,:,1] = np.maximum(tex[:,:,1], fv * 248 * w)
            tex[:,:,2] = np.maximum(tex[:,:,2], fv * 235 * w)
            tex[:,:,3] = np.maximum(tex[:,:,3], fv * 0.55 * 255 * w)

        # === 漩涡纤维sprite ===
        if self._sprite is not None:
            rot_d = math.degrees(rot)
            m = cv2.getRotationMatrix2D((cx, cy), rot_d, 1.0)
            rot_ = cv2.warpAffine(self._sprite, m, (s, s), flags=cv2.INTER_LINEAR,
                                  borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
            fg = rot_[:, :, :3].astype(np.float32)
            a = rot_[:, :, 3].astype(np.float32) / 255.0
            sphere_env = sphere_z ** 0.2
            a = a * sphere_env
            targets = [255.0, 220.0, 150.0]  # [255,119,0]→[255,220,150] 暖蓝白
            for c in range(3):
                sprite_val = fg[:, :, c] * a * (targets[c] / 255.0) * burst
                tex[:, :, c] = np.maximum(tex[:, :, c], sprite_val)
            tex[:, :, 3] = np.maximum(tex[:, :, 3], a * burst * 255)

        # === 表面能量涟漪（打破光滑抛光感） ===
        ripple_1 = np.sin(theta * 5.0 + rn * 10.0 + rot * 3.0)
        ripple_2 = np.sin(theta * 7.0 + rn * 14.0 + rot * 2.0 + 1.2)
        ripple_3 = np.sin(theta * 11.0 + rn * 6.0 - rot * 4.0)
        energy_ripple = 0.7 + 0.10 * ripple_1 + 0.08 * ripple_2 + 0.06 * ripple_3
        energy_ripple[rn > 1.0] = 1.0
        tex[:,:,:3] *= energy_ripple[:,:,np.newaxis]

        # === 同心能量环（3条高斯软边缘，避免玉层感） ===
        ring_positions = [0.32, 0.54, 0.76]
        ring_widths    = [0.030, 0.028, 0.025]
        ring_weights   = [0.50, 0.38, 0.25]
        for i, (rp, rw, rwgt) in enumerate(zip(ring_positions, ring_widths, ring_weights)):
            rp_pulse = rp + 0.012 * math.sin(rot * 1.3 + i * 2.1)
            ring = np.exp(-((rn - rp_pulse) / rw) ** 2)
            ring *= 0.55 + 0.45 * np.abs(np.cos(theta * (2 + i) + rot * (0.5 + 0.3 * i)))
            ring *= np.clip(1.0 - (rn - 0.15) / 0.85, 0, 1)
            ring_val = ring * rwgt * burst
            tex[:,:,0] = np.maximum(tex[:,:,0], ring_val * 255)
            tex[:,:,1] = np.maximum(tex[:,:,1], ring_val * 230)
            tex[:,:,2] = np.maximum(tex[:,:,2], ring_val * 170)
            tex[:,:,3] = np.maximum(tex[:,:,3], ring_val * 0.45 * 255)

        # === 核心（放大+闪烁尖峰） ===
        core_pulse = 0.80 + 0.20 * math.sin(rot * 5.0 + self._elapsed * 3.0)
        spike = 1.0 + 0.3 * max(0, math.sin(rot * 11.0 + self._elapsed * 7.0)) ** 8
        core_pulse *= spike
        core = rn < 0.06
        tex[core, :3] = 255 * core_pulse
        tex[core, 3] = 255
        gc = (rn >= 0.06) & (rn < 0.20)
        f = np.clip(1.0 - (rn[gc] - 0.06) / 0.14, 0, 1)
        tex[gc, 0] = np.maximum(tex[gc, 0], 255 * f * core_pulse)
        tex[gc, 1] = np.maximum(tex[gc, 1], (230 + 25 * f) * f * core_pulse)
        tex[gc, 2] = np.maximum(tex[gc, 2], (180 + 70 * f) * f * core_pulse)
        tex[gc, 3] = np.maximum(tex[gc, 3], f * core_pulse * 255)

        # === 辉光模糊 ===
        ci = tex[:, :, :3].copy()
        pulse_amp = 0.15 * burst
        pulse = 1.0 - pulse_amp + pulse_amp * 2.0 * math.sin(rot * 3.0)
        wide = cv2.GaussianBlur(ci, (0, 0), sigmaX=5.0, sigmaY=5.0)
        tex[:, :, :3] = np.maximum(tex[:, :, :3], wide * 0.55 * pulse * burst)
        b = cv2.GaussianBlur(ci, (0, 0), sigmaX=3.5, sigmaY=3.5)
        tex[:, :, :3] = np.maximum(tex[:, :, :3], b * 0.70 * pulse * burst)
        s_ = cv2.GaussianBlur(ci, (0, 0), sigmaX=1.5, sigmaY=1.5)
        tex[:, :, :3] = np.maximum(tex[:, :, :3], s_ * 0.35 * pulse * burst)
        ac = tex[:, :, 3].astype(np.float32)
        ab = cv2.GaussianBlur(ac, (0, 0), sigmaX=3.0, sigmaY=3.0)
        tex[:, :, 3] = np.maximum(ac, ab * 0.5 * burst)

        # === 旋转运动模糊（增强漩涡拖尾感） ===
        if s >= 32:
            rot_blur_deg = 3.5
            M_blur = cv2.getRotationMatrix2D((cx, cy), rot_blur_deg, 1.0)
            tex_rotated = cv2.warpAffine(tex, M_blur, (s, s),
                                         borderMode=cv2.BORDER_CONSTANT,
                                         borderValue=(0, 0, 0, 0))
            blend = 0.35 * burst
            tex[:,:,:3] = np.maximum(tex[:,:,:3], tex_rotated[:,:,:3] * blend)
            tex[:,:,3] = np.maximum(tex[:,:,3], tex_rotated[:,:,3] * blend)
            M_blur2 = cv2.getRotationMatrix2D((cx, cy), -rot_blur_deg * 0.6, 1.0)
            tex_rotated2 = cv2.warpAffine(tex, M_blur2, (s, s),
                                          borderMode=cv2.BORDER_CONSTANT,
                                          borderValue=(0, 0, 0, 0))
            tex[:,:,:3] = np.maximum(tex[:,:,:3], tex_rotated2[:,:,:3] * blend * 0.6)

        # === 透明处理 ===
        dark = (tex[:, :, :3].max(axis=2) < 15) & (tex[:, :, 3] < 25)
        tex[dark, 3] = 0
        tex[rn > 1.15, :] = 0
        tex[:, :, :3] = np.clip(tex[:, :, :3], 0, 255)
        tex[:, :, 3] = np.clip(tex[:, :, 3], 0, 255)
        return tex.astype(np.uint8)

    def _render_impl(self, canvas, anchor_x, anchor_y, timestamp):
        R = self._R
        rot = self.rotation_angle
        h, w = canvas.shape[:2]
        if anchor_x < -R*2 or anchor_x > w+R*2 or anchor_y < -R*2 or anchor_y > h+R*2:
            return
        # 传入 alpha 作为缩放：淡出时同步缩小 + 透明度减淡
        tex = self._render_tex(rot, scale=self.alpha)
        ts = tex.shape[0]; half = ts//2
        x1,y1 = anchor_x-half, anchor_y-half
        x2,y2 = anchor_x+half, anchor_y+half
        t1 = max(0,-x1); t2 = max(0,-y1)
        t3 = min(ts, ts+(w-x2)); t4 = min(ts, ts+(h-y2))
        c1 = max(0,x1); c2 = max(0,y1)
        c3 = min(w,x2); c4 = min(h,y2)
        if c1>=c3 or c2>=c4: return
        tc = tex[t2:t4, t1:t3]
        roi = canvas[c2:c4, c1:c3]
        tc = tc[:roi.shape[0], :roi.shape[1]]
        if tc.shape[0]==0 or tc.shape[1]==0: return
        # 直接写入全彩 RGBA（不预乘 alpha 到 RGB，由渲染器做最终合成）
        out = np.clip(tc, 0, 255).astype(np.uint8)
        if self.alpha < 1.0:
            # 淡出时独立缩 alpha 通道，保持 RGB 颜色亮度不变
            out[:, :, 3] = np.clip(out[:, :, 3].astype(np.float32) * self.alpha, 0, 255).astype(np.uint8)
        canvas[c2:c4, c1:c3] = out

        # === 能量溢出粒子（绘制在主纹理之上） ===
        for p in self.particle_pool.alive_particles:
            px = int(anchor_x + p.x)
            py = int(anchor_y + p.y)
            size = max(1, int(p.size * p.life_ratio * self.alpha))
            # 闪烁抖动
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
