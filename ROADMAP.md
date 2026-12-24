# Roadmap

## Phase 1 — Local gateway prototype (implemented)
- Source security review; remove AirPlay supervisor, settings API, Reflow-specific HA bridge and unused CLI.
- Fixed NAS/speaker configuration, restrictive request parsing/URL validation, container hardening, no app-level external binary fetch.
- Existing web control UI with local browser radio favorites, direct URL dispatch, stop, volume and online state.
- Mock speaker tests including direct LOCAL_PLAY_URL message, network/Host/Origin checks and invalid inputs.
- Next: run the isolated Docker check in README.md, verify the base digest, rebuild and scan the deployment image, then test DSM and actual SJ9 against README acceptance steps with authorization.

## Phase 2 — Android APK (not built)
Only after successful SJ9 direct URL playback or a reviewed relay fallback.
- Original UI: station list, add/edit/delete favorites, one-touch play, stop, volume/mute, gateway IP settings and online indicator.
- Native Android local HTTP (restricted cleartext to configured gateway), no analytics, advertising, cloud accounts, Spotify or MQTT.
- Minimal permissions: INTERNET and any target-SDK local-network permission actually required. No unnecessary contacts/location/storage permissions.
- No audio service necessary if speaker can fetch the stream; show play status as reported by gateway, and distinguish command acknowledgement from confirmed playback.
- APK debug build for user testing and later release signed with user's chosen key. Keep private signing material out of Git. Build/run unit and instrumented tests.
- Consider a local browser shortcut as interim; HTTP LAN PWA installation support may vary by browser.

## Phase 3 — Optional AirPlay (not built)
- Separate Compose project/container, stopped by default. No Reflow web process control or mutable executable path.
- AirConnect 1.12.8 archive audited at initial static level; missing submodule sources and outdated embedded OpenSSL require additional review.
- Obtain/verify exact source + submodule commits, audit/fix remaining unsafe input formatting and buffer copies, update vulnerable dependencies, build reproducibly or verify trusted release authenticity. Verify base image and scan.
- Non-root, no-new-privileges, read-only filesystem where practical, no NAS mounts, minimal writable config and pinned arguments. Restrict network exposure to trusted LAN and relevant speaker/client; fixed mDNS interface/ports as practical.
- Test both Google Cast and DLNA bridge modes on physical SJ9 and supported iPhone, standard AirPlay first. Don't claim AirPlay 2 synchronized multiroom support without evidence.
- Keep radio gateway independent, even when AirPlay is off.

## Deferred
LG firmware reverse engineering and modification.
