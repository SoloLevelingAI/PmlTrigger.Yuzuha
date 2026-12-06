# PmlTwin desktop product review

Review references: [Apple Design Awards](https://developer.apple.com/design/awards/) (interaction, visuals and inclusivity as a critique lens), [Fluent 2 accessibility](https://fluent2.microsoft.design/accessibility), [WCAG 2.2](https://www.w3.org/TR/WCAG22/) (contrast, keyboard, visible focus and reflow), and [Playwright visual comparison](https://playwright.dev/docs/test-snapshots). Axe is useful for rule scanning, not a substitute for testing the job and failure recovery. No contest is entered; this is not a certification.

| Review | First finding | Change / gate |
| --- | --- | --- |
| First screen | Simulation buttons were the whole product; no engineering task | Lead with a catalogue item, its source, direct references and missing data. Keep simulation in a separate tab. |
| Trust | A simulated success can look like production success | Synthetic/demo or imported labels in the UI and CLI, explicit runtimeVerified:false in receipts. No AVEVA credentials or writable project access. |
| Error recovery | File import could otherwise erase the only readable result | Invalid or oversized uploads retain the current snapshot. Deliver a clear local message rather than clearing the workspace. |
| Human and script | Interactive-only menus force automation to scrape screens | Shared catalogue parser, direct command, JSON-only stdout, actionable stderr, distinct exit codes for invalid input, missing referenced objects, and nonexistent requested item. |
| Visual accessibility | Status must remain legible without reading colors | Labels accompany every flag. Use 44px action targets, visible focus, real labels, and a single column at narrow sizes. |
| Review evidence | A screenshot alone does not prove interaction | Check real browser at wide and narrow widths, use keyboard controls, test both import success and malformed rejection, inspect exported receipts, capture real GUI and CLI outputs. |

CLI exit codes: 0 = report emitted (including unresolved unless strict); 2 = input or usage error; 3 = strict report with unresolved targets; 4 = requested item absent. A valid import is a neutral PmlTwin snapshot, not a proprietary AVEVA export.

## Second pass
Windows browser testing exposed an OS-localized Chinese file input even though the application was set to English. Replaced the visible native control with a localized action; the OS picker remains owned by the browser. Corrected background repeat on short pages and aligned CLI reference columns by the widest label. These changes require refreshed screenshots and an English-visible-text regression.
