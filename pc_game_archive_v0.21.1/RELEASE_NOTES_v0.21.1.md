# PCGA 0.21.1

Extends the deployed 0.21.0 stack with HEVC/AV1 queueing and future ingest defaults. The four requested behaviors are implemented:

1. Bulk preview/queue for all eligible managed MKVs or files matching library, minimum size, source codec, minimum resolution and name. Rough savings and retained-original storage costs are shown before queueing.
2. Per-item backup and encoding progress, explicit queued/checking/publishing/failed states, and a home-screen ingest activity indicator. The serial queue persists across closing settings and supports safe waiting-job cancellation and retries.
3. Opt-in default compression for future matching ingests after settling. Enabling it baselines the existing library. Publishing verified copies is an explicit option; otherwise they are staged for review.
4. Optional raw original backup before compression to the configured, mounted Mirror NAS. Independent SHA-256 verification, endpoint checks and content-addressed backup paths protect originals. Backup-enabled jobs wait when NAS is unavailable.

The panel establishes shared settings interaction behavior: draft/Save/Cancel, persistent dirty drafts, non-mutating preview, inline errors, revision conflict handling, preserved filters/focus and background progress. A reusable draft helper and acceptance contract are included. Unrelated legacy panels retain their existing behavior.

Defaults are all off. Existing Play! integration and media remain intact. The original codec engine, HDR/stream guards, preservation/publish/rollback operations and NAS identity checks are reused. Current bulk input scope is settled MKV files in Movies, TV and Home Videos. Savings estimates are models; actual encode output must meet the saved minimum savings. Retained originals mean smaller derivatives alone do not reclaim total local disk space.
