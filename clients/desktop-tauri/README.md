# PCGA TV Client for Windows

This local fork uses Tauri 2 and the shared Microsoft Edge WebView2 Runtime. The Windows x64 installer carries the PCGA service, Node.js, and the existing NetBird helper. The PCGA server and Android client do not need an update.

Tauri installs alongside the Electron client. On first launch it copies the saved pairing, client ID, and bundled NetBird state from `%APPDATA%\pcga-tv-client`. It saves subsequent pairing changes under `%APPDATA%\com.pcga.tvclient.tauri`. Portal cookies belong to the WebView2 profile, so the portal may ask you to sign in again.

The Media menu opens optical-disc import. The Tools menu opens the debug console and WebView2 DevTools. Existing TLS pins and the desktop, TV, tablet, and mobile layout choices use the same server contract.

## Build

Use Windows x64, Node.js 22.12 or newer, current stable Rust, and WebView2. The Windows build also needs an MSVC C++ toolchain or MinGW-w64 with `gcc` and `windres` on PATH.

```powershell
npm ci
powershell -ExecutionPolicy Bypass -File scripts/fetch-node-runtime.ps1
npm run check
npm test
npm run dist:win -- --ci
```

The runtime download script verifies the published SHA-256 before extracting the pinned Node.js distribution. Set `PCGA_NODE_DIST` to override its location with an extracted official Windows x64 Node.js distribution.

`npm start` starts the development build. The release installer appears in `src-tauri/target/release/bundle/nsis`, or under the directory in `CARGO_TARGET_DIR`. When building with MinGW in a checkout whose path contains spaces, set `CARGO_TARGET_DIR` to an absolute path without spaces for `windres`.
