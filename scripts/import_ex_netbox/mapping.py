"""Pure mapping from export display values to NetBox API values. No I/O.

Everything here is deterministic and unit-tested (tests/test_import_ex_mapping.py).
"""

from __future__ import annotations

import re
import unicodedata

# --------------------------------------------------------------------------
# Display label -> API value
# --------------------------------------------------------------------------
RACK_STATUS = {
    "Active": "active",
    "Deprecated": "deprecated",
    "Reserved": "reserved",
    "Available": "available",
    "Planned": "planned",
}

DEVICE_STATUS = {
    "Active": "active",
    "Offline": "offline",
    "Inventory": "inventory",
    "Planned": "planned",
    "Decommissioning": "decommissioning",
    "Failed": "failed",
    "Staged": "staged",
}

CABLE_STATUS = {
    "Connected": "connected",
    "Planned": "planned",
    "Decommissioning": "decommissioning",
}

CABLE_TYPE = {
    "CAT3": "cat3",
    "CAT5": "cat5",
    "CAT5e": "cat5e",
    "CAT6": "cat6",
    "CAT6a": "cat6a",
    "CAT7": "cat7",
    "CAT7a": "cat7a",
    "CAT8": "cat8",
    "Direct Attach Copper (Active)": "dac-active",
    "Direct Attach Copper (Passive)": "dac-passive",
    "Coaxial": "coaxial",
    "Multimode Fiber": "mmf",
    "Multimode Fiber (OM1)": "mmf-om1",
    "Multimode Fiber (OM2)": "mmf-om2",
    "Multimode Fiber (OM3)": "mmf-om3",
    "Multimode Fiber (OM4)": "mmf-om4",
    "Multimode Fiber (OM5)": "mmf-om5",
    "Singlemode Fiber": "smf",
    "Singlemode Fiber (OS1)": "smf-os1",
    "Singlemode Fiber (OS2)": "smf-os2",
    "Active Optical Cabling (AOC)": "aoc",
    "Power": "power",
}

AIRFLOW = {
    "Front to rear": "front-to-rear",
    "Rear to front": "rear-to-front",
    "Left to right": "left-to-right",
    "Right to left": "right-to-left",
    "Side to rear": "side-to-rear",
    "Rear to side": "rear-to-side",
    "Bottom to top": "bottom-to-top",
    "Top to bottom": "top-to-bottom",
    "Passive": "passive",
    "Mixed": "mixed",
}

FACE = {"Front": "front", "Rear": "rear"}

LENGTH_UNIT = {"m": "m", "cm": "cm", "km": "km", "ft": "ft", "in": "in", "mi": "mi"}

# Port kinds and the API object type each one terminates a cable as.
INTERFACE = "interface"
FRONT_PORT = "front_port"
REAR_PORT = "rear_port"
CONSOLE_PORT = "console_port"
CONSOLE_SERVER_PORT = "console_server_port"
POWER_PORT = "power_port"
POWER_OUTLET = "power_outlet"

OBJECT_TYPE = {
    INTERFACE: "dcim.interface",
    FRONT_PORT: "dcim.frontport",
    REAR_PORT: "dcim.rearport",
    CONSOLE_PORT: "dcim.consoleport",
    CONSOLE_SERVER_PORT: "dcim.consoleserverport",
    POWER_PORT: "dcim.powerport",
    POWER_OUTLET: "dcim.poweroutlet",
}

ENDPOINT = {
    INTERFACE: "dcim/interfaces",
    FRONT_PORT: "dcim/front-ports",
    REAR_PORT: "dcim/rear-ports",
    CONSOLE_PORT: "dcim/console-ports",
    CONSOLE_SERVER_PORT: "dcim/console-server-ports",
    POWER_PORT: "dcim/power-ports",
    POWER_OUTLET: "dcim/power-outlets",
}

_PASS_THROUGH = {FRONT_PORT, REAR_PORT}

# What NetBox lets each kind be cabled to (dcim.constants.COMPATIBLE_TERMINATION_TYPES,
# limited to the kinds this import creates).
COMPATIBLE = {
    INTERFACE: {INTERFACE, FRONT_PORT, REAR_PORT},
    FRONT_PORT: {INTERFACE, FRONT_PORT, REAR_PORT, CONSOLE_PORT, CONSOLE_SERVER_PORT},
    REAR_PORT: {INTERFACE, FRONT_PORT, REAR_PORT, CONSOLE_PORT, CONSOLE_SERVER_PORT},
    CONSOLE_PORT: {CONSOLE_SERVER_PORT, FRONT_PORT, REAR_PORT},
    CONSOLE_SERVER_PORT: {CONSOLE_PORT, FRONT_PORT, REAR_PORT},
    POWER_PORT: {POWER_OUTLET},
    POWER_OUTLET: {POWER_PORT},
}


def compatible(kind_a: str, kind_b: str) -> bool:
    return kind_b in COMPATIBLE.get(kind_a, set())


