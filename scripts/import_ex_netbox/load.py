"""Read the three CSV exports and turn them into an import plan. No network I/O.

The plan is plain data: which reference objects are needed, which ports must exist on which
device, and which cables can be created. `run.py` writes it to NetBox.
"""

from __future__ import annotations

import collections
import csv
from dataclasses import dataclass, field
from pathlib import Path

from . import mapping as M

RACKS_FILE = "netbox_racks.csv"
DEVICES_FILE = "netbox_devices.csv"
CABLES_FILE = "netbox_cables.csv"

UNNAMED = "Unnamed device"

# Device export column -> port kind, for the per-device component counts.
COUNT_COLUMNS = {
    "Interfaces": M.INTERFACE,
    "Front ports": M.FRONT_PORT,
    "Rear ports": M.REAR_PORT,
    "Console ports": M.CONSOLE_PORT,
    "Console server ports": M.CONSOLE_SERVER_PORT,
    "Power ports": M.POWER_PORT,
    "Power outlets": M.POWER_OUTLET,
}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(handle)]


def component_counts(device: dict[str, str]) -> dict[str, int]:
    return {kind: M.to_int(device.get(col, "")) for col, kind in COUNT_COLUMNS.items()}


@dataclass
class CableEnd:
    device_id: str  # source ID of the device
    ports: list[tuple[str, str]]  # (kind, port name)


@dataclass
class PlannedCable:
    row: dict[str, str]
    a: CableEnd
    b: CableEnd


@dataclass
class Skipped:
    source_id: str
    reason: str
    detail: str = ""


