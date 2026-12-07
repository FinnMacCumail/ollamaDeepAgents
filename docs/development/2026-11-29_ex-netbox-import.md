# Importing three NetBox CSV exports into a second instance

**Date:** 2026-11-29

## What was asked

Three table-view exports from a production NetBox (racks, devices, cables) were to be loaded
into a NetBox the agent can query. The data is real and is not part of this repository; it
is passed to the importer with `--data-dir`.

| File | Rows |
|---|---|
| `netbox_racks.csv` | 160 |
| `netbox_devices.csv` | 1,450 |
| `netbox_cables.csv` | 5,570 |

## Decisions

- **Separate instance.** The data went into a second NetBox on port 8001 (compose project
  `netbox-ex`, see `docs/setup/netbox-ex-instance.md`). The demo instance on 8000 is what
  `netbox-benchmark-v2`/v5 are scored against and was not touched (30 sites / 141 devices /
  191 cables before and after).
- **Only the three files.** No further exports, API or database access to the source.
- **Everything imported as exported**, including rack lock combinations (a rack custom field)
  and free-text comments, and **LangSmith tracing left on**. Both were explicit choices.
- **Importer, not NetBox's CSV import.** The files are display tables: a rack is printed as
  `name (facility id)`, a cable's device as `name (asset tag)`, and none of the objects they
  depend on (sites, tenants, device types, roles...) exist in a file of their own.

## What the exports do not contain, and what was done about it

| Missing | Handling |
|---|---|
| Port lists (interfaces, front/rear, console, power) | Inferred from the cable rows, see below |
| Device type heights | Every type is 1U, half depth; 0U for bay-mounted types |
| Interface names for primary addresses | Each address sits on a placeholder interface `mgmt (imported)` |
| Circuit terminations and power feeds | Cables with no device on one end are skipped |

### Port inference (`mapping.infer_port_kind`)

A cable row gives a device and a port name per end, never the kind of port. The kind is
guessed per cable end from the cable type, the port name, the device's own component counts
(which the device export does carry) and the other end:

- **Power cable:** an outlet on a device that has outlets, unless the name is a feed/inlet
  (`L1`, `PSU1`) on a device that also has power ports; otherwise a power port.
- **Pass-through device** (front or rear ports, no interfaces): a numbered port is a front
  port, a named port (for example a trunk) is a rear port.
- **Console:** a console-named port on a device with console ports; the other end becomes a
  console server port if that device has any.
- **Otherwise:** an interface, type `other`.

The rule that mattered most: **a patch panel prints its front and rear ports with the same
names**, so 938 port names appear on two cables. Treating a name as one port lost 915 cables.
A port is therefore identified by (device, kind, name); a panel-to-panel cable between
different racks lands on the rear ports, a patch lead to a device or within one rack on the
front. Front ports are backed by a same-named rear port when the panel has as many rear as
front ports, and by one shared trunk otherwise.

## Result

| Object | Exported | Imported |
|---|---|---|
| Racks | 160 | 160 |
| Devices | 1,450 | 1,450 |
| Device types | 298 | 298 |
| Bay-mounted devices linked to a parent | 101 | 93 |
| Primary addresses | 474 | 472 |
| Cables | 5,570 | 5,111 |

Created to carry the cables: 4,739 interfaces, 2,161 front ports, 3,491 rear ports, 225
console ports, 162 console server ports, 197 power ports, 197 power outlets.

Not imported as exported (listed row by row in `<data-dir>/import-report/`):

- 430 cables with no device on one end (circuits, feeds).
- 22 cables naming a device absent from the device export.
- 7 cables whose port was already taken by a live cable.
- 8 bay-mounted devices whose parent label matches no single device (imported standalone).
- 2 addresses that duplicate another device's address (NetBox enforces global uniqueness).
- 58 devices exported as "Unnamed device" have no name in the target.

## Caveats for anyone querying this instance

- Port kinds are guesses. NetBox accepted every planned cable, which shows the pairs are
  mutually compatible, not that each kind matches the source.
- Only ports that carry a cable exist. A 48-port switch with three cables has three
  interfaces, so port counts and utilisation are meaningless.
- Rack elevations show every device as 1U.
- Rear ports generated only to back a front port carry no cable.

## Verification

- 15 unit tests for the mapping and planning rules (`tests/test_import_ex_mapping.py`,
  synthetic rows only).
- Counts in the target match the table above.
- Random samples compared field by field with their CSV rows: 40 devices, 25 racks, 40
  cables (both ends, status, type, label); no mismatches.
- A second full run created nothing (it re-sets the 468 primary addresses, harmlessly).
- The agent, pointed at the instance, answered a rack count for one site correctly.
- Not checked: the UI by eye (rack elevations, cable traces), and anything about port kinds
  beyond NetBox accepting the cables.

## Found on the way

`LLAMACPP_MODEL` in `.env` no longer matches the name the model server reports, and the
server now rejects the mismatch with `model_not_found`. The check above was run with the
reported name passed as an override; `.env` was left as it was.
