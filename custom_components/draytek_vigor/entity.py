"""Gemeinsame Basisklasse aller Entitaeten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import DraytekCoordinator


class DraytekEntity(CoordinatorEntity[DraytekCoordinator]):
    """Entitaet mit Geraeteeintrag fuer den Router."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DraytekCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.entry
        data = coordinator.data
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer=MANUFACTURER,
            model=data.model if data else None,
            name=entry.title,
            serial_number=data.lan_mac if data else None,
            sw_version=data.firmware if data else None,
            configuration_url=f"http://{coordinator.host}",
        )
