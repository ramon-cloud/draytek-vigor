"""Sensoren fuer den DrayTek-Router."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfDataRate,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .collector import DraytekData, InterfaceStats
from .coordinator import DraytekCoordinator
from .entity import DraytekEntity


@dataclass(frozen=True, kw_only=True)
class DraytekSensorEntityDescription(SensorEntityDescription):
    """Sensor-Beschreibung mit Zugriffsfunktion auf die Daten."""

    value_fn: Callable[[DraytekData], Any] = lambda _data: None


ROUTER_SENSORS: tuple[DraytekSensorEntityDescription, ...] = (
    DraytekSensorEntityDescription(
        key="uptime",
        translation_key="uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_display_precision=0,
        icon="mdi:timer-outline",
        value_fn=lambda data: data.uptime,
    ),
    DraytekSensorEntityDescription(
        key="model",
        translation_key="model",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:router-network",
        value_fn=lambda data: data.model,
    ),
    DraytekSensorEntityDescription(
        key="firmware",
        translation_key="firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:chip",
        value_fn=lambda data: data.firmware,
    ),
    DraytekSensorEntityDescription(
        key="build_date",
        translation_key="build_date",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:calendar-clock",
        value_fn=lambda data: data.build_date,
    ),
    DraytekSensorEntityDescription(
        key="country",
        translation_key="country",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:map-marker",
        value_fn=lambda data: data.country,
    ),
    DraytekSensorEntityDescription(
        key="memory_usage",
        translation_key="memory_usage",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:memory",
        value_fn=lambda data: data.memory_usage,
    ),
    DraytekSensorEntityDescription(
        key="vpn_tunnels",
        translation_key="vpn_tunnels",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        icon="mdi:vpn",
        value_fn=lambda data: data.vpn_tunnels,
    ),
)


@dataclass(frozen=True, kw_only=True)
class InterfaceSensorDescription:
    """Beschreibung eines Sensors je Router-Interface."""

    key: str
    translation_key: str
    device_class: SensorDeviceClass | None = None
    native_unit_of_measurement: str | None = None
    state_class: SensorStateClass | None = None
    icon: str | None = None
    value_fn: Callable[[InterfaceStats], Any] = lambda _stats: None


INTERFACE_SENSORS: tuple[InterfaceSensorDescription, ...] = (
    InterfaceSensorDescription(
        key="rx_bytes",
        translation_key="interface_rx_bytes",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:download-network-outline",
        value_fn=lambda stats: stats.rx_bytes,
    ),
    InterfaceSensorDescription(
        key="tx_bytes",
        translation_key="interface_tx_bytes",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:upload-network-outline",
        value_fn=lambda stats: stats.tx_bytes,
    ),
    InterfaceSensorDescription(
        key="rx_rate",
        translation_key="interface_rx_rate",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:download",
        value_fn=lambda stats: stats.rx_rate,
    ),
    InterfaceSensorDescription(
        key="tx_rate",
        translation_key="interface_tx_rate",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:upload",
        value_fn=lambda stats: stats.tx_rate,
    ),
    InterfaceSensorDescription(
        key="speed",
        translation_key="interface_speed",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:ethernet",
        value_fn=lambda stats: stats.speed_mbps,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Legt alle Sensoren an und ergaenzt neue Interfaces im Betrieb."""

    coordinator: DraytekCoordinator = entry.runtime_data

    async_add_entities(
        DraytekSensor(coordinator, description) for description in ROUTER_SENSORS
    )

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
        new_entities: list[SensorEntity] = []
        for ifindex in new_indexes:
            stats = coordinator.data.interfaces[ifindex]
            for description in INTERFACE_SENSORS:
                new_entities.append(
                    DraytekInterfaceSensor(coordinator, ifindex, stats.name, description)
                )
        async_add_entities(new_entities)

    _add_interface_sensors()
    entry.async_on_unload(coordinator.async_add_listener(_add_interface_sensors))


class DraytekSensor(DraytekEntity, SensorEntity):
    """Sensor mit festem Bezug auf einen Wert des Routers."""

    entity_description: DraytekSensorEntityDescription

    def __init__(
        self,
        coordinator: DraytekCoordinator,
        description: DraytekSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)


class DraytekInterfaceSensor(DraytekEntity, SensorEntity):
    """Sensor fuer ein einzelnes Interface (z. B. WAN1)."""

    def __init__(
        self,
        coordinator: DraytekCoordinator,
        ifindex: int,
        interface_name: str,
        description: InterfaceSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self._ifindex = ifindex
        self._description = description
        self._attr_unique_id = (
            f"{coordinator.entry.entry_id}_{ifindex}_{description.key}"
        )
        self._attr_translation_key = description.translation_key
        self._attr_translation_placeholders = {"interface": interface_name}
        self._attr_device_class = description.device_class
        self._attr_native_unit_of_measurement = description.native_unit_of_measurement
        self._attr_state_class = description.state_class
        self._attr_icon = description.icon

    @property
    def _stats(self) -> InterfaceStats | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.interfaces.get(self._ifindex)

    @property
    def native_value(self) -> Any:
        stats = self._stats
        if stats is None:
            return None
        return self._description.value_fn(stats)
