"""Einrichtung der DrayTek-Vigor-Integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant

from .collector import DraytekCollector
from .const import (
    CONF_COMMUNITY,
    CONF_INTERFACE_FILTER,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    DEFAULT_COMMUNITY,
    DEFAULT_INTERFACE_FILTER,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import DraytekCoordinator
from .snmp import SnmpClient

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.UPDATE,
]


def scan_interval(entry: ConfigEntry) -> int:
    """Abfrageintervall aus den Optionen, auf sinnvolle Grenzen begrenzt."""

    try:
        value = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
    except (TypeError, ValueError):
        value = DEFAULT_SCAN_INTERVAL
    return max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, value))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Legt Koordinator und Entitaeten fuer einen Router an."""

    client = SnmpClient(
        entry.data[CONF_HOST],
        entry.data.get(CONF_COMMUNITY, DEFAULT_COMMUNITY),
        entry.data.get(CONF_PORT, DEFAULT_PORT),
    )
    collector = DraytekCollector(
        client,
        entry.options.get(CONF_INTERFACE_FILTER, DEFAULT_INTERFACE_FILTER),
    )
    coordinator = DraytekCoordinator(hass, entry, collector, scan_interval(entry))
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Laedt die Integration neu, wenn Optionen geaendert wurden."""

    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Entlaedt die Plattformen."""

    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
