#!/usr/bin/env python3
"""
火影忍术 AR 特效程序 — 主入口

打开摄像头 → 手势检测 → 语音识别 → 状态机 → 特效渲染 → 显示
"""

import sys
import time
import os
import subprocess
import tempfile
import cv2
import numpy as np
from PIL import Image

from config import (
    CAMERA_ID,
    FRAME_WIDTH,
    FRAME_HEIGHT,
    KEYWORD_JUTSU_MAP,
    COOLDOWN_DURATION,
    PERFORMANCE_PROFILE,
    PERFORMANCE_PROFILES,
    DEBUG,
    COSTUME_SMOOTH_ALPHA,
    COSTUME_FADE_SPEED,
    COSTUME_SKIP_FRAMES,
)
from hand_tracker import HandTracker
from voice_recognizer import VoiceRecognizer
from renderer import Renderer
from body_tracker import BodyTracker
from costume_overlay import CostumeOverlay
from effects import Rasengan, Chidori, Fireball

from utils.drawing import draw_hud, put_chinese_text


# ============================================================
# 状态机
# ============================================================

class JutsuStateMachine:
    """
    忍术特效状态机

    状态: IDLE → ACTIVE → COOLDOWN → IDLE
    """

    STATE_IDLE = "IDLE"
    STATE_ACTIVE = "ACTIVE"
    STATE_COOLDOWN = "COOLDOWN"

    def __init__(self, voice_recognizer: VoiceRecognizer):
        self.state = self.STATE_IDLE
        self.active_jutsu: str = None          # "rasengan" | "chidori" | "fireball"
        self.active_effect = None              # BaseEffect 实例
        self.cooldown_until: float = 0.0       # 冷却结束时间戳
        self._gesture_lost_count = 0           # 螺旋丸手势丢失计数

        self.voice_recognizer = voice_recognizer

    def update(
        self,
        stable_gesture: str,
        palm_pos: tuple,
        timestamp: float,
    ):
        """
        更新状态机

        Args:
            stable_gesture: 稳定手势（已防抖）
            palm_pos: 手掌中心归一化坐标 (x, y)，无手时为 None
            timestamp: 当前时间戳

        Returns:
            (jutsu_name, effect_instance)
        """
        # 获取语音命令
        voice_command = self.voice_recognizer.get_triggered_command()

        # === IDLE 状态 ===
        if self.state == self.STATE_IDLE:
            # 触发条件：检测到手且不是拳头 + 语音命令
            not_fist = stable_gesture != "fist"
            if (palm_pos is not None
                    and not_fist
                    and voice_command):
                # 触发新特效
                self.state = self.STATE_ACTIVE
                self.active_jutsu = voice_command
                self.active_effect = self._create_effect(voice_command)
                self.active_effect.start(timestamp)
                print(f"[状态机] 触发忍术: {voice_command}")

        # === ACTIVE 状态 ===
        elif self.state == self.STATE_ACTIVE:
            if self.active_effect:
                # 收到新的语音命令且与当前不同，切换特效
                if voice_command and voice_command != self.active_jutsu:
                    self.active_effect.end()
                    self.active_jutsu = voice_command
                    self.active_effect = self._create_effect(voice_command)
                    self.active_effect.start(timestamp)
                    self._gesture_lost_count = 0
                    print(f"[状态机] 切换忍术: {voice_command}")

                # 手势持续且不是拳头则特效持续，握拳或手消失时淡出
                not_fist = stable_gesture != "fist"
                if palm_pos is not None and not_fist:
                    self._gesture_lost_count = 0
                else:
                    self._gesture_lost_count += 1
                    # 连续 ~8 帧无有效手势才开始淡出（防抖动）
                    if self._gesture_lost_count >= 8:
                        self.active_effect.end()

                self.active_effect.update(timestamp)

                if self.active_effect.is_finished():
                    # 特效完成 → 冷却
                    self.state = self.STATE_COOLDOWN
                    self.cooldown_until = timestamp + COOLDOWN_DURATION
                    self.active_effect = None
                    self.active_jutsu = None
                    print("[状态机] 特效结束，进入冷却")

        # === COOLDOWN 状态 ===
        elif self.state == self.STATE_COOLDOWN:
            if timestamp >= self.cooldown_until:
                self.state = self.STATE_IDLE
                print("[状态机] 冷却结束")

        return self.active_jutsu, self.active_effect

    def _create_effect(self, jutsu_name: str):
        """根据忍术名创建特效实例"""
        if jutsu_name == "rasengan":
            return Rasengan()
        elif jutsu_name == "chidori":
            return Chidori()
        elif jutsu_name == "fireball":
            return Fireball()
        else:
            # 默认螺旋丸
            return Rasengan()

    def get_status_text(self) -> str:
        """获取状态文字（调试用）"""
        if self.state == self.STATE_IDLE:
            return "待机中 (非拳头 + 语音触发)"
        elif self.state == self.STATE_ACTIVE:
            return f"施放中: {self.active_jutsu}"
        elif self.state == self.STATE_COOLDOWN:
            return "冷却中..."
        return "未知"


