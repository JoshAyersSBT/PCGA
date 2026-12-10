# Bundled NetBird helper

The Windows x64 installer uses the same NetBird 0.81.3 executable and Wintun DLL carried by PCGA TV Client v0.3.2. The helper runs in userspace, listens on the local machine, and stores its state under the Tauri client profile.

The bundled license is in [vendor/netbird/LICENSE](vendor/netbird/LICENSE).

The source tree includes the official Wintun 0.14.1 signed Windows x64 DLL and its [prebuilt binaries license](vendor/netbird/WINTUN-LICENSE.txt). The DLL checksum matches the official Wintun download.

[NetBird 0.81.3 release and source](https://github.com/netbirdio/netbird/releases/tag/v0.81.3) · [Official Wintun download](https://www.wintun.net/)
