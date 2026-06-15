"""
装扮叠加模块 — 支持鸣人（螺旋丸）和佐助（千鸟）模式

使用真实素材（PNG透明背景）叠加+程序绘制特效。
"""

import math
import cv2
import numpy as np
from typing import Optional, Tuple

from body_tracker import BodyLandmarks, FaceLandmarks


ASSETS_DIR = None  # 将在初始化时设置


class CostumeOverlay:
    """装扮叠加渲染器 — 支持鸣人/佐助两种模式"""

    def __init__(self, assets_dir: str = "assets"):
        global ASSETS_DIR
        ASSETS_DIR = assets_dir
        self._hair: Optional[np.ndarray] = None       # 鸣人金发
        self._sasuke_hair: Optional[np.ndarray] = None # 佐助黑发
        self._headband: Optional[np.ndarray] = None
        self._sharingan_eye: Optional[np.ndarray] = None  # 写轮眼图片

        self.alpha: float = 0.0
        self._target_alpha: float = 0.0
        self._fade_speed: float = 3.0
        self._mode: str = "rasengan"  # "rasengan"=鸣人, "chidori"=佐助

        # resize 缓存（避免每帧 resize 大图）
        self._cache: dict = {}

    def load_assets(self):
        """加载真实素材PNG — 预缩小到最大 512px"""
        import os
        MAX_DIM = 512  # 预缩小上限

        def load(name):
            path = os.path.join(ASSETS_DIR, name)
            if not os.path.exists(path):
                print(f"[Costume] 素材缺失: {path}")
                return None
            img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
            if img is None:
                print(f"[Costume] 加载失败: {path}")
                return None
            if img.shape[2] == 3:
                img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
            # 预缩小
            h, w = img.shape[:2]
            if max(h, w) > MAX_DIM:
                scale = MAX_DIM / max(h, w)
                new_w, new_h = int(w * scale), int(h * scale)
                img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
                print(f"[Costume] 加载(预缩小): {name} ({new_w}x{new_h})")
            else:
                print(f"[Costume] 加载: {name} ({w}x{h})")
            return img

        self._hair = load("naruto_hair_ck.png")
        self._sasuke_hair = load("sasuke_hair_ck.png")
        self._headband = load("naruto_headband_ck.png")
        self._sharingan_eye = load("sharingan_eye_ck.png")
        print(f"[Costume] 素材加载完成")

    def _get_resized(self, key: str, asset, target_w, target_h):
        """带缓存的 resize — 目标尺寸不变时直接返回缓存"""
        if asset is None:
            return None
        cached = self._cache.get(key)
        if cached is not None:
            cw, ch = cached.shape[1], cached.shape[0]
            if abs(cw - target_w) <= 4 and abs(ch - target_h) <= 4:
                return cached  # 尺寸基本不变，复用
        resized = cv2.resize(asset, (target_w, target_h),
                            interpolation=cv2.INTER_LINEAR)
        self._cache[key] = resized
        return resized

    def set_active(self, active: bool, jutsu_type: str = "rasengan"):
        """
        设置激活状态和装扮模式
        Args:
            active: 是否激活
            jutsu_type: "rasengan"(鸣人) 或 "chidori"(佐助)
        """
        self._mode = jutsu_type
        self._target_alpha = 1.0 if active else 0.0

    def update(self, dt: float):
        if self.alpha < self._target_alpha:
            self.alpha = min(self._target_alpha, self.alpha + dt * self._fade_speed)
        elif self.alpha > self._target_alpha:
            self.alpha = max(self._target_alpha, self.alpha - dt * self._fade_speed)

    def render(self, frame, body, face, original):
        if self.alpha <= 0.01:
            return frame
        if face is None:
            return frame

        a = self.alpha

        if self._mode == "chidori":
            # ========== 佐助装扮（千鸟） ==========
            if face is not None:
                self._render_sasuke_hair(frame, face, a)
                self._render_headband(frame, face, a)
                self._preserve_face(frame, original, face)
                self._render_sharingan(frame, face, a)
        else:
            # ========== 鸣人装扮（螺旋丸） ==========
            if face is not None:
                self._render_hair(frame, face, a)
                self._render_headband(frame, face, a)
                self._preserve_face(frame, original, face)
                self._draw_whiskers(frame, face, a)

        return frame

    # ================================================================
    #  辅助：从面部推算躯干
    # ================================================================

    def _estimate_body(self, face):
        """用面部关键点推算肩宽和脖子位置"""
        fw = face.face_width
        fh = face.face_height
        # 用鼻尖作为身体中轴（鼻尖是最准的面部中轴线参考）
        cx = face.nose_tip[0]
        fc_y = face.forehead_center[1]
        # 脖子 ≈ 额头正下方面高×0.95
        neck_y = fc_y + int(fh * 0.95)
        # 肩宽 ≈ 面宽 × 4.5
        est_sh_w = fw * 4.5
        return int(est_sh_w), cx, neck_y

    # ================================================================
    #  真实素材渲染
    # ================================================================

    def _render_torso(self, frame, body, face, alpha):
        """渲染真实外套素材 — 用实际肩宽决定大小"""
        if self._torso is None:
            return

        # ---- 获取肩宽和脖子位置 ----
        if body is not None:
            # MediaPipe Pose 检测到肩膀 → 用实际肩宽像素
            sw = int(body.shoulder_width)
            cx = body.torso_center[0]
        elif face is not None:
            # 无身体检测 → 用面部推算肩宽
            sw = int(face.face_width * 2.8)  # 肩宽 ≈ 面宽 × 2.8
            cx = face.nose_tip[0]
        else:
            return

        # 脖子统一用面部数据定位（比身体肩膀中点更准）
        if face is not None:
            fh = face.face_height
            neck_y = face.forehead_center[1] + int(fh * 0.95)
        elif body is not None:
            fh = body.head_size * 0.6
            neck_y = (body.left_shoulder[1] + body.right_shoulder[1]) // 2 - int(fh * 0.5)
        else:
            return

        if sw < 40:
            return

        # ---- 调试：打印实际值 ----
        if not self._debug_printed:
            print(f"[Costume] 肩宽={sw}, 面宽={face.face_width if face else 0}, "
                  f"面高={face.face_height if face else 0}, "
                  f"target_w={int(sw*1.8)}, target_h={int(876*int(sw*1.8)/885)}, "
                  f"neck_y={neck_y}, cx={cx}, "
                  f"源={'body' if body else 'face'}")
            self._debug_printed = True

        # ---- 用肩宽决定外套大小 ----
        tw, th = self._torso.shape[1], self._torso.shape[0]
        # 只取外套上半部分（领口+肩部+上胸），适配人物上半身可见区域
        crop_ratio = 0.35  # 取上部 35%
        crop_h = int(th * crop_ratio)
        jacket_top = self._torso[:crop_h, :, :]
        
        # 外套宽度 = 肩宽 × 1.8
        target_w = int(sw * 1.8)
        scale = target_w / tw
        target_h = int(crop_h * scale)

        scaled = cv2.resize(jacket_top, (target_w, target_h),
                           interpolation=cv2.INTER_LINEAR)

        # ---- 定位：外套领口在锁骨上方，露出脖子 ----
        x = cx - target_w // 2
        # 领口在脖子下方一点（下巴以下约 0.1 倍面高，露出整个脖子）
        y = neck_y + int(fh * 0.08)

        self._alpha_composite(frame, scaled, x, y, 0.75 * alpha)

    def _render_hair(self, frame, face, alpha):
        """渲染真实头发素材"""
        if self._hair is None:
            return

        fw = face.face_width
        fh = face.face_height
        fx, fy = face.forehead_center

        tw, th = self._hair.shape[1], self._hair.shape[0]
        target_w = int(fw * 2.0)
        scale = target_w / tw
        target_h = int(th * scale)

        scaled = self._get_resized("hair", self._hair, target_w, target_h)

        # 头发中心对齐额头，向上偏移
        x = fx - target_w // 2
        # 头发底部对齐额头上方一点
        y = fy - int(target_h * 0.75)

        self._alpha_composite(frame, scaled, x, y, 0.85 * alpha)

    def _render_headband(self, frame, face, alpha):
        """渲染真实护额素材"""
        if self._headband is None:
            return

        fw = face.face_width
        fh = face.face_height
        fx, fy = face.forehead_center

        tw, th = self._headband.shape[1], self._headband.shape[0]
        target_w = int(fw * 1.5)
        scale = target_w / tw
        target_h = int(th * scale)

        scaled = self._get_resized("headband", self._headband, target_w, target_h)

        # 护额定位：额头中心偏下（在头发下方）
        x = fx - target_w // 2
        y = fy - int(target_h * 0.3)

        self._alpha_composite(frame, scaled, x, y, 0.85 * alpha)

    def _render_sasuke_hair(self, frame, face, alpha):
        """渲染佐助黑发素材"""
        if self._sasuke_hair is None:
            return

        fw = face.face_width
        fh = face.face_height
        fx, fy = face.forehead_center

        tw, th = self._sasuke_hair.shape[1], self._sasuke_hair.shape[0]
        target_w = int(fw * 2.5)  # 佐助头发更蓬松，稍宽
        scale = target_w / tw
        target_h = int(th * scale)

        scaled = self._get_resized("sasuke_hair", self._sasuke_hair, target_w, target_h)

        # 佐助头发居中，贴近头顶
        x = fx - target_w // 2
        y = fy - int(target_h * 0.55)  # 降低，紧贴头部

        self._alpha_composite(frame, scaled, x, y, 0.85 * alpha)

    def _render_sharingan(self, frame, face, alpha):
        """用写轮眼图片素材叠加在眼睛位置"""
        if self._sharingan_eye is None:
            return

        left_eye = face.left_eye_center
        right_eye = face.right_eye_center
        eye_r = int(face.eye_width * 0.5)  # 稍大一些，更有表现力

        if eye_r < 4:
            return

        # 写轮眼素材缩放大小（圆形，直径）
        eye_size = eye_r * 2
        scaled = self._get_resized("sharingan", self._sharingan_eye, eye_size, eye_size)

        # 左眼
        lx, ly = left_eye
        self._alpha_composite(frame, scaled, lx - eye_r, ly - eye_r, 0.9 * alpha)

        # 右眼（水平翻转）
        scaled_r = cv2.flip(scaled, 1)
        rx, ry = right_eye
        self._alpha_composite(frame, scaled_r, rx - eye_r, ry - eye_r, 0.9 * alpha)

    # ================================================================
    #  胡须纹（程序绘制）
    # ================================================================

    def _draw_whiskers(self, frame, face, alpha):
        """绘制脸颊胡须纹"""
        fw = face.face_width
        fh = face.face_height

        whisker_len = int(fw * 0.13)
        whisker_spacing = int(fh * 0.04)
        start_offset = int(fh * 0.03)

        if whisker_len < 5:
            return

        color = (0, 140, 220)  # 橙色 BGR
        thick = max(2, int(fw * 0.018))

        # 左脸颊
        lx, ly = face.left_cheek
        ly = ly - start_offset
        for i in range(3):
            y = ly + i * whisker_spacing
            curve = whisker_len // 3
            pts = np.array([
                [lx, y],
                [lx + curve, y + 2],
                [lx + whisker_len, y],
            ], dtype=np.int32)
            cv2.polylines(frame, [pts], False, color,
                          thickness=thick, lineType=cv2.LINE_AA)

        # 右脸颊
        rx, ry = face.right_cheek
        ry = ry - start_offset
        for i in range(3):
            y = ry + i * whisker_spacing
            curve = whisker_len // 3
            pts = np.array([
                [rx, y],
                [rx - curve, y + 2],
                [rx - whisker_len, y],
            ], dtype=np.int32)
            cv2.polylines(frame, [pts], False, color,
                          thickness=thick, lineType=cv2.LINE_AA)

    # ================================================================
    #  面部恢复
    # ================================================================

    def _preserve_face(self, frame, original, face):
        """恢复面部区域为原始帧像素"""
        h, w = frame.shape[:2]
        if face.oval_points.size == 0:
            return

        mask = np.zeros((h, w), dtype=np.uint8)
        cv2.fillPoly(mask, [face.oval_points], 255)
        mask = cv2.GaussianBlur(mask, (21, 21), 10)

        mask_f = mask.astype(np.float32) / 255.0
        for c in range(3):
            frame[:, :, c] = (
                original[:, :, c].astype(np.float32) * mask_f +
                frame[:, :, c].astype(np.float32) * (1.0 - mask_f)
            ).astype(np.uint8)

    # ================================================================
    #  通用 Alpha 合成
    # ================================================================

    def _alpha_composite(self, frame, asset, x, y, alpha_multiplier=1.0):
        ah, aw = asset.shape[:2]
        fh, fw = frame.shape[:2]

        sx = max(0, -x)
        sy = max(0, -y)
        ex = min(aw, aw + (fw - x - aw))
        ey = min(ah, ah + (fh - y - ah))
        dx = max(0, x)
        dy = max(0, y)

        if dx >= fw or dy >= fh or sx >= ex or sy >= ey:
            return

        src = asset[sy:ey, sx:ex]
        dst = frame[dy:dy + src.shape[0], dx:dx + src.shape[1]]
        if dst.shape[:2] != src.shape[:2]:
            return

        sa = src[:, :, 3:4].astype(np.float32) / 255.0 * alpha_multiplier
        if sa.max() < 0.01:
            return

        inv_sa = 1.0 - sa
        dst[:, :, :3] = (
            src[:, :, :3].astype(np.float32) * sa +
            dst[:, :, :3].astype(np.float32) * inv_sa
        ).astype(np.uint8)
