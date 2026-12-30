# Reflow SJ9 for Home Assistant

This optional HACS custom integration connects Home Assistant to the existing Reflow gateway over your LAN. The gateway remains the only component talking to the soundbar. No MQTT, new Docker service, Music Assistant setup or speaker firmware change is required.

## Before installing

- Run the Reflow 1.4 gateway or newer with its favorites volume and relay enabled. Check the version in the Reflow header. Use a current Home Assistant Core installation and [HACS](https://www.hacs.xyz/docs/use/download/download/).
- Home Assistant must reach the gateway from an address in MUSICFLOW_CLIENT_NETWORK. Keep the gateway on a trusted LAN. Its API has no login or transport encryption.
- Use the NAS address, not the speaker. If using a browser, open http://NAS-IP:8085/api/info and check that relay_enabled is true. The /api/favorites endpoint should return a JSON list. An empty list is fine.

## Add a favorite in Reflow

1. Open the Reflow web interface and select **Online services** and **Add by URL**.
2. Enter a direct HTTP(S) MP3, AAC or AAC+ stream URL, then enter a short, distinct station name. A station website or playlist is not a direct stream.
3. Choose **Add favorite**. Saving does not start playback. If moving an older browser-only favorite, expand **Previous favorites on this browser**, select the entry and review it first.
4. Use **Edit** or **Delete** in Reflow to manage the list. Home Assistant reads it again every 10 seconds. Gateway 1.6.3 checks public station destinations and redirects automatically when MUSICFLOW_RELAY_HOSTS is omitted. Avoid URLs with passwords or access tokens.

## HACS installation

1. If needed, [download HACS](https://www.hacs.xyz/docs/use/download/download/) using the instructions for your Home Assistant installation, restart Home Assistant and [configure HACS](https://www.hacs.xyz/docs/use/configuration/basic/).
2. Open **HACS → ⋮ → Custom repositories**. Add **https://github.com/jaku00/Reflow-SJ9** as **Integration**. HACS [custom repository instructions](https://www.hacs.xyz/docs/faq/custom_repositories/).
3. In HACS search for **Reflow SJ9**, open it and choose **Download**. Use the default branch if prompted. Restart Home Assistant when the download finishes. No NAS restart is needed.
4. Go to **Settings → Devices & services → Add integration**. Search for **Reflow SJ9**. Enter the private IPv4 address of your NAS without a URL prefix, and the port (default 8085). Submit and choose an area.
5. On the Reflow SJ9 device page, compare **Gateway version**, **Online** and volume with the web interface before using playback controls. The gateway and HACS integration have independent version numbers.

## Controls

| Entity | Purpose |
| --- | --- |
| Media player | Play, pause, stop, volume, mute, source and sound mode |
| Radio station | Selecting a favorite immediately requests relay playback |
| Input and Sound mode | Device-reported choices |
| Bass, Treble and Balance | Centered controls matching Reflow |
| Online | Speaker connectivity as reported by the gateway |
| Radio status | Relay state and reported playback status |
| Gateway version | Installed NAS software version |

The station selector shows the last station requested through this integration while the relay is active. Reflow does not publish an authoritative now-playing station ID. Playback started elsewhere can leave the selector blank or out of date. Station names are visible in Home Assistant. URLs are not copied into entity attributes. A successful command does not guarantee audible playback.

If the list is empty or the relay is disabled, the station selector is unavailable. An offline speaker disables its controls. An unreachable gateway makes the device unavailable. Restarting Home Assistant does not erase the NAS favorites.

## Dashboard and automations

From the device page, choose **Add to dashboard** or manually add a media control card and an entities card for the station selector and other controls. Use the actual entity IDs assigned by your instance. A Home Assistant automation can use **Select: Select option** on the Radio station entity, with the exact option displayed. Alternatively, use **Media player: Play media** with media type **favorite** and the exact option as the media ID. Arbitrary URLs are not accepted as media IDs.

To remove the integration, remove its config entry from Devices & services, then remove the downloaded integration in HACS and restart Home Assistant. This does not delete the gateway or its volume.

## Verification

The integration was tested on Home Assistant Core 2026.12.3 with a loopback Reflow gateway, mock speaker and synthetic stream bytes. The smoke test exercises the config flow, duplicate detection, shared list changes, media controls, select actions and unloading. It does not install HACS on a live system or test a physical soundbar.

## Music Assistant output (HACS 1.1.0)

1. Update Reflow SJ9 in HACS and restart Home Assistant. Keep the existing entry, gateway 1.4, port 8085, Compose project and favorites volume.
2. In Music Assistant, check the stream server's published LAN address and port (normally TCP 8097). The SJ9 must be able to reach it directly.
3. In Home Assistant go to Settings > Devices & services > Reflow SJ9 > Configure. Enter http://LAN-IP:8097 using the actual Music Assistant stream IPv4 address and port. Clear this field to disable URL playback again.
4. In Music Assistant enable the Home Assistant plugin and configure Home Assistant Media Players under player support. Select the original Reflow SJ9 media_player entity. Choose that output and HTTP MP3, preferably flow mode. Avoid HLS and simultaneous control through another player.
5. Stop any previous stream, start a station in Music Assistant, then try stop and a saved favorite from Home Assistant. Favorites remain separate from the Music Assistant library.

The integration accepts music requests only for the configured private HTTP origin and supported flow, single or source audio paths. It passes the URL through the existing gateway play_url command. By default the speaker fetches audio from Music Assistant. To use the gateway relay set MUSICFLOW_MA_ORIGIN in gateway 1.5 or later to the same stream origin configured here and recreate the container with its original favorites volume. This does not change gateway access controls or restrict other gateway clients. Keep both services LAN-only. Avoid secrets in URLs, which may appear in Home Assistant traces. No new relay hosts are needed. Playback on hardware and queue transitions need verification.

### Checking the playback title

The Reflow player uses the gateway's current station for relayed radio and named direct stations. It reports a fixed radio ID (`reflow_sj9:radio`) instead of the stream URL. A Music Assistant relay shows **Music Assistant** in Home Assistant. An unnamed direct stream cannot reliably be attributed to either controller.

When a Music Assistant relay gives way to Reflow radio, the Reflow player briefly reports `idle` in Home Assistant and immediately publishes the new station in the same update. This lets the [Music Assistant 2.11.3 player provider](https://github.com/music-assistant/server/blob/2.11.3/music_assistant/providers/hass_players/player.py#L438-L496) recognize **External Source** while preserving its queue. No Stop command goes to the speaker. Automations triggered by `idle` may observe this transition. Use a short duration condition if they should only run when playback stays idle.

For a hardware check, start queue item A, play named station B in Reflow, restart A from the queue, then stop. After each switch allow a full poll (10 seconds). Compare audible playback, gateway now_playing path and station, the Reflow entity title and the Music Assistant player and queue separately. Expect B on the Reflow entity, then Music Assistant for relayed A, then idle with no title or content ID. Confirm the queue remains intact. Record only labels and states.
