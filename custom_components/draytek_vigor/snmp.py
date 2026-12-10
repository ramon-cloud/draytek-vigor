"""Kleiner SNMPv2c-Client (GET, GETNEXT, GETBULK) ohne externe Abhaengigkeiten.

Der Client ist bewusst schlank: Er spricht SNMPv2c ueber UDP, kodiert und
dekodiert BER selbst und benoetigt keine zusaetzliche PyPI-Bibliothek. Das
haelt die Integration update-sicher, weil keine Abhaengigkeiten gepflegt
werden muessen.
"""

from __future__ import annotations

import asyncio
import logging
import random
import socket
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

_LOGGER = logging.getLogger(__name__)

# --- BER-Tags -------------------------------------------------------------
_TAG_INTEGER = 0x02
_TAG_OCTET_STRING = 0x04
_TAG_NULL = 0x05
_TAG_OBJECT_ID = 0x06
_TAG_SEQUENCE = 0x30
_TAG_IPADDRESS = 0x40
_TAG_COUNTER32 = 0x41
_TAG_GAUGE32 = 0x42
_TAG_TIMETICKS = 0x43
_TAG_OPAQUE = 0x44
_TAG_COUNTER64 = 0x46
_TAG_NO_SUCH_OBJECT = 0x80
_TAG_NO_SUCH_INSTANCE = 0x81
_TAG_END_OF_MIB_VIEW = 0x82

_PDU_GET = 0xA0
_PDU_GETNEXT = 0xA1
_PDU_RESPONSE = 0xA2
_PDU_GETBULK = 0xA5

_ERROR_STATUS = {
    0: "noError",
    1: "tooBig",
    2: "noSuchName",
    3: "badValue",
    4: "readOnly",
    5: "genErr",
    6: "noAccess",
    7: "wrongType",
    8: "wrongLength",
    9: "wrongEncoding",
    10: "wrongValue",
    11: "noCreation",
    12: "inconsistentValue",
    13: "resourceUnavailable",
    14: "commitFailed",
    15: "undoFailed",
    16: "authorizationError",
    17: "notWritable",
    18: "inconsistentName",
}


class SnmpError(Exception):
    """Basisfehler des SNMP-Clients."""


class SnmpTimeoutError(SnmpError):
    """Der Agent hat nicht rechtzeitig geantwortet."""


class SnmpResponseError(SnmpError):
    """Der Agent hat mit einem Fehlerstatus geantwortet."""


class SnmpDecodeError(SnmpError):
    """Die Antwort konnte nicht dekodiert werden."""


# --- BER-Kodierung --------------------------------------------------------


def _encode_length(length: int) -> bytes:
    if length < 0x80:
        return bytes([length])
    raw = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _tlv(tag: int, body: bytes) -> bytes:
    return bytes([tag]) + _encode_length(len(body)) + body


def _encode_integer(value: int) -> bytes:
    if value == 0:
        body = b"\x00"
    else:
        length = (value.bit_length() + 8) // 8
        body = value.to_bytes(length, "big", signed=True)
    return _tlv(_TAG_INTEGER, body)


def _encode_oid(oid: str) -> bytes:
    parts = [int(part) for part in oid.strip().lstrip(".").split(".")]
    if len(parts) < 2:
        raise ValueError(f"Ungueltige OID: {oid}")
    first = 40 * parts[0] + parts[1]
    body = bytearray(_encode_base128(first))
    for part in parts[2:]:
        body += _encode_base128(part)
    return _tlv(_TAG_OBJECT_ID, bytes(body))


def _encode_base128(value: int) -> bytes:
    if value < 0:
        raise ValueError("Negative OID-Komponente")
    if value == 0:
        return b"\x00"
    chunks: list[int] = []
    while value:
        chunks.append(value & 0x7F)
        value >>= 7
    chunks.reverse()
    return bytes([chunk | 0x80 for chunk in chunks[:-1]] + [chunks[-1]])


