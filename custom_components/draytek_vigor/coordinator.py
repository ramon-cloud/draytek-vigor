"""Datenabfrage fuer die DrayTek-Vigor-Integration."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .collector import DraytekCollector, DraytekData
from .snmp import SnmpError, SnmpTimeoutError

_LOGGER = logging.getLogger(__name__)


class DraytekCoordinator(DataUpdateCoordinator[DraytekData]):
    """Fragt alle Sensordaten in einem Zyklus ab."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        collector: DraytekCollector,
        scan_interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=entry.title,
            update_interval=timedelta(seconds=scan_interval),
        )
        self.entry = entry
        self.collector = collector
        self.host: str = entry.data[CONF_HOST]

    async def _async_update_data(self) -> DraytekData:
        try:
            return await self.collector.async_collect()
        except SnmpTimeoutError as err:
            raise UpdateFailed(
                f"Der Router {self.host} antwortet nicht auf SNMP"
            ) from err
        except SnmpError as err:
            raise UpdateFailed(f"SNMP-Fehler bei {self.host}: {err}") from err
