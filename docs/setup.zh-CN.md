# 配置

[English](setup.md)

需要 Python3.12 或更新版本、libopus 和 ffmpeg。以下命令在仓库根目录执行。固件安装属于单独的[手动开发者流程](recovery.zh-CN.md)，这些后端配置步骤不会写入设备。

## 准备后端

保留已有的目录配置，或自行选择绝对路径。例如：

```sh
export CONFIG_ROOT="${CONFIG_ROOT:-${XDG_CONFIG_HOME:-$HOME/.config}}"
export DATA_ROOT="${DATA_ROOT:-$HOME/.local/share}"
mkdir -p "$DATA_ROOT/ai-passport/runtime" "$DATA_ROOT/ai-passport/fixtures" "$CONFIG_ROOT/projects/ai-passport-assistant"
chmod 700 "$CONFIG_ROOT/projects/ai-passport-assistant"
python3 -m venv "$DATA_ROOT/ai-passport/runtime/backend-venv"
. "$DATA_ROOT/ai-passport/runtime/backend-venv/bin/activate"
python -m pip install '.[test]'
python -m pytest
```

**启动后端之前**先生成离线语音文件。源码中包含已署名的上游提示音：

```sh
ffmpeg -i firmware/main/assets/locales/zh-CN/welcome.ogg -ar 16000 -ac 1 -f s16le "$DATA_ROOT/ai-passport/fixtures/welcome-16k.pcm"
```

英文提示音将 `zh-CN` 换成 `en-US`。这是预录音硬件测试，不会调用模型。

## 私有服务配置

[配置模板](../config.example.toml)默认绑定回环地址，供本机测试。连接局域网设备时，请将下例地址替换成电脑实际的私有 IPv4。命令会创建私有配置和随机设备令牌，不打印令牌，也不会覆盖已有文件：

```sh
export PASSPORT_BIND_IP="192.168.1.50"  # 替换成电脑的私有 IPv4
python - <<'PY'
import os, secrets
from pathlib import Path
source = Path('config.example.toml').read_text()
source = source.replace('host = "127.0.0.1"', 'host = "' + os.environ['PASSPORT_BIND_IP'] + '"')
source = source.replace('REPLACE_WITH_A_RANDOM_DEVICE_TOKEN', secrets.token_urlsafe(32))
path = Path(os.environ['CONFIG_ROOT']) / 'projects/ai-passport-assistant/server.toml'
with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
    stream.write(source)
PY
```

个人配置、Wi-Fi 密码、令牌、备份和录音应保存在仓库外。设备令牌与 OpenAI API Key 相互独立。

## 启动前检查

完成环境安装、私有配置和 PCM 音频准备后，运行：

```sh
python -m passport_assistant.doctor
```

跨平台 Python 检查默认使用已有的绝对路径环境变量 `CONFIG_ROOT` 和 `DATA_ROOT`。也可传入 `--config /path/to/server.toml --audio /path/to/speech.pcm`，路径有空格时加引号。PowerShell 环境变量写作 `$env:CONFIG_ROOT` 和 `$env:DATA_ROOT`；Windows 虚拟环境用 `Scripts/Activate.ps1` 激活，也可直接调用其中的 Python。需安装 Python 能找到的 libopus 库。ffmpeg 用于准备音频，播放已有 PCM 文件不需要它。

工具只读取所选服务端配置、可选 TLS 文件和音频，检查运行依赖与 libopus 编解码，并隐藏配置值。不会创建文件、读取供应商凭据、探测端口或设备，也不会启动服务。退出码 0 表示这些检查通过，1 表示输入或依赖需要处理。原始 PCM 无法证明采样率和声道数，必须自行准备 16 kHz 单声道 PCM16。检查通过不代表设备连通、防火墙放行、固件兼容或实际声音正常。

加上 `--start-offline` 才会在检查通过后，用同一组配置和音频启动已有后端。后端监听配置的地址，返回预录音频；按 Ctrl+C 停止。该选项不启用付费服务，也不启动 USB 桥接。

日常通过 Wi-Fi 使用语音唤醒，优先选择 `ai-passport-standalone-wakenet`；只有需要电脑有线桥接时才选择 USB 实验版。内存诊断版用于临时排查，不是另一种日常模式。[里程碑下载和安装边界](releases.zh-CN.md)说明了当前预览包的用途。

固件需另行选择，检查工具不识别或安装固件：

| 版本 | 用途 |
| --- | --- |
| `ai-passport-local` | 通过按键操作的 Wi-Fi 后端联调。 |
| `ai-passport-standalone` | 带独立界面的固件，仍需电脑后端。 |
| `ai-passport-standalone-wakenet` | 显式选择的唤醒词版本，使用前阅读验收边界。 |
| `ai-passport-standalone-usb` | 独立的实验性 USB 固件与桥接，不会自动切换 Wi-Fi。 |

改动设备前，请阅读[独立固件](standalone-firmware.zh-CN.md)、[USB 通道](usb-transport.zh-CN.md)和[受保护的恢复流程](recovery.zh-CN.md)。真实语音服务仍须单独显式启用。

启动后端：

```sh
python -m passport_assistant --config "$CONFIG_ROOT/projects/ai-passport-assistant/server.toml" --audio "$DATA_ROOT/ai-passport/fixtures/welcome-16k.pcm"
```

## 连接设备

独立完成受保护的固件安装流程后，手机连接 `Passport-*` 热点。如果尚未预置后端配置，先打开 `http://192.168.4.1:8080`，填写完整后端地址和私有 `server.toml` 中的设备令牌并保存：

```text
ws://192.168.1.50:18791/xiaozhi/v1/
```

IPv4 替换成上面配置的地址，必须保留 `/xiaozhi/v1/` 路径和结尾斜杠。随后打开 `http://192.168.4.1` 配置 Wi-Fi；务必先保存后端设置，再让 Wi-Fi 配网退出。两个设备页面都不需要 OpenAI API Key。初始连接是面向可信局域网的带认证明文 WebSocket，不应直接暴露到互联网；WSS 证书配置属于单独的远程使用工作。

按 OK 开始录音，再按 OK 提交；播报时按 OK 取消。UP/DOWN 调音量，待机时长按 OK 进入设置。UP/DOWN 选择，OK 应用语言、配网或返回。界面语言不改变麦克风数据和协议标识。付费问答、搜索和 GPT-Live 播报需按各自指南单独开启。
