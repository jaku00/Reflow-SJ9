"""Tone settings use the same zero-centered scale as Reflow."""
from homeassistant.components.number import NumberEntity
from .coordinator import ReflowEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Tone(entry.runtime_data, "bass", "bass", 6),
                        Tone(entry.runtime_data, "treble", "treble", 6),
                        Tone(entry.runtime_data, "balance", "lrbal", 20)])


class Tone(ReflowEntity, NumberEntity):
    _attr_native_step = 1

    def __init__(self, coordinator, action, field, center):
        super().__init__(coordinator, action, action.title())
        self.action = action
        self.field = field
        self._attr_native_max_value = center
        self._attr_native_min_value = -center

    @property
    def available(self):
        return super().available and self.field in self.speaker["eq"]

    @property
    def native_value(self):
        value = self.speaker["eq"].get(self.field)
        return None if value is None else value - self.native_max_value

    async def async_set_native_value(self, value):
        await self.coordinator.command(self.action, round(value) + self.native_max_value)
