"""Abholung und Aufbereitung der SNMP-Daten eines DrayTek-Routers.

Dieses Modul haengt bewusst nicht an Home Assistant, damit es sich separat
testen laesst (siehe tests/).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from .const import (
    DEFAULT_INTERFACE_FILTER,
    DRAYTEK_SCALARS,
    OID_COUNTRY_CODE,
    OID_FW_BUILD_DATE,
    OID_IF_DESCR,
    OID_IF_HC_IN_OCTETS,
    OID_IF_HC_OUT_OCTETS,
    OID_IF_HIGH_SPEED,
    OID_IF_IN_OCTETS,
    OID_IF_NAME,
    OID_IF_OPER_STATUS,
    OID_IF_OUT_OCTETS,
    OID_IF_SPEED,
    OID_LAN_MAC,
    OID_MEMORY_USAGE,
    OID_ROUTER_MODEL,
    OID_ROUTER_REVISION,
    OID_SYS_DESCR,
    OID_SYS_LOCATION,
    OID_SYS_NAME,
    OID_SYS_UPTIME,
    OID_VPN_CONNECTED_TUNNELS,
)
from .snmp import SnmpClient

_LOGGER = logging.getLogger(__name__)

OPER_STATUS_UP = 1


@dataclass(slots=True)
class InterfaceStats:
    """Zustand und Zaehler eines Router-Interfaces."""

    ifindex: int
    name: str
    oper_status: int = 0
    speed_mbps: float | None = None
    rx_bytes: int | None = None
    tx_bytes: int | None = None
    rx_rate: float | None = None
    tx_rate: float | None = None
    counter_bits: int = 32

    @property
    def is_up(self) -> bool:
        return self.oper_status == OPER_STATUS_UP


@dataclass(slots=True)
class DraytekData:
    """Ein kompletter Abfragezyklus."""

    name: str | None = None
    model: str | None = None
    firmware: str | None = None
    build_date: str | None = None
    location: str | None = None
    uptime: int | None = None
    memory_usage: float | None = None
    lan_mac: str | None = None
    country: str | None = None
    vpn_tunnels: int | None = None
    interfaces: dict[int, InterfaceStats] = field(default_factory=dict)


def _suffix(oid: str) -> int | None:
    try:
        return int(oid.rsplit(".", 1)[1])
    except (IndexError, ValueError):
        return None


def _int_map(rows: list[tuple[str, Any]]) -> dict[int, int]:
    result: dict[int, int] = {}
    for oid, value in rows:
        index = _suffix(oid)
        if index is None or value is None:
            continue
        try:
            result[index] = int(value)
        except (TypeError, ValueError):
            continue
    return result


def _str_map(rows: list[tuple[str, Any]]) -> dict[int, str]:
    result: dict[int, str] = {}
    for oid, value in rows:
        index = _suffix(oid)
        if index is None or value is None:
            continue
        if isinstance(value, bytes):
            try:
                text = value.decode("utf-8", "replace")
            except Exception:  # pragma: no cover - defensiv
                text = value.hex()
        else:
            text = str(value)
        text = text.replace("\x00", "").strip()
        if text:
            result[index] = text
    return result


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    else:
        text = str(value)
    text = text.replace("\x00", "").strip()
    return text or None


def _pick(values: dict[str, Any], base_oid: str) -> Any:
    """Liest einen Skalar sowohl mit ``.0`` als auch ohne Instanz-Suffix."""

    value = values.get(f"{base_oid}.0")
    if value is None:
        value = values.get(base_oid)
    return value


def _format_mac(value: Any) -> str | None:
    if isinstance(value, bytes):
        if len(value) == 6:
            return ":".join(f"{byte:02x}" for byte in value)
        return None
    text = _clean(value)
    if text and len(text) == 12 and all(char in "0123456789abcdefABCDEF" for char in text):
        text = text.lower()
        return ":".join(text[index : index + 2] for index in range(0, 12, 2))
    return text


def _drop_idle(
    interfaces: dict[int, InterfaceStats],
) -> dict[int, InterfaceStats]:
    """Blendet Interfaces aus, die down sind und noch nie Traffic hatten.

    Ein WAN, das erst spaeter als Failover hochkommt, wird damit automatisch
    nachgezogen, statt von Anfang an leere Entitaeten anzulegen.
    """

    active = {
        ifindex: stats
        for ifindex, stats in interfaces.items()
        if stats.is_up or (stats.rx_bytes or 0) > 0 or (stats.tx_bytes or 0) > 0
    }
    return active or interfaces


def _rate(previous: int, current: int, elapsed: float) -> float | None:
    """Berechnet Mbit/s; bei Zaehlerueberlauf (current < previous) None."""

    if elapsed <= 0 or current < previous:
        return None
    return round((current - previous) * 8 / elapsed / 1_000_000, 3)


class DraytekCollector:
    """Fragt einen Router ab und berechnet daraus ein :class:`DraytekData`."""

    def __init__(
        self,
        client: SnmpClient,
        interface_filter: str = DEFAULT_INTERFACE_FILTER,
    ) -> None:
        self._client = client
        self._filter = (interface_filter or "").strip()
        self._previous: dict[int, tuple[float, int, int]] = {}
        self._filter_warned = False

    async def async_collect(self) -> DraytekData:
        system = await self._client.get(
            [OID_SYS_DESCR, OID_SYS_UPTIME, OID_SYS_NAME, OID_SYS_LOCATION]
        )

        draytek_oids: list[str] = []
        for base_oid in (*DRAYTEK_SCALARS, OID_VPN_CONNECTED_TUNNELS):
            draytek_oids.extend((f"{base_oid}.0", base_oid))
        draytek = await self._client.get(draytek_oids)

        data = DraytekData(
            name=_clean(system.get(OID_SYS_NAME)),
            location=_clean(system.get(OID_SYS_LOCATION)),
            model=_clean(_pick(draytek, OID_ROUTER_MODEL)),
            firmware=_clean(_pick(draytek, OID_ROUTER_REVISION)),
            build_date=_clean(_pick(draytek, OID_FW_BUILD_DATE)),
            lan_mac=_format_mac(_pick(draytek, OID_LAN_MAC)),
            country=_clean(_pick(draytek, OID_COUNTRY_CODE)),
        )

        uptime = system.get(OID_SYS_UPTIME)
        if isinstance(uptime, (int, float)):
            data.uptime = int(uptime // 100)

        memory = _pick(draytek, OID_MEMORY_USAGE)
        if isinstance(memory, (int, float)):
            data.memory_usage = float(memory)

        tunnels = _pick(draytek, OID_VPN_CONNECTED_TUNNELS)
        if isinstance(tunnels, (int, float)):
            data.vpn_tunnels = int(tunnels)
        elif (data.model or "").lower().startswith("vigor"):
            # Die DrayTek-MIB liefert die Tunnel-OID nur, wenn ein Tunnel
            # besteht; auf einem Vigor bedeutet "nicht vorhanden" also 0.
            data.vpn_tunnels = 0

        if data.model is None:
            sys_descr = _clean(system.get(OID_SYS_DESCR))
            if sys_descr:
                data.model = sys_descr.split(",")[0].strip() or None

        interfaces = await self._async_read_interfaces()
        data.interfaces = self._select_interfaces(interfaces)
        return data

    async def _async_read_interfaces(self) -> dict[int, InterfaceStats]:
        name_map = _str_map(await self._client.walk(OID_IF_NAME))
        if not name_map:
            # Aeltere Firmware liefert die ifXTable nicht; dann ifDescr nutzen.
            name_map = _str_map(await self._client.walk(OID_IF_DESCR))

        oper_map = _int_map(await self._client.walk(OID_IF_OPER_STATUS))

        high_speed = _int_map(await self._client.walk(OID_IF_HIGH_SPEED))
        speed_bits: dict[int, int] = {}
        if not high_speed:
            speed_bits = _int_map(await self._client.walk(OID_IF_SPEED))

        hc_in = _int_map(await self._client.walk(OID_IF_HC_IN_OCTETS))
        hc_out = _int_map(await self._client.walk(OID_IF_HC_OUT_OCTETS))
        counter_bits = 64
        if not hc_in or not hc_out:
            counter_bits = 32
            hc_in = _int_map(await self._client.walk(OID_IF_IN_OCTETS))
            hc_out = _int_map(await self._client.walk(OID_IF_OUT_OCTETS))

        now = time.monotonic()
        interfaces: dict[int, InterfaceStats] = {}
        for ifindex, name in name_map.items():
            stats = InterfaceStats(
                ifindex=ifindex,
                name=name or f"if{ifindex}",
                oper_status=oper_map.get(ifindex, 0),
                counter_bits=counter_bits,
            )
            if high_speed.get(ifindex) is not None:
                stats.speed_mbps = float(high_speed[ifindex])
            elif speed_bits.get(ifindex) is not None:
                stats.speed_mbps = round(speed_bits[ifindex] / 1_000_000, 3)

            stats.rx_bytes = hc_in.get(ifindex)
            stats.tx_bytes = hc_out.get(ifindex)

            previous = self._previous.get(ifindex)
            if (
                previous is not None
                and stats.rx_bytes is not None
                and stats.tx_bytes is not None
            ):
                elapsed = now - previous[0]
                if elapsed >= 1.0:
                    stats.rx_rate = _rate(previous[1], stats.rx_bytes, elapsed)
                    stats.tx_rate = _rate(previous[2], stats.tx_bytes, elapsed)

            interfaces[ifindex] = stats

        self._previous = {
            ifindex: (now, stats.rx_bytes, stats.tx_bytes)
            for ifindex, stats in interfaces.items()
            if stats.rx_bytes is not None and stats.tx_bytes is not None
        }
        return interfaces

    def _select_interfaces(
        self, interfaces: dict[int, InterfaceStats]
    ) -> dict[int, InterfaceStats]:
        if not self._filter:
            return interfaces

        needle = self._filter.lower()
        selected = {
            ifindex: stats
            for ifindex, stats in interfaces.items()
            if needle in stats.name.lower()
        }
        if selected:
            return _drop_idle(selected)

        fallback = {
            ifindex: stats
            for ifindex, stats in interfaces.items()
            if not stats.name.lower().startswith("lo")
        }
        if fallback and not self._filter_warned:
            self._filter_warned = True
            _LOGGER.warning(
                "Kein Interface passt auf den Filter '%s'; es werden alle "
                "Interfaces ausser Loopback angezeigt",
                self._filter,
            )
        return fallback
