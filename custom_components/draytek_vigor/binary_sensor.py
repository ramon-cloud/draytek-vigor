"""Binaere Sensoren fuer den DrayTek-Router."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DraytekCoordinator
from .entity import DraytekEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Legt je Interface einen Verbindungs-Sensor an."""

    coordinator: DraytekCoordinator = entry.runtime_data
    known: set[int] = set()

    def _add_interface_sensors() -> None:
        if coordinator.data is None:
            return
        new_indexes = [
            ifindex
            for ifindex in coordinator.data.interfaces
            if ifindex not in known
        ]
        if not new_indexes:
            return
        known.update(new_indexes)
        async_add_entities(
            DraytekInterfaceLinkSensor(
                coordinator, ifindex, coordinator.data.interfaces[ifindex].name
            )
            for ifindex in new_indexes
        )

    _add_interface_sensors()
    entry.async_on_unload(coordinator.async_add_listener(_add_interface_sensors))


class DraytekInterfaceLinkSensor(DraytekEntity, BinarySensorEntity):
    """Zeigt, ob das Interface laut Router betriebsbereit ist."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "interface_link"

    def __init__(
        self,
        coordinator: DraytekCoordinator,
        ifindex: int,
        interface_name: str,
    ) -> None:
        super().__init__(coordinator)
        self._ifindex = ifindex
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{ifindex}_link"
        self._attr_translation_placeholders = {"interface": interface_name}

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        stats = self.coordinator.data.interfaces.get(self._ifindex)
        if stats is None:
            return None
        return stats.is_up