# --------------------------------------------------------------------------
# Small parsers
# --------------------------------------------------------------------------
def slugify(value: str, max_length: int = 100) -> str:
    """NetBox-style slug: ASCII, lower case, hyphen separated."""
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    text = re.sub(r"[^\w\s-]", "", text.replace("&", " and ")).strip().lower()
    slug = re.sub(r"[-\s_]+", "-", text).strip("-")
    return slug[:max_length].strip("-") or "x"


def parse_height(value: str) -> int | None:
    """'42U' -> 42."""
    m = re.fullmatch(r"\s*(\d+)\s*U?\s*", value or "", flags=re.IGNORECASE)
    return int(m.group(1)) if m else None


def rack_label(name: str, facility_id: str) -> str:
    """How the device export prints a rack: 'name (facility id)', or just the name."""
    return f"{name} ({facility_id})" if facility_id else name


def device_labels(name: str, asset_tag: str) -> list[str]:
    """How the cable export may print a device: its name, or 'name (asset tag)'."""
    labels = [name]
    if asset_tag:
        labels.append(f"{name} ({asset_tag})")
    return labels


def parse_color(value: str) -> str:
    """'#FFffFF' -> 'ffffff'; anything else -> ''."""
    m = re.fullmatch(r"\s*#?([0-9a-fA-F]{6})\s*", value or "")
    return m.group(1).lower() if m else ""


def parse_length(value: str) -> tuple[float, str] | None:
    """'12 m' -> (12.0, 'm'); '0.30 m' -> (0.3, 'm')."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s*", value or "")
    if not m or m.group(2).lower() not in LENGTH_UNIT:
        return None
    return float(m.group(1)), LENGTH_UNIT[m.group(2).lower()]


def parse_position(value: str) -> float | None:
    try:
        return float(value) if value not in ("", None) else None
    except ValueError:
        return None


def split_tags(value: str) -> list[str]:
    return [t.strip() for t in (value or "").split(",") if t.strip()]


def split_terminations(value: str) -> list[str]:
    """A cable end can list several ports: '19-LHS,19-RHS'."""
    return [t.strip() for t in (value or "").split(",") if t.strip()]


def clean_serial(value: str) -> str:
    return "" if (value or "").strip().upper() == "NULL" else (value or "").strip()


def to_int(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


# --------------------------------------------------------------------------
# Port-kind inference
# --------------------------------------------------------------------------
_CONSOLE_NAME = re.compile(
    r"^(con|console|con\d+|console\s*\d*|rs-?232|serial|mgmt-con)$", re.IGNORECASE
)
_POWER_INLET_NAME = re.compile(
    r"^(l\d+|psu\s*\d*|ps\s*\d+|pwr\s*\d*|power\s*\d*|inlet.*|feed.*|ac\s*\d*|input.*)$",
    re.IGNORECASE,
)


def is_console_name(port: str) -> bool:
    return bool(_CONSOLE_NAME.match(port.strip()))


def is_panel(counts: dict[str, int]) -> bool:
    """A pass-through device: it has front/rear ports and no interfaces."""
    return counts.get(INTERFACE, 0) == 0 and (
        counts.get(FRONT_PORT, 0) > 0 or counts.get(REAR_PORT, 0) > 0
    )


def infer_port_kind(
    port: str,
    cable_type: str,
    counts: dict[str, int],
    *,
    peer_port: str = "",
    peer_counts: dict[str, int] | None = None,
    same_rack: bool = True,
) -> str:
    """Guess which kind of component `port` is on a device, for one cable end.

    `counts` is the device's own component counts from the device export, keyed by kind.
    The export never says which kind a cable end is, so this is a best guess from the cable
    type, the port's name, what the device has, and what is on the other end.

    A patch panel prints its front and rear ports with the same names ("1".."24"), so the
    same name can be two different ports: the trunk to another panel in another rack lands
    on the rear, a patch lead to a device (or to a panel in the same rack) on the front.
    """
    peer_counts = peer_counts or {}
    name = port.strip()

    if cable_type == "Power":
        has_outlets = counts.get(POWER_OUTLET, 0) > 0
        has_inlets = counts.get(POWER_PORT, 0) > 0
        if has_outlets and not (has_inlets and _POWER_INLET_NAME.match(name)):
            return POWER_OUTLET
        return POWER_PORT

    if is_panel(counts):
        fronts, rears = counts.get(FRONT_PORT, 0), counts.get(REAR_PORT, 0)
        if not fronts:
            return REAR_PORT
        if not rears:
            return FRONT_PORT
        if not name[:1].isdigit():
            return REAR_PORT  # a named port on a numbered panel is the trunk on the back
        if rears > 1 and is_panel(peer_counts) and not same_rack:
            return REAR_PORT
        return FRONT_PORT

    if is_console_name(name) and counts.get(CONSOLE_PORT, 0) > 0:
        return CONSOLE_PORT

    peer_is_console = is_console_name(peer_port) and peer_counts.get(CONSOLE_PORT, 0) > 0
    if peer_is_console and counts.get(CONSOLE_SERVER_PORT, 0) > 0:
        return CONSOLE_SERVER_PORT

    return INTERFACE
