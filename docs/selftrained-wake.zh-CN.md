# 自己训练唤醒词

[English](selftrained-wake.md)

**可以自己训练“你好肥鱼”。** 获取官方定制 **WakeNet9s** 模型，是保留现有推理接口的一条路线。开放路线是 OHF microWakeWord 训练 → 量化流式 TFLite 模型 → TFLite Micro 加匹配的音频特征提取器。这需要实现另一套运行时适配并在 C3 上验证，不能把 TFLite 文件直接替换成 `wn9_data`。当前设备仍使用**你好小智**，没有提交官方申请。

## 已经确认的事情

[OHF 训练框架](https://github.com/OHF-Voice/micro-wake-word/tree/4665173cd35f1cff9a61e06fc427f124766c488e) 采用 Apache-2.0。[训练笔记本](https://github.com/OHF-Voice/micro-wake-word/blob/4665173cd35f1cff9a61e06fc427f124766c488e/notebooks/basic_training_notebook.ipynb) 会生成、增强样本，训练非流式模型，再导出量化流式模型。默认合成语音是英语，不能据此断言中文发音和识别质量已经解决。作者也明确提醒：基础笔记本通常无法直接训练出可用检测器。选一句唤醒词只是开始，还需要合适的正样本、相似发音负样本、环境语音、误触发调参和未参与训练的说话人测试。

代码许可不等于训练数据许可。笔记本提醒，其默认增强数据混合了不同限制，默认配方仅适合个人非商业用途。训练和发布新模型前，需要逐项记录合成声音、正负样本、房间响应和噪声数据的来源与使用权。本次实验没有下载训练数据或录音，没有安装 TensorFlow，也没有开始训练。

[ESPHome 运行时源码](https://github.com/esphome/esphome/tree/884448b9ff45dc98ecaa1ec7c6fd701fb8623f4b/esphome/components/micro_wake_word) 接受 ESP32 配置，推理任务默认不绑定核心，只有显式选择核心 1 时才检查双核能力。因此不能笼统说“C3 不能运行 microWakeWord”，但这也不是这块板子的性能保证。该版本使用 `esp-tflite-micro 1.4.1`、`esp-nn 1.5.0` 和 `esp-micro-speech-features 1.2.3`。[ESP-NN 选择逻辑](https://github.com/espressif/esp-nn/blob/9f16d67ff3fd238976f39904f8afcd8f6a1f43f6/include/esp_nn.h) 为专用 S3/P4 内核以外的目标提供通用优化和 ANSI 路径。C3 没有这些芯片的向量加速，通用内核的耗时仍需实测。

## 可复现的公开基线

本次只取得已有英语模型 **Okay Nabu**，用于结构和运行时可行性检查。[模型仓库](https://github.com/esphome/micro-wake-word-models/tree/40ff33f57f8fc6ad71a75ef085abbf742495b225) 明确将 Apache-2.0 应用于权重和清单，已连同 LICENSE、NOTICE 一并保存。这不是训练好的“你好肥鱼”模型。

| 静态检查项 | 结果 |
| --- | --- |
| 模型来源版本 | `40ff33f57f8fc6ad71a75ef085abbf742495b225` |
| 模型文件大小 | 60,264 字节 |
| 模型 SHA-256 | `0689abe1912a95a3318a0d8cb2e67bad0cbcfe3e24dd6e050c75debddfb6f891` |
| 清单 SHA-256 | `6dd65604f70fe5ea9d1af73a7bf239529d1fbabc363807f45d2b22ce464ddbed` |
| 主图输入 | int8 `[1, 3, 40]` |
| 主图输出 | uint8 `[1, 1]` |
| 主图结构 | 94 个张量，55 个算子 |
| 内置算子种类 | 13 种 |
| 上游张量内存池配置 | 26,080 字节；来自清单，不是本机实测 |

模型需要 CALL_ONCE、VAR_HANDLE、RESHAPE、READ_VARIABLE、CONCATENATION、STRIDED_SLICE、ASSIGN_VARIABLE、CONV_2D、DEPTHWISE_CONV_2D、SPLIT_V、FULLY_CONNECTED、LOGISTIC 和 QUANTIZE。状态变量还需要独立分配器。张量内存池不包含特征提取、任务栈、队列、音频缓冲、状态变量存储和应用自身开销。Flash 模型大小不是运行内存需求。

在 Linux 上，检查工具只依赖 Python，不导入 TensorFlow，不执行模型代码：

```sh
python tools/inspect_tflite.py /path/to/okay_nabu.tflite \
  --output "$DATA_ROOT/ai-passport/experiments/<task>/inventory.json"
```

工具只接受不超过 4 MiB 的本地普通文件，限制向量条目总数为 16,384，检查偏移边界，拒绝文件本身为符号链接，拒绝覆盖报告。它只读取本次所需的格式子集，不负责模型真伪、完整 FlatBuffer 校验、算子兼容性或许可验证。上级目录必须可信。报告中的 `tensor_arena_bytes` 保持 null，`runtime_verified` 保持 false。

实验记录位于 `DATA_ROOT/ai-passport/experiments/selftrained-wake-20261206/`。`sources.json` 保存固定版本 URL、大小和哈希；`models/` 保存权重、清单和许可；`training-source/` 是固定版本的公开训练代码；`esphome/`、`esp-nn/` 保存检查过的公开源码。`inventory.json`、`c3-harness/`、`c3-build-bench.log`、`pytest-final.log` 保存 Git 外的生成证据。可从固定版本仓库的 `models/v2/okay_nabu.json` 获取清单，检查或嵌入模型前核对上述哈希。

## C3 运行时验收

隔离探针注册基线的全部 13 类算子，只嵌入公开基线，使用 ESP-IDF 6.1.1 和前述两个固定运行时依赖。探针运行时将申请 65,536 字节张量内存池和 16,384 字节变量内存池，作为测试上限，不代表实测需求。它没有麦克风特征提取、唤醒判定、Wi-Fi、动画或应用适配。ESP32-C3 编译已经成功，确认所选算子注册和内核可以编译链接，并不代表推理运行成功。修订后的探针复制了产品的 8 MiB 分区表（应用起点 `0x10000`，身份区 `0x356000`），配置为 160 MHz、8 KiB 主任务栈。程序设计为执行 20 次合成零特征推理，每次之间让出 CPU 30 ms，记录分配、内存池、堆和耗时，释放内存池后打印 `DONE`。量化零值不是麦克风实测静音。应用代码不执行 NVS、擦除、配网、eFuse、GPIO、麦克风或网络操作。设备运行仍需单独审查和备份，仅考虑写应用区；不要执行自动生成的引导程序、分区表或合并镜像烧录命令。

编译成功只能确认对应目标的符号和内核能链接。设备上的 `AllocateTensors`/`Invoke`、实际内存池需求、连续流式推理耗时、调度和总堆内存/最大连续块需要分别测量。主机结构检查和清单数值不能代替这些测试。之后还要将 16 kHz 特征提取和流式检测与真实透明动画一起运行，沿用现有本地唤醒策略中的忙时禁用、模型分配与释放流程，并保留按键回退。运行时预算通过后，再训练目标中文唤醒词，并按[验收说明](wake-word-request.zh-CN.md)比较误触发、漏检、不同说话人、距离、噪声和取消后重新布防。

## C3 编译记录

隔离探针使用 `CONFIG_NN_OPTIMIZED=y`，编译命令选择了 TFLM 的 `kernels/esp_nn/conv.cc`、`depthwise_conv.cc` 和 `fully_connected.cc`。ESP-NN 1.5.0 在 C3 上将卷积和深度卷积映射到通用优化 C 实现，全连接映射到 ANSI C 实现。依赖锁中 esp-nn 的组件哈希为 `55d167047662a4dc5cc67981581d5e5a98bdca5be80253921dbc526130ff5317`，esp-tflite-micro 为 `bdb2625ed976d5b861177cdc295abc6738724f84f4c7c60fc58c721d2b30bed6`。

- 探针应用二进制：**300,928 字节**，SHA-256 `bb36735d81743d3c45420161cc2d3e5ddfe6453f3b1b7d410174c8780265d288`。
- 链接器报告的 DRAM 区使用量：**45,393 字节**，其中可执行代码 34,898、data 5,951、BSS 4,544。这是独立小程序，不是产品应用。
- 静态 RAM 统计不包含代码中动态申请的 65,536 + 16,384 字节内存池。这里没有实际分配、调用、CPU 或识别测试结果。
- `build-evidence.json` 保存探针源码、生成的 SDK 配置、依赖锁、ELF/map/二进制及结构报告的哈希。`c3-size.txt` 保存内存报告，`c3-image-info.txt` 确认 C3/8 MiB 镜像及校验和；当前 SDK 配置是 `sdkconfig.bench`。`create-wake-harness.py` 在 Git 外保存生成脚本（`--model` 和 `--directory` 指定输入和新目录，拒绝覆盖目录）；已逐字节验证其能重现 7 个源码/模型文件。可在现有 IDF 环境中显式指定配置，重建保留的工程；不要执行自动生成的烧录命令。

```sh
probe_dir="$DATA_ROOT/ai-passport/experiments/selftrained-wake-20261206/c3-harness"
idf.py -C "$probe_dir" -D SDKCONFIG="$probe_dir/sdkconfig.bench" build
```

## 主机验证记录

工作树起点为 `23b9756`。离线检查器回归测试 **12 项通过**，覆盖错误偏移、字段宽度越过对象边界、截断、不支持的格式版本、超量向量、向量总量限制，以及符号链接和目录拒绝。允许本地回环套接字后，完整仓库测试 **421 项通过、13 项跳过**。固件脚本 unittest **运行 83 项、跳过 27 项，结果 OK**。最初在受限沙箱运行完整测试时，有 26 项因无法绑定本地端口失败（391 项通过、13 项跳过）；开放测试所需的本地套接字权限后复测通过。这些是主机测试，不代表实际唤醒识别或 C3 推理耗时。
