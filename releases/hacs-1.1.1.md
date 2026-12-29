Reflow now shows the current station in Home Assistant for relayed radio and named direct stations. It reports a fixed radio identifier without sharing the stream URL, shows Music Assistant for its relay, and clears playback metadata on Stop.

Update Reflow SJ9 in HACS and restart Home Assistant. Keep your existing integration settings. Gateway 1.6.7 already supplies the station metadata.

Hardware verification is pending for [#31](https://github.com/jaku00/Reflow-SJ9/issues/31). Music Assistant may still show the previous queue title during an uninterrupted switch. To test, play station A from the queue, start B in Reflow, resume A from the queue, then stop. Allow 10 seconds after each change and compare the audio, Reflow entity and Music Assistant display. Confirm the queue remains intact.
