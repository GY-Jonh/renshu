# 火影忍术 AR 特效程序 — 实现方案

## 上下文

用户要开发桌面 AR 程序，通过摄像头识别手势 + 本地离线语音指令，在手掌位置实时生成火影忍者中的忍术特效（螺旋丸、千鸟、豪火球之术），特效会跟随手掌移动。技术栈确定为 Python + OpenCV + MediaPipe + Vosk 离线语音。

---

## 项目结构

```
renshu/
├── main.py                    # 主程序入口，协调所有模块
├── config.py                  # 全局配置（路径、参数）
├── hand_tracker.py            # 手势识别模块（MediaPipe Hands）
├── voice_recognizer.py        # 语音识别模块（Vosk 后台线程）
├── renderer.py                # 渲染器：特效合成 + 位置平滑
├── effects/
│   ├── __init__.py
│   ├── base_effect.py         # 特效基类：状态机、生命周期
│   ├── particle.py            # 通用粒子类
│   ├── rasengan.py            # 螺旋丸特效
│   ├── chidori.py             # 千鸟特效
│   └── fireball.py            # 豪火球之术特效
├── utils/
│   ├── __init__.py
│   ├── geometry.py            # 几何计算工具（角度、距离、平滑）
│   └── drawing.py             # OpenCV 绘制辅助函数
├── models/                    # Vosk 中文模型目录（需手动下载）
└── requirements.txt
```

---

## 任务列表

### 任务 1：项目骨架搭建 + 配置模块
**文件**: `config.py`, `requirements.txt`
- 定义摄像头参数（分辨率 960×540）、手势置信度阈值、Vosk 模型路径等
- 关键词列表：`["螺旋丸", "千鸟", "豪火球之术"]`
- 语音冷却 2 秒，特效持续 5 秒，平滑系数 alpha=0.3
- 编写 requirements.txt：`opencv-python`, `mediapipe`, `vosk`, `pyaudio`, `numpy`, `sounddevice`
- 创建 `effects/__init__.py`, `utils/__init__.py`

### 任务 2：手势识别核心模块
**文件**: `hand_tracker.py`, `utils/geometry.py`
- 初始化 `mediapipe.solutions.hands.Hands`，每帧调用 `process()`
- 返回每只手的 21 关键点 + 左右手标签 + 手掌中心坐标 + 手势分类
- **手掌中心** = 手腕(0) + 中指MCP(9) + 小指MCP(17) 的三角形重心
- **半握拳判断**：对食指/中指/无名指/小指，计算指尖到MCP距离 / PIP到MCP距离比值：
  - `ratio < 0.35` → 完全弯曲（握拳）
  - `0.35 ≤ ratio < 0.65` → 半握
  - `ratio ≥ 0.85` → 伸直
  - 至少 3 根手指满足半握条件 → 判定为 half_fist
- 拇指单独处理（解剖结构不同，用点 4,3,2,1 的比值）
- 手势防抖：需连续 5 帧保持一致才确认

### 任务 3：粒子系统 + 特效基类
**文件**: `effects/particle.py`, `effects/base_effect.py`
- `Particle` 类：位置(x,y)、速度(vx,vy)、剩余生命(life)、大小(size)、颜色(BGR)、透明度(alpha)
- `ParticlePool`：预分配 500 个粒子槽位，复用已死亡粒子，避免每帧 malloc
- `BaseEffect` 基类：管理生命周期（idle → active → fading → finished）、粒子池、透明度渐变
- 提供 `start(timestamp)`, `update(timestamp)`, `render(canvas, anchor_x, anchor_y, timestamp)` 接口

### 任务 4：螺旋丸特效（核心）
**文件**: `effects/rasengan.py`
- **7 层绘制叠加**实现旋转蓝色能量球：
  1. **光晕**：5 层渐变同心圆，alpha 从外向内递增
  2. **核心球体**：半透明蓝色填充圆 (BGR: 255,180,80)
  3. **同心旋转环**：3 个环，半径分别为 0.5R / 0.7R / 0.9R，以不同速度旋转
  4. **表面粒子**：200 个小圆点绕中心旋转，颜色偏蓝白
  5. **旋涡臂**：螺旋分布的 70 粒子，半径随 sin 振荡模拟旋涡动态
  6. **外环**：半径 1.2R 高速旋转细环（风遁效果）
  7. **气流线**：8 条随机短线向外辐射
- 每帧更新：所有粒子绕中心旋转（`angle += rotation_speed * dt`），速度分层

### 任务 5：千鸟特效
**文件**: `effects/chidori.py`
- 电弧粒子：200 个白色/蓝色粒子沿随机方向快速移动，随机闪烁
- 亮白核心：中心半透明白色圆
- 闪电分叉：从中心出发，沿 6-8 个随机角度画多段折线，每段随机偏移模拟闪电
- 每帧生成新电弧粒子，旧的淡出

