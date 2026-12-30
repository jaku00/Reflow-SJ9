When switching from a Music Assistant relay to a named Reflow station, Music Assistant can now show the new station as **External Source** without a manual Stop. The existing queue remains available to resume. Reflow uses a fixed radio identifier to keep stream URLs out of playback metadata.

The Reflow entity briefly reports `idle` before announcing the station in the same Home Assistant update. This sends no Stop command to the SJ9. If an automation should only run when playback stays idle, give its idle trigger a duration.

Update Reflow SJ9 to 1.1.2 in HACS and restart Home Assistant. Keep your existing integration settings. No gateway update is needed for gateway 1.6.7.

Verification of the released version on the SJ9 is tracked in [#31](https://github.com/jaku00/Reflow-SJ9/issues/31).
