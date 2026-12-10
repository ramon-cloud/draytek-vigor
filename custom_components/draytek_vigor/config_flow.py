"""Konfigurationsdialog der DrayTek-Vigor-Integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .const import (
    CONF_COMMUNITY,
    CONF_INTERFACE_FILTER,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    DEFAULT_COMMUNITY,
    DEFAULT_INTERFACE_FILTER,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    OID_SYS_DESCR,
    OID_SYS_NAME,
)
from .snmp import SnmpClient, SnmpError, SnmpTimeoutError

_LOGGER = logging.getLogger(__name__)


class DraytekConfigFlow(ConfigFlow, domain=DOMAIN):
    """Fragt Adresse, Port und Community ab und prueft die Verbindung."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            community = str(user_input.get(CONF_COMMUNITY, DEFAULT_COMMUNITY))

            client = SnmpClient(host, community, port, timeout=3.0, retries=1)
            try:
                values = await client.get([OID_SYS_DESCR, OID_SYS_NAME])
            except SnmpTimeoutError:
                errors["base"] = "cannot_connect"
            except SnmpError as err:
                _LOGGER.debug("SNMP-Pruefung fehlgeschlagen: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001 - dem Benutzer eine Meldung zeigen
                _LOGGER.exception("Unerwarteter Fehler bei der SNMP-Pruefung")
                errors["base"] = "unknown"
            else:
                if not values.get(OID_SYS_DESCR) and not values.get(OID_SYS_NAME):
                    errors["base"] = "no_data"
                else:
                    await self.async_set_unique_id(f"{host}:{port}")
                    self._abort_if_unique_id_configured()

                    title = str(user_input.get(CONF_NAME) or "").strip()
                    if not title:
                        title = (
                            str(values.get(OID_SYS_NAME) or "").strip()
                            or str(values.get(OID_SYS_DESCR) or "").split(",")[0].strip()
                            or host
                        )

                    return self.async_create_entry(
                        title=title,
                        data={
                            CONF_HOST: host,
                            CONF_PORT: port,
                            CONF_COMMUNITY: community,
                        },
                        options={
                            CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                            CONF_INTERFACE_FILTER: DEFAULT_INTERFACE_FILTER,
                        },
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=65535)
                    ),
                    vol.Optional(CONF_COMMUNITY, default=DEFAULT_COMMUNITY): str,
                    vol.Optional(CONF_NAME): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return DraytekOptionsFlow()


class DraytekOptionsFlow(OptionsFlow):
    """Abfrageintervall und Interface-Filter nachtraeglich aendern."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=options.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        ),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                    ),
                    vol.Optional(
                        CONF_INTERFACE_FILTER,
                        default=options.get(
                            CONF_INTERFACE_FILTER, DEFAULT_INTERFACE_FILTER
                        ),
                    ): str,
                }
            ),
        )
