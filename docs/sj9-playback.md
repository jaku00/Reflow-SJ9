# SJ9 playback validation (issue #2)

Real wired SJ9, gateway 1.6.4, volume 19, unmuted. No firmware changes.
The listener confirmed clear audio separately for each of the first two
streams. Byte counters measure gateway traffic, not audible output.

| Test | Gateway observation | Listener evidence |
| --- | --- | --- |
| Existing AAC session | One client, increasing bytes, zero retries over 205 seconds including 44 seconds at 19 before pause | Clear at 19 |
| Pause and resume | Paused with zero clients after five seconds. Play initially reported playing with zero clients. Within seven seconds one client was back and sent bytes increased. | Resume latency not independently timed |
| Switch from AAC to MP3 weather via relay | One client, audio/mpeg, sent bytes increased from 652040 to 897320 over 64 seconds with zero retries | Clear at 19 |

## Recovery observations

1. Disconnect only the speaker Ethernet cable for about 20 seconds during
   MP3 playback and reconnect. The gateway reported offline for at least
   15 seconds while cached playback still said playing and sent bytes rose.
   After reconnect it reported online but stopped with zero clients for at
   least 26 seconds. The listener heard silence. Reissuing play_relay showed
   buffering, playing two seconds later and one client at six seconds.
   The listener confirmed clear audio again.
2. Switch off and on with the remote during playback. The speaker stayed
   online in three-second samples but stopped, lost the relay client and
   did not resume audibly. This tests standby, not a mains power cycle.
3. Send the same weather station over plain HTTP with play_url. The PC
   received HTTP 200 audio/mpeg on GET. The speaker reported buffering,
   error at two seconds and stopped at six seconds. Cause unknown.
4. Repeat the identical HTTP URL with play_relay. Buffering changed to
   playing within two seconds. The listener confirmed clear sound. After
   33 seconds, stop ended the relay and a refresh confirmed stopped at 19.

5. Play a spoken stream listed as AAC+ and served as audio/aacp through
   the relay. The SJ9 was buffering at six seconds and playing at twelve.
   The listener confirmed clear audio at 19. Playback was still reported
   at 111 seconds with one client and zero retries. The codec label was
   corroborated by the server, without independent bitstream analysis.

A physical cold restart remains untested. With the owner present, start
a station at 19, disconnect only the SJ9 power for 20 seconds, reconnect
and check source, volume and online state before any manual replay.
Record whether sound returns separately from the reported state.

## Branch behavior (simulated, pending device validation)

A dropped speaker connection clears cached playback. For an active public
radio relay, the gateway can resend the same temporary URL once if the
speaker reconnects within 40 seconds, reports stopped on network input,
has unchanged volume, is unmuted and has no competing URI or relay client.
The audio connection from before the outage can close after the speaker is
back online (issue #21). The gateway then waits for it within the same 40
seconds and checks the speaker again before the replay.
A power-off notification, pause, stop or replacement cancels recovery.
This does not restart direct URLs or Music Assistant sessions. An abrupt
power cut without notification can look like a network outage.
Repeat the Ethernet test on the updated gateway before closing issue #2.
Record audible sound separately from the gateway status.

## Playback diagnostics (simulated, pending device validation)

Issue #5 adds connecting, buffering, transferring, stopped and failed relay
states. They were tested with loopback stations and a mock speaker only.
Check on the SJ9, with a listener confirming sound separately:

1. Play a relay station. The status passes through buffering to audio transfer
   and stays there without flickering, including a low bitrate AAC+ stream.
2. Pause for ten seconds, resume, then stop. Compare each status with the sound.
3. Play an address that returns 404 and an OGG stream. Each error stays
   visible, then clears after a working station starts.
4. Select another input on the remote right after starting a station. Within
   about 45 seconds the status reports that no audio was requested.

## Station, track and quality (simulated, pending device validation)

Issue #23 adds the station name, ICY track and stream format to the Playback
card. The [README](../README.md#station-track-and-stream-quality) lists what
direct, relay and Music Assistant playback can supply. Tests use synthetic
stations and a mock speaker only. Check on the SJ9, with a listener:

1. Play a relay station that sends titles for at least two songs. Confirm clear
   sound, and note how far the title change is ahead of the sound.
2. Play MP3, AAC and AAC+ stations. Compare the badge with the published format.
3. Switch stations, stop, and select another input on the remote. The old
   station and track must disappear within a few seconds.
4. Disconnect Ethernet for 20 seconds. The card must clear while offline and
   return to the station if playback recovers.
5. Play a favorite directly and one Music Assistant track. The card compares
   the URI reported by the speaker with the one sent. If the direct station
   disappears after ten seconds, record how the SJ9 changes that URI.

## Android client path

Use the configured LAN gateway on port 8085. Read GET /api/speakers,
verify online state and URL-encode the selected ID. POST JSON to
/api/speakers/{id}/play_relay with the public station URL in the value
field. Use pause, play and stop with empty JSON objects. Keep the saved
station URL separate from the temporary speaker relay URL.

Give offline precedence over cached playback. Offer an explicit retry when
online and stopped. Avoid automatic restart after intentional standby.
Show a pending state while connecting. Poll speaker state and GET /api/info
for an active relay, a connected client and advancing sent bytes. A successful
command alone can precede a connection. Confirm sound with a listener in
device tests. Recheck volume before retrying after an interruption.
An AAC MIME type alone does not establish an HE-AAC (AAC+) profile.
