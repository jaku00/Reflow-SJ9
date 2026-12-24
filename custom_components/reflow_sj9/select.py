"""Use the gateway station list, input list and EQ presets."""
from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import HomeAssistantError

from .coordinator import ReflowEntity


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([Station(c, "station", "Radio station"),
                        Setting(c, "functions", "Input"), Setting(c, "eq_presets", "Sound mode")])


class Station(ReflowEntity, SelectEntity):
    _attr_icon = "mdi:radio"

    @property
    def available(self):
        return super().available and bool(self.options) and bool(self.coordinator.data["info"].get("relay_enabled"))

    @property
    def options(self):
        return list(self.coordinator.stations)

    @property
    def current_option(self):
        # Reflow does not identify a station started by another controller.
        if self.coordinator.data["info"].get("relay", {}).get("active"):
            for name, ident in self.coordinator.stations.items():
                revision = self.coordinator.data["favorites"][ident]["revision"]
                if self.coordinator.last_station == (ident, revision):
                    return name
        return None

    async def async_select_option(self, option):
        if option not in self.coordinator.stations:
            raise HomeAssistantError("Station unavailable")
        await self.coordinator.command("favorite", self.coordinator.stations[option])
        self.async_write_ha_state()


class Setting(ReflowEntity, SelectEntity):
    def __init__(self, coordinator, key, name):
        super().__init__(coordinator, key, name)
        self.key = key

    @property
    def options(self):
        return list(self.choices(self.key))

    @property
    def available(self):
        return super().available and bool(self.options)

    @property
    def current_option(self):
        value = self.current(self.key)
        return value if value in self.options else None

    async def async_select_option(self, option):
        await self.choose(self.key, option)
