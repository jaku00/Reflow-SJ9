<p align="center">
  <img src="docs/images/banner.png" alt="Reflow — local control for abandoned LG Music Flow speakers" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-white?style=flat-square"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-white?style=flat-square&logo=python&logoColor=white">
  <img alt="No dependencies" src="https://img.shields.io/badge/dependencies-none-white?style=flat-square">
  <img alt="Docker" src="https://img.shields.io/badge/docker-ready-white?style=flat-square&logo=docker&logoColor=white">
  <img alt="Proxmox LXC" src="https://img.shields.io/badge/proxmox-LXC-white?style=flat-square&logo=proxmox&logoColor=white">
  <img alt="Home Assistant" src="https://img.shields.io/badge/home%20assistant-integration-white?style=flat-square&logo=homeassistant&logoColor=white">
</p>

**Reflow** gives a second life to **LG Music Flow** speakers (H3, H4, H5, H7, soundbars…). LG's *Music Flow Player* app is gone from the stores, and with it the only way to change inputs, the equalizer or the volume curve of these speakers. Reflow speaks their local protocol directly — reverse-engineered from the last version of the app and validated on real hardware — so they keep working **without the app, without an LG account and without the cloud**.

It comes as a small Python library and command-line tool, plus a self-hosted server with a web interface, an **AirPlay** bridge and a **Home Assistant** integration.

