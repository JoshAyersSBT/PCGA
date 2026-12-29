# Archive.org video intake

Open Movies & TV or Add Media and select Import from Archive.org. Paste an Archive.org details, collection or direct video download URL. Preview the list, deselect unwanted files and select Start import. Closing the panel leaves the job running.

Video imports share the existing queue worker, storage checks, checksum verification, pause and retry controls. The picker separates video jobs from mixed software imports. The preview prefers supported originals over alternate encodes. Use a direct file link to choose a specific encode. Supported containers are MP4, M4V, MOV, MKV, WebM, AVI, MPG, MPEG, TS and M2TS. Video mode skips ZIP files and nonvideo attachments.

Each verified video goes to media/metadata-pending with the original filename, a source hint and a provenance file. The regular classifier handles episodes, movies and ambiguous items. Complete means the classifier has received the videos. Check Review Queue for uncertain matches. A prior handoff with identical bytes is not repeated, even after the classifier moves the file.

Deployment on the existing PCGA server uses python3 install.py for preflight and sudo python3 install.py --apply to install. The installer preserves the existing portal and worker under /var/backups/pc-game-archive/archive-video before restarting them. Keep the staging directory and metadata queue on one filesystem. Run sudo python3 -B test_import.py to exercise the worker and classifier locally with synthetic media in a temporary directory.
