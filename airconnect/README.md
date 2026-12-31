# Optional AirPlay bridge

Lets an iPhone play to the SJ9 over AirPlay 1. It is a separate container built from [AirConnect](https://github.com/philippe44/AirConnect) 1.12.8 with security fixes. The radio gateway does not need it, does not start it and cannot control it.

**Not yet tested on a real SJ9, iPhone or Synology NAS.** That is tracked in [issue 17](https://github.com/jaku00/Reflow-SJ9/issues/17). There is no prebuilt image and nothing here starts by default. Read the [residual risks](../docs/airconnect-audit.md#residual-risks) first.

## Requirements

- A trusted home network. Never forward these ports to the internet or allow a guest network.
- The host, the SJ9 and the iPhone in the same network segment, because discovery uses multicast.
- An x86-64 host with Docker Compose 2.24 or newer. The build downloads pinned sources and compiles them.
- Fixed addresses for the host and the speaker.

## Set it up

1. Copy this folder outside of the repository. Keep your addresses out of commits.
2. In your copy of `compose.yml`, replace the three example addresses. The bridge refuses to start with them.
3. Build and start it from that folder:

```sh
docker compose --profile airplay build
docker compose --profile airplay up --detach
docker compose --profile airplay logs
```

The speaker then shows up in the AirPlay menu with a `+` after its name. This can take a few minutes if the speaker was off when the bridge started. Without `--profile airplay`, Compose starts nothing.

Stop and remove it:

```sh
docker compose --profile airplay down
```

It does not restart by itself, neither after a failure nor with the host.

## Settings

| Variable | Meaning |
| --- | --- |
| `AIRCONNECT_MODE` | `dlna` or `cast`, the protocol used to reach the speaker. One at a time |
| `AIRCONNECT_BIND` | Private IPv4 address of this host |
| `AIRCONNECT_SPEAKER` | IPv4 address of the speaker. No other device is contacted |
| `AIRCONNECT_SENDERS` | Private IPv4 network allowed to play, /16 or smaller. A single iPhone is `192.168.1.50/32` |
| `AIRCONNECT_PORT` | First of 16 ports, 46100 by default |
| `AIRCONNECT_CODEC` | `flac` by default, `wav` or, for DLNA, `pcm` |
| `AIRCONNECT_LATENCY` | Optional buffering in milliseconds, such as `1000:2000` |

Everything else is fixed. There is no configuration file, web page or API.

## Firewall

| Port on this host | Allow from |
| --- | --- |
| TCP and UDP 46100 to 46115 | iPhone and speaker |
| UDP 5353, multicast 224.0.0.251 | iPhone and speaker |
| UDP 1900, multicast 239.255.255.250 | Speaker (DLNA) |

UDP 5353 is shared with the Bonjour service of the host. Whether that works on DSM has not been checked.

## Differences from stock AirConnect

- Only the configured speaker and sender network are served.
- FLAC, WAV and PCM output only. MP3 and AAC encoding, album art and the updater are left out.
- The bridge opens no port for DLNA events, so volume changes made on the speaker or with its remote do not move the slider on the iPhone.
- No configuration file, so per-device settings and renaming are unavailable.

## Development

`sources.lock` lists the exact commits, `patches/` the changes to each of them and `src/` the access policy. CI ([workflow](../.github/workflows/airconnect.yml)) builds the image twice and compares the runtime configuration and normalized filesystem, scans it and tests it with mock devices on an isolated Docker network. It never publishes an image. With Docker on Linux:

```sh
docker build -t reflow-airconnect:local airconnect
bash airconnect/tests/inventory.sh reflow-airconnect:local
bash airconnect/tests/settings.sh reflow-airconnect:local
bash airconnect/tests/network.sh reflow-airconnect:local dlna
bash airconnect/tests/network.sh reflow-airconnect:local cast
```

If the build reports an unavailable Alpine package, refresh the base digest and pins in the Dockerfile. Findings and sources are in the [audit](../docs/airconnect-audit.md).

AirConnect and most of its libraries are MIT licensed. mdnssd states GPLv3 in its header, so an image containing it falls under the GPL if you pass it on. The image carries the license texts grouped by component under their original filenames, the source list and the patches in `/usr/local/share/licenses/airconnect`.
