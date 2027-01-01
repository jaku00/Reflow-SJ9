# Security review notes (2026-12-23)

This is a scoped, static audit and prototype hardening, not formal certification.

## Inputs
- Reflow source ZIP SHA-256: a9607aff947c76a375049ffbf641629851bdfdad280561f548f7db068a86b09e
- AirConnect master ZIP SHA-256: cf01317af95dd086a07bd31c674ba80b173e9cc2266bde4f9eb6c9768c8a7ae7
- AirConnect 1.12.8 release ZIP SHA-256: c2564d91fa2f64b2c0a0d28fa3a1b8fd42f2f13e72b2662cc7e49fd0ef42e70b
- AirCast x86_64 static SHA-256: 5a94296938c95bc4643f558f636d3b2f0f8548f038195fc7e30cee752eaff450
- AirUPnP x86_64 static SHA-256: de9ae39eca0d717a99b280fb0aaf57772d9c084ad285f5b7b798471182457ac6
Recorded hashes establish identity of inspected uploads, not authenticity. Release ZIP duplicates matched byte-for-byte.

## Findings and remediation
Original Reflow settings endpoint accepted an arbitrary executable path in AirPlay settings; launched without shell but still allowed external control of executable selection, arbitrary command execution not proven. It also exposed configurable arguments to AirConnect's unsafe C code. The local fork removes these modules, settings update route, process launch behavior and AirConnect downloads. It also removes Reflow-specific HA discovery, not the user's HA Music Assistant. Third-party Python crypto package is unnecessary; pure Python backend tested.

AirConnect 1.12.8: source uses unsafe unbounded string copies and externally influenced formatting; updater replaces files without independent signature verification. AirCast includes OpenSSL 3.5.4, which has security fixes in later releases. Static dependency submodules missing; no AV, reproducible build, sandbox execution or exact dependency reachability assessment performed. The stock binaries are not included here.

The optional [AirPlay bridge](airconnect/README.md) is instead compiled from exact source commits with fixes and stays off by default. The [source audit](docs/airconnect-audit.md) lists its findings, sources, checks and residual risks.
- https://github.com/philippe44/AirConnect/blob/master/CHANGELOG
- https://cwe.mitre.org/data/definitions/73.html
- https://cwe.mitre.org/data/definitions/134.html
- https://www.openssl-library.org/news/openssl-3.5-notes/index.html

## Remaining risk
The service accepts unauthenticated control requests from the allowed LAN. It is not designed for WAN or guest access. Host networking removes network namespace isolation. User-allowed URLs may cause the speaker itself to make network requests; the dashboard uses only embedded or gateway-served artwork. Legacy protocol encryption uses shared static key material and is not end-to-end authentication. Physical speaker behavior not known. The default Python base is digest-pinned. GitHub Actions scans both Docker images with Trivy before publication and blocks critical findings with available fixes. Review remaining findings and refresh the digest for security updates. Local tests are not a penetration test.

## Container image findings (2026-12-28)

