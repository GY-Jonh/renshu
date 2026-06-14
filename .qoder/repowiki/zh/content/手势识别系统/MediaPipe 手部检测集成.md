# MediaPipe 手部检测集成

<cite>
**本文引用的文件**
- [hand_tracker.py](file://hand_tracker.py)
- [main.py](file://main.py)
- [config.py](file://config.py)
- [renderer.py](file://renderer.py)
- [voice_recognizer.py](file://voice_recognizer.py)
- [utils/drawing.py](file://utils/drawing.py)
- [utils/geometry.py](file://utils/geometry.py)
- [effects/base_effect.py](file://effects/base_effect.py)
- [effects/rasengan.py](file://effects/rasengan.py)
- [effects/chidori.py](file://effects/chidori.py)
- [effects/fireball.py](file://effects/fireball.py)
- [effects/particle.py](file://effects/particle.py)
- [requirements.txt](file://requirements.txt)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖分析](#依赖分析)
7. [性能考量](#性能考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本项目是一个基于 MediaPipe Hands 的手部检测与手势识别系统，结合语音触发与特效渲染，构建了“火影忍术 AR 特效”应用。系统通过摄像头采集视频帧，使用 MediaPipe 进行手部关键点检测与左右手识别，再结合手势分类与语音识别，驱动三种特效（螺旋丸、千鸟、豪火球）的渲染与播放。项目同时实现了跳帧策略、位置平滑、特效生命周期管理与粒子系统等优化，兼顾实时性与视觉表现。

## 项目结构
项目采用按功能模块划分的组织方式，主要模块如下：
- 主程序入口：负责初始化摄像头、手部跟踪器、语音识别器、渲染器与状态机，驱动主循环。
- 手部跟踪器：封装 MediaPipe Hands 模型，负责关键点检测、左右手识别、手势分类与结果缓存。
- 渲染器：负责特效合成、位置平滑与 Alpha 混合，输出最终画面。
- 语音识别器：基于 Vosk 的离线中文语音识别，支持模拟模式降级。
- 几何与绘制工具：提供手势分类算法、手掌中心计算与 HUD 绘制。
- 特效系统：抽象基类与三种特效的具体实现，包含粒子系统与生命周期管理。
- 配置模块：集中管理摄像头分辨率、MediaPipe 参数、特效参数与性能档位。

```mermaid
graph TB
subgraph "应用入口"
M["main.py<br/>主循环与状态机"]
end
subgraph "感知与识别"
HT["hand_tracker.py<br/>MediaPipe 手部跟踪"]
VR["voice_recognizer.py<br/>语音识别"]
end
subgraph "渲染与合成"
RD["renderer.py<br/>特效合成与平滑"]
DU["utils/drawing.py<br/>HUD 绘制"]
end
subgraph "几何与手势"
GX["utils/geometry.py<br/>手势分类与中心计算"]
end
subgraph "特效系统"
BE["effects/base_effect.py<br/>特效基类"]
RS["effects/rasengan.py"]
CD["effects/chidori.py"]
FB["effects/fireball.py"]
PT["effects/particle.py<br/>粒子系统"]
end
subgraph "配置"
CF["config.py<br/>全局配置"]
end
M --> HT
M --> VR
M --> RD
M --> DU
HT --> GX
RD --> BE
BE --> PT
RS --> BE
CD --> BE
FB --> BE
M --> CF
```

图表来源
- [main.py:136-278](file://main.py#L136-L278)
- [hand_tracker.py:34-183](file://hand_tracker.py#L34-L183)
- [renderer.py:15-155](file://renderer.py#L15-L155)
- [utils/geometry.py:1-186](file://utils/geometry.py#L1-L186)
- [effects/base_effect.py:23-204](file://effects/base_effect.py#L23-L204)
- [effects/particle.py:14-151](file://effects/particle.py#L14-L151)
- [config.py:1-92](file://config.py#L1-L92)

章节来源
- [main.py:136-278](file://main.py#L136-L278)
- [config.py:1-92](file://config.py#L1-L92)

## 核心组件
- MediaPipe 手部跟踪器：封装 MediaPipe Hands 模型，提供初始化配置、帧处理、结果缓存与主手选择。
- 手势分类与几何工具：基于 21 个关键点的距离比值法与角度法进行手势分类，计算手掌中心。
- 渲染器与特效系统：特效基类统一管理生命周期、透明度与粒子池；三种特效分别实现不同视觉风格。
- 语音识别器：Vosk 离线中文识别，支持模拟模式降级。
- HUD 绘制工具：使用 PIL 支持中文绘制，OpenCV 原生绘制 FPS，提供调试信息。

章节来源
- [hand_tracker.py:34-183](file://hand_tracker.py#L34-L183)
- [utils/geometry.py:98-186](file://utils/geometry.py#L98-L186)
- [renderer.py:15-155](file://renderer.py#L15-L155)
- [effects/base_effect.py:23-204](file://effects/base_effect.py#L23-L204)
- [voice_recognizer.py:26-247](file://voice_recognizer.py#L26-L247)
- [utils/drawing.py:1-333](file://utils/drawing.py#L1-L333)

## 架构总览
系统采用“感知-决策-渲染”的流水线式架构：
- 感知：摄像头采集帧 → BGR 转 RGB → MediaPipe 手部检测 → 手势分类与左右手识别。
- 决策：状态机根据稳定手势与语音命令决定特效触发与冷却。
- 渲染：渲染器将特效叠加到画面，使用 Alpha 混合与位置平滑提升观感。

```mermaid
sequenceDiagram
participant Cam as "摄像头"
participant Main as "主程序(main.py)"
participant Tracker as "手部跟踪器(hand_tracker.py)"
participant MP as "MediaPipe"
participant Geo as "几何工具(utils/geometry.py)"
participant SM as "状态机(main.py)"
participant Ren as "渲染器(renderer.py)"
participant Eff as "特效(effects/*)"
Cam->>Main : 读取帧
Main->>Tracker : process_frame(frame, skip)
Tracker->>Tracker : BGR→RGB + flags.writeable=False
Tracker->>MP : hands.process(frame_rgb)
MP-->>Tracker : multi_hand_landmarks + multi_handedness
Tracker->>Geo : classify_hand_gesture(landmarks)
Geo-->>Tracker : gesture
Tracker-->>Main : HandResult 列表
Main->>SM : update(stable_gesture, palm_pos, timestamp)
SM-->>Main : jutsu_name, effect_instance
Main->>Ren : render_frame(frame, hand_results, primary_hand, effect, timestamp)
Ren->>Eff : effect.render(overlay, anchor_x, anchor_y, timestamp)
Ren-->>Main : 合成后的帧
Main-->>Cam : 显示/保存
```

图表来源
- [main.py:182-262](file://main.py#L182-L262)
- [hand_tracker.py:58-113](file://hand_tracker.py#L58-L113)
- [utils/geometry.py:98-152](file://utils/geometry.py#L98-L152)
- [renderer.py:80-138](file://renderer.py#L80-L138)

## 详细组件分析

### MediaPipe 手部跟踪器与初始化配置
- 初始化配置要点
  - 静态图像模式：关闭，启用连续视频流跟踪。
  - 最大手数：由配置项控制，支持同时检测左右手。
  - 检测置信度与跟踪置信度：用于过滤误检与维持跟踪稳定性。
- 图像处理优化
  - BGR→RGB 转换：在处理前进行，避免重复转换。
  - 写保护标志：将输入帧设置为不可写，减少不必要的内存拷贝与复制。
- 多手检测与主手选择
  - 遍历多手关键点与左右手标签，构造结果对象。
  - 主手优先策略：优先右手，否则返回第一只手。
- 手势防抖
  - 连续 N 帧稳定才确认手势，降低误触发概率。

```mermaid
classDiagram
class HandTracker {
+process_frame(frame, skip) HandResult[]
+get_primary_hand(hand_results) HandResult?
+draw_landmarks_on_frame(frame, hand_results) ndarray
+release() void
-hands Hands
-mp_hands
-mp_drawing
-mp_drawing_styles
-_cached_results HandResult[]
-_gesture_hold_count int
-_stable_gesture str?
}
class HandResult {
+landmarks List
+handedness str
+palm_center Tuple~float,float~
+gesture str
+confidence float
}
HandTracker --> HandResult : "生成"
```

图表来源
- [hand_tracker.py:34-183](file://hand_tracker.py#L34-L183)

章节来源
- [hand_tracker.py:37-47](file://hand_tracker.py#L37-L47)
- [hand_tracker.py:76-81](file://hand_tracker.py#L76-L81)
- [hand_tracker.py:85-106](file://hand_tracker.py#L85-L106)
- [hand_tracker.py:137-155](file://hand_tracker.py#L137-L155)
- [hand_tracker.py:115-135](file://hand_tracker.py#L115-L135)

### 手势关键点与坐标系统
- 关键点索引
  - 手腕：0
  - 拇指：MCP=1, IP=2, 指尖=4
  - 食指：MCP=5, PIP=6, 指尖=8
  - 中指：MCP=9, PIP=10, 指尖=12
  - 无名指：MCP=13, PIP=14, 指尖=16
  - 小指：MCP=17, PIP=18, 指尖=20
- 坐标系统
  - MediaPipe 返回归一化坐标 (x, y) ∈ [0, 1]。
  - 渲染器提供归一化到像素的转换接口。
- 手掌中心
  - 使用手腕、中指 MCP 与小指 MCP 的三角形重心作为近似中心。
- 手势分类
  - 四指使用距离比值法判断弯曲程度，拇指单独处理。
  - 放宽阈值，提高触发灵敏度：≥2 根手指伸直即判为“张开”，≥4 根完全弯曲且拇指也弯曲判为“握拳”。

```mermaid
flowchart TD
Start(["输入: 21 个关键点"]) --> FingerLoop["遍历四指(食/中/无名/小)"]
FingerLoop --> RatioCalc["计算指尖/MCP 比值"]
RatioCalc --> FingerState{"比值范围"}
FingerState --> |<0.35| FullyBent["完全弯曲"]
FingerState --> |0.35~0.70| HalfBent["半弯曲"]
FingerState --> |≥0.70| Straight["伸直"]
FullyBent --> ThumbCheck["拇指比值"]
HalfBent --> ThumbCheck
Straight --> ThumbCheck
ThumbCheck --> Classify{"综合判断"}
Classify --> |≥4 弯曲且拇指弯曲| Fist["握拳"]
Classify --> |≥2 伸直| Open["张开"]
Classify --> |其他| HalfFist["半张开/半握拳"]
Open --> End(["输出: open"])
HalfFist --> End
Fist --> End
```

图表来源
- [utils/geometry.py:98-152](file://utils/geometry.py#L98-L152)
- [utils/geometry.py:154-169](file://utils/geometry.py#L154-L169)

章节来源
- [utils/geometry.py:11-18](file://utils/geometry.py#L11-L18)
- [utils/geometry.py:154-169](file://utils/geometry.py#L154-L169)
- [utils/geometry.py:98-152](file://utils/geometry.py#L98-L152)

### RGB 转换与内存写保护优化
- BGR→RGB 转换：在处理前进行，确保 MediaPipe 输入格式正确。
- 写保护标志：将输入帧设置为不可写，减少不必要的内存拷贝与复制，提升性能。
- 结果恢复：处理完成后恢复写保护标志，保证后续绘制与显示正常。

章节来源
- [hand_tracker.py:76-81](file://hand_tracker.py#L76-L81)

### 多手检测与左右手识别
- 多手检测：遍历多手关键点与左右手标签，构造结果列表。
- 左右手识别：使用分类器标签与置信度，标签为 "Left"/"Right"。
- 主手选择：优先右手，否则返回第一只手，作为特效锚点。

章节来源
- [hand_tracker.py:85-106](file://hand_tracker.py#L85-L106)
- [hand_tracker.py:137-155](file://hand_tracker.py#L137-L155)

### 手势防抖与稳定手势
- 防抖机制：连续 N 帧保持一致才确认手势，降低误触发。
- 稳定手势属性：对外暴露稳定手势，供状态机使用。

章节来源
- [hand_tracker.py:115-135](file://hand_tracker.py#L115-L135)
- [config.py:25](file://config.py#L25)

### 渲染器与特效合成
- 位置平滑：使用指数移动平均（EMA）对归一化坐标进行平滑，减少抖动。
- Alpha 混合：仅对特效覆盖区域进行混合，保持背景不变。
- 特效渲染：根据主手位置与旋转角度，渲染对应特效。

```mermaid
classDiagram
class Renderer {
+smooth_position(new_pos) Tuple~float,float~
+normalized_to_pixel(norm_pos) Tuple~int,int~
+render_frame(frame, hand_results, primary_hand, active_effect, timestamp) ndarray
+update_fps(timestamp) void
-_overlay ndarray?
-_smoothed_pos Tuple~float,float~?
-smoothing_alpha float
}
class BaseEffect {
+start(timestamp) void
+update(timestamp) void
+render(canvas, anchor_x, anchor_y, timestamp) void
+is_finished() bool
+reset() void
-particle_pool ParticlePool
-phase str
-alpha float
-anchor Tuple~int,int~?
}
Renderer --> BaseEffect : "调用渲染"
```

图表来源
- [renderer.py:15-155](file://renderer.py#L15-L155)
- [effects/base_effect.py:23-204](file://effects/base_effect.py#L23-L204)

章节来源
- [renderer.py:38-58](file://renderer.py#L38-L58)
- [renderer.py:80-138](file://renderer.py#L80-L138)
- [effects/base_effect.py:49-99](file://effects/base_effect.py#L49-L99)

### 语音识别与触发
- Vosk 离线中文模型：后台线程持续监听麦克风音频，匹配关键词映射。
- 降级策略：若模型缺失或设备不可用，切换到模拟模式。
- 触发冷却：防止频繁触发同一命令。

章节来源
- [voice_recognizer.py:47-70](file://voice_recognizer.py#L47-L70)
- [voice_recognizer.py:118-168](file://voice_recognizer.py#L118-L168)
- [voice_recognizer.py:204-247](file://voice_recognizer.py#L204-L247)
- [config.py:30-42](file://config.py#L30-L42)

### HUD 绘制与调试信息
- 中文支持：使用 PIL 在 OpenCV 画布上绘制中文，解决 putText 不支持中文的问题。
- 调试信息：手势标签、语音状态、FPS、状态栏与特效名称。
- 性能提示：根据 FPS 动态调整颜色，直观反馈性能。

章节来源
- [utils/drawing.py:15-50](file://utils/drawing.py#L15-L50)
- [utils/drawing.py:281-314](file://utils/drawing.py#L281-L314)
- [main.py:216-240](file://main.py#L216-L240)

## 依赖分析
- 外部依赖
  - OpenCV：图像采集、绘制与混合。
  - MediaPipe：手部关键点检测与连接关系。
  - Vosk + PyAudio/SoundDevice：离线中文语音识别。
  - NumPy：数值计算与数组操作。
- 内部模块耦合
  - 主程序依赖手部跟踪器、语音识别器、渲染器与特效模块。
  - 手部跟踪器依赖几何工具与配置模块。
  - 渲染器依赖特效基类与粒子系统。
  - 特效模块依赖粒子系统与配置模块。

```mermaid
graph LR
REQ["requirements.txt"] --> CV["opencv-python"]
REQ --> MP["mediapipe"]
REQ --> VS["vosk"]
REQ --> PA["pyaudio"]
REQ --> SD["sounddevice"]
REQ --> NP["numpy"]
MAIN["main.py"] --> HT["hand_tracker.py"]
MAIN --> VR["voice_recognizer.py"]
MAIN --> RD["renderer.py"]
MAIN --> FX["effects/*"]
HT --> CFG["config.py"]
HT --> GEO["utils/geometry.py"]
RD --> FX
FX --> PT["effects/particle.py"]
FX --> CFG
VR --> CFG
```

图表来源
- [requirements.txt:1-12](file://requirements.txt#L1-L12)
- [main.py:23-26](file://main.py#L23-L26)
- [hand_tracker.py:13-21](file://hand_tracker.py#L13-L21)
- [renderer.py:11](file://renderer.py#L11)
- [effects/base_effect.py:15-20](file://effects/base_effect.py#L15-L20)
- [voice_recognizer.py:17-23](file://voice_recognizer.py#L17-L23)

章节来源
- [requirements.txt:1-12](file://requirements.txt#L1-L12)
- [main.py:23-26](file://main.py#L23-L26)

## 性能考量
- 跳帧策略：通过性能档位配置 skip_frames，降低检测频率，提升整体帧率。
- 分辨率与粒子上限：高分辨率与高粒子数会显著增加 CPU/GPU 压力，建议按档位调整。
- 位置平滑：EMA 平滑可减少抖动，但会引入轻微延迟，可根据场景调节平滑系数。
- 写保护标志：减少不必要的内存拷贝，提升处理效率。
- 特效生命周期：合理设置特效持续时间与淡出阶段，避免长时间渲染造成卡顿。

章节来源
- [config.py:65-88](file://config.py#L65-L88)
- [renderer.py:38-58](file://renderer.py#L38-L58)
- [hand_tracker.py:76-81](file://hand_tracker.py#L76-L81)
- [effects/base_effect.py:74-92](file://effects/base_effect.py#L74-L92)

## 故障排查指南
- 摄像头无法打开
  - 检查 CAMERA_ID 与权限；确认摄像头连接正常。
  - 参考初始化日志与错误提示。
- MediaPipe 检测不稳定
  - 调整检测置信度与跟踪置信度；适当提高最小检测置信度以减少误检。
  - 确认环境光线充足，避免强光直射或过暗环境。
- 手势误触发或不触发
  - 调整 GESTURE_HOLD_FRAMES，增大可降低误触发但会增加延迟。
  - 放宽/收紧手势阈值（当前已放宽，便于触发）。
- 语音识别不可用
  - 确认 Vosk 模型路径存在；若缺失或导入失败，系统将降级为模拟模式。
  - 检查麦克风权限与设备可用性。
- 渲染卡顿
  - 降低分辨率或减少粒子数；启用跳帧策略。
  - 检查特效持续时间与淡出阶段设置。

章节来源
- [main.py:161-163](file://main.py#L161-L163)
- [config.py:20-25](file://config.py#L20-L25)
- [config.py:30-42](file://config.py#L30-L42)
- [voice_recognizer.py:47-70](file://voice_recognizer.py#L47-L70)
- [effects/base_effect.py:74-92](file://effects/base_effect.py#L74-L92)

## 结论
本项目通过 MediaPipe 手部检测与手势分类，结合语音识别与特效渲染，构建了一个完整的 AR 忍术体验系统。系统在保证实时性的前提下，提供了良好的视觉效果与交互体验。通过合理的参数配置与性能优化策略，可在不同硬件环境下获得稳定的运行表现。

## 附录
- 配置参数最佳实践
  - 检测置信度：在光照良好时可设为较高值；弱光或复杂背景可适度下调。
  - 跟踪置信度：保持适中，避免频繁丢失跟踪。
  - 最大手数：双人场景建议设为 2。
  - 手势防抖：根据交互需求调整帧数，平衡响应速度与稳定性。
  - 性能档位：根据设备性能选择合适档位，优先保证流畅度。
- 常见问题与解决方案
  - 摄像头权限：确保应用具有访问摄像头的权限。
  - 语音模型：提前下载并放置 Vosk 模型至指定目录。
  - 特效卡顿：降低分辨率、减少粒子数或启用跳帧策略。