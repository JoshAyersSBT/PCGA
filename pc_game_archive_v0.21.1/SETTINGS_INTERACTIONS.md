# PCGA settings interaction standard

Applies to new and updated settings surfaces, beginning with compression in 0.21.1. The implementation follows the explicitly requested UI UX Designer skill while retaining PCGA's existing theme and navigation.

| Interaction | Required behavior |
| --- | --- |
| Editing | Local draft; visible Unsaved changes state; no network write on a checkbox change. |
| Commit | One explicit primary Save action. Disable duplicate submission and editing during the request. Validate constraints inline and on the server. |
| Cancel | Read the latest saved values and discard the local draft; never send a settings write. |
| Refresh/navigation | Keep dirty edits and filter values. Preserve a dirty draft locally across reloads; clear it after Save/Cancel. |
| Concurrent edits | Send a revision with Save. Reject a stale save, preserve its draft, show an actionable conflict message and offer Reload saved settings. |
| Failure | Persistent inline error near the action. Keep edits and provide retry; do not report Saved after failure. |
| Long actions | First preview scope/consequences; then one explicitly named command. Queueing and saving defaults remain distinct. |
| Progress | Per-item phase and real percentage when measurable; queued/checking states remain indeterminate. Preserve focus while polling. |
| Background work | Survive closing settings; show a compact home indicator linked to full details. Cancelling a waiting item is explicit. |
| Estimates | Label model-based estimates, their basis and practical limits. Separate rendition savings, extra staging usage and actual disk reclamation. |
| Storage absence | Show NAS readiness; retain original files and wait for a required backup target. Never fall back to a local directory posing as NAS. |
| Defaults | Off until explicitly saved. State whether a default affects future files, current files or queued jobs. |
| Accessibility | Associated labels, fieldsets/legends, native form controls, at least 44 px action targets, visible keyboard focus, progress labels, persistent alert errors and restrained status announcements. |
| Responsive behavior | Two columns on wide screens, one on narrow screens; no horizontal page scrolling or hidden essential actions. |

`components/settings-behavior.js` supplies cloned saved/draft state, dirty detection, safe refreshes and accepted revisions. Component tests and browser behavior tests are part of the acceptance standard for subsequent settings changes. The standard guides future migrations; unrelated legacy panels have not all been rewritten in this release.
