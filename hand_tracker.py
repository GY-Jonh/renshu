"""
手势识别模块

基于 MediaPipe Hands 进行手部关键点检测和手势分类。
"""

import cv2
import mediapipe as mp
import numpy as np
from typing import List, Optional, Tuple
from dataclasses import dataclass, field

from config import (
    HAND_MIN_DETECTION_CONFIDENCE,
    HAND_MIN_TRACKING_CONFIDENCE,
    MAX_NUM_HANDS,
    GESTURE_HOLD_FRAMES,
    FRAME_WIDTH,
    FRAME_HEIGHT,
)
from utils.geometry import classify_hand_gesture, get_palm_center, get_hand_scale


@dataclass
class HandResult:
    """单只手检测结果"""
    landmarks: List          # 21个关键点对象（MediaPipe NormalizedLandmark）
    handedness: str          # "Left" / "Right"
    palm_center: Tuple[float, float]  # 手掌中心归一化坐标 (x, y)
    gesture: str             # "fist" / "peace" / "open" / "half_open" / "unknown"
    confidence: float        # 检测置信度
    hand_scale: float = 1.0  # 手部视觉大小缩放因子（1.0=基线）


class HandTracker:
    """MediaPipe 手部检测与手势分类"""

    def __init__(self):
        self.mp_hands = mp.solutions.hands
        self.mp_drawing = mp.solutions.drawing_utils
        self.mp_drawing_styles = mp.solutions.drawing_styles

        self.hands = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=MAX_NUM_HANDS,
            min_detection_confidence=HAND_MIN_DETECTION_CONFIDENCE,
            min_tracking_confidence=HAND_MIN_TRACKING_CONFIDENCE,
        )

        # 手势防抖：记录连续帧的手势
        self._last_gesture: Optional[str] = None
        self._gesture_hold_count: int = 0
        self._stable_gesture: Optional[str] = None

        # 帧缓存（用于跳帧策略）
        self._cached_results: List[HandResult] = []
        self._frame_count: int = 0

    def process_frame(
        self, frame: np.ndarray, skip: bool = False
    ) -> List[HandResult]:
        """
        检测手部并分类手势

        Args:
            frame: BGR 格式的摄像头帧
            skip: 是否跳过本次检测（跳帧策略，复用上帧结果）

        Returns:
            HandResult 列表，每只手一个结果
        """
        self._frame_count += 1

        if skip and self._cached_results:
            return self._cached_results

        # 转换 BGR → RGB
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frame_rgb.flags.writeable = False

        results = self.hands.process(frame_rgb)
        frame_rgb.flags.writeable = True

        hand_results = []

        if results.multi_hand_landmarks and results.multi_handedness:
            for hand_landmarks, handedness_info in zip(
                results.multi_hand_landmarks, results.multi_handedness
            ):
                # 左右手标签
                label = handedness_info.classification[0].label
                confidence = handedness_info.classification[0].score

                # 手掌中心
                palm_center = get_palm_center(hand_landmarks.landmark)

                # 手势分类（使用原始 landmark 对象）
                gesture = classify_hand_gesture(hand_landmarks.landmark)

                # 手部视觉大小
                hand_scale = get_hand_scale(hand_landmarks.landmark)

                hr = HandResult(
                    landmarks=hand_landmarks,
                    handedness=label,
                    palm_center=palm_center,
                    gesture=gesture,
                    confidence=confidence,
                    hand_scale=hand_scale,
                )
                hand_results.append(hr)

        # 更新手势防抖
        self._update_gesture_stability(hand_results)

        # 缓存结果
        self._cached_results = hand_results
        return hand_results

    def _update_gesture_stability(self, hand_results: List[HandResult]):
        """更新手势防抖状态——需连续 N 帧保持一致才确认。手势变化时立即重置稳定状态。"""
        if not hand_results:
            current_gesture = None
        else:
            current_gesture = hand_results[0].gesture

        if current_gesture == self._last_gesture and current_gesture is not None:
            self._gesture_hold_count += 1
        else:
            # 手势变化 → 立即重置，不等待
            self._gesture_hold_count = 0
            self._last_gesture = current_gesture
            self._stable_gesture = None  # 关键修复：清除旧稳定状态

        if self._gesture_hold_count >= GESTURE_HOLD_FRAMES:
            self._stable_gesture = current_gesture

    @property
    def stable_gesture(self) -> Optional[str]:
        """获取防抖确认后的稳定手势"""
        return self._stable_gesture

    def get_primary_hand(self, hand_results: List[HandResult]) -> Optional[HandResult]:
        """
        获取主手（优先右手，其次左手）

        Args:
            hand_results: process_frame 的返回结果

        Returns:
            主手的 HandResult，如果没有检测到手则返回 None
        """
        if not hand_results:
            return None

        # 优先右手
        for hr in hand_results:
            if hr.handedness == "Right":
                return hr
        # 否则返回第一只手
        return hand_results[0]

    def draw_landmarks_on_frame(
        self, frame: np.ndarray, hand_results: List[HandResult]
    ) -> np.ndarray:
        """
        在画面上绘制手部关键点和连线

        Args:
            frame: BGR 摄像头帧
            hand_results: 检测结果

        Returns:
            绘制后的帧
        """
        for hr in hand_results:
            self.mp_drawing.draw_landmarks(
                frame,
                hr.landmarks,
                self.mp_hands.HAND_CONNECTIONS,
                self.mp_drawing_styles.get_default_hand_landmarks_style(),
                self.mp_drawing_styles.get_default_hand_connections_style(),
            )
        return frame

    def release(self):
        """释放资源"""
        self.hands.close()
