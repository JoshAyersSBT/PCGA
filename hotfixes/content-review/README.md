# PCGA Content Review and automatic disc routing

Use this source directory on a PCGA 0.22.17 appliance with the Blu-ray episode review hotfix. Run the read-only compatibility check, then install.

    sudo python3 install.py
    sudo python3 install.py --apply

The installer saves changed files under /var/backups/pc-game-archive/content-review, restarts pcga-manual-review and recreates pcga-status. Refresh the portal. On restart command failure it restores the original files and retries startup. For manual rollback restore the saved pcga-manual-review and pcga_discdb_publish.py to /usr/local/sbin/ and server.py to /opt/pc-game-archive/status/ preserving installed permissions. Restart both services. Code rollback leaves published media intact.

The review queue shows one routing plan. Automatic metadata suggestions use the configured search providers. Selecting Use metadata saves the identity. Search results alone never authorize automatic publication. Sequential TV numbering still includes every video and needs review.

For an exact DiscDB pressing with individual episode files, the existing automatic classifier schedules the publisher. A short indexed disc title under five minutes and under one third of the shortest episode can go to series extras. A long title matching the combined episode duration within two seconds is retained in the original rip. Unresolved tracks, runtime mismatches and conflicting destinations stop this route. The existing multi-episode split workflow is separate.

The original rip is preserved in media/episode-archive/discdb under the pressing hash. Episode and extra files use hard links. In-place writes to a library file also affect its archived link.

Run python -B test_review.py and python -B test_routing.py from the source folder with the sibling project fixtures and Node.js available.
The status strip and Control Center use the authenticated review inventory, including duplicates. Run python -B test_counts.py to test count and availability states.

Set `PCGA_PORTAL_FIXTURE` to a compatible PCGA `status/server.py` snapshot for the portal tests.
