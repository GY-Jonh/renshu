"""
渲染器模块

负责特效合成、位置平滑（EMA）和最终画面输出。
"""

import cv2
import numpy as np
from typing import Optional, Tuple, List

from config import SMOOTHING_ALPHA, FRAME_WIDTH, FRAME_HEIGHT
from hand_tracker import HandResult


class Renderer:
    """渲染器：位置平滑 + Alpha混合 + 画面输出"""

    def __init__(
        self,
        frame_width: int = FRAME_WIDTH,
        frame_height: int = FRAME_HEIGHT,
        smoothing_alpha: float = SMOOTHING_ALPHA,
    ):
        self.frame_width = frame_width
        self.frame_height = frame_height
        self.smoothing_alpha = smoothing_alpha

        # 位置平滑：每个关键点的 EMA 缓冲区
        self._smoothed_pos: Optional[Tuple[float, float]] = None
        # 手部缩放平滑
        self._smoothed_scale: float = 1.0

        # Overlay 画布（复用，避免每帧创建）
        self._overlay: Optional[np.ndarray] = None

        # FPS 计数器
        self._fps_buffer = []
        self._fps = 0.0

    def smooth_position(
        self, new_pos: Tuple[float, float]
    ) -> Tuple[float, float]:
        """
        EMA 指数移动平均平滑

        Args:
            new_pos: 新的归一化坐标 (x, y) ∈ [0, 1]

        Returns:
            平滑后的归一化坐标
        """
        if self._smoothed_pos is None:
            self._smoothed_pos = new_pos
            return new_pos

        alpha = self.smoothing_alpha
        sx = alpha * new_pos[0] + (1 - alpha) * self._smoothed_pos[0]
        sy = alpha * new_pos[1] + (1 - alpha) * self._smoothed_pos[1]
        self._smoothed_pos = (sx, sy)
        return self._smoothed_pos

    def reset_smoothing(self):
        """重置平滑状态（手掌离开画面时调用）"""
        self._smoothed_pos = None
        self._smoothed_scale = 1.0

    def normalized_to_pixel(
        self, norm_pos: Tuple[float, float]
    ) -> Tuple[int, int]:
        """
        归一化坐标 → 像素坐标

        Args:
            norm_pos: (x, y) ∈ [0, 1]

        Returns:
            (px, py) 像素坐标
        """
        px = int(norm_pos[0] * self.frame_width)
        py = int(norm_pos[1] * self.frame_height)
        return px, py

    def render_frame(
        self,
        frame: np.ndarray,
        hand_results: List[HandResult],
        primary_hand: Optional[HandResult],
        active_effect,
        timestamp: float,
        body=None,
        face=None,
        costume_overlay=None,
    ) -> np.ndarray:
        """
        渲染完整的一帧

        Args:
            frame: 原始摄像头帧 (BGR)
            hand_results: 所有检测到的手
            primary_hand: 主手（特效锚点）
            active_effect: 当前活跃特效（或 None）
            timestamp: 时间戳
            body: 身体关键点（或 None）
            face: 面部关键点（或 None）
            costume_overlay: 服装叠加器（或 None）

        Returns:
            渲染后的帧
        """
        # 确保 overlay 画布存在（BGRA 4通道）
        h, w = frame.shape[:2]
        if self._overlay is None or self._overlay.shape[:2] != (h, w):
            self._overlay = np.zeros((h, w, 4), dtype=np.uint8)

        # 清空 overlay（完全透明）
        self._overlay.fill(0)

        # === 服装叠加（在特效之前） ===
        if costume_overlay and costume_overlay.alpha > 0.01 and body is not None:
            original_copy = frame.copy()
            costume_overlay.render(frame, body, face, original_copy)

        # === 特效渲染 ===
        is_rasengan = False
        anchor_x, anchor_y = 0, 0
        if active_effect and primary_hand:
            # 获取主手手掌中心
            palm_center = primary_hand.palm_center

            # 位置平滑
            smoothed = self.smooth_position(palm_center)

            # 转换为像素坐标
            anchor_x, anchor_y = self.normalized_to_pixel(smoothed)

            # 获取手部缩放因子（EMA平滑）
            raw_scale = getattr(primary_hand, 'hand_scale', 1.0)
            self._smoothed_scale = self.smoothing_alpha * raw_scale + (1 - self.smoothing_alpha) * self._smoothed_scale
            hand_scale = self._smoothed_scale

            # 检查是否为自行管理alpha通道的特效
            from effects.rasengan import Rasengan
            from effects.chidori import Chidori
            manages_alpha = isinstance(active_effect, (Rasengan, Chidori))

            # 在 overlay 上渲染特效（传入手部缩放）
            active_effect.render(self._overlay, anchor_x, anchor_y, timestamp, hand_scale)
        else:
            # 无特效时重置平滑
            self.reset_smoothing()

        # === Alpha 混合：overlay (BGRA) → frame ===
        if active_effect and primary_hand:
            # 为未自行管理alpha的特效补全 alpha 通道（从 RGB 亮度推算）
            if not manages_alpha:
                alpha_derived = np.max(self._overlay[:, :, :3], axis=2).astype(np.float32)
                self._overlay[:, :, 3] = np.clip(alpha_derived * 1.2, 0, 255).astype(np.uint8)

            # 真正的 Alpha 合成：result = overlay_rgb * (alpha/255) + frame * (1 - alpha/255)
            overlay_f = self._overlay[:, :, :3].astype(np.float32)
            alpha_f = self._overlay[:, :, 3].astype(np.float32) / 255.0  # 0-1
            frame_f = frame.astype(np.float32)

            result = overlay_f * alpha_f[:, :, np.newaxis] + frame_f * (1.0 - alpha_f[:, :, np.newaxis])
            result = result.clip(0, 255).astype(np.uint8)
            return result
        else:
            return frame

    def update_fps(self, timestamp: float):
        """更新 FPS 计数器"""
        self._fps_buffer.append(timestamp)
        # 只保留最近 30 个时间戳
        if len(self._fps_buffer) > 30:
            self._fps_buffer = self._fps_buffer[-30:]

        if len(self._fps_buffer) >= 2:
            dt = self._fps_buffer[-1] - self._fps_buffer[0]
            if dt > 0:
                self._fps = (len(self._fps_buffer) - 1) / dt

    @property
    def fps(self) -> float:
        return self._fps
