# PCGA 0.21.2

- Compression fields inherit the global settings-control appearance across theme, palette, surface, font, radius, light/dark and TV layout settings.
- The home compression indicator uses shared settings-card styling.
- Removed hard-coded brown surfaces and fixed accent/focus/text overrides.
- Added a persistent **Apply & start encoding** control directly below profile/filter options, beside **Preview & estimate**. Save defaults remains a separate future-ingest action.
- Matching previews enable Apply with the file count; changed filters invalidate it. Out-of-order preview responses and repeated Apply clicks are guarded.
- Preserved saved settings, dirty browser drafts, compression workers, queued jobs and media.

This is an interface correction to 0.21.1; it does not change codecs, NAS backup rules, publication or input eligibility.
