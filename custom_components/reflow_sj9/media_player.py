"""Play saved favorites or explicitly enabled Music Assistant streams."""
from homeassistant.components.media_player import (
    MediaPlayerEntity, MediaPlayerEntityFeature as Feature, MediaPlayerState,
)
from homeassistant.exceptions import HomeAssistantError

from .coordinator import ReflowEntity
from .playback import playback_metadata
from .streams import ORIGIN, allowed_stream


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ReflowPlayer(entry.runtime_data, "player", None)])


class ReflowPlayer(ReflowEntity, MediaPlayerEntity):
    _attr_icon = "mdi:soundbar"
    _attr_supported_features = (
        Feature.PLAY | Feature.PAUSE | Feature.STOP | Feature.VOLUME_SET |
        Feature.VOLUME_MUTE | Feature.SELECT_SOURCE | Feature.SELECT_SOUND_MODE | Feature.PLAY_MEDIA
    )

    @property
    def state(self):
        return {"playing": MediaPlayerState.PLAYING, "paused": MediaPlayerState.PAUSED,
                "buffering": MediaPlayerState.BUFFERING}.get(self.speaker["play"].get("state"), MediaPlayerState.IDLE)

    @property
    def _metadata(self):
        return playback_metadata(self.coordinator.data["info"], self.speaker)

    @property
    def media_title(self):
        return self._metadata[0]

    @property
    def media_content_id(self):
        return self._metadata[1]

    @property
    def media_content_type(self):
        return "radio" if self.media_content_id else None

    @property
    def volume_level(self):
        return self.speaker["volume"] / 100

    @property
    def is_volume_muted(self):
        return self.speaker["muted"]

    @property
    def source_list(self):
        return list(self.choices("functions"))

    @property
    def source(self):
        return self.current("functions")

    @property
    def sound_mode_list(self):
        return list(self.choices("eq_presets"))

    @property
    def sound_mode(self):
        return self.current("eq_presets")

    async def async_select_source(self, source):
        await self.choose("functions", source)

    async def async_select_sound_mode(self, sound_mode):
        await self.choose("eq_presets", sound_mode)

    async def async_set_volume_level(self, volume):
        await self.coordinator.command("volume", round(volume * 100))

    async def async_mute_volume(self, mute):
        await self.coordinator.command("mute", mute)

    async def async_media_play(self):
        await self.coordinator.command("play")

    async def async_media_pause(self):
        await self.coordinator.command("pause")

    async def async_media_stop(self):
        await self.coordinator.command("stop")

    async def async_play_media(self, media_type, media_id, **kwargs):
        if media_type == "music":
            origin = self.coordinator.config_entry.options.get(ORIGIN)
            if not allowed_stream(origin, media_id):
                raise HomeAssistantError(
                    "Check the Reflow Music Assistant stream origin and select HTTP MP3 output"
                )
            await self.coordinator.command("play_url", media_id)
            return
        if media_type != "favorite" or media_id not in self.coordinator.stations:
            raise HomeAssistantError("Use media type favorite and a station name from Reflow")
        await self.coordinator.command("favorite", self.coordinator.stations[media_id])
