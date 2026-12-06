# PmlTwin offline simulator

A browser workbench and terminal simulator for exercising PmlTwin workflows independently of AVEVA, Windows, license servers, accounts and virtual machines. Both interfaces share one engine. English is the default; Simplified Chinese is optional.

- GUI: run `node build-gui.mjs`, then open `PmlTwin-Simulation-Workbench.html` in a browser. It is a single local file, not a web server, and makes no network requests.
- Terminal: run `node sim.mjs`. Use `--help` for scenarios and options.
- Automation: `node sim.mjs --json --scenario happy license login host preview apply readback dynamic`.
- Tests: `node test.mjs`. Optional browser regression: build first, then run `node gui/test.cjs` with available Playwright and `CHROMIUM_BIN` pointing to a Chromium-compatible executable.

The bundled scenarios are synthetic. The happy path exercises mock license, sign-in, Host and Ribbon; the three fault scenarios keep later steps from falsely reporting success. Receipts always identify the offline origin and set `runtimeVerified` to false.

The observed mode deliberately lacks evidence in this source checkout. Never substitute synthetic data for observed evidence. For a private replay, a separately reviewed, sanitized receipt and checksum index can be provided locally under `fixtures/`. Its index must bind the E3D release and source; the checksum confirms file consistency, not authenticity. Static evidence cannot establish live Ribbon loading, real license checkout, or login. Do not collect passwords or copy vendor implementation.
