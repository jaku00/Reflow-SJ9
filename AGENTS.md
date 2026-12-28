# Codex project instructions

This is a user-authorized custom fork of MIT-licensed Reflow 1.1.0 for an LG SJ9 soundbar. Start by reading README.md, SECURITY.md and ROADMAP.md. Do not assume the stock project has the same functionality; UPSTREAM-README.md is archival.

- The Compose addresses are documentation placeholders. Never commit personal LAN settings.
- Do not flash/modify firmware, access the NAS or speaker, or install anything there without explicit user authorization. Tests must use loopback/mock hardware by default.
- Android radio APK is desired; after real direct URL playback passes, build a small native app with saved favorites, one-touch play, stop, volume, online state and local-only networking.
- User uses HA Music Assistant LG MusicFlow (Legacy); do not change it. No MQTT, new Spotify service, auth or HTTPS required for local prototype; never expose to WAN.
- AirConnect may be desirable for future iPhone, but must be a separate, opt-in container. Do not include stock AirConnect binaries or restore its mutable settings API to the radio container.
- Preserve MIT license and upstream attribution. Maintain security boundary: fixed single speaker, no subprocesses, no runtime dependency downloads, JSON commands, Host/Origin ACLs, strict validation.
- Run `python -S -m unittest discover -v` and JS syntax checks for every relevant change. Add regression tests for newly fixed bugs. Explicitly distinguish simulated tests from device tests. The Image security workflow builds, tests and scans the Docker images on pull requests.
- Do not commit access tokens, private stream URLs or other secrets. Use placeholders in tests.

## Agent skills

Any coding agent can follow [the contribution workflow](CONTRIBUTING.md) without installing additional skills. Check issue dependencies and coordinate work on separate branches.

### Issue tracker

Track issues and specifications in GitHub Issues for `jaku00/Reflow-SJ9`. See [issue tracker](docs/agents/issue-tracker.md).

When work reveals an actionable bug or needed improvement, automatically file a sanitized GitHub issue without waiting for a separate request. Search open and closed issues first. Reuse an existing ticket for the same work, keep independent fixes separate, and report the issue links to the user. Filing an issue does not authorize implementation, hardware tests or a release.

### Triage labels

Use the five default Matt Pocock triage labels. See [triage labels](docs/agents/triage-labels.md).

### Domain docs

Use one shared glossary and one set of architecture decision records for Reflow SJ9. See [domain docs](docs/agents/domain.md).

