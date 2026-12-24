"""Add the NAS by local IP address."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback

from .streams import ORIGIN, valid_origin
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DOMAIN, Gateway, GatewayError, Incompatible


class ReflowFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return StreamOptions()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                gateway = Gateway(async_get_clientsession(self.hass), user_input[CONF_HOST], user_input[CONF_PORT])
                await self.async_set_unique_id(gateway.base)
                self._abort_if_unique_id_configured()
                await gateway.snapshot()
            except ValueError:
                errors["host"] = "invalid_host"
            except Incompatible:
                errors["base"] = "incompatible"
            except GatewayError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title="Reflow SJ9", data=user_input)
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_PORT, default=8085): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        }), errors=errors)


class StreamOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            origin = user_input.get(ORIGIN, "").strip().removesuffix("/")
            if not origin or valid_origin(origin):
                return self.async_create_entry(title="", data={ORIGIN: origin})
            errors[ORIGIN] = "invalid_origin"
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Optional(ORIGIN, description={
                "suggested_value": self.config_entry.options.get(ORIGIN, "")
            }): str,
        }), errors=errors)
