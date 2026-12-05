# Observer correction after 0.22.6

Transfers started before the progress update provide no byte telemetry. The
observer now refreshes their running state on each poll, without adding duplicate
rows. They continue to show an indeterminate bar rather than a false delay label.

Apply `sudo python3 repair.py` after 0.22.6. The repair guards the source structure,
backs up the activity module, validates the reader, and restores the module on
failure. No services or transfers restart. The original 0.22.6 package and its
hashes remain unchanged.
