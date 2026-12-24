"""Local control of LG Music Flow speakers (reverse-engineered protocol)."""

from .client import MusicFlowClient
from .discovery import discover
from .protocol import DiscoveredSpeaker, EqType, Function, PlayCtrl, Repeat

__all__ = ["MusicFlowClient", "discover", "DiscoveredSpeaker", "EqType", "Function", "PlayCtrl", "Repeat"]
__version__ = "1.1.0"
