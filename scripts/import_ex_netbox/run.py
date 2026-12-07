"""Write the import plan to NetBox, layer by layer. Idempotent: safe to re-run.

    NETBOX_URL=http://localhost:8001 \\
    NETBOX_SEED_TOKEN=$(cat /path/to/write-token) \\
    ./venv/bin/python -m scripts.import_ex_netbox.run --data-dir /path/to/csvs [--dry-run]

Refuses to run against port 8000 (the demo instance the eval baseline is scored on) and
refuses to guess the URL or token: both must be given explicitly.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from scripts.seed_benchmark_v5.client import NetBoxSeeder, SeedError, chunked

from . import mapping as M
from .load import UNNAMED, Dataset, PlannedCable, Skipped, component_counts

PROTECTED_PORTS = {8000}
PLACEHOLDER_INTERFACE = "mgmt (imported)"
GENERATED_REAR_PORT = "rear (imported)"
IMPORTED_CLUSTER_TYPE = "Imported"
CHUNK = 50

CUSTOM_FIELDS = [
    # name, label, type, object types, description
    (
        "source_id",
        "Source ID",
        "integer",
        ["dcim.rack", "dcim.device", "dcim.cable"],
        "ID of this object in the NetBox the data was exported from.",
    ),
    (
        "combination_key",
        "Combination / Key",
        "text",
        ["dcim.rack"],
        "Rack lock combination or key.",
    ),
    ("physical_cpu_cores", "Physical CPU Cores", "text", ["dcim.device"], ""),
    ("memory", "Memory", "text", ["dcim.device"], ""),
]


class Importer(NetBoxSeeder):
    """NetBoxSeeder plus full-list reads and bulk creates that isolate a bad row."""

    def get_all(self, ep: str, **params: Any) -> list[dict]:
        out: list[dict] = []
        offset = 0
        while True:
            r = self._c.get(f"/api/{ep}/", params={"limit": 500, "offset": offset, **params})
            page = self._check(r, ep, params)
            out.extend(page["results"])
            if not page.get("next"):
                return out
            offset += 500

    def create_each(
        self, ep: str, payloads: list[dict], on_error: Callable[[dict, str], dict | None]
    ) -> list[dict | None]:
        """Create in chunks; when a chunk is refused, retry its rows one by one.

        NetBox bulk POSTs are all-or-nothing, so one bad row would otherwise sink 49 good
        ones. `on_error(payload, message)` may return a corrected payload to try once more.
        Returns one entry per payload, None where it could not be created.
        """
        results: list[dict | None] = []
        for chunk in chunked(payloads, CHUNK):
            try:
                results.extend(self.create_many(ep, chunk))
                continue
            except SeedError:
                pass
            for payload in chunk:
                try:
                    results.append(self.create(ep, payload))
                except SeedError as exc:
                    retry = on_error(payload, str(exc))
                    if retry is None:
                        results.append(None)
                        continue
                    try:
                        results.append(self.create(ep, retry))
                    except SeedError as exc2:
                        on_error({**retry, "_final": True}, str(exc2))
                        results.append(None)
        return results


class Report:
    """Everything that could not be imported as exported, one CSV per subject."""

    def __init__(self) -> None:
        self.rows: dict[str, list[dict[str, str]]] = {"cables": [], "devices": [], "racks": []}

    def add(self, subject: str, source_id: str, reason: str, detail: str = "") -> None:
        self.rows[subject].append({"source_id": source_id, "reason": reason, "detail": detail})

    def write(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        for subject, rows in self.rows.items():
            with (directory / f"not_imported_{subject}.csv").open(
                "w", newline="", encoding="utf-8"
            ) as fh:
                writer = csv.DictWriter(fh, fieldnames=["source_id", "reason", "detail"])
                writer.writeheader()
                writer.writerows(rows)

    def summary(self) -> str:
        lines = ["\n=== not imported as exported ==="]
        for subject, rows in self.rows.items():
            lines.append(f"  {subject}: {len(rows)}")
            reasons: dict[str, int] = {}
            for row in rows:
                reasons[row["reason"]] = reasons.get(row["reason"], 0) + 1
            lines.extend(
                f"    {n:>5}  {reason}"
                for reason, n in sorted(reasons.items(), key=lambda x: -x[1])
            )
        return "\n".join(lines)


def _error_text(message: str) -> str:
    return message.split("response:", 1)[-1].strip()[:300]


def _source_id(obj: dict) -> str:
    value = (obj.get("custom_fields") or {}).get("source_id")
    return "" if value is None else str(value)


def _tags(value: str) -> list[dict[str, str]]:
    return [{"slug": M.slugify(t)} for t in M.split_tags(value)]


def unique_slugs(names: list[str]) -> dict[str, str]:
    """name -> slug, with a numeric suffix where two names slugify alike."""
    out: dict[str, str] = {}
    taken: set[str] = set()
    for name in names:
        base = M.slugify(name)
        slug, n = base, 2
        while slug in taken:
            slug, n = f"{base[:96]}-{n}", n + 1
        taken.add(slug)
        out[name] = slug
    return out


def ensure_named(
    s: Importer, ep: str, names: list[str], extra: Callable[[str], dict] | None = None
) -> dict[str, int]:
    """Get-or-create simple named objects; returns name -> id."""
    existing = {o["name"]: o["id"] for o in s.get_all(ep, brief=1)}
    slugs = unique_slugs(sorted(set(names) | set(existing)))
    todo = [n for n in sorted(set(names)) if n not in existing]
    payloads = [{"name": n, "slug": slugs[n], **(extra(n) if extra else {})} for n in todo]
    for chunk in chunked(payloads, CHUNK):
        for obj in s.create_many(ep, chunk):
            existing[obj["name"]] = obj["id"]
    s.reused[ep] = s.reused.get(ep, 0) + (len(set(names)) - len(todo))
    return existing


# --------------------------------------------------------------------------
# Layers
# --------------------------------------------------------------------------
def layer_reference(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    ensure_named(s, "extras/tags", ds.tags())
    sites = ds.sites()
    regions = ensure_named(s, "dcim/regions", [v["region"] for v in sites.values() if v["region"]])
    groups = ensure_named(s, "dcim/site-groups", [v["group"] for v in sites.values() if v["group"]])
    ensure_named(
        s,
        "dcim/sites",
        list(sites),
        lambda n: {
            "status": "active",
            "region": regions.get(sites[n]["region"]),
            "group": groups.get(sites[n]["group"]),
        },
    )
    site_ids = {o["name"]: o["id"] for o in s.get_all("dcim/sites", brief=1)}

    have = {(o["site"]["id"], o["name"]) for o in s.get_all("dcim/locations")}
    todo = [(site, name) for site, name in ds.locations() if (site_ids[site], name) not in have]
    for chunk in chunked(todo, CHUNK):
        s.create_many(
            "dcim/locations",
            [
                {"name": name, "slug": M.slugify(name), "site": site_ids[site], "status": "active"}
                for site, name in chunk
            ],
        )

    tenants = ds.tenants()
    tgroups = ensure_named(s, "tenancy/tenant-groups", [g for g in tenants.values() if g])
    ensure_named(s, "tenancy/tenants", list(tenants), lambda n: {"group": tgroups.get(tenants[n])})

    ensure_named(
        s,
        "dcim/rack-roles",
        [r["Role"] for r in ds.racks if r["Role"] not in ("", "None")],
        lambda n: {"color": "9e9e9e"},
    )
    ensure_named(s, "dcim/manufacturers", [d["Manufacturer"] for d in ds.devices])
    ensure_named(
        s, "dcim/device-roles", [d["Role"] for d in ds.devices], lambda n: {"color": "9e9e9e"}
    )
    ensure_named(s, "dcim/platforms", [d["Platform"] for d in ds.devices if d["Platform"]])
    ctype = ensure_named(s, "virtualization/cluster-types", [IMPORTED_CLUSTER_TYPE])[
        IMPORTED_CLUSTER_TYPE
    ]
    ensure_named_no_slug(
        s,
        "virtualization/clusters",
        [d["Cluster"] for d in ds.devices if d["Cluster"]],
        {"type": ctype, "status": "active"},
    )


def ensure_named_no_slug(s: Importer, ep: str, names: list[str], extra: dict) -> None:
    existing = {o["name"] for o in s.get_all(ep, brief=1)}
    todo = [n for n in sorted(set(names)) if n not in existing]
    for chunk in chunked([{"name": n, **extra} for n in todo], CHUNK):
        s.create_many(ep, chunk)


def layer_custom_fields(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    existing = {o["name"] for o in s.get_all("extras/custom-fields")}
    for name, label, ftype, object_types, description in CUSTOM_FIELDS:
        if name in existing:
            s.reused["extras/custom-fields"] = s.reused.get("extras/custom-fields", 0) + 1
            continue
        s.create(
            "extras/custom-fields",
            {
                "name": name,
                "label": label,
                "type": ftype,
                "object_types": object_types,
                "description": description,
                "required": False,
            },
        )


def _ids(s: Importer, ep: str) -> dict[str, int]:
    return {o["name"]: o["id"] for o in s.get_all(ep, brief=1)}


def _location_ids(s: Importer) -> dict[tuple[int, str], int]:
    return {(o["site"]["id"], o["name"]): o["id"] for o in s.get_all("dcim/locations")}


def layer_racks(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    sites, tenants, roles = (
        _ids(s, "dcim/sites"),
        _ids(s, "tenancy/tenants"),
        _ids(s, "dcim/rack-roles"),
    )
    locations = _location_ids(s)
    existing = {_source_id(o) for o in s.get_all("dcim/racks")}
    payloads = []
    for r in ds.racks:
        if r["ID"] in existing:
            s.reused["dcim/racks"] = s.reused.get("dcim/racks", 0) + 1
            continue
        custom = {"source_id": int(r["ID"])}
        if r["Combination / Key"]:
            custom["combination_key"] = r["Combination / Key"]
        payloads.append(
            {
                "name": r["Name"],
                "site": sites[r["Site"]],
                "location": locations.get((sites[r["Site"]], r["Location"])),
                "status": M.RACK_STATUS.get(r["Status"], "active"),
                "facility_id": r["Facility ID"] or None,
                "tenant": tenants.get(r["Tenant"]),
                "role": roles.get(r["Role"]),
                "u_height": M.parse_height(r["Height"]) or 42,
                "comments": r["Comments"],
                "tags": _tags(r["Tags"]),
                "custom_fields": custom,
            }
        )

    def on_error(payload: dict, message: str) -> None:
        rep.add(
            "racks",
            str(payload["custom_fields"]["source_id"]),
            "NetBox refused the rack",
            _error_text(message),
        )

    s.create_each("dcim/racks", payloads, on_error)


def layer_device_types(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    manufacturers = _ids(s, "dcim/manufacturers")
    existing = {(o["manufacturer"]["id"], o["model"]): o for o in s.get_all("dcim/device-types")}
    by_manufacturer: dict[str, list[str]] = {}
    for manufacturer, model in ds.device_types():
        by_manufacturer.setdefault(manufacturer, []).append(model)
    payloads = []
    roles = ds.device_types()
    for manufacturer, models in sorted(by_manufacturer.items()):
        slugs = unique_slugs(sorted(models))
        for model in sorted(models):
            role = roles[(manufacturer, model)]
            # The export has no heights: every type is 1U, half depth (so a front and a rear
            # device can share a unit, as they do in the source), 0U for bay children.
            shape = {"u_height": 0 if role == "child" else 1, "subdevice_role": role or None}
            current = existing.get((manufacturers[manufacturer], model))
            if current:
                now = (current.get("subdevice_role") or {}).get("value")
                if now != shape["subdevice_role"]:
                    s.patch("dcim/device-types", current["id"], shape)
                else:
                    s.reused["dcim/device-types"] = s.reused.get("dcim/device-types", 0) + 1
                continue
            payloads.append(
                {
                    "manufacturer": manufacturers[manufacturer],
                    "model": model,
                    "slug": slugs[model],
                    "is_full_depth": False,
                    **shape,
                }
            )
    for chunk in chunked(payloads, CHUNK):
        s.create_many("dcim/device-types", chunk)


def _device_names(ds: Dataset) -> dict[str, str | None]:
    """source ID -> name to import. Unnamed devices get none; clashes get the ID appended."""
    out: dict[str, str | None] = {}
    seen: set[tuple[str, str, str]] = set()
    for d in sorted(ds.devices, key=lambda d: int(d["ID"])):
        if d["Name"] == UNNAMED:
            out[d["ID"]] = None
            continue
        name = d["Name"]
        key = (d["Site"], d["Tenant"], name.lower())
        if key in seen:
            name = f"{name[:55]} #{d['ID']}"
        seen.add((d["Site"], d["Tenant"], name.lower()))
        out[d["ID"]] = name
    return out


def layer_devices(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    sites, tenants = _ids(s, "dcim/sites"), _ids(s, "tenancy/tenants")
    roles, platforms = _ids(s, "dcim/device-roles"), _ids(s, "dcim/platforms")
    clusters = _ids(s, "virtualization/clusters")
    manufacturers = _ids(s, "dcim/manufacturers")
    locations = _location_ids(s)
    types = {(o["manufacturer"]["id"], o["model"]): o["id"] for o in s.get_all("dcim/device-types")}
    racks = {_source_id(o): o["id"] for o in s.get_all("dcim/racks")}
    rack_by_label = {
        (r["Site"], M.rack_label(r["Name"], r["Facility ID"])): r["ID"] for r in ds.racks
    }
    type_roles = ds.device_types()
    names = _device_names(ds)
    existing = {_source_id(o) for o in s.get_all("dcim/devices")}

    payloads = []
    for d in ds.devices:
        if d["ID"] in existing:
            s.reused["dcim/devices"] = s.reused.get("dcim/devices", 0) + 1
            continue
        if names[d["ID"]] != d["Name"] and d["Name"] != UNNAMED:
            rep.add("devices", d["ID"], "name clash within site and tenant: ID appended", d["Name"])
        site_id = sites[d["Site"]]
        rack_id = racks.get(rack_by_label.get((d["Site"], d["Rack"]), "")) if d["Rack"] else None
        if d["Rack"] and rack_id is None:
            rep.add("devices", d["ID"], "rack not found: imported unracked", d["Rack"])
        is_child = type_roles[(d["Manufacturer"], d["Type"])] == "child"
        position = None if is_child else M.parse_position(d["Position"])
        if is_child and d["Position"]:
            rep.add(
                "devices",
                d["ID"],
                "bay-mounted type cannot hold a rack position: position dropped",
                d["Position"],
            )
        custom: dict[str, Any] = {"source_id": int(d["ID"])}
        if d["Physical CPU Cores"]:
            custom["physical_cpu_cores"] = d["Physical CPU Cores"]
        if d["Memory"]:
            custom["memory"] = d["Memory"]
        payloads.append(
            {
                "name": names[d["ID"]],
                "device_type": types[(manufacturers[d["Manufacturer"]], d["Type"])],
                "role": roles[d["Role"]],
                "site": site_id,
                "location": locations.get((site_id, d["Location"])),
                "rack": rack_id,
                "position": position if rack_id else None,
                "face": M.FACE.get(d["Rack face"]) if rack_id and not is_child else None,
                "status": M.DEVICE_STATUS.get(d["Status"], "active"),
                "tenant": tenants.get(d["Tenant"]),
                "platform": platforms.get(d["Platform"]),
                "serial": M.clean_serial(d["Serial number"]),
                "asset_tag": d["Asset tag"] or None,
                "airflow": M.AIRFLOW.get(d["Airflow"]),
                "cluster": clusters.get(d["Cluster"]),
                "description": d["Description"][:200],
                "comments": d["Comments"],
                "tags": _tags(d["Tags"]),
                "custom_fields": custom,
            }
        )

    def on_error(payload: dict, message: str) -> dict | None:
        source = str(payload["custom_fields"]["source_id"])
        if payload.get("_final") or payload.get("position") is None:
            rep.add("devices", source, "NetBox refused the device", _error_text(message))
            return None
        rep.add(
            "devices",
            source,
            "rack position refused: imported in the rack without a position",
            _error_text(message),
        )
        return {**payload, "position": None, "face": None}

    s.create_each("dcim/devices", payloads, on_error)


def _device_ids(s: Importer) -> dict[str, int]:
    """source ID -> NetBox device id."""
    return {_source_id(o): o["id"] for o in s.get_all("dcim/devices") if _source_id(o)}


def layer_bays(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    device_ids = _device_ids(s)
    bays = {(o["device"]["id"], o["name"]): o for o in s.get_all("dcim/device-bays")}
    type_roles = ds.device_types()
    for child in ds.devices:
        label = child["Parent Device"]
        if not label:
            continue
        parent = ds.device_by_label.get(label)
        if parent is None:
            rep.add(
                "devices",
                child["ID"],
                "parent device not identifiable: imported without a parent",
                label,
            )
            continue
        if type_roles[(child["Manufacturer"], child["Type"])] != "child":
            rep.add(
                "devices",
                child["ID"],
                "device type is not bay-mounted: imported without a parent",
                label,
            )
            continue
        parent_id, child_id = device_ids.get(parent["ID"]), device_ids.get(child["ID"])
        if parent_id is None or child_id is None:
            rep.add("devices", child["ID"], "parent or child was not imported", label)
            continue
        name = child["Position (Device Bay)"] or f"bay {child['ID']}"
        bay = bays.get((parent_id, name))
        if bay and (bay.get("installed_device") or {}).get("id") == child_id:
            s.reused["dcim/device-bays"] = s.reused.get("dcim/device-bays", 0) + 1
            continue
        try:
            if bay:
                s.patch("dcim/device-bays", bay["id"], {"installed_device": child_id})
            else:
                bays[(parent_id, name)] = s.create(
                    "dcim/device-bays",
                    {"device": parent_id, "name": name, "installed_device": child_id},
                )
        except SeedError as exc:
            rep.add(
                "devices", child["ID"], "NetBox refused the bay assignment", _error_text(str(exc))
            )


def _components(s: Importer, kind: str) -> dict[tuple[int, str], int]:
    return {(o["device"]["id"], o["name"]): o["id"] for o in s.get_all(M.ENDPOINT[kind], brief=1)}


def layer_ips(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    device_ids = _device_ids(s)
    tenants = _ids(s, "tenancy/tenants")
    interfaces = _components(s, M.INTERFACE)
    wanted = [
        d for d in ds.devices if (d["IPv4 Address"] or d["IPv6 Address"]) and d["ID"] in device_ids
    ]

    todo = [
        {"device": device_ids[d["ID"]], "name": PLACEHOLDER_INTERFACE, "type": "other"}
        for d in wanted
        if (device_ids[d["ID"]], PLACEHOLDER_INTERFACE) not in interfaces
    ]
    for chunk in chunked(todo, CHUNK):
        for obj in s.create_many("dcim/interfaces", chunk):
            interfaces[
                (
                    obj["device"] if isinstance(obj["device"], int) else obj["device"]["id"],
                    obj["name"],
                )
            ] = obj["id"]

    existing = {
        (o["assigned_object_id"], o["address"]): o["id"]
        for o in s.get_all("ipam/ip-addresses")
        if o.get("assigned_object_type") == "dcim.interface"
    }
    for d in wanted:
        device_id = device_ids[d["ID"]]
        iface = interfaces[(device_id, PLACEHOLDER_INTERFACE)]
        primary: dict[str, int] = {}
        for column, field in (("IPv4 Address", "primary_ip4"), ("IPv6 Address", "primary_ip6")):
            address = d[column]
            if not address:
                continue
            ip_id = existing.get((iface, address))
            if ip_id is None:
                try:
                    ip_id = s.create(
                        "ipam/ip-addresses",
                        {
                            "address": address,
                            "status": "active",
                            "tenant": tenants.get(d["Tenant"]),
                            "assigned_object_type": "dcim.interface",
                            "assigned_object_id": iface,
                        },
                    )["id"]
                except SeedError as exc:
                    rep.add(
                        "devices",
                        d["ID"],
                        f"NetBox refused the address {address}",
                        _error_text(str(exc)),
                    )
                    continue
            else:
                s.reused["ipam/ip-addresses"] = s.reused.get("ipam/ip-addresses", 0) + 1
            primary[field] = ip_id
        if primary:
            try:
                s.patch("dcim/devices", device_id, primary)
            except SeedError as exc:
                rep.add(
                    "devices", d["ID"], "NetBox refused the primary address", _error_text(str(exc))
                )


def _port_type(cable_types: set[str]) -> str:
    """Connector for a pass-through port: RJ45 when only twisted pair lands on it."""
    return "8p8c" if cable_types and all(t.startswith("CAT") for t in cable_types) else "other"


def layer_ports(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    planned: list[PlannedCable] = st["planned"]
    device_ids = _device_ids(s)
    by_id = {d["ID"]: d for d in ds.devices}
    needed = ds.planned_ports(planned)

    cable_types: dict[tuple[str, str, str], set[str]] = {}
    for cable in planned:
        for end in (cable.a, cable.b):
            for kind, name in end.ports:
                cable_types.setdefault((end.device_id, kind, name), set()).add(cable.row["Type"])

    def create(kind: str, payloads: list[dict]) -> None:
        for chunk in chunked(payloads, CHUNK):
            s.create_many(M.ENDPOINT[kind], chunk)

    # Simple kinds first.
    for kind in (M.INTERFACE, M.CONSOLE_PORT, M.CONSOLE_SERVER_PORT, M.POWER_PORT, M.POWER_OUTLET):
        have = _components(s, kind)
        payloads = []
        for source, kinds in needed.items():
            for name in kinds.get(kind, []):
                if source in device_ids and (device_ids[source], name) not in have:
                    payload = {"device": device_ids[source], "name": name}
                    if kind == M.INTERFACE:
                        payload["type"] = "other"
                    payloads.append(payload)
        create(kind, payloads)

    # Pass-through ports: every front port needs a rear port behind it.
    #   * a panel with as many rear ports as front ports is modelled 1:1 (front "7" -> rear "7");
    #   * otherwise all fronts share one rear trunk: the named rear port if exactly one is
    #     cabled, else a generated one.
    rear_plan: dict[tuple[str, str], dict] = {}  # (source, rear name) -> {"positions", "types"}
    front_plan: list[tuple[str, str, str, int]] = []  # source, front name, rear name, position
    for source, kinds in needed.items():
        fronts, rears = kinds.get(M.FRONT_PORT, []), kinds.get(M.REAR_PORT, [])
        for name in rears:
            rear_plan[(source, name)] = {
                "positions": 1,
                "types": cable_types.get((source, M.REAR_PORT, name), set()),
            }
        if not fronts:
            continue
        counts = component_counts(by_id[source])
        if counts[M.REAR_PORT] > 1:
            for name in fronts:
                entry = rear_plan.setdefault((source, name), {"positions": 1, "types": set()})
                entry["types"] = entry["types"] | cable_types.get(
                    (source, M.FRONT_PORT, name), set()
                )
                front_plan.append((source, name, name, 1))
        else:
            trunk = rears[0] if len(rears) == 1 else GENERATED_REAR_PORT
            entry = rear_plan.setdefault((source, trunk), {"positions": 1, "types": set()})
            entry["positions"] = min(1024, max(counts[M.FRONT_PORT], len(fronts)))
            for position, name in enumerate(fronts[:1024], start=1):
                front_plan.append((source, name, trunk, position))

    have_rear = _components(s, M.REAR_PORT)
    create(
        M.REAR_PORT,
        [
            {
                "device": device_ids[source],
                "name": name,
                "type": _port_type(info["types"]),
                "positions": info["positions"],
            }
            for (source, name), info in rear_plan.items()
            if source in device_ids and (device_ids[source], name) not in have_rear
        ],
    )
    have_rear = _components(s, M.REAR_PORT)
    have_front = _components(s, M.FRONT_PORT)
    payloads = []
    for source, name, rear_name, position in front_plan:
        if source not in device_ids or (device_ids[source], name) in have_front:
            continue
        rear_id = have_rear.get((device_ids[source], rear_name))
        if rear_id is None and not s.dry_run:
            continue
        payloads.append(
            {
                "device": device_ids[source],
                "name": name,
                "type": _port_type(cable_types.get((source, M.FRONT_PORT, name), set())),
                "rear_port": rear_id if rear_id is not None else -1,
                "rear_port_position": position,
            }
        )
    create(M.FRONT_PORT, payloads)


def layer_cables(s: Importer, ds: Dataset, st: dict, rep: Report) -> None:
    planned: list[PlannedCable] = st["planned"]
    device_ids = _device_ids(s)
    tenants = _ids(s, "tenancy/tenants")
    components = {kind: _components(s, kind) for kind in M.ENDPOINT}
    existing = {_source_id(o) for o in s.get_all("dcim/cables")}

    def terminations(end: Any) -> list[dict] | None:
        device_id = device_ids.get(end.device_id)
        out = []
        for kind, name in end.ports:
            port_id = components[kind].get((device_id, name)) if device_id else None
            if port_id is None:
                if not s.dry_run:
                    return None
                port_id = -1
            out.append({"object_type": M.OBJECT_TYPE[kind], "object_id": port_id})
        return out

    payloads = []
    for cable in planned:
        row = cable.row
        if row["ID"] in existing:
            s.reused["dcim/cables"] = s.reused.get("dcim/cables", 0) + 1
            continue
        a, b = terminations(cable.a), terminations(cable.b)
        if a is None or b is None:
            rep.add("cables", row["ID"], "a port for this cable does not exist in the target", "")
            continue
        payload: dict[str, Any] = {
            "a_terminations": a,
            "b_terminations": b,
            "type": M.CABLE_TYPE.get(row["Type"], ""),
            "status": M.CABLE_STATUS.get(row["Status"], "connected"),
            "label": row["Label"][:100],
            "color": M.parse_color(row["Color"]),
            "tenant": tenants.get(row["Tenant"]),
            "description": row["Description"][:200],
            "comments": row["Comments"],
            "tags": _tags(row["Tags"]),
            "custom_fields": {"source_id": int(row["ID"])},
        }
        length = M.parse_length(row["Length"])
        if length:
            payload["length"], payload["length_unit"] = length
        payloads.append(payload)

    def on_error(payload: dict, message: str) -> None:
        rep.add(
            "cables",
            str(payload["custom_fields"]["source_id"]),
            "NetBox refused the cable",
            _error_text(message),
        )

    s.create_each("dcim/cables", payloads, on_error)


def plan_summary(ds: Dataset, planned: list[PlannedCable]) -> str:
    ports: dict[str, int] = {}
    for kinds in ds.planned_ports(planned).values():
        for kind, names in kinds.items():
            ports[kind] = ports.get(kind, 0) + len(names)
    types = ds.device_types()
    lines = [
        "\n=== plan (nothing written) ===",
        f"  tags {len(ds.tags())}, sites {len(ds.sites())}, locations {len(ds.locations())}, "
        f"tenants {len(ds.tenants())}",
        f"  manufacturers {len({m for m, _ in types})}, device types {len(types)} "
        f"({sum(1 for r in types.values() if r == 'child')} bay-mounted, "
        f"{sum(1 for r in types.values() if r == 'parent')} with bays)",
        f"  racks {len(ds.racks)}, devices {len(ds.devices)}, "
        f"bay children {sum(1 for d in ds.devices if d['Parent Device'])}, "
        f"devices with an address {sum(1 for d in ds.devices if d['IPv4 Address'] or d['IPv6 Address'])}",
        "  ports to create from cable rows: "
        + ", ".join(f"{k} {n}" for k, n in sorted(ports.items())),
        f"  cables {len(planned)} of {len(ds.cables)}",
    ]
    return "\n".join(lines)


LAYERS: list[tuple[str, Callable[[Importer, Dataset, dict, Report], None]]] = [
    ("reference", layer_reference),
    ("custom-fields", layer_custom_fields),
    ("racks", layer_racks),
    ("device-types", layer_device_types),
    ("devices", layer_devices),
    ("bays", layer_bays),
    ("ips", layer_ips),
    ("ports", layer_ports),
    ("cables", layer_cables),
]


def check_target() -> None:
    """Both must be explicit, and the demo instance is off limits."""
    url = os.environ.get("NETBOX_URL", "")
    if not url:
        raise SystemExit(
            "NETBOX_URL must be set explicitly (refusing to default to the demo instance)."
        )
    if not os.environ.get("NETBOX_SEED_TOKEN"):
        raise SystemExit(
            "NETBOX_SEED_TOKEN must be set explicitly (a write-enabled token for the target)."
        )
    parsed = urlparse(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port in PROTECTED_PORTS:
        raise SystemExit(
            f"Refusing to import into {url}: port {port} is the demo instance the evals depend on."
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--data-dir", type=Path, required=True, help="directory holding the three CSV exports"
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        help="where to write the not-imported CSVs (default: <data-dir>/import-report)",
    )
    parser.add_argument(
        "--only",
        choices=[name for name, _ in LAYERS],
        action="append",
        help="run only these layers",
    )
    parser.add_argument("--dry-run", action="store_true", help="read and plan, write nothing")
    args = parser.parse_args(argv)

    check_target()
    ds = Dataset.from_dir(args.data_dir)
    planned, skipped = ds.plan_cables()
    rep = Report()
    skip: Skipped
    for skip in skipped:
        rep.add("cables", skip.source_id, skip.reason, skip.detail)
    print(
        f"read {len(ds.racks)} racks, {len(ds.devices)} devices, {len(ds.cables)} cables; "
        f"{len(planned)} cables can be created, {len(skipped)} cannot"
    )

    s = Importer(dry_run=args.dry_run)
    status = s._c.get("/api/status/")
    if status.status_code != 200:
        raise SystemExit(f"{s.url}/api/status/ -> HTTP {status.status_code}")
    print(
        f"target {s.url} (NetBox {status.json().get('netbox-version')}){' [DRY RUN]' if args.dry_run else ''}"
    )

    state: dict[str, Any] = {"planned": planned}
    if args.dry_run:
        # Later layers look up what earlier ones created, so a dry run cannot walk them on
        # an empty target. It reports the plan instead, and writes nothing.
        s.close()
        print(plan_summary(ds, planned))
        print(rep.summary())
        return 0
    try:
        for name, layer in LAYERS:
            if args.only and name not in args.only:
                continue
            print(f"-- {name}")
            layer(s, ds, state, rep)
    except SeedError as exc:
        print(f"\nSTOPPED: {exc}", file=sys.stderr)
        print(s.summary())
        return 1
    finally:
        s.close()

    print(s.summary())
    print(rep.summary())
    report_dir = args.report_dir or (args.data_dir / "import-report")
    if not args.dry_run:
        rep.write(report_dir)
        print(f"\nreports written to {report_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
