"""
身体/面部追踪模块

使用 MediaPipe Pose（lite）和 FaceMesh 检测身体关键点和面部轮廓，
为鸣人服装叠加提供定位数据。
"""

import math
import cv2
import numpy as np
import mediapipe as mp
from dataclasses import dataclass
from typing import Optional, Tuple


# FaceMesh 面部轮廓索引（FACEMESH_FACE_OVAL 的 36 个点）
FACE_OVAL_INDICES = [
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
]


@dataclass
class BodyLandmarks:
    """身体关键点（像素坐标）"""
    nose: Tuple[int, int]
    left_shoulder: Tuple[int, int]
    right_shoulder: Tuple[int, int]
    left_hip: Tuple[int, int]
    right_hip: Tuple[int, int]
    left_elbow: Tuple[int, int]
    right_elbow: Tuple[int, int]
    # 计算属性
    shoulder_width: float
    torso_center: Tuple[int, int]
    torso_angle: float  # 弧度
    head_size: float


@dataclass
class FaceLandmarks:
    """面部关键点"""
    oval_points: np.ndarray          # (N, 2) 面部轮廓像素坐标
    forehead_center: Tuple[int, int]
    nose_tip: Tuple[int, int]        # 鼻尖
    left_eye_center: Tuple[int, int] # 左眼中心（写轮眼定位用）
    right_eye_center: Tuple[int, int]# 右眼中心
    eye_width: float                 # 眼宽（用于写轮眼大小）
    left_cheek: Tuple[int, int]
    right_cheek: Tuple[int, int]
    face_width: float
    face_height: float
    face_angle: float


