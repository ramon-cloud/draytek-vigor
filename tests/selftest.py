"""Selbsttest ohne Home Assistant.

Prueft den BER-Kodec und fragt optional einen echten SNMP-Agenten ab.

Aufruf:
    python3 tests/selftest.py                     # nur Kodec-Tests
    SNMP_HOST=127.0.0.1 SNMP_PORT=1161 \
        python3 tests/selftest.py --live          # zusaetzlich echter Agent
"""

from __future__ import annotations

import asyncio
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Das Integrationspaket einzeln laden, damit __init__.py (Home Assistant)
# nicht ausgefuehrt wird.
_package = types.ModuleType("draytek_vigor")
_package.__path__ = [str(ROOT / "custom_components" / "draytek_vigor")]
sys.modules["draytek_vigor"] = _package

from draytek_vigor import snmp  # noqa: E402
from draytek_vigor.collector import DraytekCollector  # noqa: E402


def _response(request_id: int, varbinds, error_status: int = 0) -> bytes:
    inner = b""
    for oid, tag, body in varbinds:
        inner += snmp._tlv(
            snmp._TAG_SEQUENCE, snmp._encode_oid(oid) + snmp._tlv(tag, body)
        )
    pdu = snmp._tlv(
        0xA2,
        snmp._encode_integer(request_id)
        + snmp._encode_integer(error_status)
        + snmp._encode_integer(0)
        + snmp._tlv(snmp._TAG_SEQUENCE, inner),
    )
    return snmp._tlv(
        snmp._TAG_SEQUENCE,
        snmp._encode_integer(1) + snmp._tlv(snmp._TAG_OCTET_STRING, b"public") + pdu,
    )


def test_codec() -> None:
    for oid in ("1.3.6.1.2.1.1.3.0", "1.3.6.1.4.1.7367.3.1.0", "1.3.6.1.2.1.31.1.1.1.6.4"):
        encoded = snmp._encode_oid(oid)
        tag, body, _ = snmp._read_tlv(encoded, 0)
        assert tag == snmp._TAG_OBJECT_ID
        assert snmp._decode_oid(body) == oid, oid

    for value in (0, 1, 5, 127, 128, 300, 2147483647):
        encoded = snmp._encode_integer(value)
        tag, body, _ = snmp._read_tlv(encoded, 0)
        assert snmp._decode_value(tag, body) == value, value

    # Antwort mit Integer, String, Counter32, TimeTicks und fehlendem Objekt
    payload = _response(
        4711,
        [
            ("1.3.6.1.2.1.1.5.0", snmp._TAG_OCTET_STRING, b"Vigor2962-Test"),
            ("1.3.6.1.2.1.1.3.0", snmp._TAG_TIMETICKS, (123456).to_bytes(4, "big")),
            ("1.3.6.1.2.1.2.2.1.10.4", snmp._TAG_COUNTER32, (4000000000).to_bytes(4, "big")),
            ("1.3.6.1.4.1.7367.3.1.0", snmp._TAG_NO_SUCH_OBJECT, b""),
        ],
    )
    request_id, error_status, varbinds = snmp.parse_response(payload)
    assert request_id == 4711
    assert error_status == 0
    values = {vb.oid: vb.value for vb in varbinds}
    assert values["1.3.6.1.2.1.1.5.0"] == "Vigor2962-Test"
    assert values["1.3.6.1.2.1.1.3.0"] == 123456
    assert values["1.3.6.1.2.1.2.2.1.10.4"] == 4000000000
    assert values["1.3.6.1.4.1.7367.3.1.0"] is None

    message, request_id = snmp.SnmpClient("127.0.0.1")._build_message(
        snmp._PDU_GET, ["1.3.6.1.2.1.1.1.0"]
    )
    assert request_id > 0
    # Die Nachricht muss sich wieder dekodieren lassen (nur PDU-Typ pruefen).
    _, body, _ = snmp._read_tlv(message, 0)
    index = 0
    for _ in range(2):
        _, _, index = snmp._read_tlv(body, index)
    assert body[index] == 0xA0

    print("Kodec-Tests: OK")


async def test_live() -> None:
    host = os.environ.get("SNMP_HOST", "127.0.0.1")
    port = int(os.environ.get("SNMP_PORT", "1161"))
    client = snmp.SnmpClient(host, os.environ.get("SNMP_COMMUNITY", "public"), port, timeout=3.0, retries=1)

    system = await client.get(["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.3.0"])
    assert system.get("1.3.6.1.2.1.1.1.0"), system
    print("sysDescr:", system["1.3.6.1.2.1.1.1.0"])

    table = await client.walk("1.3.6.1.2.1.2.2.1.2")
    assert table, "ifDescr-Walk leer"
    print("Interfaces:", [value for _, value in table])

    collector = DraytekCollector(client, os.environ.get("SNMP_FILTER", "eth"))
    data = await collector.async_collect()
    assert data.uptime is not None, data
    assert data.interfaces, data
    print("Daten:", data)

    await asyncio.sleep(2)
    data = await collector.async_collect()
    ethernet = [stats for stats in data.interfaces.values() if "eth" in stats.name.lower()]
    assert ethernet, data.interfaces
    assert ethernet[0].rx_rate is not None, ethernet[0]
    print("Raten:", ethernet[0].rx_rate, "Mbit/s in /", ethernet[0].tx_rate, "Mbit/s out")
    print("Live-Test: OK")


if __name__ == "__main__":
    test_codec()
    if "--live" in sys.argv:
        asyncio.run(test_live())