@dataclass
class Dataset:
    racks: list[dict[str, str]]
    devices: list[dict[str, str]]
    cables: list[dict[str, str]]
    # cable-export device label -> device row ("name" and "name (asset tag)" forms)
    device_by_label: dict[str, dict[str, str]] = field(default_factory=dict)
    ambiguous_labels: set[str] = field(default_factory=set)

    @classmethod
    def from_dir(cls, data_dir: Path) -> Dataset:
        ds = cls(
            racks=read_csv(data_dir / RACKS_FILE),
            devices=read_csv(data_dir / DEVICES_FILE),
            cables=read_csv(data_dir / CABLES_FILE),
        )
        ds._index_devices()
        return ds

    def _index_devices(self) -> None:
        seen: dict[str, list[dict[str, str]]] = collections.defaultdict(list)
        for dev in self.devices:
            for label in M.device_labels(dev["Name"], dev["Asset tag"]):
                seen[label].append(dev)
        for label, rows in seen.items():
            if len(rows) == 1:
                self.device_by_label[label] = rows[0]
            else:
                # Several devices print the same way (e.g. "Unnamed device"): a cable naming
                # that label cannot be attached to one of them with any confidence.
                self.ambiguous_labels.add(label)

    # -- reference sets ------------------------------------------------------
    def tags(self) -> list[str]:
        out: set[str] = set()
        for rows in (self.racks, self.devices, self.cables):
            for row in rows:
                out.update(M.split_tags(row.get("Tags", "")))
        return sorted(out)

    def sites(self) -> dict[str, dict[str, str]]:
        """site name -> {"region", "group"} (from device rows, the only place they appear)."""
        out: dict[str, dict[str, str]] = {}
        for dev in self.devices:
            info = out.setdefault(dev["Site"], {"region": "", "group": ""})
            info["region"] = info["region"] or dev["Region"]
            info["group"] = info["group"] or dev["Site Group"]
        for rack in self.racks:
            out.setdefault(rack["Site"], {"region": "", "group": ""})
        out.pop("", None)
        return out

    def locations(self) -> list[tuple[str, str]]:
        pairs = {(r["Site"], r["Location"]) for r in self.racks if r["Location"]}
        pairs |= {(d["Site"], d["Location"]) for d in self.devices if d["Location"]}
        return sorted(pairs)

    def tenants(self) -> dict[str, str]:
        """tenant name -> tenant group name ('' when none)."""
        out: dict[str, str] = {}
        for rows in (self.devices, self.cables):
            for row in rows:
                if row["Tenant"]:
                    out[row["Tenant"]] = out.get(row["Tenant"]) or row.get("Tenant Group", "")
        for rack in self.racks:
            if rack["Tenant"]:
                out.setdefault(rack["Tenant"], "")
        return out

    def device_types(self) -> dict[tuple[str, str], str]:
        """(manufacturer, model) -> subdevice role: 'parent', 'child' or ''.

        A type is a parent when any device of that type is named as someone's parent. It is a
        child when some device of that type sits in a parent's bay and none holds a rack
        position (a 0U bay-mounted type cannot be positioned; a spare of the same model lying
        in a rack without a position is fine).
        """
        parents = {
            self.device_by_label[d["Parent Device"]]["ID"]
            for d in self.devices
            if d["Parent Device"] in self.device_by_label
        }
        usage: dict[tuple[str, str], list[dict[str, str]]] = collections.defaultdict(list)
        for dev in self.devices:
            usage[(dev["Manufacturer"], dev["Type"])].append(dev)
        out: dict[tuple[str, str], str] = {}
        for key, devs in usage.items():
            if any(d["ID"] in parents for d in devs):
                out[key] = "parent"
            elif any(d["Parent Device"] for d in devs) and not any(d["Position"] for d in devs):
                out[key] = "child"
            else:
                out[key] = ""
        return out

    # -- cables ----------------------------------------------------------------
    def plan_cables(self) -> tuple[list[PlannedCable], list[Skipped]]:
        """Decide a kind for every cabled port, then keep the cables NetBox can accept."""
        skipped: list[Skipped] = []
        resolved: list[tuple[dict[str, str], dict[str, str], dict[str, str]]] = []

        for row in self.cables:
            sides = {}
            problem = None
            for side in ("A", "B"):
                label = row[f"Device {side}"]
                if not label:
                    problem = Skipped(
                        row["ID"],
                        "no device on one end",
                        f"side {side}: {row[f'Termination {side}']}",
                    )
                elif label in self.ambiguous_labels:
                    problem = Skipped(row["ID"], "device label matches several devices", label)
                elif label not in self.device_by_label:
                    problem = Skipped(row["ID"], "device not in the device export", label)
                elif not M.split_terminations(row[f"Termination {side}"]):
                    problem = Skipped(
                        row["ID"], "no port named on one end", f"side {side}: {label}"
                    )
                else:
                    sides[side] = self.device_by_label[label]
                if problem:
                    break
            if problem:
                skipped.append(problem)
            else:
                resolved.append((row, sides["A"], sides["B"]))

        planned: list[PlannedCable] = []
        # A port is (device, kind, name): a panel's front "1" and rear "1" are two ports.
        used: dict[tuple[str, str, str], str] = {}  # port -> cable source ID that took it
        # Live cables claim a port before planned or decommissioning ones.
        order = {"Connected": 0, "Planned": 1, "Decommissioning": 2}
        for row, dev_a, dev_b in sorted(
            resolved, key=lambda r: (order.get(r[0]["Status"], 3), int(r[0]["ID"]))
        ):
            devs = {"A": dev_a, "B": dev_b}
            counts = {"A": component_counts(dev_a), "B": component_counts(dev_b)}
            same_rack = (
                bool(row["Rack A"])
                and row["Rack A"] == row["Rack B"]
                and row["Site A"] == row["Site B"]
            )
            ends: dict[str, CableEnd] = {}
            for side, other in (("A", "B"), ("B", "A")):
                peer_ports = M.split_terminations(row[f"Termination {other}"])
                ports = [
                    (
                        M.infer_port_kind(
                            name,
                            row["Type"],
                            counts[side],
                            peer_port=peer_ports[0],
                            peer_counts=counts[other],
                            same_rack=same_rack,
                        ),
                        name,
                    )
                    for name in M.split_terminations(row[f"Termination {side}"])
                ]
                ends[side] = CableEnd(devs[side]["ID"], ports)
            kinds_a = {k for k, _ in ends["A"].ports}
            kinds_b = {k for k, _ in ends["B"].ports}
            if len(kinds_a) > 1 or len(kinds_b) > 1:
                skipped.append(
                    Skipped(row["ID"], "one end mixes port kinds", f"{kinds_a} / {kinds_b}")
                )
                continue
            kind_a, kind_b = next(iter(kinds_a)), next(iter(kinds_b))
            if not M.compatible(kind_a, kind_b):
                skipped.append(
                    Skipped(
                        row["ID"],
                        "inferred port kinds cannot be cabled together",
                        f"{dev_a['Name']} [{row['Termination A']}] as {kind_a} <-> "
                        f"{dev_b['Name']} [{row['Termination B']}] as {kind_b}",
                    )
                )
                continue
            keys = [
                (end.device_id, kind, name) for end in ends.values() for kind, name in end.ports
            ]
            if len(set(keys)) != len(keys):
                skipped.append(
                    Skipped(row["ID"], "cable loops back to the same port", str(keys[0]))
                )
                continue
            taken = next((k for k in keys if k in used), None)
            if taken:
                skipped.append(
                    Skipped(
                        row["ID"],
                        "port already used by another cable",
                        f"device {taken[0]} {taken[1]} {taken[2]} (cable {used[taken]})",
                    )
                )
                continue
            for k in keys:
                used[k] = row["ID"]
            planned.append(PlannedCable(row, ends["A"], ends["B"]))
        return planned, skipped

    def planned_ports(self, planned: list[PlannedCable]) -> dict[str, dict[str, list[str]]]:
        """device source ID -> kind -> port names, for the ports the planned cables need."""
        out: dict[str, dict[str, set[str]]] = collections.defaultdict(
            lambda: collections.defaultdict(set)
        )
        for cable in planned:
            for end in (cable.a, cable.b):
                for kind, name in end.ports:
                    out[end.device_id][kind].add(name)
        return {
            dev: {kind: sorted(names) for kind, names in kinds.items()}
            for dev, kinds in out.items()
        }
