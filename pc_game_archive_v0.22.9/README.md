# PCGA 0.22.9 — short, auto-minimizing pipeline status

Disc ingest, compression and NAS activity share a short horizontal strip. Cards
sit side by side on wide screens and wrap on smaller screens. There are no
internal scrollbars, clipped card rows, subtitle rows, or View queue button.
Headers retain the codec/type and phase, filename, worker and progress. Long
filenames and detailed phase information remain available through hover titles
and accessible progress labels. Full queue controls remain in settings.

The strip minimizes after **five seconds**, leaving a small summary such as
**2 active · 32 actions queued**. Both counts are live. Select the summary to
expand details. Hovering or keyboard interaction suspends auto-minimization;
after leaving the panel, the five-second timer resumes. Percentage updates do
not keep reopening it. A newly started job briefly opens its notification.
An idle queue shows only its count, and the strip hides when no work remains.

Existing theme colors, surface styles, progress behavior, unknown/stale states
and completion/error notifications remain shared across pipelines. This is a
UI-only update from **0.22.8**: encoding, queues, settings, media and 14/60-day
offload protection are unchanged. Running encoders, ingest and NAS workers stay
running; only the portal and control service restart. Failed activation restores
the previous code.

On the appliance:

```sh
sudo bash upgrade_to_v0.22.9.sh --check
sudo python3 install.py
```
