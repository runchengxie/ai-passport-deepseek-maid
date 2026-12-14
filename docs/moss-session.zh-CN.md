# MOSS-Live 语音检查

[English](moss-session.md)

以下命令只检查本地文件。请使用项目后端的 Python 环境，并安装 libopus。将个人 TOML 文件保存在仓库外，权限设为 0600，在 `[moss_live]` 下填写非空的 `api_key`。

```sh
python -m tools.moss_session "$CONFIG_ROOT/projects/ai-passport-assistant/moss-live.toml"
```

加上 `--live` 会发起一次真实请求。每次调用前都要核对[价格](https://platform.moss.cn/pricing)和已批准的预算，程序不会自动限制费用。[1.1 会话](https://platform.moss.cn/docs/reference/moss-live/)由服务端管理播放计时，关闭任务委派。程序通过 `response.create` 请求朗读固定中文短句，在内存中将收到的 PCM16 转为 60 毫秒的 Opus 帧并解码。程序不上传麦克风音频，不保存录音，不启动设备服务，也不自动重试。收到用量回执仅说明服务端返回了用量信息。

2026 年 12 月 14 日的一次测试中，从发送朗读请求到收到首包音频耗时 194 毫秒，不含建连和配置时间。音频长 1,920 毫秒，共 32 帧。这次只测了指定文本的首包时间，尚未验证对话延迟、打断、扬声器播放和 DSH 集成。