> The web interface is currently in **French**. An English translation is welcome — see [Contributing](#contributing).

<p align="center">
  <img src="docs/images/player.png" alt="The Reflow web interface: now playing, volume, inputs" width="100%">
</p>

## Features

- **Every speaker in one place.** Speakers are found automatically (broadcast, or unicast across VLANs) and kept connected; changes made elsewhere (buttons, Bluetooth phone) show up live.
- **Full control** — volume (with the app's own volume curve), mute, play / pause / next, **inputs** (Wi-Fi, Bluetooth, AUX, optical, HDMI…), **equalizer** presets, bass, treble and balance, status LED, sleep timer, rename.
- **AirPlay** — your speakers appear in the AirPlay menu of iPhone, iPad and Mac, through the bundled [AirConnect](https://github.com/philippe44/AirConnect) bridge (Google Cast or UPnP). One switch in the web UI.
- **Home Assistant** — one `media_player` entity per speaker: sources, sound modes, media browser, text-to-speech announcements. State is pushed in real time, no polling. Also one switch in the web UI.
- **Works like an app on your phone** — dark glass interface, add it to the home screen, responsive down to 390 px.
- **Tiny and dependency-free** — pure Python 3.10+, standard library only (AES included; `cryptography` is used if present). Runs on a Raspberry Pi, in a 512 MB LXC container or in Docker.
- **Wi-Fi setup of a reset speaker** — put it back on your network without the app.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/images/sound.png" alt="Inputs and equalizer"><br><sub><b>Sound</b> — inputs, equalizer presets, bass, treble and balance.</sub></td>
    <td width="50%"><img src="docs/images/integrations.png" alt="AirPlay and Home Assistant switches"><br><sub><b>Integrations</b> — AirPlay bridge and Home Assistant, each one switch away.</sub></td>
  </tr>
</table>

<p align="center"><img src="docs/images/mobile.png" alt="Reflow on a phone" width="300"></p>

All screenshots use made-up speakers and songs (`python scripts/demo.py`).

## How it works

```
 Phone / browser ──HTTP + SSE──▶ Reflow server ──TCP 9741, AES──▶ LG Music Flow speakers
 Home Assistant  ──HTTP + SSE──▶  (Python)     ◀──UDP 9742──────  (discovery)
 iPhone / Mac    ──AirPlay─────▶  AirConnect   ──Google Cast────▶  (audio)
```

- The speakers listen on **TCP 9741** for JSON commands wrapped in a small binary frame, encrypted with AES-256-CBC (the key is the same for every speaker; it ships with the app). They answer discovery probes on **UDP 9742**.
- Reflow keeps one connection per speaker, follows its notifications and exposes the state over a JSON API and Server-Sent Events.
- Audio never goes through Reflow: the speaker plays its own inputs, a URL it fetches itself, or the AirPlay stream converted by AirConnect.

The full protocol is documented in **[docs/PROTOCOL.md](docs/PROTOCOL.md)**.

## Installation

Two ways: **Docker** or a **Proxmox LXC / Debian** machine. In both cases the server must be on a **Linux** host in the **same network (VLAN) as the speakers** if you want AirPlay: AirPlay and Google Cast are discovered over mDNS, which does not cross routers.

### Docker

```bash
git clone https://github.com/jean-pgt/reflow.git && cd reflow
# speakers on another subnet? uncomment MUSICFLOW_SUBNETS in compose.yaml
docker compose up -d --build
```

Then open `http://<server-ip>:8080/`. `network_mode: host` is required (mDNS and AirConnect's dynamic ports do not work through Docker's NAT), so Docker Desktop on Windows or macOS is fine for the web UI but not for AirPlay.

### Proxmox LXC or Debian

Create a Debian 12 or 13 container (1 core, 512 MB RAM and 4 GB disk are plenty), on the speakers' network, then inside it:

```bash
apt-get update && apt-get install -y git
git clone https://github.com/jean-pgt/reflow.git /root/reflow && cd /root/reflow
bash install/lxc.sh
```

The script installs AirConnect, copies Reflow to `/opt/reflow`, creates an unprivileged `reflow` user and a hardened `reflow` systemd service that starts on boot, then prints the URL. Settings live in `/etc/reflow.env`, state in `/var/lib/reflow`.

Update: `git pull && bash install/lxc.sh` — settings are kept.

> Give the server a **fixed IP address** (or a DHCP reservation): Home Assistant and your bookmarks point to it.

### Just try it on a computer

```bash
python -m musicflow discover                 # find your speakers
python -m musicflow.server --data ./data     # web UI on http://localhost:8080/
```

On Windows, allow Python through the firewall (private network): discovery replies come back over UDP.

## Command line

```bash
python -m musicflow discover                           # broadcast on the local network
python -m musicflow discover --subnet 192.168.20.0/24  # speakers on another VLAN
python -m musicflow info    192.168.20.40
python -m musicflow volume  192.168.20.40 25
python -m musicflow input   192.168.20.40 bluetooth
python -m musicflow monitor 192.168.20.40              # print notifications live
```

Other commands: `status`, `mute on|off`, `play`, `pause`, `stop`, `next`, `previous`, `eq bass 3`, `led off`, `sleep 30`, `playurl <url>`, and `raw <ip> <MSG> '<json>'` to send any message of the spec. Add `-v` to see raw frames. Installed with `pip install .`, the same tool is available as `reflow`.

A speaker that was reset creates a `MusicFlow_Setup` Wi-Fi network: join it, then run `python -m musicflow setup-wifi "MyWifi" "MyPassword"`.

## Configuration

All settings are environment variables; [.env.example](.env.example) lists every one with its default.

| Variable | Purpose |
|---|---|
| `MUSICFLOW_SUBNETS` | Subnets probed by unicast, for speakers on another VLAN (e.g. `192.168.20.0/24`) |
| `MUSICFLOW_SPEAKERS` | Speaker IPs to follow directly |
| `MUSICFLOW_AIRPLAY`, `MUSICFLOW_HA` | **Initial** state of the AirPlay and Home Assistant switches (`1` / `0`); afterwards the web UI decides |
| `MUSICFLOW_AIRPLAY_MODE` | `cast` (Google Cast, recommended) or `upnp` (DLNA) |
| `MUSICFLOW_AIRPLAY_NAME` | AirPlay name format; `%s` names the target exactly like the speaker |
| `MUSICFLOW_AIRPLAY_LATENCY` | AirConnect latency, e.g. `1500:3000` if the sound stutters over Wi-Fi |
| `MUSICFLOW_AIRPLAY_BIND`, `MUSICFLOW_ADVERTISE_IP` | Interface / IP to use when the server has several |
| `MUSICFLOW_PORT`, `MUSICFLOW_NAME`, `MUSICFLOW_RESCAN` | HTTP port, name shown in Home Assistant, rescan interval |

### Networks with VLANs

The web UI and Home Assistant work across VLANs (plain HTTP; Reflow reaches the speakers over TCP through `MUSICFLOW_SUBNETS`). **AirPlay does not**: put the server in the speakers' VLAN, and if your phones live in another VLAN, enable an mDNS repeater between the two on your router (OPNsense: `os-mdns-repeater`; pfSense: Avahi with reflection).

### AirPlay

In `cast` mode, AirConnect turns every Google Cast device of the network into an AirPlay target — the Music Flow speakers have Cast built in. Other Cast devices (Chromecast, Google Home) appear too: hide one with `<enabled>0</enabled>` on its entry in `aircast.xml`, in the data folder. The web UI shows the bridge status, the targets it sees and AirConnect's log.

## Home Assistant

1. Copy [custom_components/lg_musicflow](custom_components/lg_musicflow) into Home Assistant's `config/custom_components/`, or add this repository to **HACS** as a custom repository (category *Integration*).
2. Restart Home Assistant.
3. Turn on the **Home Assistant** switch in the Reflow web UI.
4. Home Assistant offers the discovered server. If mDNS does not reach it, go to *Settings → Devices & services → Add integration → LG Music Flow* and enter `http://<server-ip>:8080`.

Each speaker becomes a `media_player`: volume, mute, play / pause / stop, previous / next, source selection, equalizer presets as sound modes, and media playback (media browser, URLs, text-to-speech). Turning the switch off in Reflow cuts access at once: the entities become *unavailable*, and the Home Assistant configuration is kept.

## API

```
GET  /api/info                       server id and version
GET  /api/speakers                   state of every speaker
GET  /api/events                     live updates (Server-Sent Events)
GET  /api/settings                   settings and AirPlay / Home Assistant status
POST /api/settings                   {"airplay": {"enabled": true}}, {"homeassistant": {"enabled": false}}…
POST /api/scan                       search again
POST /api/speakers/<id>/<action>     body: {"value": ...}
     volume (0-100), volume_up, volume_down, mute (true/false), play, pause, stop, next, previous,
     function (input id), eq_preset, bass (0-12), treble (0-12), balance (0-40), led, sleep (minutes),
     rename, play_url, refresh
```

```bash
curl -X POST http://<server-ip>:8080/api/speakers/<id>/volume -d '{"value": 30}'
```

## Use it from Python

```python
import asyncio
from musicflow import MusicFlowClient, discover, Function

async def main():
    spk = (await discover())[0]
    async with MusicFlowClient(spk.ip, encrypt=spk.encrypted) as c:
        c.add_listener(print)            # notifications (volume, track…)
        await c.set_volume(30)
        await c.set_function(Function.BLUETOOTH)
        print(await c.play_info())

asyncio.run(main())
```

## Security

Reflow has **no login**: anyone who can reach port 8080 can control the speakers, rename them or switch AirPlay off. Keep it on your home network (or behind a reverse proxy with authentication); never expose it to the Internet.

## Hardware status

| Model | Status |
|---|---|
| H5 (NP8540) | Tested: discovery, encrypted channel, state read-out (inputs, playback, equalizer), volume, mute, LED, keep-alive; AirPlay bridge sees the speaker. Not yet tested on hardware: playing a URL, AirPlay audio end to end |
| H3, H4, H7, soundbars | Same protocol in the app; should work. Reports welcome |

Not handled yet: multi-room groups, alarms, firmware updates (LG's update servers are probably gone).

## Development

```bash
python -m unittest tests.test_musicflow tests.test_server tests.test_integrations -v   # against a simulated speaker
python scripts/demo.py                     # web UI with three made-up speakers on http://127.0.0.1:8090/
python scripts/screenshots.py              # rebuild the README images (needs Playwright)
```

```
musicflow/             library (protocol, AES, client, discovery) and CLI
musicflow/server/      server: speaker manager, HTTP / SSE, AirPlay, Home Assistant, mDNS
musicflow/server/web/  web interface (vanilla HTML / CSS / JS, PWA)
custom_components/     Home Assistant integration lg_musicflow
install/lxc.sh         Debian / LXC installer
tests/                 unit tests, simulated speaker, anonymised capture of a real H5
docs/PROTOCOL.md       protocol specification
```

## Contributing

Issues and pull requests are welcome — especially reports from other Music Flow models, and an English translation of the web interface. Please never attach an LG app package (APK) to an issue.

## Legal

Reflow is an independent project, not affiliated with or endorsed by LG Electronics. *LG* and *Music Flow* are trademarks of LG Electronics; they are used here only to say which hardware Reflow works with. The protocol was studied for interoperability with speakers whose official app is no longer distributed. No LG code or app is included in this repository.

Released under the [MIT License](LICENSE).
