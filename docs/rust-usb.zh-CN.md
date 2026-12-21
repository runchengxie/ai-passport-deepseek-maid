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

仅使用可信程序。启动器通过标准输入传入临时令牌。Rust 子进程只接收 UL2 封装，在新的 hello 到达时连接本机回环服务，连接和单次发送的超时均为 5 秒。两个方向串行处理，写入阻塞会延迟读取。不支持生产配置、TLS 或旧版裸 APU1。自动重开串口需要显式启用。第 6 轮结束后按 Ctrl+C 退出。重启后去掉 `--passportd` 即可对照 Python。用 `tools.replay_report --device` 分别检查每次启动的数据。结束后恢复原应用。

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

## 2026-12-14 常驻回放与断线测试

在上面的 USB 实验命令中加 `--watch`，固定录音服务和 Rust 桥接就会一直运行，直到收到 Ctrl+C 或 SIGTERM。默认仍限时 5 分钟。仅用于专用回放固件，不能和日常 Wi-Fi 控制台或串口监视器共用。请选择稳定的设备路径。设备缺失、串口中断或后端关闭时，桥接从 250 毫秒开始重试打开串口，等待时间逐次翻倍，最长 8 秒。重建连接需设备重新发送 hello。未完成的帧、旧连接编号和之前的请求不会被沿用。主机不会修改串口权限，不能保证恢复断开时的同一轮对话。

如需打包 Linux 用户服务，先运行上面的构建脚本，在装有项目依赖的稳定 Python 环境中执行下列命令。所有路径使用绝对路径。`LAB_RELEASE` 应为仓库外尚不存在的稳定目录。服务包包含 Rust 程序和回放所需 Python 模块，引用现有解释器、音频和字幕，不复制密钥。它不会安装、启动或启用服务。

```sh
python -m tools.stage_passportd --target "$LAB_RELEASE" \
  --binary "$CARGO_TARGET_DIR/release/passportd" --port "$SERIAL_DEVICE" \
  --pcm "$FIXTURE" --subtitle "$SUBTITLE"
systemd-analyze --user verify "$LAB_RELEASE/passportd-lab.service"
```

验证时使用临时伪串口。一个常驻进程从设备缺失开始，随后替换串口节点，再关闭后端连接，共建立 3 个会话，旧消息转发次数为 0。另一次测试从独立目录启动打包程序，在收到首包音频后终止，串口设置恢复。已验证用户单元语法，未启用系统服务，也未实测物理拔插、长期运行或权限丢失后的恢复。

## 离线语音和任务演示

`bash rust/check.sh` 也会测试 [MOSS-Live 播放回执](https://platform.moss.cn/docs/reference/moss-live/)的一个子集。假定已协商 16 kHz 单声道 PCM16。合成音频经过伪串口、Rust、回环 WebSocket 和真实 Opus 编解码器。模拟播放器在第 30 毫秒停止时确认第一段 20 毫秒，再报告下一段已播 10 毫秒。第二轮正常播完。没有接入云端，没有实测声学播放进度或全双工。

运行 `cargo run --locked --manifest-path rust/standalone/Cargo.toml --example desk` 查看四个模拟任务。输入 1 到 4 切换，y 或 n 做本地选择，r 更新版本，c 重连，q 退出。只有正在显示且等待决定的当前版本可以选择一次。重连清空旧卡片。状态机已为 C3 编译，交互演示只在电脑上运行，不操作真实 Agent。
