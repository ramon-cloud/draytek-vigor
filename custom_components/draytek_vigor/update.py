"""Update-Entitaet: neue Versionen der Integration aus GitLab installieren.

HACS/Marketplace kann ausschliesslich GitHub-Repositories lesen, deshalb
prueft diese Entitaet die Releases des GitLab-Projekts und installiert sie
auf Wunsch direkt.

Erstellt von Ramon Pfeiffer.
"""

from __future__ import annotations

import io
import logging
import os
import shutil
import tarfile
import tempfile
from datetime import timedelta
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.loader import async_get_integration

from .const import DOMAIN, GITLAB_BASE, GITLAB_PROJECT_ENC, REPO_URL

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(hours=6)

API_RELEASES = f"{GITLAB_BASE}/api/v4/projects/{GITLAB_PROJECT_ENC}/releases?per_page=5"
ARCHIVE_URL = (
    f"{GITLAB_BASE}/api/v4/projects/{GITLAB_PROJECT_ENC}"
    "/repository/archive.tar.gz"
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Legt genau eine Update-Entitaet fuer die Integration an."""

    active = [e for e in hass.config_entries.async_entries(DOMAIN) if not e.disabled_by]
    if not active or min(active, key=lambda e: e.entry_id).entry_id != entry.entry_id:
        return
    integration = await async_get_integration(hass, DOMAIN)
    async_add_entities([IntegrationUpdate(hass, str(integration.version))], True)


def _install_archive(data: bytes, target: str) -> None:
    """GitLab-Archiv entpacken und custom_components/draytek_vigor austauschen."""

    marker = f"/custom_components/{DOMAIN}/"
    with tempfile.TemporaryDirectory(dir=os.path.dirname(target)) as tmp:
        new_dir = os.path.join(tmp, "neu")
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            members = []
            for m in tar.getmembers():
                idx = m.name.find(marker)
                if idx < 0:
                    continue
                m.name = m.name[idx + len(marker):]
                if not m.name:
                    continue
                if m.name.startswith("/") or ".." in m.name.split("/"):
                    raise HomeAssistantError("Archiv enthaelt unsichere Pfade")
                members.append(m)
            if not any(m.name == "manifest.json" for m in members):
                raise HomeAssistantError("Archiv enthaelt keine gueltige Integration")
            tar.extractall(new_dir, members=members, filter="data")
        old_dir = os.path.join(tmp, "alt")
        shutil.move(target, old_dir)
        try:
            shutil.move(new_dir, target)
        except OSError:
            shutil.move(old_dir, target)  # alte Version wiederherstellen
            raise


class IntegrationUpdate(UpdateEntity):
    """Zeigt neue Releases im GitLab-Repo und installiert sie."""

    _attr_has_entity_name = True
    _attr_name = "Integration"
    _attr_title = "DrayTek Vigor (SNMP)"
    _attr_release_url = f"{REPO_URL}/-/releases"
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.RELEASE_NOTES
    )
    _attr_unique_id = f"{DOMAIN}_integration_update"

    def __init__(self, hass: HomeAssistant, installed: str) -> None:
        self.hass = hass
        self._attr_installed_version = installed
        self._attr_latest_version = installed
        self._tag: str | None = None
        self._notes: str | None = None
        self._restart_pending = False
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, "integration")},
            name="DrayTek Vigor (SNMP)",
            manufacturer="Ramon Pfeiffer",
            model="Home-Assistant-Integration",
            sw_version=installed,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=REPO_URL,
        )

    async def async_update(self) -> None:
        """Neuestes Release aus GitLab lesen (oeffentliches Projekt, ohne Token)."""

        session = async_get_clientsession(self.hass)
        try:
            async with session.get(API_RELEASES, timeout=15) as resp:
                if resp.status == 404:
                    return  # noch kein Release
                resp.raise_for_status()
                releases: list[dict[str, Any]] = await resp.json()
        except Exception as err:  # noqa: BLE001 - GitLab kurz nicht erreichbar
            _LOGGER.debug("Update-Pruefung fehlgeschlagen: %s", err)
            return
        if not releases:
            return
        rel = releases[0]
        self._tag = rel.get("tag_name")
        if self._tag:
            self._attr_latest_version = self._tag.lstrip("vV")
        self._notes = rel.get("description") or None
        self._attr_release_summary = (rel.get("name") or self._tag or "")[:255] or None

    async def async_release_notes(self) -> str | None:
        """Release-Beschreibung aus GitLab."""

        return self._notes

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        """ZIP/TAR des Tags herunterladen und die Integration ersetzen."""

        tag = version or self._tag
        if not tag:
            raise HomeAssistantError("Kein Release in GitLab gefunden")
        url = f"{ARCHIVE_URL}?sha={tag}"
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(url, timeout=60) as resp:
                resp.raise_for_status()
                data = await resp.read()
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Download von {url} fehlgeschlagen: {err}") from err
        target = self.hass.config.path("custom_components", DOMAIN)
        await self.hass.async_add_executor_job(_install_archive, data, target)
        self._attr_installed_version = self._attr_latest_version
        self._restart_pending = True
        persistent_notification.async_create(
            self.hass,
            f"DrayTek Vigor (SNMP) wurde auf Version {self._attr_latest_version} "
            "aktualisiert. Bitte Home Assistant neu starten, damit die neue "
            "Version geladen wird.",
            title="DrayTek Vigor aktualisiert",
            notification_id=f"{DOMAIN}_restart",
        )
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Zusatzinfos fuer das Attribut-Panel."""

        return {
            "neustart_noetig": self._restart_pending,
            "quelle": "ramon/draytek-vigor (GitLab)",
        }
