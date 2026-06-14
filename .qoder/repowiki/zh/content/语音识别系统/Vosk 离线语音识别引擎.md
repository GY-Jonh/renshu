# Vosk 离线语音识别引擎

<cite>
**本文引用的文件**
- [voice_recognizer.py](file://voice_recognizer.py)
- [main.py](file://main.py)
- [config.py](file://config.py)
- [requirements.txt](file://requirements.txt)
- [hand_tracker.py](file://hand_tracker.py)
- [renderer.py](file://renderer.py)
- [effects/base_effect.py](file://effects/base_effect.py)
- [effects/particle.py](file://effects/particle.py)
- [effects/rasengan.py](file://effects/rasengan.py)
- [effects/chidori.py](file://effects/chidori.py)
- [effects/fireball.py](file://effects/fireball.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考量](#性能考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文件面向 Vosk 离线中文语音识别引擎在本项目中的集成与使用，围绕以下目标展开：
- 深入解释 Vosk 模型的加载机制、初始化流程与配置参数
- 对比 PyAudio 与 SoundDevice 两种音频采集方案的实现差异与选择策略
- 解释采样率、缓冲区大小等关键参数对识别性能的影响
- 说明模型文件路径配置与存在性检查机制
- 提供模型下载、安装与验证的完整步骤
- 涵盖音频设备权限处理与异常情况下的降级策略
- 给出性能优化建议与内存管理最佳实践

## 项目结构
本项目采用“功能模块化 + 配置集中化”的组织方式，语音识别模块独立于主流程，便于在不同环境下优雅降级。

```mermaid
graph TB
subgraph "应用入口"
M["main.py<br/>主程序入口"]
end
subgraph "识别与渲染"
VR["voice_recognizer.py<br/>VoiceRecognizer"]
HT["hand_tracker.py<br/>手势检测"]
R["renderer.py<br/>渲染器"]
end
subgraph "特效系统"
BE["effects/base_effect.py<br/>特效基类"]
P["effects/particle.py<br/>粒子系统"]
RS["effects/rasengan.py"]
CD["effects/chidori.py"]
FB["effects/fireball.py"]
end
CFG["config.py<br/>全局配置"]
REQ["requirements.txt<br/>依赖清单"]
M --> VR
M --> HT
M --> R
VR --> CFG
HT --> CFG
R --> CFG
R --> BE
BE --> P
RS --> BE
CD --> BE
FB --> BE
M --> REQ
```

图表来源
- [main.py:136-278](file://main.py#L136-L278)
- [voice_recognizer.py:26-247](file://voice_recognizer.py#L26-L247)
- [config.py:1-92](file://config.py#L1-L92)
- [requirements.txt:1-12](file://requirements.txt#L1-L12)

章节来源
- [main.py:136-278](file://main.py#L136-L278)
- [config.py:1-92](file://config.py#L1-L92)

## 核心组件
- 语音识别器（VoiceRecognizer）
  - 负责 Vosk 模型加载、后台监听、关键词匹配、状态管理与降级策略
  - 支持 PyAudio 与 SoundDevice 两种采集方案，并具备模拟模式回退
- 配置模块（config.py）
  - 统一管理模型路径、采样率、缓冲区大小、冷却时间、关键词映射等
- 主程序（main.py）
  - 初始化摄像头、手势检测、语音识别、渲染器与状态机，驱动整体流程
- 渲染器（renderer.py）
  - 负责特效合成、位置平滑与画面输出
- 手势检测（hand_tracker.py）
  - 基于 MediaPipe 的手部关键点检测与手势分类
- 特效系统（effects/*）
  - 基于粒子系统的三种忍术特效：螺旋丸、千鸟、豪火球

章节来源
- [voice_recognizer.py:26-247](file://voice_recognizer.py#L26-L247)
- [config.py:30-42](file://config.py#L30-L42)
- [main.py:136-278](file://main.py#L136-L278)
- [renderer.py:15-155](file://renderer.py#L15-L155)
- [hand_tracker.py:34-183](file://hand_tracker.py#L34-L183)
- [effects/base_effect.py:23-204](file://effects/base_effect.py#L23-L204)

## 架构总览
语音识别在本项目中以“后台线程 + 状态机”方式与主流程解耦，确保识别与渲染互不阻塞。

```mermaid
sequenceDiagram
participant Main as "主程序(main.py)"
participant VR as "语音识别器(VoiceRecognizer)"
participant PA as "PyAudio"
participant SD as "SoundDevice"
participant VOSK as "Vosk 引擎"
participant SM as "状态机(JutsuStateMachine)"
Main->>VR : 创建并启动
VR->>VR : 初始化模型/状态
alt Vosk 可用
VR->>PA : 打开麦克风流
PA-->>VR : 音频块
VR->>VOSK : AcceptWaveform(data)
VOSK-->>VR : 结果/部分结果
VR->>VR : 匹配关键词
VR-->>SM : 触发命令
else PyAudio 不可用
VR->>SD : 回退到 SoundDevice
SD-->>VR : 音频块
VR->>VOSK : AcceptWaveform(data)
VOSK-->>VR : 结果/部分结果
VR->>VR : 匹配关键词
VR-->>SM : 触发命令
else 模型缺失/加载失败
VR->>VR : 进入模拟模式
end
```

图表来源
- [voice_recognizer.py:47-247](file://voice_recognizer.py#L47-L247)
- [main.py:168-177](file://main.py#L168-L177)

## 详细组件分析

### 语音识别器（VoiceRecognizer）设计与实现
- 初始化与降级策略
  - 优先尝试导入 Vosk；失败则进入模拟模式
  - 检查模型路径是否存在；不存在则进入模拟模式
  - 加载成功后设置状态为“模型已加载”，否则进入模拟模式
- 后台监听线程
  - 根据是否为模拟模式选择不同的主循环
  - 真实模式下优先使用 PyAudio；若不可用则回退到 SoundDevice；仍失败则进入模拟模式
- 音频采集与识别
  - PyAudio：按配置的采样率与缓冲区大小打开输入流，循环读取音频块，交由 Vosk 进行识别
  - SoundDevice：使用回调式输入流，将音频数据喂给 Vosk
  - 识别结果解析：区分完整结果与部分结果，分别更新部分文本与触发命令
- 关键词匹配与冷却
  - 将识别到的文本与关键词映射进行匹配，满足冷却时间后触发对应忍术命令
- 状态与可用性
  - 提供状态查询、可用性判断与部分文本获取接口，便于调试与 HUD 显示

```mermaid
classDiagram
class VoiceRecognizer {
-bool _running
-Thread _thread
-Lock _lock
-str _status
-bool _model_loaded
-bool _is_mock
-dict _triggered_command
-str _partial_text
-float _last_trigger_time
+start()
+stop()
+get_triggered_command() str
+get_partial_text() str
+get_status() str
+is_available() bool
-_init_vosk()
-_listen_loop()
-_run_sounddevice()
-_mock_loop()
-_on_text(text)
}
```

图表来源
- [voice_recognizer.py:26-247](file://voice_recognizer.py#L26-L247)

章节来源
- [voice_recognizer.py:29-115](file://voice_recognizer.py#L29-L115)
- [voice_recognizer.py:118-201](file://voice_recognizer.py#L118-L201)
- [voice_recognizer.py:226-247](file://voice_recognizer.py#L226-L247)

### 配置参数与模型路径
- 模型路径与名称
  - 模型目录位于项目根目录下的 models 子目录
  - 模型名称固定为“vosk-model-small-cn-0.22”
  - 最终路径为“models/vosk-model-small-cn-0.22”
- 语音识别参数
  - 采样率：16000 Hz
  - 缓冲区大小：4000（约 250ms）
  - 冷却时间：2 秒
  - 关键词映射：中文关键词到忍术名称的映射
- 性能与调试
  - 调试开关：DEBUG
  - 性能档位：high/standard/low，影响分辨率与跳帧策略

章节来源
- [config.py:8-11](file://config.py#L8-L11)
- [config.py:31-42](file://config.py#L31-L42)
- [config.py:65-92](file://config.py#L65-L92)

### 依赖与安装
- Python 依赖
  - OpenCV、MediaPipe、NumPy
  - Vosk、PyAudio、SoundDevice
- 安装方式
  - 使用 pip 安装 requirements.txt 中列出的包
  - 若系统缺少 PortAudio（PyAudio 依赖），需先安装系统级依赖后再安装 PyAudio

章节来源
- [requirements.txt:1-12](file://requirements.txt#L1-L12)

### 识别流程与降级策略
- 流程概览
  - 初始化：检查 Vosk 与模型路径，加载成功则准备识别；失败则进入模拟模式
  - 监听：优先使用 PyAudio；不可用则使用 SoundDevice；仍不可用则模拟
  - 识别：将音频块交给 Vosk，解析结果，匹配关键词，触发命令
- 降级策略
  - Vosk 未安装或模型不存在：模拟模式
  - PyAudio 无法打开设备：尝试 SoundDevice；仍失败：模拟模式
  - 识别异常：继续监听，避免主线程阻塞

```mermaid
flowchart TD
Start(["开始"]) --> CheckVosk["检查 Vosk 可用性"]
CheckVosk --> |不可用| Mock["进入模拟模式"]
CheckVosk --> |可用| CheckModel["检查模型路径存在性"]
CheckModel --> |不存在| Mock
CheckModel --> |存在| LoadModel["加载 Vosk 模型"]
LoadModel --> |失败| Mock
LoadModel --> |成功| Listen["启动监听循环"]
Listen --> TryPyAudio{"PyAudio 可用？"}
TryPyAudio --> |是| PyLoop["使用 PyAudio 采集"]
TryPyAudio --> |否| TrySD["尝试 SoundDevice"]
TrySD --> |可用| SDL["使用 SoundDevice 采集"]
TrySD --> |不可用| Mock
PyLoop --> Recognize["Vosk 识别"]
SDL --> Recognize
Recognize --> Match["关键词匹配"]
Match --> Trigger{"满足冷却？"}
Trigger --> |是| Cmd["触发命令"]
Trigger --> |否| Listen
Cmd --> Listen
Mock --> End(["结束"])
```

图表来源
- [voice_recognizer.py:47-201](file://voice_recognizer.py#L47-L201)

章节来源
- [voice_recognizer.py:47-201](file://voice_recognizer.py#L47-L201)

### 关键词匹配与命令触发
- 匹配逻辑
  - 将识别文本转为小写并去空白，与关键词映射逐项匹配
  - 命中后检查冷却时间，满足则设置触发命令并更新冷却时间
- 冷却机制
  - 使用线程锁保护共享状态，避免并发冲突
  - 冷却时间由配置项控制，防止误触

章节来源
- [voice_recognizer.py:226-247](file://voice_recognizer.py#L226-L247)
- [config.py:33-42](file://config.py#L33-L42)

### PyAudio 与 SoundDevice 的实现差异与选择策略
- PyAudio
  - 优点：成熟稳定，跨平台良好
  - 实现：打开输入流，按缓冲区大小读取音频块，交由 Vosk 识别
  - 异常：麦克风打开失败时，进入回退流程
- SoundDevice
  - 优点：纯 Python 实现，无需编译 PortAudio
  - 实现：回调式输入流，将音频数据喂给 Vosk
  - 异常：回调中仅处理状态标志，避免阻塞
- 选择策略
  - 优先使用 PyAudio；若不可用则回退到 SoundDevice；仍不可用则模拟

章节来源
- [voice_recognizer.py:118-201](file://voice_recognizer.py#L118-L201)

### 音频采样率与缓冲区大小对识别性能的影响
- 采样率（16000 Hz）
  - 适配中文离线模型，兼顾识别精度与计算开销
  - 过低会降低识别质量，过高会增加 CPU/GPU 负担
- 缓冲区大小（4000）
  - 约等于 250ms 的音频块，平衡响应延迟与稳定性
  - 更小的缓冲区可降低延迟但可能增加识别抖动；更大的缓冲区更稳定但延迟更高
- 建议
  - 在保证识别稳定的前提下，尽量使用较小缓冲区以降低端到端延迟
  - 如设备性能不足，可适当增大缓冲区以减少丢帧

章节来源
- [config.py:31-33](file://config.py#L31-L33)
- [voice_recognizer.py:133-139](file://voice_recognizer.py#L133-L139)
- [voice_recognizer.py:190-196](file://voice_recognizer.py#L190-L196)

### 模型文件路径配置与存在性检查机制
- 路径配置
  - 模型目录：项目根目录/models
  - 模型名称：vosk-model-small-cn-0.22
  - 最终路径：models/vosk-model-small-cn-0.22
- 检查机制
  - 初始化时检查路径是否存在；不存在则进入模拟模式
  - 加载模型时捕获异常；异常则进入模拟模式
- 下载与安装步骤
  - 在线下载：访问 Vosk 官方模型仓库，找到中文小模型并下载至 models 目录
  - 校验：确保模型目录包含必要的模型文件
  - 验证：启动程序后查看语音状态是否为“模型已加载”

章节来源
- [config.py:8-11](file://config.py#L8-L11)
- [voice_recognizer.py:47-70](file://voice_recognizer.py#L47-L70)

### 音频设备权限处理与异常情况下的降级策略
- 权限与异常
  - PyAudio 打开设备失败通常与系统权限或设备占用有关
  - 发生异常时，立即进入模拟模式，避免主线程阻塞
- 降级策略
  - 依次尝试：PyAudio → SoundDevice → 模拟模式
  - 每一步失败均记录状态并继续尝试
- 建议
  - 在 Linux/macOS 上优先安装 PortAudio 以支持 PyAudio
  - Windows 上可直接使用 SoundDevice，减少编译依赖

章节来源
- [voice_recognizer.py:132-144](file://voice_recognizer.py#L132-L144)
- [voice_recognizer.py:169-201](file://voice_recognizer.py#L169-L201)

## 依赖关系分析
- 模块耦合
  - main.py 依赖 VoiceRecognizer、HandTracker、Renderer 与特效模块
  - VoiceRecognizer 依赖 config.py 的配置项
  - Renderer 依赖 effects 基类与粒子系统
- 外部依赖
  - Vosk、PyAudio、SoundDevice 为语音识别核心依赖
  - OpenCV、MediaPipe 为视觉处理依赖
- 循环依赖
  - 未发现循环依赖，模块职责清晰

```mermaid
graph LR
MAIN["main.py"] --> VR["voice_recognizer.py"]
MAIN --> HT["hand_tracker.py"]
MAIN --> R["renderer.py"]
VR --> CFG["config.py"]
R --> CFG
R --> BE["effects/base_effect.py"]
BE --> P["effects/particle.py"]
RS["effects/rasengan.py"] --> BE
CD["effects/chidori.py"] --> BE
FB["effects/fireball.py"] --> BE
```

图表来源
- [main.py:136-278](file://main.py#L136-L278)
- [voice_recognizer.py:26-247](file://voice_recognizer.py#L26-L247)
- [config.py:1-92](file://config.py#L1-L92)
- [renderer.py:15-155](file://renderer.py#L15-L155)
- [effects/base_effect.py:23-204](file://effects/base_effect.py#L23-L204)
- [effects/particle.py:57-151](file://effects/particle.py#L57-L151)

章节来源
- [main.py:136-278](file://main.py#L136-L278)
- [voice_recognizer.py:26-247](file://voice_recognizer.py#L26-L247)
- [renderer.py:15-155](file://renderer.py#L15-L155)

## 性能考量
- 识别参数
  - 采样率与缓冲区大小直接影响延迟与稳定性，需结合硬件能力调整
- 跳帧策略
  - 手势检测采用跳帧策略，降低 CPU/GPU 压力
- 渲染与特效
  - 渲染器使用叠加画布与 Alpha 混合，避免重复创建对象
  - 粒子系统采用预分配池与就地更新，减少内存分配
- 线程与锁
  - 识别器使用线程锁保护共享状态，避免竞态
- 建议
  - 在低端设备上优先使用 low 档位，降低分辨率与粒子数
  - 识别线程与渲染线程分离，避免相互阻塞

章节来源
- [config.py:69-88](file://config.py#L69-L88)
- [renderer.py:18-37](file://renderer.py#L18-L37)
- [effects/particle.py:57-103](file://effects/particle.py#L57-L103)
- [voice_recognizer.py:34-37](file://voice_recognizer.py#L34-L37)

## 故障排查指南
- 问题：无法加载 Vosk 模型
  - 检查模型路径是否存在且包含必要文件
  - 查看语音状态是否提示“模型不存在”或“加载失败”
- 问题：麦克风无法打开
  - 检查系统权限与设备占用
  - 查看状态是否提示“麦克风打开失败”，随后进入模拟模式
- 问题：识别不稳定或延迟高
  - 调整缓冲区大小与采样率
  - 降低特效粒子数或分辨率
- 问题：键盘触发无效
  - 确认冷却时间已过
  - 检查模拟模式下键盘触发仅用于调试

章节来源
- [voice_recognizer.py:47-70](file://voice_recognizer.py#L47-L70)
- [voice_recognizer.py:140-144](file://voice_recognizer.py#L140-L144)
- [voice_recognizer.py:211-223](file://voice_recognizer.py#L211-L223)

## 结论
本项目将 Vosk 离线语音识别与 AR 特效有机结合，通过清晰的模块划分与完善的降级策略，在多种环境下实现了稳定可靠的语音触发。通过合理配置采样率与缓冲区大小、优化特效与渲染流程，可在不同硬件条件下获得良好的用户体验。

## 附录
- 模型下载与安装步骤
  - 下载中文小模型至 models/vosk-model-small-cn-0.22
  - 启动程序，观察语音状态是否为“模型已加载”
- 依赖安装
  - 使用 pip 安装 requirements.txt 中的包
  - 若 PyAudio 安装失败，请先安装系统级 PortAudio

章节来源
- [config.py:8-11](file://config.py#L8-L11)
- [requirements.txt:1-12](file://requirements.txt#L1-L12)