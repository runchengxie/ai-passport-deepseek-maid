# Milestone releases and local artifact hygiene

Owner explicitly requested publishing milestone versions and cleaning local intermediates.
Use two date-named preview releases: display-sleep baseline (firmware1f45bfd) and current
reply review (firmware49b1135, matching backendc708544). No stable claim: prior8h allocator
fault remains unresolved. Owner has confirmed current live answer/voice/review normal.

Publish only source-bound build files with portable manifests/checksums, installation
scope and corresponding-source links. Include root/imported/dependency notices and artwork
attribution/NC-SA terms. No device dumps, NVS, identities, secrets, private voice IDs, raw
logs, ELF/map/sdkconfig or personal configuration uploads. Verify private known values
in memory and inspect the exact outgoing file list before release creation. Retain local
exact debug artifacts and originals; no new firmware writes or model calls.

Inventory before mutation: data31GiB, experiments25GiB, full backups239MiB. Current backend
releasec708544, fallback39b09ab, SDK/runtime and audition-service design inputs are protected.
Current development snapshotrecording-feedback/source, actual-LVGL probes, deferred
selftrained-wake tree and frozen diagnostic/physical artifacts are protected.

Archive only old generated source/build/dependency snapshot directories. Exclude any live
process/unit references, symlinks, Git-managed roots or unexpected special files. Preserve
all contents privately in standard-library gzip tar archives, verify every regular file's SHA256 and tree
metadata against a fresh source inventory, publish an index before removal, then remove
only exact unchanged approved roots. Retirement additionally requires caller-established
writer quiescence, recorded with its concrete service/process/job audit basis. Process
scanning and inventories alone do not prove quiescence or eliminate concurrent-write races;
without coordinated stopped writers, archive only and retain the source. If anything changes or verification fails, retain the
source. No blanket directory deletion, no compatibility symlinks, no device-backup deletion.
Default tooling is non-destructive; explicit application uses the recorded source manifest.
Keep raw logs, experiment records, design, fixtures, data stores and runtime outside scope.

Validate package safety and archive round trips/failure/refusal cases before use. Independent
review of code and concrete plan precedes publishing/removal. Query remote state after
ambiguous writes. Verify downloaded release bytes before local cleanup. Record before/after
usage and archived-byte counts; distinguish compressed savings from irrecoverable deletion.
Update paired guides and data contract; PR/check/integrate, verify main and normal services,
then clean only merged task worktrees. Unstarted8h/fault-UI experiments stay tracked.
