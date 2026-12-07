"""Read-only NetBox client for ground-truth computation.

Deliberately uses the agent's READ-ONLY token (parity: a question must be
answerable with exactly the access the agent has) and refuses the demo instance
on port 8000, whose data v5 is scored against. Every GET it performs is
recorded so an item's `source_query` is the literal call that produced its
answer, and every scoped call is checked to NARROW the table: NetBox answers an
unknown filter key or an unhonoured value with HTTP 200 and the whole table
(ADR-0041/0045/0047), so a filter that returns the unfiltered total is a build
error, not an answer.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlencode

import httpx

DEFAULT_TOKEN_FILE = Path(os.path.expanduser("~/dev/netboxdev/.netbox-ex-agent-token"))
SENSITIVE_CUSTOM_FIELDS = ("combination_key",)


class GroundTruthError(RuntimeError):
    pass


def _strip_sensitive(obj):
    if isinstance(obj, dict):
        cf = obj.get("custom_fields")
        if isinstance(cf, dict):
            for k in SENSITIVE_CUSTOM_FIELDS:
                cf.pop(k, None)
        # comments are free text from the source; never let them into a question
        if "comments" in obj:
            obj["comments"] = bool(obj["comments"])
    return obj


class ReadOnlyNetBox:
    def __init__(self, url: str, token: str, timeout: float = 120.0):
        if url.rstrip("/").endswith(":8000"):
            raise GroundTruthError("refusing port 8000: that is the demo instance v5 is scored against")
        self.url = url.rstrip("/")
        self._c = httpx.Client(base_url=self.url, timeout=timeout,
                               headers={"Authorization": f"Token {token}", "Accept": "application/json"})
        self.calls: list[str] = []
        self._totals: dict[str, int] = {}

    @classmethod
    def from_env(cls) -> "ReadOnlyNetBox":
        url = os.getenv("NETBOX_URL", "http://localhost:8001")
        token = os.getenv("NETBOX_TOKEN", "")
        tf = Path(os.getenv("NETBOX_EX_AGENT_TOKEN_FILE", "") or DEFAULT_TOKEN_FILE)
        if tf.exists():
            token = tf.read_text().strip()
        if not token:
            raise GroundTruthError("no read-only token: set NETBOX_TOKEN or create "
                                   f"{DEFAULT_TOKEN_FILE}")
        return cls(url, token)

    # -- raw ---------------------------------------------------------------
    def version(self) -> str:
        return self._c.get("/api/status/").json().get("netbox-version", "")

    def _get(self, path: str, params: dict) -> dict:
        r = self._c.get(path, params=params)
        if r.status_code != 200:
            raise GroundTruthError(f"GET {path}?{urlencode(params, doseq=True)} -> {r.status_code}: {r.text[:200]}")
        return r.json()

    def query_string(self, path: str, params: dict | None = None) -> str:
        p = {k: v for k, v in (params or {}).items() if k not in ("limit", "offset", "fields")}
        return path + (("?" + urlencode(p, doseq=True)) if p else "")

    # -- counts ------------------------------------------------------------
    def total(self, path: str) -> int:
        if path not in self._totals:
            self._totals[path] = self._get(path, {"limit": 1, "fields": "id"})["count"]
        return self._totals[path]

    def count(self, path: str, params: dict | None = None, *, must_narrow: bool = True) -> int:
        """Count with the given filters; refuse a scoped call that returns the whole table."""
        params = dict(params or {})
        n = self._get(path, {**params, "limit": 1, "fields": "id"})["count"]
        self.calls.append(f"{self.query_string(path, params)} -> count {n}")
        if must_narrow and params:
            t = self.total(path)
            if n >= t and t > 0:
                raise GroundTruthError(
                    f"filter did not narrow: {self.query_string(path, params)} returned "
                    f"{n} of {t} (NetBox ignores unknown keys / unhonoured values)")
        return n

    # -- lists -------------------------------------------------------------
    def list(self, path: str, params: dict | None = None, fields: list[str] | None = None,
             *, must_narrow: bool = True, page: int = 1000) -> list[dict]:
        params = dict(params or {})
        out: list[dict] = []
        off = 0
        total = None
        while True:
            q = {**params, "limit": page, "offset": off}
            if fields:
                q["fields"] = ",".join(fields)
            r = self._get(path, q)
            total = r["count"]
            out.extend(r["results"])
            off += page
            if not r["next"]:
                break
        self.calls.append(f"{self.query_string(path, params)} -> {total} results")
        if must_narrow and params:
            t = self.total(path)
            if total >= t and t > 0:
                raise GroundTruthError(
                    f"filter did not narrow: {self.query_string(path, params)} returned "
                    f"{total} of {t}")
        return [_strip_sensitive(o) for o in out]

    def one(self, path: str, params: dict, fields: list[str] | None = None) -> dict:
        rows = self.list(path, params, fields)
        if len(rows) != 1:
            raise GroundTruthError(f"expected exactly one row for {self.query_string(path, params)}, got {len(rows)}")
        return rows[0]