### 任务 6：豪火球之术特效
**文件**: `effects/fireball.py`
- 火焰粒子系统：300 粒子从锚点向上方和四周扩散
- 颜色渐变：亮黄 → 橙 → 深红，随生命值变化
- 粒子有向上加速度（模拟热气流）+ 随机横向漂移
- 多层同心圆叠加 + 径向渐变模拟火球核心
- 粒子大小随生命衰减

### 任务 7：语音识别模块
**文件**: `voice_recognizer.py`
- 使用 `vosk.Model` 加载中文小模型（需手动下载到 `models/` 目录）
- `pyaudio` 打开麦克风流：RATE=16000, CHUNK=4000, FORMAT=paInt16
- 后台 `threading.Thread` 循环读取音频数据
- `AcceptWaveform()` → `Result()` 获取识别文本
- 在文本中扫描关键词，匹配则设置触发标志
- 线程安全：`threading.Lock` 保护共享数据，`threading.Event` 通知主线程
- 备选方案：`sounddevice` 替代 `pyaudio`（macOS 上安装更简单）

### 任务 8：渲染器 + 位置平滑
**文件**: `renderer.py`
- **EMA 平滑**：`smoothed = alpha * current + (1-alpha) * smoothed`，alpha=0.3
- 创建 BGRA 格式 overlay 画布，调用特效 `render()` 方法绘制
- 一次性 alpha 混合叠加到摄像帧：`cv2.addWeighted(frame, 1.0, overlay, alpha_factor, 0)`
- 每帧渲染管线：镜像翻转 → 手势检测 → 位置平滑 → 特效渲染(overlay) → 混合 → 显示

### 任务 9：主程序 + 状态机
**文件**: `main.py`
- 状态机：`IDLE` → `ACTIVE` → `COOLDOWN` → `IDLE`
- 触发条件：半握拳手势（防抖确认）+ 语音命令同时满足 → 创建对应特效
- 消费语音命令后清空缓冲区
- 手掌丢失 → 特效消失
- 特效 phase=finished → 进入 COOLDOWN（1.5秒冷却）
- 主循环：采集帧 → 手势检测 → 语音检测 → 状态机更新 → 特效更新 → 渲染 → 显示
- UI 提示叠加：当前手势文字、FPS、识别到的语音、活跃特效名称

### 任务 10：性能优化
- 分辨率使用 960×540（平衡画质与性能）
- 手势检测每 2 帧跑一次，中间帧复用上帧结果（跳帧策略）
- 粒子系统 numpy 向量化更新（避免 Python for 循环）
- 限制粒子总数上限 300
- 复用 overlay 画布，避免每帧创建
- 提供配置档切换（高性能/标准/低性能）

### 任务 11：辅助工具函数
**文件**: `utils/drawing.py`
- `draw_landmarks()`：在画面上绘制手部关键点和连线
- `draw_gesture_label()`：在手掌上方显示手势名称
- `draw_fps()`：FPS 计数器
- `draw_voice_status()`：显示语音识别状态

---

## 技术决策

| 决策点 | 选择 | 理由 |
|--------|------|------|
| 位置平滑 | EMA（指数移动平均） | 比卡尔曼滤波简单，alpha=0.3 在响应性与平滑性间取得平衡 |
| 手指弯曲判断 | 距离比值法 | 比角度法计算量小，无需 arccos |
| 语音识别 | Vosk 中文小模型（42MB） | 离线可用，体积小，关键词识别准确 |
| 特效渲染 | 多层 OpenCV 绘制叠加 | 无需 3D 引擎，纯 2D 即可实现漫画风格效果 |

---

## 前置准备（手动步骤）

```bash
# 1. macOS 安装 PortAudio
brew install portaudio

# 2. 下载 Vosk 中文模型
cd models/
wget https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip
unzip vosk-model-small-cn-0.22.zip

# 3. 安装 Python 依赖
pip install -r requirements.txt
```

---

## 验证方式

1. **阶段一验证**：运行 `main.py`，摄像头画面显示手部 21 关键点连线，终端打印手势分类（open/half_fist/fist）
2. **阶段二验证**：半握拳 + 说"螺旋丸" → 画面上手掌位置出现蓝色旋转能量球，手移动特效跟随
3. **阶段三验证**：分别测试三种忍术触发（螺旋丸/千鸟/豪火球），特效视觉差异明显
4. **性能验证**：FPS 计数器显示稳定 ≥ 25fps（标准配置）
5. **边界测试**：手离开画面 → 特效消失；特效 5 秒自然结束 → 进入冷却；冷却期间不触发
