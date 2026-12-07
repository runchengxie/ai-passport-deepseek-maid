# 鲸鱼娘界面与音色设置

[English](companion-ui.md)

操作说明：[回复回看与排错](voice-ux.zh-CN.md)。

用户明确希望接近[原鲸鱼娘桌宠项目](https://github.com/Oliver649453661/deepseek_in_esp32s3)，因此采用其真实蓝发鲸鱼娘素材，替换早期简化像素草稿。参考版本固定为 `0d14e6039c5f1ed497eddd212092ac4ed745799f`。待机、魔方／思考、开心／回答、惊讶四组动作来自 [PC2005-cloud/dsh-pet](https://github.com/PC2005-cloud/dsh-pet)，源文件 Git blob 校验值保存在 `firmware/main/local_terminal/assets/sources.json`。

素材采用 CC BY-NC-SA 4.0，与程序代码许可分开。须保留角色原型作者 @上善无形、鲸鱼娘设计者 @ZipZipPipe 和动画项目 PC2005-cloud/dsh-pet 的署名。完整说明与源清单位于同一目录，生成的发布文件也应附带。转换素材用于个人非商业设备。

## 界面和操作

顶部保留网络和电量，中部显示角色，下方只保留一个当前对话框，移除常驻角色说明和底部操作文字。音量仅在调整时通过顶部通知短暂显示。原始帧为 96×112，显示时放大 1.5 倍。顶部状态显示到 60 秒的录音计时，仍需在截止前手动按 OK 提交。思考、回答和错误切换对应动作，表示设备状态，并非逐字口型同步。

待机时长按 OK 打开设置。上下键选择项目，OK 切换语言、音色、表达方式，或进入配网、返回。音色和表达方式保存在 terminal NVS，从下一次按键录音时发送并生效。设置外保留原有录音、提交、取消和音量操作。默认英文，支持切换中文；后端错误说明跟随语言，协议标识保持不变。

支持 `marin`、`coral`、`shimmer`、`cedar`、`alloy`、`ash`、`ballad`、`echo`、`sage`、`verse` 十种音色。表达方式为自然、明亮、轻柔；后两者添加成年女性口吻的描述性指令，不保证听感中的年龄、音高或性别。每轮用独立且不可变的服务配置。未实现自定义声音克隆。[官方音色说明](https://developers.openai.com/api/docs/guides/realtime-conversations#voice-options)。

## 复现资源构建

将清单中四个原视频下载到外部数据目录，并核对固定的 Git blob 校验值；不执行上游插件代码。转换器使用带 libvpx-vp9 和 libx264 的系统 ffmpeg：

下载固定来源的文件后，按下表改成本地文件名；用 `git hash-object` 对照清单中的 Git blob 哈希（不是普通文件 SHA1）：

| 清单中的 `webm.path` | 转换器需要的本地文件名 |
|---|---|
| `dsh-pet/assets/webm/待机呼吸休闲.webm` | `idle.webm` |
| `dsh-pet/assets/webm/原地专心玩魔方.webm` | `cube.webm` |
| `dsh-pet/assets/webm/点击回应-开心跃动.webm` | `happy.webm` |
| `dsh-pet/assets/webm/被吓一跳.webm` | `alert.webm` |

```sh
python tools/build_companion_assets.py --source "$DATA_ROOT/ai-passport/source/whale" --output "$DATA_ROOT/ai-passport/assets/whale"
python tools/build_firmware.py --output "$DATA_ROOT/ai-passport/builds/whale-release" --companion-pack "$DATA_ROOT/ai-passport/assets/whale/whale.pack"
```

保留统一镜头和每组约十秒的完整动作，以每秒五帧播放。WHALE02 资源格式保留原素材完整透明通道和半透明边缘，将 RGB565 颜色与 A8 透明度分别有界编码，不把背景色写进帧。界面使用单一中性浅色；已存亮度高于 65% 时降低到 65%，更低的设置和 Sage 选择保持不变。四组共 200 帧，资源包约 2.61 MB。受限 RLE 解码器只用一个 32,256 字节 RGB565/A8 帧缓冲和 256 字节读取缓冲，不把整段动画放进 RAM。动画包从现有 assets 分区内偏移 2 MiB 开始存放，构建时拒绝与基础资源重叠或超出分区。当前合并资源约 4.71 MB，位于原有 0x4a0000 分区内；程序和身份分区偏移不变。

资源或内存不可用时禁用动画，保留语音功能。实际画面、语音时内存余量、菜单持久化和选定音色播报仍需实机验收，主机测试和编译不等同于硬件验证。旧像素草稿仅作为设计历史保留，不是最终选定形象。

## 界面初始化和默认音色

角色必须在 `LocalDisplay::SetupUI()` 内，等 `SpiLcdDisplay::SetupUI()` 创建实际控件父级后再挂载。板级构造阶段只初始化驱动，不代表主界面已建立。第一版安装在此前创建角色，导致人物没有显示；新增回归测试编译实际 SetupUI 覆盖方法，检查调用顺序和幂等性。按用户明确选择，新设置默认 Sage 和明亮表达，已有菜单选择仍然保留。

WHALE02 固件必须配套安装新的透明资源包，旧 WHALE01 资源会被安全拒绝。
