"""Import three NetBox table-view CSV exports (racks, devices, cables) into a NetBox instance.

The exports are display tables, not import files, and carry no port lists, so ports are
inferred from the cable rows. See docs/development/2026-11-29_ex-netbox-import.md.
The data itself is never part of this repository: pass it with --data-dir.
"""
