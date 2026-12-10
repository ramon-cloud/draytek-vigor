"""Import- und Strukturtest der Home-Assistant-Schicht.

Laeuft in einem Container mit installiertem Home Assistant, das
Integrationsverzeichnis liegt unter /config/custom_components.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, "/config")

from homeassistant.const import __version__ as ha_version  # noqa: E402

BASE = Path("/config/custom_components/draytek_vigor")

print("Home Assistant", ha_version, "Python", sys.version.split()[0])

import custom_components.draytek_vigor as integration  # noqa: E402,F401
from custom_components.draytek_vigor import (  # noqa: E402
    binary_sensor,
    collector,
    config_flow,
    coordinator,
    entity,
    sensor,
)

print("Modulimport: OK")

manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
for key in ("domain", "name", "version", "config_flow", "iot_class", "requirements"):
    assert key in manifest, f"manifest.json: {key} fehlt"
assert manifest["domain"] == "draytek_vigor"
print("Manifest:", manifest["name"], manifest["version"])

strings = json.loads((BASE / "strings.json").read_text(encoding="utf-8"))


def _shape(node):
    if isinstance(node, dict):
        return {key: _shape(value) for key, value in node.items()}
    return type(node).__name__


for lang in ("de", "en"):
    translated = json.loads(
        (BASE / "translations" / f"{lang}.json").read_text(encoding="utf-8")
    )
    assert _shape(translated) == _shape(strings), (
        f"translations/{lang}.json hat eine andere Struktur als strings.json"
    )
print("Uebersetzungen: OK (de, en strukturgleich)")

sensor_keys = {desc.translation_key for desc in sensor.ROUTER_SENSORS}
sensor_keys |= {desc.translation_key for desc in sensor.INTERFACE_SENSORS}
declared = set(strings["entity"]["sensor"])
assert sensor_keys == declared, f"Sensor-Keys: {sensor_keys ^ declared}"
assert "interface_link" in strings["entity"]["binary_sensor"]
print("Entity-Translation-Keys: OK")

assert callable(integration.async_setup_entry)
assert callable(integration.async_unload_entry)
assert config_flow.DraytekConfigFlow.VERSION == 1
assert config_flow.DraytekConfigFlow.async_get_options_flow(None) is not None
print("Abstrakte Klassen instanziierbar: OK")

# Collector-Hilfsfunktionen
assert collector._rate(100, 200, 0.5) == round(100 * 8 / 0.5 / 1_000_000, 3)
assert collector._rate(200, 100, 1.0) is None
assert collector._clean(" Vigor2962 \x00") == "Vigor2962"
assert collector._format_mac(b"\x2c\x21\x31\x00\x01\x02") == "2c:21:31:00:01:02"
print("Collector-Hilfsfunktionen: OK")

# Entity-Klassen erben korrekt
from homeassistant.components.sensor import SensorEntity  # noqa: E402
from homeassistant.components.binary_sensor import BinarySensorEntity  # noqa: E402

assert issubclass(sensor.DraytekSensor, SensorEntity)
assert issubclass(sensor.DraytekInterfaceSensor, SensorEntity)
assert issubclass(binary_sensor.DraytekInterfaceLinkSensor, BinarySensorEntity)
assert issubclass(coordinator.DraytekCoordinator, __import__(
    "homeassistant.helpers.update_coordinator", fromlist=["DataUpdateCoordinator"]
).DataUpdateCoordinator)
print("Klassenhierarchie: OK")

print("Alle HA-Tests bestanden")
