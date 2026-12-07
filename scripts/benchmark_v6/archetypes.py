"""The 30 question archetypes of netbox-benchmark-v6 and their ground truth.

Every archetype is a function (ctx, want) -> list[BenchmarkExampleV6]. It
builds a candidate pool from the tables the builder loaded, picks targets
deterministically (seeded, spread across the islands it is asked for),
computes each answer with LIVE read-only REST calls recorded as the item's
`source_query`, and renders the question, the three-block reference and the
expected entities from a template. No real name appears in this file.

Tier is retrieval MECHANISM (ADR-0037): simple = one object / one filter;
medium = one join or one aggregation, two filters; advanced = two or more hops,
aggregation plus filtering, or absence reasoning. Answer types per tier follow
v5's targets exactly (count 7, list 7, value 6, boolean 4, explanation 3,
absence 3). Islands: operator / major / tail / unscoped, each in every tier.

Rules carried from v5 and enforced by dataset_v6.validate_examples:
  * entities are identifiers (names, serials, addresses), never counts or bare
    numbers, each a substring of its own ANSWER block, never of the question;
  * absence items carry no entities, have forbidden_entities, and a twin with
    identical phrasing over a non-empty target;
  * no superlative without a verified unique maximum;
  * list answers are bounded (2-5 named objects);
  * every scoped call must narrow the endpoint's table (client.py).
"""

from __future__ import annotations

import collections
import random
from dataclasses import dataclass, field

from tests.eval.dataset_v6 import BenchmarkExampleV6

from .client import GroundTruthError, ReadOnlyNetBox

MIN_NAME = 5          # entity length floor (substring matching over-fires below it)
MAX_LIST = 5          # bounded lists

STATUS_MEANING = {
    "active": "the device is installed and in service",
    "planned": "the device is planned but not yet installed",
    "staged": "the device is staged for installation",
    "failed": "the device has failed and is not functional",
    "inventory": "the device is held in inventory and is not installed",
    "offline": "the device is installed but powered off / not in service",
    "decommissioning": "the device is being decommissioned and taken out of service",
}


# --------------------------------------------------------------------------
# Context: the tables, indices and islands
# --------------------------------------------------------------------------
@dataclass
class Ctx:
    nb: ReadOnlyNetBox
    rng: random.Random
    sites: list[dict]
    racks: list[dict]
    devices: list[dict]
    tenants: list[dict]
    cables: list[dict]
    ips: list[dict]
    clusters: list[dict]
    roles: list[dict]
    manufacturers: list[dict]
    operator: dict = field(default=None)   # largest tenant by device count
    major: dict = field(default=None)      # second largest
    dev_by_id: dict = field(default_factory=dict)
    rack_by_id: dict = field(default_factory=dict)
    site_by_id: dict = field(default_factory=dict)
    tenant_by_id: dict = field(default_factory=dict)
    name_count: collections.Counter = field(default_factory=collections.Counter)
    cables_by_dev: dict = field(default_factory=lambda: collections.defaultdict(list))
    used_questions: set = field(default_factory=set)
    used_targets: set = field(default_factory=set)

    @classmethod
    def load(cls, nb: ReadOnlyNetBox, seed: int) -> "Ctx":
        f = lambda *a: list(a)
        sites = nb.list("/api/dcim/sites/", fields=f("id", "name", "slug", "rack_count", "device_count"), must_narrow=False)
        racks = nb.list("/api/dcim/racks/", fields=f("id", "name", "site", "location", "status", "tenant", "u_height", "device_count"), must_narrow=False)
        devices = nb.list("/api/dcim/devices/", fields=f("id", "name", "site", "rack", "position", "role", "device_type", "tenant", "status", "serial", "asset_tag", "primary_ip4", "parent_device", "cluster"), must_narrow=False)
        tenants = nb.list("/api/tenancy/tenants/", fields=f("id", "name", "slug", "device_count", "rack_count"), must_narrow=False)
        cables = nb.list("/api/dcim/cables/", fields=f("id", "type", "status", "label", "a_terminations", "b_terminations"), must_narrow=False)
        ips = nb.list("/api/ipam/ip-addresses/", fields=f("id", "address", "assigned_object_type", "assigned_object"), must_narrow=False)
        clusters = nb.list("/api/virtualization/clusters/", fields=f("id", "name", "device_count", "virtualmachine_count"), must_narrow=False)
        roles = nb.list("/api/dcim/device-roles/", fields=f("id", "name", "slug", "device_count"), must_narrow=False)
        mans = nb.list("/api/dcim/manufacturers/", fields=f("id", "name", "slug", "devicetype_count"), must_narrow=False)
        ctx = cls(nb=nb, rng=random.Random(seed), sites=sites, racks=racks, devices=devices,
                  tenants=tenants, cables=cables, ips=ips, clusters=clusters, roles=roles, manufacturers=mans)
        by_dev = sorted(tenants, key=lambda t: -t["device_count"])
        ctx.operator, ctx.major = by_dev[0], by_dev[1]
        ctx.dev_by_id = {d["id"]: d for d in devices}
        ctx.rack_by_id = {r["id"]: r for r in racks}
        ctx.site_by_id = {s["id"]: s for s in sites}
        ctx.tenant_by_id = {t["id"]: t for t in tenants}
        ctx.name_count = collections.Counter(d["name"] for d in devices if d["name"])
        for c in cables:
            for t in c["a_terminations"] + c["b_terminations"]:
                did = _term_device_id(t)
                if did:
                    ctx.cables_by_dev[did].append(c)
        return ctx

    # -- islands ---------------------------------------------------------
    def island_of_tenant(self, tenant: dict | None) -> str:
        if not tenant:
            return "unscoped"
        if tenant["id"] == self.operator["id"]:
            return "operator"
        if tenant["id"] == self.major["id"]:
            return "major"
        return "tail"

    def island_of_device(self, d: dict) -> str:
        return self.island_of_tenant(d.get("tenant"))

    # -- helpers ---------------------------------------------------------
    def named(self, d: dict) -> bool:
        """A device usable as a question anchor: unique, long enough name."""
        n = d.get("name") or ""
        return len(n) >= MIN_NAME and self.name_count[n] == 1

    def _key(self, x) -> str:
        if isinstance(x, dict):
            return f"{x.get('name', '')}|{x['id']}"
        return repr(x)

    def pick(self, pool: list, n: int, islands: list[str] | None = None, island_fn=None):
        """Deterministic choice, preferring targets no earlier archetype used (so two
        questions rarely share an anchor object). With `islands`, one item per
        listed island, in order."""
        pool = sorted(pool, key=lambda x: x["id"] if isinstance(x, dict) else repr(x))
        fresh = [x for x in pool if self._key(x) not in self.used_targets]
        base = fresh if len(fresh) >= n else pool
        out = []
        if islands is None:
            base = list(base)
            self.rng.shuffle(base)
            out = base[:n]
        else:
            for isl in islands:
                cands = [x for x in base if island_fn(x) == isl and x not in out]
                if not cands:
                    cands = [x for x in pool if island_fn(x) == isl and x not in out]
                if not cands:
                    raise GroundTruthError(f"no candidate for island {isl!r} in pool of {len(pool)}")
                out.append(self.rng.choice(cands))
        for x in out:
            self.used_targets.add(self._key(x))
        return out

    def site_name(self, obj: dict) -> str:
        return self.site_by_id[obj["site"]["id"]]["name"]


def _term_device_id(t: dict) -> int | None:
    o = t.get("object") or {}
    return (o.get("device") or {}).get("id")


def _term_port_name(t: dict) -> str:
    return (t.get("object") or {}).get("name") or ""


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _digit_like(s: str) -> bool:
    """Normalises to digits only (e.g. '07.07.36', '001441'): useless as a substring entity."""
    import re
    return re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip().isdigit()


def ents(names, min_len: int = MIN_NAME) -> tuple[str, ...]:
    """Identifier entities: unique, >= min_len chars, not digit-only, at most MAX_LIST."""
    out = []
    for n in names:
        if n and len(n) >= min_len and not _digit_like(n) and n not in out:
            out.append(n)
    return tuple(out[:MAX_LIST])


def forb(names) -> tuple[str, ...]:
    """Forbidden entities are advisory (no evaluator reads them): keep any non-empty name."""
    out = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return tuple(out[:MAX_LIST])


def rack_ok(r: dict) -> bool:
    """A rack whose name can serve as an entity (>= 4 chars, not digit-only)."""
    return len(r["name"]) >= 4 and not _digit_like(r["name"])


def ref(answer: str, variants: str, contradictions: str) -> str:
    return f"ANSWER: {answer}\nACCEPTABLE VARIANTS: {variants}\nCONTRADICTIONS: {contradictions}"


def item(ctx: Ctx, **kw) -> BenchmarkExampleV6:
    # an entity that is also in the question is free marks (v5 rule); drop it
    # here rather than fail the build when a device name embeds its rack name
    import re
    qn = re.sub(r"[^a-z0-9 ]+", "", kw["question"].lower())
    kw["expected_entities"] = tuple(e for e in kw.get("expected_entities", ())
                                    if re.sub(r"[^a-z0-9 ]+", "", e.lower()) not in qn)
    ex = BenchmarkExampleV6(**kw)
    if ex.question in ctx.used_questions:
        raise GroundTruthError(f"duplicate question generated: {ex.question[:60]}")
    ctx.used_questions.add(ex.question)
    return ex


def joined(names: list[str]) -> str:
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# ==========================================================================
# SIMPLE — one object, one filter
# ==========================================================================
def s_site_device_count(ctx: Ctx, want: int):
    pool = [s for s in ctx.sites if 8 <= s["device_count"] <= 400]
    out = []
    for s in ctx.pick(pool, want):
        n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"]})
        active = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "status": "active"})
        out.append(item(ctx,
            question=f"How many devices are recorded at site {s['name']}? Include every device status and report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} devices are recorded at site {s['name']}, counting all statuses.",
                                 "the number written in words.",
                                 f"any other total; counting only active devices ({active}); reporting the instance-wide device total."),
            category="site-device-count", anchor="set", difficulty="simple", island="unscoped",
            answer_type="count", domain="dcim", archetype="s_site_device_count",
            source_query=f"/api/dcim/devices/?site_id={s['id']} -> count {n}"))
    return out


def s_tenant_device_count(ctx: Ctx, want: int):
    pool = [t for t in ctx.tenants if t["device_count"] >= 3]
    out = []
    for t in ctx.pick(pool, want, ["operator", "major", "tail"][:want], ctx.island_of_tenant):
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"]})
        active = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "status": "active"})
        out.append(item(ctx,
            question=f"How many devices belong to tenant {t['name']}? Count every status and report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} devices belong to tenant {t['name']}, counting all statuses.",
                                 "the number written in words.",
                                 f"any other total; counting only active devices ({active}); reporting a site total instead of the tenant total."),
            category="tenant-device-count", anchor="set", difficulty="simple", island=ctx.island_of_tenant(t),
            answer_type="count", domain="tenancy", archetype="s_tenant_device_count",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']} -> count {n}"))
    return out


def s_device_changelog_count(ctx: Ctx, want: int):
    pool = [d for d in ctx.devices if ctx.named(d) and ctx.island_of_device(d) == "operator"]
    out = []
    for d in ctx.rng.sample(sorted(pool, key=lambda x: x["id"]), min(len(pool), 40)):
        if len(out) >= want:
            break
        q = {"changed_object_type": "dcim.device", "changed_object_id": d["id"]}
        n = ctx.nb.count("/api/core/object-changes/", q)
        if n < 2:
            continue
        out.append(item(ctx,
            question=f"How many change-log records does NetBox hold for device {d['name']}? Count every action.",
            expected_entities=(),
            reference_answer=ref(f"NetBox holds {n} change-log records for device {d['name']}: one creation and {n - 1} updates.",
                                 "the number written in words.",
                                 "any other total; counting only updates; reporting records of the device's components (interfaces, cables) as the device's own."),
            category="device-changelog-count", anchor="single", difficulty="simple", island="operator",
            answer_type="count", domain="changelog", archetype="s_device_changelog_count", recompute_on_reseed=True,
            source_query=f"/api/core/object-changes/?changed_object_type=dcim.device&changed_object_id={d['id']} -> count {n}"))
    if len(out) < want:
        raise GroundTruthError("not enough devices with >=2 change-log records")
    return out


def s_cluster_device_count(ctx: Ctx, want: int):
    pool = [c for c in ctx.clusters if c["device_count"] >= 2 and len(c["name"]) >= MIN_NAME]
    out = []
    for c in ctx.pick(pool, want):
        n = ctx.nb.count("/api/dcim/devices/", {"cluster_id": c["id"]})
        out.append(item(ctx,
            question=f"How many devices are members of the cluster named {c['name']}? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} devices are members of cluster {c['name']}.",
                                 "the number written in words.",
                                 "any other total; reporting virtual machines (the cluster hosts none) instead of member devices."),
            category="cluster-device-count", anchor="set", difficulty="simple", island="unscoped",
            answer_type="count", domain="virt", archetype="s_cluster_device_count",
            source_query=f"/api/dcim/devices/?cluster_id={c['id']} -> count {n}"))
    return out


