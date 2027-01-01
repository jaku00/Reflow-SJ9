# Roadmap

## Phase 1 — Local gateway (shipped through v1.8.4)

- One Docker gateway controls a fixed SJ9 on the trusted LAN. Keep port 8085 local. See [setup](README.md) and [security boundaries](SECURITY.md).
- Radio Browser and GitHub playlists provide discovery. Shared favorites live in the mounted data folder as `favorites.ini`. The gateway validates public relay destinations and handles MP3, AAC and AAC+.
- Physical SJ9 checks confirmed relayed radio and Music Assistant playback. Direct station URLs can fail. The Android app should use the gateway and distinguish command acceptance from reported playback.
- Spotify playback continues independently of the phone. The web player shows metadata and optionally controls an existing Cast session. Two dashboards recovered controls automatically in [v1.7.1 testing](https://github.com/jaku00/Reflow-SJ9/issues/38#issuecomment-8257938416). This does not establish radio recovery after network loss.
- Keep image builds, security scans and mock tests in CI. Track remaining work in [GitHub Issues](https://github.com/jaku00/Reflow-SJ9/issues).

## Phase 2 — Native Android remote (design review)

1. [#6](https://github.com/jaku00/Reflow-SJ9/issues/6) — Review the mock-up before coding. Validate and save the local gateway address and port (default 8085). Show gateway and speaker availability separately and recover after reconnecting. Test against a mock gateway first.
2. [#7](https://github.com/jaku00/Reflow-SJ9/issues/7) and [#8](https://github.com/jaku00/Reflow-SJ9/issues/8) — Shared favorites, one-touch play, stop, volume, mute and live status. Playback stays off the phone.
3. [#9](https://github.com/jaku00/Reflow-SJ9/issues/9) and [#10](https://github.com/jaku00/Reflow-SJ9/issues/10) — Search through the gateway and manage the same favorites as the web UI.
4. [#15](https://github.com/jaku00/Reflow-SJ9/issues/15) — Show supported controls for existing Spotify sessions without storing account credentials.
5. [#11](https://github.com/jaku00/Reflow-SJ9/issues/11) and [#12](https://github.com/jaku00/Reflow-SJ9/issues/12) — Test permissions, outages and recovery on emulator and hardware. Verify debug builds before an approved signed release. Keep signing keys outside Git.

Restrict cleartext traffic to the configured LAN endpoint. Request only necessary network permissions. No analytics, ads, cloud accounts or MQTT. TuneIn remains on hold pending partner guidance.

## Phase 3 — Optional AirPlay (container built, hardware tests open)
- The [separate container](airconnect/README.md) builds from audited and patched source, see the [audit](docs/airconnect-audit.md). Verified in CI with mock devices only. The hardware tests below are tracked in [issue 17](https://github.com/jaku00/Reflow-SJ9/issues/17).
- Separate Compose project/container, stopped by default. No Reflow web process control or mutable executable path.
- Non-root, no-new-privileges, read-only filesystem where practical, no NAS mounts, minimal writable config and pinned arguments. Restrict network exposure to trusted LAN and relevant speaker/client; fixed mDNS interface/ports as practical.
- Test both Google Cast and DLNA bridge modes on physical SJ9 and supported iPhone, standard AirPlay first. Don't claim AirPlay 2 synchronized multiroom support without evidence.
- Keep radio gateway independent, even when AirPlay is off.

## Deferred
LG firmware reverse engineering and modification.
