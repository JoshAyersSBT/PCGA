# v0.19.49 — album sourcing in PCGA

Audio > Sources adds album metadata search, available source selection, and album queueing. The shared PCGA appliance identity is used by a server-side Soulbeet client; the browser is not given the appliance password, Soulbeet session cookie, or slskd API key. Soulbeet's slskd configuration is populated when empty, but an existing differing configuration is preserved and results in an error. The `/music` folder is registered if needed.

Album operations require the HTTPS portal and a same-origin request. A temporary root-owned search cache holds the source data; clients send an opaque search token and index rather than arbitrary download paths or file lists. Files are queued only into the existing dedicated PCGA Soulbeet `/music` mount. PCGA's existing theme settings and player remain in place. Soulseek account credentials still need to be entered in PCGA Audio > Sources.

The upgrade supports the reviewed v0.19.42, v0.19.43, and v0.19.48 baselines. It preserves the v0.19.48 proxy mount and standard preflight, backups, and rollback behavior. Imported albums still rely on Soulbeet, slskd, beets, and the normal PCGA library scan; monitor transfer/import status in Soulbeet when necessary.

**Validation limit:** Python and mock HTTP tests run locally and as upgrade preflight. The workstation's Docker engine was unavailable, so the complete flow has not been exercised against the live Soulbeet image or a real Soulseek account. Source interfaces were reviewed against the supplied Soulbeet 0.8.0 source. The default Docker tag is still `latest`, which may change independently of this release. Verify service setup and a permitted test album on the appliance before relying on the feature.