Trivy 0.77.0 scanned the published 1.6.4 images and the replacement images in [the same run](https://github.com/jaku00/Reflow-SJ9/actions/runs/52341848454). The gateway and check images gave identical counts.

| Image | Critical | High | Medium | Low | Unknown |
| --- | --- | --- | --- | --- | --- |
| 1.6.4, Debian 13.8 | 0 | 53 | 88 | 69 | 29 |
| Alpine 3.25.1 with pinned updates | 0 | 0 | 0 | 0 | 0 |

None of the 53 high findings had a Debian fix, and the pinned Debian base was already the latest. They cover 16 distinct CVEs, repeated across packages built from the same source.

| Source | High findings | CVEs | Runtime relevance in 1.6.4 | Now |
| --- | --- | --- | --- | --- |
| util-linux | 36 | CVE-2026-76642, 78408, 78409, 78410 | Mostly command-line tools the gateway never starts | Tools removed. libuuid remains at a version Alpine lists as fixed |
| SQLite | 6 | CVE-2026-119373, 119374, 119379, 119586, 154739, 154740 | Gateway does not import sqlite3 | Removed after 1.6.6, see [SQLite removal](#sqlite-removal) |
| ncurses | 4 | CVE-2025-69720 | Interactive terminal use only | **No Alpine record** |
| glibc | 2 | CVE-2026-146838 | Loaded by Python. Reachability not assessed | Replaced by musl |
| systemd libraries | 2 | CVE-2026-16742 | Not used by the gateway | Removed |
| dpkg, libacl1, perl-base | 3 | CVE-2026-91094, CVE-2026-54369, CVE-2026-9538 | Not used by the gateway | Removed |

Zero findings does not mean zero vulnerabilities:

- Alpine's feed mainly lists vulnerabilities that already have a fix, while Debian also lists unfixed ones. Part of the drop reflects this difference. Treat CVE-2025-69720 in ncurses as unresolved because it has no Alpine record. Gateway 1.6.6 also contains SQLite, where CVE-2026-154739 and CVE-2026-154740 have no Alpine record.
- Trivy does not match CPython itself, which the official image builds from source. Follow Python 3.12 security releases separately.
- pip and ensurepip are deleted from the runtime filesystem but remain in the lower base layer.
- The image now uses musl instead of glibc. Mock playback, favorites and hardening checks passed on GitHub's AMD64 runner. DSM, real station DNS and physical SJ9 playback have not been tested with it.

Follow-up: recheck unresolved CVEs and refresh the base digest and package pins before each gateway release. A build that fails on an unavailable Alpine package version means a newer revision exists.

### SQLite removal

Favorites use an INI file, so later builds remove SQLite. Python's optional `_sqlite3` extension was its only consumer in the 1.6.6 images. The Dockerfile deletes that extension and the `sqlite3` module, then recomputes the base image's `.python-rundeps` package with the linkage scan used by the official Python image. apk then removes sqlite-libs itself, with its dependency checks intact.

[The verification run](https://github.com/jaku00/Reflow-SJ9/actions/runs/52349222738) found 37 packages in each image instead of 38, no SQLite files or links, and 77 loadable extension modules. Trivy reports zero findings for 1.6.6 and for the new images, so the counts do not show the difference. The gain is that the two SQLite CVEs no longer apply to the runtime filesystem.

- `tests/image_inventory.py` runs inside both images on every image build. It fails on SQLite packages, files or links, on unsatisfied library dependencies and on extension modules that do not load. `_tkinter` is exempt because the base image omits Tcl/Tk.
- The deleted files remain in the lower base layer, as with pip. They are absent from the running container.
- Code in these images cannot import sqlite3. Restore it deliberately if a future feature needs it.
- The removal step names Python 3.12 paths and depends on the base image's `.python-rundeps` package. Review it when changing the Python version or base image. The build or the inventory check fails if these no longer match.

## Shared station data

The gateway writes favorites.ini, its backup and temporary files under /data as UID 10001. Use an isolated directory. Prepare the dedicated folder on the host as described in [the installation guide](README.md#single-container-setup). The Compose service runs as 10001:10001 without a privileged helper. Never point it at a shared folder containing other data. The HTTP API allows every trusted LAN client to read, edit and delete these entries, including URL query strings. Use public stream URLs only. Backups contain the same information. Saving a station never changes the relay allowlist or sends a command to the speaker.

## Optional Spotify Cast controls

Disabled without a configured SHA-256 pin. The two pin modes are mutually exclusive.

Development device mode pins the exact DER device certificate enrolled through an already pinned TLS connection. Before any control or media messages, the receiver must sign a fresh 16-byte nonce concatenated with the current connection’s TLS certificate. Verification requires RSA (at least 2048 bits), PKCS#1 v1.5, SHA-256, the enrolled certificate and its validity window. Only a fixed authentication challenge is sent before the proof. There is no automatic trust update, fallback to another mode, manufacturer root validation or revocation check. Trust derives from the original verified enrollment. Compromised or replaced devices require removing the pin.

In original TLS mode, a private, trusted first observation of the SJ9 certificate is required. The receiver uses a device certificate, so the client checks the exact leaf certificate hash before sending Cast messages instead of using public CA validation. First contact cannot establish identity on an untrusted LAN. A changed certificate fails closed.

Only the configured speaker on TCP 8009 is contacted. The gateway checks both the Music Flow input and the active Cast receiver app before controlling an existing media session. The five JSON POST actions (`cast_status`, `cast_pause`, `cast_play`, `cast_next`, `cast_previous`) accept no parameters and share normal Host, Origin and subnet checks. Any authorized LAN client can operate that session. No launch, media loading, arbitrary Cast messages, account credentials or Cast volume changes are supported. The API returns available controls only. It does not expose raw Cast replies.

## Optional Home Assistant integration

The HACS component uses the configured local IPv4 gateway only. It follows no HTTP redirects and never fetches station audio. It reads station URLs in memory to request relay playback, with no arbitrary URL playback service or station editor. Station names and controls are visible to Home Assistant users with access to the entities. Keep the gateway and Home Assistant on a trusted network and restrict access to playback controls.

## Optional station relay

With MUSICFLOW_RELAY_HOSTS omitted, trusted LAN clients can cause outbound HTTP(S) GETs to arbitrary public IPv4 hosts on the ports listed in README.md. Media types are checked after the request and do not guarantee genuine audio. Restrict outbound access with network policy if necessary. Explicit legacy lists remain opt-in for dedicated hosts on standard ports. Every redirect is checked again. The relay pins connections to a validated public IPv4 address, checks TLS certificates and disallows HTTPS downgrades. There is no system proxy or cookie forwarding. Use HTTPS for upstream integrity. DNS, TLS and log handling should still be reviewed before production use.

Audio requests require the configured speaker IP and a temporary random path on the existing HTTP listener. LAN HTTP is unencrypted and source IP is not authentication. Never publish this listener on the internet. Relay mode adds NAS outbound network access. The existing direct command still sends URLs to the speaker independently.

### Station text

Station names and ICY titles are untrusted. The gateway removes control and formatting characters, words containing a link or a query string, and everything beyond 80 characters for names or 200 for titles. The web interface assigns them as plain text only. ICY StreamUrl and embedded station artwork links are ignored. Opt-in label searches are described below. Cards without artwork use initials.

Playback errors and the `relay` section of /api/info still contain no URL, host or address, so they can be shared. `now_playing` is separate. It may contain the public DNS name of a station relayed without any other name, never its port, path or query, an IP address or a Music Assistant address. The gateway does not show the host of a direct URL because it can be private. The web interface sends that host as the name when a user pastes a direct URL without one. Clients on the trusted LAN can already read complete favorite URLs.

## Music Assistant relay

MUSICFLOW_MA_ORIGIN opts into one private HTTP IPv4 address and explicit port. Trusted gateway clients can trigger requests to supported Music Assistant stream paths on this address. No redirects, DNS, authentication headers or cookies are used on this path. Use only a dedicated trusted Music Assistant endpoint. The speaker-only session restrictions also apply to these streams. The station relay retains its public-only upstream policy. Other direct URLs still go to the speaker.

## Radio directory
Live directory searches contact de1.api.radio-browser.info or at1.api.radio-browser.info over HTTPS with name and country. Optional GitHub searches fetch only a fixed repository path at raw.githubusercontent.com using a validated two-letter country code. Names are filtered locally in that mode. Both providers see the public egress IP. No redirects, cookies or automatic station probes. One search at a time with a two-second minimum interval, five seconds per request, 256 KiB for live results or 4 MiB for country playlists. Treat results as untrusted. Direct playback delegates networking to the speaker and bypasses gateway relay protections.

### Optional Android art

MUSICFLOW_ARTWORK defaults off. Enabling it allows trusted LAN clients to submit public catalog labels to POST /api/artwork. The gateway contacts Apple, Wikipedia and Radio Browser. Station favicon hosts are directory supplied and untrusted. Only direct HTTPS on 443 with checked public IPv4 addresses is used. For active or paused Spotify Cast sessions, only the matching speaker cover on https://i.scdn.co/image/ with a 40-digit hexadecimal ID is accepted. Session identity is checked again after lookup. No redirects, client-supplied image URLs or cookies are forwarded. The gateway limits concurrent lookups to two and starts to 30 per minute, checks MIME, signatures and dimensions, and limits images to 256 KiB except for validated direct Spotify session covers (1 MiB). Declared lengths and streamed bytes are checked separately. Cached image text is capped at 8 MiB across all providers. Android performs the final decode. Results stay in a bounded memory cache. Do not put sensitive information in labels.
