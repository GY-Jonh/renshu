"""
语音识别模块

基于 Vosk 离线中文模型，后台线程持续监听语音命令。
使用 pyaudio 采集麦克风音频，匹配触发关键词。

若 Vosk 模型不存在或 pyaudio 不可用，则优雅降级为模拟模式。
"""

import os
import sys
import json
import threading
import time
from typing import Optional

from config import (
    VOSK_MODEL_PATH,
    VOICE_SAMPLE_RATE,
    VOICE_CHUNK_SIZE,
    KEYWORD_JUTSU_MAP,
    VOICE_COOLDOWN_SEC,
)


class VoiceRecognizer:
    """语音识别器（后台线程）"""

    def __init__(self):
        self._running = False
        self._thread: Optional[threading.Thread] = None

        # 线程安全共享数据
        self._lock = threading.Lock()
        self._triggered_command: Optional[str] = None
        self._partial_text: str = ""
        self._last_trigger_time: float = 0.0

        # 状态
        self._model_loaded = False
        self._is_mock = False
        self._status = "未初始化"

        # 尝试加载
        self._init_vosk()

    def _init_vosk(self):
        """初始化 Vosk 模型"""
        try:
            import vosk
            self._vosk = vosk
        except ImportError:
            self._status = "vosk 未安装，使用模拟模式"
            self._is_mock = True
            return

        if not os.path.exists(VOSK_MODEL_PATH):
            self._status = f"模型不存在: {VOSK_MODEL_PATH}，使用模拟模式"
            self._is_mock = True
            return

        try:
            self._model = vosk.Model(VOSK_MODEL_PATH)
            self._recognizer = vosk.KaldiRecognizer(self._model, VOICE_SAMPLE_RATE)
            self._model_loaded = True
            self._status = "Vosk 模型已加载"
        except Exception as e:
            self._status = f"加载失败: {e}，使用模拟模式"
            self._is_mock = True

    def start(self):
        """启动后台监听线程"""
        if self._running:
            return

        self._running = True
        if self._is_mock:
            self._thread = threading.Thread(target=self._mock_loop, daemon=True)
        else:
            self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()
        self._status = "监听中..." if not self._is_mock else "模拟模式运行中"

    def stop(self):
        """停止监听"""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._status = "已停止"

    def get_triggered_command(self) -> Optional[str]:
        """
        获取并消费触发的语音命令

        Returns:
            "rasengan" / "chidori" / "fireball" 或 None
        """
        with self._lock:
            cmd = self._triggered_command
            self._triggered_command = None
            return cmd

    def get_partial_text(self) -> str:
        """获取实时部分识别文本（调试/显示用）"""
        with self._lock:
            return self._partial_text

    def get_status(self) -> str:
        """获取当前状态文字"""
        return self._status

    def is_available(self) -> bool:
        """语音识别是否可用（包括模拟模式）"""
        return self._is_mock or self._model_loaded

    # === 真实模式：Vosk + pyaudio ===

    def _listen_loop(self):
        """后台监听主循环（真实模式）"""
        try:
            import pyaudio
        except ImportError:
            # 降级到 sounddevice 或模拟
            try:
                self._run_sounddevice()
            except Exception:
                self._is_mock = True
                self._mock_loop()
            return

        try:
            pa = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=VOICE_SAMPLE_RATE,
                input=True,
                frames_per_buffer=VOICE_CHUNK_SIZE,
            )
        except Exception as e:
            self._status = f"麦克风打开失败: {e}，使用模拟模式"
            self._is_mock = True
            self._mock_loop()
            return

        self._status = "Vosk 监听中..."

        try:
            while self._running:
                try:
                    data = stream.read(VOICE_CHUNK_SIZE, exception_on_overflow=False)
                except Exception:
                    continue

                if self._recognizer.AcceptWaveform(data):
                    result = json.loads(self._recognizer.Result())
                    text = result.get("text", "")
                    self._on_text(text)
                else:
                    partial = json.loads(self._recognizer.PartialResult())
                    text = partial.get("partial", "")
                    with self._lock:
                        self._partial_text = text
        finally:
            stream.stop_stream()
            stream.close()
            pa.terminate()

    def _run_sounddevice(self):
        """使用 sounddevice 作为 pyaudio 备选方案"""
        try:
            import sounddevice as sd
        except ImportError:
            raise RuntimeError("sounddevice 未安装")

        def audio_callback(indata, frames, time_info, status):
            if status:
                return
            data = indata.flatten().tobytes() if hasattr(indata, 'flatten') else bytes(indata)
            if self._recognizer.AcceptWaveform(data):
                result = json.loads(self._recognizer.Result())
                text = result.get("text", "")
                self._on_text(text)
            else:
                partial = json.loads(self._recognizer.PartialResult())
                text = partial.get("partial", "")
                with self._lock:
                    self._partial_text = text

        with sd.InputStream(
            samplerate=VOICE_SAMPLE_RATE,
            channels=1,
            dtype='int16',
            blocksize=VOICE_CHUNK_SIZE,
            callback=audio_callback,
        ):
            while self._running:
                time.sleep(0.1)

        self._status = "sounddevice 已停止"

    # === 模拟模式（无模型/无麦克风时的回退） ===

    def _mock_loop(self):
        """模拟模式循环 — 定时生成假语音命令（调试用）"""
        self._status = "模拟模式运行中"
        while self._running:
            time.sleep(0.5)
            # 模拟模式下不自动触发命令

    def mock_trigger(self, jutsu_name: str):
        """
        手动触发命令（供调试/键盘快捷键使用）
        
        Args:
            jutsu_name: "rasengan" / "chidori" / "fireball"
        """
        now = time.time()
        with self._lock:
            if now - self._last_trigger_time >= VOICE_COOLDOWN_SEC:
                self._triggered_command = jutsu_name
                self._last_trigger_time = now

    # === 内部方法 ===

    def _on_text(self, text: str):
        """处理识别到的文本，匹配关键词"""
        if not text:
            return

        text_lower = text.strip()
        now = time.time()

        # 检查冷却
        with self._lock:
            if now - self._last_trigger_time < VOICE_COOLDOWN_SEC:
                return

        # 关键词匹配
        for keyword, jutsu in KEYWORD_JUTSU_MAP.items():
            if keyword in text_lower:
                with self._lock:
                    self._triggered_command = jutsu
                    self._last_trigger_time = now
                    self._partial_text = f"识别: {text_lower}"
                return
