# Releases and retained build history

[简体中文](releases.zh-CN.md)

Use [GitHub Releases](https://github.com/runchengxie/ai-passport-deepseek-maid/releases) for selected experimental milestones. Routine intermediate builds stay local. A preview is not a long-run stability guarantee: an earlier eight-hour run crashed in the allocator, and that investigation remains open.

| Preview | Firmware source | Scope |
|---|---|---|
| `milestone-2026-12-06-display-sleep` | `1f45bfd` | Display sleep and restoration baseline |
| `milestone-2026-12-07-reply-review` | `49b1135` | Current ordinary Wi-Fi WakeNet build; static reply review and live conversation accepted |

The second firmware pairs with backend source `c708544`; subsequent documentation commits do not change those firmware/backend trees. Each bundle records the exact full firmware revision and binary hashes. Build dates or a newer tag alone do not identify the binary source.

Bundles contain four explicit build segments, portable provenance, checksums and project/dependency/font/artwork notices. They exclude device backups, NVS, identity, credentials, private voice IDs, raw logs, ELF/map files and full sdkconfig. The project code license does not replace third-party terms; whale artwork remains CC BY-NC-SA4.0.

Installation remains a manual developer workflow. [Back up and inspect your device first](recovery.md). Never erase the chip or blindly flash every segment. For an already compatible configured device, preserve its bootloader, partition table, NVS, CardID and matching assets during an app-only update. A release manifest is build provenance, not approval for your particular device.

## Local retention

The project data root is `DATA_ROOT/ai-passport`. Keep full device backups, runtime/toolchains, active backend releases, current development dependencies, unfinished wake-model research, diagnostic evidence, logs, fixtures and design inputs. Retire only explicitly inventoried historical generated firmware snapshot roots after publication/download verification. Source repositories and unfinished worktrees are not build caches.

`tools/snapshot_archives.py archive` preserves an eligible snapshot as a private gzip tar plus a SHA256 receipt under `archives/snapshots`. It verifies every member and a fresh source inventory, without removing the source. Receipts retain original paths and file metadata; the private cleanup index maps each source to its archive and receipt. These archives can contain debug/private data and must never become public release assets.

Removal is a separate operation requiring an independently recorded receipt digest, unchanged source/archive, protected-path exclusions, and externally established writer quiescence. Audit services, jobs, open files and downstream references before each retirement. Process scanning alone does not prove there are no writers. Without that assurance, retain the source. Journals preserve interrupted retirement state; investigate retained quarantine rather than deleting it.

Example archive-only operation (resolve DATA_ROOT first):

```sh
python tools/snapshot_archives.py archive --data-root "$DATA_ROOT/ai-passport" --snapshot experiments/old-experiment/generated-firmware
```

For recovery, first verify the archive hash against its retained receipt, inspect the member list, then extract into a new empty directory; all members are under `snapshot/`. Do not overwrite a live runtime or the original path. Keep receipts, indexes and archives together. Compression reduces local disk use; the archived history remains recoverable.

## Reproducible web cache follow-up

A later audited cleanup removed five unused historical web `node_modules` trees and the experiment's npm content cache:1,073.22MiB of allocated storage. All five locks were identical, with286 package records: the root plus285 integrity-checked dependencies. Source, manifests/lockfiles, screenshots, distribution output and npm logs remain. Use `npm ci` in a retained build directory to recreate dependencies; it requires package access, not model API usage. The private audit/receipts are under `stability-followup-20261207/web-cache-cleanup-v1`. Firmware archives, backups, active environments and research were retained. Further deletion should target proven reproducible duplicates, not unresolved failure evidence.
