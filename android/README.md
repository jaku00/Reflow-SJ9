# Reflow Android preview

Open this directory as a Gradle project. Use Gradle 8.11.1, JDK 21, Android SDK 35 and Build Tools 35.0.0. Run `gradle testDebugUnitTest lintDebug assembleDebug`. Install `build/outputs/apk/debug/Reflow-debug.apk` on Android 8 or later. Keep the same local debug keystore for upgrades.

Use a trusted LAN. Enter the private IPv4 address and port of your Reflow gateway. Test and save. No deployment change or bundled address is required. Android permits cleartext for the user-configurable HTTP endpoint. Gateway.kt restricts destinations at runtime to numeric private IPv4, fixed paths, no redirects and no proxy. Do not expose the gateway to the internet.

This preview polls while visible and sends no playback commands. Confirm the two online indicators, close and reopen to verify persistence, disconnect Wi-Fi and reconnect to test recovery. Compare the player with the web dashboard. Remote artwork links are ignored. Embedded JPEG/PNG data and local fallback art are supported. Quality describes the stream observed by the gateway.
