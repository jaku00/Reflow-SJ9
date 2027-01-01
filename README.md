# Reflow SJ9

Independent MIT-licensed fork of Reflow for one LG SJ9 soundbar.

[Contributing with an AI tool or by hand](CONTRIBUTING.md) · [Radio compatibility checks](https://github.com/jaku00/Reflow-SJ9/actions/workflows/radio-compatibility.yml)

**Home Assistant:** [Install Reflow SJ9 through HACS](HOME_ASSISTANT.md) to control the gateway and use its shared favorites. The custom integration uses the existing gateway and does not require a separate Docker image.

**[Install the single-container gateway](#single-container-setup)** with [docker-compose.yml](docker-compose.yml). It pulls the published image and stores favorites in the project folder. Replace the documentation addresses in your private copy. The separate [optional hardware-free check](SYNOLOGY-CHECK.md) uses test containers and is unnecessary for normal operation.

**Docker gateway 1.8.4** and [Home Assistant releases](https://github.com/jaku00/Reflow-SJ9/releases) use independent versions.

### Find a radio station (gateway 1.6.0)

Select **Online services** to switch input and open the radio card below Source. Select **Network (DLNA)** or another input to close the card. Use **Add by URL** for manual entry. Enter at least two characters and optionally a country code such as FI or EE. Choose Search, review the name and URL, then choose Add favorite. Saving is explicit and uses the shared INI file. Matching URLs are marked Saved. Manual entry remains available.

Search defaults to [Radio Browser](https://docs.radio-browser.info/), which receives the station name and optional country. Enable **Use GitHub country list** for a [CC0 country playlist snapshot](https://github.com/AlonDrilich/radio-playlists) based on Radio Browser. Enter a two-letter code such as EE or FI. Only the country is sent to GitHub. Leave the name blank to browse up to 20 results, or filter by name locally. GitHub results have unverified codecs. Some listings may be outdated, offline or incompatible. Neither directory requires Music Assistant or a TuneIn account.

Local clients can POST JSON like `{"name":"Radio","country":"FI"}` to `/api/radio/search`. Use an empty country string to search worldwide. The response is a list of up to 20 results. POST the same fields to /api/radio/github with a required country and optional empty name. The allowed flag describes initial URL eligibility only. DNS, redirect and media checks run at playback.

Gateway 1.5.2 reconnects after two consecutive playback poll timeouts. If the SJ9 stays buffering on the same network session without requesting audio, the gateway retries once after 15 seconds and closes the stalled relay after another 15 seconds. Check start_retries in /api/info. Recovery does not change volume.

Gateway 1.5.1 shows Dolby Atmos as an automatic status when the SJ9 reports it. Manual sound presets are disabled in the web interface while Atmos is active.

See [release instructions](RELEASING.md) for versioning.
**Origin:** [Reflow](https://github.com/jean-pgt/reflow), MIT license; uploaded source archive commit identifier `f82f3e16a05fef064a319774f5380eecf2087e4c`.
Original license is retained. The source archive identifier was recorded, not independently authenticated.

## What this build does

- Controls one LG Music Flow speaker via the original protocol.
- Web UI supports playback, stop, volume, mute, inputs, sound controls and shared station favorites.
- Direct mode sends the station URL to the SJ9. Relay mode fetches live MP3, AAC or AAC+ on the gateway and sends a temporary local HTTP URL to the SJ9.
- When the SJ9 reports Spotify via Google Cast, the web player shows the track, artist, album and duration when available. Start playback from Spotify's device picker. Reflow keeps speaker volume and mute available. [Optional Cast controls](#spotify-cast-controls) add pause, resume and track changes. **Open Spotify** opens the Spotify website only when clicked. Reflow uses gateway artwork when enabled and needs no Spotify credentials. A certificate mismatch disables Cast commands. Expand the recovery instructions and verify the device before updating your pin.
- The gateway image contains no AirConnect, AirPlay subprocess, Home Assistant gateway integration, MQTT, Spotify client or CLI. The development image uses checksum-pinned Python wheels for Cast device authentication.
- Existing HA Music Assistant LG MusicFlow (Legacy) is untouched; concurrent controller compatibility needs testing.

## Prebuilt live gateway with audio relay

Use the [single-container setup](#single-container-setup) below. Keep the service on a trusted LAN only.

After a short speaker disconnect, Reflow can retry the same live radio
relay once within 40 seconds. It waits for the old audio connection to
close first. Stop cancels recovery. If the relay expires,
select the station again. See [SJ9 device checks](docs/sj9-playback.md).

Open **Online services**. **Relay audio through gateway** starts checked and applies to pasted URLs and favorites. Uncheck for direct playback. Relay mode does not change volume. While the panel is open it shows transferred bytes and retries. The POST play_relay action accepts the same JSON as play_url. Stop ends the session and invalidates the URL.

The relay forwards audio without transcoding. Gateway 1.8.4 handles absent or zero ICY metadata intervals and strips interleaved metadata from positive intervals. It accepts identity, gzip and deflate HTTP bodies with bounded decompression. AAC and AAC+ require speaker decoder support. Saving a favorite does not contact the station or bypass playback checks.

### Playback status and errors

The Playback card separates an accepted command from audio reaching the speaker:

| Status | Evidence |
| --- | --- |
| Connecting | The gateway is opening the station, or retrying after a disconnection |
| Buffering | The gateway has station audio, but the speaker is not reading it now |
| Audio transfer | The gateway recently sent audio bytes to the speaker |
| Stopped | No relay session, or it ended without an error |
| Failed | The gateway or the speaker reported an error, shown below the status |

Audio transfer never proves audible sound. In direct mode the gateway sees only what the speaker reports, so it cannot show audio transfer. Errors cover blocked destinations, DNS, TLS, HTTP responses, unsupported formats and a speaker that never requests audio. They leave out the station URL, its query string and the temporary session URL. A successful retry clears the error.

In /api/info, `relay.state` is `connecting`, `buffering`, `transferring`, `stopped` or `failed`. `relay.error` is text for people and can change. `relay.error_code` is `destination`, `dns`, `tls`, `connection`, `timeout`, `http`, `format`, `response` or `speaker`. A rejected play_relay command returns HTTP 502 with `error` and the same `code`, or `stopped` if another command replaced it.

### Station, track and stream quality

The Playback card shows the station, the current track and the stream format. Select the stream badge for the sample rate, the source and where each value comes from.

| Path | Station name | Track | Codec, bitrate, channels, sample rate |
| --- | --- | --- | --- |
| Station through the gateway relay | Name sent with the command, shared favorite, station header, then public host name | ICY StreamTitle, when the station sends it | Station headers, completed from MP3 and AAC frame headers |
| Direct playback | Name sent with the command or shared favorite | Only what the speaker reports | Unknown to the gateway |
| Music Assistant relay | None | Only what the speaker reports | Relay format only. The original source quality is unknown |

**Reported** values come from the station or Music Assistant and are not verified. **Read from the audio** means the frame headers contain the value. **Estimated** bitrates start with `~` and average the first 64 KiB. Missing values stay unknown. Reflow never derives an HD or lossless claim from them. AAC frame headers can understate AAC+, so an uncertain sample rate or mono channel is left out.

StreamTitle has no fixed format. Text with exactly one ` - ` is shown as artist and title, which is a convention stations can break. Any other text stays one line. Without a title the card shows **Live broadcast**. Titles can change a few seconds before the sound does, because the gateway and speaker buffer audio. The relay asks public stations for ICY metadata and removes it, so the speaker receives the same audio bytes. If a station answers with unusable metadata framing, the gateway asks once more without metadata.

In /api/info, `now_playing` is null without a current session. Otherwise it holds `path` (`relay`, `direct` or `music_assistant`), `station`, `station_origin` (`label`, `favorite`, `station` or `host`), `title`, `artist` and `quality`. Each quality entry is null or has a `value` and an `origin` (`reported`, `detected` or `estimated`). Bitrate is in kbit/s and sample rate in Hz. Render all text as plain text. The commands play_relay and play_url accept an optional `name` of 1-80 characters next to `value`.

### Shared favorites

The header displays the running gateway version from /api/info. It does not contact GitHub to check for updates.

Choose **Add by URL**. Enter a direct stream URL and an optional name, then choose **Add favorite**. Select the station to play it, **Edit** to change it or **Delete** to remove it for everyone. Reopen the panel or choose **Refresh** to see changes from other clients.

The gateway creates `data/favorites.ini` and `data/favorites.ini.bak` on first start. An existing INI file takes precedence. Older SQLite volumes are not mounted or converted.

Edit data/favorites.ini as UTF-8, then choose Refresh. Keep section IDs unique and stable. New sections can use any unused positive number below 2^53. Example:

~~~ini
[Station1]
name = Example
url = https://radio.example/live
~~~

Web changes replace the file atomically and save the preceding version to favorites.ini.bak. Comments and formatting are regenerated. Avoid simultaneous file and UI edits. Manual edits do not create backups. Invalid files block updates. To recover, stop the gateway, save a copy of the damaged file, restore favorites.ini.bak as favorites.ini and restart. Keep both files private. All permitted clients can read and modify shared URLs. Never save credentials or private links.

GET `/api/favorites` returns the list. JSON POST to `/api/favorites/add` accepts name and url. Send the full entry including id and revision to `/api/favorites/edit`, or just id and revision to `/api/favorites/delete`. Writes return the updated list. HTTP 409 indicates a stale revision, duplicate URL or the 100-station limit.

Omit MUSICFLOW_RELAY_HOSTS for automatic public MP3, AAC or AAC+ relay validation. HTTP 80 and HTTPS 443 are supported, plus 8000-8010, 8020, 8030, 8040, 8050, 8060, 8070, 8080, 8090, 8100, 8200, 8300, 8400, 8443, 8500, 8800, 8888 and 9000. Explicit legacy lists still restrict all hops to listed hosts and standard ports. An explicitly empty value disables the station relay. No transcoding or recording. The relay uses a 1 MiB rolling buffer, serves SJ9 range probes and retries transient disconnections up to three times, including HTTP 429 and 5xx answers while reconnecting. It expires after about 45 seconds with no audio clients. Avoid credentials and private URLs. See SECURITY.md.

## Single-container setup

Use [docker-compose.yml](docker-compose.yml) or the identical [compose.gateway.yml](compose.gateway.yml). Both run one non-root gateway on port 8085. The gateway runs as user 10001 and group 10001. The [bind mount](https://docs.docker.com/engine/storage/bind-mounts/) maps the host folder `./data` to `/data` inside the container.

### Upgrading an existing Synology project

If you can already save favorites, **skip the permission setup**. Back up your INI files and keep the same project folder, `./data:/data` mapping and private network settings. Replace the project's YAML with the single-service configuration and rebuild. If DSM still lists a stopped `prepare-data` container, remove just that stopped helper. Keep the gateway and the data folder.

### First installation

1. In File Station, create a dedicated project folder such as `/volume1/docker/reflow-sj9`. On other Linux hosts choose a dedicated project directory. Put the Compose file there or use the same directory as the DSM project path.
2. Before starting Docker, create the **data** subfolder and assign its owner. Run the following in a NAS administrator shell, replacing the example project path first. On DSM you can also use **Control Panel → Task Scheduler → Create → Scheduled Task → User-defined script**. Run it once as root with the two `sudo` prefixes removed, then remove the task. No scheduled permission changes are needed.

```sh
cd /volume1/docker/reflow-sj9 || exit 1
mkdir data || exit 1
sudo chown 10001:10001 data && sudo chmod 700 data
```

The commands stop if `data` already exists. If you already created an empty, dedicated folder, verify its location and run just the ownership and mode commands from its parent. Do not use a symlink, change the whole shared folder, grant everyone write access, or run the gateway as root. The gateway needs directory write access to create and replace files atomically. Mode 700 limits normal access to the owner, so use an administrator account for manual edits.

3. In [Synology Container Manager](https://kb.synology.com/en-global/DSM/help/ContainerManager/docker_project), choose **Project → Create**, select the project folder and paste the [raw Compose file](https://raw.githubusercontent.com/jaku00/Reflow-SJ9/main/docker-compose.yml). Replace `MUSICFLOW_HOST` with the NAS LAN IP, `MUSICFLOW_SPEAKER` with the SJ9 IP and `MUSICFLOW_CLIENT_NETWORK` with the trusted LAN subnet in CIDR notation. Leave port 8085 free. Set the optional Music Assistant origin only if needed.
4. Start the project with Web Station and router port forwarding disabled. On Linux, run `docker compose up -d` from the project directory. Open `http://NAS-IP:8085/` using the NAS IP. Select **Online services**, save a favorite and press **Refresh** to verify persistence.

### If favorites cannot be saved

Check the container logs and `http://NAS-IP:8085/api/favorites` from the trusted LAN. An empty list (`[]`) is valid. For a storage error, stop the project, verify the project path and run `ls -ldn data` and `ls -ln data` there. Check ownership, inherited DSM permissions and the INI format. If the files were restored under a different owner, back them up first. Correct only the dedicated folder and existing regular files as needed, then restart.

```sh
cd /volume1/docker/reflow-sj9 || exit 1
test -d data && test ! -L data || exit 1
sudo chown 10001:10001 data && sudo chmod 700 data || exit 1
for file in data/favorites.ini data/favorites.ini.bak; do
  if sudo test -f "$file" && sudo test ! -L "$file"; then
    sudo chown 10001:10001 "$file" && sudo chmod 600 "$file"
  fi
done
```

### Optional local build

From a source checkout, build with `docker build -t reflow-local:dev .` and change only the image in your private Compose file to `reflow-local:dev`. Use the same data permissions and LAN settings.

## First SJ9 test (manual)

1. Turn on the SJ9, start the container, open the UI from a trusted LAN browser and confirm the speaker reports Online.
2. Start at a low volume. Check volume and mute, then restore your preferred value.
3. Select **Online services** and **Add by URL**. Paste a known direct **HTTP MP3** stream URL (not a radio website or playlist). Press **Play on speaker**. A success message means the command was sent, not necessarily that audible playback started.
4. Verify audible audio, stop, start again, and close the browser. Confirm playback continues while the phone/browser is closed.
5. For relay testing use a direct MP3 stream. Check the counters in /api/info while listening. HLS and playlists are outside the relay format.
6. Test Music Assistant coexistence by starting playback from the two controllers in turn. They may contend for the same speaker or LG protocol session; do not assume coexistence until tested.
7. Save a favorite and check the same list from another browser.

## Spotify Cast controls

### Experimental device pin (development builds after 1.8.4)

This mode is for receivers that sign a fresh challenge with a separate device certificate. It can tolerate changes to the short-lived TLS certificate while keeping the receiver identity pinned. A live SJ9 passed enrollment and a separate device-only handshake. Renewal has only been simulated so far.

1. Start with a working, independently verified TLS pin as described below. Keep your existing private Compose file for rollback.
2. On a trusted LAN machine with Python 3.12 and cryptography 50 or newer, set the private environment variables `MUSICFLOW_SPEAKER` and `MUSICFLOW_CAST_SHA256` to those verified values. From this checkout run `python -m tools.enroll_cast`. It only contacts that device on TCP 8009.
3. In a compatible build replace the entire `MUSICFLOW_CAST_SHA256` line with the printed `MUSICFLOW_CAST_DEVICE_SHA256` line. Never set both. Keep this value private. Recreate the gateway and check Cast status using an existing session.
4. If authentication fails, check the device, network and system time. Never enroll a new identity on an unverified connection. A changed device certificate requires independent verification and enrollment.

### Original TLS certificate pin

Start a playlist on the SJ9 using Spotify's device picker. The Music Flow commands used for radio did not control Spotify on the tested SJ9. To enable direct controls for an existing Spotify Cast session, allow the gateway to reach **only the configured speaker** on TCP 8009. No additional listening port or container is needed.

On a trusted network, verify the soundbar's address and obtain its certificate fingerprint from a trusted machine. Replace the documentation address below with the speaker IP. This first observation trusts the local network.

```sh
openssl s_client -connect 192.0.2.29:8009 </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256
```

Copy the 64 hexadecimal digits after the equals sign, removing colons. In your private Compose file, add `MUSICFLOW_CAST_SHA256: "<64 hex digits>"` under the gateway's existing `environment` and recreate the container using a build with this feature. Leave it unset for metadata and speaker controls only. Never copy someone else's fingerprint. If it changes, check the device and address again before replacing it.

The web player asks the receiver which controls are available. Pause, resume, previous and next apply to the existing session only. Previous may restart the current track depending on Spotify's queue. If an action is unconfirmed, check Spotify before pressing it again. When dashboards request status at the same time, Reflow automatically retries busy status reads. Playback commands are never retried. **Check Cast again** reads status without repeating the action.

## API for future Android app

Base URL: `http://192.0.2.10:8085`. Use the literal LAN IP. No login, HTTPS or CORS; clients on the permitted LAN can control the speaker. Native apps should send JSON POSTs, no custom Origin needed. Browser apps must be same-origin.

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
- Host and Origin checks, source subnet restriction, JSON body/type validation and size/time/connection limits reduce attack surface; not a substitute for authentication or a formal security audit. Arbitrary HTTP(S) stream URLs are sent to the speaker, including local URLs, so trusted clients only. Remote artwork requests are disabled by default. See the web and Android artwork option below.
- Container runs with a numeric unprivileged user, read-only root filesystem, no Linux capabilities and no-new-privileges. Only the dedicated favorites volume is writable.
- The default Python base is digest-pinned. GitHub Actions scans both Docker images with Trivy before publication and blocks critical findings with available fixes. Review remaining findings and refresh the digest for security updates.
- GitHub Actions runs isolated Docker tests before publication. A temporary PC relay demonstrated audible live weather radio playback on an SJ9. The DSM MP3 relay was also confirmed audible. SJ9 AAC and AAC+ decoding remains unverified.
- Real LG SJ9 direct URL playback, input switching, wake behavior, and Music Assistant coexistence remain unverified. User interface JS was syntax-checked, not visually/browser tested. This is a prototype for controlled local testing, not a certified production image.
- An [optional AirPlay bridge](airconnect/README.md) can be built and started as a separate container. It is off by default, is not published as an image and has not been tested on real devices. The gateway neither needs nor controls it.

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

Set MUSICFLOW_MA_ORIGIN to the exact same private HTTP origin as in HACS 1.1.0, including the stream port. Recreate the gateway with the existing `./data:/data` bind mount. No HACS reinstall is needed. Leave this variable unset for direct playback. For relay testing use High quality, compressed and Continuous stream with ICY off. Restart playback from the Music Assistant queue after upgrading.

The gateway fetches matching streams from Music Assistant and serves the SJ9 a short-lived URL on the existing gateway port. No transcoding is performed. In /api/info check music_assistant_relay, then relay.source (music_assistant), received, sent and error. The byte counts include speaker probes and do not prove audible playback. The relay supports sequential playback, not arbitrary seeking or HLS.

### Web and Android artwork option

Gateway 1.8.4 displays covers, portraits and station logos in the web player using the same artwork service as Android 0.8.0. Expand Source & metadata for track information. Radio stream details include reported and measured quality when available. Set `MUSICFLOW_ARTWORK: "true"` in the gateway environment to opt in. For a matching Spotify Cast album or track, the gateway first requests the current SJ9 cover from i.scdn.co. Direct Spotify covers can be up to 1 MiB. All other images retain the 256 KiB limit. The phone needs no Spotify login or external image connection. For other lookups or when direct artwork fails, the gateway sends artist and album or track names to Apple iTunes Search, artist names to English Wikipedia, and station labels to Radio Browser. Image hosts including third-party station sites see the gateway's public IP. Use public labels only. Set the option to "false" for local images only.

For radio tracks, a cover request can confirm reversed artist and title fields. The next status refresh uses that correction for the matching relay track while cached. Collaboration spellings such as “and” and “&” are compared, and a missing group portrait can fall back to the first performer. Station searches ignore common quality suffixes and prefer matching stream hosts or country codes locally. Favorite URLs are never sent to the directory.

Exact catalog matches, available thumbnails and supported station icons determine coverage. Shared names can be ambiguous. Tap a picture to override it locally. No changes to favorites.ini are required.
