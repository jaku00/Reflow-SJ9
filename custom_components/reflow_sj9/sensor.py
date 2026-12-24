"""Gateway and radio diagnostics."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from .coordinator import ReflowEntity


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([Version(c, "version", "Gateway version"), Radio(c, "radio", "Radio status")])


class Version(ReflowEntity, SensorEntity):
    needs_speaker = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        return self.coordinator.data["info"]["version"]


class Radio(ReflowEntity, SensorEntity):
    needs_speaker = False
    _attr_icon = "mdi:radio-tower"

    @property
    def native_value(self):
        info = self.coordinator.data["info"]
        relay = info.get("relay", {})
        if not info.get("relay_enabled"):
            return "disabled"
        if relay.get("error"):
            return "retrying" if relay.get("active") else "error"
        if not relay.get("active"):
            return "idle"
        return self.speaker["play"].get("state", "starting")
