# Reflow SJ9

Independent MIT-licensed fork of Reflow for one LG SJ9 soundbar.

**Home Assistant:** [Install Reflow SJ9 through HACS](HOME_ASSISTANT.md) to control the gateway and use its shared favorites. The custom integration uses the existing gateway and does not require a separate Docker image.

**Start with the [pull-only Synology check](compose.pull.yml).** Paste the entire file into Container Manager following [these instructions](SYNOLOGY-CHECK.md). The root docker-compose.yml file is for live deployment only. All 192.0.2.x addresses below are documentation examples. Replace them in a private deployment copy before live use.

**Docker gateway 1.6.4** and [Home Assistant releases](https://github.com/jaku00/Reflow-SJ9/releases) use independent versions.

### Find a radio station (gateway 1.6.0)

Select **Online services** to switch input and open the radio card below Source. Select **Network (DLNA)** or another input to close the card. Use **Add by URL** for manual entry. Enter at least two characters and optionally a country code such as FI or EE. Choose Search, review the name and URL, then choose Add favorite. Saving is explicit and uses the shared INI file. Matching URLs are marked Saved. Manual entry remains available.

Search defaults to [Radio Browser](https://docs.radio-browser.info/), which receives the station name and optional country. Enable **Use GitHub country list** for a [CC0 country playlist snapshot](https://github.com/AlonDrilich/radio-playlists) based on Radio Browser. Enter a two-letter code such as EE or FI. Only the country is sent to GitHub. Leave the name blank to browse up to 20 results, or filter by name locally. GitHub results have unverified codecs. Some listings may be outdated, offline or incompatible. Neither directory requires Music Assistant or a TuneIn account.

Local clients can POST JSON like `{"name":"Radio","country":"FI"}` to `/api/radio/search`. Use an empty country string to search worldwide. The response is a list of up to 20 results. POST the same fields to /api/radio/github with a required country and optional empty name. The allowed flag describes initial URL eligibility only. DNS, redirect and media checks run at playback.

Gateway 1.5.2 reconnects after two consecutive playback poll timeouts. If the SJ9 stays buffering on the same network session without requesting audio, the gateway retries once after 15 seconds and closes the stalled relay after another 15 seconds. Check start_retries in /api/info. Recovery does not change volume.

Gateway 1.5.1 shows Dolby Atmos as an automatic status when the SJ9 reports it. Manual sound presets are disabled in the web interface while Atmos is active.

For Synology use the exact gateway tag in [compose.gateway.yml](compose.gateway.yml). Keep the same project directory and ./data mount when upgrading from 1.6.2. See [release instructions](RELEASING.md).
**Origin:** [Reflow](https://github.com/jean-pgt/reflow), MIT license; uploaded source archive commit identifier `f82f3e16a05fef064a319774f5380eecf2087e4c`.
Original license is retained. The source archive identifier was recorded, not independently authenticated.

## What this build does

- Controls one LG Music Flow speaker via the original protocol.
- Web UI supports playback, stop, volume, mute, inputs, sound controls and shared station favorites.
- Direct mode sends the station URL to the SJ9. Relay mode fetches live MP3, AAC or AAC+ on the gateway and sends a temporary local HTTP URL to the SJ9.
- No AirConnect, AirPlay subprocess, Home Assistant gateway integration, MQTT, Spotify service integration, CLI or extra PyPI dependencies. The speaker's pre-existing Spotify input remains a protocol label, not a new integration.
- Existing HA Music Assistant LG MusicFlow (Legacy) is untouched; concurrent controller compatibility needs testing.

## Prebuilt live gateway with audio relay

Use [compose.gateway.yml](compose.gateway.yml) in the existing DSM project. Replace the documentation addresses with your private LAN values before starting it. This example uses port 8085 and the project data folder for favorites. Keep the service on a trusted LAN only.

Open **Online services**. **Relay audio through gateway** starts checked and applies to pasted URLs and favorites. Uncheck for direct playback. Relay mode does not change volume. Reopen the panel for a snapshot of transferred bytes and retries. The POST play_relay action accepts the same JSON as play_url. Stop ends the session and invalidates the URL.

The relay forwards audio without transcoding. Gateway 1.6.4 handles absent or zero ICY metadata intervals and strips interleaved metadata from positive intervals. It accepts identity, gzip and deflate HTTP bodies with bounded decompression. AAC and AAC+ require speaker decoder support. Saving a favorite does not contact the station or bypass playback checks.

### Shared favorites

The header displays the running gateway version from /api/info. It does not contact GitHub to check for updates.

Choose **Add by URL**. Enter a direct stream URL and an optional name, then choose **Add favorite**. Select the station to play it, **Edit** to change it or **Delete** to remove it for everyone. Reopen the panel or choose **Refresh** to see changes from other clients.

A fresh installation starts with an empty list in a dedicated ./data directory. The offline prepare-data service changes only the directory owner to UID/GID 10001 and exits. Existing favorites.ini files take precedence. Earlier database volumes are neither mounted nor converted. Keep the old volume separately for rollback if needed.

Edit data/favorites.ini as UTF-8, then choose Refresh. Keep section IDs unique and stable. New sections can use any unused positive number below 2^53. Example:

~~~ini
[Station1]
name = Example
url = https://radio.example/live
~~~

Web changes replace the file atomically and save the preceding version to favorites.ini.bak. Comments and formatting are regenerated. Avoid simultaneous file and UI edits. Manual edits do not create backups. Invalid files block updates. To recover, stop the gateway, save a copy of the damaged file, restore favorites.ini.bak as favorites.ini and restart. Keep both files private. All permitted clients can read and modify shared URLs. Never save credentials or private links.

GET `/api/favorites` returns the list. JSON POST to `/api/favorites/add` accepts name and url. Send the full entry including id and revision to `/api/favorites/edit`, or just id and revision to `/api/favorites/delete`. Writes return the updated list. HTTP 409 indicates a stale revision, duplicate URL or the 100-station limit.

Omit MUSICFLOW_RELAY_HOSTS for automatic public MP3, AAC or AAC+ relay validation. HTTP 80 and HTTPS 443 are supported, plus 8000-8010, 8020, 8030, 8040, 8050, 8060, 8070, 8080, 8090, 8100, 8200, 8300, 8400, 8443, 8500, 8800, 8888 and 9000. Explicit legacy lists still restrict all hops to listed hosts and standard ports. An explicitly empty value disables the station relay. No transcoding or recording. The relay uses a 1 MiB rolling buffer, serves SJ9 range probes and retries transient disconnections up to three times. It expires after about 45 seconds with no audio clients. Avoid credentials and private URLs. See SECURITY.md.

## Deployment values for the local build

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

## Alternative local build in DSM Container Manager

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
3. Select **Online services** and **Add by URL**. Paste a known direct **HTTP MP3** stream URL (not a radio website or playlist). Press **Play on speaker**. A success message means the command was sent, not necessarily that audible playback started.
4. Verify audible audio, stop, start again, and close the browser. Confirm playback continues while the phone/browser is closed.
5. For relay testing use a direct MP3 stream. Check the counters in /api/info while listening. HLS and playlists are outside the relay format.
6. Test Music Assistant coexistence by starting playback from the two controllers in turn. They may contend for the same speaker or LG protocol session; do not assume coexistence until tested.
7. Save a favorite and check the same list from another browser.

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
| POST | /api/speakers/{id}/play_relay |
| POST | /api/speakers/{id}/stop |
| POST | /api/speakers/{id}/volume |
| POST | /api/speakers/{id}/mute |

Get the actual speaker ID from GET /api/speakers; URL-encode it for routing. For POST use `Content-Type: application/json`. Examples: `{"value":"http://radio.example/stream.mp3"}` (placeholder, not a verified station), `{"value":15}` for volume, `{"value":true}` for mute, and `{}` for stop/rescan. A returned 200 is a command acknowledgement and cached speaker state, not an audio-quality or playback guarantee.

## Security and test limitations

- No writable settings API or process-launching bridge installed. No authentication by request; any allowed LAN client can send commands. HTTP is plaintext. Do not expose this service outside the trusted LAN. Host networking shares the host network namespace.
- Host and Origin checks, source subnet restriction, JSON body/type validation and size/time/connection limits reduce attack surface; not a substitute for authentication or a formal security audit. Arbitrary HTTP(S) stream URLs are sent to the speaker, including local URLs, so trusted clients only. Remote artwork requests are disabled.
- Container runs with a numeric unprivileged user, read-only root filesystem, no Linux capabilities and no-new-privileges. Only the dedicated favorites volume is writable.
- The default Python base is digest-pinned. GitHub Actions scans both Docker images with Trivy before publication and blocks critical findings with available fixes. Review remaining findings and refresh the digest for security updates.
- GitHub Actions runs isolated Docker tests before publication. A temporary PC relay demonstrated audible live weather radio playback on an SJ9. The DSM MP3 relay was also confirmed audible. SJ9 AAC and AAC+ decoding remains unverified.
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

### Optional Music Assistant relay (gateway 1.5.0)

Set MUSICFLOW_MA_ORIGIN to the exact same private HTTP origin as in HACS 1.1.0, including the stream port. Recreate the gateway with the existing named favorites volume. No HACS reinstall is needed. Leave this variable unset for direct playback. For relay testing use High quality, compressed and Continuous stream with ICY off. Restart playback from the Music Assistant queue after upgrading.

The gateway fetches matching streams from Music Assistant and serves the SJ9 a short-lived URL on the existing gateway port. No transcoding is performed. In /api/info check music_assistant_relay, then relay.source (music_assistant), received, sent and error. The byte counts include speaker probes and do not prove audible playback. The relay supports sequential playback, not arbitrary seeking or HLS.