def _decode_base128(body: bytes, start: int) -> tuple[int, int]:
    value = 0
    index = start
    while True:
        if index >= len(body):
            raise SnmpDecodeError("OID endet unerwartet")
        byte = body[index]
        index += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, index


def _decode_oid(body: bytes) -> str:
    if not body:
        raise SnmpDecodeError("Leere OID")
    first = body[0]
    parts = [first // 40, first % 40]
    index = 1
    while index < len(body):
        value, index = _decode_base128(body, index)
        parts.append(value)
    return ".".join(str(part) for part in parts)


def _read_length(data: bytes, index: int) -> tuple[int, int]:
    if index >= len(data):
        raise SnmpDecodeError("Nachricht endet unerwartet")
    first = data[index]
    index += 1
    if first < 0x80:
        return first, index
    count = first & 0x7F
    if count == 0 or count > 4:
        raise SnmpDecodeError("Nicht unterstuetzte Laengenkodierung")
    if index + count > len(data):
        raise SnmpDecodeError("Laengenfeld unvollstaendig")
    return int.from_bytes(data[index : index + count], "big"), index + count


def _read_tlv(data: bytes, index: int) -> tuple[int, bytes, int]:
    if index >= len(data):
        raise SnmpDecodeError("Nachricht endet unerwartet")
    tag = data[index]
    length, index = _read_length(data, index + 1)
    end = index + length
    if end > len(data):
        raise SnmpDecodeError("Wert unvollstaendig")
    return tag, data[index:end], end


def _decode_value(tag: int, body: bytes) -> Any:
    if tag == _TAG_INTEGER:
        return int.from_bytes(body, "big", signed=True) if body else 0
    if tag in (_TAG_COUNTER32, _TAG_GAUGE32, _TAG_TIMETICKS, _TAG_COUNTER64):
        return int.from_bytes(body, "big", signed=False) if body else 0
    if tag == _TAG_OCTET_STRING:
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            return bytes(body)
    if tag == _TAG_OBJECT_ID:
        return _decode_oid(body)
    if tag == _TAG_IPADDRESS:
        return ".".join(str(byte) for byte in body)
    if tag == _TAG_NULL:
        return None
    if tag in (_TAG_NO_SUCH_OBJECT, _TAG_NO_SUCH_INSTANCE, _TAG_END_OF_MIB_VIEW):
        return None
    if tag == _TAG_OPAQUE:
        return bytes(body)
    # Unbekannter Typ: Rohdaten als Hex zurueckgeben, damit nichts verloren geht.
    return body.hex()


@dataclass(slots=True)
class VarBind:
    """Ein OID/Wert-Paar aus einer SNMP-Antwort."""

    oid: str
    value: Any


def _encode_null_varbind(oid: str) -> bytes:
    return _tlv(_TAG_SEQUENCE, _encode_oid(oid) + _tlv(_TAG_NULL, b""))


def parse_response(data: bytes) -> tuple[int, int, list[VarBind]]:
    """Zerlegt eine SNMP-Antwort in Request-ID, Fehlerstatus und VarBinds."""

    tag, body, _ = _read_tlv(data, 0)
    if tag != _TAG_SEQUENCE:
        raise SnmpDecodeError("Keine SNMP-Sequenz")
    index = 0
    tag, _version, index = _read_tlv(body, index)
    if tag != _TAG_INTEGER:
        raise SnmpDecodeError("Version fehlt")
    tag, _community, index = _read_tlv(body, index)
    if tag != _TAG_OCTET_STRING:
        raise SnmpDecodeError("Community fehlt")
    tag, pdu, index = _read_tlv(body, index)
    if tag != _PDU_RESPONSE:
        raise SnmpDecodeError(f"Unerwarteter PDU-Typ 0x{tag:02x}")

    inner = 0
    tag, raw_id, inner = _read_tlv(pdu, inner)
    request_id = int.from_bytes(raw_id, "big", signed=True)
    tag, raw_status, inner = _read_tlv(pdu, inner)
    error_status = int.from_bytes(raw_status, "big", signed=True)
    tag, raw_index, inner = _read_tlv(pdu, inner)
    error_index = int.from_bytes(raw_index, "big", signed=True)
    tag, varbind_list, inner = _read_tlv(pdu, inner)
    if tag != _TAG_SEQUENCE:
        raise SnmpDecodeError("VarBind-Liste fehlt")

    varbinds: list[VarBind] = []
    position = 0
    while position < len(varbind_list):
        tag, varbind, position = _read_tlv(varbind_list, position)
        if tag != _TAG_SEQUENCE:
            raise SnmpDecodeError("VarBind ist keine Sequenz")
        offset = 0
        tag, raw_oid, offset = _read_tlv(varbind, offset)
        if tag != _TAG_OBJECT_ID:
            raise SnmpDecodeError("VarBind ohne OID")
        value_tag, raw_value, offset = _read_tlv(varbind, offset)
        varbinds.append(VarBind(_decode_oid(raw_oid), _decode_value(value_tag, raw_value)))

    _ = error_index
    return request_id, error_status, varbinds


class SnmpClient:
    """Asynchroner SNMPv2c-Client."""

    def __init__(
        self,
        host: str,
        community: str = "public",
        port: int = 161,
        *,
        timeout: float = 3.0,
        retries: int = 2,
    ) -> None:
        self.host = host
        self.community = community
        self.port = port
        self.timeout = timeout
        self.retries = retries
        self._request_id = random.randint(1, 0x7FFFFFFF)
        self._address: tuple[int, tuple[Any, ...]] | None = None
        self._lock = asyncio.Lock()

    # -- oeffentliche Schnittstelle ---------------------------------------

    async def get(self, oids: Sequence[str]) -> dict[str, Any]:
        """Holt die Werte der angegebenen OIDs (ein Request)."""

        oids = list(oids)
        try:
            varbinds = await self._request(_PDU_GET, oids)
        except SnmpResponseError:
            # Manche Agenten lehnen eine GET mit mehreren OIDs ab (genErr).
            # Dann einzeln abfragen und fehlende Werte als None liefern.
            result: dict[str, Any] = {}
            for oid in oids:
                try:
                    for varbind in await self._request(_PDU_GET, [oid]):
                        result[varbind.oid] = varbind.value
                except SnmpError as err:
                    _LOGGER.debug("OID %s nicht lesbar: %s", oid, err)
                    result[oid] = None
            return result
        return {varbind.oid: varbind.value for varbind in varbinds}

    async def get_one(self, oid: str) -> Any:
        """Holt genau einen Wert."""

        values = await self.get([oid])
        return values.get(oid)

    async def walk(self, base_oid: str, max_rows: int = 512) -> list[tuple[str, Any]]:
        """Liest eine Tabelle unterhalb von ``base_oid`` (GETBULK, sonst GETNEXT)."""

        prefix = base_oid.rstrip(".") + "."
        rows: list[tuple[str, Any]] = []
        current = prefix[:-1]
        while len(rows) < max_rows:
            try:
                varbinds = await self._request(
                    _PDU_GETBULK, [current], max_repetitions=25
                )
            except SnmpResponseError:
                return await self._walk_next(base_oid, max_rows)
            if not varbinds:
                break
            advanced = False
            for varbind in varbinds:
                if varbind.value is None:
                    # endOfMibView: Tabelle zu Ende.
                    return rows
                if not varbind.oid.startswith(prefix):
                    return rows
                if rows and varbind.oid <= rows[-1][0]:
                    return rows
                rows.append((varbind.oid, varbind.value))
                advanced = True
                if len(rows) >= max_rows:
                    return rows
            if not advanced:
                break
            current = rows[-1][0]
        return rows

    async def _walk_next(self, base_oid: str, max_rows: int) -> list[tuple[str, Any]]:
        prefix = base_oid.rstrip(".") + "."
        rows: list[tuple[str, Any]] = []
        current = prefix[:-1]
        while len(rows) < max_rows:
            varbinds = await self._request(_PDU_GETNEXT, [current])
            if not varbinds:
                break
            varbind = varbinds[0]
            if varbind.value is None or not varbind.oid.startswith(prefix):
                break
            rows.append((varbind.oid, varbind.value))
            current = varbind.oid
        return rows

    # -- interne Ablaufe ---------------------------------------------------

    def _next_request_id(self) -> int:
        self._request_id = (self._request_id + 1) & 0x7FFFFFFF
        if self._request_id == 0:
            self._request_id = 1
        return self._request_id

    def _build_message(
        self, pdu_type: int, oids: Sequence[str], max_repetitions: int = 0
    ) -> tuple[bytes, int]:
        request_id = self._next_request_id()
        varbinds = b"".join(_encode_null_varbind(oid) for oid in oids)
        if pdu_type == _PDU_GETBULK:
            fields = (
                _encode_integer(request_id)
                + _encode_integer(0)
                + _encode_integer(max_repetitions)
                + _tlv(_TAG_SEQUENCE, varbinds)
            )
        else:
            fields = (
                _encode_integer(request_id)
                + _encode_integer(0)
                + _encode_integer(0)
                + _tlv(_TAG_SEQUENCE, varbinds)
            )
        message = _tlv(
            _TAG_SEQUENCE,
            _encode_integer(1)
            + _tlv(_TAG_OCTET_STRING, self.community.encode("utf-8"))
            + _tlv(pdu_type, fields),
        )
        return message, request_id

    async def _resolve(self) -> tuple[int, tuple[Any, ...]]:
        if self._address is None:
            loop = asyncio.get_running_loop()
            infos = await loop.run_in_executor(
                None,
                socket.getaddrinfo,
                self.host,
                self.port,
                socket.AF_UNSPEC,
                socket.SOCK_DGRAM,
            )
            if not infos:
                raise SnmpError(f"Host {self.host} konnte nicht aufgeloest werden")
            family, _, _, _, sockaddr = infos[0]
            self._address = (family, sockaddr)
        return self._address

    async def _send(self, payload: bytes) -> bytes:
        family, sockaddr = await self._resolve()
        loop = asyncio.get_running_loop()
        sock = socket.socket(family, socket.SOCK_DGRAM)
        sock.setblocking(False)
        try:
            await loop.sock_sendto(sock, payload, sockaddr)
            data, _addr = await asyncio.wait_for(
                loop.sock_recvfrom(sock, 65535), timeout=self.timeout
            )
            return data
        finally:
            sock.close()

    async def _request(
        self, pdu_type: int, oids: Sequence[str], max_repetitions: int = 0
    ) -> list[VarBind]:
        if not oids:
            return []
        payload, request_id = self._build_message(pdu_type, oids, max_repetitions)
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                async with self._lock:
                    data = await self._send(payload)
            except asyncio.TimeoutError:
                last_error = SnmpTimeoutError(
                    f"Zeitueberschreitung bei {self.host}:{self.port}"
                )
            except OSError as err:
                last_error = SnmpError(f"Netzwerkfehler zu {self.host}: {err}")
            else:
                try:
                    response_id, error_status, varbinds = parse_response(data)
                except SnmpDecodeError as err:
                    last_error = err
                else:
                    if response_id != request_id:
                        last_error = SnmpDecodeError("Antwort-ID passt nicht")
                    elif error_status:
                        name = _ERROR_STATUS.get(error_status, str(error_status))
                        raise SnmpResponseError(f"Agent meldet {name}")
                    else:
                        return varbinds
            if attempt < self.retries:
                await asyncio.sleep(0.4 * (attempt + 1))
        assert last_error is not None
        if isinstance(last_error, SnmpTimeoutError):
            raise last_error
        raise SnmpError(str(last_error))
