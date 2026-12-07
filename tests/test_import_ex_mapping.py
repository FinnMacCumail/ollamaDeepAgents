"""Pure mapping and planning rules of scripts/import_ex_netbox. Synthetic rows only."""

import pytest

from scripts.import_ex_netbox import mapping as M
from scripts.import_ex_netbox.load import COUNT_COLUMNS, Dataset
from scripts.import_ex_netbox.run import _device_names, check_target, unique_slugs

PANEL = {M.FRONT_PORT: 24, M.REAR_PORT: 24}
TRUNK_PANEL = {M.FRONT_PORT: 24, M.REAR_PORT: 1}
SWITCH = {M.INTERFACE: 50, M.CONSOLE_PORT: 1, M.POWER_PORT: 2}
PDU = {M.INTERFACE: 1, M.CONSOLE_PORT: 1, M.POWER_PORT: 1, M.POWER_OUTLET: 8}
CONSOLE_SERVER = {M.INTERFACE: 2, M.CONSOLE_SERVER_PORT: 48, M.POWER_PORT: 2}


def test_parsers():
    assert M.parse_height("42U") == 42 and M.parse_height("") is None
    assert M.rack_label("R12", "DC1:02:R12") == "R12 (DC1:02:R12)"
    assert M.rack_label("A08", "") == "A08"
    assert M.device_labels("sw01", "000042") == ["sw01", "sw01 (000042)"]
    assert M.device_labels("sw01", "") == ["sw01"]
    assert M.parse_color("#FFeb3B") == "ffeb3b" and M.parse_color("yellow") == ""
    assert M.parse_length("12 m") == (12.0, "m") and M.parse_length("0.30 m") == (0.3, "m")
    assert M.parse_length("long") is None and M.parse_length("3 furlongs") is None
    assert M.parse_position("39") == 39.0 and M.parse_position("") is None
    assert M.split_terminations("19-LHS,19-RHS") == ["19-LHS", "19-RHS"]
    assert M.clean_serial("NULL") == "" and M.clean_serial(" ZA06 ") == "ZA06"
    assert M.slugify("Site One (Baker's Hall)") == "site-one-bakers-hall"
    assert M.slugify("A&B Partners") == "a-and-b-partners"


def test_every_exported_label_maps():
    assert M.CABLE_TYPE["Direct Attach Copper (Passive)"] == "dac-passive"
    assert M.CABLE_TYPE["Multimode Fiber (OM4)"] == "mmf-om4"
    assert M.AIRFLOW["Side to rear"] == "side-to-rear"
    assert set(M.OBJECT_TYPE) == set(M.ENDPOINT) == set(M.COMPATIBLE) == set(COUNT_COLUMNS.values())


def test_power_ends():
    assert M.infer_port_kind("5", "Power", PDU) == M.POWER_OUTLET
    assert M.infer_port_kind("L1", "Power", PDU) == M.POWER_PORT  # the PDU's own feed
    assert M.infer_port_kind("PSU1", "Power", SWITCH) == M.POWER_PORT
    assert M.compatible(M.POWER_OUTLET, M.POWER_PORT)
    assert not M.compatible(M.POWER_PORT, M.POWER_PORT)


def test_console_ends():
    assert (
        M.infer_port_kind("CON", "CAT5e", SWITCH, peer_port="12", peer_counts=CONSOLE_SERVER)
        == M.CONSOLE_PORT
    )
    assert (
        M.infer_port_kind("12", "CAT5e", CONSOLE_SERVER, peer_port="CON", peer_counts=SWITCH)
        == M.CONSOLE_SERVER_PORT
    )
    # A port called CON on something with no console port is just an interface.
    assert M.infer_port_kind("CON", "CAT5e", {M.INTERFACE: 4}) == M.INTERFACE
    assert not M.compatible(M.CONSOLE_PORT, M.INTERFACE)


def test_panel_front_and_rear_share_names():
    # Patch lead to a device: front. Trunk to a panel in another rack: rear.
    assert M.infer_port_kind("11", "CAT6", PANEL, peer_counts=SWITCH) == M.FRONT_PORT
    assert M.infer_port_kind("11", "CAT6", PANEL, peer_counts=PANEL, same_rack=False) == M.REAR_PORT
    # Panel to panel inside one rack is a patch lead.
    assert M.infer_port_kind("11", "CAT6", PANEL, peer_counts=PANEL, same_rack=True) == M.FRONT_PORT
    # A panel with a single trunk: numbered ports are fronts, the named one is the rear.
    assert (
        M.infer_port_kind("3", "CAT6", TRUNK_PANEL, peer_counts=PANEL, same_rack=False)
        == M.FRONT_PORT
    )
    assert M.infer_port_kind("STRUCTURED", "CAT6", TRUNK_PANEL, peer_counts=PANEL) == M.REAR_PORT
    assert M.infer_port_kind("1", "Singlemode Fiber", {M.REAR_PORT: 2}) == M.REAR_PORT


def test_everything_else_is_an_interface():
    assert M.infer_port_kind("GigabitEthernet1/1", "CAT6", SWITCH, peer_counts=PANEL) == M.INTERFACE
    assert M.infer_port_kind("NET", "CAT6", PDU, peer_counts=PANEL) == M.INTERFACE


