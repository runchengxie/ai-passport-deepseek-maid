# 发布版本与本地构建留存

[English](releases.md)

到 [GitHub Releases](https://github.com/runchengxie/ai-passport-deepseek-maid/releases) 下载选定的实验里程碑。日常中间构建只在本地留存。预览版不代表长期稳定：此前八小时运行曾在内存分配器中崩溃，原因仍在排查。

| 预览版本 | 固件源码 | 内容 |
|---|---|---|
| `milestone-2026-12-06-display-sleep` | `1f45bfd` | 熄屏和恢复的对照基线 |
| `milestone-2026-12-07-reply-review` | `49b1135` | 当前普通 Wi-Fi WakeNet 固件；静态回复翻页和真实对话已实测 |

第二版搭配后端源码 `c708544`；后续文档提交没有改变对应固件和后端代码。每个压缩包记录完整固件提交号和二进制校验值，不能只凭发布日期或较新的标签判断二进制来源。

压缩包只包含四段明确列出的构建文件、可移植的来源记录、校验文件，以及项目、依赖、字体和美术授权说明。不含设备备份、NVS、身份、密钥、私人音色 ID、原始日志、ELF/map 和完整 sdkconfig。项目代码的许可证不能替代第三方条款；鲸鱼娘美术仍遵循 CC BY-NC-SA4.0。

安装仍需开发者手动操作。先按[备份恢复说明](recovery.zh-CN.md)备份并核对设备，不能整片擦除或把包里所有文件直接写进去。已经使用兼容布局的设备只更新程序时，应保留原引导程序、分区表、NVS、CardID 和配套素材。发布清单说明构建来源，不等于已核准你的具体设备可以烧录。

## 本地保留规则

项目数据根目录为 `DATA_ROOT/ai-passport`。完整设备备份、运行环境和工具链、当前后端、开发所需依赖、未完成的唤醒模型研究、诊断证据、日志、测试输入和设计素材都保留。发布文件上传并下载校验后，才清理逐一登记的历史固件生成目录。源码仓库和未完成的工作树不属于构建缓存。

`tools/snapshot_archives.py archive` 会在 `archives/snapshots` 创建私有 gzip tar 归档及 SHA256 回执，逐项校验文件和最新源目录清单，但不删除源目录。回执保留原路径和文件元数据，私有清理索引记录原目录与归档、回执的对应关系。这些归档可能含调试和私人信息，不能上传为公开 Release 附件。

移除源目录是独立操作，需要单独留存的回执校验值、未变化的源文件和归档、受保护路径排除，以及已在外部确认写入任务全部结束。每次移除前检查服务、任务、打开的文件及下游引用。仅扫描进程不能证明没有写入者；无法确认就保留源目录。中断时检查隔离目录和日志，不直接删除。

只归档的示例（先配置 DATA_ROOT）：

```sh
python tools/snapshot_archives.py archive --data-root "$DATA_ROOT/ai-passport" --snapshot experiments/old-experiment/generated-firmware
```

恢复时先对照回执校验归档哈希、检查文件列表，再解压到新建的空目录，内容均位于 `snapshot/` 下。不要覆盖正在运行的环境或原路径。归档、回执、索引应一起保留；节省的是压缩后的磁盘占用，历史仍可恢复。

## 可重新生成的网页缓存清理

后续审计清掉了五份闲置历史网页的 `node_modules` 和实验专用npm内容缓存，回收实际分配空间1,073.22MiB。五份锁文件相同，共286条包记录（根记录和285项带完整性校验的依赖）。源码、配置与锁文件、截图、发布产物和npm日志均保留。需要时在保留的构建目录执行 `npm ci` 重建依赖，需要访问软件包服务，不调用模型API。私有审计和回执位于 `stability-followup-20261207/web-cache-cleanup-v1`。固件归档、备份、当前环境和研究数据保留；后续应优先处理已证明可重建的重复文件，而非尚未解决的故障证据。

## 去重归档的恢复方法

历史固件目录可迁移为 `sha256-gzip-files-v1`：相同文件内容只压缩保存一次，每个版本分别保留完整路径、权限及纳秒时间记录。恢复时复制成独立文件，不让不同版本共用恢复后的文件节点。原tar压缩流的哈希留作来源记录；可恢复的是原目录的内容和元数据，而不是逐字节相同的gzip容器。

`tools/deduplicate_snapshots.py` 只提供不删除输入的 `migrate`、`verify` 和 `restore` 操作，需要Linux的文件系统落盘屏障和禁止覆盖的原子发布功能。迁移必须提供单独留存的原索引哈希，核对归档、回执及每个tar成员，不移除输入。失败时保留私有未完成目录，供检查。`verify` 核对所有被引用的内容和清单，必须提供单独登记的目录清单哈希；该哈希和主索引应保留在清单自身之外。

迁移后，`archives/index-20261207.json` 是恢复入口，登记具体存储目录、清单、哈希和原目录对应关系。索引指向去重存储时，应使用新工具，不再依赖历史回执里的旧tar路径。旧回执及移除日志仍保留作审计记录。私有历史构建不能上传为公开Release附件。

根据保留的索引设置 `SNAPSHOT_STORE` 和 `CATALOG_SHA256`，不要仅重新计算被修改清单的哈希就将其视为已核准：

```sh
python tools/deduplicate_snapshots.py verify --store "$SNAPSHOT_STORE" --expected-sha256 "$CATALOG_SHA256"
mkdir -m 700 "$DATA_ROOT/ai-passport/recovery"
python tools/deduplicate_snapshots.py restore --store "$SNAPSHOT_STORE" --expected-sha256 "$CATALOG_SHA256" --source experiments/b1-wakenet-20261205/baseline --destination "$DATA_ROOT/ai-passport/recovery/baseline"
```

恢复目标必须是私有父目录下的新路径。链接、不安全文件名、未知元数据、损坏内容和已有输出会被拒绝；失败时保留未发布的临时恢复目录，不覆盖用户文件。只有全部版本和内容通过校验、真实完整恢复与原清单一致、复核后的原目录到新存储映射已落盘、没有运行任务使用旧包时，才能移除原tar。安装下载缓存另行处理：已经安装的工具、固定版本记录和当前诊断环境继续保留。
