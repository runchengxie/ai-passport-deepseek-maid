# Rust USB 实验

[English](rust-usb.md)

建议保留默认 Python 桥接。Rust 独立进程占用较少，值得继续做桌面端测试。C3 混合固件已验证互通，镜像略大，暂未观察到明确的播放性能优势。

## 不接设备复现

使用 Linux、带 rustfmt 和 Clippy 的稳定版 Rust、C++23 编译器，以及装有 websockets 15.0.1 的现有 Python 环境。将 `CARGO_TARGET_DIR` 设为仓库外的任务专属绝对路径。

```sh
rustup target add riscv32imc-unknown-none-elf
bash rust/check.sh
```

脚本验证[协议库](../rust/protocol/src/lib.rs)的长度限制、电脑端 C++ 接口和交叉编译，并用 Linux 伪串口回显检查两个连接编号。测试使用随机回环端口和一次性令牌，覆盖坏帧、最大消息、旧连接拒收和串口设置恢复。计时阶段逐条发送 2,000 个 160 字节的模拟二进制消息。往返耗时包含伪串口、桥接和 WebSocket 回显服务。CPU 时间和结束时的常驻内存只计算桥接进程。

独立的 [esp-hal 与 Embassy 实验](../rust/standalone/src/lib.rs)编译 C3 异步 USB 接收器和四槽 PAT1 音频队列。调用者选定连接和轮次，在同一个执行器上读取和消费，队列满时拒绝新包。编译期 10 KiB 上限只涵盖解码器和队列对象，未计入栈、异步任务状态和执行器。这个库没有板级入口、音频输出、显示或唤醒功能。不能和 ESP-IDF 驱动同时接管 USB。

## 可选真机测试

先读[恢复指南](recovery.zh-CN.md)与[回放流程](replay-lab.zh-CN.md)。只使用 ESP-IDF 6.1.1 和接收缓冲为 2 KiB 的 C3 USB 回放实验版。运行脚本后，在一次性构建目录的 CMake 参数中加入以下选项。

```sh
-DPASSPORT_RUST_ARCHIVE="$CARGO_TARGET_DIR/riscv32imc-unknown-none-elf/release/libpassport_c3.a"
```

改动源码后重建静态库，并核对链接映射中的 `passport_encode` 和 `passport_kind`。构建 C++ 基线时换用新目录且不传这个参数。Rust 负责发送时编码 APU1/UL2 和接收时验证 UL2。C++ 保留外层流解码、接收 CRC 校验、任务和驱动。静态库不使用堆分配，出现 panic 时调用 ESP-IDF 的 abort。

关闭串口监视器，在首次自动请求前运行以下命令。

```sh
PYTHONPATH=backend python -m passport_assistant.replay_lab --reserve \
  --usb-port "$SERIAL_DEVICE" --passportd "$CARGO_TARGET_DIR/release/passportd" \
  --pcm "$FIXTURE" --subtitle "$SUBTITLE"
```

仅使用可信程序。启动器通过标准输入传入临时令牌。Rust 子进程只接收 UL2 封装，在新的 hello 到达时连接本机回环服务，连接和单次发送的超时均为 5 秒。两个方向串行处理，写入阻塞会延迟读取。不支持生产配置、TLS、旧版裸 APU1 或自动重连。第 6 轮结束后按 Ctrl+C 退出。重启后去掉 `--passportd` 即可对照 Python。用 `tools.replay_report --device` 分别检查每次启动的数据。结束后恢复原应用。

## 2026-12-14 实测

同一台 Linux 电脑上做了两次伪串口对照，每次先 Python 后 Rust。Rust 桥接常驻内存为 2,960 至 3,012 KiB，Python 为 27,076 至 27,112 KiB。两次分别累计消耗 70 和 90 毫秒 CPU 时间，Python 分别为 440 和 490 毫秒。往返中位数分别为 115 和 183 微秒，Python 为 294 和 398 微秒。两种方案都需要额外运行 Python 回放服务，进程内存差异不能直接用于估算整套服务的节省量。

源码 `2a5ffbf`，Rust 1.100.1。C++ 镜像为 2,183,536 字节，混合镜像为 2,197,408 字节。同一台 C3 保持混合固件，先测 Rust，重启后测 Python。两次都使用相同的 11.52 秒录音和 240 字节字幕，5 次未打断的回复均写满 192 帧。第 5 轮均在发送 67 包后中断。下表记录设备侧从处理回复到首次调用音频驱动的时间和相邻写入之间的最大空档，单位为毫秒。

| 轮次 | Rust 首次写入 | Python 首次写入 | Rust 最大空档 | Python 最大空档 |
| --- | ---: | ---: | ---: | ---: |
| 1 | 125.920 | 121.254 | 5.554 | 5.558 |
| 2 | 22.429 | 22.437 | 6.917 | 25.729 |
| 3 | 103.020 | 30.476 | 0.355 | 0.354 |
| 4 | 22.433 | 22.433 | 17.312 | 58.239 |
| 6 | 23.652 | 23.644 | 4.119 | 3.788 |

第 3 轮的 4 包预缓冲分别等待 80.5 和 7.9 毫秒。第 6 轮都只等了约 1.1 毫秒。两次先后执行，不能用单轮差异推断因果。没有测量真实出声、耗电或长期稳定性。
