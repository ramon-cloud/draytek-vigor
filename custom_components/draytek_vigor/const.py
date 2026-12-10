"""Konstanten fuer die DrayTek-Vigor-Integration."""

from __future__ import annotations

DOMAIN = "draytek_vigor"
MANUFACTURER = "DrayTek"

CONF_COMMUNITY = "community"
CONF_PORT = "port"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_INTERFACE_FILTER = "interface_filter"

DEFAULT_COMMUNITY = "public"
DEFAULT_PORT = 161
DEFAULT_SCAN_INTERVAL = 30
DEFAULT_INTERFACE_FILTER = "wan"
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 3600

# --- MIB-II ---------------------------------------------------------------
OID_SYS_DESCR = "1.3.6.1.2.1.1.1.0"
OID_SYS_UPTIME = "1.3.6.1.2.1.1.3.0"
OID_SYS_NAME = "1.3.6.1.2.1.1.5.0"
OID_SYS_LOCATION = "1.3.6.1.2.1.1.6.0"

OID_IF_DESCR = "1.3.6.1.2.1.2.2.1.2"
OID_IF_SPEED = "1.3.6.1.2.1.2.2.1.5"
OID_IF_OPER_STATUS = "1.3.6.1.2.1.2.2.1.8"
OID_IF_IN_OCTETS = "1.3.6.1.2.1.2.2.1.10"
OID_IF_OUT_OCTETS = "1.3.6.1.2.1.2.2.1.16"

OID_IF_NAME = "1.3.6.1.2.1.31.1.1.1.1"
OID_IF_HC_IN_OCTETS = "1.3.6.1.2.1.31.1.1.1.6"
OID_IF_HC_OUT_OCTETS = "1.3.6.1.2.1.31.1.1.1.10"
OID_IF_HIGH_SPEED = "1.3.6.1.2.1.31.1.1.1.15"

# --- DrayTek-MIB (Enterprise 7367) ---------------------------------------
OID_VPN_CONNECTED_TUNNELS = "1.3.6.1.4.1.7367.2.1.1"
OID_ROUTER_MODEL = "1.3.6.1.4.1.7367.3.1"
OID_ROUTER_REVISION = "1.3.6.1.4.1.7367.3.2"
OID_FW_BUILD_DATE = "1.3.6.1.4.1.7367.3.3"
OID_MEMORY_USAGE = "1.3.6.1.4.1.7367.3.7"
OID_LAN_MAC = "1.3.6.1.4.1.7367.3.8"
OID_COUNTRY_CODE = "1.3.6.1.4.1.7367.3.5"

DRAYTEK_SCALARS = (
    OID_ROUTER_MODEL,
    OID_ROUTER_REVISION,
    OID_FW_BUILD_DATE,
    OID_MEMORY_USAGE,
    OID_LAN_MAC,
    OID_COUNTRY_CODE,
)

# --- Selbstupdate (GitLab) -----------------------------------------------
# HACS/Marketplace liest nur GitHub; die Update-Entitaet nutzt stattdessen
# die Release-API dieses GitLab-Projekts. Fuer Installationen ausserhalb
# des LANs auf die oeffentliche URL umstellen:
#   GITLAB_BASE = "https://gitlab.ramon-pfeiffer.de"
GITLAB_BASE = "http://192.168.10.126"
GITLAB_PROJECT_ENC = "ramon%2Fdraytek-vigor"
REPO_URL = f"{GITLAB_BASE}/ramon/draytek-vigor"
