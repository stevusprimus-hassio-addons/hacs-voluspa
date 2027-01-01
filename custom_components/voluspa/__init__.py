"""Native Home Assistant actions for Voluspa."""

import logging
import uuid
from datetime import timedelta

import probatio as vol
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_set_service_schema
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import DOMAIN, Client, Unauthorized, Unavailable

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR]
REQUEST = vol.Optional("request_id")
ID = vol.All(str, vol.Match(r"^[A-Za-z0-9_.:-]{1,128}\Z"))
CAMERA = vol.All(str, vol.Match(r"^camera\.[a-z0-9_]+\Z"))
PROFILE = vol.All(str, vol.Match(r"^[a-z][a-z0-9_-]{0,47}\Z"))
TIMING = {"initial_delay": 0, "interval": 1, "max_attempts": 1}


def validate_session(data):
    if ("profile" in data) == ("camera" in data):
        raise vol.Invalid("Choose either a profile or a camera")
    if "profile" in data and TIMING.keys() & data.keys():
        raise vol.Invalid("Edit timing in the saved profile")
    return data


SESSION = vol.Schema(
    vol.All(
        {
            REQUEST: ID,
            vol.Optional("profile"): PROFILE,
            vol.Optional("camera"): CAMERA,
            **{
                vol.Optional(k): vol.All(vol.Coerce(int), vol.Range(min=v, max=60))
                for k, v in TIMING.items()
            },
        },
        validate_session,
    )
)


@callback
def describe_session(hass, profiles):
    fields = {
        "profile": {
            "name": "Saved profile",
            "description": "Use a profile ID or choose a camera below.",
            "selector": {
                "select": {
                    "options": profiles,
                    "custom_value": True,
                    "mode": "dropdown",
                }
            }
            if profiles
            else {"text": {}},
        },
        "camera": {"name": "Camera", "selector": {"entity": {"domain": "camera"}}},
    }
    for key, minimum in TIMING.items():
        fields[key] = {
            "name": key.replace("_", " ").capitalize(),
            "advanced": True,
            "description": "Only for a camera without a saved profile.",
            "selector": {
                "number": {
                    "min": minimum,
                    "max": 60,
                    "step": 1,
                    "mode": "box",
                    **({} if key == "max_attempts" else {"unit_of_measurement": "s"}),
                }
            },
        }
    fields["request_id"] = {
        "name": "Request ID",
        "advanced": True,
        "selector": {"text": {}},
    }
    async_set_service_schema(
        hass,
        DOMAIN,
        "start_session",
        {
            "name": "Start session",
            "description": "Capture until recognized or keep the best unknown frame.",
            "fields": fields,
        },
    )


async def async_setup(hass, config):
    async def handle(call):
        entry = next(
            (
                e
                for e in hass.config_entries.async_entries(DOMAIN)
                if e.state.value == "loaded"
            ),
            None,
        )
        if entry is None:
            raise ServiceValidationError("Set up Voluspa first")
        client = entry.runtime_data.client
        data = dict(call.data)
        if call.service == "get_result":
            return await client.request("GET", "events/" + data["event_id"])
        data.setdefault("request_id", uuid.uuid4().hex)
        if call.service == "recognize":
            return await client.request("POST", "recognize", params=data)
        return await client.request("POST", "sessions", json=data)

    for name, schema, response in (
        ("start_session", SESSION, SupportsResponse.OPTIONAL),
        (
            "recognize",
            vol.Schema({vol.Required("camera"): CAMERA, REQUEST: ID}),
            SupportsResponse.OPTIONAL,
        ),
        (
            "get_result",
            vol.Schema(
                {vol.Required("event_id"): vol.All(str, vol.Match(r"^[a-f0-9]{32}\Z"))}
            ),
            SupportsResponse.ONLY,
        ),
    ):
        hass.services.async_register(
            DOMAIN, name, handle, schema=schema, supports_response=response
        )
    return True


class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass,
            logging.getLogger(__name__),
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(seconds=60),
        )
        self.client = Client(
            async_get_clientsession(hass), entry.data["url"], entry.data["api_key"]
        )

    async def _async_update_data(self):
        try:
            info = await self.client.capabilities()
        except Unauthorized as err:
            raise ConfigEntryAuthFailed from err
        except Unavailable as err:
            raise UpdateFailed(str(err)) from err
        if not self.data or self.data["profiles"] != info["profiles"]:
            describe_session(self.hass, info["profiles"])
        return info


async def async_setup_entry(hass, entry):
    entry.runtime_data = coordinator = Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        describe_session(hass, [])
    return unloaded
