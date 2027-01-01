"""Monitor camera results without persisting biometric details as attributes."""

from typing import ClassVar

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import callback


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([LastResult(), Duration()])


class LastResult(SensorEntity):
    _attr_name = "Voluspa last camera result"
    _attr_unique_id = "voluspa_last_result"
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = ["recognized", "unknown", "no_face", "failed"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _last_created = 0

    async def async_added_to_hass(self):
        self.async_on_remove(
            self.hass.bus.async_listen("voluspa_result", self._receive)
        )

    @callback
    def _receive(self, event):
        data = event.data
        created = data.get("created")
        if (
            not str(data.get("source")).startswith("camera.")
            or data.get("test")
            or not isinstance(created, (int, float))
            or created <= self._last_created
            or data.get("status") not in ("failed", "completed")
        ):
            return
        self._last_created = created
        self._attr_native_value = self.value(data)
        self.async_write_ha_state()

    def value(self, data):
        if data["status"] == "failed":
            return "failed"
        faces = data.get("faces") or []
        if not faces:
            return "no_face"
        return (
            "recognized"
            if any(f.get("name") for f in faces if isinstance(f, dict))
            else "unknown"
        )


class Duration(LastResult):
    _attr_name = "Voluspa last camera duration"
    _attr_unique_id = "voluspa_last_duration"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_options = None
    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS

    def value(self, data):
        return data.get("elapsed_ms", data.get("duration_ms"))