class BodyTracker:
    """MediaPipe Pose + FaceMesh 统一追踪器"""

    def __init__(self, smooth_alpha: float = 0.6):
        self._pose = None
        self._face_mesh = None
        self._initialized = False
        self._smooth_alpha = smooth_alpha

        # 缓存
        self._cached_body: Optional[BodyLandmarks] = None
        self._cached_face: Optional[FaceLandmarks] = None
        self._smooth_body: Optional[BodyLandmarks] = None
        self._smooth_face: Optional[FaceLandmarks] = None
        self._frame_count = 0
        self._miss_count = 0

    def ensure_initialized(self):
        """懒加载 Pose 和 FaceMesh 模型"""
        if self._initialized:
            return
        print("[BodyTracker] 正在初始化 Pose + FaceMesh...")
        self._pose = mp.solutions.pose.Pose(
            model_complexity=0,  # lite
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._face_mesh = mp.solutions.face_mesh.FaceMesh(
            max_num_faces=1,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._initialized = True
        print("[BodyTracker] 初始化完成")

    def process_frame(
        self, frame: np.ndarray, skip: bool = False, face_only: bool = False
    ) -> Tuple[Optional[BodyLandmarks], Optional[FaceLandmarks]]:
        """
        处理一帧，返回平滑后的身体/面部关键点

        Args:
            frame: BGR 帧
            skip: 是否跳过检测（复用缓存）
            face_only: 只运行 FaceMesh（跳过更慢的 Pose）
        """
        self._frame_count += 1

        if skip and (self._cached_body is not None or self._cached_face is not None):
            return self._smooth_body, self._smooth_face

        if not self._initialized:
            self.ensure_initialized()

        h, w = frame.shape[:2]

        # 对大帧降采样加速 FaceMesh（640px 宽）
        FACE_MAX_W = 640
        if face_only and w > FACE_MAX_W:
            scale_x = FACE_MAX_W / w
            scale_y = int(h * scale_x) / h
            small = cv2.resize(frame, (FACE_MAX_W, int(h * scale_x)))
            frame_rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            use_w, use_h = FACE_MAX_W, int(h * scale_x)
            out_scale_x = w / use_w
            out_scale_y = h / use_h
        else:
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            use_w, use_h = w, h
            out_scale_x, out_scale_y = 1.0, 1.0

        frame_rgb.flags.writeable = False

        # Pose 检测（face_only 模式时跳过）
        if face_only:
            body = self._cached_body  # 复用上次结果
        else:
            body = self._process_pose(frame_rgb, w, h)
        # FaceMesh 检测
        face = self._process_face_mesh(frame_rgb, use_w, use_h,
                                        scale_x=out_scale_x, scale_y=out_scale_y)

        frame_rgb.flags.writeable = True

        if body is not None:
            self._cached_body = body
            self._miss_count = 0
        else:
            self._miss_count += 1
            if self._miss_count > 10:
                self._cached_body = None
                self._cached_face = None

        if face is not None:
            self._cached_face = face

        # EMA 平滑
        self._smooth_body = self._smooth_body_landmarks(body or self._cached_body)
        self._smooth_face = self._smooth_face_landmarks(face or self._cached_face)

        return self._smooth_body, self._smooth_face

    def _process_pose(self, frame_rgb, w, h) -> Optional[BodyLandmarks]:
        """运行 Pose 推理"""
        results = self._pose.process(frame_rgb)
        if not results.pose_landmarks:
            return None

        lm = results.pose_landmarks.landmark

        def to_px(idx):
            return (int(lm[idx].x * w), int(lm[idx].y * h))

        nose = to_px(0)
        l_shoulder = to_px(11)
        r_shoulder = to_px(12)
        l_hip = to_px(23)
        r_hip = to_px(24)
        l_elbow = to_px(13)
        r_elbow = to_px(14)

        # 肩宽
        sw = math.hypot(r_shoulder[0] - l_shoulder[0],
                        r_shoulder[1] - l_shoulder[1])
        # 躯干中心
        tc = ((l_shoulder[0] + r_shoulder[0] + l_hip[0] + r_hip[0]) // 4,
              (l_shoulder[1] + r_shoulder[1] + l_hip[1] + r_hip[1]) // 4)
        # 躯干角度
        mid_shoulder = ((l_shoulder[0] + r_shoulder[0]) / 2,
                        (l_shoulder[1] + r_shoulder[1]) / 2)
        mid_hip = ((l_hip[0] + r_hip[0]) / 2,
                   (l_hip[1] + r_hip[1]) / 2)
        angle = math.atan2(mid_shoulder[0] - mid_hip[0],
                           -(mid_shoulder[1] - mid_hip[1]))
        # 头部大小估计（鼻子到肩膀中点的距离 * 2）
        hs = math.hypot(nose[0] - mid_shoulder[0],
                        nose[1] - mid_shoulder[1]) * 2

        return BodyLandmarks(
            nose=nose,
            left_shoulder=l_shoulder, right_shoulder=r_shoulder,
            left_hip=l_hip, right_hip=r_hip,
            left_elbow=l_elbow, right_elbow=r_elbow,
            shoulder_width=sw, torso_center=tc,
            torso_angle=angle, head_size=hs,
        )

    def _process_face_mesh(self, frame_rgb, w, h,
                           scale_x: float = 1.0, scale_y: float = 1.0) -> Optional[FaceLandmarks]:
        """运行 FaceMesh 推理"""
        results = self._face_mesh.process(frame_rgb)
        if not results.multi_face_landmarks:
            return None

        face_lm = results.multi_face_landmarks[0]
        sx, sy = scale_x, scale_y

        def to_px(idx):
            return (int(face_lm.landmark[idx].x * w * sx),
                    int(face_lm.landmark[idx].y * h * sy))

        # 面部轮廓
        oval = np.array([to_px(i) for i in FACE_OVAL_INDICES], dtype=np.int32)

        # 额头中心（点 10 = 额头顶部）
        forehead = to_px(10)
        # 鼻尖
        nose_tip = to_px(1)
        # 左右脸颊（用于胡须纹定位）
        left_cheek = to_px(234)   # 左颧骨
        right_cheek = to_px(454)  # 右颧骨

        # 面部宽高
        left_ear = to_px(234)
        right_ear = to_px(454)
        fw = math.hypot(right_ear[0] - left_ear[0],
                        right_ear[1] - left_ear[1])
        chin = to_px(152)
        fh = math.hypot(forehead[0] - chin[0],
                        forehead[1] - chin[1])

        # 面部倾斜角
        angle = math.atan2(right_ear[1] - left_ear[1],
                           right_ear[0] - left_ear[0])

        # ---- 眼睛中心点（写轮眼定位用） ----
        left_eye_inner = to_px(33)   # 左眼内眼角
        left_eye_outer = to_px(133)  # 左眼外眼角
        right_eye_inner = to_px(362) # 右眼内眼角
        right_eye_outer = to_px(263) # 右眼外眼角

        left_eye_cx = (left_eye_inner[0] + left_eye_outer[0]) // 2
        left_eye_cy = (left_eye_inner[1] + left_eye_outer[1]) // 2
        right_eye_cx = (right_eye_inner[0] + right_eye_outer[0]) // 2
        right_eye_cy = (right_eye_inner[1] + right_eye_outer[1]) // 2

        # 眼宽 = 左右眼平均宽度
        left_eye_w = math.hypot(left_eye_outer[0] - left_eye_inner[0],
                                left_eye_outer[1] - left_eye_inner[1])
        right_eye_w = math.hypot(right_eye_outer[0] - right_eye_inner[0],
                                 right_eye_outer[1] - right_eye_inner[1])
        eye_width = (left_eye_w + right_eye_w) / 2.0

        return FaceLandmarks(
            oval_points=oval,
            forehead_center=forehead,
            nose_tip=nose_tip,
            left_eye_center=(left_eye_cx, left_eye_cy),
            right_eye_center=(right_eye_cx, right_eye_cy),
            eye_width=eye_width,
            left_cheek=left_cheek,
            right_cheek=right_cheek,
            face_width=fw,
            face_height=fh,
            face_angle=angle,
        )

    def _smooth_body_landmarks(
        self, new: Optional[BodyLandmarks]
    ) -> Optional[BodyLandmarks]:
        """EMA 平滑身体关键点"""
        if new is None:
            return self._smooth_body
        if self._smooth_body is None:
            self._smooth_body = new
            return new

        a = self._smooth_alpha
        old = self._smooth_body

        def lerp_pair(old_p, new_p):
            return (int(a * new_p[0] + (1 - a) * old_p[0]),
                    int(a * new_p[1] + (1 - a) * old_p[1]))

        self._smooth_body = BodyLandmarks(
            nose=lerp_pair(old.nose, new.nose),
            left_shoulder=lerp_pair(old.left_shoulder, new.left_shoulder),
            right_shoulder=lerp_pair(old.right_shoulder, new.right_shoulder),
            left_hip=lerp_pair(old.left_hip, new.left_hip),
            right_hip=lerp_pair(old.right_hip, new.right_hip),
            left_elbow=lerp_pair(old.left_elbow, new.left_elbow),
            right_elbow=lerp_pair(old.right_elbow, new.right_elbow),
            shoulder_width=a * new.shoulder_width + (1 - a) * old.shoulder_width,
            torso_center=lerp_pair(old.torso_center, new.torso_center),
            torso_angle=a * new.torso_angle + (1 - a) * old.torso_angle,
            head_size=a * new.head_size + (1 - a) * old.head_size,
        )
        return self._smooth_body

    def _smooth_face_landmarks(
        self, new: Optional[FaceLandmarks]
    ) -> Optional[FaceLandmarks]:
        """EMA 平滑面部关键点"""
        if new is None:
            return self._smooth_face
        if self._smooth_face is None:
            self._smooth_face = new
            return new

        a = self._smooth_alpha
        old = self._smooth_face

        def lerp_pair(old_p, new_p):
            return (int(a * new_p[0] + (1 - a) * old_p[0]),
                    int(a * new_p[1] + (1 - a) * old_p[1]))

        # 轮廓点逐点平滑
        if old.oval_points.shape == new.oval_points.shape:
            smoothed_oval = (
                a * new.oval_points.astype(np.float32) +
                (1 - a) * old.oval_points.astype(np.float32)
            ).astype(np.int32)
        else:
            smoothed_oval = new.oval_points

        self._smooth_face = FaceLandmarks(
            oval_points=smoothed_oval,
            forehead_center=lerp_pair(old.forehead_center, new.forehead_center),
            nose_tip=lerp_pair(old.nose_tip, new.nose_tip),
            left_eye_center=lerp_pair(old.left_eye_center, new.left_eye_center),
            right_eye_center=lerp_pair(old.right_eye_center, new.right_eye_center),
            eye_width=a * new.eye_width + (1 - a) * old.eye_width,
            left_cheek=lerp_pair(old.left_cheek, new.left_cheek),
            right_cheek=lerp_pair(old.right_cheek, new.right_cheek),
            face_width=a * new.face_width + (1 - a) * old.face_width,
            face_height=a * new.face_height + (1 - a) * old.face_height,
            face_angle=a * new.face_angle + (1 - a) * old.face_angle,
        )
        return self._smooth_face

    def reset(self):
        """重置所有缓存和平滑状态"""
        self._cached_body = None
        self._cached_face = None
        self._smooth_body = None
        self._smooth_face = None
        self._miss_count = 0

    def release(self):
        """释放 Pose 和 FaceMesh 资源"""
        if self._pose:
            self._pose.close()
            self._pose = None
        if self._face_mesh:
            self._face_mesh.close()
            self._face_mesh = None
        self._initialized = False
