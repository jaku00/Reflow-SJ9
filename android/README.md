# Reflow Android v0.4.0 preview

Requires Android 17 (API 37) or later. Open this directory as a Gradle project with Gradle 9.6.1, JDK 21, Android SDK 37.0 and Build Tools 37.0.0. Run `gradle testDebugUnitTest lintDebug assembleDebug`. Install `build/outputs/apk/debug/Reflow-debug.apk`. Keep the same local debug keystore for test upgrades.

Allow local network access. Use a trusted LAN. Enter the private IPv4 address and port of your Reflow gateway, test and save. Android permits cleartext for the user-configurable HTTP endpoint. Gateway.kt restricts destinations at runtime to numeric private IPv4, fixed API routes, no redirects and no proxy. Do not expose the gateway to the internet.

Open **Radio** to read the existing shared favorites. Tap a station to request gateway relay playback, or tap **Stop** to stop speaker playback. Both commands affect the shared soundbar. The phone never opens a station stream. Acknowledgment means the gateway accepted a command. The separate speaker state comes from polling and can lag. After a timeout, check playback before retrying.

Manage favorites in the web interface. Radio refreshes automatically while visible, or tap **Refresh**. The app does not import, edit or overwrite the gateway's favorites.ini. Player displays embedded JPEG/PNG data or local fallback art and the quality observed by the gateway.

## Discovery

Open **Radio → Find a station**. Choose **Radio Browser** and enter at least two characters, optionally with a two-letter country code. Or choose **GitHub** and enter a country code such as FI or EE. Leave the name blank to browse up to 20 results. The gateway filters the country playlist by name locally. Radio Browser receives the name and optional country through the gateway.

Select a result to inspect the directory, station, country, host, codec and stream address. GitHub codecs are unverified until playback. **Play on SJ9** replaces current audio through the gateway relay. It never writes to favorites. Stop on the Radio screen. If rate-limited, wait a few seconds before searching again.

## Sound and playback

Player and Radio share a volume preview and a mute toggle. Drag the slider, then tap Apply to send a level from 0 to 100. Cancel discards the preview. If another controller changes the level or mute state, check the new reading before adjusting again. Muting does not send a volume command. Opening the app and reconnecting only read state.

While visible, the app polls the gateway about every 1.5 seconds after each successful online read. Speaker playback and gateway relay diagnostics are separate. A reported playing state does not establish audible output. Commands are checked against fresh state and writes are never automatically repeated.

## Device checks

Upgrade over v0.3.0, confirm saved settings, test LAN permission denial and recovery, then compare the list with the web dashboard. Test play, phone disconnection, reconnection and stop. Confirm audio separately from UI status.

GitHub prereleases are for direct testing. Future APKDock delivery is tracked in [#41](https://github.com/jaku00/Reflow-SJ9/issues/41). This build has no automatic updater.
