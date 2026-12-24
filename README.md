# Reflow SJ9

Independent MIT-licensed fork of Reflow for one LG SJ9 soundbar.

**Start with the [pull-only Synology check](compose.pull.yml).** Paste the entire file into Container Manager following [these instructions](SYNOLOGY-CHECK.md). The root docker-compose.yml file is for live deployment only. All 192.0.2.x addresses below are documentation examples. Replace them in a private deployment copy before live use.

**Version:** 1.1.0-local.1 (prototype, 2026-12-23)  
**Origin:** [Reflow](https://github.com/jean-pgt/reflow), MIT license; uploaded source archive commit identifier `f82f3e16a05fef064a319774f5380eecf2087e4c`.
Original license is retained. The source archive identifier was recorded, not independently authenticated.

## What this build does

- Controls one LG Music Flow speaker via the original protocol.
- Web UI: playback, stop, volume, mute, inputs and sound controls; manually enter a direct audio URL and save browser-local favorites.
- Sends `LOCAL_PLAY_URL` to the speaker. The speaker, **not the NAS or phone**, should download the stream. This has only been verified with a simulated speaker; SJ9 hardware compatibility is unconfirmed.
- No AirConnect, AirPlay subprocess, Home Assistant gateway integration, MQTT, Spotify service integration, CLI or extra PyPI dependencies. The speaker's pre-existing Spotify input remains a protocol label, not a new integration.
- Existing HA Music Assistant LG MusicFlow (Legacy) is untouched; concurrent controller compatibility needs testing.

## Deployment values

| Setting | Default |
| --- | --- |
| NAS | Synology NAS, AMD64 |
| Bind IP | 192.0.2.10 |
| Port | 8080 |
| SJ9 | 192.0.2.29 |
| Allowed client network | 192.0.2.0/24 (example) |
| Project / container | reflow-local |
| TCP speaker protocol | 9741 |
| UDP unicast discovery | 9742 |

## DSM Container Manager installation (user action)

1. Extract the **entire** ZIP. Copy the contents to a new folder, e.g. `/volume1/docker/reflow-local`, using File Station. Ensure the folder directly contains `Dockerfile`, `docker-compose.yml` and `musicflow/`.
2. Verify port 8080 is unused, the NAS and speaker IPs match, and the trusted LAN subnet is correct. Edit `docker-compose.yml` first. Do not overwrite another project.
3. Container Manager → **Project → Create**. Project name: `reflow-local`. Choose the folder above as the project path/working directory. Upload the supplied `docker-compose.yml` or paste it into the editor; keep the other extracted files in the same folder.
4. Do not enable a Web Station portal or router port forwarding. Build/start the project. This pulls an official Python base image and copies local source; there is no AirConnect or pip download.
5. Check the container logs. Verify the service opens at **http://192.0.2.10:8080/**.
6. If using a DSM firewall, ensure only the trusted LAN can reach TCP 8080. Do not broadly disable the firewall. The app binds to the NAS LAN IP, not every interface.
7. For rollback, stop only this new Container Manager project. No file shares, HA settings, firmware or LG configuration are replaced. Removing the project is optional. Browser favorites remain in that browser's local storage.

Official Synology project instructions: https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project

## First SJ9 test (manual)

1. Turn on the SJ9, start the container, open the UI from a trusted LAN browser and confirm the speaker reports Online.
2. Start at a low volume. Check volume and mute, then restore your preferred value.
3. Select **Internet radio / favorites**. Paste a known direct **HTTP MP3** stream URL (not a radio website or playlist). Press **Play on speaker**. A success message means the command was sent, not necessarily that audible playback started.
4. Verify audible audio, stop, start again, and close the browser. Confirm playback continues while the phone/browser is closed.
5. Try HTTPS MP3 and AAC streams separately. Old TLS support on the SJ9 may prevent some streams. If they fail, collect the stream URLs (remove private access tokens) and the container log; evaluate an optional LAN-only audio relay later.
6. Test Music Assistant coexistence by starting playback from the two controllers in turn. They may contend for the same speaker or LG protocol session; do not assume coexistence until tested.
7. Save a favorite and test one-touch playing the station. Favorites are per browser, not synchronized.

## API for future Android app

Base URL: `http://192.0.2.10:8080`. Use the literal LAN IP. No login, HTTPS or CORS; clients on the permitted LAN can control the speaker. Native apps should send JSON POSTs, no custom Origin needed. Browser apps must be same-origin.

| Method | Path |
| --- | --- |
| GET | /api/info |
| GET | /api/speakers |
| GET | /api/meta |
| GET | /api/events (SSE) |
| POST | /api/scan |
| POST | /api/speakers/{id}/play_url |
| POST | /api/speakers/{id}/stop |
| POST | /api/speakers/{id}/volume |
| POST | /api/speakers/{id}/mute |

Get the actual speaker ID from GET /api/speakers; URL-encode it for routing. For POST use `Content-Type: application/json`. Examples: `{"value":"http://radio.example/stream.mp3"}` (placeholder, not a verified station), `{"value":15}` for volume, `{"value":true}` for mute, and `{}` for stop/rescan. A returned 200 is a command acknowledgement and cached speaker state, not an audio-quality or playback guarantee.

## Security and test limitations

- No writable settings API or process-launching bridge installed. No authentication by request; any allowed LAN client can send commands. HTTP is plaintext. Do not expose this service outside the trusted LAN. Host networking shares the host network namespace.
- Host and Origin checks, source subnet restriction, JSON body/type validation and size/time/connection limits reduce attack surface; not a substitute for authentication or a formal security audit. Arbitrary HTTP(S) stream URLs are sent to the speaker, including local URLs, so trusted clients only. Remote artwork requests are disabled.
- Container runs with a numeric unprivileged user, read-only root filesystem, no Linux capabilities, no-new-privileges, no data/share/socket mounts.
- Official Python image tag is mutable; a base image digest and vulnerability scan are still required before a production rollout. Use `PYTHON_IMAGE` build argument with a verified digest for reproducibility. Docker reference: https://docs.docker.com/build/building/best-practices/#pin-base-image-versions
- GitHub Actions runs the Docker check on Linux AMD64 before image publication. NAS hardware remains untested. No LG or NAS device accessed; all networking tests use loopback mock speaker and synthetic stream URL.
- Real LG SJ9 direct URL playback, input switching, wake behavior, and Music Assistant coexistence remain unverified. User interface JS was syntax-checked, not visually/browser tested. This is a prototype for controlled local testing, not a certified production image.
- Future AirPlay container is not included or enabled; refer to ROADMAP.md and SECURITY.md.

## Development

Python 3.12; no extra requirements:
```bash
python -S -m unittest discover -v
node --check musicflow/server/web/app.js
```
The upstream simulated speaker suite runs only locally. No Docker required for these tests.

Standalone gateway and fake speaker defaults use loopback. Compose explicitly supplies the NAS and SJ9 addresses.

### Isolated Docker check

Run `./Validate-Gateway.ps1` in PowerShell with a local default Docker Engine running Linux containers and Compose v2. Building may pull the Python base image. The script validates Compose syntax without starting the NAS configuration, builds `reflow-local:smoke` for Linux AMD64 and checks the image user. It runs the image's normal command and health check with a shorter interval, no external network, no published ports and a read-only test directory mounted only for validation. It checks the UI, Host and Origin rejection, online state and mock receipt of play and stop commands. It removes the test container and leaves the image for scanning.

This check still needs a Docker run. It does not validate DSM host networking, scan the image, pin the base digest or demonstrate audible playback.


