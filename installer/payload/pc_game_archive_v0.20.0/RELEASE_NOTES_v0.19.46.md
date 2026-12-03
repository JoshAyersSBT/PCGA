# v0.19.46

- Standard release layout and upgrade.sh replace the separate UI installer.
- Control and portal version markers advance together to 0.19.46.
- Integrates reviewed theme/UI polish while retaining saved preferences.
- Adds Soulbeet source services, TLS launch proxy, service controls and source-account configuration under Audio → Sources.
- Reuses existing upgrade infrastructure; does not invoke unrelated Wolf/NetBird reconciliation.
- Supports the reviewed v0.19.43 portal and previous UI candidate; preserves unrelated backend code.
- First-run source credentials and Soulbeet slskd/library connection remain required.
- Supersedes pcga_ui_install_v0.19.45.zip. Use sudo bash ./upgrade.sh.