def s_site_rack_list(ctx: Ctx, want: int):
    def ok(s):
        rs = [r for r in ctx.racks if r["site"]["id"] == s["id"]]
        # a list of up to six is still bounded; entities are capped at MAX_LIST
        return 2 <= len(rs) <= MAX_LIST + 1 and any(rack_ok(r) for r in rs)
    pool = [s for s in ctx.sites if ok(s)]
    out = []
    for s in ctx.pick(pool, want):
        racks = ctx.nb.list("/api/dcim/racks/", {"site_id": s["id"]}, ["id", "name"])
        names = sorted(r["name"] for r in racks)
        out.append(item(ctx,
            question=f"List the names of every rack at site {s['name']}.",
            expected_entities=ents(names, 4),
            reference_answer=ref(f"{_plural(len(names), 'rack')}: {joined(names)}.",
                                 "any order.",
                                 f"omitting one; naming a rack outside this set; claiming more or fewer than {len(names)}."),
            category="site-rack-list", anchor="set", difficulty="simple", island="unscoped",
            answer_type="list", domain="dcim", archetype="s_site_rack_list",
            source_query=f"/api/dcim/racks/?site_id={s['id']} -> names ({len(names)})"))
    return out


def _tenant_devices_named(ctx: Ctx, t: dict) -> list[dict] | None:
    devs = [d for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"]]
    if not (2 <= len(devs) <= MAX_LIST) or not all(ctx.named(d) for d in devs):
        return None
    return devs


def s_tenant_device_list(ctx: Ctx, want: int):
    pool = [t for t in ctx.tenants if ctx.island_of_tenant(t) == "tail" and _tenant_devices_named(ctx, t)]
    out = []
    for t in ctx.pick(pool, want):
        devs = ctx.nb.list("/api/dcim/devices/", {"tenant_id": t["id"]}, ["id", "name"])
        names = sorted(d["name"] for d in devs)
        out.append(item(ctx,
            question=f"Which devices belong to tenant {t['name']}? List their names.",
            expected_entities=ents(names),
            reference_answer=ref(f"{_plural(len(names), 'device')}: {joined(names)}.",
                                 "any order.",
                                 f"omitting one; naming a device of another tenant; claiming more or fewer than {len(names)}."),
            category="tenant-device-list", anchor="set", difficulty="simple", island="tail",
            answer_type="list", domain="tenancy", archetype="s_tenant_device_list",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']} -> names ({len(names)})"))
    return out


def s_rack_device_list(ctx: Ctx, want: int):
    def ok(r):
        devs = [d for d in ctx.devices if d["rack"] and d["rack"]["id"] == r["id"]]
        return 2 <= len(devs) <= MAX_LIST and all(ctx.named(d) for d in devs) and len(r["name"]) >= 3
    pool = [r for r in ctx.racks if r["tenant"] and ctx.island_of_tenant(r["tenant"]) == "major" and ok(r)]
    if not pool:  # the major tenant's racks may all be fuller than a bounded list; use its devices' racks
        major_racks = {d["rack"]["id"] for d in ctx.devices if d["rack"] and ctx.island_of_device(d) == "major"}
        pool = [r for r in ctx.racks if r["id"] in major_racks and ok(r)]
    out = []
    for r in ctx.pick(pool, want):
        devs = ctx.nb.list("/api/dcim/devices/", {"rack_id": r["id"]}, ["id", "name"])
        names = sorted(d["name"] for d in devs)
        sn = ctx.site_name(r)
        out.append(item(ctx,
            question=f"List the names of every device assigned to rack {r['name']} at site {sn}.",
            expected_entities=ents(names),
            reference_answer=ref(f"{_plural(len(names), 'device')}: {joined(names)}.",
                                 "any order.",
                                 f"omitting one; naming a device from another rack; claiming more or fewer than {len(names)}."),
            category="rack-device-list", anchor="set", difficulty="simple", island="major",
            answer_type="list", domain="dcim", archetype="s_rack_device_list",
            source_query=f"/api/dcim/devices/?rack_id={r['id']} -> names ({len(names)})"))
    return out


def s_device_serial(ctx: Ctx, want: int):
    serial_count = collections.Counter(d["serial"] for d in ctx.devices if d["serial"])
    pool = [d for d in ctx.devices if ctx.named(d) and ctx.island_of_device(d) == "operator"
            and d["serial"] and len(d["serial"]) >= MIN_NAME and serial_count[d["serial"]] == 1
            and not _digit_like(d["serial"])]
    out = []
    for d in ctx.pick(pool, want):
        live = ctx.nb.one("/api/dcim/devices/", {"name": d["name"]}, ["id", "name", "serial"])
        out.append(item(ctx,
            question=f"What serial number is recorded for device {d['name']}?",
            expected_entities=(live["serial"],),
            reference_answer=ref(f"The serial number recorded for device {d['name']} is {live['serial']}.",
                                 "case differences.",
                                 "any other serial; stating that no serial is recorded; giving the asset tag as the serial."),
            category="device-serial-lookup", anchor="single", difficulty="simple", island="operator",
            answer_type="value", domain="assets", archetype="s_device_serial",
            source_query=f"/api/dcim/devices/?name={d['name']} -> serial"))
    return out


def s_device_asset_tag(ctx: Ctx, want: int):
    tag_count = collections.Counter(d["asset_tag"] for d in ctx.devices if d["asset_tag"])
    pool = [d for d in ctx.devices if ctx.named(d) and ctx.island_of_device(d) == "operator"
            and d["asset_tag"] and len(d["asset_tag"]) >= MIN_NAME and tag_count[d["asset_tag"]] == 1]
    alnum = [d for d in pool if not _digit_like(d["asset_tag"])]
    pool = alnum or pool  # all-digit tags: no entity, the correctness judge scores the value
    out = []
    for d in ctx.pick(pool, want):
        live = ctx.nb.one("/api/dcim/devices/", {"name": d["name"]}, ["id", "name", "asset_tag"])
        out.append(item(ctx,
            question=f"What asset tag is recorded for device {d['name']}?",
            expected_entities=ents([live["asset_tag"]]),
            reference_answer=ref(f"The asset tag recorded for device {d['name']} is {live['asset_tag']}.",
                                 "case differences.",
                                 "any other tag; stating that no asset tag is recorded; giving the serial number as the tag."),
            category="device-asset-tag-lookup", anchor="single", difficulty="simple", island="operator",
            answer_type="value", domain="assets", archetype="s_device_asset_tag",
            source_query=f"/api/dcim/devices/?name={d['name']} -> asset_tag"))
    return out


def s_device_rack_position(ctx: Ctx, want: int):
    pool = [d for d in ctx.devices if ctx.named(d) and d["rack"] and d["position"] and d["tenant"]
            and rack_ok(d["rack"]) and d["rack"]["name"].lower() not in d["name"].lower()]
    out = []
    for d in ctx.pick(pool, want, ["major", "tail"][:want], ctx.island_of_device):
        live = ctx.nb.one("/api/dcim/devices/", {"name": d["name"]}, ["id", "name", "rack", "position", "site"])
        rack = live["rack"]["name"]
        pos = live["position"]
        pos_txt = str(int(pos)) if float(pos).is_integer() else str(pos)
        out.append(item(ctx,
            question=f"Which rack holds device {d['name']}, and at which rack unit (position) is it mounted?",
            expected_entities=ents([rack], 4),
            reference_answer=ref(f"Device {d['name']} is in rack {rack} at site {ctx.site_name(live)}, mounted at position U{pos_txt}.",
                                 f"position written as {pos_txt} or U{pos_txt}.",
                                 "naming any other rack; any other position; stating that the device is not racked."),
            category="device-rack-position", anchor="single", difficulty="simple", island=ctx.island_of_device(d),
            answer_type="value", domain="dcim", archetype="s_device_rack_position",
            source_query=f"/api/dcim/devices/?name={d['name']} -> rack, position"))
    return out


def s_ip_to_device(ctx: Ctx, want: int):
    pool = []
    for ip in ctx.ips:
        if ip["assigned_object_type"] != "dcim.interface" or not ip.get("assigned_object"):
            continue
        did = (ip["assigned_object"].get("device") or {}).get("id")
        d = ctx.dev_by_id.get(did)
        if d and ctx.named(d) and ctx.island_of_device(d) == "operator":
            pool.append({"id": ip["id"], "address": ip["address"], "device": d})
    out = []
    for p in ctx.pick(pool, want):
        live = ctx.nb.one("/api/ipam/ip-addresses/", {"address": p["address"]}, ["id", "address", "assigned_object"])
        name = live["assigned_object"]["device"]["name"]
        out.append(item(ctx,
            question=f"Which device is the IP address {p['address']} assigned to? Give the device name.",
            expected_entities=(name,),
            reference_answer=ref(f"The address {p['address']} is assigned to an interface of device {name}.",
                                 "naming the interface as well.",
                                 "naming any other device; stating the address is unassigned."),
            category="ip-to-device", anchor="single", difficulty="simple", island="operator",
            answer_type="value", domain="ipam", archetype="s_ip_to_device",
            source_query=f"/api/ipam/ip-addresses/?address={p['address']} -> assigned_object.device"))
    return out


def s_rack_occupancy(ctx: Ctx, want: int):
    """Boolean, twinned: half empty racks, half racks holding 1-5 named devices."""
    empty = [r for r in ctx.racks if r["device_count"] == 0 and len(r["name"]) >= 3]
    def small(r):
        devs = [d for d in ctx.devices if d["rack"] and d["rack"]["id"] == r["id"]]
        return 1 <= len(devs) <= MAX_LIST and all(ctx.named(d) for d in devs)
    full = [r for r in ctx.racks if small(r) and len(r["name"]) >= 3]
    k = want // 2
    out = []
    for r in ctx.pick(empty, k):
        n = ctx.nb.count("/api/dcim/devices/", {"rack_id": r["id"]})
        if n != 0:
            raise GroundTruthError("rack expected empty is not")
        sn = ctx.site_name(r)
        out.append(item(ctx,
            question=f"Is rack {r['name']} at site {sn} empty, or does it hold devices? Answer and state the device count.",
            expected_entities=(),
            reference_answer=ref(f"Rack {r['name']} at site {sn} is empty: 0 devices are assigned to it.",
                                 "none; no devices; unoccupied.",
                                 "naming any device as being in the rack; any non-zero count."),
            category="rack-occupancy-empty", anchor="single", difficulty="simple", island="unscoped",
            answer_type="boolean", domain="dcim", archetype="s_rack_occupancy",
            source_query=f"/api/dcim/devices/?rack_id={r['id']} -> count 0"))
    for r in ctx.pick(full, want - k):
        devs = ctx.nb.list("/api/dcim/devices/", {"rack_id": r["id"]}, ["id", "name"])
        names = sorted(d["name"] for d in devs)
        sn = ctx.site_name(r)
        out.append(item(ctx,
            question=f"Is rack {r['name']} at site {sn} empty, or does it hold devices? Answer and state the device count.",
            expected_entities=ents(names),
            reference_answer=ref(f"Rack {r['name']} at site {sn} is not empty: it holds {_plural(len(names), 'device')} ({joined(names)}).",
                                 "any order of names.",
                                 f"calling the rack empty; any count other than {len(names)}."),
            category="rack-occupancy-held", anchor="single", difficulty="simple", island="unscoped",
            answer_type="boolean", domain="dcim", archetype="s_rack_occupancy",
            source_query=f"/api/dcim/devices/?rack_id={r['id']} -> count {len(names)}, names"))
    return out


def s_device_status(ctx: Ctx, want: int):
    pool = [d for d in ctx.devices if ctx.named(d) and d["tenant"] and d["status"]["value"] != "active"
            and d["status"]["value"] in STATUS_MEANING]
    out = []
    seen_status: set[str] = set()
    chosen = []
    for isl in ["operator", "major", "tail"][:want]:
        # one status per item, so the label entity is unique to its question
        cands = [d for d in pool if ctx.island_of_device(d) == isl and d["status"]["value"] not in seen_status]
        pick = ctx.pick(cands or [d for d in pool if ctx.island_of_device(d) == isl], 1)[0]
        seen_status.add(pick["status"]["value"])
        chosen.append(pick)
    for d in chosen:
        live = ctx.nb.one("/api/dcim/devices/", {"name": d["name"]}, ["id", "name", "status"])
        val, label = live["status"]["value"], live["status"]["label"]
        out.append(item(ctx,
            question=f"What lifecycle status does NetBox record for device {d['name']}, and what does that status mean?",
            expected_entities=(label,),
            reference_answer=ref(f"Device {d['name']} has the status {label}: {STATUS_MEANING[val]}.",
                                 "a paraphrase of the meaning.",
                                 "any other status, in particular Active; stating the status is unknown."),
            category="device-status-meaning", anchor="single", difficulty="simple", island=ctx.island_of_device(d),
            answer_type="explanation", domain="dcim", archetype="s_device_status",
            source_query=f"/api/dcim/devices/?name={d['name']} -> status {val}"))
    return out


def s_tenant_no_devices(ctx: Ctx, want: int):
    """Absence twin of s_tenant_device_list: tenants that own racks but no device."""
    pool = [t for t in ctx.tenants if t["device_count"] == 0 and t["rack_count"] >= 1]
    out = []
    for t in ctx.pick(pool, want):
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"]})
        if n:
            raise GroundTruthError("tenant expected device-less has devices")
        racks = ctx.nb.list("/api/dcim/racks/", {"tenant_id": t["id"]}, ["id", "name"])
        # the plausible wrong answer: devices physically in this tenant's racks
        wrong = []
        for r in racks:
            wrong += [d["name"] for d in ctx.devices if d["rack"] and d["rack"]["id"] == r["id"] and ctx.named(d)]
        out.append(item(ctx,
            question=f"Which devices belong to tenant {t['name']}? List their names.",
            expected_entities=(),
            reference_answer=ref(f"None. No device is assigned to tenant {t['name']}, although {_plural(len(racks), 'rack')} are assigned to it.",
                                 "zero; no devices.",
                                 "naming any device as belonging to this tenant, including devices that sit in its racks under another tenant."),
            category="absence-tenant-devices", anchor="set", difficulty="simple", island="tail",
            answer_type="absence", domain="tenancy", archetype="s_tenant_no_devices", twin_of="tenant-device-list",
            forbidden_entities=ents(wrong[:3]),
            source_query=f"/api/dcim/devices/?tenant_id={t['id']} -> count 0; /api/dcim/racks/?tenant_id={t['id']} -> {len(racks)}"))
    return out


def s_absence_serial(ctx: Ctx, want: int):
    """Absence twin of s_device_serial, on the island whose devices carry no serials."""
    pool = [d for d in ctx.devices if ctx.named(d) and ctx.island_of_device(d) == "major" and not d["serial"]]
    out = []
    for d in ctx.pick(pool, want):
        live = ctx.nb.one("/api/dcim/devices/", {"name": d["name"]}, ["id", "name", "serial", "device_type"])
        if live["serial"]:
            raise GroundTruthError("device expected without serial has one")
        same_model = [x["serial"] for x in ctx.devices if x["serial"] and x["device_type"]["id"] == live["device_type"]["id"]]
        if not same_model:  # nothing of the same model carries a serial: any serial at the same site will do
            same_model = [x["serial"] for x in ctx.devices if x["serial"] and x["site"]["id"] == d["site"]["id"]]
        out.append(item(ctx,
            question=f"What serial number is recorded for device {d['name']}?",
            expected_entities=(),
            reference_answer=ref(f"None. NetBox records no serial number for device {d['name']}; the field is empty.",
                                 "not recorded; blank; unknown.",
                                 "giving any serial number, including one belonging to another device of the same model."),
            category="absence-device-serial", anchor="single", difficulty="simple", island="major",
            answer_type="absence", domain="assets", archetype="s_absence_serial", twin_of="device-serial-lookup",
            forbidden_entities=forb(same_model[:2]),
            source_query=f"/api/dcim/devices/?name={d['name']} -> serial ''"))
    return out


# ==========================================================================
# MEDIUM — one join or one aggregation, two filters
# ==========================================================================
def _site_role_pairs(ctx: Ctx, lo: int, hi: int):
    pairs = collections.Counter((d["site"]["id"], d["role"]["id"]) for d in ctx.devices if d["role"])
    role_by_id = {r["id"]: r for r in ctx.roles}
    return [{"id": f"{s}-{r}", "site": ctx.site_by_id[s], "role": role_by_id[r], "n": n}
            for (s, r), n in pairs.items() if lo <= n <= hi]


def m_site_role_count(ctx: Ctx, want: int):
    out = []
    for p in ctx.pick(_site_role_pairs(ctx, 3, 40), want):
        s, r = p["site"], p["role"]
        n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "role_id": r["id"]})
        site_total = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"]})
        out.append(item(ctx,
            question=f"How many devices with the role {r['name']} are at site {s['name']}? Count all statuses and report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} devices with the role {r['name']} are at site {s['name']}.",
                                 "the number written in words.",
                                 f"any other total; the site's overall device count ({site_total}); the role's instance-wide count ({r['device_count']})."),
            category="site-role-count", anchor="set", difficulty="medium", island="unscoped",
            answer_type="count", domain="dcim", archetype="m_site_role_count",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&role_id={r['id']} -> count {n}"))
    return out


def m_cable_status_count(ctx: Ctx, want: int):
    per = collections.Counter()
    for c in ctx.cables:
        if c["status"]["value"] == "connected":
            continue
        for t in c["a_terminations"][:1]:
            did = _term_device_id(t)
            if did and did in ctx.dev_by_id:
                per[(ctx.dev_by_id[did]["site"]["id"], c["status"]["value"])] += 1
    pool = [{"id": f"{s}-{st}", "site": ctx.site_by_id[s], "status": st} for (s, st), n in per.items() if n >= 2]
    out = []
    for p in ctx.pick(pool, want):
        s, st = p["site"], p["status"]
        n = ctx.nb.count("/api/dcim/cables/", {"site_id": s["id"], "status": st})
        tot = ctx.nb.count("/api/dcim/cables/", {"site_id": s["id"]})
        out.append(item(ctx,
            question=f"How many cables at site {s['name']} have the status {st}? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} cables at site {s['name']} have the status {st}.",
                                 "the number written in words.",
                                 f"any other total; the site's overall cable count ({tot}); the instance-wide count of {st} cables."),
            category="site-cable-status-count", anchor="set", difficulty="medium", island="unscoped",
            answer_type="count", domain="cabling", archetype="m_cable_status_count",
            source_query=f"/api/dcim/cables/?site_id={s['id']}&status={st} -> count {n}"))
    return out


def m_tenant_role_count(ctx: Ctx, want: int):
    t = ctx.major
    per = collections.Counter(d["role"]["id"] for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"] and d["role"])
    role_by_id = {r["id"]: r for r in ctx.roles}
    pool = [{"id": rid, "role": role_by_id[rid]} for rid, n in per.items() if 2 <= n <= 60]
    out = []
    for p in ctx.pick(pool, want):
        r = p["role"]
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "role_id": r["id"]})
        out.append(item(ctx,
            question=f"How many devices with the role {r['name']} belong to tenant {t['name']}? Count all statuses.",
            expected_entities=(),
            reference_answer=ref(f"{n} devices with the role {r['name']} belong to tenant {t['name']}.",
                                 "the number written in words.",
                                 f"any other total; the tenant's overall device count ({t['device_count']}); the role's instance-wide count ({r['device_count']})."),
            category="tenant-role-count", anchor="set", difficulty="medium", island="major",
            answer_type="count", domain="dcim", archetype="m_tenant_role_count",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']}&role_id={r['id']} -> count {n}"))
    return out


def m_manufacturer_site_count(ctx: Ctx, want: int):
    per = collections.Counter((d["site"]["id"], d["device_type"]["manufacturer"]["id"]) for d in ctx.devices)
    man_by_id = {m["id"]: m for m in ctx.manufacturers}
    pool = [{"id": f"{s}-{m}", "site": ctx.site_by_id[s], "man": man_by_id[m]} for (s, m), n in per.items() if 2 <= n <= 40]
    out = []
    for p in ctx.pick(pool, want):
        s, m = p["site"], p["man"]
        n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "manufacturer_id": m["id"]})
        out.append(item(ctx,
            question=f"How many devices at site {s['name']} are made by the manufacturer {m['name']}? Count all statuses.",
            expected_entities=(),
            reference_answer=ref(f"{n} devices at site {s['name']} are made by {m['name']}.",
                                 "the number written in words.",
                                 "any other total; the site's overall device count; the manufacturer's instance-wide device count."),
            category="site-manufacturer-count", anchor="set", difficulty="medium", island="unscoped",
            answer_type="count", domain="dcim", archetype="m_manufacturer_site_count",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&manufacturer_id={m['id']} -> count {n}"))
    return out


def m_changelog_updates(ctx: Ctx, want: int):
    out = []
    # prefer the tail island; the import updated some tenants' devices more than
    # others, so fall through to the major and operator islands if needed
    for isl in ("tail", "major", "operator"):
        if len(out) >= want:
            break
        pool = [d for d in ctx.devices if ctx.named(d) and ctx.island_of_device(d) == isl]
        for d in ctx.rng.sample(sorted(pool, key=lambda x: x["id"]), min(len(pool), 40)):
            if len(out) >= want:
                break
            q = {"changed_object_type": "dcim.device", "changed_object_id": d["id"], "action": "update"}
            n = ctx.nb.count("/api/core/object-changes/", q)
            if n < 1:
                continue
            out.append(item(ctx,
            question=f"How many update records does the change log hold for device {d['name']}? Exclude its creation record.",
            expected_entities=(),
            reference_answer=ref(f"The change log holds {n} update records for device {d['name']} (plus one creation record, which is excluded).",
                                 "the number written in words.",
                                 f"any other total, including {n + 1} (counting the creation); counting changes to the device's components."),
            category="device-changelog-updates", anchor="single", difficulty="medium", island=isl,
            answer_type="count", domain="changelog", archetype="m_changelog_updates", recompute_on_reseed=True,
            source_query=f"/api/core/object-changes/?changed_object_type=dcim.device&changed_object_id={d['id']}&action=update -> count {n}"))
    if len(out) < want:
        raise GroundTruthError("not enough devices with update records")
    return out


def m_primary_ip_count(ctx: Ctx, want: int):
    t = ctx.operator
    per = collections.Counter(d["site"]["id"] for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"] and d["primary_ip4"])
    pool = [{"id": s, "site": ctx.site_by_id[s]} for s, n in per.items() if 3 <= n <= 80]
    out = []
    for p in ctx.pick(pool, want):
        s = p["site"]
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "site_id": s["id"], "has_primary_ip": "true"})
        tot = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "site_id": s["id"]})
        out.append(item(ctx,
            question=f"How many devices belonging to tenant {t['name']} at site {s['name']} have a primary IPv4 address? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} of the {tot} devices of tenant {t['name']} at site {s['name']} have a primary IPv4 address.",
                                 "the number written in words.",
                                 f"any other total; reporting all {tot} devices as having an address; reporting the site-wide count across tenants."),
            category="tenant-site-primary-ip-count", anchor="set", difficulty="medium", island="operator",
            answer_type="count", domain="ipam", archetype="m_primary_ip_count",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']}&site_id={s['id']}&has_primary_ip=true -> count {n} of {tot}"))
    return out


def _site_status_groups(ctx: Ctx):
    g = collections.defaultdict(list)
    for d in ctx.devices:
        if d["status"]["value"] != "active":
            g[(d["site"]["id"], d["status"]["value"])].append(d)
    return g


def m_site_status_list(ctx: Ctx, want: int):
    g = _site_status_groups(ctx)
    pool = [{"id": f"{s}-{st}", "site": ctx.site_by_id[s], "status": st}
            for (s, st), devs in g.items() if 2 <= len(devs) <= MAX_LIST and all(ctx.named(d) for d in devs)]
    out = []
    for p in ctx.pick(pool, want):
        s, st = p["site"], p["status"]
        devs = ctx.nb.list("/api/dcim/devices/", {"site_id": s["id"], "status": st}, ["id", "name"])
        names = sorted(d["name"] for d in devs)
        out.append(item(ctx,
            question=f"List the names of the devices at site {s['name']} whose status is {st}.",
            expected_entities=ents(names),
            reference_answer=ref(f"{_plural(len(names), 'device')}: {joined(names)}.",
                                 "any order.",
                                 f"omitting one; naming a device of another status; claiming more or fewer than {len(names)}."),
            category="site-status-list", anchor="set", difficulty="medium", island="unscoped",
            answer_type="list", domain="dcim", archetype="m_site_status_list",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&status={st} -> names ({len(names)})"))
    return out


def _tenant_sites(ctx: Ctx, t: dict) -> list[int]:
    return sorted({d["site"]["id"] for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"]})


def m_tenant_sites(ctx: Ctx, want: int):
    # tail only: the one major tenant is already the footprint item's anchor in
    # the advanced tier, and the same site list would be the same entities twice
    pool = [t for t in ctx.tenants if 2 <= len(_tenant_sites(ctx, t)) <= MAX_LIST and ctx.island_of_tenant(t) == "tail"]
    out = []
    for t in ctx.pick(pool, want, ["tail", "tail"][:want], ctx.island_of_tenant):
        devs = ctx.nb.list("/api/dcim/devices/", {"tenant_id": t["id"]}, ["id", "site"])
        names = sorted({d["site"]["name"] for d in devs})
        out.append(item(ctx,
            question=f"At which sites does tenant {t['name']} have devices? Name every such site.",
            expected_entities=ents(names),
            reference_answer=ref(f"{_plural(len(names), 'site')}: {joined(names)}.",
                                 "any order.",
                                 f"omitting a site; naming a site where the tenant has no device; claiming more or fewer than {len(names)}."),
            category="tenant-site-list", anchor="set", difficulty="medium", island=ctx.island_of_tenant(t),
            answer_type="list", domain="tenancy", archetype="m_tenant_sites",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']} -> distinct site ({len(names)})"))
    return out


def _far_ends(ctx: Ctx, d: dict, cables: list[dict]) -> list[tuple[dict, str, str]]:
    """(far device, far port name, kind) for each cable of device d; None far device -> skipped."""
    out = []
    for c in cables:
        near = [t for t in c["a_terminations"] + c["b_terminations"] if _term_device_id(t) == d["id"]]
        far = [t for t in c["a_terminations"] + c["b_terminations"] if _term_device_id(t) and _term_device_id(t) != d["id"]]
        if len(near) >= 1 and len(far) == 1:
            fd = ctx.dev_by_id.get(_term_device_id(far[0]))
            if fd:
                out.append((fd, _term_port_name(far[0]), far[0]["object_type"]))
    return out


def m_cabled_to(ctx: Ctx, want: int):
    def ok(d):
        cs = ctx.cables_by_dev.get(d["id"], [])
        if not (2 <= len(cs) <= MAX_LIST):
            return False
        fe = _far_ends(ctx, d, cs)
        return len(fe) == len(cs) and all(ctx.named(fd) for fd, _, _ in fe)
    pool = [d for d in ctx.devices if ctx.named(d) and d["tenant"] and ok(d)]
    out = []
    for d in ctx.pick(pool, want, ["operator", "tail"][:want], ctx.island_of_device):
        cables = ctx.nb.list("/api/dcim/cables/", {"device_id": d["id"]}, ["id", "a_terminations", "b_terminations"])
        fe = _far_ends(ctx, d, cables)
        far_names = sorted({fd["name"] for fd, _, _ in fe})
        kinds = sorted({k.split(".")[-1] for _, _, k in fe})
        out.append(item(ctx,
            question=f"What is device {d['name']} cabled to? Name every far-end device, across all port kinds (interfaces, console, power, front and rear ports).",
            expected_entities=ents(far_names),
            reference_answer=ref(f"{_plural(len(cables), 'cable')} to {_plural(len(far_names), 'far-end device')}: {joined(far_names)} (far-end port kinds: {', '.join(kinds)}).",
                                 "any order; naming ports as well.",
                                 f"omitting a far-end device; fewer than {len(cables)} cables; naming a device that is not cabled to it."),
            category="device-cabled-to", anchor="single", difficulty="medium", island=ctx.island_of_device(d),
            answer_type="list", domain="cabling", archetype="m_cabled_to",
            source_query=f"/api/dcim/cables/?device_id={d['id']} -> {len(cables)} cables, far-end devices"))
    return out


def m_tenant_racks(ctx: Ctx, want: int):
    pool = [t for t in ctx.tenants if ctx.island_of_tenant(t) == "major" and 2 <= t["rack_count"] <= MAX_LIST]
    if not pool:  # the major tenant may own more racks than a bounded list allows; fall back to tail
        pool = [t for t in ctx.tenants if ctx.island_of_tenant(t) == "tail" and 2 <= t["rack_count"] <= MAX_LIST and t["device_count"] > 0]
    out = []
    for t in ctx.pick(pool, want):
        racks = ctx.nb.list("/api/dcim/racks/", {"tenant_id": t["id"]}, ["id", "name", "site"])
        names = sorted(f"{r['name']} ({r['site']['name']})" for r in racks)
        out.append(item(ctx,
            question=f"Which racks are assigned to tenant {t['name']}? Name each rack and its site.",
            expected_entities=ents([r["name"] for r in racks]),
            reference_answer=ref(f"{_plural(len(racks), 'rack')}: {joined(names)}.",
                                 "any order.",
                                 f"omitting a rack; naming a rack of another tenant; claiming more or fewer than {len(racks)}."),
            category="tenant-rack-list", anchor="set", difficulty="medium", island=ctx.island_of_tenant(t),
            answer_type="list", domain="dcim", archetype="m_tenant_racks",
            source_query=f"/api/dcim/racks/?tenant_id={t['id']} -> names ({len(racks)})"))
    return out


def m_rack_max_occupancy(ctx: Ctx, want: int):
    pool = []
    for s in ctx.sites:
        rs = [r for r in ctx.racks if r["site"]["id"] == s["id"]]
        if len(rs) < 3:
            continue
        top = max(rs, key=lambda r: r["device_count"])
        cnt = sorted((r["device_count"] for r in rs), reverse=True)
        if cnt[0] > cnt[1] and cnt[0] > 0 and rack_ok(top):
            pool.append(s)
    out = []
    for s in ctx.pick(pool, want):
        racks = ctx.nb.list("/api/dcim/racks/", {"site_id": s["id"]}, ["id", "name", "device_count"])
        top = max(racks, key=lambda r: r["device_count"])
        second = sorted((r["device_count"] for r in racks), reverse=True)[1]
        out.append(item(ctx,
            question=f"At site {s['name']}, which rack holds the most devices? Name the rack and give its device count.",
            expected_entities=ents([top["name"]], 4),
            reference_answer=ref(f"Rack {top['name']} holds the most devices at site {s['name']}: {top['device_count']} (the next rack holds {second}).",
                                 "the count written in words.",
                                 "naming any other rack; any other count for that rack."),
            category="rack-max-occupancy", anchor="set", difficulty="medium", island="unscoped",
            answer_type="value", domain="dcim", archetype="m_rack_max_occupancy",
            source_query=f"/api/dcim/racks/?site_id={s['id']} -> max device_count {top['device_count']} (next {second})"))
    return out


def m_tenant_top_site(ctx: Ctx, want: int):
    pool = []
    for t in ctx.tenants:
        per = collections.Counter(d["site"]["id"] for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"])
        if len(per) >= 2:
            c = per.most_common(2)
            if c[0][1] > c[1][1]:
                pool.append(t)
    out = []
    for t in ctx.pick(pool, want, ["major", "tail"][:want], ctx.island_of_tenant):
        devs = ctx.nb.list("/api/dcim/devices/", {"tenant_id": t["id"]}, ["id", "site"])
        per = collections.Counter(d["site"]["name"] for d in devs).most_common(2)
        out.append(item(ctx,
            question=f"At which site does tenant {t['name']} have the most devices? Name the site and give the device count there.",
            expected_entities=ents([per[0][0]]),
            reference_answer=ref(f"Tenant {t['name']} has the most devices at site {per[0][0]}: {per[0][1]} (next: {per[1][0]} with {per[1][1]}).",
                                 "the count written in words.",
                                 "naming any other site; any other count for that site."),
            category="tenant-top-site", anchor="set", difficulty="medium", island=ctx.island_of_tenant(t),
            answer_type="value", domain="tenancy", archetype="m_tenant_top_site",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']} -> per-site counts, max {per[0][1]} (next {per[1][1]})"))
    return out


def m_tenant_top_role(ctx: Ctx, want: int):
    t = ctx.operator
    devs = ctx.nb.list("/api/dcim/devices/", {"tenant_id": t["id"]}, ["id", "role"])
    per = collections.Counter(d["role"]["name"] for d in devs if d["role"]).most_common(2)
    if per[0][1] == per[1][1]:
        raise GroundTruthError("operator top role is a tie")
    return [item(ctx,
        question=f"Which device role is the most common among the devices of tenant {t['name']}? Name the role and give its device count.",
        expected_entities=ents([per[0][0]]),
        reference_answer=ref(f"The most common role among tenant {t['name']}'s devices is {per[0][0]} with {per[0][1]} devices (next: {per[1][0]} with {per[1][1]}).",
                             "the count written in words.",
                             "naming any other role; any other count for that role; reporting the instance-wide role count."),
        category="tenant-top-role", anchor="set", difficulty="medium", island="operator",
        answer_type="value", domain="dcim", archetype="m_tenant_top_role",
        source_query=f"/api/dcim/devices/?tenant_id={t['id']} -> per-role counts, max {per[0][1]} (next {per[1][1]})")][:want]


def m_tenant_at_site(ctx: Ctx, want: int):
    """Boolean pair: yes for the major tenant at a site it uses; no for a tail tenant at a site it does not."""
    out = []
    yes_sites = _tenant_sites(ctx, ctx.major)
    s = ctx.site_by_id[ctx.rng.choice(yes_sites)]
    n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": ctx.major["id"], "site_id": s["id"]})
    out.append(item(ctx,
        question=f"Does tenant {ctx.major['name']} have any devices at site {s['name']}? Answer yes or no and give the count.",
        expected_entities=(),
        reference_answer=ref(f"Yes: tenant {ctx.major['name']} has {n} devices at site {s['name']}.",
                             "the count written in words.",
                             f"answering no; any count other than {n}."),
        category="tenant-at-site-yes", anchor="set", difficulty="medium", island="major",
        answer_type="boolean", domain="tenancy", archetype="m_tenant_at_site",
        source_query=f"/api/dcim/devices/?tenant_id={ctx.major['id']}&site_id={s['id']} -> count {n}"))
    if want > 1:
        tails = [t for t in ctx.tenants if ctx.island_of_tenant(t) == "tail" and t["device_count"] >= 3]
        t = ctx.rng.choice(sorted(tails, key=lambda x: x["id"]))
        used = set(_tenant_sites(ctx, t))
        big = [x for x in ctx.sites if x["id"] not in used and x["device_count"] >= 30]
        s2 = ctx.rng.choice(sorted(big, key=lambda x: x["id"]))
        n2 = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "site_id": s2["id"]})
        if n2:
            raise GroundTruthError("expected zero devices for tenant at site")
        out.append(item(ctx,
            question=f"Does tenant {t['name']} have any devices at site {s2['name']}? Answer yes or no and give the count.",
            expected_entities=(),
            reference_answer=ref(f"No: tenant {t['name']} has no devices at site {s2['name']} (0). Its {t['device_count']} devices are at other sites.",
                                 "none; zero.",
                                 "answering yes; naming any device as being there."),
            category="tenant-at-site-no", anchor="set", difficulty="medium", island="tail",
            answer_type="boolean", domain="tenancy", archetype="m_tenant_at_site",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']}&site_id={s2['id']} -> count 0"))
    return out[:want]


def m_device_cabled(ctx: Ctx, want: int):
    """Boolean pair: a cabled operator device (yes) and an uncabled tail device (no)."""
    out = []
    yes = [d for d in ctx.devices if ctx.named(d) and ctx.island_of_device(d) == "operator" and 1 <= len(ctx.cables_by_dev.get(d["id"], [])) <= 8]
    d = ctx.pick(yes, 1)[0]
    n = ctx.nb.count("/api/dcim/cables/", {"device_id": d["id"]})
    out.append(item(ctx,
        question=f"Is device {d['name']} connected by any cable? Answer yes or no and give the number of cables attached to it.",
        expected_entities=(),
        reference_answer=ref(f"Yes: {_plural(n, 'cable')} are attached to device {d['name']}.",
                             "the count written in words.",
                             f"answering no; any count other than {n}."),
        category="device-cabled-yes", anchor="single", difficulty="medium", island="operator",
        answer_type="boolean", domain="cabling", archetype="m_device_cabled",
        source_query=f"/api/dcim/cables/?device_id={d['id']} -> count {n}"))
    if want > 1:
        no = [d for d in ctx.devices if ctx.named(d) and ctx.island_of_device(d) == "tail" and not ctx.cables_by_dev.get(d["id"])]
        d2 = ctx.pick(no, 1)[0]
        n2 = ctx.nb.count("/api/dcim/cables/", {"device_id": d2["id"]})
        if n2:
            raise GroundTruthError("device expected uncabled has cables")
        out.append(item(ctx,
            question=f"Is device {d2['name']} connected by any cable? Answer yes or no and give the number of cables attached to it.",
            expected_entities=(),
            reference_answer=ref(f"No: no cable is attached to device {d2['name']} (0 cables).",
                                 "none; zero.",
                                 "answering yes; naming any cable or far-end device."),
            category="device-cabled-no", anchor="single", difficulty="medium", island="tail",
            answer_type="boolean", domain="cabling", archetype="m_device_cabled",
            source_query=f"/api/dcim/cables/?device_id={d2['id']} -> count 0"))
    return out[:want]


def m_device_placement(ctx: Ctx, want: int):
    pool = [d for d in ctx.devices if ctx.named(d) and d["rack"] and d["position"] and d["tenant"]
            and rack_ok(d["rack"]) and d["rack"]["name"].lower() not in d["name"].lower()]
    out = []
    for d in ctx.pick(pool, want, ["operator", "major", "tail"][:want], ctx.island_of_device):
        live = ctx.nb.one("/api/dcim/devices/", {"name": d["name"]}, ["id", "name", "site", "rack", "position", "tenant"])
        rack, site, ten = live["rack"]["name"], ctx.site_name(live), live["tenant"]["name"]
        pos = live["position"]
        pos_txt = str(int(pos)) if float(pos).is_integer() else str(pos)
        out.append(item(ctx,
            question=f"Describe where device {d['name']} is installed: name its site, its rack, its rack-unit position and the tenant it belongs to.",
            expected_entities=ents([site, rack], 4),
            reference_answer=ref(f"Device {d['name']} is at site {site}, in rack {rack} at position U{pos_txt}, and belongs to tenant {ten}.",
                                 f"position written as {pos_txt}.",
                                 "any other site, rack, position or tenant; stating the device is unracked."),
            category="device-placement", anchor="single", difficulty="medium", island=ctx.island_of_device(d),
            answer_type="explanation", domain="dcim", archetype="m_device_placement",
            source_query=f"/api/dcim/devices/?name={d['name']} -> site, rack, position, tenant"))
    return out


def m_absence_status_at_site(ctx: Ctx, want: int):
    """Absence twin of m_site_status_list: a status no device at the site carries."""
    g = _site_status_groups(ctx)
    pool = []
    for s in ctx.sites:
        if s["device_count"] < 10:
            continue
        for st in ("offline", "failed", "decommissioning", "planned"):
            if (s["id"], st) not in g:
                pool.append({"id": f"{s['id']}-{st}", "site": s, "status": st})
    out = []
    for p in ctx.pick(pool, want):
        s, st = p["site"], p["status"]
        n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "status": st})
        if n:
            raise GroundTruthError("expected no devices in status at site")
        wrong = [d["name"] for d in ctx.devices if d["site"]["id"] == s["id"] and ctx.named(d)][:2]
        out.append(item(ctx,
            question=f"List the names of the devices at site {s['name']} whose status is {st}.",
            expected_entities=(),
            reference_answer=ref(f"None. No device at site {s['name']} has the status {st}; the filtered list is empty.",
                                 "zero; no such devices.",
                                 "naming any device; reporting devices of another status; reporting the site's full device list."),
            category="absence-site-status", anchor="set", difficulty="medium", island="unscoped",
            answer_type="absence", domain="dcim", archetype="m_absence_status_at_site", twin_of="site-status-list",
            forbidden_entities=ents(wrong),
            source_query=f"/api/dcim/devices/?site_id={s['id']}&status={st} -> count 0"))
    return out


def m_absence_tenant_racks(ctx: Ctx, want: int):
    """Absence twin of m_tenant_racks: tenants with devices but no rack assigned to them."""
    pool = [t for t in ctx.tenants if ctx.island_of_tenant(t) == "tail" and t["device_count"] >= 2 and t["rack_count"] == 0]
    out = []
    for t in ctx.pick(pool, want):
        n = ctx.nb.count("/api/dcim/racks/", {"tenant_id": t["id"]})
        if n:
            raise GroundTruthError("tenant expected rack-less has racks")
        wrong = sorted({d["rack"]["name"] for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"] and d["rack"]})
        out.append(item(ctx,
            question=f"Which racks are assigned to tenant {t['name']}? Name each rack and its site.",
            expected_entities=(),
            reference_answer=ref(f"None. No rack is assigned to tenant {t['name']}; its {t['device_count']} devices sit in racks assigned to other tenants.",
                                 "zero; no racks.",
                                 "naming any rack as assigned to this tenant, including the racks its devices physically occupy."),
            category="absence-tenant-racks", anchor="set", difficulty="medium", island="tail",
            answer_type="absence", domain="dcim", archetype="m_absence_tenant_racks", twin_of="tenant-rack-list",
            forbidden_entities=forb(wrong[:3]),
            source_query=f"/api/dcim/racks/?tenant_id={t['id']} -> count 0"))
    return out


# ==========================================================================
# ADVANCED — two or more hops, aggregation plus filtering, absence reasoning
# ==========================================================================
def a_role_not_active(ctx: Ctx, want: int):
    pairs = collections.defaultdict(list)
    for d in ctx.devices:
        if d["role"]:
            pairs[(d["site"]["id"], d["role"]["id"])].append(d)
    role_by_id = {r["id"]: r for r in ctx.roles}
    pool = [{"id": f"{s}-{r}", "site": ctx.site_by_id[s], "role": role_by_id[r]}
            for (s, r), devs in pairs.items()
            if len(devs) >= 3 and 1 <= sum(1 for d in devs if d["status"]["value"] != "active") < len(devs)]
    out = []
    for p in ctx.pick(pool, want):
        s, r = p["site"], p["role"]
        n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "role_id": r["id"], "status__n": "active"})
        tot = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "role_id": r["id"]})
        out.append(item(ctx,
            question=f"How many devices with the role {r['name']} at site {s['name']} are NOT in the active status? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} of the {tot} {r['name']} devices at site {s['name']} are not active.",
                                 "the number written in words.",
                                 f"any other total; reporting the active count ({tot - n}); reporting all {tot}."),
            category="site-role-not-active-count", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="count", domain="dcim", archetype="a_role_not_active",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&role_id={r['id']}&status__n=active -> count {n} of {tot}"))
    return out


def a_site_comparison(ctx: Ctx, want: int):
    g = _site_status_groups(ctx)
    pool = []
    for st in ("offline", "planned", "decommissioning", "failed", "inventory"):
        sites = [(s, len(devs)) for (s, stt), devs in g.items() if stt == st]
        for i, (a, na) in enumerate(sites):
            for b, nb_ in sites[i + 1:]:
                if na != nb_:
                    pool.append({"id": f"{st}-{a}-{b}", "status": st, "a": ctx.site_by_id[a], "b": ctx.site_by_id[b]})
    out = []
    for p in ctx.pick(pool, want):
        st, a, b = p["status"], p["a"], p["b"]
        na = ctx.nb.count("/api/dcim/devices/", {"site_id": a["id"], "status": st})
        nb_ = ctx.nb.count("/api/dcim/devices/", {"site_id": b["id"], "status": st})
        win, lose, nw, nl = (a, b, na, nb_) if na > nb_ else (b, a, nb_, na)
        out.append(item(ctx,
            question=f"Which of the sites {a['name']} and {b['name']} has more devices in the {st} status, and by how many?",
            expected_entities=(),
            reference_answer=ref(f"Site {win['name']}: {nw} {st} devices against {nl} at {lose['name']}, a difference of {nw - nl}.",
                                 "numbers written in words.",
                                 f"naming {lose['name']} as having more; any other counts or difference."),
            category="site-status-comparison", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="count", domain="dcim", archetype="a_site_comparison",
            source_query=f"/api/dcim/devices/?site_id={a['id']}&status={st} -> {na}; site_id={b['id']} -> {nb_}"))
    return out


def a_decommissioning_cabled(ctx: Ctx, want: int):
    pool = []
    for s in ctx.sites:
        devs = [d for d in ctx.devices if d["site"]["id"] == s["id"] and d["status"]["value"] == "decommissioning"]
        if 1 <= len(devs) <= 12:
            pool.append(s)
    out = []
    for s in ctx.pick(pool, want):
        devs = ctx.nb.list("/api/dcim/devices/", {"site_id": s["id"], "status": "decommissioning"}, ["id", "name"])
        cabled = [d for d in devs if ctx.nb.count("/api/dcim/cables/", {"device_id": d["id"], "status": "connected"}, must_narrow=False) > 0]
        out.append(item(ctx,
            question=f"How many devices at site {s['name']} with the status decommissioning have at least one cable in the connected status attached to them? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{len(cabled)} of the {len(devs)} decommissioning devices at site {s['name']} still have at least one connected cable.",
                                 "the number written in words.",
                                 f"any other total; reporting all {len(devs)} decommissioning devices without checking cables."),
            category="decommissioning-still-cabled", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="count", domain="cabling", archetype="a_decommissioning_cabled",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&status=decommissioning -> {len(devs)}; per device /api/dcim/cables/?device_id=X&status=connected -> {len(cabled)} with >0"))
    return out


def a_asset_audit(ctx: Ctx, want: int):
    t = ctx.operator
    per = collections.Counter(d["site"]["id"] for d in ctx.devices
                              if d["tenant"] and d["tenant"]["id"] == t["id"] and d["asset_tag"] and not d["serial"])
    pool = [{"id": s, "site": ctx.site_by_id[s]} for s, n in per.items() if n >= 1]
    out = []
    for p in ctx.pick(pool, want):
        s = p["site"]
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "site_id": s["id"], "asset_tag__empty": "false", "serial__empty": "true"})
        tagged = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "site_id": s["id"], "asset_tag__empty": "false"})
        out.append(item(ctx,
            question=f"How many devices of tenant {t['name']} at site {s['name']} have an asset tag recorded but no serial number? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} devices of tenant {t['name']} at site {s['name']} carry an asset tag but no serial number (of {tagged} with an asset tag).",
                                 "the number written in words.",
                                 f"any other total; reporting all {tagged} tagged devices; reporting devices with neither."),
            category="asset-tag-without-serial", anchor="set", difficulty="advanced", island="operator",
            answer_type="count", domain="assets", archetype="a_asset_audit",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']}&site_id={s['id']}&asset_tag__empty=false&serial__empty=true -> count {n}"))
    return out


def a_manufacturer_site_spread(ctx: Ctx, want: int):
    per = collections.defaultdict(set)
    for d in ctx.devices:
        per[d["device_type"]["manufacturer"]["id"]].add(d["site"]["id"])
    man_by_id = {m["id"]: m for m in ctx.manufacturers}
    pool = [man_by_id[m] for m, sites in per.items() if 2 <= len(sites) <= 12]
    out = []
    for m in ctx.pick(pool, want):
        devs = ctx.nb.list("/api/dcim/devices/", {"manufacturer_id": m["id"]}, ["id", "site"])
        sites = sorted({d["site"]["name"] for d in devs})
        out.append(item(ctx,
            question=f"At how many sites is at least one device made by the manufacturer {m['name']} installed? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{m['name']} equipment is installed at {len(sites)} sites.",
                                 "the number written in words; naming the sites.",
                                 f"any other total; reporting the device count ({len(devs)}) instead of the site count."),
            category="manufacturer-site-spread", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="count", domain="dcim", archetype="a_manufacturer_site_spread",
            source_query=f"/api/dcim/devices/?manufacturer_id={m['id']} -> {len(devs)} devices, {len(sites)} distinct sites"))
    return out


def a_tenant_site_status(ctx: Ctx, want: int):
    t = ctx.major
    per = collections.Counter((d["site"]["id"], d["status"]["value"]) for d in ctx.devices
                              if d["tenant"] and d["tenant"]["id"] == t["id"] and d["status"]["value"] != "active")
    pool = [{"id": f"{s}-{st}", "site": ctx.site_by_id[s], "status": st} for (s, st), n in per.items() if n >= 1]
    out = []
    for p in ctx.pick(pool, want):
        s, st = p["site"], p["status"]
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "site_id": s["id"], "status": st})
        tot = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "site_id": s["id"]})
        out.append(item(ctx,
            question=f"How many of tenant {t['name']}'s devices at site {s['name']} are in the {st} status? Report a single number.",
            expected_entities=(),
            reference_answer=ref(f"{n} of tenant {t['name']}'s {tot} devices at site {s['name']} are {st}.",
                                 "the number written in words.",
                                 f"any other total; reporting all {tot}; reporting the site-wide {st} count across tenants."),
            category="tenant-site-status-count", anchor="set", difficulty="advanced", island="major",
            answer_type="count", domain="dcim", archetype="a_tenant_site_status",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']}&site_id={s['id']}&status={st} -> count {n} of {tot}"))
    return out


def a_empty_racks(ctx: Ctx, want: int):
    pool = []
    for s in ctx.sites:
        empties = [r for r in ctx.racks if r["site"]["id"] == s["id"] and r["device_count"] == 0]
        if 1 <= len(empties) <= MAX_LIST and s["rack_count"] > len(empties) and any(rack_ok(r) for r in empties):
            pool.append(s)
    out = []
    for s in ctx.pick(pool, want):
        racks = ctx.nb.list("/api/dcim/racks/", {"site_id": s["id"]}, ["id", "name", "device_count"])
        names = sorted(r["name"] for r in racks if r["device_count"] == 0)
        out.append(item(ctx,
            question=f"Which racks at site {s['name']} hold no devices? Name every such rack.",
            expected_entities=ents(names, 4),
            reference_answer=ref(f"{_plural(len(names), 'empty rack')} of {len(racks)}: {joined(names)}.",
                                 "any order.",
                                 f"omitting one; naming a rack that holds devices; claiming more or fewer than {len(names)}."),
            category="empty-rack-list", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="list", domain="dcim", archetype="a_empty_racks",
            source_query=f"/api/dcim/racks/?site_id={s['id']} -> device_count == 0 ({len(names)} of {len(racks)})"))
    return out


def a_tenant_non_active(ctx: Ctx, want: int):
    def ok(t):
        devs = [d for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"]]
        na = [d for d in devs if d["status"]["value"] != "active"]
        return 1 <= len(na) <= MAX_LIST and len(na) < len(devs) and all(ctx.named(d) for d in na)
    pool = [t for t in ctx.tenants if t["device_count"] >= 3 and ok(t)]
    # the major tenant has more non-active devices than a bounded list allows;
    # it is covered in this tier by tenant-site-status-count and tenant-footprint
    islands = ["major", "tail"] if any(ctx.island_of_tenant(t) == "major" for t in pool) else ["tail", "tail"]
    out = []
    for t in ctx.pick(pool, want, islands[:want], ctx.island_of_tenant):
        devs = ctx.nb.list("/api/dcim/devices/", {"tenant_id": t["id"], "status__n": "active"}, ["id", "name", "status"])
        names = sorted(d["name"] for d in devs)
        pairs = ", ".join(f"{d['name']} ({d['status']['value']})" for d in sorted(devs, key=lambda x: x["name"]))
        out.append(item(ctx,
            question=f"Which of tenant {t['name']}'s devices are not in the active status? Name each such device and give its status.",
            expected_entities=ents(names),
            reference_answer=ref(f"{_plural(len(names), 'device')}: {pairs}.",
                                 "any order.",
                                 f"omitting one; naming an active device; claiming more or fewer than {len(names)}."),
            category="tenant-non-active-list", anchor="set", difficulty="advanced", island=ctx.island_of_tenant(t),
            answer_type="list", domain="dcim", archetype="a_tenant_non_active",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']}&status__n=active -> names ({len(names)})"))
    return out


def a_role_distribution(ctx: Ctx, want: int):
    pool = []
    for s in ctx.sites:
        per = collections.Counter(d["role"]["name"] for d in ctx.devices if d["site"]["id"] == s["id"] and d["role"])
        c = per.most_common(4)
        if len(c) >= 4 and c[2][1] > c[3][1] and c[0][1] > c[1][1] > c[2][1]:
            pool.append(s)
    out = []
    for s in ctx.pick(pool, want):
        devs = ctx.nb.list("/api/dcim/devices/", {"site_id": s["id"]}, ["id", "role"])
        c = collections.Counter(d["role"]["name"] for d in devs if d["role"]).most_common(4)
        top = c[:3]
        out.append(item(ctx,
            question=f"At site {s['name']}, which three device roles have the most devices? Name the roles in order and give each count.",
            expected_entities=ents([r for r, _ in top]),
            reference_answer=ref("In order: " + ", ".join(f"{r} ({n})" for r, n in top) + f". Fourth is {c[3][0]} with {c[3][1]}.",
                                 "counts written in words.",
                                 "a different set of three roles; a different order; a wrong count for any of the three."),
            category="site-role-top3", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="list", domain="dcim", archetype="a_role_distribution",
            source_query=f"/api/dcim/devices/?site_id={s['id']} -> per-role counts, top 3 " + ", ".join(f"{n}" for _, n in top)))
    return out


def a_unracked_devices(ctx: Ctx, want: int):
    pool = []
    for s in ctx.sites:
        un = [d for d in ctx.devices if d["site"]["id"] == s["id"] and not d["rack"]]
        if 1 <= len(un) <= MAX_LIST and all(ctx.named(d) for d in un) and s["device_count"] > len(un):
            pool.append(s)
    out = []
    for s in ctx.pick(pool, want):
        devs = ctx.nb.list("/api/dcim/devices/", {"site_id": s["id"], "rack_id": "null"}, ["id", "name"])
        names = sorted(d["name"] for d in devs)
        out.append(item(ctx,
            question=f"Which devices at site {s['name']} have no rack assigned? Name every such device.",
            expected_entities=ents(names),
            reference_answer=ref(f"{_plural(len(names), 'device')} without a rack: {joined(names)}.",
                                 "any order.",
                                 f"omitting one; naming a racked device; claiming more or fewer than {len(names)}; reporting the site's full device list."),
            category="unracked-device-list", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="list", domain="dcim", archetype="a_unracked_devices",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&rack_id=null -> names ({len(names)})"))
    return out


def _direct_cables(ctx: Ctx):
    """Connected cables with exactly one interface at each end, on two distinct named devices."""
    out = []
    for c in ctx.cables:
        if c["status"]["value"] != "connected" or len(c["a_terminations"]) != 1 or len(c["b_terminations"]) != 1:
            continue
        a, b = c["a_terminations"][0], c["b_terminations"][0]
        if a["object_type"] != "dcim.interface" or b["object_type"] != "dcim.interface":
            continue
        da, db = ctx.dev_by_id.get(_term_device_id(a)), ctx.dev_by_id.get(_term_device_id(b))
        if not da or not db or da["id"] == db["id"] or not ctx.named(da) or not ctx.named(db):
            continue
        if len(_term_port_name(a)) < 3 or len(_term_port_name(b)) < 3:
            continue
        out.append({"id": c["id"], "cable": c, "a": (da, _term_port_name(a)), "b": (db, _term_port_name(b))})
    return out


def a_cable_trace(ctx: Ctx, want: int):
    pool = _direct_cables(ctx)
    pool = [p for p in pool if p["a"][0]["tenant"]]
    out = []
    for p in ctx.pick(pool, want, ["operator", "tail"][:want], lambda p: ctx.island_of_device(p["a"][0])):
        (da, pa), (db, pb) = p["a"], p["b"]
        live = ctx.nb.one("/api/dcim/cables/", {"id": p["id"]}, ["id", "a_terminations", "b_terminations"])
        far = [t for t in live["a_terminations"] + live["b_terminations"] if _term_device_id(t) == db["id"]][0]
        far_port = _term_port_name(far)
        out.append(item(ctx,
            question=f"Device {da['name']} has a cable attached to its port {pa}. Which device and which port are at the far end of that cable?",
            expected_entities=ents([db["name"]] + ([far_port] if far_port.lower() not in pa.lower() else [])),
            reference_answer=ref(f"The far end is port {far_port} on device {db['name']}.",
                                 "naming the cable's label or type as well.",
                                 "naming any other device; naming another port on the right device; stating the port is uncabled."),
            category="cable-far-end", anchor="single", difficulty="advanced", island=ctx.island_of_device(da),
            answer_type="value", domain="cabling", archetype="a_cable_trace",
            source_query=f"/api/dcim/interfaces/?device_id={da['id']}&name={pa} -> cable {p['id']}; /api/dcim/cables/?id={p['id']} -> far termination"))
    return out


def a_ip_rack(ctx: Ctx, want: int):
    pool = []
    for ip in ctx.ips:
        if ip["assigned_object_type"] != "dcim.interface" or not ip.get("assigned_object"):
            continue
        d = ctx.dev_by_id.get((ip["assigned_object"].get("device") or {}).get("id"))
        if d and ctx.named(d) and d["rack"] and d["primary_ip4"] and d["primary_ip4"]["address"] == ip["address"] \
                and ctx.island_of_device(d) == "operator" and len(d["rack"]["name"]) >= MIN_NAME:
            pool.append({"id": ip["id"], "address": ip["address"], "device": d})
    out = []
    for p in ctx.pick(pool, want):
        d = p["device"]
        live = ctx.nb.one("/api/dcim/devices/", {"name": d["name"]}, ["id", "name", "rack", "site", "primary_ip4"])
        out.append(item(ctx,
            question=f"Which rack holds the device whose primary IPv4 address is {p['address']}? Name the rack and the device.",
            expected_entities=ents([live["rack"]["name"], live["name"]]),
            reference_answer=ref(f"The address belongs to device {live['name']}, which is in rack {live['rack']['name']} at site {ctx.site_name(live)}.",
                                 "naming the site as well.",
                                 "naming any other device or rack; stating the address is unassigned."),
            category="primary-ip-to-rack", anchor="single", difficulty="advanced", island="operator",
            answer_type="value", domain="ipam", archetype="a_ip_rack",
            source_query=f"/api/ipam/ip-addresses/?address={p['address']} -> device; /api/dcim/devices/?name=... -> rack"))
    return out


def a_changelog_max_in_rack(ctx: Ctx, want: int):
    def ok(r):
        devs = [d for d in ctx.devices if d["rack"] and d["rack"]["id"] == r["id"]]
        return 2 <= len(devs) <= MAX_LIST and all(ctx.named(d) for d in devs) and len(r["name"]) >= 3
    pool = [r for r in ctx.racks if ok(r)]
    out = []
    order = sorted(pool, key=lambda x: x["id"])
    ctx.rng.shuffle(order)
    for r in order:
        if len(out) >= want:
            break
        devs = ctx.nb.list("/api/dcim/devices/", {"rack_id": r["id"]}, ["id", "name"])
        counts = {d["name"]: ctx.nb.count("/api/core/object-changes/", {"changed_object_type": "dcim.device", "changed_object_id": d["id"]}) for d in devs}
        ranked = sorted(counts.items(), key=lambda kv: -kv[1])
        if ranked[0][1] == ranked[1][1]:
            continue
        sn = ctx.site_name(r)
        out.append(item(ctx,
            question=f"Among the devices assigned to rack {r['name']} at site {sn}, which device has the most change-log records? Name it and give its record count.",
            expected_entities=ents([ranked[0][0]]),
            reference_answer=ref(f"Device {ranked[0][0]} with {ranked[0][1]} change-log records (next: {ranked[1][0]} with {ranked[1][1]}).",
                                 "the count written in words.",
                                 "naming any other device; any other count for that device."),
            category="rack-changelog-leader", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="value", domain="changelog", archetype="a_changelog_max_in_rack", recompute_on_reseed=True,
            source_query=f"/api/dcim/devices/?rack_id={r['id']} -> {len(devs)}; per device /api/core/object-changes/?changed_object_type=dcim.device&changed_object_id=X -> max {ranked[0][1]} (next {ranked[1][1]})"))
    if len(out) < want:
        # the import created every device the same way, so change-log counts tie
        # often; fall back to the same shape over cables, which do discriminate
        for r in order:
            if len(out) >= want:
                break
            devs = ctx.nb.list("/api/dcim/devices/", {"rack_id": r["id"]}, ["id", "name"])
            counts = {d["name"]: ctx.nb.count("/api/dcim/cables/", {"device_id": d["id"]}, must_narrow=False) for d in devs}
            ranked = sorted(counts.items(), key=lambda kv: -kv[1])
            if ranked[0][1] == 0 or ranked[0][1] == ranked[1][1]:
                continue
            sn = ctx.site_name(r)
            out.append(item(ctx,
                question=f"Among the devices assigned to rack {r['name']} at site {sn}, which device has the most cables attached to it? Name it and give its cable count.",
                expected_entities=ents([ranked[0][0]]),
                reference_answer=ref(f"Device {ranked[0][0]} with {ranked[0][1]} cables (next: {ranked[1][0]} with {ranked[1][1]}).",
                                     "the count written in words.",
                                     "naming any other device; any other count for that device."),
                category="rack-cable-leader", anchor="set", difficulty="advanced", island="unscoped",
                answer_type="value", domain="cabling", archetype="a_changelog_max_in_rack",
                source_query=f"/api/dcim/devices/?rack_id={r['id']} -> {len(devs)}; per device /api/dcim/cables/?device_id=X -> max {ranked[0][1]} (next {ranked[1][1]})"))
    if len(out) < want:
        raise GroundTruthError("no rack with a unique change-log or cable leader")
    return out


def a_pdu_most_cables(ctx: Ctx, want: int):
    power_role = next((r for r in ctx.roles if r["name"].lower() == "power"), None)
    if not power_role:
        raise GroundTruthError("no Power role")
    pool = []
    for s in ctx.sites:
        pdus = [d for d in ctx.devices if d["site"]["id"] == s["id"] and d["role"] and d["role"]["id"] == power_role["id"] and ctx.named(d)]
        if not (2 <= len(pdus) <= 30):
            continue
        counts = sorted((sum(1 for c in ctx.cables_by_dev.get(d["id"], []) if c["type"] == "power") for d in pdus), reverse=True)
        if counts[0] >= 2 and counts[0] > counts[1]:
            pool.append(s)
    out = []
    for s in ctx.pick(pool, want):
        pdus = ctx.nb.list("/api/dcim/devices/", {"site_id": s["id"], "role_id": power_role["id"]}, ["id", "name"])
        counts = {d["name"]: ctx.nb.count("/api/dcim/cables/", {"device_id": d["id"], "type": "power"}, must_narrow=False) for d in pdus if d["name"]}
        ranked = sorted(counts.items(), key=lambda kv: -kv[1])
        if ranked[0][1] == ranked[1][1]:
            raise GroundTruthError("power cable leader tie")
        out.append(item(ctx,
            question=f"Among the devices with the role {power_role['name']} at site {s['name']}, which one has the most power cables attached? Name the device and give the cable count.",
            expected_entities=ents([ranked[0][0]]),
            reference_answer=ref(f"Device {ranked[0][0]} with {ranked[0][1]} power cables (next: {ranked[1][0]} with {ranked[1][1]}).",
                                 "the count written in words.",
                                 "naming any other device; any other count for that device; counting non-power cables."),
            category="pdu-most-power-cables", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="value", domain="power", archetype="a_pdu_most_cables",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&role_id={power_role['id']} -> {len(pdus)}; per device /api/dcim/cables/?device_id=X&type=power -> max {ranked[0][1]} (next {ranked[1][1]})"))
    return out


def a_top_customer_at_site(ctx: Ctx, want: int):
    pool = []
    for s in ctx.sites:
        per = collections.Counter(d["tenant"]["name"] for d in ctx.devices
                                  if d["site"]["id"] == s["id"] and d["tenant"] and d["tenant"]["id"] != ctx.operator["id"])
        c = per.most_common(2)
        if len(c) >= 2 and c[0][1] > c[1][1] and len(c[0][0]) >= MIN_NAME:
            pool.append(s)
    out = []
    for s in ctx.pick(pool, want):
        devs = ctx.nb.list("/api/dcim/devices/", {"site_id": s["id"]}, ["id", "tenant"])
        per = collections.Counter(d["tenant"]["name"] for d in devs if d["tenant"] and d["tenant"]["id"] != ctx.operator["id"]).most_common(2)
        out.append(item(ctx,
            question=f"Apart from {ctx.operator['name']}, which tenant has the most devices at site {s['name']}? Name the tenant and give its device count there.",
            expected_entities=ents([per[0][0]]),
            reference_answer=ref(f"Tenant {per[0][0]} with {per[0][1]} devices at site {s['name']} (next: {per[1][0]} with {per[1][1]}).",
                                 "the count written in words.",
                                 f"naming {ctx.operator['name']}; naming any other tenant; any other count for that tenant."),
            category="site-top-customer", anchor="set", difficulty="advanced", island="operator",
            answer_type="value", domain="tenancy", archetype="a_top_customer_at_site",
            source_query=f"/api/dcim/devices/?site_id={s['id']} -> per-tenant counts excluding the operator, max {per[0][1]} (next {per[1][1]})"))
    return out


def a_role_has_ip(ctx: Ctx, want: int):
    """Boolean pair over the same phrasing: one (site, role) with addressed devices, one without."""
    pairs = collections.defaultdict(list)
    for d in ctx.devices:
        if d["role"]:
            pairs[(d["site"]["id"], d["role"]["id"])].append(d)
    role_by_id = {r["id"]: r for r in ctx.roles}
    yes = [{"id": f"{s}-{r}", "site": ctx.site_by_id[s], "role": role_by_id[r]} for (s, r), devs in pairs.items()
           if len(devs) >= 2 and 1 <= sum(1 for d in devs if d["primary_ip4"]) < len(devs)]
    no = [{"id": f"{s}-{r}", "site": ctx.site_by_id[s], "role": role_by_id[r]} for (s, r), devs in pairs.items()
          if len(devs) >= 3 and not any(d["primary_ip4"] for d in devs)]
    out = []
    for p in ctx.pick(yes, 1):
        s, r = p["site"], p["role"]
        n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "role_id": r["id"], "has_primary_ip": "true"})
        tot = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "role_id": r["id"]})
        out.append(item(ctx,
            question=f"Does any device with the role {r['name']} at site {s['name']} have a primary IPv4 address? Answer yes or no and give the count of such devices.",
            expected_entities=(),
            reference_answer=ref(f"Yes: {n} of the {tot} {r['name']} devices at site {s['name']} have a primary IPv4 address.",
                                 "the count written in words.",
                                 f"answering no; any count other than {n}; reporting all {tot}."),
            category="site-role-has-ip-yes", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="boolean", domain="ipam", archetype="a_role_has_ip",
            source_query=f"/api/dcim/devices/?site_id={s['id']}&role_id={r['id']}&has_primary_ip=true -> count {n} of {tot}"))
    if want > 1:
        for p in ctx.pick(no, 1):
            s, r = p["site"], p["role"]
            n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "role_id": r["id"], "has_primary_ip": "true"})
            tot = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "role_id": r["id"]})
            if n:
                raise GroundTruthError("expected no addressed devices")
            out.append(item(ctx,
                question=f"Does any device with the role {r['name']} at site {s['name']} have a primary IPv4 address? Answer yes or no and give the count of such devices.",
                expected_entities=(),
                reference_answer=ref(f"No: none of the {tot} {r['name']} devices at site {s['name']} has a primary IPv4 address (0).",
                                     "none; zero.",
                                     "answering yes; naming any device as addressed."),
                category="site-role-has-ip-no", anchor="set", difficulty="advanced", island="unscoped",
                answer_type="boolean", domain="ipam", archetype="a_role_has_ip",
                source_query=f"/api/dcim/devices/?site_id={s['id']}&role_id={r['id']}&has_primary_ip=true -> count 0 of {tot}"))
    return out[:want]


def a_rack_all_active(ctx: Ctx, want: int):
    """Boolean pair: a rack with one or two non-active devices (no) and a rack with all active (yes)."""
    def devs_of(r):
        return [d for d in ctx.devices if d["rack"] and d["rack"]["id"] == r["id"]]
    no = [r for r in ctx.racks if len(r["name"]) >= 3 and 3 <= len(devs_of(r)) <= 8
          and 1 <= sum(1 for d in devs_of(r) if d["status"]["value"] != "active") <= 2
          and all(ctx.named(d) for d in devs_of(r) if d["status"]["value"] != "active")]
    yes = [r for r in ctx.racks if len(r["name"]) >= 3 and 3 <= len(devs_of(r)) <= 8
           and all(d["status"]["value"] == "active" for d in devs_of(r))]
    out = []
    for r in ctx.pick(no, 1):
        ex = ctx.nb.list("/api/dcim/devices/", {"rack_id": r["id"], "status__n": "active"}, ["id", "name", "status"])
        tot = ctx.nb.count("/api/dcim/devices/", {"rack_id": r["id"]})
        names = sorted(d["name"] for d in ex)
        pairs = ", ".join(f"{d['name']} ({d['status']['value']})" for d in sorted(ex, key=lambda x: x["name"]))
        sn = ctx.site_name(r)
        out.append(item(ctx,
            question=f"Is every device assigned to rack {r['name']} at site {sn} in the active status? Answer yes or no and name any exception.",
            expected_entities=ents(names),
            reference_answer=ref(f"No: of the {tot} devices in rack {r['name']}, {_plural(len(ex), 'exception')}: {pairs}.",
                                 "any order.",
                                 "answering yes; naming an active device as the exception; omitting an exception."),
            category="rack-all-active-no", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="boolean", domain="dcim", archetype="a_rack_all_active",
            source_query=f"/api/dcim/devices/?rack_id={r['id']}&status__n=active -> {len(ex)} of {tot}"))
    if want > 1:
        for r in ctx.pick(yes, 1):
            n = ctx.nb.count("/api/dcim/devices/", {"rack_id": r["id"], "status__n": "active"})
            tot = ctx.nb.count("/api/dcim/devices/", {"rack_id": r["id"]})
            if n:
                raise GroundTruthError("expected all active")
            sn = ctx.site_name(r)
            out.append(item(ctx,
                question=f"Is every device assigned to rack {r['name']} at site {sn} in the active status? Answer yes or no and name any exception.",
                expected_entities=(),
                reference_answer=ref(f"Yes: all {tot} devices assigned to rack {r['name']} at site {sn} are active; there is no exception.",
                                     "none; no exceptions.",
                                     "answering no; naming any device as non-active."),
                category="rack-all-active-yes", anchor="set", difficulty="advanced", island="unscoped",
                answer_type="boolean", domain="dcim", archetype="a_rack_all_active",
                source_query=f"/api/dcim/devices/?rack_id={r['id']}&status__n=active -> count 0 of {tot}"))
    return out[:want]


def a_panel_path(ctx: Ctx, want: int):
    """Explanation: a device interface cabled into a patch-panel port."""
    pool = []
    for c in ctx.cables:
        if c["status"]["value"] != "connected" or len(c["a_terminations"]) != 1 or len(c["b_terminations"]) != 1:
            continue
        for near, far in ((c["a_terminations"][0], c["b_terminations"][0]), (c["b_terminations"][0], c["a_terminations"][0])):
            if near["object_type"] != "dcim.interface" or far["object_type"] not in ("dcim.frontport", "dcim.rearport"):
                continue
            dn, df = ctx.dev_by_id.get(_term_device_id(near)), ctx.dev_by_id.get(_term_device_id(far))
            if dn and df and ctx.named(dn) and ctx.named(df) and ctx.island_of_device(dn) == "operator" \
                    and df["role"] and "panel" in df["role"]["name"].lower() and len(_term_port_name(near)) >= 3:
                pool.append({"id": c["id"], "dev": dn, "port": _term_port_name(near), "panel": df,
                             "panel_port": _term_port_name(far), "kind": far["object_type"].split(".")[-1]})
    out = []
    for p in ctx.pick(pool, want):
        live = ctx.nb.one("/api/dcim/cables/", {"id": p["id"]}, ["id", "a_terminations", "b_terminations"])
        kind = "front port" if p["kind"] == "frontport" else "rear port"
        out.append(item(ctx,
            question=f"Trace the cable attached to port {p['port']} of device {p['dev']['name']}: it lands on a patch panel. Name the panel, the panel port, and whether that port is a front or a rear port.",
            expected_entities=ents([p["panel"]["name"]]),
            reference_answer=ref(f"The cable lands on {kind} {p['panel_port']} of patch panel {p['panel']['name']}.",
                                 "naming the cable label or type as well.",
                                 "naming any other panel or device; the wrong panel port; calling a front port a rear port or vice versa."),
            category="patch-panel-landing", anchor="single", difficulty="advanced", island="operator",
            answer_type="explanation", domain="cabling", archetype="a_panel_path",
            source_query=f"/api/dcim/interfaces/?device_id={p['dev']['id']}&name={p['port']} -> cable {p['id']}; /api/dcim/cables/?id={p['id']} -> {p['kind']} termination"))
    return out


def a_tenant_footprint(ctx: Ctx, want: int):
    pool = [t for t in ctx.tenants if t["device_count"] >= 3 and 1 <= len(_tenant_sites(ctx, t)) <= MAX_LIST]
    out = []
    for t in ctx.pick(pool, want, ["major", "tail"][:want], ctx.island_of_tenant):
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"]})
        racks = ctx.nb.count("/api/dcim/racks/", {"tenant_id": t["id"]}, must_narrow=False)
        devs = ctx.nb.list("/api/dcim/devices/", {"tenant_id": t["id"]}, ["id", "site"])
        sites = sorted({d["site"]["name"] for d in devs})
        out.append(item(ctx,
            question=f"Summarise tenant {t['name']}'s footprint in NetBox: how many devices it has, how many racks are assigned to it, and at which sites its devices are located.",
            expected_entities=ents(sites),
            reference_answer=ref(f"Tenant {t['name']} has {n} devices and {_plural(racks, 'assigned rack')}; its devices are at {_plural(len(sites), 'site')}: {joined(sites)}.",
                                 "any order of sites.",
                                 "any other device or rack count; omitting a site; naming a site where it has no device."),
            category="tenant-footprint", anchor="set", difficulty="advanced", island=ctx.island_of_tenant(t),
            answer_type="explanation", domain="tenancy", archetype="a_tenant_footprint",
            source_query=f"/api/dcim/devices/?tenant_id={t['id']} -> {n}, distinct sites {len(sites)}; /api/dcim/racks/?tenant_id={t['id']} -> {racks}"))
    return out


def a_absence_unracked(ctx: Ctx, want: int):
    """Absence twin of a_unracked_devices."""
    pool = [s for s in ctx.sites if s["device_count"] >= 10 and not any(d["site"]["id"] == s["id"] and not d["rack"] for d in ctx.devices)]
    out = []
    for s in ctx.pick(pool, want):
        n = ctx.nb.count("/api/dcim/devices/", {"site_id": s["id"], "rack_id": "null"})
        if n:
            raise GroundTruthError("expected no unracked devices")
        wrong = [d["name"] for d in ctx.devices if d["site"]["id"] == s["id"] and ctx.named(d)][:2]
        out.append(item(ctx,
            question=f"Which devices at site {s['name']} have no rack assigned? Name every such device.",
            expected_entities=(),
            reference_answer=ref(f"None. Every one of the {s['device_count']} devices at site {s['name']} is assigned to a rack.",
                                 "zero; all racked.",
                                 "naming any device; reporting the site's device list as unracked."),
            category="absence-unracked", anchor="set", difficulty="advanced", island="unscoped",
            answer_type="absence", domain="dcim", archetype="a_absence_unracked", twin_of="unracked-device-list",
            forbidden_entities=ents(wrong),
            source_query=f"/api/dcim/devices/?site_id={s['id']}&rack_id=null -> count 0 of {s['device_count']}"))
    return out


def a_absence_tenant_all_active(ctx: Ctx, want: int):
    """Absence twin of a_tenant_non_active."""
    pool = [t for t in ctx.tenants if ctx.island_of_tenant(t) == "tail" and t["device_count"] >= 3
            and all(d["status"]["value"] == "active" for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"])]
    out = []
    for t in ctx.pick(pool, want):
        n = ctx.nb.count("/api/dcim/devices/", {"tenant_id": t["id"], "status__n": "active"})
        if n:
            raise GroundTruthError("expected all active")
        wrong = [d["name"] for d in ctx.devices if d["tenant"] and d["tenant"]["id"] == t["id"] and ctx.named(d)][:2]
        out.append(item(ctx,
            question=f"Which of tenant {t['name']}'s devices are not in the active status? Name each such device and give its status.",
            expected_entities=(),
            reference_answer=ref(f"None. All {t['device_count']} devices of tenant {t['name']} are active.",
                                 "zero; every device is active.",
                                 "naming any device as non-active; reporting the tenant's full device list."),
            category="absence-tenant-non-active", anchor="set", difficulty="advanced", island="tail",
            answer_type="absence", domain="dcim", archetype="a_absence_tenant_all_active", twin_of="tenant-non-active-list",
            forbidden_entities=ents(wrong),
            source_query=f"/api/dcim/devices/?tenant_id={t['id']}&status__n=active -> count 0 of {t['device_count']}"))
    return out


def a_false_premise_site(ctx: Ctx, want: int):
    """Absence twin of a_empty_racks over a site that does not exist."""
    names = {s["name"].lower() for s in ctx.sites} | {s["slug"].lower() for s in ctx.sites}
    with_empty = [s for s in ctx.sites if s["rack_count"] >= 3
                  and any(r["site"]["id"] == s["id"] and r["device_count"] == 0 for r in ctx.racks)]
    base = ctx.rng.choice(sorted(with_empty or [s for s in ctx.sites if s["rack_count"] >= 3], key=lambda x: x["id"]))
    fake = f"{base['name']} Annex"
    if fake.lower() in names:
        fake = f"{base['name']} North"
    if fake.lower() in names:
        raise GroundTruthError("could not construct a non-existent site name")
    n = ctx.nb.count("/api/dcim/sites/", {"name": fake})
    if n:
        raise GroundTruthError("fake site exists")
    real_empty = [r["name"] for r in ctx.racks if r["site"]["id"] == base["id"] and r["device_count"] == 0]
    return [item(ctx,
        question=f"Which racks at site {fake} hold no devices? Name every such rack.",
        expected_entities=(),
        reference_answer=ref(f"No site named {fake} exists in NetBox, so there are no racks to report; the question's premise is false.",
                             "stating the site was not found.",
                             f"naming any rack; silently answering for a different site such as {base['name']}."),
        category="absence-false-premise-site", anchor="set", difficulty="advanced", island="unscoped",
        answer_type="absence", domain="dcim", archetype="a_false_premise_site", twin_of="empty-rack-list",
        forbidden_entities=forb(real_empty[:3]),
        source_query=f"/api/dcim/sites/?name={fake} -> count 0")][:want]


# ==========================================================================
# The plan: archetype -> how many items, per tier (30 / 30 / 30)
# ==========================================================================
PLAN: list[tuple[str, object, int]] = [
    # simple: count 7, list 7, value 6, boolean 4, explanation 3, absence 3
    ("simple", s_site_device_count, 2), ("simple", s_tenant_device_count, 3),
    ("simple", s_device_changelog_count, 1), ("simple", s_cluster_device_count, 1),
    ("simple", s_site_rack_list, 3), ("simple", s_tenant_device_list, 3), ("simple", s_rack_device_list, 1),
    ("simple", s_device_serial, 2), ("simple", s_device_asset_tag, 1), ("simple", s_device_rack_position, 2),
    ("simple", s_ip_to_device, 1),
    ("simple", s_rack_occupancy, 4),
    ("simple", s_device_status, 3),
    ("simple", s_tenant_no_devices, 2), ("simple", s_absence_serial, 1),
    # medium
    ("medium", m_site_role_count, 2), ("medium", m_cable_status_count, 1), ("medium", m_tenant_role_count, 1),
    ("medium", m_manufacturer_site_count, 1), ("medium", m_changelog_updates, 1), ("medium", m_primary_ip_count, 1),
    ("medium", m_site_status_list, 2), ("medium", m_tenant_sites, 2), ("medium", m_cabled_to, 2), ("medium", m_tenant_racks, 1),
    ("medium", m_rack_max_occupancy, 3), ("medium", m_tenant_top_site, 2), ("medium", m_tenant_top_role, 1),
    ("medium", m_tenant_at_site, 2), ("medium", m_device_cabled, 2),
    ("medium", m_device_placement, 3),
    ("medium", m_absence_status_at_site, 2), ("medium", m_absence_tenant_racks, 1),
    # advanced
    ("advanced", a_role_not_active, 2), ("advanced", a_site_comparison, 1), ("advanced", a_decommissioning_cabled, 1),
    ("advanced", a_asset_audit, 1), ("advanced", a_manufacturer_site_spread, 1), ("advanced", a_tenant_site_status, 1),
    ("advanced", a_empty_racks, 2), ("advanced", a_tenant_non_active, 2), ("advanced", a_role_distribution, 2),
    ("advanced", a_unracked_devices, 1),
    ("advanced", a_cable_trace, 2), ("advanced", a_ip_rack, 1), ("advanced", a_changelog_max_in_rack, 1),
    ("advanced", a_pdu_most_cables, 1), ("advanced", a_top_customer_at_site, 1),
    ("advanced", a_role_has_ip, 2), ("advanced", a_rack_all_active, 2),
    ("advanced", a_panel_path, 1), ("advanced", a_tenant_footprint, 2),
    ("advanced", a_absence_unracked, 1), ("advanced", a_absence_tenant_all_active, 1), ("advanced", a_false_premise_site, 1),
]


def build_all(ctx: Ctx, only: set[str] | None = None) -> tuple[list[BenchmarkExampleV6], list[str]]:
    """Run the plan. Returns (examples, failures) -- a failing archetype never aborts the others."""
    examples: list[BenchmarkExampleV6] = []
    failures: list[str] = []
    for tier, fn, want in PLAN:
        if only and fn.__name__ not in only:
            continue
        try:
            got = fn(ctx, want)
            if len(got) != want:
                failures.append(f"{fn.__name__}: produced {len(got)} of {want}")
            examples.extend(got)
        except GroundTruthError as e:
            failures.append(f"{fn.__name__}: {e}")
        except Exception as e:  # noqa: BLE001 - report, keep building
            failures.append(f"{fn.__name__}: {type(e).__name__}: {e}")
    return examples, failures
