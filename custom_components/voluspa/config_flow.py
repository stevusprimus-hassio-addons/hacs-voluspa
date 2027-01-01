"""One Voluspa server per Home Assistant instance."""

import probatio as vol
from homeassistant.config_entries import ConfigFlow
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from yarl import URL

from .client import DOMAIN, Client, Unauthorized


def suggested_url(hass):
    if "hassio" in hass.config.components:
        from homeassistant.components.hassio import hostname_from_addon_slug
        from homeassistant.components.hassio.coordinator import get_addons_list
        from homeassistant.components.hassio.exceptions import HassioNotReadyError

        try:
            slugs = [
                a["slug"]
                for a in get_addons_list(hass)
                if a["slug"].endswith("_voluspa") and a["name"] == "Voluspa"
            ]
            if len(slugs) == 1:
                return f"http://{hostname_from_addon_slug(slugs[0])}:8787"
        except HassioNotReadyError:
            pass
    return ""


class VoluspaFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return await self._form("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._form("reconfigure", user_input)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._form("reauth_confirm", user_input)

    async def _form(self, step, data):
        entry = None
        if step == "user":
            self._async_abort_entries_match()
        elif step == "reconfigure":
            entry = self._get_reconfigure_entry()
        else:
            entry = self._get_reauth_entry()
        address = entry.data["url"] if entry else suggested_url(self.hass)
        errors = {}
        if data:
            address = data["url"].strip()
            key = data["api_key"].strip()
            try:
                url = URL(address)
                if (
                    url.scheme not in ("http", "https")
                    or not url.host
                    or not url.port
                    or url.user is not None
                    or url.password is not None
                    or url.path != "/"
                    or url.query_string
                    or url.fragment
                ):
                    raise ValueError
                address = str(url.origin())
                if not key.isascii() or not key.isprintable() or len(key) < 24:
                    raise Unauthorized
                await Client(
                    async_get_clientsession(self.hass), address, key
                ).capabilities()
            except ValueError:
                errors["url"] = "invalid_url"
            except Unauthorized:
                errors["api_key"] = "invalid_auth"
            except HomeAssistantError:
                errors["base"] = "cannot_connect"
            else:
                settings = {"url": address, "api_key": key}
                if entry:
                    return self.async_update_reload_and_abort(
                        entry, data_updates=settings
                    )
                return self.async_create_entry(title="Voluspa", data=settings)
        return self.async_show_form(
            step_id=step,
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required("url", default=address): str,
                    vol.Required("api_key"): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
        )
