"""netbox-benchmark-v6 builder.

Generates the stratified question set over the IMPORTED NetBox instance (port
8001) and writes it OUTSIDE the repository, because every question names a real
organisation, site or device. Nothing under this package contains a real name;
the archetype templates are placeholders filled at build time.

    ./venv/bin/python -m scripts.benchmark_v6.build            # build + validate
    ./venv/bin/python -m scripts.benchmark_v6.build --dry-run  # select, no write

See docs/development/2026-12-06_benchmark-v6-imported-instance.md.
"""
