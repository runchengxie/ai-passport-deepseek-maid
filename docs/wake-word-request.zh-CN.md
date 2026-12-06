# “你好肥鱼”唤醒模型需求

[English](wake-word-request.md)

这是已整理的模型需求，**尚未提交定制、下单或安装模型**。

- 项目：[AI Passport DeepSeek Maid](https://github.com/runchengxie/ai-passport-deepseek-maid)，个人鲸鱼娘语音伙伴。
- 首选唤醒词：**你好肥鱼**，拼音 `ni hao fei yu`，四个音节，声调为 `nǐ hǎo féi yú`；角色昵称为“大肥鱼”。
- 平台：ESP32-C3、无 PSRAM、16 kHz 单声道、ESP-SR2.4.7；需要 **WakeNet9s 兼容模型**，明确 SDK 兼容性与许可信息。
- 当前模型：`wn9s_nihaoxiaozhi`，新模型验收前保留。
- 资源预算：取得模型后实测体积、堆与 CPU，保持既有程序／资源分区和完整透明动画，不能套用 S3 模型数据。

也可以通过开放的推理框架自行训练，详见 [microWakeWord 可行性实验](selftrained-wake.zh-CN.md)。下面的厂商路线用于保留现有 WakeNet9s 接口，并非实现目标唤醒词的唯一办法。

## 获取路径

乐鑫的[社区 TTS 需求入口](https://github.com/espressif/esp-sr/issues/88)允许附现有项目链接／介绍，或具有足够支持的建议，但不保证这个词或所需9s版本交付。[定制流程](https://docs.espressif.com/projects/esp-sr/en/latest/esp32/wake_word_engine/ESP_Wake_Words_Customization.html)另有 TTS／真人语料方案，费用需与供应方沟通。[ESP-SR 官方仓库](https://github.com/espressif/esp-sr)列明9s适用于 C3。

尚未联系供应商、公开提交需求、上传样本或购买服务。持续对话 API 授权不等于训练采购授权。

## 安装前验收

取得可校验的模型文件、兼容推理接口和固定源码／构建记录。测量初始化、反复加载、堆／最大连续块及 CPU，并保留动画。按明确样本数测试安静／噪声、近／远距离、日常对话和播放时的误唤醒、取消后重新启用，以及模型失败时的按键兜底。不会用持续上传环境声音替代本地检测。

## 可公开提交的需求正文草案

> 希望申请“你好肥鱼”（nǐ hǎo féi yú）唤醒词，用于上方开源个人鲸鱼娘项目。硬件为 ESP32-C3，无 PSRAM，ESP-IDF6.1.1、ESP-SR2.4.7、16 kHz 单声道。请确认能否交付 WakeNet9s 兼容模型，以及模型文件、推理接口、SDK 版本、分发许可和费用。当前保留 `wn9s_nihaoxiaozhi`；取得模型后会验证资源、识别率、误唤醒和失败回退。

这段是待用户决定是否提交的公开文字，不含账号、密钥、录音或设备身份。没有可用模型时，正式唤醒口令仍为“你好小智”。

## 模型接收与实测对照

明确获得候选模型后，将原始文件及允许分发的条款保存在项目外部数据目录，记录提供方／来源版本、模型名称、适用 ESP-SR 版本和文件 SHA256。不能仅凭目录名称包含“肥鱼”就安装。

```sh
python tools/audit_wake_model.py "$CANDIDATE_MODEL_DIRECTORY" \
  --byte-budget "$WAKE_MODEL_BUDGET_BYTES" \
  --output "$DATA_ROOT/ai-passport/experiments/candidate-wake-inventory.json"
```

字节预算应按候选固件实际资源分配选择。命令只清点 `_MODEL_INFO_`、`wn9_index` 和 `wn9_data`；不能验证模型真伪、许可、推理效果、SDK 接口兼容性或运行内存是否够用，仍需 C3 编译及受保护的实机对照。

计划以现有模型为基线：在近距离／正常距离、安静／背景噪声的各组合下，用普通音量分别尝试 20 次，并观察至少 30 分钟的普通非唤醒语音及播放。记录尝试次数、成功次数、误唤醒次数和唤醒事件到录音开始的软件耗时；软件事件耗时不是声学端到端延迟。这些是拟定样本量，不是已完成结果。还需反复录音、取消、重新待机，并验证模型失败时仍可用按键。默认只保留数字结果，本方案不要求保存录音或向外部上传。
