"""Sensor platform for Inverclyde Bin Collections."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_POSTCODE, DOMAIN
from .coordinator import InverclydeCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Inverclyde Bin sensors from a config entry."""
    coordinator: InverclydeCoordinator = hass.data[DOMAIN][entry.entry_id]
    postcode = entry.data[CONF_POSTCODE]

    async_add_entities(
        [
            InverclydeBinSensor(
                coordinator=coordinator,
                entry_id=entry.entry_id,
                postcode=postcode,
                collection_key="next",
                name="Next Bin Collection",
                unique_id_suffix="next",
                icon="mdi:trash-can",
            ),
            InverclydeBinSensor(
                coordinator=coordinator,
                entry_id=entry.entry_id,
                postcode=postcode,
                collection_key="following",
                name="Following Bin Collection",
                unique_id_suffix="following",
                icon="mdi:trash-can-outline",
            ),
        ],
        update_before_add=True,
    )


class InverclydeBinSensor(CoordinatorEntity[InverclydeCoordinator], SensorEntity):
    """Sensor representing a single bin collection date."""

    def __init__(
        self,
        coordinator: InverclydeCoordinator,
        entry_id: str,
        postcode: str,
        collection_key: str,
        name: str,
        unique_id_suffix: str,
        icon: str,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._collection_key = collection_key
        self._attr_name = f"Inverclyde Bins {name} ({postcode})"
        self._attr_unique_id = f"{DOMAIN}_{postcode}_{unique_id_suffix}"
        self._attr_icon = icon
        self._postcode = postcode

    @property
    def native_value(self) -> str | None:
        """Return the collection date as the sensor state."""
        if self.coordinator.data is None:
            return None
        collection = self.coordinator.data.get(self._collection_key, {})
        return collection.get("date")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional attributes."""
        if self.coordinator.data is None:
            return {}

        collection = self.coordinator.data.get(self._collection_key, {})
        return {
            "bin_types": collection.get("bin_types"),
            "description": collection.get("description"),
            "uplift_day": self.coordinator.data.get("uplift_day"),
            "postcode": self._postcode,
        }

    @property
    def device_info(self) -> dict[str, Any]:
        """Return device information to group the two sensors together."""
        return {
            "identifiers": {(DOMAIN, self._postcode)},
            "name": f"Inverclyde Bin Collections ({self._postcode})",
            "manufacturer": "Inverclyde Council",
            "model": "Waste Collection Service",
            "entry_type": "service",
        }