# ============================================================
# 复制按钮
# ============================================================

# 复制按钮区域（相对坐标，运行时根据画面宽度调整）
_copy_btn_rect = None
_copy_requested = False
_copy_feedback_end = 0.0


def _on_mouse(event, x, y, flags, param):
    global _copy_requested
    if event == cv2.EVENT_LBUTTONDOWN and _copy_btn_rect:
        bx1, by1, bx2, by2 = _copy_btn_rect
        if bx1 <= x <= bx2 and by1 <= y <= by2:
            _copy_requested = True


def _copy_frame_to_clipboard(frame_bgr) -> bool:
    """将 OpenCV BGR 画面复制到 macOS 剪贴板"""
    try:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb)
        tmp_path = os.path.join(tempfile.gettempdir(), "naruto_capture.png")
        pil_img.save(tmp_path)
        script = f'''set theImage to (read (POSIX file \"{tmp_path}\") as TIFF picture)
set the clipboard to theImage'''
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=5)
        return True
    except Exception as e:
        print(f"[复制失败] {e}")
        return False


def _draw_copy_btn(frame, show_feedback: bool):
    """在画面右上角绘制复制按钮"""
    global _copy_btn_rect
    h, w = frame.shape[:2]
    btn_w, btn_h = 80, 32
    bx1, by1 = w - btn_w - 12, 12
    bx2, by2 = bx1 + btn_w, by1 + btn_h
    _copy_btn_rect = (bx1, by1, bx2, by2)

    # 按钮背景
    cv2.rectangle(frame, (bx1, by1), (bx2, by2), (50, 50, 50), -1)
    cv2.rectangle(frame, (bx1, by1), (bx2, by2), (120, 120, 120), 1)

    # 按钮文字
    put_chinese_text(frame, "📋 复制", (bx1 + 10, by2 - 6), font_size=14, color=(240, 240, 240))

    # 复制成功反馈
    if show_feedback:
        cx, cy = w // 2, h // 2 - 30
        put_chinese_text(frame, "✅ 已复制!", (cx - 50, cy + 15), font_size=28,
                         color=(0, 255, 100), bg_color=(0, 40, 0), bg_alpha=0.75)


# ============================================================
# 主程序
# ============================================================

WINDOW_NAME = "火影忍术 AR 特效 - Naruto Jutsu AR"


