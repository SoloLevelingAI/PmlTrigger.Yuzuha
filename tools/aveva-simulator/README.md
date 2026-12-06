# PmlTwin offline simulator

A browser workbench and terminal simulator for exercising PmlTwin workflows independently of AVEVA, Windows, license servers, accounts and virtual machines. Both interfaces share one engine. English is the default; Simplified Chinese is optional.

- GUI: run `node build-gui.mjs`, then open `PmlTwin-Simulation-Workbench.html` in a browser. It is a single local file, not a web server, and makes no network requests.
- Terminal: run `node sim.mjs`. Use `--help` for scenarios and options.
- Automation: `node sim.mjs --json --scenario happy license login host preview apply readback dynamic`.
- Tests: `node test.mjs`. Optional browser regression: build first, then run `node gui/test.cjs` with available Playwright and `CHROMIUM_BIN` pointing to a Chromium-compatible executable.

The bundled scenarios are synthetic. The happy path exercises mock license, sign-in, Host and Ribbon; the three fault scenarios keep later steps from falsely reporting success. Receipts always identify the offline origin and set `runtimeVerified` to false.

The observed mode deliberately lacks evidence in this source checkout. Never substitute synthetic data for observed evidence. For a private replay, a separately reviewed, sanitized receipt and checksum index can be provided locally under `fixtures/`. Its index must bind the E3D release and source; the checksum confirms file consistency, not authenticity. Static evidence cannot establish live Ribbon loading, real license checkout, or login. Do not collect passwords or copy vendor implementation.

## Catalogue references

The GUI starts on **Catalogue**. The demo contains two resolved references and one missing target. Import a neutral snapshot with schema `pmltwin.catalog/1` to inspect its direct references without connecting to AVEVA. Malformed imports keep the prior snapshot. The CLI uses the same parser:

```sh
node sim.mjs catalog --item /DEMO/PIPE-ELBOW-080
node sim.mjs catalog --file snapshot.json --item /PROJECT/PART --json --strict
node catalog.test.mjs
node gui/contrast.test.mjs
```

See [design review](DESIGN-REVIEW.md) for acceptance and CLI exit codes. Files are read-only and neither interface treats imports as live AVEVA evidence.
