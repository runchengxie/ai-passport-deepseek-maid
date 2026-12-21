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

## Deduplicated historical recovery

The historical firmware trees can be migrated to `sha256-gzip-files-v1`: each distinct regular-file payload is compressed once, while each snapshot keeps its own full path, mode and nanosecond timestamp manifest. Restoring copies bytes into independent files; it does not share restored inodes between versions. Original tar-stream hashes remain provenance, while recovery preserves the original tree contents and metadata rather than identical gzip container bytes.

`tools/deduplicate_snapshots.py` has only non-destructive `migrate`, `verify` and `restore` commands. Linux is required for filesystem durability barriers and atomic no-replace publication. Migration requires the independently retained original-index digest, checks original archive/receipt hashes and every tar member, and never removes its inputs. A failed migration leaves its private incomplete store for inspection. `verify` checks every referenced object and manifest; a separately recorded catalog digest is required. Keep that digest and the canonical archive index outside the catalog itself.

After migration, `archives/index-20261207.json` is the canonical recovery entry: it records the exact store/catalog, digest and original-source mapping. When it identifies a deduplicated store, use the new tool instead of historical tar paths in old receipts. Old receipts and retirement journals remain audit evidence. Private snapshots must not be uploaded as public release assets.

Set `SNAPSHOT_STORE` and `CATALOG_SHA256` from that retained index (do not approve edited metadata merely by calculating a fresh hash):

```sh
python tools/deduplicate_snapshots.py verify --store "$SNAPSHOT_STORE" --expected-sha256 "$CATALOG_SHA256"
mkdir -m 700 "$DATA_ROOT/ai-passport/recovery"
python tools/deduplicate_snapshots.py restore --store "$SNAPSHOT_STORE" --expected-sha256 "$CATALOG_SHA256" --source experiments/b1-wakenet-20261205/baseline --destination "$DATA_ROOT/ai-passport/recovery/baseline"
```

Use a new output path under a private parent. Links, unsafe names, unknown metadata, corrupt content and existing outputs are rejected. Failed recovery retains an unpublished staging tree rather than overwriting caller data. Original tar files may be retired only after all snapshots/objects validate, a real complete recovery matches its original inventory, a reviewed source-to-new-store index is durably published, and live-use checks pass. Installer download caches are separate: installed tools, exact package pins and current diagnostic environments remain protected.