def _device(id_, name, **over):
    row = {
        "ID": str(id_),
        "Name": name,
        "Asset tag": "",
        "Site": "S1",
        "Tenant": "",
        "Tenant Group": "",
        "Manufacturer": "Acme",
        "Type": "T1",
        "Parent Device": "",
        "Position": "",
        "Region": "",
        "Site Group": "",
        "Location": "",
        "Tags": "",
        **dict.fromkeys(COUNT_COLUMNS, "0"),
    }
    row.update(over)
    return row


def _cable(id_, dev_a, term_a, dev_b, term_b, **over):
    row = {
        "ID": str(id_),
        "Device A": dev_a,
        "Termination A": term_a,
        "Device B": dev_b,
        "Termination B": term_b,
        "Type": "CAT6",
        "Status": "Connected",
        "Rack A": "R1",
        "Rack B": "R2",
        "Site A": "S1",
        "Site B": "S1",
        "Tenant": "",
        "Tags": "",
    }
    row.update(over)
    return row


def _dataset(devices, cables):
    ds = Dataset(racks=[], devices=devices, cables=cables)
    ds._index_devices()
    return ds


def test_plan_gives_a_panel_port_two_cables_one_front_one_rear():
    panel = {"Front ports": "24", "Rear ports": "24"}
    ds = _dataset(
        [
            _device(1, "pan1", **panel),
            _device(2, "pan2", **panel),
            _device(3, "sw1", **{"Asset tag": "000123", "Interfaces": "48"}),
        ],
        [
            _cable(10, "pan1", "11", "pan2", "11"),  # trunk between racks
            _cable(
                11, "pan1", "11", "sw1 (000123)", "Gi1/1"
            ),  # patch lead, device named with its asset tag
        ],
    )
    planned, skipped = ds.plan_cables()
    assert skipped == []
    kinds = {c.row["ID"]: (c.a.ports[0][0], c.b.ports[0][0]) for c in planned}
    assert kinds == {"10": (M.REAR_PORT, M.REAR_PORT), "11": (M.FRONT_PORT, M.INTERFACE)}
    assert ds.planned_ports(planned)["1"] == {M.REAR_PORT: ["11"], M.FRONT_PORT: ["11"]}


def test_plan_skips_what_cannot_be_cabled():
    ds = _dataset(
        [
            _device(1, "sw1", Interfaces="48"),
            _device(2, "sw2", Interfaces="48"),
            _device(3, "Unnamed device"),
            _device(4, "Unnamed device"),
        ],
        [
            _cable(20, "sw1", "1", "sw2", "1"),
            _cable(21, "sw1", "1", "sw2", "2", Status="Planned"),  # sw1 port 1 is already live
            _cable(22, "sw1", "3", "", "Circuit 123: Termination A"),
            _cable(23, "sw1", "4", "gone-device", "1"),
            _cable(24, "sw1", "5", "Unnamed device", "1"),
        ],
    )
    planned, skipped = ds.plan_cables()
    assert [c.row["ID"] for c in planned] == ["20"]
    assert {s.source_id: s.reason for s in skipped} == {
        "21": "port already used by another cable",
        "22": "no device on one end",
        "23": "device not in the device export",
        "24": "device label matches several devices",
    }


def test_device_type_roles():
    ds = _dataset(
        [
            _device(1, "chassis", Type="Chassis", **{"Asset tag": "000900"}),
            _device(2, "blade1", Type="Blade", **{"Parent Device": "chassis (000900)"}),
            _device(3, "spare blade", Type="Blade"),  # same model lying in a rack, no position
            _device(4, "server", Type="Server", Position="10"),
        ],
        [],
    )
    assert ds.device_types() == {
        ("Acme", "Chassis"): "parent",
        ("Acme", "Blade"): "child",
        ("Acme", "Server"): "",
    }


def test_names_and_slugs_stay_unique():
    ds = _dataset(
        [
            _device(1, "Unnamed device"),
            _device(2, "1U Shelf"),
            _device(3, "1u shelf"),
            _device(4, "1U Shelf", Site="S2"),
        ],
        [],
    )
    assert _device_names(ds) == {"1": None, "2": "1U Shelf", "3": "1u shelf #3", "4": "1U Shelf"}
    assert unique_slugs(["A B", "a-b", "A  B"]) == {"A B": "a-b", "a-b": "a-b-2", "A  B": "a-b-3"}


@pytest.mark.parametrize(
    ("url", "token", "message"),
    [
        ("", "t", "NETBOX_URL must be set"),
        ("http://localhost:8001", "", "NETBOX_SEED_TOKEN must be set"),
        ("http://localhost:8000", "t", "port 8000 is the demo instance"),
        ("http://127.0.0.1:8000/", "t", "port 8000 is the demo instance"),
    ],
)
def test_target_guard(monkeypatch, url, token, message):
    monkeypatch.setenv("NETBOX_URL", url)
    monkeypatch.setenv("NETBOX_SEED_TOKEN", token)
    with pytest.raises(SystemExit, match=message):
        check_target()


def test_target_guard_accepts_the_second_instance(monkeypatch):
    monkeypatch.setenv("NETBOX_URL", "http://localhost:8001")
    monkeypatch.setenv("NETBOX_SEED_TOKEN", "t")
    check_target()
