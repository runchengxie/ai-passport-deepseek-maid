# Verified historical archive deduplication

Owner authorized the proposed cross-version deduplication and removal of redundant installer caches. Implement natively; independent review precedes retiring original archives.

- Keep all old tar archives until a new private store and real recovery pass verification.
- Reuse original SHA256 receipts and validate every original tar member. Store regular-file contents once per SHA256, gzip compressed, with independent per-snapshot path/mode/mtime manifests.
- Never restore using hardlinks: different snapshots may share bytes but require independent metadata. Restore into an exclusively created staging tree under a private parent; publish only when complete.
- Tool defaults are non-destructive: migrate, verify, restore. Require independently recorded index/catalog digests. Reject links, traversal, special modes, overwrite, unknown entry types and corrupt input/content.
- Tests cover round trip, shared contents with distinct metadata, corrupt original/store, unsafe names and existing output.
- Verify every referenced object and manifest, then restore a real complete historical tree and compare its original inventory before deleting any old tar.
- Record canonical catalog, original-to-new mapping, operator journal and actual savings. Keep original receipts and provenance; no compatibility symlinks.
- Clear only audited SDK installer downloads that match pinned package metadata and already-installed versions. Retain installed tools, Python environments, device backups, active8h capture/restoration and unfinished research.
- Update paired recovery/retention guides; run relevant and required tests, review/PR/integrate/cleanup. The active8h diagnostic is separate and must remain untouched.