def main():
    """主程序入口"""
    global _copy_feedback_end, _copy_requested

    # 读取性能配置
    profile = PERFORMANCE_PROFILES.get(PERFORMANCE_PROFILE, PERFORMANCE_PROFILES["standard"])
    frame_w = profile["frame_width"]
    frame_h = profile["frame_height"]
    skip_frames = profile["skip_frames"]

    print("=" * 50)
    print("  火影忍术 AR 特效程序")
    print("  Naruto Jutsu AR Effects")
    print("=" * 50)
    print(f"  性能档: {PERFORMANCE_PROFILE}")
    print(f"  分辨率: {frame_w}x{frame_h}")
    print(f"  跳帧策略: 每 {skip_frames + 1} 帧检测一次手势")
    print(f"  按键: Q=退出  R=螺旋丸  C=千鸟  F=豪火球  V=复制画面")
    print("=" * 50)

    # --- 初始化模块 ---
    print("[初始化] 正在启动摄像头...")
    cap = cv2.VideoCapture(CAMERA_ID)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, frame_w)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, frame_h)

    if not cap.isOpened():
        print("❌ 无法打开摄像头！请检查摄像头连接。")
        sys.exit(1)

    # 验证实际分辨率（cap.set可能不生效）
    actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if actual_w != frame_w or actual_h != frame_h:
        print(f"⚠️ 摄像头实际分辨率: {actual_w}x{actual_h}，配置为: {frame_w}x{frame_h}")
        frame_w, frame_h = actual_w, actual_h

    print("[初始化] 正在加载手势识别...")
    hand_tracker = HandTracker()

    print("[初始化] 正在加载语音识别...")
    voice_recognizer = VoiceRecognizer()
    voice_recognizer.start()
    print(f"  语音状态: {voice_recognizer.get_status()}")

    print("[初始化] 初始化渲染器...")
    renderer = Renderer(frame_width=frame_w, frame_height=frame_h)

    print("[初始化] 启动状态机...")
    state_machine = JutsuStateMachine(voice_recognizer)

    print("[初始化] 初始化服装叠加...")
    body_tracker = BodyTracker(smooth_alpha=COSTUME_SMOOTH_ALPHA)
    costume_overlay = CostumeOverlay()
    costume_overlay.load_assets()

    print("\n✅ 初始化完成！开始运行...\n")

    # --- 主循环 ---
    frame_count = 0
    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("⚠️ 摄像头读取失败")
                break

            if frame_count == 0:
                fh, fw = frame.shape[:2]
                print(f"📐 实际帧尺寸: {fw}x{fh}, 渲染器: {frame_w}x{frame_h}")

            # 镜像翻转（自拍模式）
            frame = cv2.flip(frame, 1)

            timestamp = time.perf_counter()

            # === 1. 手势检测（跳帧策略） ===
            skip = (skip_frames > 0) and (frame_count % (skip_frames + 1) != 0)
            hand_results = hand_tracker.process_frame(frame, skip=skip)

            # 获取主手
            primary_hand = hand_tracker.get_primary_hand(hand_results)

            # === 2. 状态机更新 ===
            stable_gesture = hand_tracker.stable_gesture
            palm_pos = primary_hand.palm_center if primary_hand else None

            jutsu_name, active_effect = state_machine.update(
                stable_gesture, palm_pos, timestamp
            )

            # === 2.5 身体/面部检测（仅当服装激活时） ===
            body_data, face_data = None, None
            costume_active = (active_effect is not None
                              and jutsu_name in ("rasengan", "chidori"))
            costume_overlay.set_active(costume_active,
                                       jutsu_name if costume_active else "rasengan")
            if costume_active or costume_overlay.alpha > 0.01:
                skip_body = (COSTUME_SKIP_FRAMES > 0 and
                             frame_count % (COSTUME_SKIP_FRAMES + 1) != 1)
                body_data, face_data = body_tracker.process_frame(
                    frame, skip=skip_body, face_only=True  # 不再需要 Pose，只用 FaceMesh
                )
            # 更新淡入淡出
            dt_costume = 1.0 / max(renderer.fps, 1)
            costume_overlay.update(dt_costume)

            # === 3. 渲染 ===
            output = renderer.render_frame(
                frame, hand_results, primary_hand, active_effect, timestamp,
                body=body_data, face=face_data, costume_overlay=costume_overlay,
            )

            # === 4. 绘制 HUD（调试信息） ===
            if DEBUG:
                # 手部关键点（已隐藏）
                # hand_tracker.draw_landmarks_on_frame(output, hand_results)

                # HUD（包含状态栏）
                draw_hud(
                    output,
                    gesture=stable_gesture,
                    voice_text=voice_recognizer.get_partial_text(),
                    voice_status=voice_recognizer.get_status(),
                    jutsu_name=jutsu_name,
                    fps=renderer.fps,
                    status_text=state_machine.get_status_text(),
                    debug=True,
                )

            # === 5. FPS 更新 ===
            renderer.update_fps(timestamp)

            # === 6. 显示 ===
            # 绘制复制按钮
            now = time.perf_counter()
            show_feedback = _copy_feedback_end > 0 and now < _copy_feedback_end
            _draw_copy_btn(output, show_feedback)
            if not show_feedback:
                _copy_feedback_end = 0.0
            
            cv2.imshow(WINDOW_NAME, output)
            
            # === 7. 鼠标事件绑定（仅首次） ===
            try:
                cv2.setMouseCallback(WINDOW_NAME, _on_mouse)
            except Exception:
                pass
            
            # === 8. 复制触发 ===
            if _copy_requested:
                _copy_requested = False
                if _copy_frame_to_clipboard(output):
                    _copy_feedback_end = time.perf_counter() + 1.8
                    print("[复制] 画面已复制到剪贴板")
            
            # === 9. 键盘事件 ===
            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                print("👋 退出程序")
                break
            elif key == ord('r'):
                voice_recognizer.mock_trigger("rasengan")
                print("[键盘] 手动触发: 螺旋丸")
            elif key == ord('c'):
                voice_recognizer.mock_trigger("chidori")
                print("[键盘] 手动触发: 千鸟")
            elif key == ord('f'):
                voice_recognizer.mock_trigger("fireball")
                print("[键盘] 手动触发: 豪火球之术")
            elif key == ord('v'):
                if _copy_frame_to_clipboard(output):
                    _copy_feedback_end = time.perf_counter() + 1.8
                    print("[键盘] 画面已复制到剪贴板")

            frame_count += 1

    except KeyboardInterrupt:
        print("\n👋 用户中断")
    finally:
        # --- 清理 ---
        print("[清理] 释放资源...")
        body_tracker.release()
        voice_recognizer.stop()
        hand_tracker.release()
        cap.release()
        cv2.destroyAllWindows()
        print("✅ 程序已退出")


if __name__ == "__main__":
    main()
