"""Public HA metadata derived from one gateway poll."""
import re


def safe_title(value):
    if isinstance(value, str) and not re.search(r"//|\?|[\r\n]", value):
        return value.strip() or None
    return None


def playback_metadata(info, speaker):
    """Return title and opaque radio ID without sharing any playback URI."""
    play = speaker["play"]
    if not speaker["online"] or play.get("state") not in ("playing", "paused", "buffering"):
        return None, None
    session = info.get("now_playing")
    if not isinstance(session, dict):
        return safe_title(play.get("title")), None
    path = session.get("path")
    # An unnamed direct stream may be Music Assistant with its relay disabled.
    if path == "relay" or (path == "direct" and session.get("station_origin") in ("favorite", "label")):
        title = safe_title(session.get("station")) or "Reflow radio"
        return title, "reflow_sj9:radio"
    if path == "music_assistant":
        return "Music Assistant", None
    return safe_title(session.get("title")), None
