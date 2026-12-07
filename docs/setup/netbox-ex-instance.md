# Second NetBox instance (imported data, port 8001)

A second NetBox runs beside the demo instance so that imported real-world data never mixes
with the demo data the evaluation benchmark is scored against.

| | Demo instance | Imported instance |
|---|---|---|
| URL | `http://localhost:8000` | `http://localhost:8001` |
| Compose project | `netbox-docker` | `netbox-ex` |
| Used by | evals, day-to-day development | the imported racks, devices and cables |

Both use the same checkout (`~/netbox-docker`) and the same image (NetBox 4.3.3), so the
agent's vendored filter index is valid for either. Each has its own database volume.

## Start, stop, status

```bash
cd ~/netbox-docker
docker compose -p netbox-ex -f docker-compose.yml -f docker-compose.ex.yml up -d
docker compose -p netbox-ex -f docker-compose.yml -f docker-compose.ex.yml ps
docker compose -p netbox-ex -f docker-compose.yml -f docker-compose.ex.yml stop
```

Always pass `-p netbox-ex` and both `-f` files. Without them compose acts on the demo
instance. All services use `restart: unless-stopped`, so the instance returns by itself after
a Docker upgrade or a reboot. The first start runs the database migrations and takes a few
minutes; if `up -d` reports the `netbox` container unhealthy, wait and run it again.

## Credentials

Kept outside the repository, readable only by the owner:

| File | Purpose |
|---|---|
| `~/dev/netboxdev/.netbox-ex-admin-password` | password of the `admin` UI user |
| `~/dev/netboxdev/.netbox-ex-seed-token` | write token, used only by the importer |
| `~/dev/netboxdev/.netbox-ex-agent-token` | read-only token for the agent |

## Pointing the agent at it

`.env` carries both pairs; one is commented out. Swap the comments on `NETBOX_URL` /
`NETBOX_TOKEN` and restart the agent (`python -m src.main`) or the web backend
(`python -m src.web`). For a one-off:

```bash
NETBOX_URL=http://localhost:8001 NETBOX_TOKEN=$(cat ~/dev/netboxdev/.netbox-ex-agent-token) \
  ./venv/bin/python -m src.main --batch "How many racks are at site X?"
```

**Privacy:** the imported data is real. With `LANGCHAIN_TRACING_V2=true`, every question and
every NetBox result the agent reads is uploaded to LangSmith, and with a `:cloud` model it
also goes to the model provider. Keeping tracing on was a deliberate choice (2026-11-29); turn
it off in `.env` if that changes.

## Loading or reloading the data

See `scripts/import_ex_netbox/` and
[the import note](../development/2026-11-29_ex-netbox-import.md). The importer refuses to run
against port 8000. A `pg_dump` of the imported state is kept in
`~/dev/netboxdev/netbox-snapshots/10-ex-networks-import-20261129.dump`.
