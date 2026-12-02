# PCGA 0.22.2

Fixes overlapping game-library buttons. Catalog panels now use one scrolling surface instead of shrinking their controls to fit all content. Headers, actions, search and filters retain their own height; controls wrap, and the close button remains at the upper right. PC card actions wrap within their cards. Global colors, fonts, themes, radius and focus styling remain in effect.

Only catalog views are targeted; game detail layouts, emulators, archive imports and compression workers are unchanged. Both PC and console menus were checked at desktop/tablet/mobile sizes, across global themes and TV scaling. The last game remains reachable by scrolling.

Upgrade from 0.22.1 with sudo bash upgrade_to_v0.22.2.sh. The installer backs up and updates portal code and the control-plane version only. It does not restart archive/compression workers or active game sessions.
