# v0.19.76

## TV experience

- More readable episode rows with responsive thumbnails, summaries, air dates, ratings, progress and watched/resume badges.
- Per-device autoplay preference under Settings → Media & Photos, off by default.
- Cancelable eight-second Up next screen. Manual continuation works with autoplay disabled.
- Keep the same player/fullscreen panel between episodes; resolve the upcoming episode while the current episode plays. Quality, fit, speed and volume persist. Use each new file's valid default audio/subtitle streams rather than carrying incompatible numeric indices across files.
- Cancel pending work on close, replay or seeking; ignore stale lookup and playback-prepare responses.
- Report completion before offering the next episode and avoid reporting the same stopped session again on transition.

## Episode collection

The Jellyfin API's `Fields` parameter accepts ItemFields enum values, not arbitrary DTO property names. Existing season, episode and NextUp requests included unsupported names. The TV guide now requests supported fields (`ChildCount`, `Overview`, `ProviderIds`) and separately enables user data. Standard response properties provide numbering, runtime, date and rating. Reference: https://typescript-sdk.jellyfin.org/interfaces/generated-client.ShowApiGetEpisodesRequest.html and https://github.com/jellyfin/jellyfin/blob/master/MediaBrowser.Model/Querying/ItemFields.cs .

Guide results retain provider IDs and multi-episode end numbers. Missing data stays unknown instead of borrowing another episode's metadata. Deduplicate IDs, filter foreign-season rows, clamp resume progress, and sanitize malformed values. The new read-only `/api/jellyfin/next-episode?item_id=...` endpoint uses the configured Jellyfin playback user and current episode's server identity to find the next available numbered episode across seasons. It scans at most 5,000 guide records; an incomplete or ambiguous guide returns no automatic target.

## Compatibility and deployment

The release's component source is the supplied v0.19.75 plus the guarded TV edits. The upgrader patches recognized snippets in the installed server and preserves all other code. All checks complete before any installed file is written. Existing v0.19.75 music functionality remains included. Timestamped backups are under `/var/backups/pc-game-archive/tv-v0.19.76-*`.

## Validation and limits

Ten new Python tests cover episode resolution, pagination, missing/foreign/virtual records, season boundaries, multi-episode files, duplicate numbering, malformed metadata, invalid IDs, idempotence and upgrade conflict refusal. Seven Node tests cover autoplay off/on, cancellation, stale requests, close-during-lookup, errors, movies, replay and seeking. Portal JavaScript is syntax checked. Existing album and playlist tests and TV journey tests are run against the packaged component. Desktop and 390px mobile layouts and saved setting persistence are inspected in the browser using synthetic episode fixtures.

Live Jellyfin playback, transcoding delay, browser autoplay permissions and appliance deployment remain unverified. This improves continuity but does not promise gapless video. The guide uses the metadata already indexed by Jellyfin; it does not scrape external services, write metadata or rematch disc rips. Browser autoplay restrictions can still require pressing Play. Existing media files are not modified.
