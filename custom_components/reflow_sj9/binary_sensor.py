"""Distinguish speaker offline from gateway unavailable."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from .coordinator import ReflowEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Online(entry.runtime_data, "online", "Online")])


class Online(ReflowEntity, BinarySensorEntity):
    needs_speaker = False
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self):
        return self.speaker["online"]
