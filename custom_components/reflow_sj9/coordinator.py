"""One shared poller, independent of the number of enabled entities."""
import asyncio
from datetime import timedelta
import logging

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator, UpdateFailed

from .api import DOMAIN, Gateway, GatewayError


class ReflowCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, logging.getLogger(__name__), name=DOMAIN, config_entry=entry,
                         update_interval=timedelta(seconds=10), always_update=False)
        self.gateway = Gateway(async_get_clientsession(hass), entry.data["host"], entry.data["port"])
        self.key = entry.entry_id
        self.last_station = None
        self.lock = asyncio.Lock()

    async def _async_update_data(self):
        try:
            return await self.gateway.snapshot()
        except GatewayError as exc:
            raise UpdateFailed(str(exc)) from exc

    @property
    def stations(self):
        # Keep duplicate display names distinct without exposing stream URLs.
        rows = self.data["favorites"]
        choices = {}
        for ident, row in rows.items():
            label = row["name"]
            if label in choices:
                label = f"{label} [{ident}]"
            while label in choices:
                label += "*"
            choices[label] = ident
        return choices

    async def command(self, action, value=None):
        async with self.lock:
            speaker = self.data["speaker"]
            if not self.last_update_success or not speaker["online"]:
                raise HomeAssistantError("SJ9 is offline")
            try:
                if action == "favorite":
                    cached = self.data["favorites"].get(value)
                    current = (await self.gateway.favorites()).get(value)
                    if not cached or current != cached:
                        raise HomeAssistantError("Favorite changed. Wait for the next refresh and select it again.")
                    if not self.data["info"].get("relay_enabled"):
                        raise HomeAssistantError("Enable the relay in Reflow to play shared favorites")
                    await self.gateway.send(speaker["id"], "play_relay", current["url"])
                    self.last_station = (value, current["revision"])
                else:
                    await self.gateway.send(speaker["id"], action, value)
                    if action in ("stop", "function", "play_url"):
                        self.last_station = None
            except GatewayError as exc:
                raise HomeAssistantError(str(exc)) from exc
        await self.async_refresh()


class ReflowEntity(CoordinatorEntity):
    _attr_has_entity_name = True
    needs_speaker = True

    def __init__(self, coordinator, key, name):
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.key}_{key}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.key)}, name="Reflow SJ9",
            manufacturer="LG", model="SJ9", configuration_url=coordinator.gateway.base,
        )

    @property
    def speaker(self):
        return self.coordinator.data["speaker"]

    @property
    def available(self):
        return super().available and (not self.needs_speaker or self.speaker["online"])

    def choices(self, key):
        labels = self.coordinator.data["meta"][key]
        return {labels[str(code)]: code for code in self.speaker.get(key, []) if str(code) in labels}

    def current(self, key):
        code = self.speaker["function"] if key == "functions" else self.speaker["eq"].get("currenteq")
        return self.coordinator.data["meta"][key].get(str(code))

    async def choose(self, key, label):
        options = self.choices(key)
        if label not in options:
            raise HomeAssistantError("Option unavailable")
        await self.coordinator.command("function" if key == "functions" else "eq_preset", options[label])
