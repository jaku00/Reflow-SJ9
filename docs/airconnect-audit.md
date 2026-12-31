# AirConnect source audit

Audit for [issue 16](https://github.com/jaku00/Reflow-SJ9/issues/16), 29 December 2026. It covers AirConnect 1.12.8 and the libraries compiled into it. The result is the optional bridge in [airconnect/](../airconnect/README.md).

This is a scoped source review by an AI coding agent plus automated tests with mock devices. It is not a penetration test or certification.

## Result

Stock AirConnect 1.12.8 should not be run on a home network: any device on it can reach memory errors in the code that handles AirPlay and mDNS, without a password. The bridge here is built from the same source with these paths fixed, access limited to one sender network and one speaker, and current libraries. It stays off unless someone builds and starts it.

## What was verified and what was not

| Verified | How |
| --- | --- |
| Source identity | Git fetches every component by full commit hash. AirConnect's submodule entries point to the same commits |
| No prebuilt code | Only listed source paths are checked out, and the build stops if it finds a library, archive or program |
| Runtime reproducibility | CI compares Docker runtime configuration and normalized filesystem exports from two uncached builds, including libraries, permissions, ownership, links and file hashes. This excludes timestamps, layer history and archive ordering |
| Known vulnerabilities in Alpine packages | Trivy scan in CI, which fails on critical findings with a fix. On 29 December 2026 it found none in 23 packages |
| Hostile input | CI sends malformed RTSP, RTP, ALAC, DMAP, mDNS and Cast data to a build with AddressSanitizer and UndefinedBehaviorSanitizer |
| Start, playback and stop | CI runs both modes against mock devices on a Docker network without internet access |
| Independence | CI tests the gateway image with the bridge folder deleted |

| Not verified | Why |
| --- | --- |
| Real SJ9, iPhone, Synology DSM, firewall and mDNS port sharing | Needs the owner's devices, see [issue 17](https://github.com/jaku00/Reflow-SJ9/issues/17) |
| That the findings below are exploitable in the stock programs | Found by reading the source. They were not reproduced and no stock program was run |
| Who wrote the commits | The commits of release 1.12.8 are unsigned. Hashes prove identity, not trustworthiness |
| That stock release files match the source | Stock files were not downloaded or rebuilt. The release archive hash GitHub reports equals the one in [SECURITY.md](../SECURITY.md) |
| Libraries compiled from source (pupnp, nanopb) in the scan | Trivy only knows Alpine packages. Their advisories were read by hand |
| Repeatability after Alpine changes a package | Exact package versions are pinned, so the build fails instead of changing silently |
| Absence of further errors | The tests are not exhaustive and the review concentrated on data from the network |

## Sources

Exact commits are in [sources.lock](../airconnect/sources.lock).

| Component | Commit | Note |
| --- | --- | --- |
| [AirConnect](https://github.com/philippe44/AirConnect) | `b24bc9da526f` | Commit on main that contains 1.12.8 |
| [libraop](https://github.com/philippe44/libraop) | `3f3cda56d0c0` | AirPlay receiver and ALAC decoder |
| [crosstools](https://github.com/philippe44/crosstools) | `80d9970f5428` | HTTP parser and helpers |
| [dmap-parser](https://github.com/philippe44/dmap-parser) | `2f8ee61e2427` | Track metadata |
| [libcodecs](https://github.com/philippe44/libcodecs) | `0271a2444365` | Only the encoder wrapper |
| [libpupnp](https://github.com/philippe44/libpupnp) | `11a9750e2fa6` | Only the XML helpers |
| [mdnssd](https://github.com/philippe44/mdnssd) | `16402f3293b8` | mDNS search |
| [mdnssvc](https://github.com/philippe44/mdnssvc) | `314b5d80e36d` | mDNS announcements |
| [pupnp](https://github.com/pupnp/pupnp) | `991f753dd77d` | Release 22.5.0, replaces the 1.14.16 fork |
| [nanopb](https://github.com/nanopb/nanopb) | `93550bb52a62` | Release 0.4.9.3, replaces 0.4.6-dev |

OpenSSL, FLAC, Ogg and Jansson come from Alpine 3.25 packages, so the image scan covers them. AirConnect's wrapper repositories also carry precompiled libraries, which this build never downloads.

## Findings in the original source

All line-level changes are in [airconnect/patches](../airconnect/patches). None of the findings was reported upstream as part of this work.

### Reachable from any device on the network

| Area | Problem | Change |
| --- | --- | --- |
| Session setup | The audio format line writes past a 12-entry array. A missing line or a zero frame size crashes | Exactly the AirPlay 1 format is accepted |
| ALAC decoder | A packet can state its own sample count and write past the output buffers. Input is read without limit | Every read and write is bounded, malformed packets play as silence |
| Stream titles | Metadata of any length is formatted into a fixed buffer | Bounded formatting |
| Encryption keys | Short keys are used as if they had 16 bytes, failed decryption is ignored | Anything but 16 bytes is refused |
| Session order | Stop without start waits for a thread that does not exist, repeated setup leaks threads and ports | State is checked and replaced cleanly |
| RTP | Packets are accepted from any address and without length checks. Clock and latency values are unbounded | Only the device that owns the session, with length and range checks |
| HTTP parser | Unlimited body and header size, no time limit | 64 headers, size limits and a deadline |
| Track metadata | Unlimited nesting | Depth and length limits |
| mDNS answers | One packet with looping or cut-off names crashes the service or never ends | Names, counts and record sizes are bounded |
| Audio and artwork servers | Any device may connect | Audio only for the speaker, the artwork server is removed |

### Reachable from other network devices

| Area | Problem | Change |
| --- | --- | --- |
| UPnP discovery | Descriptions are fetched from any address that a device names | Only from the configured speaker |
| UPnP descriptions | Missing elements crash, long names overflow | Checked and bounded |
| Titles and names | Used as format strings | Always passed as data |
| mDNS search | Names and records are copied without limit | Bounded, and only the speaker's packets are read |
| Cast | Unlimited message size, truncated identifiers, any failed TLS handshake accepted as success | 64 KiB limit, no truncation, TLS 1.2 or newer |

### Memory and thread errors without an attacker

Stopping could deadlock or use memory that was already released: in the mDNS search, the Cast connection and the AirPlay session of a removed speaker. Shutdown ran inside a signal handler. Tests also showed that Cast stalls with speakers that use TLS 1.3, because reading blocked the lock needed for sending. These are fixed as well, since a bridge that is started on demand is also stopped often.

### Outdated or unwanted parts

- The pupnp fork is based on 1.14.16. Upstream lists several high-severity advisories for older versions, among them [GHSA-8rmx-x2cq-xh33](https://github.com/pupnp/pupnp/security/advisories/GHSA-8rmx-x2cq-xh33), [GHSA-gjgg-q6hf-2x3j](https://github.com/pupnp/pupnp/security/advisories/GHSA-gjgg-q6hf-2x3j), [GHSA-323w-xv8r-6g77](https://github.com/pupnp/pupnp/security/advisories/GHSA-323w-xv8r-6g77) and [GHSA-hwrm-c56x-fj22](https://github.com/pupnp/pupnp/security/advisories/GHSA-hwrm-c56x-fj22). It is replaced by 22.5.0, built without its web server and device functions. It therefore opens no TCP port, and only answers from the speaker reach its discovery parser.
- Stock builds contain OpenSSL 3.5.4. The image uses Alpine's current 3.5 package.
- The updater replaces programs without checking a signature. It is not built.
- The MP3 and AAC encoders are not built.

## Container

- Own Compose project behind a profile, no automatic restart, never published by CI.
- User 10001 without capabilities or new privileges, read-only filesystem, no volumes, no Docker access, limits on memory, processes and open files.
- Fixed program arguments from checked settings. No configuration file or control API, and the gateway cannot start or stop it.
- Host networking, because AirPlay, SSDP and Cast discovery use multicast. The programs therefore check addresses themselves: one private sender network of /16 or smaller and one speaker. With invalid settings nothing starts.
- 16 fixed TCP and UDP ports plus the shared discovery ports 1900 and 5353.
- No health check: the image has no safe probe that would not open an AirPlay connection. Check the log and the container state instead.

## Residual risks

- **No password.** Every device in the sender network can play and change the volume. Source addresses can be forged for UDP inside the same network.
- **AirPlay 1 encryption protects nothing here.** It relies on a private key that has been public for years. Audio to the speaker is unencrypted HTTP.
- **The Cast connection is encrypted but not authenticated.** Cast devices use self-signed certificates. A device that takes over the speaker's address can pose as it.
- **Host networking** removes network isolation. A program taken over by an attacker could reach the same networks as the host, though without root rights or files of the NAS.
- **Old C code.** Decoders and parsers of this kind have a history of memory errors. The fixes are local patches that upstream does not maintain, so new AirConnect versions need a new review.
- **Manual updates.** Nobody is notified when a pinned library becomes vulnerable. Rebuild and scan again before use after a longer pause.
- **License.** mdnssd states GPLv3 in its header while AirConnect's license file says MIT. This repository contains only patches to it. Passing on a built image falls under the GPL.

Use it on a trusted home network only and stop it when it is not needed.
