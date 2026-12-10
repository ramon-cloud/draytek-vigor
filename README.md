# DrayTek Vigor (SNMP) – Home-Assistant-Integration

[![Integration in Home Assistant einrichten](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=draytek_vigor)

Custom-Integration für DrayTek-Router, entwickelt für den **Vigor 2962**, läuft
aber auf jedem Vigor, der SNMP (v1/v2c) spricht. Alles wird über SNMP gelesen –
der Router wird nicht verändert (read-only).

## Funktionen

| Bereich | Entitäten |
|---|---|
| Gerät | Modell, Firmware, Firmware-Datum, LAN-MAC (Seriennummer), Speicherauslastung |
| System | Betriebszeit (aus `sysUpTime`), aktive VPN-Tunnel (DrayTek-MIB) |
| Je Interface (Standard: alle mit „wan“ im Namen) | Verbindung (binär), Empfangen/Gesendet (Bytes, `total_increasing`), Download-/Upload-Rate (Mbit/s), Link-Geschwindigkeit (Mbit/s) |

- Ein Datenabruf pro Zyklus (GET für Skalare, GETBULK für Tabellen), Standard 30 s.
- 64-Bit-Zähler (`ifHCInOctets`/`ifHCOutOctets`) mit automatischem Rückfall auf die 32-Bit-Zähler.
- Neue Interfaces (z. B. ein später aktiviertes WAN2) erscheinen ohne Neustart.
- Keine externen Python-Abhängigkeiten: eigener schlanker SNMPv2c-Client.

## Voraussetzungen am Router

1. **System Maintenance → SNMP** öffnen.
2. SNMP aktivieren, Version **v1/v2c**, Community setzen (z. B. `public` oder ein eigener Wert).
3. **Manager Host IP** (ACL) füllen – das ist der häufigste Stolperstein: Ohne
   Eintrag antwortet der Router trotz aktivem Agent **nicht**. Beispiel: IP
   `192.168.10.0` mit Maske `/24` (ganzes LAN) oder die IP des HA-Hosts mit `/32`.
4. **Set Community** leer lassen, wenn nur gelesen werden soll (deaktiviert
   SNMP-SET; greift nach einem Router-Neustart).
5. Prüfen, dass Home Assistant den Router auf **UDP 161** erreicht.

> Der Vigor 2962 antwortet nur, wenn SNMP dort wirklich eingeschaltet ist.
> Läuft HA in einem Container mit eigener Bridge, braucht die SNMP-Abfrage eine
> Route ins Router-Netz (Host-Netzwerk oder passendes Routing).

## Installation

### Manuell

1. Ordner `custom_components/draytek_vigor` nach `/config/custom_components/` kopieren.
2. Home Assistant neu starten.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → „DrayTek Vigor (SNMP)“**.
4. IP, Port (161), Community und optional einen Namen eintragen.

### HACS / Marketplace

Der Marketplace (HACS-Nachfolger) akzeptiert **nur GitHub-Repositories**. Dieses
Projekt liegt in GitLab (`gitlab.ramon-pfeiffer.de/ramon/draytek-vigor`) und
lässt sich dort nicht als Custom Repository eintragen
(`invalid_format` / „Could not read a GitHub repository“). Zwei Wege:

- **GitHub-Spiegel:** Repo dorthin spiegeln und `owner/repo` in HACS eintragen.
- **Update-Entität (eingebaut ab 1.1.0):** Die Integration liest die Releases
  direkt aus GitLab und installiert neue Versionen auf Knopfdruck –
  Entität `update.draytek_vigor_snmp_integration` (Gerät „DrayTek Vigor (SNMP)“,
  Prüfung alle 6 h, Release-Notes und Installieren-Knopf).

### Installation aus GitLab ohne HACS

```bash
TMP=$(mktemp -d)
curl -fsSL "http://192.168.10.126/api/v4/projects/ramon%2Fdraytek-vigor/repository/archive.tar.gz?sha=1.1.0" \
  | tar -xz -C "$TMP"
rm -rf /config/custom_components/draytek_vigor
mv "$TMP"/*/custom_components/draytek_vigor /config/custom_components/
```

Oder das ZIP-Asset aus dem Release herunterladen und `custom_components/draytek_vigor`
nach `/config/custom_components/` kopieren. Danach Home Assistant neu starten.

## Optionen

| Option | Standard | Bedeutung |
|---|---|---|
| Abfrageintervall | 30 s | 5–3600 s; kürzer = genauere Raten, mehr Last |
| Interface-Filter | `wan` | Teilstring des Interface-Namens (`ifName`, sonst `ifDescr`). Leer = alle. Passt nichts, werden alle Interfaces außer Loopback angezeigt. |

## Verwendete OIDs

- MIB-II: `sysDescr`, `sysUpTime`, `sysName`, `sysLocation`,
  `ifDescr`/`ifName`, `ifOperStatus`, `ifSpeed`/`ifHighSpeed`,
  `ifInOctets`/`ifOutOctets`, `ifHCInOctets`/`ifHCOutOctets`
- DrayTek-MIB (Enterprise 7367): `routerModel` (3.1), `routerRevision` (3.2),
  `fwBuildDate` (3.3), `countryCode` (3.5), `memoryUsage` (3.7),
  `lanMac` (3.8), `connectedTunnels` (2.1.1)

Die DrayTek-Skalare werden mit und ohne `.0` abgefragt; liefert eine Firmware
sie nicht, bleibt der Sensor leer, der Rest funktioniert weiter.

## Bekannte Grenzen

- **Read-only.** Es werden keine Einstellungen geschrieben (kein SNMP-SET).
- **Nur aktive Interfaces:** Ein WAN, das down ist und noch nie Traffic hatte,
  wird nicht angelegt. Kommt es als Failover hoch, entstehen die Entitäten
  automatisch.
- **32-Bit-Zähler** laufen bei hohem Durchsatz über. Dann bleibt die Rate für
  einen Zyklus leer, statt einen Fantasiewert zu zeigen. `ifHC*` (64 Bit) wird
  bevorzugt, wenn der Router es liefert.
- **WAN-IP** wird nicht angezeigt: DrayTek veröffentlicht dafür keine
  dokumentierte SNMP-OID; die `ipAddrTable` ist je nach Firmware unvollständig.
- **VPN-Details** (Profilname, Tunnel-Uptime) sind nicht enthalten, nur die
  Anzahl verbundener Tunnel. DrayTek liefert diese OID nur, wenn ein Tunnel
  steht; ohne Tunnel meldet die Integration 0.

## Aufbau

```
custom_components/draytek_vigor/
  __init__.py        Setup, Plattformen, Optionen-Reload
  config_flow.py     Einrichtung + Optionen
  coordinator.py     DataUpdateCoordinator
  collector.py       SNMP-Abfragen und Aufbereitung (ohne HA-Abhängigkeit)
  snmp.py            SNMPv2c-Client (GET/GETNEXT/GETBULK, BER selbst kodiert)
  sensor.py          Sensoren (Router + je Interface)
  binary_sensor.py   Verbindungsstatus je Interface
  update.py          Update-Entitaet (GitLab-Releases, Installation)
  entity.py          gemeinsame Gerätebasis
  strings.json, translations/de.json, translations/en.json
  brand/             icon.png / logo.png (+ @2x) – lokale Markenbilder ab HA 2026.3
```

## Tests

```bash
python3 tests/selftest.py                 # BER-Kodec ohne Agent
SNMP_HOST=127.0.0.1 SNMP_PORT=1161 \
  python3 tests/selftest.py --live        # gegen echten snmpd
python3 tests/ha_import_test.py           # im Container mit Home Assistant
```

Getestet mit Home Assistant 2025.1.4 (Python 3.12), net-snmp 5.9 als Agent und
einem echten **Vigor 2962 mit Firmware 4.4.6.4**.

Hinweis vom Praxistest: Der 2962 liefert **keine ifXTable** – es gibt also keine
`ifName`-Namen und keine 64-Bit-Zähler. Die Integration fällt dann automatisch
auf `ifDescr` (Namen wie `WAN1`) und die 32-Bit-Zähler zurück.
