# PCGA Thin-Client UI Mode Contract

The thin client chooses one of:

```text
tv
tablet
desktop
mobile
```

The client communicates the choice in three places.

## 1. Pairing/bootstrap JSON

```json
{
  "ui_mode": "desktop",
  "screen_layout": "desktop"
}
```

`ui_mode` is the canonical field. `screen_layout` is mirrored for compatibility with server-side naming.

## 2. Portal URL

```text
/?pcga_ui_mode=desktop&pcga_client=thin-client
```

This lets the portal JavaScript select the correct layout before relying on viewport/pointer heuristics.

## 3. HTTP request headers

```text
X-PCGA-UI-Mode: desktop
X-PCGA-Client: thin-client
```

The Windows Tauri client adds these headers to portal requests for the connected host and configured hosts of the paired archive. Android WebView supplies them on the initial portal navigation.

## Recommended portal resolution order

```text
valid explicit pcga_ui_mode from thin client
    -> use requested layout
otherwise valid X-PCGA-UI-Mode from thin client
    -> use requested layout
otherwise per-browser manual Screen layout override
    -> use override
otherwise
    -> existing automatic viewport/touch/pointer detection
```

Validate the value against the four-mode allow-list before applying it. Unknown values should fall through to the existing automatic behavior.

The thin client deliberately sends the mode on each connection rather than asking the server to bind one layout permanently to the appliance or user account.
