# PCGA 0.22.8 — compact shared pipeline notifications

Compression now uses the same notification as disc ingest, NAS backups and
offload. Each active worker shows its filename, codec, worker number, phase and
measured stage percentage. Unknown or stale progress is indeterminate. Waiting
files appear as a queue count rather than hiding active workers. Completion and
errors use the existing system notification; the full queue remains in settings.

The shared panel is narrower, with smaller headings and tighter spacing. Its
height is capped at 250 px on desktop/mobile, with keyboard-accessible scrolling
for concurrent jobs. TV layout keeps larger text and safe-area placement. All
pipelines inherit the global theme. Full filenames are available as hover titles.

The stable View queue button opens compression settings and retains focus through
polling. Settings drafts remain independent. The separate home-screen compression
card is removed, and the existing compression poll feeds the shared notification
without additional requests. Queue controls, compression settings and backend
behavior are unchanged.

Requires **0.22.7**. Run on the appliance:

```sh
sudo bash upgrade_to_v0.22.8.sh --check
sudo python3 install.py
```

Only portal code and the control version declaration change. Activation restarts
the portal and control service, and preserves compression, archive, retention and
NAS worker processes. Existing settings, queues, 14/60-day protections, media and
historical release packages remain unchanged. Failures restore prior code.
